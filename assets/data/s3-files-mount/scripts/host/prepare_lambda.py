#!/usr/bin/env python3
"""Lambda가 읽을 1GiB 파일들. 하나를 올리고 나머지는 S3 안에서 복사한다. 사용법: prepare_lambda.py <벌 수>"""
import os, sys, zlib
from io import BytesIO
from common import *
data = os.urandom(1 << 30)
s3.upload_fileobj(BytesIO(data), BUCKET, "lambda/full-0.bin")
s3.put_object(Bucket=BUCKET, Key="lambda/warm.bin", Body=b"warm")
for k in [f"lambda/{w}-{i}.bin" for w in ("full", "part", "eight") for i in range(int(sys.argv[1]))]:
    if k != "lambda/full-0.bin":
        s3.copy({"Bucket": BUCKET, "Key": "lambda/full-0.bin"}, BUCKET, k)
out(crc=zlib.crc32(data), bytes=len(data), files=3 * int(sys.argv[1]))
