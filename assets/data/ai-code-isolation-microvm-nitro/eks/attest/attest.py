"""Inside a pod: ask the NSM for an attestation document, then try kms:Decrypt with and without it.
attested_recipient.py comes from aws-samples/sample-eks-nitro-sandbox (MIT-0)."""
import base64, json, os, platform, secrets, sys
import boto3, cbor2
from botocore.exceptions import ClientError

def log(*a):
    print(*a, flush=True)

log("RUNTIME", os.environ.get("RUNTIME_LABEL"), "kernel", platform.release(),
    "boot_id", open("/proc/sys/kernel/random/boot_id").read().strip())
have_nsm = os.path.exists("/dev/nsm")
log("NSM_DEVICE", have_nsm)
if have_nsm:
    from attested_recipient import AttestedRecipient, _request_attestation
    doc = _request_attestation(None)
    _, _, payload, _ = cbor2.loads(doc)
    body = cbor2.loads(payload)
    pcrs = {i: v.hex() for i, v in sorted(body["pcrs"].items()) if any(v)}
    log("ATTESTATION module_id", body["module_id"], "digest", body["digest"],
        "nonzero_pcrs", json.dumps(pcrs))
    log("DOC", base64.b64encode(doc).decode())

kms = boto3.client("kms", region_name=os.environ["AWS_REGION"])
blob = base64.b64decode(os.environ["CIPHERTEXT_B64"])
try:
    kms.decrypt(CiphertextBlob=blob)
    log("DECRYPT_NO_ATTESTATION", "SUCCEEDED")
except ClientError as e:
    log("DECRYPT_NO_ATTESTATION", e.response["Error"]["Code"])
if have_nsm:
    try:
        with AttestedRecipient() as r:
            resp = kms.decrypt(CiphertextBlob=blob, Recipient=r.kms_recipient)
            log("DECRYPT_WITH_ATTESTATION", "SUCCEEDED plaintext=", r.unwrap(resp["CiphertextForRecipient"]).decode())
    except ClientError as e:
        log("DECRYPT_WITH_ATTESTATION", e.response["Error"]["Code"])
log("DONE")
