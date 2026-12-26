# 조각과 목록으로 나눈 파일의 올리기와 복사: 스크립트와 원자료

[본문](/chunked-file-copy/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 데이터는 고정한 씨앗으로 만든 무작위 바이트와 [kernel.org](https://cdn.kernel.org/pub/linux/kernel/v6.x/)의 리눅스 커널 6.12.122, 6.12.123(GPL-2.0)입니다. 커널 파일은 싣지 않았습니다.

re:Invent 2026 IND383에서 소개한 Epic Games의 Lore를 재현한 것이 **아닙니다.** 같은 원리를 작게 만든 시험용 샘플입니다. 이용자별 권한 분리, 압축, 이어 올리기가 없고 파일을 메모리에 모두 올립니다.

## AWS 없이 해 보기

```bash
cd scripts
pip install boto3 numpy
python3 show_cuts.py                          # 한 글자를 끼우면 조각의 이름이 어떻게 바뀌나
python3 measure_diff.py tar 어제.pak 오늘.pak   # 내 파일 두 판에서 새로 올릴 조각
```

## 저장소를 만들고 써 보기

S3 버킷과 DynamoDB 표를 만들 권한이 필요합니다. 버킷은 공개 접근을 막아 만듭니다.

```bash
export AWS_DEFAULT_REGION=ap-northeast-2
./lab.sh up && . ./lab.env
python3 store.py push 파일 이름
python3 store.py copy 이름 새이름
python3 store.py pull 새이름 파일
python3 store.py gc --dry-run
./lab.sh down      # Project=re-33 태그가 있는 것만 지우고, 없어졌는지 다시 조회
```

`ls`에 "진행 중인 작업"이 오래 남아 있으면 올리다가 죽은 작업입니다. 정말 끝났는지 확인한 뒤 `unlock <작업>`으로 풉니다. 풀기 전에는 청소가 시작되지 않습니다. 아직 올리는 작업을 풀면 그 작업은 마지막에 거절됩니다.

## 다시 측정하기

약 3달러가 듭니다. 이미 있는 VPC의 사설 서브넷에 S3와 DynamoDB 게이트웨이 엔드포인트가 있어야 합니다. 없으면 NAT 요금이 크게 붙습니다. VPC, 공인 IP, 인바운드 규칙은 만들지 않습니다.

```bash
VPC_NAME=<VPC 이름> SUBNET_NAME=<사설 서브넷 이름> ./ec2.sh up 1
./ec2.sh run 1 'python measure_s3.py gc; python measure_s3.py race; python measure_s3.py names'
./ec2.sh run 1 'python measure_s3.py upload'     # 약 30분
./ec2.sh run 1 'python measure_s3.py read'       # 약 10분. 다른 측정과 함께 돌리지 않는다
./ec2.sh run 1 'python measure_copy.py run'      # 약 30분. 1TiB 객체를 만들고 복사한다
aws s3 ls s3://$RE33_BUCKET/bench/               # <작업>.out이 원자료
python3 measure_diff.py edits > ../measured/edits.jsonl    # spread, opaque도 같은 방법
python3 summarize.py ../measured > ../measured/summary.json
python3 render.py ../measured/summary.json <그림 폴더>
./ec2.sh down && ./lab.sh down
```

`measure_copy.py tune`은 `run`이 만든 `copy/10GiB`가 있어야 합니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 예상, 측정한 뒤에 적은 것 |
| `scripts/chunks.py` | 자르는 자리를 찾고 조각에 이름을 붙임 |
| `scripts/store.py` | 올리기, 되찾기, 복사, 청소 |
| `scripts/lab.sh`, `scripts/ec2.sh` | 버킷과 표, 측정용 서버를 만들고 지움 |
| `measured/edits.jsonl` | 고친 자리 × 자르는 방법 × 조각 크기, 20회. 계산 |
| `measured/upload.jsonl` | 같은 비교를 S3에 실제로 보낸 것. `restored`는 되돌린 파일의 해시 확인 |
| `measured/copy.jsonl`, `measured/tune.jsonl` | 복사 시간과 요청 크기, S3 복사의 빠른 설정을 고른 기록 |
| `measured/read.jsonl` | 되찾는 시간 |
| `measured/spread.jsonl`, `opaque.jsonl`, `tar.jsonl` | 흩어진 수정, 압축과 암호화, 커널 두 판. 계산 |
| `measured/tar-entries.json` | 커널 두 판에서 달라진 파일과 수정 시각의 수(`scripts/compare_tar.py`) |
| `measured/race.jsonl`, `names.jsonl` | 같은 조각 동시 올리기, 같은 이름 동시 바꾸기 |
| `measured/gc.jsonl` | 지우기 사고 두 가지와 막은 뒤의 결과 |
| `measured/article-commands.txt`, `show-cuts.txt` | 본문 명령의 출력 |
| `measured/teardown.txt` | 자원을 지우고 확인한 출력 |
| `measured/summary.json` | 본문과 그림이 쓰는 집계 |
