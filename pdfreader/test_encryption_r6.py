"""Encryption revision 6 (ISO 32000-2, AES-256) against an independent writer.

The writer in this module follows the text of ISO 32000-2 (7.6.4.3, algorithms 2.A, 2.B,
8, 9 and 13) on its own and shares no code with the security handler under test. Passwords
of the fixtures are plain bytes constants or are prepared here; the production code is
checked against the known-answer constants below as well.
"""
import io
import logging
import struct
import unicodedata
import unittest
import zlib
from hashlib import sha256, sha384, sha512

from Crypto.Cipher import AES

from . import PDFDocument, SimplePDFViewer
from .exceptions import EncryptionException, InvalidPasswordError, UnsupportedEncryptionError
from .securityhandler import StandardSecurityHandlerV5, security_handler_factory
from .test_encrypted_sample import pkcs7_encrypt
from .types.native import HexString, IndirectObject, Stream, String, Dictionary

LOGGER = "pdfreader.securityhandler"
FILE_ID = bytes(bytearray(range(16, 32)))
FILE_KEY = bytes(bytearray((5 * i + 11) % 256 for i in range(32)))
CONTENT = b"BT /F1 12 Tf (Clear) Tj ET"
SECRET = b"secret stream data"
METADATA = b"<x:xmpmeta>metadata</x:xmpmeta>"
TITLE = b"Title of the document"


def literal_hash_2b(word, salt, udata=b""):
    """Algorithm 2.B of ISO 32000-2 as the text states it. Returns (hash, number of rounds).

    Step (a): K is the SHA-256 of ``input = word + salt + udata``. Step (b): K1 is 64
    repetitions of ``word + K + udata``. Step (c): K1 is encrypted with AES-128 in CBC mode
    without padding, the key being the first 16 bytes of K and the initialization vector
    the second 16 bytes. Step (d): the first 16 bytes of the result, taken as a big-endian
    number modulo 3, select SHA-256, SHA-384 or SHA-512, which gives the new K from the
    whole result E. Step (e): rounds 0 to 63 are always done; after that, rounds go on
    while the last byte of E is greater than the round number minus 32. The hash is the
    first 32 bytes of K.
    """
    k = sha256(word + salt + udata).digest()
    round_number = 0
    while True:
        k1 = b""
        for _ in range(64):
            k1 += word + k + udata
        e = AES.new(k[0:16], AES.MODE_CBC, k[16:32]).encrypt(k1)
        selector = int.from_bytes(e[0:16], "big") % 3
        k = (sha256, sha384, sha512)[selector](e).digest()
        # round_number now counts the rounds that are done
        round_number += 1
        if round_number >= 64 and e[-1] <= round_number - 32:
            return k[0:32], round_number


def literal_hash(word, salt, udata=b""):
    return literal_hash_2b(word, salt, udata)[0]


def prepare(text):
    """Password text for a writer: NFKC, then UTF-8 (the part of SASLprep that these tests use)."""
    return unicodedata.normalize("NFKC", text).encode("utf-8")


def aes256_cbc_encrypt(key, data):
    return AES.new(key, AES.MODE_CBC, bytes(16)).encrypt(data)


def make_encryption_values(user_word, owner_word, p=-4, encrypt_metadata=True, perms="valid",
                           user_salts=(b"uvalsalt", b"ukeysalt"), owner_salts=(b"ovalsalt", b"okeysalt"),
                           file_key=FILE_KEY):
    """The /U, /UE, /O, /OE and /Perms values (algorithms 8 and 9, 2.A and 13)."""
    u_hash = literal_hash(user_word, user_salts[0])
    u = u_hash + user_salts[0] + user_salts[1]
    ue = aes256_cbc_encrypt(literal_hash(user_word, user_salts[1]), file_key)
    o_hash = literal_hash(owner_word, owner_salts[0], u)
    o = o_hash + owner_salts[0] + owner_salts[1]
    oe = aes256_cbc_encrypt(literal_hash(owner_word, owner_salts[1], u), file_key)
    block = bytearray(struct.pack("<L", p & 0xffffffff) + b"\xff\xff\xff\xff")
    block += b"T" if encrypt_metadata else b"F"
    block += b"adb" + b"\x01\x02\x03\x04"
    if perms == "marker":
        block[10] = ord("x")
    elif perms == "permissions":
        block[0] ^= 0x01
    elif perms == "metadata":
        block[8] = ord("F" if encrypt_metadata else "T")
    perms_value = AES.new(file_key, AES.MODE_ECB).encrypt(bytes(block))
    values = {"U": u, "UE": ue, "O": o, "OE": oe}
    if perms != "missing":
        values["Perms"] = perms_value
    return values


