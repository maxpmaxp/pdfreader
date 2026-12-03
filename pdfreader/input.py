"""Internal random-access input ownership and mmap support."""

import io
import hashlib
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
        getattr(stat_result, "st_mtime_ns", stat_result.st_mtime),
        getattr(stat_result, "st_ctime_ns", stat_result.st_ctime),
    )


class _MappedFile(object):
    """Adapt mmap's seek return value to ordinary binary file semantics."""

    def __init__(self, mapping):
        self._mapping = mapping

    def read(self, size=-1):
        return self._mapping.read(size)

    def seek(self, offset, whence=0):
        self._mapping.seek(offset, whence)
        return self._mapping.tell()

    def tell(self):
        return self._mapping.tell()

    @property
    def closed(self):
        return self._mapping.closed

class RandomAccessInput(object):
    """Own or borrow a seekable input and optionally snapshot regular files.

    The mapped mode copies the verified source into an anonymous mmap once so
    later source-file changes cannot invalidate parser reads.
    """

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
                mapping = mapping_details
                self._mapping = mapping
                self.fileobj = _MappedFile(mapping)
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
        elif type(fileobj) is io.BufferedReader:
            if type(getattr(fileobj, "raw", None)) is not io.FileIO:
                return None
            source = fileobj
        else:
            return None

        mapping = None
        original_position = None
        try:
            descriptor = source.fileno()
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode) or before.st_size <= 0:
                return None

            mapping = _mmap.mmap(
                -1,
                before.st_size,
                access=_mmap.ACCESS_WRITE,
            )
            original_position = source.tell()
            source.seek(0)
            snapshot_digest = hashlib.sha256()
            copied = 0
            while copied < before.st_size:
                chunk = source.read(
                    min(1024 * 1024, before.st_size - copied)
                )
                if not chunk:
                    break
                mapping[copied:copied + len(chunk)] = chunk
                snapshot_digest.update(chunk)
                copied += len(chunk)

            source.seek(0)
            verification_digest = hashlib.sha256()
            verified = 0
            while verified < before.st_size:
                chunk = source.read(
                    min(1024 * 1024, before.st_size - verified)
                )
                if not chunk:
                    break
                verification_digest.update(chunk)
                verified += len(chunk)
            source.seek(original_position)
            after = os.fstat(descriptor)
            if (
                copied != before.st_size
                or verified != before.st_size
                or snapshot_digest.digest() != verification_digest.digest()
                or _file_signature(before) != _file_signature(after)
            ):
                mapping.close()
                return None
            mapping.seek(0)
            return mapping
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
