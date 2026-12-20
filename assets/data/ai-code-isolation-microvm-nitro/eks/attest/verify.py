"""On the workstation: verify an NSM attestation document (COSE_Sign1, ES384) up to the AWS Nitro root."""
import base64, hashlib, json, sys
import cbor2
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

doc = base64.b64decode(open(sys.argv[1]).read().strip())
root = x509.load_pem_x509_certificate(open(sys.argv[2], "rb").read())
protected, _, payload, sig = cbor2.loads(doc)
body = cbor2.loads(payload)
leaf = x509.load_der_x509_certificate(body["certificate"])
# COSE Sig_structure for Sign1: ["Signature1", protected, external_aad, payload]
to_be_signed = cbor2.dumps(["Signature1", protected, b"", payload])
r, s = int.from_bytes(sig[:48], "big"), int.from_bytes(sig[48:], "big")
leaf.public_key().verify(encode_dss_signature(r, s), to_be_signed, ec.ECDSA(hashes.SHA384()))
print("COSE signature: OK (leaf", leaf.subject.rfc4514_string()[:60], ")")
chain = [x509.load_der_x509_certificate(c) for c in body["cabundle"]]  # root first
assert chain[0].fingerprint(hashes.SHA256()) == root.fingerprint(hashes.SHA256()), "bundle root != AWS Nitro root"
certs = chain + [leaf]
for parent, child in zip(certs, certs[1:]):
    child.verify_directly_issued_by(parent)
print("certificate chain:", len(certs), "certs, root SHA-256", root.fingerprint(hashes.SHA256()).hex())
pcrs = {i: v.hex() for i, v in body["pcrs"].items() if any(v)}
print("module_id", body["module_id"], "timestamp", body["timestamp"])
print(json.dumps(pcrs, indent=1))
if len(sys.argv) > 3:
    print("PCR17 matches expected:", pcrs.get(17) == sys.argv[3].lower())
