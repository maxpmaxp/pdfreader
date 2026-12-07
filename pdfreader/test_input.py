import contextlib
import gzip
import io
import os
import tempfile
import threading
import unittest
from unittest import mock

from benchmarks.fixtures import deep_page_tree_pdf, navigation_page_tree_pdf
from pdfreader import PDFDocument, PersistentIndex, SimplePDFViewer
from pdfreader.input import RandomAccessInput
import pdfreader.input as input_module


@contextlib.contextmanager
def _temp_pdf(payload):
    """Yield the path of a closed temporary file holding payload.

    A NamedTemporaryFile cannot be opened a second time by name on Windows
    while it is open, so the file is closed before the path is handed out.
    """
    handle = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    try:
        with handle:
            handle.write(payload)
        yield handle.name
    finally:
        os.remove(handle.name)


class _FileWrapper(object):
    def __init__(self, fileobj):
        self.fileobj = fileobj

    def fileno(self):
        return self.fileobj.fileno()

    def read(self, size=-1):
        return self.fileobj.read(size)

    def seek(self, offset, whence=0):
        return self.fileobj.seek(offset, whence)

    def tell(self):
        return self.fileobj.tell()


class RandomAccessInputTests(unittest.TestCase):

    def require_mmap(self):
        if input_module._mmap is None:
            self.skipTest("mmap is unavailable on this platform")

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.directory.name, "document.pdf")
        with open(self.path, "wb") as destination:
            destination.write(navigation_page_tree_pdf())

    def tearDown(self):
        self.directory.cleanup()

    def test_regular_path_is_mapped_only_when_opted_in(self):
        self.require_mmap()
        ordinary = RandomAccessInput(self.path)
        mapped = RandomAccessInput(self.path, use_mmap=True)
        try:
            self.assertFalse(ordinary.is_mapped)
            self.assertTrue(mapped.is_mapped)
            self.assertEqual(
                ordinary.fileobj.seek(0, os.SEEK_END),
                mapped.fileobj.seek(0, os.SEEK_END),
            )
        finally:
            ordinary.close()
            mapped.close()
            self.assertTrue(ordinary.closed)
            self.assertTrue(mapped.closed)

    def test_empty_and_file_like_inputs_fall_back(self):
        empty_path = os.path.join(self.directory.name, "empty.pdf")
        with open(empty_path, "wb"):
            pass

        empty = RandomAccessInput(empty_path, use_mmap=True)
        stream = RandomAccessInput(io.BytesIO(b"data"), use_mmap=True)
        try:
            self.assertFalse(empty.is_mapped)
            self.assertFalse(stream.is_mapped)
        finally:
            empty.close()
            stream.close()

    def test_truncating_source_after_mapping_keeps_snapshot_stable(self):
        self.require_mmap()
        document = PDFDocument(self.path, use_mmap=True)
        try:
            with open(self.path, "r+b") as source:
                source.truncate(0)
            document.parser.reset(0)
            self.assertEqual(b"%PDF-", document.parser.buffer.read(5))
        finally:
            document.close()

    def test_mapped_input_preserves_seek_past_eof_for_recovery(self):
        self.require_mmap()
        contents = navigation_page_tree_pdf()
        xref = contents.index(b"xref\n")
        entry = contents.index(
            b"0000000015 00000 n \n", xref
        )
        malformed = (
            contents[:entry]
            + b"9999999999 00000 n \n"
            + contents[entry + len(b"0000000015 00000 n \n"):]
        )
        with open(self.path, "wb") as destination:
            destination.write(malformed)

        document = PDFDocument(self.path, use_mmap=True)
        try:
            self.assertEqual(256, document.root.Pages.Count)
            with self.assertRaises(ValueError):
                document.parser.buffer.fileobj.read(-2)
            document.parser.buffer.fileobj.seek(0)
            with self.assertRaises(TypeError):
                document.parser.buffer.fileobj.seek(1.5)
            self.assertEqual(0, document.parser.buffer.fileobj.tell())
            with self.assertRaises(TypeError):
                document.parser.buffer.fileobj.seek(0, 1.5)
            self.assertEqual(0, document.parser.buffer.fileobj.tell())
            self.assertEqual(
                malformed, document.parser.buffer.fileobj.read(None)
            )
        finally:
            document.close()

    def test_mapped_input_cooperates_with_persistent_index(self):
        self.require_mmap()
        index = PersistentIndex(
            os.path.join(self.directory.name, "document.pdfreader-index")
        )
        document = PDFDocument(self.path, index=index, use_mmap=True)
        try:
            self.assertTrue(document._input.is_mapped)
            list(document.pages())
            document.save_index()
        finally:
            document.close()

        reloaded = PDFDocument(self.path, index=index, use_mmap=True)
        try:
            self.assertEqual("loaded", index.last_load_status)
            self.assertEqual(200, reloaded.page(200).BenchmarkPage)
        finally:
            reloaded.close()

    def test_persistent_index_uses_the_mapped_snapshot(self):
        self.require_mmap()
        original_data = navigation_page_tree_pdf()
        indexed_data = deep_page_tree_pdf()
        index = PersistentIndex(
            os.path.join(self.directory.name, "document.pdfreader-index")
        )

        with open(self.path, "wb") as destination:
            destination.write(indexed_data)
        document = PDFDocument(self.path, index=index)
        try:
            list(document.pages())
            document.save_index()
        finally:
            document.close()

        with open(self.path, "wb") as destination:
            destination.write(original_data)

        original_load = PersistentIndex.load

        def replace_source_then_load(reader_index, fileobj):
            with open(self.path, "wb") as destination:
                destination.write(indexed_data)
            return original_load(reader_index, fileobj)

        with mock.patch.object(
            PersistentIndex, "load", new=replace_source_then_load
        ):
            document = PDFDocument(self.path, index=index, use_mmap=True)
        try:
            self.assertTrue(document._input.is_mapped)
            self.assertEqual("invalid", index.last_load_status)
            self.assertEqual(256, document.root.Pages.Count)
            self.assertEqual(200, document.page(200).BenchmarkPage)
            with self.assertRaises(ValueError):
                document.save_index()
        finally:
            document.close()

    def test_unsupported_mmap_falls_back_without_affecting_reads(self):
        with mock.patch("pdfreader.input._mmap", None):
            source = RandomAccessInput(self.path, use_mmap=True)
        try:
            self.assertFalse(source.is_mapped)
            self.assertEqual(b"%PDF-", source.fileobj.read(5))
        finally:
            source.close()

    def test_transcoding_stream_with_a_descriptor_is_not_mapped(self):
        compressed_path = os.path.join(self.directory.name, "document.pdf.gz")
        with gzip.open(compressed_path, "wb") as destination:
            destination.write(navigation_page_tree_pdf())
        with gzip.open(compressed_path, "rb") as compressed:
            source = RandomAccessInput(compressed, use_mmap=True)
            try:
                self.assertFalse(source.is_mapped)
                self.assertEqual(b"%PDF-", source.fileobj.read(5))
            finally:
                source.close()

    def test_buffered_transcoding_stream_with_a_descriptor_is_not_mapped(self):
        compressed_path = os.path.join(
            self.directory.name, "buffered-document.pdf.gz"
        )
        with gzip.open(compressed_path, "wb") as destination:
            destination.write(navigation_page_tree_pdf())
        with gzip.open(compressed_path, "rb") as compressed:
            buffered = io.BufferedReader(compressed)
            source = RandomAccessInput(buffered, use_mmap=True)
            try:
                self.assertFalse(source.is_mapped)
                self.assertEqual(b"%PDF-", source.fileobj.read(5))
            finally:
                source.close()
                buffered.close()

    def test_wrapped_file_with_a_descriptor_is_not_mapped(self):
        with open(self.path, "rb") as fileobj:
            source = RandomAccessInput(_FileWrapper(fileobj), use_mmap=True)
            self.assertFalse(source.is_mapped)
            source.close()

    def test_buffered_random_file_with_pending_writes_is_not_mapped(self):
        with open(self.path, "r+b") as fileobj:
            fileobj.seek(0, os.SEEK_END)
            fileobj.write(b"pending")
            source = RandomAccessInput(fileobj, use_mmap=True)
            try:
                self.assertFalse(source.is_mapped)
            finally:
                source.close()

    def test_buffered_source_does_not_reuse_stale_read_ahead(self):
        self.require_mmap()
        with open(self.path, "rb") as fileobj:
            self.assertEqual(b"%", fileobj.read(1))
            with open(self.path, "wb") as replacement:
                replacement.write(b"WXYZ")
            source = RandomAccessInput(fileobj, use_mmap=True)
            try:
                self.assertTrue(source.is_mapped)
                self.assertEqual(b"WXYZ", source.fileobj.read())
                self.assertEqual(1, fileobj.tell())
            finally:
                source.close()

    def test_document_close_does_not_close_borrowed_file(self):
        self.require_mmap()
        source = open(self.path, "rb")
        document = PDFDocument(source, use_mmap=True)
        try:
            self.assertTrue(document._input.is_mapped)
            self.assertFalse(source.closed)
            document.close()
            self.assertTrue(document.closed)
            self.assertTrue(document._input.closed)
            self.assertFalse(source.closed)
            with self.assertRaises(ValueError):
                document.parser.buffer.fileobj.read(1)
        finally:
            source.close()

    def test_path_and_file_like_inputs_have_equivalent_navigation(self):
        ordinary = PDFDocument(self.path)
        mapped = PDFDocument(self.path, use_mmap=True)
        try:
            self.assertEqual(ordinary.header.version, mapped.header.version)
            self.assertEqual(ordinary.root.Pages.Count, mapped.root.Pages.Count)
            self.assertEqual(
                ordinary.page(200).MediaBox,
                mapped.page(200).MediaBox,
            )
        finally:
            ordinary.close()
            mapped.close()

    def test_mapped_and_ordinary_viewers_extract_equivalent_output(self):
        ordinary = SimplePDFViewer(self.path)
        mapped = SimplePDFViewer(self.path, use_mmap=True)
        try:
            ordinary_output = [
                (canvas.strings, canvas.text_content)
                for canvas in ordinary
            ]
            mapped_output = [
                (canvas.strings, canvas.text_content)
                for canvas in mapped
            ]
            self.assertEqual(ordinary_output, mapped_output)
        finally:
            ordinary.close()
            mapped.close()

    def test_parser_error_closes_owned_input(self):
        invalid_path = os.path.join(self.directory.name, "invalid.pdf")
        with open(invalid_path, "wb") as destination:
            destination.write(b"%PDF-1.4\ntruncated")
        owned = RandomAccessInput(invalid_path, use_mmap=True)
        with mock.patch("pdfreader.document.RandomAccessInput", return_value=owned):
            with self.assertRaises(Exception):
                PDFDocument(invalid_path, use_mmap=True)
        self.assertTrue(owned.closed)

    def test_index_load_error_closes_owned_input(self):
        index = PersistentIndex(
            os.path.join(self.directory.name, "document.pdfreader-index")
        )
        owned = RandomAccessInput(self.path, use_mmap=True)
        with mock.patch(
            "pdfreader.document.RandomAccessInput", return_value=owned
        ):
            with mock.patch.object(
                PersistentIndex, "load", side_effect=RuntimeError("boom")
            ):
                with self.assertRaises(RuntimeError):
                    PDFDocument(self.path, index=index, use_mmap=True)
        self.assertTrue(owned.closed)

    def test_concurrent_mapped_readers_have_independent_positions(self):
        self.require_mmap()
        results = []
        failures = []

        def read_page():
            try:
                document = PDFDocument(self.path, use_mmap=True)
                try:
                    results.append(document.page(200).BenchmarkPage)
                finally:
                    document.close()
            except Exception as error:
                failures.append(error)

        threads = [threading.Thread(target=read_page) for unused in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual([], failures)
        self.assertEqual([200] * 4, sorted(results))


class SnapshotVerificationTests(unittest.TestCase):
    def test_copy_that_differs_from_the_source_is_not_used(self):
        if input_module._mmap is None:
            self.skipTest("mmap is unavailable")

        class CorruptingMap(input_module._mmap.mmap):
            def __setitem__(self, key, value):
                # Simulates the source changing while it was being copied.
                super().__setitem__(key, bytes(len(value)))

        with _temp_pdf(b"abcdefgh" * 16) as path:
            with mock.patch.object(
                input_module._mmap, "mmap", CorruptingMap
            ):
                source = RandomAccessInput(path, use_mmap=True)
            try:
                self.assertFalse(source.is_mapped)
                self.assertEqual(b"abc", source.fileobj.read(3))
            finally:
                source.close()

    def test_matching_copy_is_used(self):
        if input_module._mmap is None:
            self.skipTest("mmap is unavailable")
        payload = b"0123456789" * (300 * 1024)
        with _temp_pdf(payload) as path:
            source = RandomAccessInput(path, use_mmap=True)
            try:
                self.assertTrue(source.is_mapped)
                self.assertEqual(payload, source.fileobj.read())
            finally:
                source.close()


class SnapshotSizeCapTests(unittest.TestCase):
    def test_files_over_the_cap_use_ordinary_reads(self):
        if input_module._mmap is None:
            self.skipTest("mmap is unavailable")
        with _temp_pdf(b"x" * 64) as path:
            with mock.patch.object(input_module, "MAX_SNAPSHOT_BYTES", 32):
                source = RandomAccessInput(path, use_mmap=True)
            try:
                self.assertFalse(source.is_mapped)
                self.assertEqual(b"xx", source.fileobj.read(2))
            finally:
                source.close()


if __name__ == "__main__":
    unittest.main()
