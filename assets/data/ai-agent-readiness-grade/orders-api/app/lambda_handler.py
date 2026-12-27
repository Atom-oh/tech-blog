"""AWS Lambda entry point behind API Gateway."""
import json
import os
import uuid

import boto3
from botocore.config import Config

from . import core
from .store import Dynamo

CONFIG = Config(connect_timeout=2, read_timeout=3, retries={"mode": "standard", "max_attempts": 3})
STORE = Dynamo(boto3.resource("dynamodb", config=CONFIG).Table(os.environ["TABLE"]))
S3 = boto3.client("s3", config=CONFIG)


def log(entry):
    print(json.dumps(entry))


def audit(entry):  # the bucket has Object Lock, so an entry cannot be changed or removed during retention
    S3.put_object(Bucket=os.environ["AUDIT_BUCKET"], Key=f"{entry['at'][:10]}/{entry['request_id']}-{uuid.uuid4().hex}.json",
                  Body=json.dumps(entry).encode(), ChecksumAlgorithm="SHA256")


def handler(event, _context):
    status, headers, body = core.handle(STORE, audit, log, event["httpMethod"], event["path"], event.get("queryStringParameters"),
                                        event.get("headers"), event.get("body"))
    return {"statusCode": status, "headers": headers, "body": body}
