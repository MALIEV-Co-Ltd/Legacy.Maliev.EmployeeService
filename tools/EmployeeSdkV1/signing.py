"""NuGet v1 signed content and primary CMS integrity. Never establish signer or issuer trust."""
import base64
import ctypes as ct
from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import stat
import struct
import zipfile

from tools.EmployeeExecutionV1.budget import canonical, digest, require
from tools.EmployeeExecutionV1.material_files import relative
from tools.EmployeeExecutionV1.worker_evidence import PUBLIC
from tools.EmployeeExecutionV1.worker_restore import _metadata
from tools.EmployeeProtectedReceiptV2 import preflight as p

# This private offline profile is explicitly bound to its reviewed system verification library.
LIBRARY = Path('/usr/lib/x86_64-linux-gnu/libcrypto.so.3')
LIBRARY_SHA = '8ae56f0a9481280a68c19f59809cd242a07a91ad7142944d21a878221992244b'


@dataclass(frozen=True)
class PackageFact:
    package: str
    source: str
    archive_sha256: str
    content_sha512: str
    signature_sha256: str
    primary_certificate_sha256: str
    member_inventory_sha256: str


@dataclass(frozen=True)
class SignatureRecord:
    fact: PackageFact
    policy_sha256: str
    signature_proof_sha256: str
    source_proof_sha256: str


class PrimaryIntegrity:
    """OpenSSL's CMS APIs for the primary signature and embedded message only. No trust fallback."""
    def __init__(self):
        require(digest(p.read_file(LIBRARY, 16*p.MIB)) == LIBRARY_SHA, 'unknown CMS library')
        lib = ct.CDLL(str(LIBRARY))
        ptr, integer = ct.c_void_p, ct.c_int
        signatures = {
            'BIO_new_mem_buf':(ptr,ptr,integer), 'BIO_free':(integer,ptr),
            'BIO_ctrl_pending':(ct.c_size_t,ptr), 'BIO_read':(integer,ptr,ptr,integer),
            'BIO_free_all':(None,ptr), 'd2i_CMS_bio':(ptr,ptr,ptr),
            'CMS_ContentInfo_free':(None,ptr), 'CMS_is_detached':(integer,ptr),
            'CMS_get0_SignerInfos':(ptr,ptr), 'CMS_set1_signers_certs':(integer,ptr,ptr,ct.c_uint),
            'OPENSSL_sk_num':(integer,ptr), 'OPENSSL_sk_value':(ptr,ptr,integer),
            'CMS_signed_get_attr_count':(integer,ptr), 'CMS_SignerInfo_verify':(integer,ptr),
            'CMS_dataInit':(ptr,ptr,ptr), 'CMS_SignerInfo_verify_content':(integer,ptr,ptr),
            'CMS_SignerInfo_get0_algs':(None,ptr,ptr,ptr,ptr,ptr), 'EVP_sha256':(ptr,),
            'X509_digest':(integer,ptr,ptr,ptr,ptr),
        }
        for name,(result,*parameters) in signatures.items():
            operation = getattr(lib, name)
            operation.restype, operation.argtypes = result, parameters
        self.lib = lib

    def primary(self, message):
        """Return the verified embedded content and leaf fingerprint for attribution, never a trust verdict."""
        require(type(message) is bytes and 0 < len(message) < p.MIB, 'signature size')
        lib = self.lib
        encoded = ct.create_string_buffer(message)
        bio = lib.BIO_new_mem_buf(encoded, len(message))
        require(bio, 'CMS input')
        cms = chain = None
        try:
            cms = lib.d2i_CMS_bio(bio, None)
            require(cms and not lib.BIO_ctrl_pending(bio) and lib.CMS_is_detached(cms) == 0, 'embedded CMS')
            infos = lib.CMS_get0_SignerInfos(cms)
            require(infos and lib.OPENSSL_sk_num(infos) == 1 and lib.CMS_set1_signers_certs(cms,None,0) == 1,
                    'one embedded primary signer')
            signer = lib.OPENSSL_sk_value(infos,0)
            require(signer and lib.CMS_signed_get_attr_count(signer) > 0
                    and lib.CMS_SignerInfo_verify(signer) == 1, 'CMS signed attributes or signature')
            chain = lib.CMS_dataInit(cms,None)
            require(chain, 'CMS digest chain')
            block = ct.create_string_buffer(2048)
            count = lib.BIO_read(chain, block, len(block))
            require(0 < count < len(block), 'NuGet signed content')
            raw = block.raw[:count]
            require(lib.BIO_read(chain, block, len(block)) == 0
                    and lib.CMS_SignerInfo_verify_content(signer,chain) == 1, 'CMS content signature')
            leaf = ct.c_void_p()
            lib.CMS_SignerInfo_get0_algs(signer,None,ct.byref(leaf),None,None)
            result, length = ct.create_string_buffer(64), ct.c_uint()
            require(leaf and lib.X509_digest(leaf,lib.EVP_sha256(),result,ct.byref(length)) == 1
                    and length.value == 32, 'primary certificate digest')
            return raw, result.raw[:32].hex()
        finally:
            if chain:
                lib.BIO_free_all(chain)
            if cms:
                lib.CMS_ContentInfo_free(cms)
            lib.BIO_free(bio)


