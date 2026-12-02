import zlib
import unittest
from unittest import mock

from .parsers import ObjStmParser
from .registry import Registry
from .types import IndirectObject, Name, Stream


def compressed_object_stream():
    bodies = [
        b"<< /Value (first) >>",
        b"[1 2 3]",
        b"<< /Value (last) >>",
    ]
    offsets = []
    body = bytearray()
    for item in bodies:
        offsets.append(len(body))
        body.extend(item + b" ")
    header = b" ".join(
        str(number).encode("ascii") + b" " + str(offset).encode("ascii")
        for number, offset in zip((10, 11, 12), offsets)
    ) + b" "
    payload = header + bytes(body)
    encoded = zlib.compress(payload)
    return Stream(
        {
            "Type": Name("ObjStm"),
            "N": 3,
            "First": len(header),
            "Filter": Name("FlateDecode"),
            "Length": len(encoded),
        },
        encoded,
    )


def uncompressed_object_stream_parts():
    first = b"<< /Value (first) >> "
    header = b"10 0 11 " + str(len(first)).encode("ascii") + b" "
    payload = header + first + b"[1 2 3]"
    return payload, len(header)


class RegistryObjectStreamTests(unittest.TestCase):

    def setUp(self):
        self.registry = Registry()
        self.stream = compressed_object_stream()

    def test_registering_stream_indexes_without_materializing_objects(self):
        self.registry.register(IndirectObject(5, 0, self.stream))

        self.assertEqual({(5, 0)}, set(self.registry.known_indirect_objects))
        self.assertEqual(
            {"indexed": 3, "parsed": 0, "cached": 0, "evicted": 1},
            self.registry.object_stream_stats,
        )
        self.assertNotIn("filtered", self.stream.__dict__)

    def test_requested_objects_share_one_bounded_decoded_payload(self):
        self.registry.register(IndirectObject(5, 0, self.stream))

        first = self.registry.get(10, 0)

        self.assertEqual(b"first", first["Value"])
        self.assertFalse(self.registry.is_registered(11, 0))
        self.assertFalse(self.registry.is_registered(12, 0))
        self.assertEqual(
            {"indexed": 3, "parsed": 1, "cached": 1, "evicted": 1},
            self.registry.object_stream_stats,
        )
        self.assertIn("filtered", self.stream.__dict__)

        self.assertIs(first, self.registry.get(10, 0))
        self.assertEqual(1, self.registry.object_stream_stats["parsed"])
        self.assertEqual(1, self.registry.object_stream_stats["evicted"])

        self.assertEqual([1, 2, 3], self.registry.get(11, 0))
        self.assertEqual(
            {"indexed": 3, "parsed": 2, "cached": 2, "evicted": 1},
            self.registry.object_stream_stats,
        )

        self.registry.release_object_stream_payloads()
        self.assertNotIn("filtered", self.stream.__dict__)
        self.assertEqual(2, self.registry.object_stream_stats["evicted"])

        self.assertEqual(b"last", self.registry.get(12, 0)["Value"])
        self.assertIn("filtered", self.stream.__dict__)
        self.assertEqual(2, self.registry.object_stream_stats["evicted"])

    def test_object_stream_header_is_indexed_once(self):
        with mock.patch.object(
            ObjStmParser, "index", autospec=True,
            side_effect=ObjStmParser.index,
        ) as index:
            self.registry.register(IndirectObject(5, 0, self.stream))
            first = self.registry.get(10, 0)
            last = self.registry.get(12, 0)

        self.assertEqual(1, index.call_count)
        self.assertEqual(b"first", first["Value"])
        self.assertEqual(b"last", last["Value"])

    def test_legacy_objects_iterator_uses_the_compact_index(self):
        payload, first_offset = uncompressed_object_stream_parts()

        objects = list(ObjStmParser(payload).objects(first_offset, 2))

        self.assertEqual([10, 11], [obj.num for obj in objects])
        self.assertEqual(b"first", objects[0].val["Value"])
        self.assertEqual([1, 2, 3], objects[1].val)

    def test_mapping_access_materializes_known_objects_and_rejects_missing(self):
        self.registry.register(IndirectObject(5, 0, self.stream))

        self.assertEqual(b"first", self.registry[10, 0]["Value"])
        with self.assertRaises(KeyError):
            self.registry[99, 0]

    def test_duplicate_object_stream_registration_keeps_existing_index(self):
        obj = IndirectObject(5, 0, self.stream)
        self.registry.register(obj)
        self.registry.register_object_stream(self.stream, key=(5, 0))

        self.assertEqual(3, self.registry.object_stream_stats["indexed"])

    def test_legacy_direct_registration_signature_remains_supported(self):
        self.registry.register_object_stream(self.stream)

        self.assertEqual(b"first", self.registry.get(10, 0)["Value"])


if __name__ == "__main__":
    unittest.main()
