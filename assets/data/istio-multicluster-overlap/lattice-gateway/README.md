# EKS 멀티클러스터: VPC Lattice + Istio L7 gateway + Argo Rollouts 샘플

`order`(c01)가 `shop`(c02)과 `member`(c03)를 mTLS로 호출하고, `shop`을 canary로 배포한다.

```
c01 order → sidecar ─mTLS→ VPC Lattice ─(SNI: gw.c02…)→ c02 mesh-gateway ─(Host: shop…)→ shop stable/canary
                                       └(SNI: gw.c03…)→ c03 mesh-gateway ─(Host: member…)→ member
```

## 검증 범위

2026-12-31 서울 리전에서 commit `2c33e33`의 script로 생성부터 삭제까지 수정 없이 실행했다(같은 날 이전 commit `a21a93c`의 script로도 한 번 실행했고 아래 결과가 같았다). `10.0.0.0/16`인 VPC 2개에 private-only EKS 1.36 3개(c01은 client VPC, c02와 c03은 server VPC, cluster당 t4g.large 2대), Istio 1.32.2, AWS Gateway API Controller v2.5.0, Argo Rollouts v1.8.3이다.

| 확인한 항목 | 결과 |
|---|---|
| `order`(c01) → `shop`(c02), `member`(c03) | 성공 |
| 다른 ServiceAccount의 Pod → `shop` | `403` |
| 서버 app이 받은 `X-Forwarded-Client-Cert` | gateway가 받은 호출자 `spiffe://c01.mesh.example/ns/order-ns/sa/order`와 app sidecar가 받은 gateway `spiffe://c02.mesh.example/ns/mesh-system/sa/mesh-gateway` |
| 호출 sidecar가 본 endpoint | c02, c03 모두 `169.254.171.x:443`(link-local). Lattice target 4개는 모두 port 8080, `HEALTHY` |
| `good` canary | 10%, 30%, 50%를 거쳐 승격. AnalysisRun `Successful`, 약 6분 |
| `bad` canary | 10% 단계에서 AnalysisRun `Failed`, 자동 abort. 약 2분. 호출 측에서 `400`, `409`, `500` 확인 |
| 생성 직후 점검 | public endpoint 없음, public IP 없음, world ingress 없음, load balancer 없음, VPC 수 변화 없음 |
| 삭제 | `99-cleanup.sh` 뒤 `98-verify-gone.sh`의 모든 항목이 `none`. 빈 state에서 다시 실행하면 아무것도 지우지 않음 |

Chart 테스트 10개(helm-unittest)는 local에서 통과했다. `tools/lint.py`의 검사는 `05` 단계에서 통과했다.

`2c33e33`에는 첫 실행 뒤에 고친 내용(삭제 대상의 account와 region 확인, 환경 변수 차단, preflight 검사 추가, root CA 위치 등)이 들어 있다. account, region 확인이 거부하는 경우, 환경 변수 차단, 다른 account가 공유한 Lattice service를 건너뛰는 분기, 다른 `PREFIX`의 자원을 세지 않는 분기는 `tests/test_istio_lattice_scripts.py`의 mock `aws` CLI로만 확인했다.

**확인하지 않음:** Argo CD, GitHub Actions(`ci/`, `.github/`), `07-canary.sh reset`, 10분 연결 제한과 idle timeout의 동작, gateway나 cluster 장애, 리전이나 account가 다른 구성, 부하와 지연.

**비용:** 약 50분 실행에 약 1달러로 추정한다(요금표 기준이며 청구 금액을 확인한 값은 아니다). 켜 두면 시간당 약 1달러다.

## 준비물

- 작업 host: Linux와 bash 4 이상(script가 GNU `sed -i`와 `${x,,}`를 쓴다), AWS CLI v2와 Session Manager plugin, ssh, helm 3.8 이상, python3, curl. kubectl과 istioctl은 ops instance에 script가 설치한다.
- **이미 있는 VPC 2개.** 호출 cluster용(client)과 서버 cluster용(server). script는 VPC를 만들지 않고 Name tag로 찾으며, 못 찾으면 멈춘다. 두 VPC 모두 DNS hostnames와 DNS resolution이 켜져 있고 Lattice service network 연결이 없어야 한다(VPC당 1개만 가능).
- Server VPC: NAT 기본 경로가 있는 private subnet 2개(서로 다른 AZ), subnet당 여유 IP 60개 이상.
- Client VPC: NAT gateway를 둘 public subnet 1개와 비어 있는 CIDR 2개. NAT gateway와 private subnet 2개는 script가 만들고 지운다. 두 subnet의 AZ는 `CLIENT_SUBNET_AZS`(기본값 `ap-northeast-2a ap-northeast-2b`)로 정하며, 하나 이상이 server subnet의 AZ와 같아야 한다.
- **controller의 IAM 권한은 넓다.** AWS가 배포하는 권장 정책을 그대로 쓰며 `Resource: "*"`에 `vpc-lattice:*`와 일부 S3, CloudWatch Logs, tag 권한을 허용한다. 다른 workload의 Lattice 자원도 바꿀 수 있으므로 공유 account에서는 주의한다.
- service network 연결은 cluster가 아니라 client VPC 전체에 적용된다. Security Group은 c01 node만 허용한다. 공유 VPC라면 그 VPC는 이 실행 동안 다른 service network에 연결할 수 없다.
- service network의 auth policy는 설정하지 않는다. 접근 제어는 Security Group, mesh gateway의 mTLS와 `AuthorizationPolicy`가 한다.
- script는 metrics-server를 설치하지 않는다. gateway의 HPA는 CPU 값을 받지 못해 확장하지 않을 것으로 본다(확인하지 않음).
- EKS, EC2, NAT gateway, VPC Lattice 비용이 발생한다.

