import io
import hashlib
import json
import os
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from benchmarks.fixtures import (
    PAGE_TREE_DEPTH,
    deep_page_tree_pdf,
    fixture_bytes,
    navigation_page_tree_pdf,
)
from pdfreader import PDFDocument, PersistentIndex
from pdfreader.index import (
    _MAGIC,
    _canonical_json,
    _decode_value,
    _encode_value,
)
from pdfreader.parsers.document import PDFParser
from pdfreader.types import Name


class PersistentIndexTest(unittest.TestCase):

    def setUp(self):
        self.tempdir = tempfile.mkdtemp()
        self.index_path = os.path.join(
            self.tempdir, "document.pdfreader-index"
        )

    def tearDown(self):
        for name in os.listdir(self.tempdir):
            os.remove(os.path.join(self.tempdir, name))
        os.rmdir(self.tempdir)

    def _document(self, data, index=None):
        return PDFDocument(io.BytesIO(data), index=index)

    def _build(self, data, discover_pages=False):
        index = PersistentIndex(self.index_path)
        document = self._document(data, index)
        if discover_pages:
            list(document.pages())
        document.save_index()
        return index, document

    def _rewrite_header(self, transform):
        with open(self.index_path, "rb") as source:
            encoded = source.read()
        prefix_size = len(_MAGIC)
        header_size = struct.unpack(
            ">I", encoded[prefix_size:prefix_size + 4]
        )[0]
        header_start = prefix_size + 4
        header_end = header_start + header_size
        header = json.loads(encoded[header_start:header_end].decode("utf-8"))
        records = encoded[header_end:-32]
        del header["index_sha256"]
        transform(header)
        digest = hashlib.sha256(
            _canonical_json(header) + records
        ).hexdigest()
        header["index_sha256"] = digest
        rewritten = (
            _MAGIC
            + struct.pack(">I", len(_canonical_json(header)))
            + _canonical_json(header)
            + records
            + bytes.fromhex(digest)
        )
        with open(self.index_path, "wb") as target:
            target.write(rewritten)

    def test_valid_index_reuses_xref_and_page_locations(self):
        data = deep_page_tree_pdf()
        index, first = self._build(data, discover_pages=True)
        first_pages = [page.BenchmarkPage for page in first.pages()]

        with mock.patch.object(
            PDFParser,
            "xref_offset",
            side_effect=AssertionError("valid index reparsed xref"),
        ):
            second = self._document(data, index)

        self.assertEqual("loaded", index.last_load_status)
        self.assertEqual(
            first_pages,
            [page.BenchmarkPage for page in second.pages()],
        )
        self.assertEqual(0, second.page_tree_statistics["children_visited"])
        self.assertEqual(0, second.page_tree_statistics["nodes_visited"])

    def test_indexed_and_normal_results_are_equivalent(self):
        data = fixture_bytes("generated-object-stream.pdf")
        index, unused_first = self._build(data, discover_pages=True)
        normal = self._document(data)
        indexed = self._document(data, index)

        self.assertEqual("loaded", index.last_load_status)
        self.assertEqual(
            normal.header.version,
            indexed.header.version,
        )
        self.assertEqual(
            normal.trailer.params,
            indexed.trailer.params,
        )
        self.assertEqual(
            [(page.Type, page.MediaBox) for page in normal.pages()],
            [(page.Type, page.MediaBox) for page in indexed.pages()],
        )

    def test_index_preserves_dictionary_key_types(self):
        value = {Name("Nested"): {"plain": Name("Value")}}

        restored = _decode_value(_encode_value(value))

        self.assertIs(Name, type(next(iter(restored))))
        self.assertIs(str, type(next(iter(restored["Nested"]))))
        self.assertIs(Name, type(restored["Nested"]["plain"]))

    def test_loaded_index_preserves_compressed_object_member_offsets(self):
        data = fixture_bytes("generated-object-stream.pdf")
        index, unused_first = self._build(data)
        normal = self._document(data)
        indexed = self._document(data, index)
        entry = indexed.parser.xref_index[137]

        self.assertEqual("loaded", index.last_load_status)
        self.assertEqual(127, entry.index)
        self.assertEqual(5, entry.object_stream_number)
        self.assertEqual(
            normal.locate_object(137, 0),
            indexed.locate_object(137, 0),
        )

    def test_changed_content_falls_back_to_normal_parse(self):
        data = deep_page_tree_pdf()
        index, unused_document = self._build(data, discover_pages=True)
        changed = data + b"\n% changed after indexing\n"

        document = self._document(changed, index)

        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual(128, len(list(document.pages())))

    def test_edited_page_tree_is_not_persisted_as_file_page_order(self):
        data = navigation_page_tree_pdf()
        index = PersistentIndex(self.index_path)
        document = self._document(data, index)
        branch = document.root.Pages
        for unused in range(PAGE_TREE_DEPTH):
            branch = branch.Kids[0]
        branch.Kids[0], branch.Kids[1] = branch.Kids[1], branch.Kids[0]
        document.invalidate_page_tree()
        list(document.pages())
        document.save_index()

        reloaded = self._document(data, index)

        self.assertEqual("loaded", index.last_load_status)
        self.assertEqual(1, reloaded.page(1).BenchmarkPage)

    def test_metadata_change_invalidates_file_backed_index(self):
        pdf_path = os.path.join(self.tempdir, "document.pdf")
        with open(pdf_path, "wb") as target:
            target.write(deep_page_tree_pdf())
        index = PersistentIndex(self.index_path)
        with open(pdf_path, "rb") as source:
            document = PDFDocument(source, index=index)
            list(document.pages())
            document.save_index()

        stat_result = os.stat(pdf_path)
        os.utime(
            pdf_path,
            (stat_result.st_atime + 10, stat_result.st_mtime + 10),
        )
        with open(pdf_path, "rb") as source:
            document = PDFDocument(source, index=index)

        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual("1.4", document.header.version)

    def test_replacement_invalidates_identity_even_when_content_matches(self):
        pdf_path = os.path.join(self.tempdir, "document.pdf")
        replacement_path = os.path.join(self.tempdir, "replacement.pdf")
        data = deep_page_tree_pdf()
        with open(pdf_path, "wb") as target:
            target.write(data)
        index = PersistentIndex(self.index_path)
        with open(pdf_path, "rb") as source:
            document = PDFDocument(source, index=index)
            document.save_index()

        with open(replacement_path, "wb") as target:
            target.write(data)
        os.replace(replacement_path, pdf_path)
        with open(pdf_path, "rb") as source:
            PDFDocument(source, index=index)

        self.assertEqual("invalid", index.last_load_status)

    def test_load_rejects_a_source_changed_during_sidecar_decode(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        source = io.BytesIO(data)
        index, unused_document = self._build(data)
        original_decode = index._decode_payload

        def decode_then_change(payload, fingerprint, records):
            source.seek(0, os.SEEK_END)
            source.write(b"\n% changed while loading\n")
            source.seek(0)
            return original_decode(payload, fingerprint, records)

        with mock.patch.object(
            index, "_decode_payload", side_effect=decode_then_change
        ):
            document = PDFDocument(source, index=index)

        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual("1.4", document.header.version)

    def test_corrupt_partial_and_incompatible_indexes_fall_back(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index = PersistentIndex(self.index_path)

        self._build(data)
        with open(self.index_path, "rb") as source:
            encoded = source.read()
        with open(self.index_path, "wb") as target:
            target.write(encoded[:-1])
        document = self._document(data, index)
        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual("1.4", document.header.version)

        for contents in (b"{", b'{"format":"other"}'):
            with open(self.index_path, "wb") as target:
                target.write(contents)
            document = self._document(data, index)
            self.assertEqual("invalid", index.last_load_status)
            self.assertEqual("1.4", document.header.version)

    def test_valid_unsupported_version_is_rejected(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index, unused_document = self._build(data)

        self._rewrite_header(
            lambda header: header.update({"format_version": 99})
        )
        self._document(data, index)
        self.assertEqual("invalid", index.last_load_status)

        self._rewrite_header(
            lambda header: header.update({"format_version": 1})
        )
        self._document(data, index)
        self.assertEqual("loaded", index.last_load_status)

    def test_forged_encryption_trailer_falls_back(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index, unused_document = self._build(data)

        def add_encrypt(header):
            header["trailer"][1].append(
                [["name", "Encrypt"], ["dict", []]]
            )

        self._rewrite_header(add_encrypt)
        document = self._document(data, index)

        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual("1.4", document.header.version)

    def test_save_rejects_encrypted_documents(self):
        index = PersistentIndex(self.index_path)
        document = self._document(
            fixture_bytes("generated-xref-heavy.pdf"), index
        )
        document.encrypt = object()

        with self.assertRaisesRegex(
            ValueError, "do not support encrypted PDFs"
        ):
            document.save_index()

        self.assertFalse(os.path.exists(self.index_path))

    def test_index_size_limit_rejects_untrusted_input(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index, unused_document = self._build(data)
        with open(self.index_path, "rb") as source:
            size = len(source.read())
        index.max_index_bytes = size
        self._document(data, index)
        self.assertEqual("loaded", index.last_load_status)
        index.max_index_bytes = size - 1

        document = self._document(data, index)

        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual("1.4", document.header.version)

    def test_index_page_source_limit_rejects_untrusted_input(self):
        data = deep_page_tree_pdf()
        index, unused_document = self._build(data, discover_pages=True)
        index.max_page_sources = 0

        document = self._document(data, index)

        self.assertEqual("invalid", index.last_load_status)
        self.assertEqual(128, len(list(document.pages())))

    def test_atomic_index_is_non_executable_and_cleanup_is_explicit(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index, unused_document = self._build(data)

        with open(self.index_path, "rb") as source:
            encoded = source.read()
        self.assertTrue(encoded.startswith(b"PDFREADER-INDEX"))
        self.assertNotIn(b"pickle", encoded)
        self.assertEqual([], [
            name for name in os.listdir(self.tempdir)
            if name.endswith(".tmp")
        ])

        index.remove()
        self.assertFalse(os.path.exists(self.index_path))
        index.remove()

    def test_concurrent_readers_only_see_complete_indexes(self):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index, document = self._build(data)

        def publish():
            for unused in range(8):
                index.save(document)

        def read():
            statuses = []
            for unused in range(8):
                reader_index = PersistentIndex(self.index_path)
                self._document(data, reader_index)
                statuses.append(reader_index.last_load_status)
            return statuses

        with ThreadPoolExecutor(max_workers=5) as executor:
            writer = executor.submit(publish)
            readers = [executor.submit(read) for unused in range(4)]
            writer.result()
            statuses = [
                status
                for reader in readers
                for status in reader.result()
            ]

        self.assertTrue(statuses)
        self.assertEqual({"loaded"}, set(statuses))

    def test_save_requires_the_index_used_for_open(self):
        document = self._document(fixture_bytes("generated-xref-heavy.pdf"))

        with self.assertRaises(ValueError):
            PersistentIndex(self.index_path).save(document)

    def test_save_uses_the_opening_fingerprint_of_each_document(self):
        index = PersistentIndex(self.index_path)
        source = io.BytesIO(fixture_bytes("generated-xref-heavy.pdf"))
        first = PDFDocument(source, index=index)
        source.seek(0)
        source.truncate()
        source.write(fixture_bytes("generated-deep-page-tree.pdf"))
        source.seek(0)
        self._document(
            fixture_bytes("generated-deep-page-tree.pdf"), index
        )

        with self.assertRaises(ValueError):
            first.save_index()

    def test_save_rejects_oversized_output_before_replacing_existing_index(
        self,
    ):
        data = fixture_bytes("generated-xref-heavy.pdf")
        index, document = self._build(data)
        with open(self.index_path, "rb") as source:
            original = source.read()
        index.max_index_bytes = len(original) - 1

        with self.assertRaises(ValueError):
            document.save_index()

        with open(self.index_path, "rb") as source:
            self.assertEqual(original, source.read())

    def test_save_refuses_to_replace_the_pdf_source(self):
        pdf_path = os.path.join(self.tempdir, "document.pdf")
        with open(pdf_path, "wb") as target:
            target.write(fixture_bytes("generated-xref-heavy.pdf"))
        index = PersistentIndex(pdf_path)

        with open(pdf_path, "rb") as source:
            document = PDFDocument(source, index=index)
            with self.assertRaises(ValueError):
                document.save_index()
        with self.assertRaises(ValueError):
            index.remove()
        self.assertTrue(os.path.exists(pdf_path))

    def test_bytesio_save_refuses_to_replace_an_existing_pdf_path(self):
        pdf_path = os.path.join(self.tempdir, "document.pdf")
        data = fixture_bytes("generated-xref-heavy.pdf")
        with open(pdf_path, "wb") as target:
            target.write(data)
        index = PersistentIndex(pdf_path)
        document = PDFDocument(io.BytesIO(data), index=index)

        with self.assertRaises(ValueError):
            document.save_index()

    def test_save_refuses_a_pdf_replaced_after_open(self):
        pdf_path = os.path.join(self.tempdir, "document.pdf")
        replacement_path = os.path.join(self.tempdir, "replacement.pdf")
        data = fixture_bytes("generated-xref-heavy.pdf")
        with open(pdf_path, "wb") as target:
            target.write(data)
        index = PersistentIndex(pdf_path)

        with open(pdf_path, "rb") as source:
            document = PDFDocument(source, index=index)
            with open(replacement_path, "wb") as target:
                target.write(data)
            os.replace(replacement_path, pdf_path)
            with self.assertRaises(ValueError):
                document.save_index()

    def test_save_and_remove_refuse_a_prefixed_pdf_path(self):
        pdf_path = os.path.join(self.tempdir, "prefixed.pdf")
        data = fixture_bytes("generated-xref-heavy.pdf")
        with open(pdf_path, "wb") as target:
            target.write(_MAGIC + b"\n" + data)
        index = PersistentIndex(pdf_path)
        document = PDFDocument(io.BytesIO(data), index=index)

        with self.assertRaises(ValueError):
            document.save_index()
        with self.assertRaises(ValueError):
            index.remove()
        self.assertTrue(os.path.exists(pdf_path))


if __name__ == "__main__":
    unittest.main()
