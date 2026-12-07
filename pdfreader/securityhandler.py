# Derived in part from https://github.com/euske/pdfminer/blob/df53c8ed539760b5318d9da5f23b14f7d158710a/pdfminer/pdfdocument.py
# (MIT License, Copyright Yusuke Shinyama; the notice is in THIRD-PARTY-NOTICES)

import logging
import struct
import unicodedata

from hashlib import md5

from Crypto.Cipher import ARC4, AES
from Crypto.Hash import SHA256, SHA384, SHA512

from .exceptions import (
    EncryptionException,
    InvalidEncryptionObjectError,
    InvalidPasswordError,
    UnsupportedEncryptionError,
)
from .types.native import HexString, IndirectReference, Stream, String

log = logging.getLogger(__name__)


def _strip_pkcs7(data):
    """ Removes PKCS#7 padding (ISO 32000-1, 7.6.2) from AES-CBC decrypted data.

        Data is left unchanged when the padding is not valid, so slightly broken files keep working.
    """
    if data and len(data) % 16 == 0:
        n = bytearray(data[-1:])[0]
        if 1 <= n <= 16 and data[-n:] == data[-1:] * n:
            return data[:-n]
    return data


def _aes_cbc_decrypt(key, data):
    """ Decrypts a stream or string stored as ``IV + AES-CBC ciphertext`` (ISO 32000-1, 7.6.2).

        Writers differ in how they encode empty content, and damaged files are not rare, so the
        framing is read leniently instead of raising:

        * data shorter than the 16-byte IV (a zero-length stream is the common case) holds no
          ciphertext and decrypts to ``b''``; a warning is logged when such data is not empty;
        * a trailing partial block cannot be decrypted and is dropped with a warning.

        The padding is removed when valid (see :func:`_strip_pkcs7`). The key is never checked
        here: a wrong password is detected earlier, while the file key is derived.
    """
    if len(data) < 16:
        if data:
            log.warning("Encrypted data of %d bytes is shorter than the 16-byte AES IV, read as empty", len(data))
        return b''
    ciphertext = data[16:]
    partial = len(ciphertext) % 16
    if partial:
        log.warning("Encrypted data ends with a partial AES block of %d bytes, the block is dropped", partial)
        ciphertext = ciphertext[:len(ciphertext) - partial]
    if not ciphertext:
        return b''
    return _strip_pkcs7(AES.new(key, mode=AES.MODE_CBC, IV=data[:16]).decrypt(ciphertext))


def _hex_to_bytes(value):
    """ Hex strings (:class:`str`) become bytes; anything else is returned unchanged. """
    if isinstance(value, str):
        return bytes(bytearray.fromhex(value))
    return value


def _file_identifier(docid):
    """ First element of the trailer ``/ID`` array as bytes, ``b''`` when missing or empty.

        The array holds hex strings or literal strings (ISO 32000-1, 14.4).
    """
    first = docid[0] if docid else None
    if isinstance(first, str):
        return bytes(bytearray.fromhex(first))
    if isinstance(first, (bytes, bytearray)):
        return bytes(first)
    return b''


def normalize_password(password):
    """ Returns the password as bytes, the form the PDF algorithms work on.

        ``str`` is encoded as UTF-8, ``bytes`` is used as is and ``None`` means no password.
        Any other type raises :class:`TypeError`; a ``str`` that cannot be encoded raises :class:`ValueError`.

        This is the plain form. A security handler tries more encodings of a ``str`` password
        (see :func:`password_candidates`) before it reports a wrong password.
    """
    if password is None:
        return b''
    if isinstance(password, bytes):
        return password
    if isinstance(password, str):
        try:
            return password.encode('utf-8')
        except UnicodeEncodeError as error:
            raise ValueError(
                "password cannot be encoded as UTF-8; pass it as bytes instead"
            ) from error
    raise TypeError(
        "password must be str, bytes or None, not {}".format(type(password).__name__)
    )


_SASLPREP_SPACES = frozenset(
    u'\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a'
    u'\u202f\u205f\u3000'
)
# RFC 3454 B.1: code points that are mapped to nothing
_SASLPREP_DROPPED = frozenset(
    u'\u00ad\u034f\u1806\u180b\u180c\u180d\u200b\u200c\u200d\u2060\ufe00\ufe01\ufe02\ufe03'
    u'\ufe04\ufe05\ufe06\ufe07\ufe08\ufe09\ufe0a\ufe0b\ufe0c\ufe0d\ufe0e\ufe0f\ufeff'
)