def signed_payload(raw, z, content_sha512, verifier):
    # NuGet signing specification v1. Remove the final signature's two ZIP records from the hash
    # view in memory, and account for the resulting central-directory count, offset and length.
    rows = z.infolist()
    require(rows and rows[-1].filename == '.signature.p7s' and not z.comment, 'sole terminal signature')
    signature = rows[-1]
    n, end, central = len(rows), len(raw)-22, z.start_dir
    require(max(i.header_offset for i in rows) == signature.header_offset
            and struct.unpack_from('<4s4H2IH',raw,end) ==
            (b'PK\x05\x06',0,0,n,n,end-central,central,0), 'signed ZIP directory')
    pos = central
    for entry in rows:
        start = pos
        header = struct.unpack_from('<4s6H3I5H2I',raw,pos)
        require(header[0] == b'PK\x01\x02' and header[-1] == entry.header_offset, 'ZIP index')
        pos += 46 + sum(header[10:13])
    require(pos == end, 'ZIP size')
    trailer = struct.pack('<4s4H2IH',b'PK\x05\x06',0,0,n-1,n-1,start-central,signature.header_offset,0)
    algorithms = (hashlib.sha256(), hashlib.sha384(), hashlib.sha512())
    for h in algorithms:
        h.update(memoryview(raw)[:signature.header_offset])
        h.update(memoryview(raw)[central:start])
        h.update(trailer)
    require(algorithms[-1].digest() == base64.b64decode(content_sha512,validate=True), 'NuGet content hash')
    message = z.read(signature)
    signed, leaf = verifier.primary(message)
    matches = [b'Version:1\n\n2.16.840.1.101.3.4.2.' + str(i).encode() + b'-Hash:' +
               base64.b64encode(h.digest()) + b'\n\n' for i,h in enumerate(algorithms,1)]
    require(signed in matches, 'primary signature covers a different NuGet content hash')
    return digest(message), leaf


def archive_fact(packages, identity, expected, verifier):
    key = relative(identity.lower())
    root = packages / key
    filename = key.replace('/','.') + '.nupkg'
    raw = p.read_file(root / filename,64*p.MIB)
    body = hashlib.sha512(raw).digest()
    require(digest(raw) == expected['sha256'] and len(raw) == expected['bytes'] and body.hex() == expected['sha512']
            and base64.b64decode(p.read_file(root / (filename+'.sha512'),512).strip(),validate=True) == body,
            'package archive digest or sidecar')
    require(_metadata(root) == dict(version=2,contentHash=expected['content'],source=PUBLIC), 'source policy')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows = z.infolist()
        require(len(rows) == len(set(z.namelist())) and 1 < len(rows) < 4096, 'package index')
        sig,leaf = signed_payload(raw,z,expected['content'],verifier)
        files = {}
        for row in rows:
            name = relative(row.filename)
            require(name == row.orig_filename and not row.is_dir() and not row.flag_bits & 1
                    and not stat.S_ISLNK(row.external_attr >> 16) and row.file_size <= 128*p.MIB, 'package member')
            files[name] = digest(z.read(row))
    return PackageFact(identity, PUBLIC, expected['sha256'], expected['content'], sig, leaf,
                       digest(canonical(files))), files
