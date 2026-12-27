import boto3

ddb = boto3.client("dynamodb", region_name="ap-northeast-2")
ddb.update_table(
    TableName="re-20-articles",
    AttributeDefinitions=[
        {"AttributeName": "id", "AttributeType": "S"},
        {"AttributeName": "grp", "AttributeType": "S"},
    ],
    VectorIndexUpdates=[{"Create": {
        "IndexName": "by-grp-2",
        "VectorAttribute": {"AttributeName": "emb"},
        "SearchSchema": [{"AttributeName": "grp", "SearchSchemaElementType": "HASH"}],
        "Projection": {"ProjectionType": "KEYS_ONLY"},
        "Dimensions": 1024,
        "DistanceFunction": "COSINE",
    }}],
)
