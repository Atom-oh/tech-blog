# VPC CIDR이 겹치는 private EKS 클러스터의 Istio multi-cluster 연결: 실행 샘플

글: [posts/istio-multicluster-overlap.md](../../../posts/istio-multicluster-overlap.md)

**시험용입니다.** 시간당 요금이 드는 자원(EKS 2개, NAT gateway, NLB 2개, resource endpoint 4개, instance)을 만듭니다. 끝나면 바로 정리하세요.

## 조건

- CIDR이 같은 **기존 VPC 두 개**. script는 Name tag로 조회하며 VPC를 만들지 않습니다.
- VPC 1: NAT egress가 있는 private subnet 두 개(다른 AZ). VPC 2: IGW가 있고 NAT를 둘 public subnet 하나, 쓰지 않는 CIDR 두 개.
- 작업 host: AWS CLI v2, Session Manager plugin, `ssh`, `python3`. VPC 1의 private API에 route가 없어도 됩니다.

## `kind` 재현 (AWS 비용 없음)

Pod CIDR과 Service CIDR이 같은 클러스터 두 개입니다. VPC 경로, NLB, resource endpoint는 재현하지 않습니다.

```bash
export ISTIO_DIR=/path/to/istio-1.32.2
./kind/kind-overlap.sh up && ./kind/kind-overlap.sh check
./kind/variants.sh meshnetworks
./kind/variants.sh same-network
./kind/kind-overlap.sh down
```

## EKS

```bash
export C1_VPC_NAME=<vpc-1> C2_VPC_NAME=<vpc-2>
export C1_SUBNET_NAMES="<private-a> <private-b>" C2_NAT_SUBNET_NAME=<public-subnet-of-vpc-2>
# 선택: C2_SUBNET_CIDRS="10.0.3.0/24 10.0.4.0/24", OPERATOR_CIDR=<host의 /32, VPC 1 API 접근용>
cd scripts
./00-preflight.sh          # 읽기 전용. VPC2의 기존 CIDR과 겹치지 않는지 확인
./10-iam.sh && ./20-network.sh && ./30-clusters.sh && ./40-ops-instance.sh
./45-gateway-sg.sh && ./50-api-endpoint.sh && ./55-push-ops.sh
./ssh-ops.sh run 'cd lab && ./00-tools.sh && ./10-lbc.sh && ./20-istio.sh && ./30-remote-secrets.sh && ./40-apps.sh && ./50-check.sh'
                           # 여기의 50-check.sh는 timeout이 정상 (gateway 연결 전)
./70-gateway-endpoint.sh
./ssh-ops.sh run 'cd lab && ./50-check.sh && ./60-verify.sh'
./ssh-ops.sh run 'cd lab && ./70-failure.sh && ./75-failover-connect-timeout.sh'
./ssh-ops.sh run 'cd lab && ./80-idle.sh && ./85-idle-data-plane.sh && ./90-measure.sh'
./ssh-ops.sh pull results ./results
./90-audit.sh              # 각 단계 뒤에도 실행
./99-teardown.sh           # 마지막에 98-verify-gone.sh 실행. 모든 줄이 비어 있어야 함
```

`60-verify.sh`부터 `90-measure.sh`까지는 앞 단계가 만든 app을 씁니다. `20-istio.sh`가 만드는 root CA key는 작업 instance의 `~/certs`에만 있고 instance를 지우면 함께 없어집니다.

## `yaml/`

글의 `DestinationRule` 두 개입니다. 시험 script 안의 설정과 같은 값입니다.

## `measured/`

2026-12-30 서울 리전의 출력과 값입니다. IP, endpoint 이름, NLB 이름, hash는 예시 값으로 바꿨습니다. `latency.txt`는 `fortio` JSON에서 뽑았습니다. `idle-data-round3.log`의 첫 "warm requests"가 글의 2회차입니다(직전 요청 약 9분 뒤).