def encrypt_dictionary_text(values, revision=6, p=-4, encrypt_metadata=True, with_cf=True):
    parts = ["/Filter /Standard /V 5 /R %d /Length 256 /P %d" % (revision, p)]
    if with_cf:
        parts.append("/CF << /StdCF << /CFM /AESV3 /AuthEvent /DocOpen /Length 32 >> >> "
                     "/StmF /StdCF /StrF /StdCF")
    if not encrypt_metadata:
        parts.append("/EncryptMetadata false")
    for name in ("O", "U", "OE", "UE", "Perms"):
        if name in values:
            parts.append("/%s <%s>" % (name, values[name].hex()))
    return "<< " + " ".join(parts) + " >>"


def encrypt_data(num, data):
    """AES-256-CBC with the file key: IV and PKCS#7 padding (ISO 32000-2, 7.6.3)."""
    return pkcs7_encrypt(FILE_KEY, bytes(bytearray([num] * 16)), data)


def stream_object(extra, body):
    return ("<< %s /Length %d >>\nstream\n" % (extra, len(body))).encode("ascii") + body + b"\nendstream"


def build_pdf(values, revision=6, p=-4, encrypt_metadata=True, xref_stream=False,
              indirect_encrypt=True, identity_stream=True):
    """An encrypted file written from scratch.

    Objects: 1 catalog (with /Metadata 8), 2 pages, 3 page, 4 content (Identity crypt
    filter when ``identity_stream``, encrypted otherwise), 5 font, 6 info with a
    string, 7 /Encrypt, 8 metadata stream, 9 an encrypted stream with SECRET.
    With ``xref_stream`` the font and the info dictionary live in an object stream and the
    cross-reference is a stream.
    """
    encrypt_text = encrypt_dictionary_text(values, revision, p, encrypt_metadata).encode("ascii")
    if identity_stream:
        content = stream_object("/Filter [/Crypt] /DecodeParms [<< /Type /CryptFilterDecodeParms /Name /Identity >>]",
                                CONTENT)
    else:
        content = stream_object("", encrypt_data(4, CONTENT))
    metadata_body = METADATA if not encrypt_metadata else encrypt_data(8, METADATA)
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R /Metadata 8 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R "
           b"/Resources << /Font << /F1 5 0 R >> >> >>",
        4: content,
        8: stream_object("/Type /Metadata /Subtype /XML", metadata_body),
        9: stream_object("", encrypt_data(9, SECRET)),
    }
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    title_hex = encrypt_data(6, TITLE).hex().encode("ascii")
    info = b"<< /Title <" + title_hex + b"> >>"
    docid = FILE_ID.hex().encode("ascii")
    if indirect_encrypt:
        objects[7] = encrypt_text
        encrypt_entry = b"/Encrypt 7 0 R"
    else:
        encrypt_entry = b"/Encrypt " + encrypt_text
    out = bytearray(b"%PDF-2.0\n")
    offsets = {}

    def put(num, body):
        offsets[num] = len(out)
        out.extend(b"%d 0 obj\n" % num + body + b"\nendobj\n")

    if not xref_stream:
        objects[5] = font
        objects[6] = info
        for num in sorted(objects):
            put(num, objects[num])
        size = 10
        xref_at = len(out)
        out += b"xref\n0 10\n0000000000 65535 f \n"
        for num in range(1, 10):
            if num in offsets:
                out += b"%010d 00000 n \n" % offsets[num]
            else:
                out += b"0000000000 65535 f \n"
        out += (b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R %s /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
                % (size, encrypt_entry, docid, docid, xref_at))
        return bytes(out)

    # an object stream holds the font and the info dictionary; its data is encrypted as a whole,
    # so the title is a plain string there
    info_in_stream = b"<< /Title (" + TITLE + b") >>"
    members = [(5, font), (6, info_in_stream)]
    header, body, position = b"", b"", 0
    for num, text in members:
        header += b"%d %d " % (num, position)
        body += text + b"\n"
        position += len(text) + 1
    objstm_data = zlib.compress(header + body)
    objects[10] = stream_object("/Type /ObjStm /N 2 /First %d /Filter /FlateDecode" % len(header),
                                encrypt_data(10, objstm_data))
    for num in sorted(objects):
        put(num, objects[num])
    xref_at = len(out)
    entries = {n: (1, offsets[n], 0) for n in offsets}
    entries[5] = (2, 10, 0)
    entries[6] = (2, 10, 1)
    entries[11] = (1, xref_at, 0)
    rows = b""
    for num in range(0, 12):
        kind, a, b = entries.get(num, (0, 0, 0 if num else 255))
        rows += struct.pack(">BLB", kind, a, b)
    out += b"11 0 obj\n" + stream_object(
        "/Type /XRef /Size 12 /W [1 4 1] /Root 1 0 R /Info 6 0 R %s /ID [<%s> <%s>]"
        % (encrypt_entry.decode("ascii"), docid.decode("ascii"), docid.decode("ascii")), rows
    ) + b"\nendobj\nstartxref\n%d\n%%%%EOF\n" % xref_at
    return bytes(out)