def saslprep(text):
    """ Prepares a password the way RFC 4013 (SASLprep) does for ISO 32000-2 passwords.

        Non-ASCII spaces become a plain space, characters that are "mapped to nothing" are
        removed and the result is normalized with NFKC. The prohibited-character and
        bidirectional checks of the profile are not applied: a password that the profile would
        reject is still used, so no password is refused only because of its characters.
    """
    mapped = u''.join(
        u' ' if c in _SASLPREP_SPACES else c for c in text if c not in _SASLPREP_DROPPED
    )
    return unicodedata.normalize('NFKC', mapped)


def password_candidates(password, revision):
    """ Encodings of a password that are tried, in order, to open a file of the given revision.

        A ``bytes`` password is used exactly as given. A ``str`` password is encoded as the
        specification asks for the revision, then in the form that earlier releases used:

        * revisions 2 to 4 (ISO 32000-1, 7.6.3.3): Latin-1 (the part of PDFDocEncoding that
          writers use for passwords), then UTF-8;
        * revision 5: UTF-8 of the SASLprep form (RFC 4013, NFKC), then plain UTF-8, so
          a composed and a decomposed spelling of the same password both work.

        Encodings that are not possible (a character outside Latin-1) or equal to an earlier
        candidate are skipped. ``None`` means the empty password.

        :raises TypeError: for any other type
        :raises ValueError: for a ``str`` that cannot be encoded as UTF-8
    """
    plain = normalize_password(password)
    if not isinstance(password, str):
        return [plain]
    candidates = []
    if revision >= 5:
        candidates.append(saslprep(password).encode('utf-8'))
    else:
        try:
            candidates.append(password.encode('latin-1'))
        except UnicodeEncodeError:
            pass
    candidates.append(plain)
    return [c for i, c in enumerate(candidates) if c not in candidates[:i]]


def security_handler_factory(docid, encrypt, password=''):
    normalize_password(password)  # rejects unsupported types before the dictionary is read
    try:
        version = encrypt.get('V', 0)
        if version not in SECURITY_HANDLERS_BY_VERSION:
            raise UnsupportedEncryptionError(
                "PDF encryption version {} is not supported.".format(version),
                recovery_action="open the PDF with a supported encryption revision",
            )
        return SECURITY_HANDLERS_BY_VERSION[version](docid, encrypt, password)
    except EncryptionException:
        raise
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, struct.error) as error:
        # The password was normalized above, so these come from the dictionary
        # itself (a missing /CF, a non-dictionary entry, a short /O or /U, ...).
        raise EncryptionException(
            "The PDF encryption dictionary is invalid.",
            recovery_action="repair the encryption dictionary or use another PDF",
        ) from error


