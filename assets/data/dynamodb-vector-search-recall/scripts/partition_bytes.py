"""같은 설정으로 두 번 만든 파티션 키 인덱스(by-grp, by-grp-2)의 반환 개수와 처리 바이트를 견준다. 질문은 저장된 문단 하나."""
import boto3
from lab import REGION, TABLE

ddb = boto3.client("dynamodb", region_name=REGION); item = ddb.scan(TableName=TABLE, Limit=1)["Items"][0]


def q(index, grp=None):
    cond = dict(SearchConditionExpression="grp = :g", ExpressionAttributeValues={":g": {"S": grp}}) if grp else {}
    r = ddb.search_vectors(TableName=TABLE, IndexName=index, TopK=10, SearchVector=item["emb"]["L"], ReturnConsumedCapacity="TOTAL", **cond)
    return len(r["SearchResults"]), int(r["ConsumedCapacity"]["VectorSearchRequestBytes"])


for g in ("g5", "g100", "g1k", "g10k", "g50k"): print(g, "by-grp", [q("by-grp", g) for _ in range(3)], "by-grp-2", [q("by-grp-2", g) for _ in range(3)])
print("필터 없음 all", [q("all") for _ in range(3)], "all-late", [q("all-late") for _ in range(3)])
