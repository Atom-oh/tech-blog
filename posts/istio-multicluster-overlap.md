---
title: "VPC CIDR이 겹치는 private EKS 클러스터의 Istio multi-cluster 연결"
date: 2026-12-30
order: 36
description: "두 VPC가 같은 10.0.0.0/16이고 API server가 private-only일 때 Istio multi-primary multi-network를 VPC resource endpoint로 연결했습니다. 그대로 설치하면 실패하는 지점, 구성, idle connection과 control plane ENI 교체에서 본 문제를 쟀습니다."
tags: eks, istio, networking, aws, vpc-lattice
---

# VPC CIDR이 겹치는 private EKS 클러스터의 Istio multi-cluster 연결

<p class="lead">두 VPC의 CIDR이 같으면 VPC peering을 만들 수 없고, 상대 internal NLB와 private API endpoint의 주소는 <strong>자기 VPC의 주소 대역</strong>이 됩니다. 서울 리전에서 <code>10.0.0.0/16</code> VPC 두 개에 private-only EKS를 하나씩 만들고, Istio sidecar multi-primary multi-network를 <strong>VPC resource endpoint</strong>(VPC Lattice resource gateway + resource configuration)로 연결했습니다.</p>

<div class="callout warn"><strong>먼저 결론</strong><ul>
<li>공식 multi-network 절차에 internal NLB annotation만 더하면 <b>10번 모두 timeout</b>이었습니다. istiod가 상대 NLB 이름을 겹치는 대역의 주소로 해석합니다.</li>
<li>resource configuration의 custom domain을 <b>상대의 EKS endpoint 이름, NLB 이름 그대로</b> 두면 Istio 설정과 remote secret을 바꾸지 않고 연결됩니다. 10번 모두 <code>200</code>이었고 mTLS의 SPIFFE ID가 유지됐습니다.</li>
<li>이 경로의 VPC Lattice resource 연결과 NLB는 각각 idle timeout이 350초입니다. 420초 쉰 뒤 기본 설정의 sidecar는 <b>첫 요청이 timeout</b>이었습니다. <code>DestinationRule</code>의 <code>tcpKeepalive</code>를 설정한 client는 실패하지 않았습니다(비교 1회).</li>
<li>평균 지연은 같은 클러스터 안 호출보다 작은 요청에서 1.2~1.4ms, 64KiB에서 약 1.5ms 길었습니다.</li>
</ul></div>

<nav class="toc" markdown="1">

**목차**

