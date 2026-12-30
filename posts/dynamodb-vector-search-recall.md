---
title: "DynamoDB 벡터 검색과 S3 Vectors의 선택 기준"
date: 2026-12-26
updated: 2026-12-27
order: 20
description: "비슷한 글 10개를 찾아 달라고 하면 진짜 가장 비슷한 10개가 올까요? 문단 10만 개를 DynamoDB와 S3 Vectors에 똑같이 넣고 정확도와 속도를 재고 비용을 계산해, 어느 쪽에 둘지 고르는 기준을 정리했습니다."
tags: dynamodb, s3, vector-search, ai, reinvent
---

# DynamoDB 벡터 검색과 S3 Vectors의 선택 기준

<p class="lead">벡터 검색은 빠르게 답하려고 저장된 벡터를 전부 비교하지 않고 일부만 살핍니다. <strong>그렇게 받은 10개 가운데 전부 비교했을 때의 상위 10개는 몇 개일까요?</strong> 이 비율을 <strong>recall</strong>이라고 부릅니다. 10개 중 9개가 맞으면 90%입니다. DynamoDB에 이미 데이터가 있다면 이 검색을 그 안에서 바로 할지, 벡터만 따로 담아 두고 찾는 저장소인 S3 Vectors로 옮길지 골라야 합니다. 문단 10만 개를 두 곳에 똑같이 넣어 정확도와 속도를 재고, 비용은 처리량과 서울 단가로 계산했습니다. 2026년 12월 26일 서울 리전의 결과입니다.</p>

