"""Internal random-access input ownership and mmap support."""

import os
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
    )


class _MappedFile(object):
    """Adapt mmap's seek return value to ordinary binary file semantics."""

    def __init__(self, mapping, descriptor, signature):
        self._mapping = mapping
        self._descriptor = descriptor
        self._signature = signature

    def _validate(self):
        try:
            current = os.fstat(self._descriptor)
        except OSError as error:
            raise OSError("Mapped PDF input is no longer available") from error
        if _file_signature(current) != self._signature:
            raise OSError("Mapped PDF input changed during parsing")

    def read(self, size=-1):
        self._validate()
        return self._mapping.read(size)

    def seek(self, offset, whence=0):
        self._mapping.seek(offset, whence)
        return self._mapping.tell()

    def tell(self):
        return self._mapping.tell()

    @property
    def closed(self):
        return self._mapping.closed

    def fileno(self):
        return self._mapping.fileno()


class RandomAccessInput(object):
    """Own or borrow a seekable input and optionally map regular files."""

    def __init__(self, source, use_mmap=False):
        self._closed = False
        self._file_owned = False
        self._fileobj = self._open_source(source)
        self._mapping = None
        self.fileobj = self._fileobj
        self.is_mapped = False

        if use_mmap:
            mapping_details = self._try_mmap(self._fileobj)
            if mapping_details is not None:
                mapping, descriptor, signature = mapping_details
                self._mapping = mapping
                self.fileobj = _MappedFile(mapping, descriptor, signature)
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
        mapping = None
        try:
            descriptor = fileobj.fileno()
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or before.st_size <= 0:
                return None

            mapping = _mmap.mmap(
                descriptor,
                before.st_size,
                access=_mmap.ACCESS_READ,
            )
            after = os.fstat(descriptor)
            if _file_signature(before) != _file_signature(after):
                mapping.close()
                return None
            return mapping, descriptor, _file_signature(before)
        except (AttributeError, MemoryError, NotImplementedError, OSError,
                OverflowError, TypeError, ValueError):
            if mapping is not None:
                try:
                    mapping.close()
                except Exception:
                    pass
            return None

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
