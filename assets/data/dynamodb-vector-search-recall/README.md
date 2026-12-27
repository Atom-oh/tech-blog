# DynamoDB 벡터 검색과 S3 Vectors의 선택 기준: 스크립트와 원자료

[본문](/dynamodb-vector-search-recall/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 ID와 로컬 경로는 가렸습니다.

## 내 테이블의 recall만 재려면

```bash
pip install 'boto3>=1.45.8' numpy
export AWS_DEFAULT_REGION=ap-northeast-2   # 내 테이블의 리전
python scripts/my_recall.py <테이블> <벡터 인덱스> [질문 수=200]
```

읽기만 합니다. 테이블을 한 번 끝까지 읽으므로 그만큼 읽기 요금이 듭니다. 파티션 키가 있는 인덱스와 100만 개가 넘는 테이블은 다루지 않습니다. 권한은 `dynamodb:DescribeTable`, `dynamodb:Scan`, `dynamodb:SearchVectors`가 필요합니다.

## 실험을 다시 하려면

Python 3.11 이상, 메모리 8GB, 디스크 12GB쯤(대부분 임베딩 모델과 torch)이 필요합니다. 테이블 하나와 벡터 버킷 하나를 만들고 VPC, IAM 역할, 공인 IP는 만들지 않습니다. 비용은 1달러 미만으로 추정합니다. **실패해도 마지막 정리는 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> WORKDIR=~/vector-recall AWS_DEFAULT_REGION=ap-northeast-2
mkdir -p "$WORKDIR" && cd scripts
pip install 'boto3>=1.45.8' numpy pyarrow torch transformers
./fetch.sh                          # 데이터를 받고 체크섬을 확인
python prepare.py "$WORKDIR" split             # 저장할 문단, 질문, 새 글로 나누기
python embed_questions.py "$WORKDIR"           # 사람 질문을 같은 모델로 임베딩
python prepare.py "$WORKDIR" truth             # 전부 비교해 정답 만들기. 사람 질문과 관계없는 해시는 measured/manifest.json과 같아야 함
python up.py create                 # 테이블과 벡터 버킷
python up.py load 0 10000
python up.py index all              # 약 9분
python up.py size                   # 선택. 인덱스 없이 쓴 항목의 크기(items가 10000일 때만 쓸모 있음. 갱신이 늦어 안 나올 수 있음)
python measure.py pilot10k
python up.py load 10000 100000
python up.py verify 100000
python up.py index by-grp           # 약 25분
python my_recall.py re-20-articles all
for p in main question filter topk repeat connect; do python measure.py $p; done
python measure.py cold 0 20 1000
python fresh.py 200
python up.py index all-late && python measure.py filter2
python measure.py cold 600 12 2000  # 10분씩 쉬므로 약 2시간
python compare_filter.py            # 본문 4장의 예제
python add_partition_index.py       # 본문 7장의 예제. by-grp-2가 ACTIVE가 될 때까지 약 25분
# by-grp-2가 ACTIVE가 된 것을 describe-table로 확인한 다음 실행
python partition_bytes.py
python up.py size                   # items가 100000 이상으로 나와야 함. 몇 시간에 한 번 갱신되므로 아니면 나중에 다시
python analyze.py "$WORKDIR" > summary.json
python teardown.py                  # Project=tech-blog-re-20 태그가 붙은 것만 지우고 없어질 때까지 조회
```

임베딩과 문단 원문은 저장소에 넣지 않았습니다. 받는 곳, 버전, 체크섬은 `scripts/fetch.sh`에 있습니다.

| 자료 | 라이선스 |
|---|---|
| [Upstash/wikipedia-2024-06-bge-m3](https://huggingface.co/datasets/Upstash/wikipedia-2024-06-bge-m3) | Apache-2.0. 문단 원문은 위키백과(CC BY-SA) |
| [MIRACL](https://huggingface.co/datasets/miracl/miracl) 영어 dev 질문 | Apache-2.0 |
| [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) | MIT |

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 데이터를 넣기 전에 고정한 조건과 판정 기준, 나중에 바꾼 점 |
| `measured/manifest.json` | 데이터와 정답의 SHA-256 |
| `measured/summary.json` | 본문과 그림에 쓴 집계. 빈 답 944개, 부하 범위, 실험 비용은 원자료와 단가에서 따로 계산 |
| `measured/main.jsonl.gz`, `question`, `filter`, `filter2`, `topk`, `repeat`, `pilot10k` | 질문마다 돌려받은 문단 ID, 걸린 시간(ms), 처리 바이트 |
| `measured/cold.jsonl.gz`, `fresh`, `connect` | 첫 호출, 새 글이 보인 때, TCP 연결 시간. `connect`에는 스크립트를 고치기 전에 잰 다른 엔드포인트의 행도 있음 |
| `measured/blocks.jsonl` | 100개 묶음마다 측정 서버의 부하. 부하 기준을 바꾸기 전과 뒤의 형식이 다름 |
| `measured/setup.jsonl` | 적재, 인덱스를 만든 시간, 확인 결과 |
| `measured/article-commands.txt` | 본문의 명령을 실행한 출력 |
| `measured/partition-bytes.txt` | `partition_bytes.py`의 출력. 같은 설정으로 두 번 만든 파티션 키 인덱스의 처리 바이트. 문단 5개짜리 칸만 크게 다름(25,150과 9,903) |
| `measured/teardown.txt` | 자원 삭제와 확인 기록. 마지막 줄은 `teardown.py`와 별도로 목록을 조회한 결과 |

`tag`는 `ddb`, `s3`(필터 없음), `inline-*`(인라인 필터), `hash-*`(파티션 키), `s3-*`(S3 필터), `late-*`(10만 개를 넣은 뒤 만든 인덱스), `k100-*`(1만 개일 때 만든 `all` 인덱스에 topK 100)입니다. S3 Vectors의 응답에는 사용량이 없어서 비용은 계산한 값입니다.

집계를 다시 하려면 `measured/*.jsonl.gz`를 `$WORKDIR/out`에 풀고(`gunzip`), `blocks.jsonl`과 `setup.jsonl`도 옮긴 뒤 `analyze.py`를 실행합니다. 정답 파일은 위 순서의 `prepare.py`로 만들어야 합니다. 사람 질문의 임베딩은 CPU와 라이브러리 버전에 따라 끝자리가 달라 해시가 다를 수 있습니다.

베를린 장벽 그림의 문단 제목, 순위, 거리 차이는 정답 파일과 `question.jsonl.gz`에서 손으로 옮겨 적었습니다. 나머지 그림의 숫자는 `summary.json`에서 읽습니다.

그림은 `python scripts/render.py measured/summary.json <출력 폴더>`로 다시 만듭니다. 직접 잰 결과로 그리려면 `measured/summary.json` 대신 새로 만든 `scripts/summary.json`을 넣으세요.
