# 패키지에 없는 자동 실행 서비스의 정체: 스크립트와 원자료

[본문](/unpackaged-autostart-services/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 ID, 리소스 ID, 내부 IP, 호스트 이름, 로컬 경로는 `<ACCOUNT_ID>`, `<A1>`, `<HOST>` 같은 자리 표시로, 계정이 자동으로 설치하는 관리 에이전트의 이름은 `account-agent`로 바꿨습니다.

**악성코드는 쓰지 않았습니다.** 심은 스크립트는 시각과 부팅 ID를 파일에 적기만 합니다. 외부 접속, 권한 상승, 숨김 기능이 없습니다.

## 내 서버에서 점검만 하려면

```bash
sudo python3 -I scripts/check-autostart.py            # 이 서버
sudo python3 -I scripts/check-autostart.py --root /mnt/evidence   # 읽기 전용으로 붙인 다른 서버의 디스크 사본
```

Python 3.9 이상과 rpm이 필요합니다. 읽기만 합니다. `--all`은 패키지 소속까지 모두, `--json`은 JSON으로 보여 줍니다.

- 답은 **패키지 소속, 패키지 밖, 내용이 바뀜, 확인 불가** 넷입니다. 종료 코드는 모두 패키지 소속이면 0, 패키지 밖이나 바뀐 것이 있으면 10, 확인 불가만 있으면 30입니다.
- "패키지 밖"은 악성이라는 뜻이 아닙니다. EKS용 AMI의 `kubelet`도 패키지 밖입니다.
- 공개한 스크립트는 측정에 쓴 것보다 새것이라 실험을 다시 하면 전체 항목 수가 `measured/`와 조금 다를 수 있습니다. 고친 점은 `plan.md`에 있습니다.
- 보는 곳: systemd 유닛과 drop-in, generator(시스템과 모든 사용자), cron, at, rc.local, 부팅 때마다 실행되는 cloud-init 스크립트.
- 보지 않는 곳: 셸 시작 파일, udev 규칙, 커널 모듈, PAM, `ld.so.preload`, 컨테이너의 재시작 설정, 데스크톱 자동 시작, `EnvironmentFile`, 스크립트가 다시 부르는 스크립트.
- 컨테이너 안에서 실행하면 호스트를 볼 수 없으므로 "확인 불가"로 끝납니다.

## 실험을 다시 하려면

이미 있는 VPC와 NAT가 연결된 사설 서브넷, AWS CLI, `jq`가 필요합니다. GuardDuty 결과를 보려면 Runtime Monitoring과 EC2 에이전트 자동 관리가 **이미 켜져 있어야** 합니다. 스크립트는 계정 단위 설정을 바꾸지 않습니다. VPC, 퍼블릭 IP, 로드 밸런서도 만들지 않습니다. `host/plant.sh`는 버릴 서버에서만 실행하세요. **실패해도 마지막 정리는 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> VPC_NAME=<VPC의 Name 태그> SUBNET_NAMES="<사설 서브넷>" WORKDIR=~/autostart
cd scripts
./1-up.sh                                   # 보안 그룹, 역할, 서버 12대
./coverage.sh A1 A2 A3 A4 A5 C1             # 모두 HEALTHY가 될 때까지 기다리기
for s in A1 A2 A3 A4 A5 C1 E1; do ./put.sh $s check-autostart.py host/methods.sh host/plant.sh; done
./measure.sh before A1 A2 A3 A4 A5 C1
. env.sh                                    # 여기서부터는 새로 연 bash에서. on <인스턴스> <파일>이 Run Command로 실행
on $A1 <(echo 'bash /opt/lab-tools/plant.sh') | tee "$OUT/plant-A1.txt"       # A2~A5도
on $A1 host/session.sh > "$OUT/session-A1.txt"                                # 로그인과 로그아웃
./measure.sh after A1 A2 A3 A4 A5
on $B1 host/bottlerocket.sh plant > "$OUT/bottlerocket-plant-B1.txt"          # B2~B5도
aws ec2 reboot-instances --instance-ids $A1 $A2 $A3 $A4 $A5 $B1 $B2 $B3 $B4 $B5   # 3분 뒤 아래로
on $A1 host/survive.sh reboot-before-login > "$OUT/survive-reboot-A1.txt"
on $A1 <(echo MODE=again; cat host/session.sh) > "$OUT/session-after-reboot-A1.txt"
on $A1 host/survive.sh reboot-after-login > "$OUT/survive-reboot-login-A1.txt"
on $B1 host/bottlerocket.sh after > "$OUT/bottlerocket-after-B1.txt"
./servers.sh R1 R2 R3 R4 R5 S1 S2 S3 S4 S5  # 교체한 서버. 같은 두 스크립트로 확인
on $A1 host/peek.sh > "$OUT/peek-A1.txt"    # 상태 조회만으로 실행되는지, mask로 멈추는지
./findings.sh A1 A2 A3 A4 A5 C1             # 심고 60분 넘게 지난 뒤. 공개한 findings.txt는 E1, B1~B5까지 12대를 조회
python3 summarize.py "$OUT" ../targets.tsv > summary.json
./teardown.sh                               # Project=tech-blog-autostart 태그가 붙은 것만 지우고 없어질 때까지 조회
```

구운 AMI(G1, G2)는 심은 A1으로 `aws ec2 create-image`를 실행하고 `state.env`에 `AMI_BAKED=<AMI ID>`를 적은 뒤 `./servers.sh G1 G2`로 켰습니다. AMI와 스냅샷에도 `Project` 태그를 붙여야 정리됩니다.

## 원자료

`measured/`의 파일입니다. 시각은 모두 UTC입니다.

| 파일 | 내용 |
|---|---|
| `m/before-C1.jsonl` | 정상 서버의 방법별 출력. 비교 기준 |
| `m/after-A*.jsonl` | 심은 서버의 방법별 출력과 걸린 시간 |
| `m/final-*.jsonl` | 점검 스크립트에 컨테이너 확인을 넣은 뒤 다시 잰 것. A의 판정은 after와 같음 |
| `summary.json` | 정답표와 견준 판정, 생존 집계 |
| `terminal-record.txt` | 파일로 저장하지 않은 출력을 작업 터미널 기록에서 옮긴 것: 버전, Bottlerocket 호스트의 구성, 고치기 전의 여러 대 점검, 설정 조회, 스냅샷 |
| `plant-*.txt`, `coverage-before-plant.txt`, `coverage-after-plant.txt`, `findings.txt` | 심은 시각, 심기 직전과 64분 뒤의 GuardDuty 에이전트 상태, 64분 뒤의 경고 조회 |
| `session-*.txt`, `survive-*.txt`, `bottlerocket-*.txt` | 로그아웃, 재부팅, 교체 뒤의 상태 |
| `peek-*.txt` | 상태 조회만으로 사용자 서비스가 실행되는지, `mask`로 멈추는지 |
| `check-E1.txt`, `check-offline-A1.txt`, `check-nonroot-A2.txt`, `fleet.txt` | EKS용 AMI, 디스크 사본, root가 아닌 실행, 여러 서버에 보낸 결과 |
| `article-commands-A2.txt` | 본문 명령을 실행한 출력(시스템 서비스). 본문에서 피하라고 한 `systemctl --user -M`도 들어 있음. 나머지 명령은 `peek-*.txt`, `terminal-record.txt` |
| `amis.txt`, `teardown.txt` | AMI 이름, 자원 삭제와 확인 기록 |

공개하기 전에 가리세요: `ACCOUNT_ID=$EXPECTED_ACCOUNT AGENT_NAMES='<정규식>' python3 sanitize.py "$WORKDIR/out" <대상 폴더>`. 그림은 `python3 render.py ../measured/summary.json <출력 폴더>`로 다시 만듭니다.
