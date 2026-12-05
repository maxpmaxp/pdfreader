import os
from io import BytesIO

from .exceptions import BufferReadError, EOFException


# ``Buffer.current`` is on the hot path for every parser token.  Reusing these
# immutable one-byte values avoids allocating a new ``bytes`` object for each
# byte while preserving the parser's existing bytes-based API.
_BYTE_VALUES = tuple(bytes([value]) for value in range(256))

# Largest single file read ``Buffer.read`` issues when a request spans many
# blocks. Bounding it keeps an untrusted length (for example a stream /Length)
# from forcing a huge up-front allocation: memory is only used for bytes that
# actually exist in the input.
_BULK_READ_CHUNK = 256 * 1024


class Buffer(object):
    """
    Buffer, that iterates bytes forward and backward from the file one by one taking care of reading more data.

    >>> from io import BytesIO
    >>> s = BytesIO(b"123")

    Test forward reading

    >>> b = Buffer(s, 0, 2)
    >>> b.next()
    b'1'
    >>> b.next()
    b'2'
    >>> b.next()
    b'3'
    >>> b.next() is None
    True

    >>> b = Buffer(s, 1, 2)
    >>> b.next()
    b'2'
    >>> b.current
    b'3'
    >>> b.next()
    b'3'
    >>> b.next() is None
    True


    Test backward reading

    >>> b = Buffer(s, -2, 2)
    >>> b.prev()
    b'3'
    >>> b.current
    b'2'
    >>> b.prev()
    b'2'
    >>> b.prev()
    b'1'
    >>> b.prev() is None
    True


    Test forward/backward reading

    >>> b = Buffer(s, 1, 2)
    >>> b.current
    b'2'
    >>> b.prev()
    b'2'
    >>> b.current
    b'1'
    >>> b.next()
    b'1'
    >>> b.current
    b'2'

    Test reading

    >>> b = Buffer(s, 0, 2)
    >>> b.read(3)
    b'123'
    >>> b.current is None
    True

    >>> b = Buffer(s, 0, 2)
    >>> b.read(2)
    b'12'
    >>> b.current
    b'3'

    >>> b = Buffer(s, -1, 2)
    >>> b.read_backward(3)
    b'123'
    >>> b.current is None
    True


    """

    state_attrs = ('offset', 'block_size', 'last_block_size', 'last_block_offset', 'index', 'data')

    def __init__(self, fileobj, offset, block_size=1024):
        self.fileobj = BytesIO(fileobj) if isinstance(fileobj, bytes) else fileobj
        self.offset = offset
        self.block_size = block_size
        self.last_block_size = None
        self.last_block_offset = None
        self.index = None
        self.data = b''
        self.boundary_scan_stats = {}
        self.reset(offset)
        self.stack = []

    def _read_chunk(self, offset, size):
        """Read up to ``size`` bytes, tolerating short file reads."""
        self.fileobj.seek(offset)
        chunks = []
        remaining = size
        while remaining > 0:
            chunk = self.fileobj.read(remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b''.join(chunks)

    def _set_window(self, offset, data, index=0):
        self.last_block_offset = offset
        self.last_block_size = len(data)
        self.data = data
        self.index = index

    def _read_forward(self):
        offset = self.last_block_offset + self.index
        data = self._read_chunk(offset, self.block_size)
        if not data:
            raise EOFException(
                "Unexpected end of PDF input.",
                recovery_action="check that the PDF is complete and seekable",
            )
        self._set_window(offset, data)

    def _read_backward(self):
        end = self.last_block_offset + self.index + 1
        if end <= 0:
            raise EOFException(
                "Unexpected beginning of PDF input.",
                recovery_action="check that the PDF stream starts at offset zero",
            )
        size = min(end, self.block_size)
        offset = end - size
        data = self._read_chunk(offset, size)
        if not data:
            raise EOFException(
                "Unexpected end of PDF input.",
                recovery_action="check that the PDF is complete and seekable",
            )
        self._set_window(offset, data, len(data) - 1)

    def _read_head(self, offset):
        data = self._read_chunk(offset, self.block_size)
        self._set_window(offset, data)

    def _read_tail(self, offset):
        # Never seek before the start: files shorter than the requested tail
        # would make a relative seek fail with OSError (EINVAL).
        end = self.fileobj.seek(0, os.SEEK_END)
        start = max(0, end + offset, end - self.block_size)
        data = self._read_chunk(start, end - start)
        self._set_window(start, data, len(data) - 1)

    def next(self):
        """ Returns current byte and moves pointer to the next byte """
        res = self.current
        self.index += 1
        return res

    def prev(self):
        """ Returns current byte and moves pointer to the previous byte """
        res = self.current
        self.index -= 1
        return res

    @property
    def current(self):
        index = self.index
        data = self.data
        if 0 <= index < len(data):
            return _BYTE_VALUES[data[index]]
        try:
            if index >= len(data):
                self._read_forward()
            else:
                self._read_backward()
            res = _BYTE_VALUES[self.data[self.index]]
        except EOFException:
            res = None
        return res

    def take(self, run):
        """Consume and return the bytes matched by the compiled pattern ``run``.

        ``run`` is a pattern matching one or more bytes (``[...]+``). The
        result is the same as calling ``next()`` while the current byte is
        matched, including the window reloads at the block boundaries, but
        the bytes of the window are matched in a single step.

        >>> import re
        >>> b = Buffer(b'abc 123', 0, 4)
        >>> b.take(re.compile(b'[a-z]+')), b.take(re.compile(b'[0-9]+'))
        (b'abc', b'')
        >>> b.next(), b.take(re.compile(b'[0-9]+')), b.current
        (b' ', b'123', None)
        """
        data = self.data
        index = self.index
        if 0 <= index < len(data):
            found = run.match(data, index)
            if found is None:
                return b''
            end = found.end()
            if end < len(data):
                self.index = end
                return data[index:end]
        chunks = []
        while self.current is not None:
            data = self.data
            index = self.index
            found = run.match(data, index)
            if found is None:
                break
            end = found.end()
            chunks.append(data[index:end])
            self.index = end
            if end < len(data):
                break
        return b''.join(chunks)

    def skip(self, run):
        """Move behind the bytes matched by the compiled pattern ``run``.

        Same as ``take`` without building the result.
        """
        data = self.data
        index = self.index
        if 0 <= index < len(data):
            found = run.match(data, index)
            if found is None:
                return
            end = found.end()
            if end < len(data):
                self.index = end
                return
        while self.current is not None:
            data = self.data
            found = run.match(data, self.index)
            if found is None:
                break
            self.index = found.end()
            if self.index < len(data):
                break

    def reset(self, offset):
        if offset >= 0:
            self._read_head(offset)
        else:
            self._read_tail(offset)

    @property
    def position(self):
        """Absolute position of the current byte."""
        return self.last_block_offset + self.index

    @staticmethod
    def _forward_search_size(start, offset, read_size, max_bytes):
        if max_bytes is None:
            return read_size
        remaining = max_bytes - (offset - start)
        return min(read_size, max(0, remaining))

    def find(self, token, max_bytes=None):
        """Return the distance to ``token`` without moving the buffer."""
        if not token:
            raise ValueError("An empty token cannot be searched")
        if max_bytes is not None and max_bytes < 0:
            raise ValueError("max_bytes cannot be negative")

        start = max(0, self.position)
        offset = start
        overlap = b''
        overlap_size = len(token) - 1
        read_size = max(self.block_size, len(token))
        try:
            while True:
                size = self._forward_search_size(
                    start, offset, read_size, max_bytes)
                if not size:
                    return -1
                data = self._read_chunk(offset, size)
                if not data:
                    return -1
                window = overlap + data
                found = window.find(token)
                if found >= 0:
                    absolute = offset - len(overlap) + found
                    distance = absolute - start
                    fits = max_bytes is None \
                        or distance + len(token) <= max_bytes
                    return distance if fits else -1
                if len(data) < size:
                    return -1
                if overlap_size:
                    overlap = window[-overlap_size:]
                offset += len(data)
        finally:
            self.fileobj.seek(max(0, self.position))

    def rfind(self, token, max_bytes=None):
        """Return the backward distance to ``token`` without moving."""
        if not token:
            raise ValueError("An empty token cannot be searched")
        if max_bytes is not None and max_bytes < 0:
            raise ValueError("max_bytes cannot be negative")

        current = self.position
        end = max(0, current + 1)
        lower = 0 if max_bytes is None else max(0, end - max_bytes)
        offset = end
        overlap = b''
        overlap_size = len(token) - 1
        read_size = max(self.block_size, len(token))
        try:
            while offset > lower:
                size = min(read_size, offset - lower)
                offset -= size
                data = self._read_chunk(offset, size)
                if not data:
                    return -1
                window = data + overlap
                found = window.rfind(token)
                if found >= 0 and found + len(token) <= len(window):
                    absolute = offset + found
                    return current - absolute
                if overlap_size:
                    overlap = window[:overlap_size]
        finally:
            self.fileobj.seek(max(0, self.position))
        return -1

    def read_until(self, token, max_bytes=None):
        """Read through ``token`` and return the bytes preceding it."""
        distance = self.find(token, max_bytes=max_bytes)
        if distance < 0:
            return None
        data = self.read(distance)
        self.read(len(token))
        return data

    def skip_until(self, token, max_bytes=None):
        """Move immediately after ``token`` and report whether it was found."""
        start = max(0, self.position)
        distance = self.find(token, max_bytes=max_bytes)
        if distance < 0:
            return False
        self.reset(start + distance + len(token))
        return True

    def skip_backwards_until(self, token, max_bytes=None):
        """Move to the start of the previous ``token`` occurrence."""
        current = self.position
        distance = self.rfind(token, max_bytes=max_bytes)
        if distance < 0:
            return False
        self.reset(current - distance)
        return True

    def remaining_bytes(self):
        """Number of bytes between the current position and the end of the input.

        Returns ``None`` when the input size cannot be determined.
        """
        try:
            end = self.fileobj.seek(0, os.SEEK_END)
            self.fileobj.seek(max(0, self.position))
        except (AttributeError, OSError, ValueError):
            return None
        return max(0, end - max(0, self.position))

    def peek_at(self, offset, size):
        """Returns up to ``size`` bytes found at the absolute ``offset``.

        The buffer position and window are not changed. An out of range
        ``offset`` or a read error gives ``b''``.

        >>> Buffer(b'0123456789', 0, 4).peek_at(3, 4)
        b'3456'
        >>> Buffer(b'0123456789', 0, 4).peek_at(100, 4)
        b''
        """
        if offset < 0 or size <= 0:
            return b''
        try:
            return self._read_chunk(offset, size)
        except (OSError, ValueError):
            return b''
        finally:
            try:
                self.fileobj.seek(max(0, self.position))
            except (OSError, ValueError):
                pass

    def _raise_forward_read_error(self, remaining, message):
        # Skip the unread bytes in O(1). The window is reloaded lazily by
        # ``current`` if the new index falls outside of it.
        self.index += remaining
        raise BufferReadError(
            message,
            recovery_action="check that the input is a complete, valid PDF",
        )

    def _raise_backward_read_error(self, message):
        self.prev()
        raise BufferReadError(
            message,
            recovery_action="check that the input is a complete, valid PDF",
        )

    def _read_forward_bulk(self, remaining):
        """Read ``remaining`` bytes after the window in large file reads.

        Returns ``None`` (leaving the buffer untouched) when the input is
        shorter than requested so the block loop reports the usual error.
        """
        offset = self.last_block_offset + len(self.data)
        chunks = []
        position = offset
        while position - offset < remaining:
            size = min(_BULK_READ_CHUNK, remaining - (position - offset))
            chunk = self._read_chunk(position, size)
            if len(chunk) != size:
                return None
            chunks.append(chunk)
            position += size
        data = b''.join(chunks)
        keep = min(remaining, self.block_size)
        self._set_window(position - keep, data[-keep:], keep)
        return data

    def read(self, n):
        chunks = []
        remaining = n
        while remaining > 0:
            if self.index < 0:
                try:
                    self._read_backward()
                except EOFException:
                    self._raise_forward_read_error(
                        remaining,
                        "Cannot read before the start of the buffer")
            elif self.index >= len(self.data):
                try:
                    self._read_forward()
                except EOFException:
                    self._raise_forward_read_error(
                        remaining,
                        "Cannot read beyond the end of the buffer")
            available = len(self.data) - self.index
            size = min(remaining, available)
            chunks.append(self.data[self.index:self.index + size])
            self.index += size
            remaining -= size
            if remaining > self.block_size and self.index == len(self.data):
                bulk = self._read_forward_bulk(remaining)
                if bulk is not None:
                    chunks.append(bulk)
                    remaining = 0
        return b''.join(chunks)

    def read_backward(self, n):
        chunks = []
        remaining = n
        while remaining > 0:
            if self.index < 0:
                try:
                    self._read_backward()
                except EOFException:
                    self._raise_backward_read_error(
                        "Cannot read before the start of the buffer")
            elif self.index >= len(self.data):
                try:
                    self._read_forward()
                except EOFException:
                    self._raise_backward_read_error(
                        "Cannot read beyond the end of the buffer")
            size = min(remaining, self.index + 1)
            start = self.index - size + 1
            chunks.append(self.data[start:self.index + 1])
            self.index -= size
            remaining -= size
        return b''.join(reversed(chunks))

    @property
    def is_eof(self):
        return self.current is None

    def get_state(self):
        return {a: getattr(self, a) for a in self.state_attrs}

    def set_state(self, state):
        for k, v in state.items():
            setattr(self, k, v)
        self.fileobj.seek(max(0, self.last_block_offset + self.index))


if __name__ == "__main__":
    import doctest
    doctest.testmod()