class StandardSecurityHandler(object):
    """ Standard security handler supporting versions 2 and 3

        :param docid: Array containing document ID. Comes in document's trailer.
        :param encrypt: 'Encrypt' dictionary containing encryption parameters. Comes in document's trailer.
        :param password: Password for encrypted PDF. Optional. Default ''.
    """

    #: contains first entry from document ID array
    docid = None
    #: 'Encrypt' dictionary containing encryption parameters
    encrypt = None
    #: document access password
    password = None

    PASSWORD_PADDING = b'(\xbfN^Nu\x8aAd\x00NV\xff\xfa\x01\x08..\x00\xb6\xd0h>\x80/\x0c\xa9\xfedSiz'
    supported_revisions = (2, 3)

    def __init__(self, docid, encrypt, password=''):
        self.docid = _file_identifier(docid)
        self.encrypt = encrypt
        self.password = normalize_password(password)
        self._given_password = password
        self.init()
        return

    def init(self):
        self.init_params()
        if self.r not in self.supported_revisions:
            raise UnsupportedEncryptionError(
                "PDF encryption revision {} is not supported.".format(self.r),
                recovery_action="open the PDF with a supported encryption revision",
            )
        self.init_key()
        return

    def init_params(self):
        self.v = self.encrypt.get('V', 0)
        self.r = self.encrypt['R']
        self.p = self.encrypt['P']
        self.o = self.encrypt['O']
        if isinstance(self.o, str):
            self.o = bytes(bytearray.fromhex(self.o))
        self.u = self.encrypt['U']
        if isinstance(self.u, str):
            self.u = bytes(bytearray.fromhex(self.u))
        self.length = self.encrypt.get('Length', 40)
        self.encrypt_metadata = True
        return

    def init_key(self):
        for candidate in password_candidates(self._given_password, self.r):
            key = self.authenticate(candidate)
            if key is not None:
                self.key = key
                self.password = candidate
                return
        raise InvalidPasswordError(
            "The PDF password is incorrect or access is not permitted.",
            recovery_action="check the password and document permissions",
        )

    def is_printable(self):
        return bool(self.p & 4)

    def is_modifiable(self):
        return bool(self.p & 8)

    def is_extractable(self):
        return bool(self.p & 16)

    def compute_u(self, key):
        if self.r == 2:
            # Algorithm 4: Computing the encryption dictionary's U (user password value). Revision 2.
            return ARC4.new(key).encrypt(self.PASSWORD_PADDING)  # b
        else:
            # self.r >= 3
            # Algorithm 5: Computing the encryption dictionary's U (user password value). Revision >=3.
            hash = md5(self.PASSWORD_PADDING)  # b
            hash.update(self.docid)  # c
            result = ARC4.new(key).encrypt(hash.digest())  # d
            for i in range(1, 20):  # e
                k = bytes((c ^ i) for c in key)
                result = ARC4.new(k).encrypt(result)
            result += b'\x00' * 16  # f
            return result

    def compute_encryption_key(self, password):
        # Algorithm 2: Computing an encryption key
        password = (password + self.PASSWORD_PADDING)[:32]  # a
        hash = md5(password)  # b
        hash.update(self.o)  # c
        # P is a signed 32-bit value, but writers also store it unsigned (4294967292)
        unsigned_p = self.p + 2 ** 32 if -2 ** 31 <= self.p < 0 else self.p
        hash.update(struct.pack('<L', unsigned_p))  # d
        hash.update(self.docid)  # e
        if self.r >= 4:
            if not self.encrypt_metadata:
                hash.update(b'\xff\xff\xff\xff') # f
        result = hash.digest() # g
        if self.r >= 3: # h
            n = self.length // 8
            for _ in range(50):
                result = md5(result[:n]).digest()
        else:
            n = 5 # i
        return result[:n] # i

    def authenticate(self, password):
        key = self.authenticate_user_password(password)
        if key is None:
            key = self.authenticate_owner_password(password)
        return key

    def authenticate_user_password(self, password):
        key = self.compute_encryption_key(password)
        if self.verify_encryption_key(key):
            return key

    def verify_encryption_key(self, key):
        # Algorithm 3.6
        u = self.compute_u(key)
        if self.r == 2:
            return u == self.u
        return u[:16] == self.u[:16]

    def authenticate_owner_password(self, password):
        # Algorithm 3.7
        password = (password + self.PASSWORD_PADDING)[:32]
        hash = md5(password)
        if self.r >= 3:
            for _ in range(50):
                hash = md5(hash.digest())
        n = 5
        if self.r >= 3:
            n = self.length // 8
        key = hash.digest()[:n]
        if self.r == 2:
            user_password = ARC4.new(key).decrypt(self.o)
        else:
            user_password = self.o
            for i in range(19, -1, -1):
                k = bytes((c ^ i) for c in key)
                user_password = ARC4.new(k).decrypt(user_password)
        return self.authenticate_user_password(user_password)

    def decrypt(self, obj):
        """
        Decrypts indirect objects: String, HexString, Stream

        :param obj: object to decrypt
        :type obj: :class:`~pdfreader.types.native.IndirectObject`

        :return:  :class:`~pdfreader.types.native.IndirectObject` containing decrypted data.
        """
        try:
            if isinstance(obj.val, Stream):
                obj.val.stream = self.decrypt_rc4(obj.num, obj.gen, obj.val.stream)
                obj.val.dictionary["Length"] = len(obj.val.stream)
            elif isinstance(obj.val, String):
                obj = String(self.decrypt_rc4(obj.num, obj.gen, obj.val))
            elif isinstance(obj.val, HexString):
                # ToDo: clarify if we need to convert String to HexString here
                obj = String(self.decrypt_rc4(obj.num, obj.gen, obj.val.to_bytes()))
            else:
                raise InvalidEncryptionObjectError(
                    "Cannot decrypt the referenced PDF object.",
                    object_ref=obj.id,
                    recovery_action="inspect the referenced object's PDF type",
                )
        except EncryptionException:
            raise
        except (KeyError, TypeError, UnicodeError, ValueError, struct.error) as error:
            raise InvalidEncryptionObjectError(
                "Cannot decrypt the referenced PDF object.",
                object_ref=obj.id,
                recovery_action="inspect the referenced object's PDF type",
            ) from error
        return obj

    def decrypt_rc4(self, num, gen, data):
        key = self.key + struct.pack('<L', num)[:3] + struct.pack('<L', gen)[:2]
        hash = md5(key)
        key = hash.digest()[:min(len(key), 16)]
        data = ARC4.new(key).decrypt(data)
        return data