1. [겹치는 대역의 종류별 영향](#overlap)
2. [시험 구성](#setup)
3. [그대로 설치하면 실패하는 지점](#fail)
4. [resource endpoint로 API server 연결](#api)
5. [east-west gateway 연결과 istiod의 주소 해석](#gateway)
6. [검증: identity, 정책, 한쪽 장애](#verify)
7. [idle connection](#idle)
8. [control plane ENI 교체](#eni)
9. [지연과 비용](#cost)
10. [다른 방안의 선택 기준](#options)
11. [주의점](#caveats)
12. [미검증 항목과 정리](#scope)
13. [참고 자료](#refs)

</nav>

<h2 id="overlap">1. 겹치는 대역의 종류별 영향</h2>

"IP가 겹친다"는 세 가지 다른 상황입니다.

| 겹치는 것 | single-network (Pod 직접 통신) | multi-network (east-west gateway) |
|---|---|---|
| Service CIDR | [공식 요건](https://istio.io/latest/docs/setup/install/multicluster/before-you-begin/) 위반 | 문제없음. 상대 ClusterIP로 packet을 보내지 않음 |
| Pod CIDR | 상대 Pod IP가 로컬 주소가 되어 도달하지 못함 | 지원 |
| VPC CIDR | 도달하지 못함 | Pod 경로는 해결되지만 **gateway 주소와 API server 주소**가 겹치므로 별도 연결이 필요 |

Pod CIDR과 Service CIDR이 겹치는 경우는 `kind` 클러스터 두 개를 같은 `10.244.0.0/16`, `10.96.0.0/16`으로 만들어 확인했습니다(Istio 1.32.2, MetalLB). network 이름을 다르게 두면 두 클러스터의 Pod IP가 같은데도 10번 모두 `200`이었습니다. **network 이름을 같게 두면** client sidecar의 endpoint가 상대 Pod IP(`10.244.0.9:8080`, 자기 클러스터에서는 다른 Pod의 주소)가 되어 10번 모두 timeout이었습니다. network 이름은 클러스터마다 다르게 줘야 합니다.

VPC CNI에서는 Pod IP가 VPC 주소이므로 VPC CIDR이 겹치면 Pod CIDR도 겹칠 수 있습니다. 아래는 이 경우입니다.

<h2 id="setup">2. 시험 구성</h2>

| 항목 | 값 |
|---|---|
| VPC | 기존 VPC 두 개, 둘 다 `10.0.0.0/16`, peering과 Transit Gateway(TGW) route 없음 |
| EKS | 1.36, `endpointPublicAccess=false`로 생성, 클러스터당 `t4g.large` node 2대 |
| Istio | 1.32.2, sidecar, multi-primary, `network1`/`network2`, `meshID` `mesh1`, 공통 root CA |
| east-west gateway | AWS Load Balancer Controller 3.8.0의 internal NLB(IP target), port 15443만 |
| 작업 위치 | VPC 2 안의 SSM 작업 instance(public IP 없음). 작업 host에서는 VPC 2로 route가 없음 |

<figure class="diagram" id="fig-path">
  <a href="/assets/istio-mc-overlap-path.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/istio-mc-overlap-path-mobile.svg" width="360" height="550">
    <img src="/assets/istio-mc-overlap-path.svg" width="960" height="470" alt="VPC 1의 sidecar는 VPC 1 안의 resource endpoint에 접속하고, VPC 2의 resource gateway가 internal NLB와 east-west gateway를 거쳐 Pod로 전달한다. istiod도 resource endpoint와 상대 resource gateway를 거쳐 상대 EKS API server에 접속한다.">
  </picture></a>
  <figcaption>resource endpoint 4개(방향마다 API, gateway), resource gateway 2개를 만듭니다. <a href="/assets/istio-mc-overlap-path.svg">데스크톱 그림 확대</a> · <a href="/assets/istio-mc-overlap-path-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

설치 절차 자체(`cacerts`, `gen-eastwest-gateway.sh`, `expose-services.yaml`, remote secret 교환)는 [kubernetes-docs의 multi-cluster 문서](https://www.atomai.click/kubernetes-docs/ko/service-mesh/istio/advanced/02-multi-cluster)와 같습니다. 달라지는 것은 다음 세 가지입니다.

1. east-west gateway Service를 internal NLB로 만들고, subnet과 security group을 지정하고, port는 15443만 엽니다.
2. 상대 API server와 상대 gateway를 resource endpoint로 연결합니다.
3. cross-VPC host에 `tcpKeepalive`를 설정합니다([7절](#idle)).

AWS Load Balancer Controller는 source range를 지정하지 않으면 [`0.0.0.0/0`이 기본값](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)입니다. internal NLB라도 SG에 그 규칙이 생기므로, ingress가 없는 SG를 미리 만들어 지정하고 resource gateway SG만 허용했습니다.

```yaml
# gen-eastwest-gateway.sh 출력에 더한 부분 (scripts/ops/eastwest.sh)
k8s:
  serviceAnnotations:
    service.beta.kubernetes.io/aws-load-balancer-type: external
    service.beta.kubernetes.io/aws-load-balancer-scheme: internal
    service.beta.kubernetes.io/aws-load-balancer-nlb-target-type: ip
    service.beta.kubernetes.io/aws-load-balancer-name: imc-c2-eastwest
    service.beta.kubernetes.io/aws-load-balancer-subnets: "<subnet-a>,<subnet-b>"
    service.beta.kubernetes.io/aws-load-balancer-security-groups: <미리 만든 SG>
    service.beta.kubernetes.io/aws-load-balancer-manage-backend-security-group-rules: "true"
  service:
    ports:
      - name: tls
        port: 15443
        targetPort: 15443
```

<h2 id="fail">3. 그대로 설치하면 실패하는 지점</h2>

API server만 연결하고 gateway 연결은 만들지 않은 상태에서 먼저 요청했습니다. `istioctl remote-clusters`는 `synced`였습니다. cluster1의 sidecar가 받은 `httpbin` endpoint는 상대 NLB의 private IP 두 개였습니다(IP는 예시 값).

```text
ENDPOINT             STATUS      OUTLIER CHECK
10.0.3.20:15443      HEALTHY     OK
10.0.4.20:15443      HEALTHY     OK
--- 10 requests from cluster1
command terminated with exit code 28      # 10번 모두 curl timeout
```

`remote-clusters`와 endpoint의 `HEALTHY`는 data plane 도달을 뜻하지 않습니다. gateway 주소가 NLB hostname이면 [istiod가 hostname을 해석](https://github.com/istio/istio/blob/release-1.32/pilot/pkg/model/network.go)해 sidecar에 IP를 내려줍니다. 그 IP는 상대 VPC에서는 NLB이지만 VPC 1에서는 자기 VPC 대역의 주소입니다.

<figure class="diagram" id="fig-dns">
  <a href="/assets/istio-mc-overlap-dns.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/istio-mc-overlap-dns-mobile.svg" width="360" height="610">
    <img src="/assets/istio-mc-overlap-dns.svg" width="960" height="360" loading="lazy" alt="구성 전에는 상대 NLB 이름이 VPC 1의 자기 대역 주소로 해석되어 10번 모두 timeout. resource endpoint 구성 후에는 VPC 1 안의 endpoint 주소로 해석되어 10번 모두 200.">
  </picture></a>
  <figcaption>istiod 재시작 없이 바뀌었습니다. <a href="/assets/istio-mc-overlap-dns.svg">데스크톱 그림 확대</a> · <a href="/assets/istio-mc-overlap-dns-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<h2 id="api">4. resource endpoint로 API server 연결</h2>

방향마다 세 객체를 만듭니다. 제공 VPC의 **resource gateway**, 대상을 domain 이름으로 지정한 **resource configuration**, 호출 VPC의 **resource VPC endpoint**입니다. service network는 만들지 않습니다.

핵심은 resource configuration의 **custom domain을 대상 domain과 같은 이름**으로 두는 것입니다. 호출 VPC에서는 원래 EKS endpoint 이름이 VPC 안의 endpoint 주소로 해석되므로 kubeconfig, 인증서 검증, `istioctl create-remote-secret`을 그대로 씁니다.

```bash
aws vpc-lattice create-resource-configuration --name imc-api1 --type SINGLE \
  --resource-gateway-identifier "$RGW" --protocol TCP --port-ranges 443 \
  --resource-configuration-definition \
    "{\"dnsResource\":{\"domainName\":\"$FQDN\",\"ipAddressType\":\"IPV4\"}}" \
  --custom-domain-name "$FQDN"

aws ec2 create-vpc-endpoint --vpc-endpoint-type Resource --vpc-id "$CONSUMER_VPC" \
  --subnet-ids "$S1" "$S2" --security-group-ids "$SG_EP" \
  --resource-configuration-arn "$RC_ARN" --private-dns-enabled \
  --dns-options "{\"PrivateDnsPreference\":\"SPECIFIED_DOMAINS_ONLY\",\"PrivateDnsSpecifiedDomains\":[\"$FQDN\"]}"
```

EKS endpoint 이름은 내 소유 domain이 아니므로 검증할 수 없습니다. 이때는 호출 측에서 [`SPECIFIED_DOMAINS_ONLY`로 정확한 FQDN을 지정](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-configuration.html)해야 private DNS가 만들어집니다. 상위 domain이나 wildcard를 지정하면 그 domain의 다른 traffic까지 VPC Lattice로 향합니다. 단일 resource endpoint는 생성 뒤의 DNS 설정 변경이 적용되지 않으므로 생성할 때 지정합니다.

security group은 cluster SG ← resource gateway SG(443), endpoint SG ← 호출 클러스터 cluster SG(443)입니다. VPC 2의 작업 instance에서 확인한 결과입니다(이름과 주소는 예시 값).

```text
$ dig +short EXAMPLE1.gr7.ap-northeast-2.eks.amazonaws.com
10.0.3.60                                   # VPC 2 안의 resource endpoint
subjectAltName: "EXAMPLE1.gr7.ap-northeast-2.eks.amazonaws.com" matches cert
< HTTP/2 401                                # 인증 없는 요청
$ kubectl --context c1 get nodes            # VPC 1 클러스터의 node 2대가 Ready
```

<h2 id="gateway">5. east-west gateway 연결과 istiod의 주소 해석</h2>

gateway도 같은 방법이며 대상과 custom domain이 **상대 NLB 이름**, port가 15443입니다. NLB SG는 resource gateway SG의 15443만 허용합니다.

만든 뒤 Istio 설정을 바꾸거나 istiod를 재시작하지 않았습니다. 마지막 endpoint를 생성하고 약 1분 뒤 확인했을 때 cluster1 sidecar의 endpoint는 VPC 1 안의 주소 하나(`10.0.3.50:15443`)였고 10번 모두 `200`이었습니다. 전환에 걸린 최소 시간은 재지 않았습니다.

`meshNetworks`에 gateway 주소를 정적으로 넣는 방법도 `kind`에서 확인했습니다. `topology.istio.io/network` label이 있는 gateway Service가 있으면 istiod는 **label로 발견한 주소만** endpoint에 썼고, `meshNetworks` 주소는 label을 제거한 뒤에야 쓰였습니다(1.32.2). [`ep_filters.go`](https://github.com/istio/istio/blob/release-1.32/pilot/pkg/xds/endpoints/ep_filters.go)가 해당 cluster의 gateway를 먼저 고르기 때문입니다. 정적 주소로 덮어쓰려면 label도 제거해야 하므로, EKS 구성에서는 DNS를 바꾸는 방식을 썼습니다.

<h2 id="verify">6. 검증: identity, 정책, 한쪽 장애</h2>

`helloworld` v1은 cluster1, v2는 cluster2에 두고 cluster1에서 20번 호출하면 v1 8번, v2 12번이었습니다. HTTP `200`만으로는 mTLS identity가 유지됐는지 알 수 없어, cluster2의 `httpbin`이 받은 `x-forwarded-client-cert` header와 `AuthorizationPolicy`를 확인했습니다.

```text
By=spiffe://cluster.local/ns/sample/sa/httpbin;...;URI=spiffe://cluster.local/ns/sample/sa/curl

# cluster2에 sample/curl principal만 허용하는 AuthorizationPolicy
sa/curl:  200
sa/other: RBAC: access denied 403
```

cluster2의 east-west gateway를 0개로 줄였을 때(client timeout 3초)는 다음과 같았습니다.

| `DestinationRule` | 정상 | gateway 0개 | 복구 |
|---|---|---|---|
| 없음 | v1 30, v2 27, 실패 3 | v1 37, **실패 23** | v1 34, v2 26 |
| `outlierDetection`만 | v1 35, v2 25 | v1 36, **실패 24** | v1 26, v2 34 |

첫 행 "정상"의 실패 3건은 gateway를 다시 만든 직후였고 NLB target 등록 중으로 추정합니다(원인은 확인하지 않았습니다).

`outlierDetection`만으로는 바뀌지 않았습니다. gateway Pod가 없어도 resource endpoint는 **TCP 연결을 받아 줍니다**. sidecar는 connect에 성공한 뒤 TLS handshake에서 멈추고, client timeout(3초)이 Envoy의 기본 `connectTimeout`(10초)보다 짧으면 실패가 기록되기 전에 요청이 취소됩니다. `connectTimeout`을 client timeout보다 짧게 둡니다.

```yaml
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: helloworld}
spec:
  host: helloworld.sample.svc.cluster.local
  trafficPolicy:
    outlierDetection: {consecutive5xxErrors: 3, interval: 5s, baseEjectionTime: 60s}
    connectionPool: {tcp: {connectTimeout: 1s}}
```

| 설정 | client timeout | 결과 | 가장 느린 요청 |
|---|---|---|---|
| `outlierDetection`만 | 15초 | v1 29, 실패 1 | 15.0초 |
| `+ connectTimeout: 1s` | 3초 | v1 60, 실패 0 | 1.14초 |

<h2 id="idle">7. idle connection</h2>

이 경로에는 350초 idle timeout이 두 개 있습니다. VPC Lattice의 [resource 연결](https://docs.aws.amazon.com/vpc-lattice/latest/ug/quotas.html)(문서는 TCP keepalive로 늘릴 수 있다고 적음)과 [NLB TCP listener](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/update-idle-timeout.html)(기본값, 변경 가능)입니다. **어느 쪽이 연결을 닫았는지는 분리해서 시험하지 않았습니다.** 같은 클러스터 안 대조는 두 구간을 모두 거치지 않습니다. 요청 5개를 보내고 쉰 뒤 다시 5개를 보냈습니다(client timeout 15초).

| 회차 | 쉰 시간 | 기본 설정 (cross-cluster) | `tcpKeepalive` (cross-cluster) | 같은 클러스터 안 |
|---|---|---|---|---|
| 1 | 420초 | **timeout 2** | 시험 안 함 | 시험 안 함 |
| 2 | 약 9분 | **timeout 2** | 무효 | 시험 안 함 |
| 3 | 420초 | **timeout 1** | timeout 0 | timeout 0 |

2회차의 `tcpKeepalive` 값은 `DestinationRule`을 다시 적용해 connection pool이 새로 만들어졌을 수 있어 쓰지 않습니다. 실패한 요청 뒤의 요청은 4~20ms에 `200`이었습니다. sidecar가 이미 닫힌 연결을 pool에 남겨 두고 있다가, 그 연결에 실린 요청이 응답을 받지 못한 것으로 판단합니다. Envoy의 connection 통계는 Istio 기본 설정에서 노출되지 않아 직접 확인하지 못했습니다.

```yaml
trafficPolicy:
  connectionPool:
    tcp:
      tcpKeepalive: {time: 200s, interval: 30s, probes: 3}
```

`time`은 350초보다 짧아야 합니다. 이 설정은 `DestinationRule`의 host마다 적용되므로 cluster를 넘는 host를 빠뜨리지 않아야 합니다. `meshConfig`의 전역 `tcpKeepalive`는 시험하지 않았습니다. 재시도가 설정된 요청은 결과가 다를 수 있으며, 긴 timeout 없이 요청하는 client는 더 오래 기다립니다.

istiod의 원격 watch는 data plane과 다르게 동작했습니다. 900초 동안 변화 없이 둔 뒤 cluster2의 Deployment를 0으로 줄이면 cluster1 sidecar의 endpoint에서 1초 뒤 사라졌고, 다시 늘리면 4초 뒤 나타났습니다(Pod 기동 포함).

<h2 id="eni">8. control plane ENI 교체</h2>

클러스터를 만들고 약 80분 뒤, 시험과 무관하게 **두 클러스터의 EKS control plane ENI가 모두 새 ENI로 바뀌었습니다**(07:04:47~07:05:13 UTC). EKS는 [upgrade나 control plane scaling 때 ENI를 다시 만듭니다](https://aws.amazon.com/blogs/containers/enable-private-access-to-the-amazon-eks-kubernetes-api-with-aws-privatelink/).

- resource configuration의 대상이 IP가 아니라 domain 이름이므로 설정은 바꾸지 않았습니다.
- 교체 약 9분 뒤(07:13) VPC 2에서 cluster1 API로 보낸 연결 몇 번이 `connection refused`였습니다. 1분 안에 다시 확인하니 20번 연속 `401`(연결 성공)이었습니다.
- 실패가 관찰된 것은 cluster2의 istiod가 cluster1 API를 보는 경로입니다. 이 방향은 직전 20분의 istiod log에 원격 watch 관련 warn/error가 없었고 `remote-clusters`가 `synced`였다는 것까지만 확인했습니다. endpoint 전파를 다시 잰 것은 반대 방향이며, cluster1이 cluster2의 변화를 2초, 3초 만에 받았습니다.

resource gateway가 이전 ENI 주소로 연결한 것으로 추정하지만 확인하지 못했습니다. domain 대상을 [다시 조회하는 주기](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-gateway.html)는 문서에서 찾지 못했고, 연결이 몇 분 동안 실패했는지도 재지 않았습니다. 이 구성을 운영하려면 양쪽 istiod의 원격 API 연결 오류와 `istioctl remote-clusters` 상태를 감시해야 합니다.

<h2 id="cost">9. 지연과 비용</h2>

`fortio` 1.76.0으로 cluster2의 같은 server에 60초씩 보냈습니다. "안"은 cluster2의 client, "cross"는 cluster1의 client입니다. 3번씩 번갈아 실행했고 모든 응답이 `200`이었습니다. 값은 3번의 범위(ms)입니다.

| 부하 | 경로 | 평균 | p50 | p90 | p99 |
|---|---|---|---|---|---|
| 200 qps, 연결 8, 작은 요청 | 안 | 2.24~2.26 | 2.45~2.47 | 2.91~2.92 | 3.84~4.11 |
| | cross | 3.42~3.64 | 3.43~3.49 | 3.93~3.96 | 7.7~14.5 |
| 50 qps, 연결 4, 64KiB | 안 | 3.16~3.18 | 3.17~3.23 | 3.88 | 5.08~5.42 |
| | cross | 4.62~4.72 | 4.54~4.56 | 4.98~5.05 | 9.0~9.4 |

`fortio` histogram의 이 구간 bucket 폭은 1ms이고 percentile은 bucket 안에서 보간한 값입니다. 작은 요청의 percentile은 대부분 3~4ms bucket 하나에 걸리므로, 경로 간 차이는 평균으로 비교합니다.

cross 경로에는 resource endpoint, resource gateway, NLB, east-west gateway가 모두 포함됩니다. 직접 routing이 가능한 구성과는 비교하지 않았고, AZ를 고정하지 않았습니다.

연결에 드는 시간 요금(서울, Pricing API, 2026-12-30 조회)은 resource endpoint가 resource당 $0.026/h, NLB가 $0.0225/h입니다. 4개 endpoint와 2개 NLB를 730시간 두면 약 $109이며, endpoint 요금이 AZ별이면 약 $185입니다. 어느 쪽인지는 청구로 확인하지 않았습니다. 데이터 처리 요금은 별도입니다.

<h2 id="options">10. 다른 방안의 선택 기준</h2>

아래는 문서를 검토한 결과이며 **resource endpoint 외에는 시험하지 않았습니다.** 비용은 클러스터 2개 양방향, 730시간 추정입니다.

| 방안 | 맞는 경우 | 제약 | 연결 비용/월 |
|---|---|---|---|
| 직접 routing (peering, TGW) | CIDR이 겹치지 않을 때 | VPC CIDR 중복에는 불가 | NLB 약 $33 |
| **resource endpoint** (이 글) | CIDR 중복, 연결 대상이 적을 때 | 단방향, 350초 idle timeout, endpoint와 gateway의 AZ가 겹쳐야 함 | 약 $109~185 |
| PrivateLink endpoint service | NLB 기반 구성이 표준일 때 | gateway 이름을 Route 53 private hosted zone으로 바꿔야 하고, API용 NLB는 ENI 교체에 맞춘 target 갱신 자동화 필요 | 약 $142 (2 AZ) |
| TGW + private NAT | 이미 TGW가 중심일 때 | 겹치지 않는 secondary CIDR, route 설계 | 약 $221 + 데이터 |
| VPC Lattice service로 서비스만 공개 | 메시를 합칠 필요가 없을 때 | Istio identity가 이어지지 않음 | 별도 |
| IPv6 클러스터 | 새로 만들 수 있을 때 | 클러스터 재생성 | 검토 부족 |

custom networking과 prefix delegation은 IP 부족 대책이며 겹치는 VPC 사이의 연결 수단이 아닙니다. ambient multicluster는 data plane 선택이므로 위 연결 방안 중 하나가 여전히 필요합니다. 클러스터가 3개 이상이면 endpoint 수가 방향 수에 비례해 늘어나므로 service network 방식과 다시 비교해야 합니다. 장기적으로는 IPAM으로 중복을 만들지 않는 편이 낫습니다.

sidecar의 [multicluster mesh와 multi-network는 Beta](https://istio.io/latest/docs/releases/feature-stages/)입니다.

<h2 id="caveats">11. 주의점</h2>

- resource VPC endpoint의 상태값은 `Available`(대문자 A)입니다. interface endpoint의 `available`만 기다리는 script는 끝나지 않습니다.
- cross-cluster 확인은 `remote-clusters`의 `synced`나 endpoint의 `HEALTHY`가 아니라 **실제 요청**으로 합니다.
- failover 시험의 client timeout이 `connectTimeout`보다 짧으면 `outlierDetection`이 동작하지 않는 것처럼 보입니다.
- idle 시간 없이 연속 요청만 보내면 idle timeout 문제가 나타나지 않습니다.
- `kind`에서 MetalLB 주소 범위는 `kind` docker network의 실제 subnet 안에서 잡아야 합니다. `/16`으로 가정해 범위를 잡았더니 subnet 밖이 되어 모든 요청이 timeout이었습니다.
- 정리할 때 `delete-resource-configuration`이 `ThrottlingException`으로, `eks delete-cluster`가 "update in progress"로 거부됐습니다. 삭제 호출은 재시도해야 합니다.
- 클러스터를 지운 뒤에도 EKS cluster security group(`eks-cluster-sg-*`)이 남았습니다. endpoint SG의 rule이 이 SG를 참조하고 있었기 때문으로 판단합니다. rule을 먼저 지우고 직접 삭제해야 했습니다.
- load가 높은 host에서는 `kind` 생성이 kubeadm timeout으로 실패해 timeout을 늘렸습니다.

<h2 id="scope">12. 미검증 항목과 정리</h2>

측정 조건은 같은 Region, 같은 account, 클러스터 2개, 2026-12-30 하루의 몇 시간입니다. 다음은 확인하지 않았습니다.

- cross-Region, cross-account, 클러스터 3개 이상
- ambient, IPv6, TGW, PrivateLink endpoint service 방식
- headless Service와 StatefulSet
- resource gateway의 domain 재조회 주기와 ENI 교체 시 중단 시간
- idle 뒤 실패를 만든 timeout이 VPC Lattice와 NLB 중 어느 쪽인지
- 장시간(하루 이상) 운영, 대역폭 한계
- resource endpoint 요금의 AZ별 과금 여부

실행 script와 `kind` 재현은 [`assets/data/istio-multicluster-overlap/`](../assets/data/istio-multicluster-overlap/README.md)에 있습니다. script는 기존 VPC를 Name tag로 조회하며 VPC를 만들지 않습니다. 정리는 `99-teardown.sh`(LoadBalancer Service → resource endpoint → resource configuration → resource gateway → node group, cluster → NAT, EIP → SG, subnet → IAM 순서)와 `98-verify-gone.sh`를 씁니다.

<h2 id="refs">13. 참고 자료</h2>

- [Istio multi-primary on different networks](https://istio.io/latest/docs/setup/install/multicluster/multi-primary_multi-network/)
- [Istio deployment models](https://istio.io/latest/docs/ops/deployment/deployment-models/)
- [VPC Lattice resource configuration](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-configuration.html)
- [VPC Lattice resource gateway](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-gateway.html)
- [VPC Lattice quotas](https://docs.aws.amazon.com/vpc-lattice/latest/ug/quotas.html)
- [EKS cluster API server endpoint](https://docs.aws.amazon.com/eks/latest/userguide/cluster-endpoint.html)
