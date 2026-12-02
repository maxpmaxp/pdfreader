import os
from io import BytesIO

from .exceptions import EOFException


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
            raise EOFException()
        self._set_window(offset, data)

    def _read_backward(self):
        end = self.last_block_offset + self.index + 1
        if end <= 0:
            raise EOFException()
        size = min(end, self.block_size)
        offset = end - size
        data = self._read_chunk(offset, size)
        if not data:
            raise EOFException()
        self._set_window(offset, data, len(data) - 1)

    def _read_head(self, offset):
        data = self._read_chunk(offset, self.block_size)
        self._set_window(offset, data)

    def _read_tail(self, offset):
        real_offset = self.fileobj.seek(offset, os.SEEK_END)
        end = self.fileobj.seek(0, os.SEEK_END)
        start = max(real_offset, end - self.block_size)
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
        try:
            if self.index >= len(self.data):
                self._read_forward()
            elif self.index < 0:
                self._read_backward()
            res = bytes([self.data[self.index]])
        except EOFException:
            res = None
        return res

    def reset(self, offset):
        if offset >= 0:
            self._read_head(offset)
        else:
            self._read_tail(offset)

    @property
    def position(self):
        """Absolute position of the current byte."""
        return self.last_block_offset + self.index

    def find(self, token):
        """Return the distance to ``token`` without moving the buffer."""
        if not token:
            raise ValueError("An empty token cannot be searched")

        start = max(0, self.position)
        offset = start
        overlap = b''
        overlap_size = len(token) - 1
        read_size = max(self.block_size, len(token))
        try:
            while True:
                data = self._read_chunk(offset, read_size)
                if not data:
                    return -1
                window = overlap + data
                found = window.find(token)
                if found >= 0:
                    absolute = offset - len(overlap) + found
                    return absolute - start
                if len(data) < read_size:
                    return -1
                if overlap_size:
                    overlap = window[-overlap_size:]
                offset += len(data)
        finally:
            self.fileobj.seek(max(0, self.position))

    def skip_until(self, token):
        """Move immediately after ``token`` and report whether it was found."""
        start = max(0, self.position)
        distance = self.find(token)
        if distance < 0:
            return False
        self.reset(start + distance + len(token))
        return True

    def _raise_forward_read_error(self, remaining, message):
        for _ in range(remaining):
            self.next()
        raise TypeError(message)

    def _raise_backward_read_error(self, message):
        self.prev()
        raise TypeError(message)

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