class LogCollector(logging.Handler):
    def __init__(self):
        logging.Handler.__init__(self, level=logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


class R6TestCase(unittest.TestCase):

    def open(self, data, password=""):
        return PDFDocument(io.BytesIO(data), password=password)

    def check_content(self, data, password="", encrypt_metadata=True, objstm=False, identity=True):
        doc = self.open(data, password)
        parser = doc.parser
        self.assertEqual(parser.locate_object(4, 0).stream, CONTENT)
        self.assertEqual(parser.locate_object(9, 0).stream, SECRET)
        self.assertEqual(parser.locate_object(8, 0).stream, METADATA)
        self.assertEqual(doc.metadata["Title"], TITLE.decode("ascii"))
        viewer = SimplePDFViewer(io.BytesIO(data), password=password)
        viewer.render()
        self.assertEqual("".join(viewer.canvas.strings), "Clear")
        return doc

    def logged(self, call):
        logger = logging.getLogger(LOGGER)
        collector = LogCollector()
        logger.addHandler(collector)
        try:
            call()
        finally:
            logger.removeHandler(collector)
        return [record.getMessage() for record in collector.records]


_UDATA = bytes(bytearray(range(48)))
_SALT = b"abcdefgh"
# (password, salt, udata, number of rounds, hash); computed offline with the literal writer
KAT = (
    (b"qwerty", _SALT, b"", 71, "27760ba0ca9aa04562b1e3081ea7d342dde9ccdcbc6a1bd58fe5be7aad710d5f"),
    (b"qwerty", _SALT, _UDATA, 66, "4455359661ad7b4e997843c3194b6e39882d7ba6989ab787b175010128c90c18"),
    (b"", _SALT, b"", 75, "eb81524a284f88d1f7e7b1a24864149ff2df303b44148ac467344ddd490c5cf3"),
    (b"owner-word", b"ovalsalt", _UDATA, 70, "b7c3351e872086694fbe9afc51918514939d04379e02f4ebe5758629b9349403"),
    # the first of "search-0", "search-1", ... that stops after the 64 mandatory rounds
    (b"search-1", _SALT, b"", 64, "33e0c1b6b225eb190d2f83bf9b922ccd521c0f7ca923053eb2cf7c6b58cc5b43"),
    # the one with most rounds among "search-0" to "search-299"
    (b"search-143", _SALT, b"", 95, "2b1196e1663dffc0971b199e8e0782589d40f87ae010ae9662b0a644f28b35b5"),
)


class KnownAnswerTests(R6TestCase):
    """Algorithm 2.B with fixed inputs; the expected values were computed offline."""

    def test_literal_writer_matches_the_constants(self):
        for word, salt, udata, rounds, expected in KAT:
            with self.subTest(word=word, udata=len(udata)):
                value, done = literal_hash_2b(word, salt, udata)
                self.assertEqual(done, rounds)
                self.assertEqual(value.hex(), expected)

    def test_handler_matches_the_constants(self):
        for word, salt, udata, rounds, expected in KAT:
            with self.subTest(word=word, udata=len(udata)):
                self.assertEqual(StandardSecurityHandlerV5.hash_2b(word, salt, udata).hex(), expected)

    def test_some_inputs_need_more_than_64_rounds(self):
        self.assertTrue(any(rounds > 64 for _, _, _, rounds, _ in KAT))
        self.assertTrue(any(rounds == 64 for _, _, _, rounds, _ in KAT))

    def test_handler_matches_the_writer_for_many_inputs(self):
        counts = set()
        for i in range(24):
            word = b"w" * (i % 7) + bytes(bytearray([i]))
            salt = bytes(bytearray((i + j) % 256 for j in range(8)))
            udata = bytes(bytearray(range(i, i + 48))) if i % 2 else b""
            value, rounds = literal_hash_2b(word, salt, udata)
            counts.add(rounds)
            self.assertEqual(StandardSecurityHandlerV5.hash_2b(word, salt, udata), value)
        self.assertTrue(any(rounds > 64 for rounds in counts), counts)


USER = b"user-word"
OWNER = b"owner-word"


class OpenTests(R6TestCase):

    def test_user_password(self):
        data = build_pdf(make_encryption_values(USER, OWNER))
        self.check_content(data, "user-word")
        self.check_content(data, b"user-word")

    def test_owner_password(self):
        data = build_pdf(make_encryption_values(USER, OWNER))
        self.check_content(data, "owner-word")
        self.check_content(data, b"owner-word")

    def test_user_and_owner_passwords_give_the_same_file_key(self):
        encrypt = self.encrypt_of(make_encryption_values(USER, OWNER))
        for password in (b"user-word", b"owner-word"):
            handler = security_handler_factory([String(FILE_ID)], encrypt, password)
            self.assertEqual(handler.key, FILE_KEY)
            self.assertEqual(handler.r, 6)

    def encrypt_of(self, values, **extra):
        encrypt = {"V": 5, "R": 6, "P": -4, "StmF": "StdCF", "StrF": "StdCF",
                   "CF": {"StdCF": {"CFM": "AESV3"}}}
        encrypt.update(values)
        encrypt.update(extra)
        return encrypt

    def test_empty_user_password(self):
        data = build_pdf(make_encryption_values(b"", OWNER))
        for password in ("", b"", None):
            self.check_content(data, password)
        self.check_content(data, "owner-word")
        self.assertEqual(self.open(data).header.version, "2.0")
        # the default needs no argument
        viewer = SimplePDFViewer(io.BytesIO(data))
        viewer.render()

    def test_wrong_password(self):
        data = build_pdf(make_encryption_values(USER, OWNER))
        for password in ("", None, "wrong", b"wrong", "user-wor", "user-word2", "USER-WORD"):
            with self.subTest(password=password):
                with self.assertRaises(InvalidPasswordError):
                    self.open(data, password)

    def test_owner_password_does_not_open_as_user_of_another_file(self):
        # the owner hash covers /U: a /U of another file does not validate
        values = make_encryption_values(USER, OWNER)
        other = make_encryption_values(USER, OWNER, user_salts=(b"xvalsalt", b"xkeysalt"))
        values["U"] = other["U"]
        values["UE"] = other["UE"]
        encrypt = self.encrypt_of(values)
        with self.assertRaises(InvalidPasswordError):
            security_handler_factory([String(FILE_ID)], encrypt, b"owner-word")
        self.assertEqual(security_handler_factory([String(FILE_ID)], encrypt, b"user-word").key, FILE_KEY)

    def test_composed_and_decomposed_passwords(self):
        nfc, nfd = u"caf\u00e9", u"cafe\u0301"
        data = build_pdf(make_encryption_values(prepare(nfc), OWNER))
        for password in (nfc, nfd, nfc.encode("utf-8")):
            with self.subTest(password=password):
                self.check_content(data, password)
        with self.assertRaises(InvalidPasswordError):
            self.open(data, nfd.encode("utf-8"))  # bytes are used as given
        with self.assertRaises(InvalidPasswordError):
            self.open(data, u"cafe")

    def test_non_ascii_owner_password(self):
        data = build_pdf(make_encryption_values(USER, prepare(u"\u0434\u0430")))
        self.check_content(data, u"\u0434\u0430")

    def test_password_the_writer_did_not_prepare(self):
        data = build_pdf(make_encryption_values(u"cafe\u0301".encode("utf-8"), OWNER))
        self.check_content(data, u"cafe\u0301")
        with self.assertRaises(InvalidPasswordError):
            self.open(data, u"caf\u00e9")

    def test_long_password_is_cut_to_127_bytes(self):
        word = b"x" * 127
        data = build_pdf(make_encryption_values(word, OWNER))
        self.check_content(data, word + b"yz")

    def test_encrypt_metadata_false(self):
        values = make_encryption_values(USER, OWNER, encrypt_metadata=False)
        data = build_pdf(values, encrypt_metadata=False)
        self.assertIn(METADATA, data)
        self.check_content(data, "user-word")
        messages = self.logged(lambda: self.open(data, "user-word"))
        self.assertEqual(messages, [])

    def test_metadata_is_encrypted_by_default(self):
        data = build_pdf(make_encryption_values(USER, OWNER))
        self.assertNotIn(METADATA, data)

    def test_object_streams_and_cross_reference_streams(self):
        data = build_pdf(make_encryption_values(USER, OWNER), xref_stream=True)
        self.assertNotIn(b"Helvetica", data)  # the object stream is compressed and encrypted
        doc = self.check_content(data, "user-word")
        self.assertEqual(doc.parser.locate_object(5, 0)["BaseFont"], "Helvetica")
        self.check_content(data, "owner-word")
        with self.assertRaises(InvalidPasswordError):
            self.open(data, "wrong")

    def test_cross_reference_stream_with_encrypt_metadata_false(self):
        data = build_pdf(make_encryption_values(USER, OWNER, encrypt_metadata=False),
                         encrypt_metadata=False, xref_stream=True)
        self.check_content(data, "user-word")

    def test_encrypt_dictionary_in_the_trailer(self):
        data = build_pdf(make_encryption_values(USER, OWNER), indirect_encrypt=False)
        self.check_content(data, "user-word")
        data = build_pdf(make_encryption_values(USER, OWNER), indirect_encrypt=False, xref_stream=True)
        self.check_content(data, "owner-word")

    def test_content_stream_with_the_default_crypt_filter(self):
        data = build_pdf(make_encryption_values(USER, OWNER), identity_stream=False)
        self.assertNotIn(CONTENT, data)
        self.check_content(data, "user-word")

    def test_identity_stream_stays_as_stored(self):
        data = build_pdf(make_encryption_values(USER, OWNER))
        self.assertIn(CONTENT, data)
        self.check_content(data, "user-word")

    def test_document_key_is_derived_once(self):
        data = build_pdf(make_encryption_values(USER, OWNER))
        calls = []
        original = StandardSecurityHandlerV5.hash_2b

        def counting(*args):
            calls.append(args)
            return original(*args)

        StandardSecurityHandlerV5.hash_2b = staticmethod(counting)
        try:
            doc = self.open(data, "user-word")
            opened = len(calls)
            for _ in range(3):
                for num in (4, 8, 9):
                    doc.parser.locate_object(num, 0)
            self.assertEqual(len(calls), opened)
        finally:
            StandardSecurityHandlerV5.hash_2b = staticmethod(original)
        # owner check (1), user check (1), key (1)
        self.assertEqual(opened, 3)


class PermsTests(R6TestCase):

    def open_logged(self, perms, **kwargs):
        values = make_encryption_values(USER, OWNER, perms=perms, **kwargs)
        data = build_pdf(values, **{k: v for k, v in kwargs.items() if k == "encrypt_metadata"})
        messages = self.logged(lambda: self.check_content(data, "user-word"))
        return data, messages

    def test_valid_perms_do_not_log(self):
        self.assertEqual(self.open_logged("valid")[1], [])
        self.assertEqual(self.open_logged("valid", encrypt_metadata=False)[1], [])

    def test_wrong_perms_log_a_warning_and_open(self):
        for perms in ("marker", "permissions", "metadata", "missing"):
            with self.subTest(perms=perms):
                _, messages = self.open_logged(perms)
                # one warning for each of the two documents that the check opens
                self.assertEqual(len(messages), 2)
                for message in messages:
                    self.assertIn("/Perms", message)

    def test_perms_of_the_wrong_length_log_a_warning(self):
        values = make_encryption_values(USER, OWNER)
        values["Perms"] = values["Perms"][:12]
        data = build_pdf(values)
        messages = self.logged(lambda: self.open(data, "user-word"))
        self.assertEqual(len(messages), 1)

    def test_perms_that_are_not_hex_log_a_warning(self):
        values = make_encryption_values(USER, OWNER)
        encrypt = {"V": 5, "R": 6, "P": -4, "StmF": "StdCF", "StrF": "StdCF",
                   "CF": {"StdCF": {"CFM": "AESV3"}}}
        encrypt.update(values)
        for bad in ("zz" * 16, "abc"):
            encrypt["Perms"] = bad
            messages = self.logged(lambda: security_handler_factory([String(FILE_ID)], encrypt, "user-word"))
            self.assertEqual(len(messages), 1)

    def test_wrong_perms_never_replace_the_password_check(self):
        values = make_encryption_values(USER, OWNER, perms="marker")
        data = build_pdf(values)
        with self.assertRaises(InvalidPasswordError):
            self.open(data, "wrong")

    def test_perms_do_not_log_secrets(self):
        _, messages = self.open_logged("marker")
        key_hex = FILE_KEY.hex()
        for message in messages:
            self.assertNotIn(key_hex, message)
            self.assertNotIn("user-word", message)


class InvalidDictionaryTests(R6TestCase):

    def assertInvalid(self, data, password="user-word"):
        with self.assertRaises(EncryptionException) as caught:
            self.open(data, password)
        self.assertNotIsInstance(caught.exception, InvalidPasswordError)
        self.assertNotIsInstance(caught.exception, UnsupportedEncryptionError)

    def test_truncated_ue_and_oe(self):
        for name, size in (("UE", 16), ("UE", 20), ("UE", 0), ("OE", 16), ("OE", 31)):
            with self.subTest(name=name, size=size):
                values = make_encryption_values(USER, OWNER)
                values[name] = values[name][:size]
                data = build_pdf(values)
                for password in ("user-word", "owner-word", "wrong"):
                    self.assertInvalid(data, password)

    def test_truncated_u_and_o(self):
        for name in ("U", "O"):
            with self.subTest(name=name):
                values = make_encryption_values(USER, OWNER)
                values[name] = values[name][:40]
                self.assertInvalid(build_pdf(values))

    def test_missing_entries(self):
        for name in ("UE", "OE", "U", "O"):
            with self.subTest(name=name):
                values = make_encryption_values(USER, OWNER)
                del values[name]
                self.assertInvalid(build_pdf(values))

    def test_revision_5_truncated_ue_is_not_used_as_a_short_key(self):
        from .test_encrypted_sample import _aesv3_dictionary
        encrypt = _aesv3_dictionary()
        encrypt["UE"] = encrypt["UE"][:16]
        with self.assertRaises(EncryptionException) as caught:
            security_handler_factory([String(b"")], encrypt, b"qwerty")
        self.assertNotIsInstance(caught.exception, InvalidPasswordError)

    def test_unsupported_revisions(self):
        for revision in (7, 0, 1):
            with self.subTest(revision=revision):
                data = build_pdf(make_encryption_values(USER, OWNER), revision=revision)
                with self.assertRaises(UnsupportedEncryptionError):
                    self.open(data, "user-word")

    def test_unsupported_crypt_filter_method(self):
        encrypt = {"V": 5, "R": 6, "P": -4, "StmF": "StdCF", "StrF": "StdCF",
                   "CF": {"StdCF": {"CFM": "AESV4"}}}
        encrypt.update(make_encryption_values(USER, OWNER))
        with self.assertRaises(UnsupportedEncryptionError):
            security_handler_factory([String(FILE_ID)], encrypt, b"user-word")


class HandlerTests(R6TestCase):

    def test_strings_and_streams_are_decrypted_with_the_file_key(self):
        encrypt = {"V": 5, "R": 6, "P": -4, "StmF": "StdCF", "StrF": "StdCF",
                   "CF": {"StdCF": {"CFM": "AESV3"}}}
        encrypt.update(make_encryption_values(USER, OWNER))
        handler = security_handler_factory([String(FILE_ID)], encrypt, "user-word")
        for num in (1, 77):
            data = encrypt_data(num, b"plain text")
            self.assertEqual(handler.decrypt(IndirectObject(num, 0, String(data))), b"plain text")
            self.assertEqual(handler.decrypt(IndirectObject(num, 0, HexString(data.hex()))), b"plain text")
            stream = Stream(Dictionary(Length=len(data)), data)
            self.assertEqual(handler.decrypt(IndirectObject(num, 0, stream)).val.stream, b"plain text")

    def test_oe_and_ue_as_hex_strings(self):
        values = make_encryption_values(USER, OWNER)
        encrypt = {"V": 5, "R": 6, "P": -4, "StmF": "StdCF", "StrF": "StdCF",
                   "CF": {"StdCF": {"CFM": "AESV3"}}}
        for name, value in values.items():
            encrypt[name] = HexString(value.hex())
        self.assertEqual(security_handler_factory([String(FILE_ID)], encrypt, "owner-word").key, FILE_KEY)

    def test_unsigned_permissions_in_perms(self):
        values = make_encryption_values(USER, OWNER)
        encrypt = {"V": 5, "R": 6, "P": 4294967292, "StmF": "StdCF", "StrF": "StdCF",
                   "CF": {"StdCF": {"CFM": "AESV3"}}}
        encrypt.update(values)
        messages = self.logged(lambda: security_handler_factory([String(FILE_ID)], encrypt, "user-word"))
        self.assertEqual(messages, [])


class CommandLineTests(R6TestCase):

    def run_cli(self, argv):
        import sys
        from io import StringIO
        from unittest.mock import patch
        from . import cli
        stdout, stderr = StringIO(), StringIO()
        with patch.object(sys, "stdout", stdout), patch.object(sys, "stderr", stderr):
            status = cli.main(argv)
        return cli, status, stdout.getvalue(), stderr.getvalue()

    def test_revision_6_file_opens_with_the_password_options(self):
        import json
        import os
        import tempfile
        data = build_pdf(make_encryption_values(USER, OWNER))
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "r6.pdf")
            with open(path, "wb") as target:
                target.write(data)
            cli, status, output, error = self.run_cli(["--json", "--password", "owner-word", path])
            self.assertEqual((status, error), (0, ""))
            self.assertEqual(json.loads(output)["document"]["pdf_version"], "2.0")
            cli, status, output, error = self.run_cli(["--password", "wrong-word", path])
            self.assertEqual(status, cli.EXIT_ENCRYPTED)
            self.assertIn("password is incorrect", error)
            self.assertNotIn("wrong-word", error)
            cli, status, output, error = self.run_cli([path])
            self.assertEqual(status, cli.EXIT_ENCRYPTED)

    def test_unsupported_revision_exits_with_the_encrypted_status(self):
        import os
        import tempfile
        data = build_pdf(make_encryption_values(USER, OWNER), revision=7)
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "r7.pdf")
            with open(path, "wb") as target:
                target.write(data)
            cli, status, output, error = self.run_cli(["--password", "user-word", path])
            self.assertEqual(status, cli.EXIT_ENCRYPTED)
            self.assertNotIn("user-word", error)


if __name__ == "__main__":
    unittest.main()