## 받기

```bash
git clone https://github.com/Atom-oh/tech-blog.git
cd tech-blog/assets/data/istio-multicluster-overlap/lattice-gateway
```

## 실행

모두 작업 host에서 시작한다. EKS endpoint가 private only여서 02, 03, 05, 06, 07은 `ssh-ops.sh`로 ops instance에서 실행한다. 만든 자원의 ID는 `~/.imlg/state.env`에, kubeconfig는 `~/.imlg/kubeconfig`에 둔다. Root CA key는 ops instance의 `~/.imlg/ca`에만 있고 instance를 삭제하면 없어진다. `push-ops.sh`를 다시 실행해도 남는다.

state에는 만든 account, region, prefix도 기록한다. 다른 값으로 실행하면 만드는 script와 `99-cleanup.sh`는 아무것도 바꾸지 않고 멈춘다. state에 없는 값은 같은 이름의 환경 변수가 있어도 쓰지 않는다.

```bash
export CLIENT_VPC_NAME=<client VPC> SERVER_VPC_NAME=<server VPC>
export CLIENT_NAT_SUBNET_NAME=<client VPC의 public subnet>
export SERVER_SUBNET_NAMES="<private subnet A> <private subnet B>"
export CLIENT_SUBNET_CIDRS="10.0.3.0/24 10.0.4.0/24"

scripts/00-preflight.sh          # 읽기 전용: VPC, 여유 IP, 이름 충돌, version
scripts/01-create-clusters.sh    # private EKS 3개, ops instance, c01 API용 resource endpoint
scripts/97-check-guardrails.sh   # public endpoint, public IP, world ingress, load balancer, VPC 수
scripts/push-ops.sh              # 샘플과 도구를 ops instance에 설치
ops() { scripts/ssh-ops.sh run "AWS_REGION=ap-northeast-2 bash ~/lg/scripts/$*"; }
ops 02-root-ca.sh
ops 03-install-platform.sh
scripts/04-lattice.sh            # service network, client VPC 연결, SG, IAM, controller
ops 05-deploy.sh
ops 06-test.sh                   # 모두 PASS여야 한다
scripts/97-check-guardrails.sh   # gateway 배포 뒤에 한 번 더
```

**`01`이나 `04`가 중간에 실패하면 다시 실행하지 않고 `99-cleanup.sh`를 먼저 실행한다**(다시 실행하면 `already in state`로 멈춘다). `04`가 마지막 controller 설치에서만 실패했으면 `ops 04-controller.sh <account ID>`만 다시 실행하면 된다.

### Canary

```bash
ops 07-canary.sh good            # shop-v2 배포
ops 07-canary.sh wait            # 승격 또는 abort까지. 최대 900초
ops 07-canary.sh bad             # 약 1/3이 실패하는 version. good 뒤에 바로 실행한다
ops 07-canary.sh wait
ops 07-canary.sh reset           # 선택. shop-v1으로 되돌린다
```

### 정리

```bash
scripts/99-cleanup.sh            # state에 기록한 자원만 지우고 삭제를 확인한다
scripts/98-verify-gone.sh        # 이름과 tag로 남은 자원이 없는지 확인한다
```

`99-cleanup.sh`는 state가 비어 있으면 아무것도 지우지 않고, 조회가 실패하거나 `98-verify-gone.sh`에 `LEFT`가 있으면 state를 남긴다. 그때는 원인을 고치고 다시 실행한다. 같은 이름의 service network가 이미 있으면 `04-lattice.sh`는 그것을 쓰지 않고 멈춘다. IAM role과 policy 이름에는 모두 `imlg-` prefix가 붙는다.

## 구성

