# Graviton 세대 비교와 CPU 확장 기준: 스크립트와 원자료

[본문](/graviton5-cpu-threshold/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 ID, 리소스 ID, 내부 IP, 버킷 이름은 `<ACCOUNT_ID>`, `<ID>`, `<IP>`, `<BUCKET>`으로, 계정이 자동으로 설치하는 사내 관리 에이전트의 이름은 `account-agent`로 바꿨습니다.

## 내 서비스의 확장 기준만 정하려면

측정할 서버 한 대와, **따로 둔** 부하 생성기 한 대가 필요합니다. 운영 중인 서버에는 하지 마세요. 최대 처리량까지 밀어붙입니다. Linux, Python 3.9 이상, Go 1.25 이상이 필요합니다. Amazon Linux 2023은 `sudo dnf install -y golang git`으로 충분합니다.

```bash
# 두 서버 모두
git clone --depth 1 --filter=blob:none --sparse https://github.com/Atom-oh/tech-blog
cd tech-blog && git sparse-checkout set assets/data/graviton5-cpu-threshold
cd assets/data/graviton5-cpu-threshold/scripts && (cd loadlab && go build)

# 측정할 서버: CPU 사용률만 알려 주는 작은 창구. 9101 포트는 부하 생성기의 보안 그룹에만 여세요
./loadlab/loadlab stat -addr :9101

# 부하 생성기: 약 11분
python3 measure.py --url 'http://<서버>:8080/<경로>' --stat http://<서버>:9101/stat --out mine.jsonl --no-align
python3 pick-target.py mine.jsonl --p99-ms 20 --ready-min 5 --growth 5
```

- `--p99-ms`는 서비스의 지연 한도, `--ready-min`은 부하가 넘친 때부터 새 서버가 답할 때까지의 분, `--growth`는 그동안 요청이 분당 몇 %씩 느는지입니다. `--servers 4`를 더하면 4대 중 1대가 멈춘 경우도 따집니다.
- GET 요청 하나를 되풀이합니다. 여러 요청이 섞인 서비스라면 가장 흔한 요청과 가장 무거운 요청을 따로 재고 낮은 쪽을 쓰세요.
- 출력의 `gen=`이 부하 생성기에서 가장 바쁜 vCPU의 사용률입니다. 90%를 넘으면 서버가 아니라 부하 생성기를 잰 것입니다. `mine.jsonl`의 `lag_p99_ms`(요청이 제시각보다 늦게 나간 시간)도 1ms를 넘지 않는지 보세요.
- `/stat`은 인증이 없고 프로세스 이름과 CPU 사용량을 보여 줍니다. 측정이 끝나면 끄세요.

## 실험을 다시 하려면

이미 있는 VPC와 NAT가 연결된 사설 서브넷 2개, AWS CLI(10초 지표까지 재려면 최신판, 여기서는 2.44.8), `jq`, Go가 필요합니다. VPC, 퍼블릭 IP, 로드 밸런서는 만들지 않습니다. 모두 실행하면 약 10달러입니다. **실패해도 마지막 정리는 꼭 실행하세요.** 정리하지 못해도 `pair.sh`가 만든 인스턴스는 `MINUTES`분 뒤에 스스로 종료되어 삭제됩니다. **Auto Scaling 그룹은 예외입니다.** 그룹이 남아 있으면 꺼진 서버를 계속 새로 띄웁니다. `scale-out.sh`가 중간에 멈추면 그룹을 지우게 했지만(측정 뒤에 더한 장치라 실제 AWS에서는 시험하지 않음), `teardown.sh`로 꼭 확인하세요.

```bash
export EXPECTED_ACCOUNT=<계정 ID> VPC_NAME=<VPC의 Name 태그> SUBNET_NAMES="<사설 서브넷 1> <사설 서브넷 2>" WORKDIR=~/graviton
cd scripts
./1-up.sh                                    # 비공개 버킷, 역할, 보안 그룹, 실행 파일
KEEP=1 ./pair.sh p1 m9g.xlarge 0 1           # 예비 측정. 부하 생성기를 남겨 둔다
./scale-out.sh m9g.xlarge 50 7200 <p1의 부하 생성기 ID> 1                  # 1분 지표로 새 서버가 뜨는 시간
RESOLUTION=10 ./scale-out.sh m9g.xlarge 50 7200 <p1의 부하 생성기 ID> h1   # 10초 지표
MINUTES=85 ./main-run.sh 1 2 3 4 5           # 서버 23대와 부하 생성기 23대가 함께 뜬다. vCPU 할당량을 먼저 확인
. env.sh; aws s3 sync "s3://$BUCKET/out/" "$OUT/"      # 끝난 뒤(약 35~55분). 여기서부터는 새로 연 bash에서
./cloudwatch.sh; ./ssm-events.sh
python3 summarize.py "$OUT" "$OUT/launch.txt" "$OUT/ssm-events.jsonl" "$OUT/cloudwatch.jsonl" > "$OUT/summary.json"
./teardown.sh                                # Project=re-25-graviton5 태그가 붙은 것만 지우고 없어질 때까지 조회
```

실제 측정에서는 `main-run.sh`를 고치기 전의 부하 생성기로 돌린 뒤 웹 단계만 다시 쟀습니다(`plan.md`의 "측정 중 변경"). 지금 스크립트는 고친 것이므로 한 번만 돌리면 됩니다. 이 순서로 처음부터 끝까지 다시 돌려 보지는 않았습니다.

공개하기 전에 가리세요: `ACCOUNT_ID=<계정 ID> AGENT_NAMES='<사내 에이전트 이름의 정규식>' python3 sanitize.py "$OUT" <대상 폴더>`. 그림은 `python3 render.py ../measured/summary.json <출력 폴더>`로 다시 만듭니다.

## 원자료

`measured/`의 파일입니다. 시각은 모두 UTC입니다. 이름의 `r1`~`r5`는 라운드이고, `htoff`는 스레드를 1개로 줄인 m7i.2xlarge입니다.

| 파일 | 내용 |
|---|---|
| `r*.r.jsonl` | 서버마다 단계별 결과 한 줄: 요청 수, 지연, 서버와 부하 생성기의 CPU, 바쁜 프로세스 |
| `w-*.r.jsonl` | 부하 생성기를 고친 뒤 다시 잰 웹 단계(m7i와 m9g 3대씩). `r*.r.jsonl`의 웹 단계 중 일정한 속도로 보낸 것은 고치기 전 값이라 **쓰지 않음** |
| `own-mine.jsonl` | "내 서비스" 명령을 m9g.xlarge 1대에서 실행한 결과 |
| `r*.info` | 서버의 CPU, 커널, PostgreSQL 버전, vCPU 고정 시험, 측정 전 프로세스 |
| `summary.json` | `plan.md`의 규칙으로 정리한 값. 뺀 단계와 이유는 `excluded` |
| `launch.txt` | 서버를 띄운 시각과 가용 영역, 물량이 부족했던 기록 |
| `scale-out-*.txt` | Auto Scaling이 새 서버를 띄운 기록. `h`가 붙은 것은 10초 지표 |
| `otel-name-alarm.txt` | 지표 이름을 잘못 골랐을 때 3분 넘게 멈춰 있던 경보 |
| `cloudwatch.jsonl` | 같은 시각의 CloudWatch `CPUUtilization`(1분) |
| `ssm-events.jsonl` | 계정이 자동으로 보낸 관리 명령의 시각 |
| `article-commands.txt` | 본문 7장의 명령과 출력. `git clone` 단계는 글이 공개된 뒤에야 그대로 실행할 수 있어, 같은 파일을 복사해 실행했다 |
| `amis.txt`, `teardown.txt` | AMI 이름, 자원 삭제와 확인 기록 |
