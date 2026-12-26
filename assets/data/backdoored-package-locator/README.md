# 백도어 패키지가 설치된 서버와 컨테이너의 위치: 스크립트와 원자료

[본문](/backdoored-package-locator/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 ID, 인스턴스와 네트워크의 리소스 ID, 내부 IP, 노드 이름, 로컬 경로는 `<ACCOUNT_ID>`, `<S1>`, `<NODE-1>` 같은 자리 표시로 바꿨습니다. 이미지는 모두 지웠고 digest는 그대로 두었습니다.

**진짜 백도어 패키지는 내려받거나 설치하거나 실행하지 않았습니다.** 이름과 버전만 같은 빈 deb를 `scripts/host/make-empty-deb.sh`로 만들어 썼습니다. 빈 패키지와 이미지는 공개하지 않습니다.

## 내 환경에서 찾기만 하려면

```bash
python3 -I scripts/find-package.py --name anacron --range '>=2.3-46,<2.3-53.1' \
  --range-for ubuntu:26.10='>=2.3-46,<2.3-50ubuntu1.1' \
  --servers all --repos '' --kube-context current --file anacron
```

`aws`와 [Syft](https://github.com/anchore/syft), `kubectl`이 필요합니다(이미지나 Pod를 보지 않으면 `aws`만). 필요 없는 대상은 옵션을 빼세요. 읽기만 합니다. 이미지를 읽으려고 레지스트리에서 내려받으므로 이미지가 많으면 `--repos 팀이름/`처럼 좁혀서 시작하세요.

- 답은 **있음, 없음, 확인 불가** 셋입니다. 종료 코드는 있음 10, 있음은 없고 확인 불가가 있으면 30, 모두 없음 0입니다.
- 서버는 SSM Inventory의 목록을 읽습니다. 수집이 꺼져 있으면 모두 확인 불가가 나옵니다. 방금 설치한 것까지 보려면 `scripts/host/check-package.sh <이름>`을 Run Command로 실행하세요. 여러 서버에 보내고 대답하지 않은 서버를 골라내는 명령은 본문 8장에 있습니다.
- `--file 이름`을 주면 이미지에서 패키지 기록 없이 들어간 실행 파일도 확인 불가로 알립니다. 이름을 바꾸거나 실행 권한이 없는 파일은 찾지 못합니다.
- **지금 자격 증명의 계정과 리전 하나만** 봅니다. 계정과 리전마다 다시 실행하세요. EKS 노드에 설치된 패키지는 `--servers`로 봅니다. `--kube-context`는 Pod의 이미지만 봅니다.
- 필요한 권한: `ec2:DescribeInstances`, `ssm:DescribeInstanceInformation`, `ssm:ListInventoryEntries`, `ecr:DescribeRepositories`, `ecr:DescribeImages`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, `ecr:GetAuthorizationToken`, Kubernetes의 Pod와 Node 읽기.
- 본문 8장처럼 Run Command로 직접 물으려면 `ssm:SendCommand`와 `ssm:ListCommandInvocations`도 필요합니다. `SendCommand`는 **서버에서 명령을 실행하는 권한**이라 읽기 권한이 아닙니다. 대상 태그와 문서(`AWS-RunShellScript`)로 좁혀서 주세요.

## 실험을 다시 하려면

이미 있는 VPC와 NAT가 연결된 사설 서브넷 두 개, AWS CLI, Session Manager 플러그인, Docker(buildx), `kubectl`, Syft가 필요합니다. 계정에 **Inspector(EC2, ECR)와 30분 주기 SSM Inventory 수집이 이미 켜져 있어야** 같은 결과가 나옵니다. 스크립트는 계정 단위 설정을 바꾸지 않습니다. VPC, 퍼블릭 IP, 로드 밸런서도 만들지 않습니다. **실패해도 마지막 정리는 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> VPC_NAME=<VPC의 Name 태그> SUBNET_NAMES="<사설 서브넷 1> <사설 서브넷 2>" WORKDIR=~/pkgfind
cd scripts
./1-up.sh                      # 보안 그룹, 역할, KMS 키, S3, ECR, 서버 9대
./eks-1-up.sh                  # 사설 전용 EKS와 노드 2대, 약 12분. 다른 터미널에서 함께 실행 가능
./2-images.sh                  # 이미지 올리기
. env.sh                       # 여기서부터는 새로 연 bash에서
python3 watch-inventory.py "$OUT/inventory-watch.jsonl" 7200 S1=$S1 S2=$S2 S3=$S3 S4=$S4 S5=$S5 S6=$S6 S7=$S7 S8=$S8 S9=$S9 &
./watch-sbom.sh &              # 설치 뒤 목록에 나타날 때까지의 지연
./3-install.sh S8; aws ec2 stop-instances --instance-ids $S8     # 다음 수집 전에 끄기
for s in S1 S7 S6; do ./3-install.sh $s; done; for s in S2 S3 S4 S5; do sleep 170; ./3-install.sh $s; done
./4-stop-S7.sh                 # 목록에 나타난 뒤 끄기
./eks-tunnel.sh &              # 사설 API 엔드포인트로 가는 터널
./eks-2-pods.sh                # Pod를 띄우고 태그 두 개를 옮기기
touch "$WORKDIR/stop-sbom"     # 내보내기는 계정에서 한 번에 하나만 되므로 지연 측정을 먼저 끝내기
./6-inspector-scan.sh          # 3시간 주기를 기다리지 않고 Inspector VM Scanner를 한 번 실행. 몇 분 뒤 다음으로
./5-measure.sh 5               # 방법마다 5번. SBOM 내보내기는 한 번에 약 5분
python3 image-coverage.py "$OUT/images.tsv" > "$OUT/image-coverage.jsonl"
python3 summarize.py "$OUT" > summary.json
./7-article-commands.sh up     # 본문 8장의 명령을 확인할 서버 5대
./7-article-commands.sh run bash; ./7-article-commands.sh run zsh     # 본문에 적힌 그대로, 대상 태그만 바꿔 실행
./teardown.sh                  # Project=tech-blog-pkgfind 태그가 붙은 것만 지우고 없어질 때까지 조회
```

## 원자료

`measured/`의 파일입니다. 시각은 모두 UTC입니다.

| 파일 | 내용 |
|---|---|
| `m/<방법>.jsonl` | 반복 한 번이 한 줄. 걸린 시간과 대상마다 본 목록 |
| `summary.json` | 위 파일을 정답표와 견준 판정과 집계 |
| `inventory-watch.jsonl`, `sbom-watch.jsonl` | 설치 뒤 목록에 나타날 때까지 되풀이한 조회 |
| `install-S*.txt`, `stop-S*.txt` | 빈 패키지를 설치하고 서버를 끈 시각 |
| `amis.txt`, `eks-cluster.txt`, `pods.tsv` | 서버의 AMI, EKS 버전, Pod마다 실제로 쓰는 이미지의 digest |
| `inspector-export-limits.txt`, `versions-and-base-image.txt` | 내보내기 제약의 오류 문구, Syft 버전과 Ubuntu 26.10 기본 이미지 확인 |
| `images.tsv`, `image-coverage.jsonl` | 이미지를 올린 시각과 Inspector의 스캔 상태 |
| `inspector-cve.txt`, `inspector-scan.txt`, `inspector-s9.txt` | CVE 항목과 finding 수, 서버의 스캐너 타이머, 에이전트 없는 서버의 스캔 시각 |
| `finder-text.txt` | `find-package.py`의 출력 전체 |
| `dpkg-not-installed.txt`, `string-vs-dpkg.txt`, `version-order.tsv`, `anacron-versions.txt` | 본문의 명령 출력과 버전 비교 |
| `article-commands.txt` | 본문 8장의 명령을 서버 5대에 실행한 출력. bash와 zsh, 스크립트와 대화형 |
| `servers-after.txt` | 측정이 끝난 뒤 서버마다 확인한 패키지와 만든 이 |
| `teardown.txt`, `teardown-article-commands.txt` | 자원 삭제와 확인 기록 |

비용은 약 2달러로 추정합니다(청구서로 확인하지 않음). Inspector 이미지 첫 스캔 $0.11 × 9개가 약 $1.0, EKS 1.2시간 $0.12, 노드 2대와 서버 9대가 약 $0.2, NAT 전송(약 5GB로 가정) $0.3, 볼륨과 나머지가 $0.1 미만입니다. 지원되지 않는 이미지 6개에도 스캔 비용이 붙는다면 약 $0.7이 더해집니다. 8장 확인용 서버 5대는 두 번 띄워 각각 10분이 안 됐고 $0.03 미만입니다.

`WORKDIR`에는 계정 정보가 들어 있으니 공개하기 전에 가리세요: `ACCOUNT_ID=$EXPECTED_ACCOUNT python3 sanitize.py "$WORKDIR/out" <대상 폴더>`. 그림은 `python3 render.py ../measured/summary.json <출력 폴더>`로 다시 만듭니다.