| 경로 | 내용 |
|---|---|
| `charts/mesh-cluster` | Cluster당 1개. L7 gateway, TLSRoute, TargetGroupPolicy, link, import |
| `charts/mesh-app` | 앱당 1개. Rollout, 라우팅, 접근 제어, 분석 |
| `gitops/clusters`, `gitops/apps` | Cluster와 앱별 values |
| `argocd/` | AppProject와 ApplicationSet |
| `tools/lint.py` | Cluster 사이의 불일치 검사 |
| `.github/workflows/validate.yaml` | GitOps PR 검사 |
| `ci/app-release.yaml` | 앱 저장소용 빌드와 digest PR 예시 |
| `samples/` | Canary용 values, 부하, 차단 테스트 |
| `scripts/` | 생성, 설치, 확인, 삭제 |

## 서비스 연결 추가

1. 서버: `gitops/apps/<앱>/prd.yaml`에 `exposed: true`와 `allowFrom`
2. 호출: `gitops/clusters/<호출 cluster>.yaml`의 `links`와 `imports`
3. `python3 tools/lint.py`
4. `scripts/push-ops.sh`, `ops 05-deploy.sh`. `05`는 `shop`을 values의 version으로 되돌리므로 canary를 실행한 뒤라면 `ops 07-canary.sh reset`을 먼저 한다.

앱은 `http://<서비스>.<namespace>:<port>`로 호출한다.

## Argo CD로 전환

1. Argo CD에 cluster를 `c01`, `c02`, `c03`이라는 이름으로 등록한다.
2. `argocd/`의 `REPLACE_ME`를 저장소 주소로 바꾼다. `gitops/clusters/c02.yaml`, `c03.yaml`의 `lattice.serviceNetwork`를 service network 이름(`PREFIX`를 바꿨다면 `<PREFIX>-sn`)에 맞춘다.
3. Lattice 주소를 정한다. 둘 중 하나가 필요하다.
   - **DNS(권장):** Lattice controller chart의 `installExternalDNSCRD=true`와 ExternalDNS의 CRD source를 켠다. Private hosted zone을 호출 VPC에 연결한다. `gw.c02.mesh.example.internal`이 자동으로 등록된다.
   - **직접 입력:** `.work/link-addresses.yaml`의 `linkAddresses`를 `gitops/clusters/c01.yaml`에 넣는다.
4. Progressive Syncs를 켠다. 켜지 않으면 `mesh-clusters`는 자동으로 sync되지 않는다.
5. `argocd/`를 적용한다. `ring` 순서가 0(호출 cluster)부터라, 처음 한 번은 c02와 c03을 먼저 수동 sync한다.

`mesh-apps` AppProject는 gateway의 AuthorizationPolicy 때문에 `mesh-system`에도 배포할 수 있다. `tools/lint.py`는 앱 values의 `namespace`가 `<name>-ns`인지 검사하지만, 앱 저장소 권한을 팀별로 나누는 환경에서는 이 AuthorizationPolicy를 별도 AppProject로 분리해야 한다. 두 AppProject가 같은 저장소를 읽으므로 `gitops/clusters`, `charts`, `argocd`에는 CODEOWNERS를 두고, `tools/lint.py`를 포함한 검사를 PR의 필수 검사로 걸어야 한다.

## 문제 해결

| 증상 | 확인할 것 |
|---|---|
| TLSRoute에 도메인이 없음 | Controller 로그, IAM, service network 이름(`env.sh`의 `SERVICE_NETWORK`) |
| 503, connection reset | Lattice target이 HEALTHY인지, SG 8080/15021, SNI와 hostname 일치 |
| `CERTIFICATE_VERIFY_FAILED` | Root CA가 같은지, link의 `trustDomain` |
| 403 | 서버의 `allowFrom`, 호출자의 ServiceAccount |
| 404 | 서버의 `exposed`, namespace와 서비스 이름 |
| Canary가 일시 정지됨 | 요청이 `minRequests`보다 적음, Prometheus에 `rollouts_pod_template_hash` label이 있는지 |

## 운영 전에 바꿀 것

- Root key를 AWS Private CA나 HSM에 보관
- intermediate CA에 이름 제한이 없어, 한 cluster의 CA key가 유출되면 다른 trust domain의 identity도 만들 수 있다
- controller IAM 정책을 필요한 action과 자원으로 축소
- 이미지를 digest로 고정, gateway replica 3 이상, canary 대기 시간과 기준값 조정
- 샘플 Prometheus를 운영용으로 교체
- metrics-server 설치. 없으면 HPA가 CPU 사용률을 읽지 못해 replica를 조정하지 않는다
- 이중화 cluster의 failover 설계. 이 구성에는 자동 failover가 없다
