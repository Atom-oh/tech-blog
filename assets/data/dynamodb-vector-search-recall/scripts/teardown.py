"""이 실험이 만든 테이블과 벡터 버킷만 지우고, 없어질 때까지 확인한다. Project 태그가 다르면 건드리지 않는다."""
import sys, time
import boto3
from botocore.exceptions import ClientError
from lab import BUCKET, REGION, S3IDX, TABLE, TAG, check_account, now

GONE = {"ResourceNotFoundException", "NotFoundException"}


def missing(f, **kw):
    """'없음' 응답만 없는 것으로 본다. 권한 오류 같은 다른 실패는 그대로 올린다."""
    try: return f(**kw), False
    except ClientError as e:
        if e.response["Error"]["Code"] in GONE: return None, True
        raise


def wait_gone(what, f, **kw):
    for _ in range(120):
        if missing(f, **kw)[1]: print(now(), what, "없음 확인"); return
        time.sleep(5)
    sys.exit(f"{what}: 10분이 지나도 남아 있습니다")


def main():
    check_account()
    ddb, s3v = boto3.client("dynamodb", region_name=REGION), boto3.client("s3vectors", region_name=REGION); left = []
    t, gone = missing(ddb.describe_table, TableName=TABLE)
    if not gone:
        tags = {x["Key"]: x["Value"] for x in ddb.list_tags_of_resource(ResourceArn=t["Table"]["TableArn"])["Tags"]}
        if tags.get("Project") != TAG["Project"]: left.append(TABLE)
        else: ddb.delete_table(TableName=TABLE); print(now(), "테이블 삭제 요청", TABLE)
    if TABLE not in left: wait_gone("DynamoDB 테이블과 벡터 인덱스", ddb.describe_table, TableName=TABLE)
    b, gone = missing(s3v.get_vector_bucket, vectorBucketName=BUCKET)
    if not gone:
        tags = s3v.list_tags_for_resource(resourceArn=b["vectorBucket"]["vectorBucketArn"])["tags"]
        if tags.get("Project") != TAG["Project"]: left.append(BUCKET)
        else:
            missing(s3v.delete_index, vectorBucketName=BUCKET, indexName=S3IDX); wait_gone("S3 벡터 인덱스", s3v.get_index, vectorBucketName=BUCKET, indexName=S3IDX)
            missing(s3v.delete_vector_bucket, vectorBucketName=BUCKET); print(now(), "벡터 버킷 삭제 요청", BUCKET)
    if BUCKET not in left: wait_gone("S3 벡터 버킷", s3v.get_vector_bucket, vectorBucketName=BUCKET)
    if left: sys.exit("태그가 달라 지우지 않음: " + ", ".join(left))


if __name__ == "__main__": main()