class StandardSecurityHandlerV4(StandardSecurityHandler):
    """ Standard security handler supporting version 4

        :param docid: Array containing document ID. Comes in document's trailer.
        :param encrypt: 'Encrypt' dictionary containing encryption parameters. Comes in document's trailer.
        :param password: Password for encrypted PDF. Optional. Default ''.
    """

    #: contains first entry from document ID array
    docid = None
    #: 'Encrypt' dictionary containing encryption parameters
    encrypt = None
    #: document access password
    password = None

    supported_revisions = (4,)

    def init_params(self):
        super(StandardSecurityHandlerV4, self).init_params()
        self.length = 128
        self.cf = self.encrypt.get('CF')
        if self.cf is None:
            self.cf = {}
        # a missing /StmF or /StrF means Identity (ISO 32000-1, Table 20)
        self.stmf = self.encrypt.get('StmF', 'Identity')
        self.strf = self.encrypt.get('StrF', 'Identity')
        # /EFF: the crypt filter of embedded file streams that name none (ISO 32000-1, Table 20)
        self.eff = self.encrypt.get('EFF')
        self.encrypt_metadata = bool(self.encrypt.get('EncryptMetadata', True))
        self.cfm = {} # decryption methods
        for k, v in self.cf.items():
            if v['CFM'] == 'None':
                # the filter does not encrypt (ISO 32000-1, Table 25)
                self.cfm[k] = self.decrypt_identity
                continue
            f = self.get_cfm(v['CFM'])
            if f is None:
                raise UnsupportedEncryptionError(
                    "PDF crypt filter method {!r} is not supported.".format(v['CFM']),
                    filter=k,
                    recovery_action="open the PDF with a supported crypt filter",
                )
            self.cfm[k] = f
        self.cfm['Identity'] = self.decrypt_identity
        if self.strf not in self.cfm:
            raise UnsupportedEncryptionError(
                "PDF string encryption filter {!r} is not available.".format(self.strf),
                filter=self.strf,
                recovery_action="repair the encryption dictionary or use another PDF",
            )
        if self.stmf not in self.cfm:
            raise UnsupportedEncryptionError(
                "PDF stream encryption filter {!r} is not available.".format(self.stmf),
                filter=self.stmf,
                recovery_action="repair the encryption dictionary or use another PDF",
            )
        if self.eff is not None and not (isinstance(self.eff, str) and self.eff in self.cfm):
            # an unusable /EFF must not make a document that opened before unreadable
            log.warning("The embedded file crypt filter %r is not available; "
                        "embedded files use the stream filter %r", self.eff, self.stmf)
            self.eff = None

    def get_cfm(self, name):
        res = None
        if name == 'V2':
            res = self.decrypt_rc4
        elif name == 'AESV2':
            res = self.decrypt_aes128
        return res

    def decrypt(self, obj):
        """ Decrypts indirect objects: String, HexString, Stream

            :param obj: object to decrypt
            :type obj: :class:`~pdfreader.types.native.IndirectObject`

            :return:  :class:`~pdfreader.types.native.IndirectObject` containing decrypted data.
        """
        try:
            if isinstance(obj.val, Stream):
                if obj.val.Type != 'Metadata' or self.encrypt_metadata:
                    # metadata remains unchanged if EncryptMetadata is false
                    decryptor = self.cfm[self.stream_filter_name(obj.val)]
                    obj.val.stream = decryptor(obj.num, obj.gen, obj.val.stream)
                    obj.val.dictionary["Length"] = len(obj.val.stream)
            elif isinstance(obj.val, String):
                decryptor = self.cfm[self.strf]
                obj = String(decryptor(obj.num, obj.gen, obj.val))
            elif isinstance(obj.val, HexString):
                # ToDo: clarify if we need to convert String to HexString here
                decryptor = self.cfm[self.strf]
                obj = String(decryptor(obj.num, obj.gen, obj.val.to_bytes()))
            else:
                raise InvalidEncryptionObjectError(
                    "Cannot decrypt the referenced PDF object.",
                    object_ref=obj.id,
                    recovery_action="inspect the referenced object's PDF type",
                )
        except EncryptionException:
            raise
        except (KeyError, TypeError, UnicodeError, ValueError, struct.error) as error:
            raise InvalidEncryptionObjectError(
                "Cannot decrypt the referenced PDF object.",
                object_ref=obj.id,
                recovery_action="inspect the referenced object's PDF type",
            ) from error
        return obj

    def stream_filter_name(self, stream):
        """ Name of the crypt filter that protects the stream data.

            A stream with an explicit ``/Crypt`` filter uses the filter named in its
            ``/DecodeParms`` (``Identity`` when no name is given, ISO 32000-1, 7.4.10);
            an embedded file stream (``/Type /EmbeddedFile``) uses ``/EFF`` when the
            document has one; any other stream uses the document default ``/StmF``.
        """
        dictionary = stream.dictionary
        default = self.stmf
        if self.eff is not None and dictionary.get('Type') == 'EmbeddedFile':
            default = self.eff
        filters = dictionary.get('Filter')
        if isinstance(filters, str):
            filters = [filters]
        if isinstance(filters, list):
            for index, name in enumerate(filters):
                if name != 'Crypt':
                    continue
                params = dictionary.get('DecodeParms')
                if isinstance(params, list):
                    params = params[index] if index < len(params) else None
                if isinstance(params, dict):
                    return params.get('Name') or 'Identity'
                if isinstance(params, IndirectReference):
                    # not resolvable while the stream is read: keep decrypting
                    # with the document default rather than assume Identity
                    return default
                return 'Identity'
        return default

    def decrypt_identity(self, objid, genno, data):
        return data

    def decrypt_aes128(self, objid, genno, data):
        key = self.key + struct.pack('<L', objid)[:3] + struct.pack('<L', genno)[:2] + b'sAlT'
        hash = md5(key)
        key = hash.digest()[:min(len(key), 16)]
        return _aes_cbc_decrypt(key, data)


