# GuardDuty 탐지부터 알림까지의 시간과 빈틈: 스크립트와 원자료

[본문](/guardduty-detection-gaps/)의 숫자와 출력을 만든 스크립트와 기록입니다. 2026년 12월 27일 오하이오 리전(us-east-2)에서 쟀습니다. 계정 ID, detector ID, 탐지 ID, 출발지 IP, 자격 증명 ID는 싣지 않았습니다. 탐지는 `F1`, `F2`처럼 나온 순서로 부르고, 버킷 이름에서는 실행마다 붙는 임의의 글자를 뺐습니다.

## 내 계정에서 빈틈만 찾으려면

```bash
python3 scripts/check-gaps.py --region us-east-2 --bucket <버킷> <다른 버킷>
```

Python 3.9 이상과 boto3가 필요합니다. 읽기만 합니다. **지금 자격 증명의 계정과 리전 하나, 기본 이벤트 버스의 규칙만** 봅니다. 종료 코드는 빈틈 없음 0, 있음 10, 읽지 못한 것이 있음 30입니다. 필요한 권한은 스크립트 맨 위에 있습니다.

## 실험을 다시 하려면

GuardDuty가 이미 켜져 있고 S3 보호와 Lambda 보호가 켜진 리전, 역할로 얻은 자격 증명, AWS CLI v2와 `jq`가 필요합니다. detector가 없으면 멈춥니다. **실패해도 마지막 `down`은 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> AWS_REGION=us-east-2 WORKDIR=~/gdlab
python3 scripts/gdlab.py up                 # 버킷 31개, 역할, 규칙과 큐, Lambda, 위협 목록, 검사 플랜
nohup python3 scripts/gdlab.py watch &      # 20초마다 탐지와 큐를 기록
python3 scripts/gdlab.py run                # 위협 목록이 켜지면 12분 간격으로 5회. 이 뒤로 최소 3시간 기다림
python3 scripts/summarize.py $WORKDIR > summary.json
./scripts/article-commands.sh               # 본문 9장의 연결 명령과 샘플 탐지 확인. 만든 것은 스스로 지움
touch $WORKDIR/stop; python3 scripts/gdlab.py down
```

- **탐지는 이미 연결된 곳으로도 나갑니다.** Security Hub나 내보내기 버킷, 다른 팀의 알림이 이어져 있다면 먼저 알리세요. 나간 탐지는 되돌릴 수 없습니다.
- 스크립트는 detector의 설정, 계정 단위 설정, VPC를 바꾸지 않습니다. detector에는 위협 목록 하나를 잠시 더했다가 지웁니다. 계정 단위의 퍼블릭 액세스 차단이 꺼져 있으면 시작하지 않습니다.
- `down`은 `Project=tech-blog-re-15-guardduty` 태그가 있는 것만 지우고, 이 실험의 자원을 가리키는 탐지와 요청한 샘플만 보관 처리합니다. 탐지는 지울 수 없고 90일 뒤 사라집니다.
- EICAR는 백신 시험용 문자열입니다. 스크립트는 실행 중에만 이어 붙이고 파일로 남기지 않습니다.
- `down`은 위협 목록이 사라질 때까지 기다립니다. 이 실험에서는 약 9분 걸렸습니다.
- 비용은 1달러 미만으로 추정합니다. 객체 1,000여 개의 요청과 짧은 Lambda 실행이 대부분입니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 정답표와 판정 기준, 측정 중 변경 |
| `measured/summary.json` | 행동별, 회차별 결과 |
| `measured/actions.jsonl`, `setup.jsonl` | 행동과 준비 단계의 시각 |
| `measured/findings.jsonl` | 탐지가 생기거나 갱신될 때마다 한 줄. 공개할 필드만 골랐음 |
| `measured/alerts.jsonl` | 큐에 도착한 알림. `all`은 모든 탐지, `sev4`는 심각도 4 이상, `scan`은 파일 검사 결과 |
| `measured/check-gaps.txt` | 실험 중에 실행한 점검 스크립트의 출력 |
| `measured/cloudtrail-logoff.txt` | 본문 5장의 CloudTrail 조회 출력 |
| `measured/dns-control.txt` | Lambda에서 정상 이름과 없는 이름을 조회한 대조 결과 |
| `measured/article-commands.txt` | 본문 9장의 연결 명령을 실행한 출력 |
| `measured/teardown.txt` | 자원 삭제와 확인 기록 |
| `scripts/gdlab.py` | 만들기, 실행, 기록, 샘플, 정리 |
| `scripts/summarize.py`, `publish.py`, `render.py` | 집계, 공개용 기록 만들기, 그림 그리기 |
| `scripts/check-gaps.py` | 읽기 전용 점검 |
| `scripts/article-commands.sh` | 본문 명령 확인 |