<div class="callout warn"><strong>먼저 결론: 자주 찾으면 DynamoDB, 많이 쌓아 두고 가끔 찾으면 S3 Vectors</strong>이 실험에서는 DynamoDB가 더 정확하고(사람 질문의 recall 99.6%와 94.6%) 더 빨랐습니다(중앙값 11ms와 62ms). DynamoDB의 두 값은 벡터 1만 개일 때 만들어 10만 개로 키운 인덱스에서 쟀습니다. 비용은 재지 않고 계산했습니다. 벡터 100만 개라면 한 달 검색이 대략 <strong>16만~23만 번</strong>을 넘을 때부터 DynamoDB가 싸다고 추정하며, <a href="#cost">조건</a>에 따라 약 1만 4천 번까지 내려가거나 약 95만 번까지 올라갑니다. 100만 개까지는 S3 Vectors로 아끼는 돈이 한 달 3달러가 안 되니(추정) <strong>이미 DynamoDB에 있다면 그대로 두는 것도 좋습니다.</strong><br><br><strong>조건을 걸 때는 조심하세요.</strong> DynamoDB에서 "이 고객의 글만"처럼 좁은 조건은 인라인 필터 대신 <a href="#filter">파티션 키</a>로 거세요. 필터로는 10개를 다 돌려주지 못할 때가 많았습니다. S3 Vectors는 개수는 채웠지만 조건에 따라 recall이 크게 떨어졌습니다. 바로 고르려면 <a href="#choose">선택표</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [recall: 전부 비교한 답과 견준 비율](#recall)
2. [실험: 같은 문단 10만 개](#setup)
3. [정확도: 10개 중 몇 개가 맞았나](#accuracy)
4. [조건을 걸었을 때](#filter)
5. [속도와 새 글이 보이는 때](#speed)
6. [한 달 비용](#cost)
7. [어디에 둘까](#choose)
8. [내 데이터로 재기](#check)
9. [측정 범위와 한계](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="recall">1. recall: 전부 비교한 답과 견준 비율</h2>

컴퓨터는 글을 **임베딩**이라는 숫자 묶음(벡터)으로 바꿔 비교합니다. 뜻이 비슷한 글은 숫자도 가깝습니다. 가장 정확한 방법은 저장한 벡터를 전부 비교하는 것이지만, 수가 늘면 느리고 비쌉니다. 그래서 벡터 검색은 대개 가까울 법한 곳만 살핍니다. 이런 방식을 근사 최근접 이웃(ANN) 검색이라고 합니다. 빠른 대신 살피지 않은 곳에 있던 벡터를 놓칠 수 있습니다.

<figure class="diagram" id="fig-shelf">
  <a href="/assets/vsearch-shelf.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/vsearch-shelf-mobile.svg" width="360" height="1130">
    <img class="vsearch-figure" src="/assets/vsearch-shelf.svg" width="960" height="456" loading="lazy" alt="점 하나가 벡터 하나인 원리 그림. 1. 정답: 질문과 저장한 벡터를 전부 비교해 가장 가까운 10개를 고른다. 2. 벡터 검색: 가까울 법한 구역의 벡터만 비교해 10개를 받는다. 3. 채점: 받은 10개를 정답과 대조한다. 10개 중 9개가 맞으면 recall 90%다. 살피지 않은 구역에 있던 하나를 놓쳤고 그 자리에 더 먼 벡터가 들어왔다.">
  </picture></a>
  <figcaption>점의 위치는 원리를 보이려고 만든 예시입니다. 두 서비스가 안에서 벡터를 나누는 방식을 그린 것은 아닙니다. <a href="/assets/vsearch-shelf.svg">데스크톱 그림 확대</a> · <a href="/assets/vsearch-shelf-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

recall은 **전부 비교한 답과 얼마나 같은가**를 봅니다. 사람이 읽기에 좋은 답인지는 다른 문제입니다.

### 채점하는 코드

계산은 짧습니다. 8장에서 쓰는 [my_recall.py](/assets/data/dynamodb-vector-search-recall/scripts/my_recall.py)의 채점 부분입니다. `base`는 저장한 벡터 전부, `dist`는 질문과 그 벡터들의 거리, `found`는 서비스가 돌려준 항목의 번호입니다.

```python
    if fn == "COSINE": return 1 - base @ q / (np.linalg.norm(base, axis=1) * np.linalg.norm(q))
…
    d = dist.copy(); d[me] = np.inf; kth = np.partition(d, k - 1)[k - 1]
    return sum(d[i] <= kth + EPS for i in [i for i in dict.fromkeys(found) if i != me][:k]) / k
```

번호가 같은지가 아니라 **진짜 10번째보다 멀지 않은지**를 봅니다. 거리가 같은 문단이 여럿이면 어느 것을 돌려줘도 맞기 때문입니다. `EPS`는 0.000001입니다. 덜 돌려받아도 나누는 수는 그대로 `k`라서, 빠진 만큼 틀린 것이 됩니다. `me`는 질문으로 쓴 항목 자신입니다. 자기 자신은 언제나 1위라서 빼지 않으면 점수가 실제보다 높게 나옵니다.

<h2 id="setup">2. 실험: 같은 문단 10만 개</h2>

| 항목 | 이 실험에서 쓴 것 |
|---|---|
| 저장한 글 | 영어 위키백과 기사 2,492개에서 나온 문단 10만 개. 임베딩 모델 bge-m3, 숫자 1,024개 |
| 문단 질문 | 저장하지 않은 기사에서 뗀 문단 5,000개 |
| 사람 질문 | 공개 데이터 MIRACL의 질문 799개. 예: "When did the Berlin wall fall?" |
| 정답 | 10만 개를 전부 비교해 고른 10개. 10번째와 거리가 같으면(0.000001 이내) 맞은 것으로 침 |
| 거리 | 두 곳 모두 코사인 거리(두 벡터의 방향이 얼마나 다른가). 같은 숫자를 넣었는지 200개를 다시 읽어 확인 |
| S3 Vectors의 방식 | 인덱스 모드 `ENHANCED`. 2026년 9월 30일부터 만든 버킷의 기본값 |
| 돌려받은 것 | 문단의 ID와 거리만. 본문을 읽어 오는 시간과 비용은 빠져 있음 |
| 부르는 곳 | 같은 리전의 서버 한 대. 두 서비스를 번갈아 한 번에 하나씩 호출 |

두 서비스 모두 정식 출시된 기능만 썼습니다. DynamoDB 벡터 검색은 [2026년 8월](https://aws.amazon.com/about-aws/whats-new/2026/08/amazon-dynamodb-vector-search/)에, S3 Vectors는 [2025년 12월](https://aws.amazon.com/about-aws/whats-new/2025/12/amazon-s3-vectors-generally-available/)에 정식 출시됐습니다. 정답과 판정 기준은 [데이터를 넣기 전에 고정했습니다](/assets/data/dynamodb-vector-search-recall/plan.md). 도중에 바꾼 점은 같은 파일의 끝에 적었습니다.

<h2 id="accuracy">3. 정확도: 10개 중 몇 개가 맞았나</h2>

<figure class="diagram" id="fig-recall">
  <a href="/assets/vsearch-recall.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/vsearch-recall-mobile.svg" width="360" height="570">
    <img class="vsearch-figure" src="/assets/vsearch-recall.svg" width="960" height="388" loading="lazy" alt="문단으로 물었을 때: DynamoDB 99.4% 만점, recall 99.94%. S3 Vectors 75.3% 만점, recall 96.77%; 사람의 질문으로 물었을 때: DynamoDB 96.7% 만점, recall 99.61%. S3 Vectors 63.8% 만점, recall 94.59%.">
  </picture></a>
  <figcaption>직접 측정. "만점"은 10개를 모두 맞힌 질문입니다. <a href="/assets/vsearch-recall.svg">데스크톱 그림 확대</a> · <a href="/assets/vsearch-recall-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<div class="compact-table" markdown="1">

| 질문 | DynamoDB | S3 Vectors | 차이 |
|---|---|---|---|
| 문단 5,000개 | 99.94% | 96.77% | 3.16 |
| 사람 질문 799개 | 99.61% | 94.59% | 5.02 |

</div>

차이의 단위는 %포인트이고 반올림하기 전 값으로 계산했습니다. 질문을 다르게 뽑았을 때 차이가 들 범위(95% 구간)는 문단 2.98~3.35, 사람 질문 4.38~5.67입니다. 두 구간 모두 0과 떨어져 있어 우연으로 보기 어렵습니다. DynamoDB는 AWS가 발표한 "99%+ recall"과 맞았습니다. 다만 이 값은 벡터가 1만 개일 때 만든 인덱스를 10만 개로 키워 잰 것입니다. 데이터를 다 넣은 뒤 만든 인덱스에서는 조건 없는 검색을 재지 않았습니다. S3 Vectors도 평균으로는 10개 중 9개 이상을 맞혔습니다. 다만 사람 질문의 11%에서는 8개 이하였습니다. 놓치면 어떤 일이 생기는지 실제 질문 하나로 보겠습니다.

<figure class="diagram" id="fig-example">
  <a href="/assets/vsearch-example.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/vsearch-example-mobile.svg" width="360" height="546">
    <img class="vsearch-figure" src="/assets/vsearch-example.svg" width="960" height="562" loading="lazy" alt="질문은 베를린 장벽은 언제 무너졌나. 진짜 가까운 순서로 1위부터 10위까지 문단이 있다. DynamoDB는 10개를 모두 찾았다. S3 Vectors는 5위인 1987년 데이비드 보위의 공연을 놓치고 11위인 1988년 스프링스틴의 공연을 넣어 10개 중 9개를 맞혔다.">
  </picture></a>
  <figcaption>직접 측정. 문단 제목은 내용을 짧게 줄여 옮긴 것입니다. <a href="/assets/vsearch-example.svg">데스크톱 그림 확대</a> · <a href="/assets/vsearch-example-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

S3 Vectors가 문단 질문에서 잘못 넣은 답은 모두 **실제로 11~20위** 안에 있었습니다. 엉뚱한 글이 아니라 순위가 조금 뒤인 글입니다. 비슷한 상품 추천이라면 티가 나지 않을 수 있습니다.

평균만 보면 질문마다의 차이가 드러나지 않습니다. 사람 질문 799개를 맞힌 개수로 나누면 이렇습니다.

| 10개 중 맞힌 개수 | DynamoDB | S3 Vectors |
|---|---|---|
| 10개 | 773개 | 510개 |
| 9개 | 22개 | 201개 |
| 8개 | 3개 | 55개 |
| 7개 | 1개 | 20개 |
| 6개 이하 | 0개 | 13개 |

S3 Vectors에서 가장 나쁜 질문 2개는 3개만 맞혔습니다. 그래도 거리 차이는 작았습니다. 잘못 넣은 답은 진짜 10번째보다 코사인 거리로 0.002(중앙값) 멀었고, 가장 먼 것이 0.029였습니다. 10위 언저리에 거리가 비슷한 문단이 몰려 있으면 조금만 놓쳐도 recall이 낮아집니다.

하지만 **1위를 놓치면** 결과가 크게 달라질 수 있습니다. "Where did the Celtiberians live?"(켈트이베리아인은 어디에 살았나?)라는 질문의 1위는 켈트이베리아어가 쓰인 지역을 적은 문단입니다. S3 Vectors는 이 문단을 빠뜨렸고, 돌려준 10개 어디에도 켈트이베리아라는 말이 없었습니다. 1위를 놓친 것은 사람 질문 799개 중 28개(3.5%)였고, DynamoDB는 0개였습니다. 문단 질문 5,000개에서는 83개와 1개였습니다.

다만 이것은 **가장 가까운 문단**을 놓친 수이지 정답을 놓친 수가 아닙니다. 사람 질문은 이 문단들에 맞춰 만든 것이 아니어서, 10만 개 안에 답이 아예 없는 질문도 섞여 있습니다. 1위를 따로 센 것은 결과를 본 뒤에 더한 계산입니다. 답이 문단 하나에만 있는 문서 검색이라면 이 숫자를 먼저 보세요.

<h2 id="filter">4. 조건을 걸었을 때</h2>

실제 서비스는 "이 고객의 글 중에서"처럼 조건을 붙입니다. DynamoDB에는 두 가지 방법이 있습니다.

- **인라인 필터**: 전체를 찾아가면서 조건에 맞는 것만 고릅니다.
- **파티션 키**: 인덱스를 만들 때 고객 번호로 칸을 나누고, 그 칸 안에서만 찾습니다.

조건에 맞는 문단이 5개뿐일 때부터 5만 개일 때까지, 질문 1,000개씩 쟀습니다.

<figure class="diagram" id="fig-filter">
  <a href="/assets/vsearch-filter.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/vsearch-filter-mobile.svg" width="360" height="462">
    <img class="vsearch-figure" src="/assets/vsearch-filter.svg" width="960" height="480" loading="lazy" alt="10개를 달라고 했을 때. 맞는 문단 5개: 인라인 필터 평균 1.0개(recall 20.9%), 파티션 키 5.0개(recall 100%), S3 Vectors 5.0개(recall 100%). 맞는 문단 100개: 인라인 필터 평균 6.8개(recall 15.7%), 파티션 키 10.0개(recall 100%), S3 Vectors 10.0개(recall 79.2%). 맞는 문단 1,000개: 인라인 필터 평균 10.0개(recall 96.8%), 파티션 키 10.0개(recall 100%), S3 Vectors 10.0개(recall 88.8%). 맞는 문단 1만 개: 인라인 필터 평균 10.0개(recall 100%), 파티션 키 10.0개(recall 99.98%), S3 Vectors 10.0개(recall 94.6%). 맞는 문단 5만 개: 인라인 필터 평균 10.0개(recall 99.99%), 파티션 키 10.0개(recall 99.8%), S3 Vectors 10.0개(recall 96.1%).">
  </picture></a>
  <figcaption>직접 측정. 여기서 recall은 조건에 맞는 문단끼리 비교한 진짜 10개(5개뿐이면 5개) 중 찾은 비율입니다. 덜 돌려준 만큼은 틀린 것으로 셌습니다. <a href="/assets/vsearch-filter.svg">데스크톱 그림 확대</a> · <a href="/assets/vsearch-filter-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**인라인 필터는 조건이 좁으면 개수를 채우지 못했습니다.** 맞는 문단이 100개나 있어도 평균 6.8개만 돌려줬고, 진짜 10개 중에서는 평균 1.6개만 찾았습니다. 오류도 경고도 없습니다. 같은 조건을 파티션 키로 바꾸자 모두 찾았습니다. AWS의 [모범 사례](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchBestPractices.html)도 파티션 키로 범위를 좁히면 recall이 나아질 수 있다고 적습니다.

```python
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
```

```text
$ python compare_filter.py
all: 2개, 68,211바이트
by-grp: 5개, 25,150바이트
```

조건에 맞는 문단은 5개인데 인라인 필터는 2개만 찾았습니다. 파티션 키는 5개를 모두 찾았고, 요금을 정하는 처리량도 절반 아래였습니다. `TopK`는 돌려받을 개수입니다.

이 결과는 AWS의 설명과 다릅니다. 발표에서는 조건을 검색 도중에 적용하므로 [10개를 모두 돌려받는다](https://youtu.be/tC-V_edgPu0)는 취지로 설명했고, [문서](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchWorkingWith.html)는 조건에 맞는 항목만 살피며 그래도 최대 TopK개를 돌려준다고 적습니다. 혹시 제 설정 탓인지 두 가지를 더 쟀습니다. 데이터를 다 넣은 뒤 인덱스를 새로 만들어 보고, TopK도 100으로 늘려 봤습니다. 표는 돌려받은 개수의 평균입니다. "처음 인덱스"(`all`)는 벡터 1만 개일 때 만들어 10만 개로 키운 것이고, 마지막 열은 이 처음 인덱스에 100개를 달라고 했을 때입니다.

<div class="compact-table" markdown="1">

| 맞는 문단 | 처음 인덱스 | 새 인덱스 | 처음 인덱스,<br>TopK 100 |
|---|---|---|---|
| 5개 | 1.04개 | **0.06개** | 1.05개 |
| 100개 | 6.8개 | 4.6개 | 7.4개 |

</div>

"새 인덱스"는 데이터가 이미 있는 테이블에 인덱스를 더하는 경우로, 이 글을 읽는 분의 상황에 가장 가깝습니다. 맞는 문단이 5개일 때 질문 1,000개 중 944개가 **빈 답**을 받았습니다(인덱스 하나로 잰 결과). 이유는 서비스 안쪽이라 확인하지 못했습니다.

다만 응답에 적힌 처리량이 단서가 됩니다. 요금의 기준이 되는 이 숫자를 조건별로 늘어놓으면 두 방법이 다르게 움직입니다(질문 1,000개의 평균, 조건 없음은 5,000개의 평균).

| 맞는 문단 | 인라인 필터 | 파티션 키 |
|---|---|---|
| 5개 | 68,120바이트 | 25,150바이트 |
| 100개 | 68,617바이트 | 28,021바이트 |
| 1,000개 | 68,880바이트 | 41,616바이트 |
| 1만 개 | 68,890바이트 | 53,874바이트 |
| 5만 개 | 68,890바이트 | 64,744바이트 |
| 조건 없음 | 68,890바이트 | - |

**인라인 필터는 조건이 아무리 좁아도 조건이 없을 때와 거의 같은 양을 처리했습니다.** 10개를 못 채웠다고 더 살핀 흔적이 없습니다. 정해진 양을 살피고 그 안에서 조건에 맞는 것만 골랐다면 나올 모습이지만, 이것은 숫자에서 짐작한 것입니다. 파티션 키는 칸이 작을수록 덜 처리했고, 요금도 그만큼 줄어듭니다. 다만 가장 작은 칸의 값은 인덱스마다 크게 다를 수 있습니다. 같은 설정으로 한 번 더 만든 인덱스에서 5개짜리 칸은 9,903바이트였습니다. 나머지 칸은 같거나 비슷했습니다([질문 하나로 확인](/assets/data/dynamodb-vector-search-recall/measured/partition-bytes.txt)).

그래서 응답의 두 값을 함께 기록해 두면 좋습니다. `SearchResults`의 개수가 `TopK`보다 적은데 `VectorSearchRequestBytes`는 평소와 같다면 이 상황을 의심할 수 있습니다. 조건에 맞는 항목이 정말 그만큼뿐인지는 이 숫자로 알 수 없으니 따로 세야 합니다.

조건이 좁은 것만 문제는 아니었습니다. 맞는 문단이 1,000개쯤 있어도 **질문과 동떨어진 주제**로 한정하면 recall이 49.4%로 떨어졌습니다. 질문 1,000개 중 103개는 10개를 채우지 못했고, 35개는 빈 답이었습니다. 이것도 1만 개에서 키운 인덱스의 값입니다. 데이터를 다 넣은 뒤 만든 인덱스에서는 recall이 49.7%로 비슷했고(새 글이 정답에 섞인 질문 5개를 뺀 값), 빈 답은 0개였지만 1,000개 중 53개는 여전히 10개를 채우지 못했습니다. S3 Vectors도 이때는 63.4%였습니다. 질문과 가까운 주제로 한정하면 97.6%와 96.9%로 둘 다 높았습니다.

S3 Vectors는 이 실험에서 개수를 언제나 채웠습니다. 다만 맞는 문단이 100개일 때 recall은 79.2%였습니다. [문서](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-metadata-filtering.html)는 좁은 조건에서도 recall이 높다고 하면서, 요청보다 적게 돌려줄 수 있다고도 적습니다.

S3 Vectors를 쓴다면 두 가지를 확인하세요.

- **인덱스의 방식**: 2026년 9월 30일 전에 만든 버킷의 인덱스(`CLASSIC`)는 필터가 다르게 동작합니다. 이 글의 숫자는 `ENHANCED`에서 쟀고, 옛 인덱스도 바꿀 수 있습니다.
- **고객별 인덱스**: DynamoDB의 파티션 키처럼 [고객마다 인덱스를 따로 두는 방법](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-best-practices.html)이 있습니다. 재지는 않았습니다.

파티션 키에는 제약과 추가 비용도 있습니다. 그 인덱스는 **한 번에 한 칸만** 찾습니다. 전체 검색도 필요하면 인덱스를 하나 더 만들어야 하고, 인덱스 보관료와 쓰기 요금이 그만큼 늘어납니다. 파티션 키 값이 없는 항목은 오류 없이 인덱스에서 빠집니다. 파티션 키는 [보안 경계도 아닙니다](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchWorkingWith.html). 다른 고객의 칸을 묻지 못하게 막는 일은 애플리케이션이 해야 합니다.

칸을 너무 잘게 나누는 것도 피하세요. AWS는 칸마다 벡터가 충분해야 recall이 좋다고 하고, 값의 종류가 [너무 많거나 적은 키를 피하라](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchBestPractices.html)고 합니다. 이 실험은 값이 6종류일 때만 쟀습니다.

<div class="callout"><strong>확인 문제 1</strong> 쇼핑몰에 상품 100만 개가 있습니다. "이 판매자의 상품 중 비슷한 것 10개"를 찾는데 판매자마다 상품은 100개쯤입니다. DynamoDB에서 판매자 번호를 인라인 필터로 걸면 될까요?
<details><summary>정답 보기</summary>
<p>아니요. 이 실험에서 맞는 문단이 10만 개 중 100개일 때 인라인 필터는 평균 6.8개만 돌려줬고, recall은 15.7%였습니다. 판매자 번호를 파티션 키로 둔 벡터 인덱스를 먼저 시험하세요. 다만 이 실험의 파티션 키는 값이 6종류뿐이었습니다. 판매자가 1만 명쯤 되는 이 경우는 재지 않았으니, 판매자 몇 명의 상품을 모두 읽어 진짜 10개를 직접 계산하고 인덱스의 답과 견줘 보세요. 8장의 스크립트는 파티션 키 인덱스를 지원하지 않습니다.</p>
</details></div>

<h2 id="speed">5. 속도와 새 글이 보이는 때</h2>

<figure class="diagram" id="fig-speed">
  <a href="/assets/vsearch-speed.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/vsearch-speed-mobile.svg" width="360" height="498">
    <img class="vsearch-figure" src="/assets/vsearch-speed.svg" width="960" height="430" loading="lazy" alt="DynamoDB 검색은 절반이 11.4ms, 99%가 16.4ms 안에 끝났다. S3 Vectors 검색은 절반이 62.0ms, 99%가 68.3ms 안에 끝났다. 쓰기 시작부터 검색에 나올 때까지: DynamoDB 절반 25ms, 99% 38ms. S3 Vectors 절반 239ms, 99% 307ms.">
  </picture></a>
  <figcaption>직접 측정. "절반"은 두 번 중 한 번이 이 안에 끝났다는 뜻(중앙값)입니다. 위는 문단 질문 3,200개, 아래는 새 글 200개(이때는 서버가 바빴음). 서버에서 요청을 보내고 답을 다 받을 때까지의 시간입니다. <a href="/assets/vsearch-speed.svg">데스크톱 그림 확대</a> · <a href="/assets/vsearch-speed-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

조건이 없을 때 DynamoDB는 S3 Vectors보다 다섯 배쯤 빨랐습니다. 이 속도도 1만 개에서 키운 인덱스로 쟀고, 데이터를 다 넣은 뒤 만든 인덱스에서는 조건 없이 재지 않았습니다. AWS가 말한 "한 자릿수 ms"보다는 조금 긴데, 제 숫자에는 파이썬이 요청을 만들고 서명하는 시간도 들어 있습니다. 그 시간을 빼면 8.1ms였습니다. S3 Vectors도 62ms라서 사람이 기다리는 화면에는 충분할 때가 많습니다. AI가 답 하나를 만들며 검색을 열 번 이어서 한다면 합계가 각각 0.1초와 0.6초가 됩니다.

**넓은 조건을 인라인 필터로 걸면 DynamoDB도 느려졌습니다.** 비슷하게 바쁜 서버에서 필터 없이 다시 재면 11.6ms였습니다. 모두 서버가 바쁠 때 잰 값이라 서로 견주는 데만 쓰세요. 숫자는 중앙값(검색의 절반이 이 안에 끝난 시간)이고 질문은 1,000개씩입니다.

<div class="compact-table" markdown="1">

| 맞는 문단 | 인라인 필터 | 파티션 키 | S3 필터 |
|---|---|---|---|
| 100개 | 9.6ms\* | 9.0ms | 61.0ms |
| 1,000개 | 38.7ms | 10.8ms | 61.3ms |
| 1만 개 | 37.5ms | 13.1ms | 61.0ms |
| 5만 개 | 23.1ms | 15.5ms | 61.2ms |

</div>

별표(\*)는 10개를 다 돌려주지 못한 때의 시간입니다.

새 연결로 처음 부를 때는 더 걸렸습니다(20번의 중앙값). DynamoDB는 38ms, S3 Vectors는 74ms였습니다. 10분 쉬었다가 부르면 55ms와 78ms였고(12번의 중앙값), 가장 느린 것은 79ms와 143ms였습니다. 쉬었다가 부른 쪽을 잴 때 서버가 더 바빴으므로, 늘어난 시간을 모두 쉰 탓으로 볼 수는 없습니다.

### 한꺼번에 많이 찾을 때의 한도

이 글은 한 번에 하나씩만 물었습니다. 동시에 많이 물을 때는 재지 않았지만, 문서에 한도가 있습니다. DynamoDB는 **파티션 키 값 하나마다** [검색은 1초에 1GB, 쓰기는 1초에 10MB](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchBestPractices.html)까지입니다. 검색 한도를 4장의 처리량으로 나누면 이런 어림이 나옵니다. 1GB를 10억 바이트로 놓았고, 한도도 응답에 적힌 바이트로 센다고 가정했습니다. 문서의 예는 살펴본 벡터 수에 항목 크기(4KB)를 곱해 한도를 셉니다. 두 단위가 같은지는 확인하지 못했으니, 아래 횟수는 가장 많게 잡은 어림으로 보세요.

| 한 칸의 벡터 | 검색 한 번의 처리량(측정) | 1GB로 나눈 값(계산) |
|---|---|---|
| 1만 개 | 53,874바이트 | 1초에 약 1만 9천 번 |
| 5만 개 | 64,744바이트 | 1초에 약 1만 5천 번 |

칸이 여럿이면 한도도 칸마다 따로라서 전체로는 늘어납니다. 반대로 고객 하나에 검색이 몰리면 그 칸의 한도에 먼저 도달합니다. 쓰기는 항목이 4KB쯤이면 칸 하나에 1초 약 2,500개입니다(문서의 예).

검색은 테이블을 읽고 쓰는 주소가 아니라 [검색 전용 주소](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchWorkingWith.html)(`search-dynamodb.<리전>.api.aws` 등)로 나갑니다. SDK가 자동으로 선택하므로 코드는 그대로지만, 나가는 주소를 제한한 네트워크라면 이 주소도 허용해야 합니다. 새 연결의 첫 검색이 느린 것도 이미 `GetItem`을 하던 프로그램에서 똑같이 겪을 수 있습니다. 주소가 달라 연결을 새로 맺기 때문입니다(제 추론).

### 새 글이 보이는 때

**새 글은 양쪽 모두 거의 바로 보였습니다.** 쓰기가 끝나자마자 보낸 첫 검색에서 DynamoDB는 200개 중 197개, S3 Vectors는 200개가 모두 나왔습니다. DynamoDB의 나머지 3개는 이어진 검색에서 보였습니다. 그림에서 S3 Vectors의 막대가 긴 까닭은 대부분 쓰기 자체입니다(중앙값 176ms, DynamoDB는 13ms). 검색 한 번보다 짧은 지연은 이 방법으로 구분하지 못합니다. DynamoDB 문서는 [잠깐 늦을 수 있다](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchWorkingWith.html)고 하니, 방금 쓴 글이 꼭 보여야 하는 화면이라면 그 가능성을 두고 만드세요.

<h2 id="cost">6. 한 달 비용</h2>

두 서비스는 돈이 드는 곳이 반대입니다. **DynamoDB는 보관이, S3 Vectors는 검색이 비쌉니다.** S3 Vectors의 검색 요금은 인덱스에 든 벡터 전체의 크기를 따라 커집니다.

<figure class="diagram" id="fig-cost">
  <a href="/assets/vsearch-cost.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/vsearch-cost-mobile.svg" width="360" height="400">
    <img class="vsearch-figure" src="/assets/vsearch-cost.svg" width="960" height="416" loading="lazy" alt="보관과 검색 비용의 합. 벡터 10만 개, 월 검색 1만 번: DynamoDB $0.21, S3 Vectors $0.07. 벡터 100만 개, 월 검색 1만 번: DynamoDB $2.09, S3 Vectors $0.37. 벡터 1,000만 개, 월 검색 1만 번: DynamoDB $20.84, S3 Vectors $3.39. 벡터 10만 개, 월 검색 10만 번: DynamoDB $0.22, S3 Vectors $0.46. 벡터 100만 개, 월 검색 10만 번: DynamoDB $2.10, S3 Vectors $1.43. 벡터 1,000만 개, 월 검색 10만 번: DynamoDB $20.86, S3 Vectors $11.09. 벡터 10만 개, 월 검색 100만 번: DynamoDB $0.35, S3 Vectors $4.37. 벡터 100만 개, 월 검색 100만 번: DynamoDB $2.25, S3 Vectors $11.98. 벡터 1,000만 개, 월 검색 100만 번: DynamoDB $21.03, S3 Vectors $88.08. 벡터 10만 개, 월 검색 1,000만 번: DynamoDB $1.60, S3 Vectors $43.43. 벡터 100만 개, 월 검색 1,000만 번: DynamoDB $3.75, S3 Vectors $117. 벡터 1,000만 개, 월 검색 1,000만 번: DynamoDB $22.78, S3 Vectors $858.">
  </picture></a>
  <figcaption>DynamoDB는 10만 개에서 잰 처리량과 그 추세, S3 Vectors는 요금표의 식으로 계산한 사용량에 서울 단가를 곱한 추정입니다. Standard 테이블에 인덱스를 먼저 만들고 임베딩도 담은 경우입니다. 벡터 100만 개와 1,000만 개는 재지 않았습니다. <a href="/assets/vsearch-cost.svg">데스크톱 그림 확대</a> · <a href="/assets/vsearch-cost-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 계산한 비용(서울) | DynamoDB | S3 Vectors |
|---|---|---|
| 검색 100만 번, 벡터 10만 개 | 0.14달러 | 4.34달러 |
| 검색 100만 번, 벡터 100만 개 | 0.17달러 | 11.72달러 |
| 한 달 보관, 벡터 100만 개 | 2.08달러 | 0.25달러 |
| 처음 넣기, 벡터 100만 개(S3 Vectors는 500개씩 묶어서) | 5.57달러 | 0.84달러 |

보관과 검색을 합친 비용이 같아지는 한 달 검색 수(손익분기점)는 **임베딩이 언제 들어갔는지**에 따라 달랐습니다. 숫자는 모두 추정입니다. 내 경우의 열을 고르세요.

- **인덱스 먼저**: 벡터 인덱스를 만든 뒤에 임베딩을 넣습니다. S3 Vectors를 쓴다면 DynamoDB에는 임베딩을 두지 않습니다.
- **임베딩 먼저**: 인덱스 없이 임베딩부터 넣은 테이블입니다. S3 Vectors로 옮기면 DynamoDB의 임베딩은 지웁니다.
- **계속 남김**: S3 Vectors를 쓰더라도 DynamoDB의 임베딩을 지우지 않습니다. 그래서 인덱스 비용만 견줍니다.

위 그림에서 월 10만 번 줄의 100만 개와 1,000만 개는 S3 Vectors가 싸지만, 임베딩을 계속 남긴다면 DynamoDB가 쌉니다.

<div class="compact-table" markdown="1">

| 벡터 수 | 인덱스 먼저 | 임베딩 먼저 | 계속 남김 |
|---|---|---|---|
| 10만 개 | 4만 4천 | 6만 2천 | 1만 9천 |
| 100만 개 | 16만 | 23만 | 6만 8천 |
| 1,000만 개 | 21만 | 31만 | 9만 2천 |

</div>

아직 임베딩을 넣지 않았다면 **인덱스부터 만드는 쪽이 안전합니다.** 테이블 크기를 조회하면 인덱스 없이 넣은 항목이 더 크게 나왔습니다(실제로 청구되는 크기는 확인하지 못했습니다). 넣을 때 쓴 쓰기 단위도 항목 하나에 인덱스가 없을 때 8, 있을 때 5로 달랐습니다. 인덱스가 있을 때는 여기에 인덱스 쓰기 요금이 따로 붙습니다. "임베딩 먼저"는 많게 잡은 값입니다. 위 그림과 표는 인덱스를 먼저 만든 경우입니다. 이미 넣은 데이터로 인덱스를 채우는 일에는 [추가 요금이 없습니다](https://aws.amazon.com/blogs/database/build-semantic-search-with-native-vector-support-in-amazon-dynamodb/).

이 손익분기점은 다음 조건에서 크게 달라집니다.

- **DynamoDB 무료 용량**: Standard 테이블은 [매달 25GB까지 보관료가 무료](https://aws.amazon.com/dynamodb/pricing/)입니다. 25GB는 테이블마다 따로가 아니라 결제 계정이 리전마다 함께 쓰는 양이라, 다른 테이블이 쓴 만큼 줄어듭니다. 원본 항목이 이 안에 다 들어가면 인덱스 보관료만 남아, 100만 개의 손익분기점이 약 7만 번으로 내려갑니다. 벡터 인덱스에도 적용된다면 100만 개까지는 DynamoDB가 언제나 쌀 수 있지만, 그런지는 확인하지 못했습니다.
- **고객별로 나눈 인덱스**: 벡터 100만 개를 1만 개씩 나누면 S3 Vectors의 검색이 싸져서, 손익분기점이 인덱스 먼저라면 16만에서 약 66만 번, 임베딩 먼저라면 23만에서 약 95만 번, 계속 남김이라면 7만에서 약 29만 번으로 올라갑니다.
- **테이블 클래스**: 위 숫자는 Standard 기준입니다. 보관료가 싼 [Standard-IA](https://aws.amazon.com/dynamodb/pricing/)로 바꾸면 100만 개의 손익분기점이 약 5만~8만 번(계속 남김이라면 약 1만 4천 번)으로 내려갑니다. 대신 테이블 전체에 적용되고 읽기와 쓰기가 약 25% 비싸집니다.

DynamoDB 검색 요금은 응답에 적힌 처리량(`VectorSearchRequestBytes`)에 [서울 단가](https://aws.amazon.com/dynamodb/pricing/)를 곱했습니다. 단가는 두 서비스 모두 2026년 12월 26일에 확인했습니다. 10만 개에서 평균 68,890바이트였고, 칸 크기를 바꿔 재 보니 벡터가 10배 늘 때 약 13,730바이트씩만 늘었습니다. 더 큰 크기는 이 추세를 이어 어림했습니다. S3 Vectors는 응답에 사용량이 없어 [요금표](https://aws.amazon.com/s3/pricing/)의 식으로 계산했습니다.

<details><summary>계산식과 서울 단가 보기</summary>

```text
DynamoDB 검색 1번   = (13,730 × log10(벡터 수) - 37)바이트 × 0.00217달러/GB
DynamoDB 한 달 보관 = 벡터 수 × (4,142 + 4,123)바이트 × 0.27075달러/GB
                      4,142는 원본 항목(임베딩을 먼저 넣었다면 7,269), 4,123은 벡터 인덱스
S3 Vectors 검색 1번 = 0.0000027달러 + 벡터 수 × 4,118바이트 × 구간 단가
                      구간 단가(GB당): 10만 개까지 0.000004278달러,
                      그다음 1,000만 개까지 0.000002139달러
S3 Vectors 한 달 보관 = 벡터 수 × 4,118바이트 × 0.066달러/GB
1GB = 1,073,741,824바이트
```

테이블 크기를 조회하면 인덱스가 없을 때 넣은 항목은 7,269바이트, 있을 때 넣은 항목은 약 4,142바이트였습니다(전체 크기에서 먼저 넣은 1만 개를 뺀 계산값). 그런데 테이블을 끝까지 읽은 요금은 모든 항목이 4,161바이트쯤인 것처럼 나왔습니다. 어느 크기로 보관료가 청구되는지는 확인하지 못했습니다. 항목마다 보관 요금에 더 붙는 100바이트와 무료 사용량은 계산에 넣지 않았습니다. DynamoDB에는 임베딩을 원본 항목에도 담는 비용을 넣었습니다. "계속 남김"만 인덱스의 보관료로 계산했습니다.

</details>

그림에 없는 비용이 네 가지 있습니다.

- **본문 읽기**: 이 실험의 검색은 ID와 거리만 돌려줍니다. 찾은 10개의 본문을 DynamoDB에서 다시 읽으면 검색 100만 번에 약 0.7달러, 항목이 4KB를 넘으면 약 1.4달러가 더 듭니다(계산. 최종적 일관된 읽기, 항목 8KB까지). DynamoDB에서는 검색 요금보다 큰 돈입니다. 본문이 DynamoDB에 있으면 S3 Vectors에서 찾아도 드는 돈입니다. 다만 본문과 임베딩을 한 항목에 담아 4KB를 넘고, S3 Vectors로 옮기면 4KB 아래로 줄어드는 경우에는 손익분기점이 100만 개에서 약 6%, 10만 개에서 약 19% 올라갑니다(추정).
- **DynamoDB**: 임베딩을 넣으면 항목 하나가 4~7KB쯤 커집니다. 주문 상태처럼 자주 읽고 고치는 항목에 붙이면 검색과 상관없는 읽기와 쓰기까지 비싸집니다. 임베딩은 따로 둔 항목에 담는 편이 낫습니다(제 판단).
- **S3 Vectors의 쓰기**: 쓰기 요청 한 번에 [최소 128KB](https://aws.amazon.com/s3/pricing/) 요금을 받습니다. 새 글을 하나씩 넣으면 100만 개에 26.73달러로, DynamoDB(5.57달러)보다 비쌉니다. 모아서 넣으세요.
- **S3 Vectors의 검색**: AWS는 고객별로 [인덱스를 나누기를 권합니다](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-best-practices.html). 그러면 검색 요금이 작은 인덱스 기준으로 줄어듭니다. 벡터 1만 개짜리 인덱스라면 검색 100만 번에 2.86달러입니다(계산. 정확도는 재지 않았습니다).

<div class="callout"><strong>확인 문제 2</strong> 지난 상담 기록 1,000만 건을 보관하고, 직원들이 한 달에 1만 번 검색합니다. 비용만 보면 어느 쪽일까요?
<details><summary>정답 보기</summary>
<p>S3 Vectors입니다. 추정으로 한 달 3.39달러이고 DynamoDB는 20.84달러입니다. 비용의 대부분이 보관이기 때문입니다. 검색이 한 달 약 21만~31만 번(임베딩을 DynamoDB에도 남긴다면 약 9만 번)을 넘으면 DynamoDB가 더 쌉니다.</p>
</details></div>

<h2 id="choose">7. 어디에 둘까</h2>

위에서부터 읽고 처음 맞는 줄을 고르세요. 실험 결과를 바탕으로 한 제 판단입니다.

| 내 상황 | 고를 것 |
|---|---|
| 테이블이 처리량을 미리 정해 두는 프로비저닝 방식이고 바꿀 수 없음 | S3 Vectors, 또는 임베딩만 담은 온디맨드 테이블을 따로 만들기. DynamoDB 벡터 검색은 [쓴 만큼 내는 온디맨드 테이블에서만](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.Requirements.html) 됨 |
| 고객 번호와 날짜 범위를 함께 걺 | DynamoDB라면 고객을 **파티션 키**로, 날짜를 [숫자로 저장해 인라인 필터](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html)로 둔 인덱스. S3 Vectors라면 고객별 인덱스에 날짜 메타데이터 필터. 둘 다 재지 않음. 한 고객 안에서도 날짜가 좁으면 인라인 필터가 10개를 못 채울 수 있으니 돌려받은 개수부터 확인 |
| 고객 번호처럼 좁은 조건 하나로 찾음 | DynamoDB의 **파티션 키 인덱스**(값이 6종류일 때만 잼). 인라인 필터는 쓰지 않음. 가끔만 찾는다면 S3 Vectors의 고객별 인덱스도 후보(재지 않음) |
| 날짜 범위처럼 파티션 키로 만들 수 없는 좁은 조건으로 찾음 | S3 Vectors의 필터부터 시험. 맞는 문단이 100개일 때 recall은 79.2%로, DynamoDB 인라인 필터의 15.7%보다 높았음(값이 같은지 보는 조건으로만 잼) |
| 조건 없이 또는 파티션 키로 찾는데 1위를 거의 놓치지 않아야 하거나, 검색을 여러 번 이어서 함 | DynamoDB. 이미 있는 데이터에 인덱스를 더한다면 조건 없는 검색은 이 실험에서 재지 않았으니 [8장](#check)처럼 먼저 재기 |
| 검색이 [6장의 손익분기점](#cost)보다 많음(100만 개라면 한 달 약 16만~23만 번, 임베딩을 남긴다면 약 7만 번. 1만 개씩 고객별 S3 Vectors 인덱스로 나누면 약 66만~95만 번, 임베딩을 남긴다면 약 29만 번) | DynamoDB |
| 벡터가 100만 개 이하이고 이미 DynamoDB에 있음 | 그대로 DynamoDB. 옮겨서 아끼는 돈이 한 달 3달러가 안 됨(추정) |
| 많이 쌓아 두고 가끔 찾음 | S3 Vectors. 조건을 걸면 recall이 63~89%까지 떨어진 경우가 있으니 먼저 재기 |

DynamoDB를 고르고 **조건이 넓다면**(이 실험에서는 전체의 1% 이상) 인라인 필터도 쓸 만합니다. 무작위로 나눈 조건에서 recall은 약 97~100%였습니다. 다만 위에서 본 대로 파티션 키보다 느리고, 질문과 동떨어진 주제로 거르면 recall이 49.4%였습니다. 이때 1만 개에서 키운 인덱스는 질문 1,000개 중 35개에 빈 답을 줬고, 데이터를 다 넣은 뒤 만든 인덱스에는 빈 답이 없었지만 53개에서 10개를 채우지 못했습니다.

비용 차이가 한 달에 몇 달러라면 **옮기지 않는 쪽**도 좋은 답입니다. 데이터를 두 곳에 두면 지우고 고칠 때마다 둘을 맞추는 코드가 필요합니다. DynamoDB 안에서는 인덱스가 [자동으로 동기화됩니다](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchDataSync.html).

DynamoDB를 골랐다면 파티션 키 인덱스는 이렇게 만듭니다. 임베딩(`emb`)은 숫자의 목록(List)으로 저장돼 있어야 합니다. `region_name`, `TableName`, `IndexName`, `emb`, `grp`, `id`는 내 것으로 바꾸고, `Dimensions`(차원)에는 내 임베딩에 든 숫자의 개수를 넣으세요.

```python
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
```

`KEYS_ONLY`는 인덱스에 ID와 임베딩, 필터로 정한 값만 담는다는 뜻입니다. 검색 결과에서 제목이나 본문까지 바로 받으려면 `INCLUDE`로 그 속성을 [함께 담아야 합니다](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html). 그만큼 인덱스가 커집니다.

인덱스는 만들기와 지우기만 됩니다. 차원, 거리, 파티션 키, 인라인 필터, 함께 담을 속성을 [바꾸려면 새로 만들어야 합니다](https://aws.amazon.com/blogs/database/build-semantic-search-with-native-vector-support-in-amazon-dynamodb/). `IndexStatus`가 `ACTIVE`가 되고 `Backfilling`이 끝나야 검색할 수 있습니다. 코드로는 이렇게 기다립니다([up.py](/assets/data/dynamodb-vector-search-recall/scripts/up.py)).

```python
    while True:
        x = next(i for i in ddb.describe_table(TableName=TABLE)["Table"]["VectorIndexes"] if i["IndexName"] == name)
        if x["IndexStatus"] == "ACTIVE" and not x.get("Backfilling"): break
        time.sleep(5)
```

두 값을 다 보는 것은 안전하게 기다리기 위해서입니다. [문서](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchWorkingWith.html)는 만드는 과정을 둘로 나눕니다. 먼저 인덱스에 필요한 자원을 준비하고, 이어서 `Backfilling`이 참인 동안 있던 데이터를 채웁니다. 채우는 동안에도 테이블에 쓸 수 있고 새 쓰기도 인덱스에 반영되지만, 검색은 `ValidationException`으로 실패합니다. 준비가 끝난 직후에도 인덱스가 없다는 오류가 [잠깐 날 수 있으니](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearchTroubleshooting.html) 다시 시도하세요. 이미 있던 10만 개를 채워 쓸 수 있게 되기까지 파티션 키 인덱스는 두 번 모두 25분, 인라인 필터 인덱스는 17분 걸렸습니다. 1만 개일 때 만든 인라인 필터 인덱스는 9분이었으니, 데이터가 10분의 1이어도 시간은 절반쯤 걸렸습니다.

<h2 id="check">8. 내 데이터로 재기</h2>

recall은 데이터에 따라 달라집니다. 제 숫자를 믿기보다 내 테이블에서 재 보세요. [my_recall.py](/assets/data/dynamodb-vector-search-recall/scripts/my_recall.py)는 테이블을 한 번 끝까지 읽어 정답을 만들고, 저장된 항목 200개로 검색해 채점합니다. 데이터는 바꾸지 않습니다. 필요한 boto3 1.45.8은 **Python 3.10 이상**에서만 설치됩니다.

```text
$ pip install 'boto3>=1.45.8' numpy
$ export AWS_DEFAULT_REGION=ap-northeast-2
$ python my_recall.py re-20-articles all
벡터 100,000개, 질문 200개, 거리 COSINE
recall@10  100.00%  (95% 구간 100.00%~100.00%)
10개를 모두 맞힌 질문  100.0%   가장 나쁜 질문  10개 중 10개
검색 한 번에 처리한 양  평균 67 KB   정답을 만들며 읽은 양  50,792 RRU
```

**100%를 그대로 믿지는 마세요.** 질문 200개를 모두 맞혔다는 뜻일 뿐, 놓치는 질문이 1.5%쯤 있어도 이렇게 나올 수 있습니다. 저장된 글은 사람의 질문보다 쉽기도 합니다. 가능하면 실제 사용자의 질문을 임베딩해 따로 재 보세요.

10만 개를 읽는 데 50,792 읽기 단위(RRU), 약 0.007달러가 들었습니다. 메모리는 약 2GB를 썼고 벡터 수에 비례해 늘어나므로 100만 개라면 20GB쯤 필요합니다. 파티션 키 인덱스, 100만 개가 넘는 테이블, S3 Vectors는 다루지 않습니다. S3 Vectors를 재려면 같은 질문을 `query_vectors`에도 보내고, 전부 비교해 만든 정답과 같은 방법으로 견주세요. 운영 테이블이라면 한가할 때 돌리세요.

**조건을 거는 검색은 개수도 세세요.** 인라인 필터를 쓴다면 돌려받은 개수가 요청보다 적을 때 기록을 남기는 것만으로도 이 글의 문제를 일찍 알아챌 수 있습니다.

<h2 id="scope">9. 측정 범위와 한계</h2>

**제품의 순위가 아닙니다.** 데이터 하나, 크기 하나(10만 개), 임베딩 모델 하나, 리전 하나에서 하루 동안 잰 결과입니다.

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | recall, 돌려받은 개수, 지연, 새 글이 보이는 때, DynamoDB의 처리량과 쓰기 단위, 인덱스를 만드는 시간 |
| 계산하거나 추정한 것 | 모든 달러 금액, S3 Vectors의 검색 처리량, 10만 개보다 큰 규모, 한 칸에서 1초에 찾을 수 있는 횟수, 인라인 필터가 정해진 양만 살핀다는 짐작 |
| 문서와 발표로만 확인한 것 | 온디맨드 전용, 만든 뒤 바꿀 수 없는 설정, 한 번에 한 칸만 찾는 점, 인덱스를 채우는 비용이 무료인 점, S3 Vectors 쓰기의 최소 128KB, Standard 테이블의 무료 25GB, Standard-IA의 요금 차이, S3 Vectors의 `ENHANCED` 기본값과 전환, 파티션 키가 보안 경계가 아닌 점과 값이 없으면 인덱스에서 빠지는 점, 인덱스 동기화, 파티션 키 값마다의 처리량 한도, 검색 전용 주소, 인덱스를 채우는 동안의 동작 |
| 제 판단 | 7장의 선택표, 임베딩을 따로 두라는 권고 |
| 확인하지 못한 것 | 동시에 많은 요청을 보낼 때, 100만 개 이상의 정확도와 속도, 한국어 임베딩, 인라인 필터가 덜 돌려주는 이유, 데이터를 다 넣은 뒤 만든 인덱스에서 조건 없이 찾을 때의 recall과 속도(필터를 걸 때만 잼), 고객별 S3 Vectors 인덱스의 정확도, 무료 25GB가 벡터 인덱스에도 적용되는지, 먼저 넣은 임베딩이 어느 크기로 청구되는지 |

- 측정 서버에서 다른 작업도 돌고 있어서, 문단 질문의 지연은 서버가 한가했던 묶음만 썼습니다(50묶음 중 32묶음). 첫 호출과 새 글은 **서버가 바쁠 때**(부하 9~29, CPU 16개) 재서 한가할 때보다 길게 나왔을 수 있습니다. 조건을 건 검색도 한가한 묶음이 없어 바쁠 때의 값을 실었습니다. 사람 질문의 지연은 싣지 않았습니다. recall은 부하와 관계가 없어 모두 썼습니다.
- 파티션 키는 값이 6종류인 인덱스로 쟀습니다. 고객이 수만 명일 때는 재지 않았습니다.
- S3 Vectors가 돌려준 거리는 직접 계산한 값과 최대 0.0023 달랐습니다. DynamoDB는 0.0000002 이내였습니다. 점수는 돌려받은 거리가 아니라 직접 계산한 거리로 매겼습니다.
- 100번 중 99번이 끝난 시간(p99)은 DynamoDB 16.4ms(95% 구간 13.9~17.9), S3 Vectors 68.3ms(67.6~73.6)입니다.
- 더 많이 받아 다시 순위를 매기면 S3 Vectors의 recall이 오르는지도 봤습니다. 10개 대신 100개를 받아도 진짜 10개의 97.5%만 들어 있었습니다(문단 질문 100개. 10개만 받으면 96.5%).
- 측정한 검색에서 오류와 조건을 어긴 결과는 하나도 없었습니다.
- 같은 질문 1,000개를 다시 물었을 때 같은 10개가 나온 것은 DynamoDB 999개, S3 Vectors 1,000개였습니다.
- boto3 1.45.8을 썼습니다. AWS CLI에서는 `search-vectors` 명령이 있는 2.36.16 이상이 필요합니다.

실험 자원은 모두 지우고 조회로 확인했습니다([teardown.txt](/assets/data/dynamodb-vector-search-recall/measured/teardown.txt)). 비용은 **1달러 미만**으로 추정합니다. DynamoDB 쓰기 약 0.56달러, S3 Vectors 쓰기 약 0.09달러, 검색 약 0.07달러를 더한 값입니다. 청구서로는 확인하지 않았습니다.

<h2 id="refs">10. 참고 자료</h2>

- re:Invent 2026 발표: [DAT441 DynamoDB 벡터 검색](https://youtu.be/tC-V_edgPu0) · [STG301 S3 Vectors](https://youtu.be/mn6nOWF3ehE)
- DynamoDB: [벡터 검색](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.html) · [요구 사항과 제약](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/VectorSearch.Requirements.html) · [필터 연산자 확대](https://aws.amazon.com/about-aws/whats-new/2026/11/dynamodb-vector-filters/)
- S3 Vectors: [리전과 할당량](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-regions-quotas.html) · [사전 필터링](https://aws.amazon.com/about-aws/whats-new/2026/09/s3-vectors-introduces-metadata-pre-filtering/) · [모범 사례](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-best-practices.html)
- 데이터와 모델: [Upstash의 위키백과 임베딩](https://huggingface.co/datasets/Upstash/wikipedia-2024-06-bge-m3)(Apache-2.0) · [MIRACL 질문](https://huggingface.co/datasets/miracl/miracl)(Apache-2.0) · [bge-m3](https://huggingface.co/BAAI/bge-m3)(MIT). 문단 원문은 위키백과 기여자들의 글이며 [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/)입니다.
- 이 글의 [스크립트와 원자료](/assets/data/dynamodb-vector-search-recall/README.md)
