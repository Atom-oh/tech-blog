# 요청 200개를 받는 Lambda 실행 환경의 수: 샘플과 원자료

[본문](/lambda-web-functions-200-requests/)의 앱, 배포 템플릿, 측정 스크립트, 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 요청 ID, 환경 ID, 리비전 ID는 순번으로 바꿨고 계정 ID와 도메인은 넣지 않았습니다.

## 만드는 것

같은 Express 앱을 Lambda Web Function과 이벤트 함수(Lambda Web Adapter)에 올리고, CloudFront 배포 하나로만 들어가게 합니다. Web Function 엔드포인트는 `IamAuth`, 함수 URL은 `AWS_IAM`이고, 두 리소스 정책 모두 그 배포의 ARN만 허용합니다. 앱도 서명된 토큰을 확인합니다. VPC와 로드 밸런서는 만들지 않습니다.

**템플릿은 실험용입니다.** CloudFront가 GET과 HEAD만 받습니다. 내 앱에 쓰려면 `AllowedMethods`를 늘리고, 브라우저가 보내는 `Authorization` 헤더를 쓴다면 그 헤더를 넣은 캐시 정책을 새로 만들어 바꾸고, 시스템 로그 수준을 `DEBUG`에서 `INFO`로 바꾸세요.

## AWS 없이 전역 변수 버그만 보기

```bash
scripts/local.sh           # Node.js 22 이상, openssl, curl
```

## 따라 하기

`aws lambda-web` 명령이 있는 AWS CLI(2.44.8에서 확인), Node.js 22 이상, Python 3.11 이상과 boto3(1.45.8에서 확인)가 필요합니다. 서버의 AWS CLI가 낮으면 새 버전을 다른 폴더에 설치하고 `AWS_CLI`에 경로를 적으세요.

```bash
cd assets/data/lambda-web-functions-200-requests
export EXPECTED_ACCOUNT=<내 계정 ID> WORKDIR=$HOME/webfn-lab
scripts/1-code.sh          # 키, 비공개 S3 버킷, 앱 압축 파일
scripts/2-up.sh a          # 스택 re-23-a. 약 5분

SITE=$(awk '$1=="Site"{print $2}' "$WORKDIR/stack-a.txt")
node scripts/load.mjs "$SITE" '/work?ms=200' 40          # 동시 요청 40개
node scripts/load.mjs "$SITE" '/me/leaky?ms=200' 40      # 전역 변수가 섞이는 경로

scripts/9-down.sh a        # 지우고, 없어졌는지 하나씩 확인
```

- `load.mjs`는 동시 요청을 200개까지만 보냅니다. **이벤트 함수(`/event/...`)에 200개를 보내면 계정의 동시 실행 한도를 200 씁니다.** 다른 함수가 있는 계정이면 여유를 먼저 확인하세요.
- `9-down.sh`는 코드 버킷까지 지웁니다. 남길 스택이 있으면 쓰지 마세요. 버킷의 코드가 없어지면 Web Function 리비전도 쓸 수 없게 됩니다.
- 이 샘플은 `aws lambda-web deploy`를 쓰지 않습니다. 그 명령의 기본값은 공개 엔드포인트입니다.

## 실험을 다시 하려면

```bash
python scripts/measure.py web a       # order1~4, burst, sse, cpu, pair
python scripts/measure.py more a      # order5~7과 그 사이의 지속 부하
python scripts/measure.py sse2 a      # 부하를 겪은 뒤의 긴 연결
python scripts/measure.py first f     # 새 스택에서만: 갓 만든 함수의 전역 변수 섞임
python scripts/measure.py event a     # 이벤트 함수. 스택을 여러 개 적으면 하나씩 돈다
python scripts/canary.py a            # 10% 배포와 되돌리기
python scripts/canary.py --one a      # 환경당 동시 요청을 1로 둔 리비전
python scripts/export.py a            # 원자료와 로그를 measured의 CSV로
python scripts/summarize.py           # measured의 CSV만으로 집계를 다시 계산(자격 증명 필요 없음)
python scripts/render.py measured/summary.json <출력 폴더>
```

환경이 모두 내려갈 때까지 기다리는 시간이 길어 스택 하나에 한 시간 넘게 걸립니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 판정 기준, 도중에 추가한 실험과 이유 |
| `app/`, `template.yaml` | 앱과 CloudFormation 템플릿. 측정한 뒤 `index.js`의 기본 주소만 `0.0.0.0`에서 `127.0.0.1`로 바꿨고, AWS에서 다시 돌리지는 않았다 |
| `measured/requests.csv.gz` | 보낸 요청마다 한 줄: 응답 시간, 상태, 답한 환경, 물어본 사용자와 답에 적힌 사용자 |
| `measured/environments.csv` | Web Function 환경마다 한 줄: 시작, CPU 시간, 유지 시간, 받은 요청, 최대 메모리 |
| `measured/event-reports.csv` | 이벤트 함수 호출마다 한 줄: 청구 시간, 초기화 시간 |
| `measured/canary-steps.csv` | 비율을 바꾼 시각과 완료까지 걸린 시간 |
| `measured/checks.txt` | 인증 확인의 HTTP 상태와 500 응답의 본문 |
| `measured/summary.json` | 집계 |
