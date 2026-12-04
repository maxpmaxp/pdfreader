"""Internal random-access input ownership and mmap support."""

import io
import os
import operator
import stat

try:
    import mmap as _mmap
except ImportError:
    _mmap = None


def _file_signature(stat_result):
    return (
        stat_result.st_dev,
        stat_result.st_ino,
        stat_result.st_size,
        getattr(stat_result, "st_mtime_ns", stat_result.st_mtime),
        getattr(stat_result, "st_ctime_ns", stat_result.st_ctime),
    )


class _MappedFile(object):
    """Adapt mmap's seek return value to ordinary binary file semantics."""

    def __init__(self, mapping, source):
        self._mapping = mapping
        self._source = source
        self._position = 0

    def read(self, size=-1):
        if size is None:
            size = -1
        else:
            size = operator.index(size)
        if size < -1:
            raise ValueError("read length must be non-negative or -1")
        if self._position >= len(self._mapping):
            return b""
        self._mapping.seek(self._position)
        data = self._mapping.read(size)
        self._position += len(data)
        return data

    def seek(self, offset, whence=0):
        offset = operator.index(offset)
        whence = operator.index(whence)
        if whence == 0:
            position = offset
        elif whence == 1:
            position = self._position + offset
        elif whence == 2:
            position = len(self._mapping) + offset
        else:
            raise ValueError("unsupported seek mode")
        if position < 0:
            raise OSError(22, "Invalid argument")
        self._position = position
        return position

    def tell(self):
        return self._position

    def fileno(self):
        return self._source.fileno()

    @property
    def closed(self):
        return self._mapping.closed


#: Largest regular file ``use_mmap=True`` will snapshot. Larger files fall back
#: to ordinary seek/read input instead of risking an out-of-memory failure.
MAX_SNAPSHOT_BYTES = 256 * 1024 * 1024


class RandomAccessInput(object):
    """Own or borrow a seekable input and optionally snapshot regular files.

    The mapped mode is an in-memory snapshot, not a file-backed mapping: it
    copies the verified source into an anonymous mmap once so later
    source-file changes cannot invalidate parser reads. It therefore costs
    memory and open time proportional to the file size and does not reduce
    peak memory. Files above ``MAX_SNAPSHOT_BYTES`` use ordinary reads.

    A file-backed ``mmap`` is deliberately not offered: truncating the file
    while it is mapped makes the next page access raise SIGBUS and kill the
    process on POSIX, Windows locks the file against replacement, and
    measurements showed no first-page advantage over ordinary lazy reads.
    """

    def __init__(self, source, use_mmap=False):
        self._closed = False
        self._file_owned = False
        self._fileobj = self._open_source(source)
        self._mapping = None
        self._source_signature = None
        self.fileobj = self._fileobj
        self.is_mapped = False

        if use_mmap:
            mapping_details = self._try_mmap(self._fileobj)
            if mapping_details is not None:
                mapping, self._source_signature = mapping_details
                self._mapping = mapping
                self.fileobj = _MappedFile(mapping, self._fileobj)
                self.is_mapped = True

    def _open_source(self, source):
        if isinstance(source, (str, os.PathLike)):
            self._file_owned = True
            return open(os.fspath(source), "rb")
        return source

    @staticmethod
    def _try_mmap(fileobj):
        if _mmap is None:
            return None
        if type(fileobj) is io.FileIO:
            source = fileobj
            read_source = source
        elif type(fileobj) is io.BufferedReader:
            if type(getattr(fileobj, "raw", None)) is not io.FileIO:
                return None
            source = fileobj
            read_source = fileobj.raw
        else:
            return None

        mapping = None
        original_position = None
        try:
            descriptor = source.fileno()
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or before.st_size <= 0:
                return None
            if before.st_size > MAX_SNAPSHOT_BYTES:
                return None

            mapping = _mmap.mmap(
                -1,
                before.st_size,
                access=_mmap.ACCESS_WRITE,
            )
            original_position = source.tell()
            if original_position < 0:
                original_position = 0
            source.seek(0)
            read_source.seek(0)
            copied = 0
            while copied < before.st_size:
                chunk = read_source.read(
                    min(1024 * 1024, before.st_size - copied)
                )
                if not chunk:
                    break
                mapping[copied:copied + len(chunk)] = chunk
                copied += len(chunk)

            # Second pass: compare the source against the copy chunk by chunk
            # (no hashing) so a file that changed while it was copied is
            # detected.
            read_source.seek(0)
            verified = 0
            matches = True
            while verified < before.st_size:
                chunk = read_source.read(
                    min(1024 * 1024, before.st_size - verified)
                )
                if not chunk:
                    break
                if mapping[verified:verified + len(chunk)] != chunk:
                    matches = False
                    break
                verified += len(chunk)
            source.seek(0)
            source.tell()
            source.seek(original_position)
            after = os.fstat(descriptor)
            if (
                copied != before.st_size
                or verified != before.st_size
                or not matches
                or _file_signature(before) != _file_signature(after)
            ):
                mapping.close()
                return None
            mapping.seek(0)
            return mapping, _file_signature(before)
        except (AttributeError, MemoryError, NotImplementedError, OSError,
                OverflowError, TypeError, ValueError):
            if original_position is not None:
                try:
                    source.seek(original_position)
                except Exception:
                    pass
            if mapping is not None:
                try:
                    mapping.close()
                except Exception:
                    pass
            return None

    def source_is_unchanged(self):
        """Return whether the source still matches the mapped snapshot."""
        if self._source_signature is None:
            return True
        try:
            current = os.fstat(self._fileobj.fileno())
        except (AttributeError, OSError, ValueError):
            return False
        return _file_signature(current) == self._source_signature

    @property
    def closed(self):
        return self._closed

    def read(self, size=-1):
        return self.fileobj.read(size)

    def seek(self, offset, whence=0):
        return self.fileobj.seek(offset, whence)

    def tell(self):
        return self.fileobj.tell()

    def close(self):
        if self._closed:
            return
        self._closed = True
        error = None
        if self._mapping is not None:
            try:
                self._mapping.close()
            except Exception as close_error:
                error = close_error
            finally:
                self._mapping = None
        if self._file_owned:
            try:
                self._fileobj.close()
            except Exception as close_error:
                if error is None:
                    error = close_error
        if error is not None:
            raise error

    def __enter__(self):
        return self

    def __exit__(self, type, value, traceback):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
