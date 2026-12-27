import boto3

ddb = boto3.client("dynamodb", region_name="ap-northeast-2")
TABLE, GROUP = "re-20-articles", "g5"          # g5는 저장한 10만 개 중 5개에만 붙인 값

# 저장된 문단 하나를 질문으로 쓴다
item = ddb.scan(TableName=TABLE, Limit=1)["Items"][0]

for index in ("all", "by-grp"):                # 인라인 필터 인덱스, 파티션 키 인덱스
    r = ddb.search_vectors(
        TableName=TABLE, IndexName=index, TopK=10,
        SearchVector=item["emb"]["L"],
        SearchConditionExpression="grp = :g",
        ExpressionAttributeValues={":g": {"S": GROUP}},
        ReturnConsumedCapacity="TOTAL",
    )
    size = r["ConsumedCapacity"]["VectorSearchRequestBytes"]
    print(f"{index}: {len(r['SearchResults'])}개, {size:,.0f}바이트")