class StandardSecurityHandlerV5(StandardSecurityHandlerV4):
    """ Standard security handler supporting version 5: AES-256 with revision 6 (ISO 32000-2) and
        the deprecated revision 5 (Adobe extension)

        Both revisions differ in the password hash only: revision 5 uses SHA-256, revision 6 the
        iterated hash of ISO 32000-2, algorithm 2.B. The file key is derived once, when the document
        is opened.

        :param docid: Array containing document ID. Comes in document's trailer.
        :param encrypt: 'Encrypt' dictionary containing encryption parameters. Comes in document's trailer.
        :param password: Password for encrypted PDF. Optional. Default ''.
    """

    #: contains first entry from document ID array
    docid = None
    #: 'Encrypt' dictionary containing encryption parameters
    encrypt = None
    #: document access password
    password = None

    supported_revisions = (5, 6)

    def init_params(self):
        super(StandardSecurityHandlerV5, self).init_params()
        self.length = 256
        # /OE and /UE may be hex strings; /O and /U may carry more than the 48 defined bytes
        self.oe = _hex_to_bytes(self.encrypt['OE'])
        self.ue = _hex_to_bytes(self.encrypt['UE'])
        if self.r == 6:
            # shorter entries cannot hold the hash, the salts and the wrapped key
            if len(self.o) < 48 or len(self.u) < 48 or len(self.oe) < 32 or len(self.ue) < 32:
                raise EncryptionException(
                    "The PDF encryption dictionary is invalid.",
                    recovery_action="repair the encryption dictionary or use another PDF",
                )
        self.o = self.o[:48]
        self.u = self.u[:48]
        self.o_hash = self.o[:32]
        self.o_validation_salt = self.o[32:40]
        self.o_key_salt = self.o[40:]
        self.u_hash = self.u[:32]
        self.u_validation_salt = self.u[32:40]
        self.u_key_salt = self.u[40:]

    def get_cfm(self, name):
        if name == 'AESV3':
            return self.decrypt_aes256

    def init(self):
        super(StandardSecurityHandlerV5, self).init()
        if self.r == 6:
            self.check_perms()

    def authenticate(self, password):
        password = password[:127]
        if self.r == 6:
            return self.authenticate_r6(password)
        hash = SHA256.new(password)
        hash.update(self.o_validation_salt)
        hash.update(self.u)
        if hash.digest() == self.o_hash:
            hash = SHA256.new(password)
            hash.update(self.o_key_salt)
            hash.update(self.u)
            return self.unwrap_key(hash.digest(), self.oe)
        hash = SHA256.new(password)
        hash.update(self.u_validation_salt)
        if hash.digest() == self.u_hash:
            hash = SHA256.new(password)
            hash.update(self.u_key_salt)
            return self.unwrap_key(hash.digest(), self.ue)

    def authenticate_r6(self, password):
        """ Algorithms 2.A of ISO 32000-2: the owner password is checked first, then the user one.

            The hash of the owner password covers the 48 bytes of ``/U``, the user one does not.
        """
        if self.hash_2b(password, self.o_validation_salt, self.u) == self.o_hash:
            return self.unwrap_key(self.hash_2b(password, self.o_key_salt, self.u), self.oe)
        if self.hash_2b(password, self.u_validation_salt) == self.u_hash:
            return self.unwrap_key(self.hash_2b(password, self.u_key_salt), self.ue)

    @staticmethod
    def hash_2b(password, salt, udata=b''):
        """ Computes a hash: algorithm 2.B of ISO 32000-2 (7.6.4.3.4).

            :param password: password bytes, at most 127
            :param salt: 8-byte validation or key salt
            :param udata: the 48-byte ``/U`` value for an owner password, empty for a user one
            :return: 32 bytes
        """
        k = SHA256.new(password + salt + udata).digest()
        rounds = 0
        while True:
            k1 = (password + k + udata) * 64
            e = AES.new(k[:16], mode=AES.MODE_CBC, IV=k[16:32]).encrypt(k1)
            # the first 16 bytes as a big-endian number modulo 3; 256 = 1 (mod 3), so it is their sum
            algorithm = sum(bytearray(e[:16])) % 3
            k = (SHA256, SHA384, SHA512)[algorithm].new(e).digest()
            rounds += 1
            if rounds >= 64 and bytearray(e[-1:])[0] <= rounds - 32:
                return k[:32]

    @staticmethod
    def unwrap_key(intermediate_key, wrapped):
        """ Decrypts the file encryption key from ``/UE`` or ``/OE`` (AES-256-CBC, zero IV, no padding). """
        if len(wrapped) != 32:
            # a truncated /UE or /OE would otherwise give a key of another size
            raise EncryptionException(
                "The PDF encryption dictionary is invalid.",
                recovery_action="repair the encryption dictionary or use another PDF",
            )
        return AES.new(intermediate_key, mode=AES.MODE_CBC, IV=b'\x00' * 16).decrypt(wrapped)

    def check_perms(self):
        """ Compares /Perms (ISO 32000-2, algorithm 13) with the encryption dictionary.

            Writers get /Perms wrong, so a mismatch is only logged: the password check decides
            whether the file opens.
        """
        perms = self.encrypt.get('Perms')
        try:
            perms = _hex_to_bytes(perms) if perms is not None else None
        except ValueError:
            perms = None
        if not isinstance(perms, (bytes, bytearray)) or len(perms) != 16:
            log.warning("The /Perms entry of the encryption dictionary is missing or is not 16 bytes long")
            return
        plain = bytearray(AES.new(self.key, mode=AES.MODE_ECB).decrypt(bytes(perms)))
        if bytes(plain[9:12]) != b'adb':
            mismatch = "marker"
        elif bytes(plain[:4]) != struct.pack('<L', self.p & 0xffffffff):
            mismatch = "permissions"
        elif plain[8:9] != (b'T' if self.encrypt_metadata else b'F'):
            mismatch = "EncryptMetadata flag"
        else:
            return
        log.warning("The /Perms entry does not match the encryption dictionary (%s); the file is opened anyway",
                    mismatch)

    def decrypt(self, obj):
        """ Decrypts indirect objects: String, HexString, Stream

            :param obj: object to decrypt
            :type obj: :class:`~pdfreader.types.native.IndirectObject`

            :return:  :class:`~pdfreader.types.native.IndirectObject` containing decrypted data.
        """
        return super(StandardSecurityHandlerV5, self).decrypt(obj)

    def decrypt_aes256(self, objid, genno, data):
        return _aes_cbc_decrypt(self.key, data)


SECURITY_HANDLERS_BY_VERSION = {
    1: StandardSecurityHandler,
    2: StandardSecurityHandler,
    3: StandardSecurityHandler,
    4: StandardSecurityHandlerV4,
    5: StandardSecurityHandlerV5
}
