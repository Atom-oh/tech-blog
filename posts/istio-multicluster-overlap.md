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
<li>API server만 resource endpoint로 연결하고 gateway는 internal NLB로만 두면 <b>10번 모두 timeout</b>이었습니다. istiod가 상대 NLB 이름을 겹치는 대역의 주소로 해석합니다.</li>
<li>resource configuration의 custom domain을 <b>상대의 EKS endpoint 이름, NLB 이름 그대로</b> 두면 Istio 설정과 remote secret을 바꾸지 않고 연결됩니다. 10번 모두 <code>200</code>이었고 mTLS의 SPIFFE ID가 유지됐습니다.</li>
<li>이 경로의 VPC Lattice resource 연결과 NLB는 idle timeout 기본값이 각각 350초입니다. 기본 설정의 sidecar는 첫 시험 3회(420초 쉰 뒤 2회, 약 9분 쉰 뒤 1회)와 재실행에서 <b>idle 뒤 요청 1~2개가 timeout</b>이었습니다. 재실행에서 NLB를 900초로 올려도 같은 실패가 났습니다(1회). <code>DestinationRule</code>의 <code>tcpKeepalive</code>를 설정한 client는 실패하지 않았습니다.</li>
<li>평균 지연은 같은 클러스터 안 호출보다 길었습니다. 작은 요청은 첫 시험 1.2~1.4ms, 재실행 2.3~2.6ms, 64KiB는 첫 시험 약 1.5ms, 재실행 2.6~2.8ms였습니다.</li>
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

Pod CIDR과 Service CIDR이 겹치는 경우는 `kind` 클러스터 두 개를 같은 `10.244.0.0/16`, `10.96.0.0/16`으로 만들어 확인했습니다(Istio 1.32.2, MetalLB). network 이름을 다르게 두면 두 클러스터의 Pod IP가 같은데도 10번 모두 `200`이었습니다. **network 이름을 같게 두면** client sidecar의 endpoint가 상대 Pod IP(`10.244.0.9:8080`, 자기 클러스터의 Pod CIDR 안이라 상대 클러스터로 나가지 않는 주소)가 되어 10번 모두 timeout이었습니다. network 이름은 클러스터마다 다르게 줘야 합니다.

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
  <figcaption>resource endpoint 4개(방향마다 API, gateway)와 resource gateway 2개(VPC마다 1개)를 만듭니다. <a href="/assets/istio-mc-overlap-path.svg">데스크톱 그림 확대</a> · <a href="/assets/istio-mc-overlap-path-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

설치 절차 자체(`cacerts`, `gen-eastwest-gateway.sh`, `expose-services.yaml`, remote secret 교환)는 [kubernetes-docs의 multi-cluster 문서](https://www.atomai.click/kubernetes-docs/ko/service-mesh/istio/advanced/02-multi-cluster)와 같습니다. 달라지는 것은 다음 세 가지입니다.

1. east-west gateway Service를 internal NLB로 만들고, subnet과 security group(SG)을 지정하고, port는 15443만 엽니다.
2. 상대 API server와 상대 gateway를 resource endpoint로 연결합니다.
3. cross-VPC host에 `tcpKeepalive`를 설정합니다([7절](#idle)).

AWS Load Balancer Controller는 source range를 지정하지 않으면 [`0.0.0.0/0`이 기본값](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)입니다. internal NLB라도 SG에 그 규칙이 생기므로, ingress가 없는 SG를 미리 만들어 지정하고 resource gateway SG만 허용했습니다.

`eastwest.sh`에서 볼 줄은 다음입니다. `aws-load-balancer-scheme: internal`은 NLB를 internal로 만들고, `aws-load-balancer-security-groups`는 미리 만든 SG를 붙여 `0.0.0.0/0` 규칙이 생기지 않게 합니다. SG를 직접 지정하면 controller가 target 쪽 규칙을 만들지 않으므로 `manage-backend-security-group-rules: "true"`를 함께 둡니다. `ports`에는 15443만 남겨 공식 script의 15021, 15012, 15017은 열지 않습니다.

<details class="code" data-src="scripts/ops/eastwest.sh" markdown="1">
<summary>script: internal NLB용 east-west gateway IstioOperator <code>scripts/ops/eastwest.sh</code></summary>

```bash
#!/usr/bin/env bash
# eastwest.sh NETWORK LB_NAME SUBNETS SECURITY_GROUP
# samples/multicluster/gen-eastwest-gateway.sh output with three changes:
#   internal NLB with our subnets and security group (never 0.0.0.0/0), and only port 15443.
cat <<YAML
apiVersion: install.istio.io/v1alpha1
kind: IstioOperator
metadata:
  name: eastwest
spec:
  profile: empty
  components:
    ingressGateways:
      - name: istio-eastwestgateway
        enabled: true
        label:
          istio: eastwestgateway
          app: istio-eastwestgateway
          topology.istio.io/network: $1
        k8s:
          env:
            - name: ISTIO_META_REQUESTED_NETWORK_VIEW
              value: $1
          serviceAnnotations:
            service.beta.kubernetes.io/aws-load-balancer-type: external
            service.beta.kubernetes.io/aws-load-balancer-scheme: internal
            service.beta.kubernetes.io/aws-load-balancer-nlb-target-type: ip
            service.beta.kubernetes.io/aws-load-balancer-name: $2
            service.beta.kubernetes.io/aws-load-balancer-subnets: "$3"
            service.beta.kubernetes.io/aws-load-balancer-security-groups: $4
            service.beta.kubernetes.io/aws-load-balancer-manage-backend-security-group-rules: "true"
          service:
            ports:
              - name: tls
                port: 15443
                targetPort: 15443
  values:
    gateways:
      istio-ingressgateway:
        injectionTemplate: gateway
    global:
      network: $1
YAML
```

</details>

istiod 설치는 `20-istio.sh`가 두 클러스터에 같은 순서로 합니다. 공통 root CA로 `cacerts`를 만들고, `istio-system` namespace에 `topology.istio.io/network` label을 붙이고, 클러스터마다 다른 `clusterName`과 `network`를 주고, `expose-services.yaml`을 적용합니다.

<details class="code" data-src="scripts/ops/20-istio.sh" markdown="1">
<summary>script: root CA, istiod, east-west gateway 설치 <code>scripts/ops/20-istio.sh</code></summary>

```bash
#!/usr/bin/env bash
# Shared root CA, istiod (multi-primary, one network name per cluster) and the east-west gateways.
source "$(dirname "$0")/common.sh"
H="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/certs && cd ~/certs
make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" root-ca >/dev/null
make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" cluster1-cacerts cluster2-cacerts >/dev/null
for i in 1 2; do
  k="kubectl --context c$i"
  $k create namespace istio-system
  $k -n istio-system create secret generic cacerts \
    --from-file=cluster$i/ca-cert.pem --from-file=cluster$i/ca-key.pem \
    --from-file=cluster$i/root-cert.pem --from-file=cluster$i/cert-chain.pem
  $k label namespace istio-system topology.istio.io/network=network$i
  istioctl install --context "c$i" -y --set profile=minimal --set values.global.meshID=mesh1 \
    --set values.global.multiCluster.clusterName=cluster$i --set values.global.network=network$i \
    --set meshConfig.accessLogFile=/dev/stdout
  s1="S${i}_1" s2="S${i}_2" sg="SG_GW$i"
  "$H/eastwest.sh" network$i "$P-c$i-eastwest" "${!s1},${!s2}" "${!sg}" | istioctl install --context "c$i" -y -f -
  $k apply -n istio-system -f "$ISTIO_DIR/samples/multicluster/expose-services.yaml"
done
```

</details>

<h2 id="fail">3. 그대로 설치하면 실패하는 지점</h2>

API server만 연결하고 gateway 연결은 만들지 않은 상태에서 먼저 요청했습니다. `istioctl remote-clusters`는 `synced`였습니다. cluster1의 sidecar가 받은 `httpbin` endpoint는 상대 NLB의 private IP 두 개였습니다(IP는 예시 값). 이때 NLB의 SG에는 ingress 규칙이 없었고, 뒤의 `70-gateway-endpoint.sh`는 SG 규칙 추가와 resource endpoint 생성을 함께 합니다. 규칙이 있었더라도 두 VPC 사이에 route가 없으므로 VPC 1에서 이 주소로 보낸 packet은 상대 VPC에 가지 않습니다.

아래 파일은 `30-remote-secrets.sh`, `40-apps.sh`, `50-check.sh`의 출력에 따로 실행한 `nslookup`과 istiod log를 이어 붙인 것입니다. endpoint 두 줄(`10.0.3.20:15443`, `10.0.4.20:15443`)이 상대 NLB의 private IP이고, `exit code 28`은 `curl` timeout입니다.

2026-12-31 재실행에서는 gateway Service를 만든 직후 istiod가 상대 NLB 이름을 해석하지 못해(`could not resolve hostname`) sidecar의 endpoint가 상대 Pod IP였습니다. 약 3분 뒤 해석에 성공하자 NLB의 private IP(이번에는 하나)로 바뀌었고 10번 모두 timeout이었습니다. `50-check.sh`의 endpoint가 NLB 주소가 아니면 몇 분 뒤 다시 실행합니다.

<details class="code" data-src="measured/baseline-before-gateway-endpoints.log" markdown="1">
<summary>출력: gateway 연결 전, 10번 모두 timeout <code>measured/baseline-before-gateway-endpoints.log</code></summary>

```text
secret/istio-remote-secret-cluster1 created
secret/istio-remote-secret-cluster2 created
Waiting for deployment "httpbin" rollout to finish: 0 of 1 updated replicas are available...
deployment "httpbin" successfully rolled out
deployment "curl" successfully rolled out
deployment "curl" successfully rolled out
--- istiod cluster1 remote clusters
NAME         SECRET                                        STATUS     ISTIOD                      REVISION
cluster1                                                   synced     istiod-76488b5444-2pmpd     default
cluster2     istio-system/istio-remote-secret-cluster2     synced     istiod-76488b5444-2pmpd     default
--- endpoints of httpbin seen by the client sidecar in cluster1
ENDPOINT             STATUS      OUTLIER CHECK     CLUSTER
10.0.3.20:15443     HEALTHY     OK                outbound|8000||httpbin.sample.svc.cluster.local
10.0.4.20:15443     HEALTHY     OK                outbound|8000||httpbin.sample.svc.cluster.local
--- east-west gateway Services
imc-c1-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com
imc-c2-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com
--- 10 requests from cluster1
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
     10 000
--- NLB2 resolved in VPC2 (where it lives)
10.0.4.20
--- NLB2 resolved inside cluster1
Server:		<cluster-dns>
Address:	<cluster-dns>:53

Non-authoritative answer:

Non-authoritative answer:
Name:	imc-c2-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com
Address: 10.0.4.20

---
2026-12-30T06:15:15.655519Z	info	delta	CDS: PUSH for node:istio-eastwestgateway-7df59fb447-xxzsz.istio-system resources:35 removed:0 size:30.7kB cached:0/17
2026-12-30T06:15:15.655675Z	warn	ads	Workload istiod on network network2 does not support mTLS or double-HBONE, skipping
2026-12-30T06:15:15.655801Z	warn	ads	Workload istiod on network network2 does not support mTLS or double-HBONE, skipping
2026-12-30T06:15:15.655894Z	warn	ads	Workload istio-eastwestgateway on network network2 does not support mTLS or double-HBONE, skipping
2026-12-30T06:15:15.656410Z	info	delta	EDS: PUSH for node:istio-eastwestgateway-7df59fb447-xxzsz.istio-system resources:34 removed:0 size:5.2kB empty:2 cached:0/34 unknown-identity:0
2026-12-30T06:15:15.656565Z	warn	ads	Workload istiod on network network2 does not support mTLS or double-HBONE, skipping
2026-12-30T06:15:15.656675Z	warn	ads	Workload istiod on network network2 does not support mTLS or double-HBONE, skipping
2026-12-30T06:15:15.656748Z	info	delta	LDS: PUSH for node:istio-eastwestgateway-7df59fb447-xxzsz.istio-system resources:1 removed:0 size:19.8kB
```

</details>

<details class="code" data-src="scripts/ops/50-check.sh" markdown="1">
<summary>script: endpoint 주소와 요청 10번 확인 <code>scripts/ops/50-check.sh</code></summary>

```bash
#!/usr/bin/env bash
# What cluster1 resolves for httpbin, and ten requests from cluster1.
source "$(dirname "$0")/common.sh"
echo "--- istiod cluster1 remote clusters";  istioctl --context c1 remote-clusters
echo "--- endpoints of httpbin seen by the client sidecar in cluster1"
istioctl --context c1 proxy-config endpoints deploy/curl -n sample --cluster 'outbound|8000||httpbin.sample.svc.cluster.local'
echo "--- east-west gateway Services"
for k in k1 k2; do $k -n istio-system get svc istio-eastwestgateway -o jsonpath='{.status.loadBalancer.ingress[0].hostname}{"\n"}'; done
echo "--- 10 requests from cluster1"
for _ in $(seq 10); do
  k1 -n sample exec deploy/curl -c curl -- curl -s -o /dev/null -w '%{http_code}\n' --max-time 8 http://httpbin:8000/status/200 || true
done | sort | uniq -c
```

</details>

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

`expose.sh`가 resource configuration 하나와 resource endpoint 하나를 만듭니다. `dnsResource.domainName`과 `--custom-domain-name`에 **같은 `$fqdn`**을 넣는 것, endpoint의 `--dns-options`에 그 FQDN만 지정하는 것이 핵심입니다. `50-api-endpoint.sh`는 SG 규칙과 resource gateway를 만든 뒤 `expose.sh`를 방향마다 한 번씩 부릅니다.

<details class="code" data-src="scripts/expose.sh" markdown="1">
<summary>script: resource configuration과 resource endpoint 생성 <code>scripts/expose.sh</code></summary>

```bash
#!/usr/bin/env bash
# expose.sh NAME RESOURCE_GATEWAY FQDN PORT CONSUMER_VPC ENDPOINT_SG SUBNET1 SUBNET2 STATE_RC STATE_VPCE
# The custom domain name equals the target FQDN, so clients in the consumer VPC keep using the original name.
source "$(dirname "$0")/env.sh"
name=$1 rgw=$2 fqdn=$3 port=$4 vpc=$5 sg=$6 s1=$7 s2=$8 rc_var=$9 ep_var=${10}
fresh "$rc_var" "$ep_var"
bind

save "$rc_var" "$(aws vpc-lattice create-resource-configuration --name "$name" --type SINGLE \
  --resource-gateway-identifier "$rgw" --protocol TCP --port-ranges "$port" \
  --resource-configuration-definition "{\"dnsResource\":{\"domainName\":\"$fqdn\",\"ipAddressType\":\"IPV4\"}}" \
  --custom-domain-name "$fqdn" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
rc=${!rc_var}
until [[ $(aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$rc" --query status --output text) == ACTIVE ]]; do sleep 5; done
arn=$(aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$rc" --query arn --output text)

# SPECIFIED_DOMAINS_ONLY: the domain is not "verified" (we do not own it), so it has to be listed here.
# Set it at creation; a single-resource endpoint does not apply later DNS option changes.
save "$ep_var" "$(aws ec2 create-vpc-endpoint --vpc-endpoint-type Resource --vpc-id "$vpc" \
  --subnet-ids "$s1" "$s2" --security-group-ids "$sg" --resource-configuration-arn "$arn" \
  --private-dns-enabled \
  --dns-options "{\"PrivateDnsPreference\":\"SPECIFIED_DOMAINS_ONLY\",\"PrivateDnsSpecifiedDomains\":[\"$fqdn\"]}" \
  --tag-specifications "$(tagspec vpc-endpoint "$name")" --query VpcEndpoint.VpcEndpointId --output text)"
ep=${!ep_var}
# Resource endpoints report "Available" (capital A), unlike interface endpoints, so compare case-insensitively.
until s=$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$ep" --query 'VpcEndpoints[0].State' --output text) && [[ ${s,,} == available ]]; do
  [[ ${s,,} == failed || ${s,,} == rejected ]] && { echo "endpoint $ep: $s"; exit 1; }; sleep 10
done
```

</details>

<details class="code" data-src="scripts/50-api-endpoint.sh" markdown="1">
<summary>script: SG, resource gateway, API server 양방향 연결 <code>scripts/50-api-endpoint.sh</code></summary>

```bash
#!/usr/bin/env bash
# Each cluster's private API endpoint, reachable from the OTHER VPC under its unchanged DNS name:
# resource gateway (provider VPC) + resource configuration + resource VPC endpoint (consumer VPC).
source "$(dirname "$0")/env.sh"
fresh SG_RGW1 SG_RGW2 SG_EP1 SG_EP2 RGW1 RGW2 RC_API1 VPCE_API1 RC_API2 VPCE_API2
bind

save SG_RGW1 "$(new_sg "$V1" "$P-rgw1" "resource gateway in VPC1")"
save SG_RGW2 "$(new_sg "$V2" "$P-rgw2" "resource gateway in VPC2")"
save SG_EP1 "$(new_sg "$V1" "$P-ep1" "resource endpoints in VPC1")"
save SG_EP2 "$(new_sg "$V2" "$P-ep2" "resource endpoints in VPC2")"
allow_from_sg "$CSG1" 443 "$SG_RGW1"          # cluster 1 API accepts its resource gateway
allow_from_sg "$CSG2" 443 "$SG_RGW2"
allow_from_sg "$SG_EP1" 443 "$CSG1"           # cluster 1 pods (istiod) reach the endpoint for API 2
allow_from_sg "$SG_EP2" 443 "$CSG2"           # cluster 2 pods (istiod) reach the endpoint for API 1
allow_from_sg "$SG_EP2" 443 "$SG_OPS"         # ops instance reaches API 1

save RGW1 "$(aws vpc-lattice create-resource-gateway --name "$P-rgw1" --vpc-identifier "$V1" --subnet-ids "$S1_1" "$S1_2" \
  --security-group-ids "$SG_RGW1" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
save RGW2 "$(aws vpc-lattice create-resource-gateway --name "$P-rgw2" --vpc-identifier "$V2" --subnet-ids "$S2_1" "$S2_2" \
  --security-group-ids "$SG_RGW2" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
for g in "$RGW1" "$RGW2"; do
  until [[ $(aws vpc-lattice get-resource-gateway --resource-gateway-identifier "$g" --query status --output text) == ACTIVE ]]; do sleep 5; done
done

"$(dirname "$0")/expose.sh" "$P-api1" "$RGW1" "$EP1" 443 "$V2" "$SG_EP2" "$S2_1" "$S2_2" RC_API1 VPCE_API1
"$(dirname "$0")/expose.sh" "$P-api2" "$RGW2" "$EP2" 443 "$V1" "$SG_EP1" "$S1_1" "$S1_2" RC_API2 VPCE_API2
```

</details>

EKS endpoint 이름은 내 소유 domain이 아니므로 검증할 수 없습니다. 이때는 호출 측에서 [`SPECIFIED_DOMAINS_ONLY`로 정확한 FQDN을 지정](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-configuration.html)해야 private DNS가 만들어집니다. 상위 domain이나 wildcard를 지정하면 그 domain의 다른 traffic까지 VPC Lattice로 향합니다. 단일 resource endpoint는 생성 뒤의 DNS 설정 변경이 적용되지 않으므로 생성할 때 지정합니다.

security group은 cluster SG ← resource gateway SG(443), endpoint SG ← 호출 클러스터 cluster SG(443)입니다. VPC 2의 작업 instance에서 확인한 결과입니다(이름과 주소는 예시 값).

`dig` 결과가 VPC 2 안의 주소(`10.0.3.60`)이고, 인증서의 `subjectAltName`이 원래 endpoint 이름과 일치하며, 인증 없는 요청은 `401`입니다. kubeconfig를 고치지 않고 `kubectl get nodes`가 양쪽에서 동작했습니다.

<details class="code" data-src="measured/api-endpoint-check.log" markdown="1">
<summary>출력: VPC 2에서 본 cluster1 API 연결 확인 <code>measured/api-endpoint-check.log</code></summary>

```text
NAME                                            STATUS   ROLES    AGE   VERSION
ip-10-0-2-11.ap-northeast-2.compute.internal   Ready    <none>   14m   v1.36.8-eks-5a71a98
ip-10-0-3-11.ap-northeast-2.compute.internal   Ready    <none>   14m   v1.36.8-eks-5a71a98
NAME                                            STATUS   ROLES    AGE   VERSION
ip-10-0-3-12.ap-northeast-2.compute.internal   Ready    <none>   14m   v1.36.8-eks-5a71a98
ip-10-0-4-11.ap-northeast-2.compute.internal   Ready    <none>   14m   v1.36.8-eks-5a71a98
--- DNS
10.0.3.60
---
10.0.4.60
10.0.3.61
--- TLS to cluster1 API by its own name
*   Trying 10.0.3.60:443...
*   subject: CN=kube-apiserver
*   subjectAltName: "EXAMPLE1.gr7.ap-northeast-2.eks.amazonaws.com" matches cert's "EXAMPLE1.gr7.ap-northeast-2.eks.amazonaws.com"
* using HTTP/2
* [HTTP/2] [1] OPENED stream for https://EXAMPLE1.gr7.ap-northeast-2.eks.amazonaws.com/version
* [HTTP/2] [1] [:method: GET]
* [HTTP/2] [1] [:scheme: https]
* [HTTP/2] [1] [:authority: EXAMPLE1.gr7.ap-northeast-2.eks.amazonaws.com]
* [HTTP/2] [1] [:path: /version]
* [HTTP/2] [1] [user-agent: curl/8.21.0]
* [HTTP/2] [1] [accept: */*]
> GET /version HTTP/2
< HTTP/2 401 
```

</details>

<h2 id="gateway">5. east-west gateway 연결과 istiod의 주소 해석</h2>

gateway도 같은 방법이며 대상과 custom domain이 **상대 NLB 이름**, port가 15443입니다. NLB SG는 resource gateway SG의 15443만 허용합니다.

`70-gateway-endpoint.sh`는 NLB 이름을 조회해 같은 `expose.sh`에 넘깁니다. ingress 규칙은 NLB SG ← resource gateway SG, endpoint SG ← 호출 클러스터 SG의 15443뿐입니다.

<details class="code" data-src="scripts/70-gateway-endpoint.sh" markdown="1">
<summary>script: east-west gateway NLB 양방향 연결 <code>scripts/70-gateway-endpoint.sh</code></summary>

```bash
#!/usr/bin/env bash
# Each east-west gateway NLB, reachable from the other VPC under the NLB's own DNS name.
# istiod resolves that name itself, so no Istio setting changes.
source "$(dirname "$0")/env.sh"
fresh RC_GW1 VPCE_GW1 RC_GW2 VPCE_GW2
bind
for i in 1 2; do
  save "NLB$i" "$(aws elbv2 describe-load-balancers --names "$P-c$i-eastwest" --query 'LoadBalancers[0].DNSName' --output text)"
done
allow_from_sg "$SG_GW1" 15443 "$SG_RGW1"   # each NLB accepts only the resource gateway in its own VPC
allow_from_sg "$SG_GW2" 15443 "$SG_RGW2"
allow_from_sg "$SG_EP1" 15443 "$CSG1"   # cluster 1 pods dial gateway 2 through the endpoint in VPC1
allow_from_sg "$SG_EP2" 15443 "$CSG2"
"$(dirname "$0")/expose.sh" "$P-gw1" "$RGW1" "$NLB1" 15443 "$V2" "$SG_EP2" "$S2_1" "$S2_2" RC_GW1 VPCE_GW1
"$(dirname "$0")/expose.sh" "$P-gw2" "$RGW2" "$NLB2" 15443 "$V1" "$SG_EP1" "$S1_1" "$S1_2" RC_GW2 VPCE_GW2
```

</details>

만든 뒤 Istio 설정을 바꾸거나 istiod를 재시작하지 않았습니다. 마지막 endpoint를 생성하고 약 1분 뒤 확인했을 때 cluster1 sidecar의 endpoint는 VPC 1 안의 주소 하나(`10.0.3.50:15443`)였고 10번 모두 `200`이었습니다. 전환에 걸린 최소 시간은 재지 않았습니다. resource endpoint는 Availability Zone(AZ)이 다른 subnet 두 개에 만들었지만 sidecar의 endpoint는 연결 전 2개에서 연결 후 1개가 됐습니다. 주소가 하나만 보인 이유와 AZ 장애 때의 동작은 시험하지 않았습니다. 재실행에서는 연결 전과 후 모두 1개였고, 연결 후 10번 모두 `200`이었습니다.

<details class="code" data-src="measured/after-gateway-endpoints.log" markdown="1">
<summary>출력: gateway 연결 후, 10번 모두 200 <code>measured/after-gateway-endpoints.log</code></summary>

```text
--- istiod cluster1 remote clusters
NAME         SECRET                                        STATUS     ISTIOD                      REVISION
cluster1                                                   synced     istiod-76488b5444-2pmpd     default
cluster2     istio-system/istio-remote-secret-cluster2     synced     istiod-76488b5444-2pmpd     default
--- endpoints of httpbin seen by the client sidecar in cluster1
ENDPOINT             STATUS      OUTLIER CHECK     CLUSTER
10.0.3.50:15443     HEALTHY     OK                outbound|8000||httpbin.sample.svc.cluster.local
--- east-west gateway Services
imc-c1-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com
imc-c2-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com
--- 10 requests from cluster1
     10 200
--- NLB2 resolved inside cluster1
Server:		<cluster-dns>
Address:	<cluster-dns>:53

Name:	imc-c2-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com
Address: 10.0.3.50
```

</details>

`meshNetworks`에 gateway 주소를 정적으로 넣는 방법도 `kind`에서 확인했습니다. `topology.istio.io/network` label이 있는 gateway Service가 있으면 istiod는 **label로 발견한 주소만** endpoint에 썼고, `meshNetworks` 주소는 label을 제거한 뒤에야 쓰였습니다(1.32.2). [`ep_filters.go`](https://github.com/istio/istio/blob/release-1.32/pilot/pkg/xds/endpoints/ep_filters.go)가 해당 cluster의 gateway를 먼저 고르기 때문입니다. 정적 주소로 덮어쓰려면 label도 제거해야 하므로, EKS 구성에서는 DNS를 바꾸는 방식을 썼습니다.

`variants.sh meshnetworks`의 출력에서 label이 있을 때의 endpoint는 label로 발견한 `172.18.255.200`이고, label을 제거한 뒤에는 `meshNetworks`에 넣은 `172.18.255.201`입니다(주소는 예시 값). network 이름을 같게 둔 경우([1절](#overlap))의 출력도 함께 둡니다.

<details class="code" data-src="measured/kind-meshnetworks.log" markdown="1">
<summary>출력: label 발견 주소와 meshNetworks의 우선순위 <code>measured/kind-meshnetworks.log</code></summary>

```text
service/eastwest-alt created
service/eastwest-alt selector updated
configmap/istio patched
deployment.apps/istiod restarted
Waiting for deployment "istiod" rollout to finish: 1 old replicas are pending termination...
Waiting for deployment "istiod" rollout to finish: 1 old replicas are pending termination...
deployment "istiod" successfully rolled out
=== labelled Service 172.18.255.200 + meshNetworks 172.18.255.201
--- endpoints of httpbin as cluster1 sees them
ENDPOINT                  STATUS      OUTLIER CHECK     CLUSTER
172.18.255.200:15443     HEALTHY     OK                outbound|8000||httpbin.sample.svc.cluster.local
--- 10 requests
     10 200
service/istio-eastwestgateway unlabeled
=== label removed: meshNetworks address only
--- endpoints of httpbin as cluster1 sees them
ENDPOINT                  STATUS      OUTLIER CHECK     CLUSTER
172.18.255.201:15443     HEALTHY     OK                outbound|8000||httpbin.sample.svc.cluster.local
--- 10 requests
     10 200
service/istio-eastwestgateway labeled
configmap/istio patched
deployment.apps/istiod restarted
Waiting for deployment "istiod" rollout to finish: 1 old replicas are pending termination...
Waiting for deployment "istiod" rollout to finish: 1 old replicas are pending termination...
deployment "istiod" successfully rolled out
service "eastwest-alt" deleted from istio-system namespace
```

</details>

<details class="code" data-src="measured/kind-same-network.log" markdown="1">
<summary>출력: network 이름을 같게 둔 경우 <code>measured/kind-same-network.log</code></summary>

```text
--- endpoints of httpbin as cluster1 sees them
ENDPOINT            STATUS      OUTLIER CHECK     CLUSTER
10.244.0.9:8080     HEALTHY     OK                outbound|8000||httpbin.sample.svc.cluster.local
--- pod IPs (cluster1 / cluster2)
istio-system/istiod-59d87cc967-5nnbv 10.244.0.15
sample/curl-67f4dc58b-rshff 10.244.0.16
istio-system/istiod-74b5b8d96-mj52l 10.244.0.6
sample/httpbin-6594cb8444-bjc94 10.244.0.9
--- 10 requests
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
command terminated with exit code 28
     10 000
```

</details>

<details class="code" data-src="kind/kind-overlap.sh" markdown="1">
<summary>script: CIDR이 같은 kind 클러스터 2개 <code>kind/kind-overlap.sh</code></summary>

```bash
#!/usr/bin/env bash
# Local reproduction: two kind clusters with IDENTICAL pod and Service CIDRs, Istio multi-primary multi-network.
# Needs docker, kind, kubectl, openssl and an unpacked Istio release in $ISTIO_DIR.
#   ./kind-overlap.sh up                 create both clusters, Istio, gateways, remote secrets, apps
#   ./kind-overlap.sh check              send requests from cluster1 and print the endpoints it uses
#   ./kind-overlap.sh down
set -euo pipefail
ISTIO_DIR="${ISTIO_DIR:?path of the unpacked istio release}"
METALLB_VERSION="${METALLB_VERSION:-v0.15.2}"
WORK="${WORK:-$HOME/.istio-mc/kind}"; mkdir -p "$WORK"
export KUBECONFIG="$WORK/kubeconfig"
I="$ISTIO_DIR/bin/istioctl"
NET1="${NET1:-network1}" NET2="${NET2:-network2}"

k1() { kubectl --context kind-cluster1 "$@"; }
k2() { kubectl --context kind-cluster2 "$@"; }

certs() { # one root CA shared by both clusters
  mkdir -p "$WORK/certs"
  ( cd "$WORK/certs"
    make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" root-ca >/dev/null
    make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" cluster1-cacerts cluster2-cacerts >/dev/null )
}

mesh() { # context cluster network lb-range
  local ctx=$1 name=$2 net=$3 range=$4 k="kubectl --context $1"
  $k create namespace istio-system
  $k -n istio-system create secret generic cacerts $(for f in ca-cert ca-key root-cert cert-chain; do echo "--from-file=$f.pem=$WORK/certs/$name/$f.pem"; done)
  $k label namespace istio-system "topology.istio.io/network=$net"
  $k apply -f "https://raw.githubusercontent.com/metallb/metallb/$METALLB_VERSION/config/manifests/metallb-native.yaml" >/dev/null
  $k -n metallb-system rollout status deploy/controller --timeout=300s
  $k -n metallb-system rollout status ds/speaker --timeout=300s
  until printf 'apiVersion: metallb.io/v1beta1\nkind: IPAddressPool\nmetadata: {name: lb, namespace: metallb-system}\nspec: {addresses: ["%s"]}\n---\napiVersion: metallb.io/v1beta1\nkind: L2Advertisement\nmetadata: {name: lb, namespace: metallb-system}\n' "$range" | $k apply -f -; do sleep 5; done
  "$I" install --context "$ctx" -y --set profile=minimal --set values.global.meshID=mesh1 \
    --set values.global.multiCluster.clusterName="$name" --set values.global.network="$net"
  "$ISTIO_DIR/samples/multicluster/gen-eastwest-gateway.sh" --network "$net" | "$I" install --context "$ctx" -y -f -
  $k apply -n istio-system -f "$ISTIO_DIR/samples/multicluster/expose-services.yaml"
}

up() {
  for c in cluster1 cluster2; do
    # Same CIDRs on purpose. The longer kubeadm timeouts only matter on a busy host.
    cat <<CFG | kind create cluster --name "$c" --config - --wait 300s
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
networking:
  podSubnet: 10.244.0.0/16
  serviceSubnet: 10.96.0.0/16
kubeadmConfigPatches:
  - |
    kind: InitConfiguration
    timeouts:
      controlPlaneComponentHealthCheck: 10m0s
      kubernetesAPICall: 3m0s
CFG
  done
  # Two LoadBalancer ranges taken from the END of the kind network (its mask is not always /16).
  local subnet r1 r2
  subnet=$(docker network inspect kind -f '{{range .IPAM.Config}}{{println .Subnet}}{{end}}' | grep -E '^[0-9]+\.' | head -1)
  read -r r1 r2 <<<"$(python3 -c 'import ipaddress,sys; b=ipaddress.ip_network(sys.argv[1]).broadcast_address; print(f"{b-60}-{b-41} {b-40}-{b-21}")' "$subnet")"
  certs
  mesh kind-cluster1 cluster1 "$NET1" "$r1"
  mesh kind-cluster2 cluster2 "$NET2" "$r2"
  for n in 1 2; do
    other=$((3-n))
    ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "cluster$n-control-plane")
    "$I" create-remote-secret --context "kind-cluster$n" --name "cluster$n" --server "https://$ip:6443" |
      kubectl --context "kind-cluster$other" apply -f -
  done
  apps
}

apps() {
  for k in k1 k2; do
    $k create namespace sample
    $k label namespace sample istio-injection=enabled
    $k apply -n sample -f "$ISTIO_DIR/samples/httpbin/httpbin.yaml"
  done
  k1 apply -n sample -f "$ISTIO_DIR/samples/curl/curl.yaml"
  k1 -n sample scale deploy/httpbin --replicas=0   # every request from cluster1 must cross clusters
  k2 -n sample rollout status deploy/httpbin --timeout=300s
  k1 -n sample rollout status deploy/curl --timeout=300s
}

check() {
  echo "--- endpoints of httpbin as cluster1 sees them"
  "$I" --context kind-cluster1 proxy-config endpoints deploy/curl -n sample --cluster 'outbound|8000||httpbin.sample.svc.cluster.local'
  echo "--- pod IPs (cluster1 / cluster2)"
  k1 get pods -A -o wide --no-headers | awk '$1=="sample"||$1=="istio-system"{print $1"/"$2, $7}'
  k2 get pods -A -o wide --no-headers | awk '$1=="sample"||$1=="istio-system"{print $1"/"$2, $7}'
  echo "--- 10 requests"
  for _ in $(seq 10); do
    k1 -n sample exec deploy/curl -c curl -- curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 http://httpbin:8000/status/200 || true
  done | sort | uniq -c
}

down() { kind delete cluster --name cluster1; kind delete cluster --name cluster2; rm -rf "$WORK"; }
"${1:?up|check|down}"
```

</details>

<details class="code" data-src="kind/variants.sh" markdown="1">
<summary>script: meshNetworks, 같은 network 이름 실험 <code>kind/variants.sh</code></summary>

```bash
#!/usr/bin/env bash
# Run after `kind-overlap.sh up`. Two experiments that show which setting matters:
#   meshnetworks  drop the gateway Service label in cluster2 and point cluster1 at an address with meshNetworks
#   same-network  give both clusters the same network name (what happens with a single-network install)
set -euo pipefail
H="$(cd "$(dirname "$0")" && pwd)"
ISTIO_DIR="${ISTIO_DIR:?}"; export KUBECONFIG="${WORK:-$HOME/.istio-mc/kind}/kubeconfig"
I="$ISTIO_DIR/bin/istioctl"
k1() { kubectl --context kind-cluster1 "$@"; }
k2() { kubectl --context kind-cluster2 "$@"; }
check() { "$H/kind-overlap.sh" check 2>&1 | sed -n '/--- endpoints/,/--- pod IPs/p;/--- 10 requests/,$p' | grep -v 'pod IPs'; }
ip() { k2 -n istio-system get svc "$1" -o jsonpath='{.status.loadBalancer.ingress[0].ip}'; }

meshnetworks() {
  # A second LoadBalancer in front of the same gateway Pods, without the network label.
  k2 -n istio-system create service loadbalancer eastwest-alt --tcp=15443:15443
  k2 -n istio-system set selector svc eastwest-alt istio=eastwestgateway
  sleep 10; local alt; alt=$(ip eastwest-alt)
  local patch="{\"data\":{\"meshNetworks\":\"networks:\\n  network2:\\n    endpoints:\\n    - fromRegistry: cluster2\\n    gateways:\\n    - address: $alt\\n      port: 15443\\n\"}}"
  k1 -n istio-system patch configmap istio --type merge -p "$patch"
  k1 -n istio-system rollout restart deploy/istiod; k1 -n istio-system rollout status deploy/istiod --timeout=180s
  sleep 20
  echo "=== labelled Service $(ip istio-eastwestgateway) + meshNetworks $alt"; check
  k2 -n istio-system label svc istio-eastwestgateway topology.istio.io/network-
  sleep 20
  echo "=== label removed: meshNetworks address only"; check
  # restore
  k2 -n istio-system label svc istio-eastwestgateway topology.istio.io/network=network2
  k1 -n istio-system patch configmap istio --type merge -p '{"data":{"meshNetworks":"networks: {}"}}'
  k1 -n istio-system rollout restart deploy/istiod; k1 -n istio-system rollout status deploy/istiod --timeout=180s
  k2 -n istio-system delete svc eastwest-alt
}

same-network() {
  for n in 1 2; do
    k="kubectl --context kind-cluster$n"
    $k label namespace istio-system topology.istio.io/network=network1 --overwrite
    "$I" install --context "kind-cluster$n" -y --set profile=minimal --set values.global.meshID=mesh1 \
      --set values.global.multiCluster.clusterName="cluster$n" --set values.global.network=network1 >/dev/null
    $k -n istio-system delete deploy,svc istio-eastwestgateway --ignore-not-found
    $k -n sample rollout restart deploy; 
  done
  k1 -n istio-system rollout restart deploy/istiod
  k1 -n sample rollout status deploy/curl --timeout=300s; k2 -n sample rollout status deploy/httpbin --timeout=300s
  sleep 20
  echo "=== both clusters on network1"; check
}
"${1:?meshnetworks|same-network}"
```

</details>

<h2 id="verify">6. 검증: identity, 정책, 한쪽 장애</h2>

`helloworld` v1은 cluster1, v2는 cluster2에 두고 cluster1에서 20번 호출하면 v1 8번, v2 12번이었습니다. HTTP `200`만으로는 mTLS identity가 유지됐는지 알 수 없어, cluster2의 `httpbin`이 받은 `x-forwarded-client-cert` header와 `AuthorizationPolicy`를 확인했습니다.

`x-forwarded-client-cert`의 `By=…/sa/httpbin`은 받은 쪽, `URI=…/sa/curl`은 cluster1의 호출자 identity입니다. 이 principal만 허용하는 `AuthorizationPolicy`를 cluster2에 두면 `sa/curl`은 `200`, 다른 ServiceAccount는 `403`입니다.

<details class="code" data-src="measured/verify.log" markdown="1">
<summary>출력: 분산, identity, AuthorizationPolicy <code>measured/verify.log</code></summary>

```text
service/helloworld created
service/helloworld created
deployment.apps/helloworld-v1 created
deployment.apps/helloworld-v2 created
Waiting for deployment "helloworld-v1" rollout to finish: 0 of 1 updated replicas are available...
deployment "helloworld-v1" successfully rolled out
deployment "helloworld-v2" successfully rolled out
--- 20 requests from k1
      8 v1,
     12 v2,
--- 20 requests from k2
     10 v1,
     10 v2,
--- identity as the server in cluster2 sees it (client in cluster1)
    "X-Forwarded-Client-Cert": [
      "By=spiffe://cluster.local/ns/sample/sa/httpbin;Hash=<hash>;Subject=\"\";URI=spiffe://cluster.local/ns/sample/sa/curl"
    ],
--- AuthorizationPolicy in cluster2: only principal sample/curl
authorizationpolicy.security.istio.io/httpbin-curl-only created
serviceaccount/other created
pod/other created
pod/other condition met
sa/curl:  200
sa/other: RBAC: access denied 403
authorizationpolicy.security.istio.io "httpbin-curl-only" deleted from sample namespace
pod "other" deleted from sample namespace
serviceaccount "other" deleted from sample namespace
```

</details>

<details class="code" data-src="scripts/ops/60-verify.sh" markdown="1">
<summary>script: identity와 정책 검증 <code>scripts/ops/60-verify.sh</code></summary>

```bash
#!/usr/bin/env bash
# Identity, authorization and both directions. helloworld v1 runs in cluster1, v2 in cluster2.
source "$(dirname "$0")/common.sh"
S="$ISTIO_DIR/samples/helloworld/helloworld.yaml"
for k in k1 k2; do $k apply -n sample -l service=helloworld -f "$S"; done
k1 apply -n sample -l version=v1 -f "$S"
k2 apply -n sample -l version=v2 -f "$S"
k1 -n sample rollout status deploy/helloworld-v1 --timeout=300s
k2 -n sample rollout status deploy/helloworld-v2 --timeout=300s
sleep 20
for k in k1 k2; do
  echo "--- 20 requests from $k"
  for _ in $(seq 20); do $k -n sample exec deploy/curl -c curl -- curl -s --max-time 8 http://helloworld:5000/hello; done | awk '{print $3}' | sort | uniq -c
done
echo "--- identity as the server in cluster2 sees it (client in cluster1)"
k1 -n sample exec deploy/curl -c curl -- curl -s --max-time 8 http://httpbin:8000/headers | grep -i -A2 'x-forwarded-client-cert'
echo "--- AuthorizationPolicy in cluster2: only principal sample/curl"
k2 apply -n sample -f - <<'YAML'
apiVersion: security.istio.io/v1
kind: AuthorizationPolicy
metadata: {name: httpbin-curl-only}
spec:
  selector: {matchLabels: {app: httpbin}}
  action: ALLOW
  rules:
    - from: [{source: {principals: ["cluster.local/ns/sample/sa/curl"]}}]
YAML
# A second client in cluster1 with a different ServiceAccount.
k1 -n sample create serviceaccount other
k1 -n sample run other --image=curlimages/curl:8.16.0 --overrides='{"spec":{"serviceAccountName":"other"}}' --command -- sleep infinity
k1 -n sample wait --for=condition=Ready pod/other --timeout=120s
sleep 15
echo -n "sa/curl:  "; k1 -n sample exec deploy/curl -c curl -- curl -s -o /dev/null -w '%{http_code}\n' --max-time 8 http://httpbin:8000/status/200
echo -n "sa/other: "; k1 -n sample exec other -c other -- curl -s --max-time 8 -w ' %{http_code}\n' http://httpbin:8000/status/200
k2 -n sample delete authorizationpolicy httpbin-curl-only
k1 -n sample delete pod other --now; k1 -n sample delete serviceaccount other
```

</details>

cluster2의 east-west gateway를 0개로 줄였을 때(client timeout 3초)는 다음과 같았습니다.

| `DestinationRule` | 정상 | gateway 0개 | 복구 |
|---|---|---|---|
| 없음 | v1 30, v2 27, 실패 3 | v1 37, **실패 23** | v1 34, v2 26 |
| `outlierDetection`만 | v1 35, v2 25 | v1 36, **실패 24** | v1 26, v2 34 |

2026-12-31 재실행에서는 `outlierDetection`만 둔 시험의 정상, gateway 0개, 복구가 모두 v1 60이었습니다. 이때 cluster1의 client와 `helloworld-v1`은 같은 zone의 node에, `helloworld-v2`는 다른 zone의 node에 있었습니다. `outlierDetection`을 두면 locality-aware failover가 켜져 같은 zone의 endpoint로 보내므로, 이 배치에서는 cluster2로 가는 요청이 없어 failover가 시험되지 않았습니다. 그래서 위 표와 아래 `connectTimeout` 결과는 첫 시험의 값입니다. `DestinationRule` 없는 시험은 재실행에서도 정상 30/30, gateway 0개에서 실패 24, 성공 36(모두 v1)이었습니다.

첫 행 "정상"의 실패 3건은 원인을 확인하지 않았습니다. 이 실행 직전에 중간에 멈춘 앞선 실행이 gateway를 0개로 줄였다가 다시 늘렸지만(그 log는 덮어써 남아 있지 않습니다), 이것이 원인인지는 확인하지 않았습니다.

<details class="code" data-src="measured/failure.log" markdown="1">
<summary>출력: gateway 0개, client timeout 3초 <code>measured/failure.log</code></summary>

```text
=== no DestinationRule
-- healthy
      3 000 
     30 200 v1
     27 200 v2
deployment.apps/istio-eastwestgateway scaled
pod/istio-eastwestgateway-6958789b8c-7mmqb condition met
-- cluster2 gateway down
     23 000 
     37 200 v1
deployment.apps/istio-eastwestgateway scaled
Waiting for deployment "istio-eastwestgateway" rollout to finish: 0 of 1 updated replicas are available...
deployment "istio-eastwestgateway" successfully rolled out
-- recovered
     34 200 v1
     26 200 v2
destinationrule.networking.istio.io/helloworld created
=== outlierDetection (locality-aware failover)
-- healthy
     35 200 v1
     25 200 v2
deployment.apps/istio-eastwestgateway scaled
pod/istio-eastwestgateway-6958789b8c-kpxdb condition met
-- cluster2 gateway down
     24 000 
     36 200 v1
deployment.apps/istio-eastwestgateway scaled
Waiting for deployment "istio-eastwestgateway" rollout to finish: 0 of 1 updated replicas are available...
deployment "istio-eastwestgateway" successfully rolled out
-- recovered
     26 200 v1
     34 200 v2
destinationrule.networking.istio.io "helloworld" deleted from sample namespace
```

</details>

<details class="code" data-src="scripts/ops/70-failure.sh" markdown="1">
<summary>script: 한쪽 gateway 장애 시험 <code>scripts/ops/70-failure.sh</code></summary>

```bash
#!/usr/bin/env bash
# One side fails: cluster2's east-west gateway is scaled to zero while helloworld runs in both clusters.
source "$(dirname "$0")/common.sh"
load() { # 60 requests from cluster1 in one exec; counts per "status version" (000 = timeout/no connection)
  k1 -n sample exec deploy/curl -c curl -- sh -c '
    for i in $(seq 60); do
      rm -f /tmp/r
      code=$(curl -s -o /tmp/r -w "%{http_code}" --max-time 3 http://helloworld:5000/hello)
      ver=""; [ "$code" = 200 ] && ver=$(cut -d" " -f3 /tmp/r | tr -d ,)
      echo "$code $ver"
    done' | sort | uniq -c
}
gw() { k2 -n istio-system scale deploy/istio-eastwestgateway --replicas="$1"; }
scenario() {
  echo "=== $1"; echo "-- healthy"; load
  gw 0; k2 -n istio-system wait --for=delete pod -l istio=eastwestgateway --timeout=120s; sleep 30
  echo "-- cluster2 gateway down"; load
  gw 1; k2 -n istio-system rollout status deploy/istio-eastwestgateway --timeout=180s; sleep 60
  echo "-- recovered"; load
}
scenario "no DestinationRule"
k1 apply -n sample -f - <<'YAML'
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: helloworld}
spec:
  host: helloworld.sample.svc.cluster.local
  trafficPolicy:
    outlierDetection: {consecutive5xxErrors: 3, interval: 5s, baseEjectionTime: 60s}
YAML
sleep 10
scenario "outlierDetection only"
k1 -n sample delete destinationrule helloworld
```

</details>

`outlierDetection`만으로는 바뀌지 않았습니다. gateway Pod가 없어도 resource endpoint는 **TCP 연결을 받아 줍니다**. sidecar는 connect에 성공한 뒤 TLS handshake에서 멈추고, client timeout(3초)이 Envoy의 기본 `connectTimeout`(10초)보다 짧으면 실패가 기록되기 전에 요청이 취소됩니다. `connectTimeout`을 client timeout보다 짧게 둡니다.

더할 설정은 `connectionPool.tcp.connectTimeout: 1s` 한 줄이고, `outlierDetection`은 그대로 둡니다.

<details class="code" data-src="yaml/destinationrule-connect-timeout.yaml" markdown="1">
<summary>YAML: outlierDetection과 connectTimeout DestinationRule <code>yaml/destinationrule-connect-timeout.yaml</code></summary>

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

</details>

| 설정 | client timeout | 결과 | 가장 느린 요청 |
|---|---|---|---|
| `outlierDetection`만 | 15초 | v1 29, 실패 1 | 15.0초 |
| `+ connectTimeout: 1s` | 3초 | v1 60, 실패 0 | 1.14초 |

`75-failover-connect-timeout.sh`의 첫 출력 `Established connection`이 gateway Pod가 0개일 때도 TCP 연결이 되는 증거입니다.

`connectTimeout: 1s`를 더한 시험에서 실패가 0건인 것은, 1초 뒤 연결 실패로 처리된 요청을 Istio의 [기본 retry](https://github.com/istio/istio/blob/release-1.32/pilot/pkg/networking/core/route/retry/retry.go)(2회, `connect-failure` 포함, 이미 시도한 host 제외)가 다른 endpoint로 보냈기 때문으로 추정합니다. `outlierDetection`은 연속 3회 실패한 뒤에야 endpoint를 제외합니다. `outlierDetection` 없이 `connectTimeout`만 둔 시험은 하지 않아 두 설정의 기여를 나누지 못했습니다. `outlierDetection`만 둔 시험은 client timeout(15초)이 기본 `connectTimeout`(10초)보다 긴데도 1건이 15.0초에 실패했고, 원인을 확인하지 않았습니다.

<details class="code" data-src="measured/failover-connect-timeout.log" markdown="1">
<summary>출력: TCP 연결 확인과 connectTimeout 전후 <code>measured/failover-connect-timeout.log</code></summary>

```text
destinationrule.networking.istio.io "helloworld" deleted from sample namespace
deployment.apps/istio-eastwestgateway scaled
--- plain TCP connect from cluster1 to the peer gateway address while the gateway has no pod
*   Trying 10.0.3.50:15443...
* Established connection to imc-c2-eastwest-EXAMPLE.elb.ap-northeast-2.amazonaws.com (10.0.3.50 port 15443) from 10.0.3.51 port 40000 
=== A. outlierDetection only, client timeout 15s
destinationrule.networking.istio.io/helloworld created
1 000 -
29 200 v1
slowest 15.001527s
destinationrule.networking.istio.io "helloworld" deleted from sample namespace
=== B. outlierDetection + connectTimeout 1s, client timeout 3s
destinationrule.networking.istio.io/helloworld created
60 200 v1
slowest 1.136300s
destinationrule.networking.istio.io "helloworld" deleted from sample namespace
deployment.apps/istio-eastwestgateway scaled
Waiting for deployment "istio-eastwestgateway" rollout to finish: 0 of 1 updated replicas are available...
deployment "istio-eastwestgateway" successfully rolled out
```

</details>

<details class="code" data-src="scripts/ops/75-failover-connect-timeout.sh" markdown="1">
<summary>script: connectTimeout 시험 <code>scripts/ops/75-failover-connect-timeout.sh</code></summary>

```bash
#!/usr/bin/env bash
# Why did outlierDetection alone not help, and what does? cluster2's east-west gateway is scaled to zero.
source "$(dirname "$0")/common.sh"
NLB2=$(k2 -n istio-system get svc istio-eastwestgateway -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
load() { # N requests with client timeout T: counts per "status version", and the slowest request
  k1 -n sample exec deploy/curl -c curl -- sh -c '
    for i in $(seq '"$1"'); do
      rm -f /tmp/r
      out=$(curl -s -o /tmp/r -w "%{http_code} %{time_total}" --max-time '"$2"' http://helloworld:5000/hello)
      ver=-; [ "${out% *}" = 200 ] && ver=$(cut -d" " -f3 /tmp/r | tr -d ,)
      echo "${out% *} $ver ${out#* }"
    done' | awk '{n[$1" "$2]++; if($3>max)max=$3} END{for(k in n)print n[k], k; print "slowest", max"s"}'
}
gw() { k2 -n istio-system scale deploy/istio-eastwestgateway --replicas="$1"; }
dr() { # extra trafficPolicy lines
  { cat <<'YAML'
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: helloworld}
spec:
  host: helloworld.sample.svc.cluster.local
  trafficPolicy:
    outlierDetection: {consecutive5xxErrors: 3, interval: 5s, baseEjectionTime: 60s}
YAML
    if [[ -n ${1:-} ]]; then printf '%s\n' "$1"; fi; } | k1 apply -n sample -f -
}
gw 0; k2 -n istio-system wait --for=delete pod -l istio=eastwestgateway --timeout=120s; sleep 30
echo "--- plain TCP connect from cluster1 to the peer gateway address while the gateway has no pod"
k1 -n sample exec deploy/curl -c curl -- curl -sv --max-time 5 "telnet://$NLB2:15443" </dev/null 2>&1 | grep -iE "trying|connected|established|timed out|refused" || true
echo "=== A. outlierDetection only, client timeout 15s"; dr; sleep 15; load 30 15
k1 -n sample delete destinationrule helloworld; sleep 90
echo "=== B. outlierDetection + connectTimeout 1s, client timeout 3s"
dr '    connectionPool: {tcp: {connectTimeout: 1s}}'; sleep 15; load 60 3
k1 -n sample delete destinationrule helloworld
gw 1; k2 -n istio-system rollout status deploy/istio-eastwestgateway --timeout=180s
```

</details>

<h2 id="idle">7. idle connection</h2>

이 경로에는 350초 idle timeout이 두 개 있습니다. VPC Lattice의 [resource 연결](https://docs.aws.amazon.com/vpc-lattice/latest/ug/quotas.html)(문서는 TCP keepalive로 늘릴 수 있다고 적음)과 [NLB TCP listener](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/update-idle-timeout.html)(기본값, 변경 가능)입니다. **첫 시험에서는 어느 쪽 때문인지 나누지 못했고, 2026-12-31 재실행에서 아래와 같이 좁혔습니다.** 같은 클러스터 안 대조는 두 구간을 모두 거치지 않습니다. 요청 5개를 보내고 쉰 뒤 다시 5개를 보냈습니다(client timeout 15초).

| 회차 | 쉰 시간 | 기본 설정 (cross-cluster) | `tcpKeepalive` (cross-cluster) | 같은 클러스터 안 |
|---|---|---|---|---|
| 1 | 420초 | **timeout 2** | 시험 안 함 | 시험 안 함 |
| 2 | 약 9분 | **timeout 2** | 무효 | 시험 안 함 |
| 3 | 420초 | **timeout 1** | timeout 0 | timeout 0 |

2회차의 `tcpKeepalive` 값은 `DestinationRule`을 다시 적용해 connection pool이 새로 만들어졌을 수 있어 쓰지 않습니다. 실패한 요청 뒤의 요청은 4~20ms에 `200`이었습니다. sidecar가 더 이상 packet이 전달되지 않는 연결을 pool에 남겨 두고 있다가, 그 연결에 실린 요청이 응답을 받지 못한 것으로 판단합니다. Envoy의 connection 통계는 Istio 기본 설정에서 노출되지 않아 직접 확인하지 못했습니다.

**재실행: NLB idle timeout을 900초로 올려도 실패했습니다.** 두 NLB listener의 `tcp.idle_timeout.seconds`를 900으로 올리고 client Pod를 새로 만든 뒤(새 연결) 420초를 쉬었습니다. 양방향 모두 5개 중 2개가 timeout이었습니다. `tcpdump`에서 client Pod는 약 28초 동안 같은 segment를 9번 보냈고 ACK도 RST도 받지 않았습니다. 그 연결의 packet은 idle 뒤 east-west gateway Pod에 도착하지 않았습니다. 따라서 NLB timeout 없이도 실패가 생기고, 양 끝은 연결이 끊긴 것을 통지받지 못합니다. 남는 구간은 VPC Lattice의 resource endpoint와 resource gateway이고 문서의 350초 idle timeout과 맞지만, Lattice 안에서 packet이 버려지는 것을 직접 본 것은 아닙니다. 1회 시험이며, NLB 350초만으로 실패가 생기는지는 시험하지 않았습니다. 같은 재실행의 `85-idle-data-plane.sh`에서는 keepalive가 없는 client가 5개 중 2개 timeout, keepalive client와 같은 클러스터 안 대조는 5개 모두 `200`이었습니다.

<details class="code" data-src="measured/rerun-idle-nlb900.log" markdown="1">
<summary>출력: NLB 900초에서 420초 idle, client와 gateway의 packet <code>measured/rerun-idle-nlb900.log</code></summary>

```text
# 2026-12-31 rerun. tcp.idle_timeout.seconds=900 on both NLB listeners, new client Pods. IPs are example values.
[02:16:10] warm requests
-- cluster1 -> srv2 (NLB2)
200 0.039196s
200 0.030091s
200 0.009909s
200 0.007666s
200 0.008085s
-- cluster2 -> srv1 (NLB1)
200 0.034320s
200 0.024849s
200 0.006649s
200 0.006345s
200 0.006772s
[02:16:11] idle 420s
[02:23:11] requests after idle
-- cluster1 -> srv2 (NLB2)
000 15.001551s
000 15.001833s
200 0.026221s
200 0.008080s
200 0.008273s
-- cluster2 -> srv1 (NLB1)
000 15.002733s
200 0.020696s
200 0.008424s
000 15.002210s
200 0.020502s

# tcpdump in the cluster1 client Pod: one of the connections opened by the warm requests, after the idle
02:23:12.534 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:12.762 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:12.982 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:13.422 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:14.292 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:16.052 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:19.492 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:26.452 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785
02:23:40.532 IP 10.0.2.10.41074 > 10.0.3.10.15443: Flags [P.], seq 9349:10134, ack 14100, length 785

# tcpdump in the east-west gateway Pods: packets on the connections opened by the warm requests, after the idle: 0
```

</details>

1회차의 idle 뒤 요청(07:04:58)은 [8절](#eni)의 control plane elastic network interface(ENI) 교체(07:04:47~07:05:13)와 시각이 겹칩니다. data 경로는 API server의 ENI를 지나지 않아 관계가 없을 것으로 보지만 분리해 확인하지 않았습니다. 재실행에서는 control plane ENI 교체(02:04:45~02:05:03)와 겹치지 않은 420초 idle(교체 전 01:44:50, 교체 약 18분 뒤 02:23:11의 요청)에서도 timeout이 났습니다.

3회차 출력에서 `000 15.00…`이 timeout입니다. 첫 "warm requests"가 2회차입니다. 직전 요청은 07:06:28에 끝났는데(약 9분 전), 그 실행의 idle 뒤 단계에서는 cluster1 API 연결이 거부돼 cluster1 client의 요청이 전송되지 않았고, 그 log를 다음 실행이 덮어써 공개 파일에 없습니다. "requests after idle"이 3회차입니다. 1회차는 이 script의 앞 version으로 실행해 header가 다릅니다.

<details class="code" data-src="measured/idle-data-round3.log" markdown="1">
<summary>출력: 2회차와 3회차, 세 client 비교 <code>measured/idle-data-round3.log</code></summary>

```text
destinationrule.networking.istio.io "httpbin-keepalive" deleted from sample namespace
No resources found
deployment.apps/curl-ka unchanged
destinationrule.networking.istio.io/httpbin-keepalive created
deployment "curl-ka" successfully rolled out
deployment "curl" successfully rolled out
deployment "curl" successfully rolled out
[07:15:23] warm requests
-- no-keepalive
000 15.002833s
000 15.001949s
200 0.017510s
200 0.004493s
200 0.015925s
-- keepalive
200 0.026190s
200 0.017905s
200 0.004647s
200 0.004390s
200 0.004473s
-- in-cluster
200 0.004632s
200 0.005686s
200 0.004054s
200 0.003791s
200 0.003477s
[07:15:56] idle 420s
[07:22:56] requests after idle
-- no-keepalive
000 15.002439s
200 0.018739s
200 0.007090s
200 0.004761s
200 0.017232s
-- keepalive
200 0.004974s
200 0.004115s
200 0.004561s
200 0.004607s
200 0.004879s
-- in-cluster
200 0.003533s
200 0.003636s
200 0.003132s
200 0.003318s
200 0.003516s
[07:23:12] client sidecar upstream stats
-- curl
(no matching stats)
-- curl-ka
(no matching stats)
```

</details>

<details class="code" data-src="measured/idle-data-round1.log" markdown="1">
<summary>출력: 1회차, 420초 idle <code>measured/idle-data-round1.log</code></summary>

```text
[06:57:58] warm requests (cluster1 -> cluster2)
200 0.028536s
200 0.027665s
200 0.004200s
200 0.004573s
200 0.004618s
[06:57:58] idle 420s
[07:04:58] requests after idle
000 15.002033s
000 15.002212s
200 0.017475s
200 0.018556s
200 0.004579s
```

</details>

<details class="code" data-src="scripts/ops/85-idle-data-plane.sh" markdown="1">
<summary>script: idle 뒤 요청 비교 <code>scripts/ops/85-idle-data-plane.sh</code></summary>

```bash
#!/usr/bin/env bash
# VPC Lattice closes a resource connection after 350s without traffic. Three clients idle, then send again:
#   no-keepalive  cluster1 -> cluster2, mesh defaults
#   keepalive     cluster1 -> cluster2, DestinationRule tcpKeepalive (applies to this client only)
#   in-cluster    cluster2 -> cluster2, control that does not cross the resource endpoint
source "$(dirname "$0")/common.sh"
IDLE="${IDLE:-420}"

# The connect-timeout test leaves a DestinationRule behind. Start from mesh defaults.
k1 -n sample delete destinationrule --all --ignore-not-found
k2 -n sample delete destinationrule --all --ignore-not-found

k1 -n sample apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: {name: curl-ka}
spec:
  selector: {matchLabels: {app: curl-ka}}
  template:
    metadata: {labels: {app: curl-ka}}
    spec:
      serviceAccountName: curl
      containers:
        - name: curl
          image: curlimages/curl:8.11.1
          command: ["sleep", "infinity"]
---
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: httpbin-keepalive}
spec:
  workloadSelector: {matchLabels: {app: curl-ka}}
  host: httpbin.sample.svc.cluster.local
  trafficPolicy:
    connectionPool:
      tcp:
        tcpKeepalive: {time: 200s, interval: 30s, probes: 3}
YAML
k1 -n sample rollout status deploy/curl-ka --timeout=180s
k1 -n sample rollout status deploy/curl --timeout=180s
k2 -n sample rollout status deploy/curl --timeout=180s
sleep 10

send() { $1 -n sample exec deploy/$2 -c curl -- sh -c '
  for i in 1 2 3 4 5; do curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" --max-time 15 http://httpbin.sample:8000/get; done' 2>&1; }
arms() { echo "-- no-keepalive"; send k1 curl; echo "-- keepalive"; send k1 curl-ka; echo "-- in-cluster"; send k2 curl; }
stats() { for d in curl curl-ka; do echo "-- $d"; k1 -n sample exec deploy/$d -c istio-proxy -- pilot-agent request GET stats 2>/dev/null |
  grep -E 'httpbin.*upstream_cx_(total|active|destroy|connect_timeout):|httpbin.*upstream_rq_(total|timeout):' || echo "(no matching stats)"; done; }

log "warm requests"; arms
log "idle ${IDLE}s"; sleep "$IDLE"
log "requests after idle"
for a in "k1 curl no-keepalive" "k1 curl-ka keepalive" "k2 curl in-cluster"; do
  set -- $a; send $1 $2 > /tmp/idle-$3.txt &
done; wait
for n in no-keepalive keepalive in-cluster; do echo "-- $n"; cat /tmp/idle-$n.txt; done
log "client sidecar upstream stats"; stats
```

</details>

<details class="code" data-src="yaml/destinationrule-keepalive.yaml" markdown="1">
<summary>YAML: tcpKeepalive DestinationRule <code>yaml/destinationrule-keepalive.yaml</code></summary>

```yaml
# As tested: applies to the app: curl-ka client only. time must be shorter than the path's 350s idle timeout.
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: httpbin-keepalive}
spec:
  workloadSelector: {matchLabels: {app: curl-ka}}
  host: httpbin.sample.svc.cluster.local
  trafficPolicy:
    connectionPool:
      tcp:
        tcpKeepalive: {time: 200s, interval: 30s, probes: 3}
```

</details>

핵심은 `tcpKeepalive`입니다. `time: 200s` 동안 data가 없으면 probe를 보내고 `interval: 30s` 간격으로 반복합니다. `time`은 350초보다 짧아야 합니다. 시험에서는 `workloadSelector`로 client 하나에만 적용했으며, selector를 빼고 모든 client에 적용하는 형태는 시험하지 않았습니다. 이 설정은 `DestinationRule`의 host마다 적용되므로 cluster를 넘는 host를 빠뜨리지 않아야 합니다. `meshConfig`의 전역 `tcpKeepalive`는 시험하지 않았습니다. 재시도가 설정된 요청은 결과가 다를 수 있으며, 긴 timeout 없이 요청하는 client는 더 오래 기다립니다.

istiod의 원격 watch는 data plane과 다르게 동작했습니다. 900초 동안 설정 변화 없이 둔 뒤 cluster2의 Deployment를 0으로 줄이면 cluster1 sidecar의 endpoint에서 1초 뒤 사라졌고, 다시 늘리면 4초 뒤 나타났습니다(Pod 기동 포함). 이 900초는 TCP 연결에 packet이 없었다는 뜻이 아닙니다. Kubernetes client의 HTTP/2 health check나 watch bookmark가 연결을 유지했을 수 있습니다.

<details class="code" data-src="measured/idle-control-plane.log" markdown="1">
<summary>출력: 900초 idle 뒤 endpoint 전파 <code>measured/idle-control-plane.log</code></summary>

```text
[06:39:41] idle 900s
--- remote-clusters after idle
NAME         SECRET                                        STATUS     ISTIOD                      REVISION
cluster1                                                   synced     istiod-76488b5444-2pmpd     default
cluster2     istio-system/istio-remote-secret-cluster2     synced     istiod-76488b5444-2pmpd     default
remote endpoints before change: 1
deployment.apps/helloworld-v2 scaled
removal seen by cluster1 after 1s
deployment.apps/helloworld-v2 scaled
re-add seen by cluster1 after 4s
--- istiod warnings/errors about the remote cluster since 2026-12-30T06:39:41Z
```

</details>

<details class="code" data-src="scripts/ops/80-idle.sh" markdown="1">
<summary>script: istiod 원격 watch 확인 <code>scripts/ops/80-idle.sh</code></summary>

```bash
#!/usr/bin/env bash
# Leave the mesh idle, then change something in cluster2 and time how long cluster1 takes to see it.
source "$(dirname "$0")/common.sh"
IDLE="${IDLE:-900}"
since=$(date -u +%FT%TZ); log "idle ${IDLE}s"; sleep "$IDLE"
remote() { istioctl --context c1 proxy-config endpoints deploy/curl -n sample --cluster 'outbound|5000||helloworld.sample.svc.cluster.local' | grep -c ':15443' || true; }
echo "--- remote-clusters after idle"; istioctl --context c1 remote-clusters; echo "remote endpoints before change: $(remote)"
start=$(date +%s); k2 -n sample scale deploy/helloworld-v2 --replicas=0
until [[ $(remote) == 0 ]]; do sleep 1; (( $(date +%s)-start > 600 )) && break; done
echo "removal seen by cluster1 after $(( $(date +%s)-start ))s"
start=$(date +%s); k2 -n sample scale deploy/helloworld-v2 --replicas=1
until [[ $(remote) != 0 ]]; do sleep 1; (( $(date +%s)-start > 600 )) && break; done
echo "re-add seen by cluster1 after $(( $(date +%s)-start ))s"
echo "--- istiod warnings/errors about the remote cluster since $since"
for k in k1 k2; do $k -n istio-system logs deploy/istiod --since-time="$since" | grep -E $'\t(warn|error)\t' | grep -viE 'does not support mTLS or double-HBONE' | cut -c1-220 | tail -10 || true; done
```

</details>

<h2 id="eni">8. control plane ENI 교체</h2>

클러스터를 만들고 약 80분 뒤, 시험과 무관하게 **두 클러스터의 EKS control plane ENI가 모두 새 ENI로 바뀌었습니다**(07:04:47~07:05:13 UTC). EKS는 [upgrade나 control plane scaling 때 ENI를 다시 만듭니다](https://aws.amazon.com/blogs/containers/enable-private-access-to-the-amazon-eks-kubernetes-api-with-aws-privatelink/).

2026-12-31 재실행에서도 클러스터를 만들기 시작하고 약 85분 뒤(02:04:45~02:05:03 UTC) 두 클러스터의 control plane ENI가 새 ENI로 바뀌었습니다. 교체 약 8분 뒤(02:13:18) cluster1에 연 `kubectl exec` 하나가 websocket close `1006`으로 끊겼습니다. 교체와의 관계는 확인하지 않았고, API 연결을 따로 반복해 확인하지 않았습니다. 아래는 첫 시험의 관찰입니다.

- resource configuration의 대상이 IP가 아니라 domain 이름이므로 설정은 바꾸지 않았습니다.
- 교체 약 9분 뒤(07:13) VPC 2에서 cluster1 API로 보낸 연결 몇 번이 `connection refused`였습니다. 1분 안에 다시 확인하니 20번 연속 `401`(연결 성공)이었습니다.
- 실패가 관찰된 것은 cluster2의 istiod가 cluster1 API를 보는 경로입니다. 이 방향은 직전 20분의 istiod log에 원격 watch 관련 warn/error(double-HBONE 안내 제외)가 없었고 `remote-clusters`가 `synced`였다는 것까지만 확인했습니다. warn/error는 걸러 낸 결과가 비어 있어 아래 출력에 줄이 없습니다. endpoint 전파를 다시 잰 것은 반대 방향이며, cluster1이 cluster2의 변화를 2초, 3초 만에 받았습니다.

<details class="code" data-src="measured/eks-api-eni.log" markdown="1">
<summary>기록: ENI 교체 시각과 API 연결 결과 <code>measured/eks-api-eni.log</code></summary>

```text
# Control plane ENI attach times after the change (cluster creation started 05:46 UTC). IPs are example values.
imc-c1  10.0.3.30  in-use  07:04:47
imc-c1  10.0.2.30  in-use  07:04:53
imc-c2  10.0.4.30  in-use  07:05:03
imc-c2  10.0.3.31  in-use  07:05:13
# From VPC 2 to the cluster1 API through the resource endpoint (status@endpoint)
07:13:28  kubectl: connection refused (two consecutive commands)
07:13:39  401@10.0.3.60
07:13:41  401@10.0.3.60
07:13:45  000 (connection refused)
~07:14    401@10.0.3.60 x20
```

</details>

<details class="code" data-src="measured/istiod-after-eni.log" markdown="1">
<summary>출력: 교체 뒤 양쪽 istiod Pod와 remote-clusters <code>measured/istiod-after-eni.log</code></summary>

```text
== k1 istiod
NAME                      READY   STATUS    RESTARTS   AGE
istiod-76488b5444-2pmpd   1/1     Running   0          64m
== k2 istiod
NAME                    READY   STATUS    RESTARTS   AGE
istiod-fb7b685c-h4c2c   1/1     Running   0          63m
== remote-clusters
NAME         SECRET                                        STATUS     ISTIOD                    REVISION
cluster2                                                   synced     istiod-fb7b685c-h4c2c     default
cluster1     istio-system/istio-remote-secret-cluster1     synced     istiod-fb7b685c-h4c2c     default
NAME         SECRET                                        STATUS     ISTIOD                      REVISION
cluster1                                                   synced     istiod-76488b5444-2pmpd     default
cluster2     istio-system/istio-remote-secret-cluster2     synced     istiod-76488b5444-2pmpd     default
```

</details>

<details class="code" data-src="measured/propagation-after-eni.log" markdown="1">
<summary>출력: 교체 뒤 endpoint 전파 <code>measured/propagation-after-eni.log</code></summary>

```text
[07:23:17] idle 5s
--- remote-clusters after idle
NAME         SECRET                                        STATUS     ISTIOD                      REVISION
cluster1                                                   synced     istiod-76488b5444-2pmpd     default
cluster2     istio-system/istio-remote-secret-cluster2     synced     istiod-76488b5444-2pmpd     default
remote endpoints before change: 1
deployment.apps/helloworld-v2 scaled
removal seen by cluster1 after 2s
deployment.apps/helloworld-v2 scaled
re-add seen by cluster1 after 3s
--- istiod warnings/errors about the remote cluster since 2026-12-30T07:23:17Z
```

</details>

resource gateway가 이전 ENI 주소로 연결한 것으로 추정하지만 확인하지 못했습니다. domain 대상을 [다시 조회하는 주기](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-gateway.html)는 문서에서 찾지 못했고, 연결이 몇 분 동안 실패했는지도 재지 않았습니다. 이 구성을 운영하려면 양쪽 istiod의 원격 API 연결 오류와 `istioctl remote-clusters` 상태를 감시해야 합니다.

<h2 id="cost">9. 지연과 비용</h2>

`fortio` 1.76.0으로 cluster2의 같은 server에 60초씩 보냈습니다. "안"은 cluster2의 client, "cross"는 cluster1의 client입니다. 3번씩 번갈아 실행했고 모든 응답이 `200`이었습니다. 값은 3번의 범위(ms)입니다.

| 부하 | 경로 | 평균 | p50 | p90 | p99 |
|---|---|---|---|---|---|
| 200 qps, 연결 8, 작은 요청 | 안 | 2.24~2.26 | 2.45~2.47 | 2.91~2.92 | 3.84~4.11 |
| | cross | 3.42~3.64 | 3.43~3.49 | 3.93~3.96 | 7.7~14.5 |
| 50 qps, 연결 4, 64KiB | 안 | 3.16~3.18 | 3.17~3.23 | 3.88 | 5.08~5.42 |
| | cross | 4.62~4.72 | 4.54~4.56 | 4.98~5.05 | 9.0~9.4 |

2026-12-31 재실행에서는 cross 경로가 첫 시험보다 느렸습니다. 원인은 확인하지 않았습니다(두 시험 모두 AZ를 고정하지 않았습니다).

| 부하 | 경로 | 평균 | p50 | p90 | p99 |
|---|---|---|---|---|---|
| 200 qps, 연결 8, 작은 요청 | 안 | 2.31~2.40 | 2.49~2.51 | 2.92~2.93 | 4.19~4.87 |
| | cross | 4.73~4.92 | 4.60~4.64 | 4.97~5.25 | 6.8~10.8 |
| 50 qps, 연결 4, 64KiB | 안 | 3.15~3.25 | 3.15~3.34 | 3.88~3.93 | 4.94~6.55 |
| | cross | 5.86~5.97 | 5.68~5.78 | 6.33~6.63 | 8.3~8.7 |

재실행의 12회 중 안 경로 1회에서 12,000개 중 1개가 `503`이었고 나머지는 모두 `200`이었습니다. `90-measure.sh`는 처음 두 번의 실행에서 exit 1이었습니다. cluster1 client의 `fortio` 결과 파일이 0 byte였고, 같은 명령을 stderr를 남겨 실행하니 시작할 때의 warmup 요청이 `i/o timeout`이었습니다. 앞선 load가 남긴 idle 연결([7절](#idle))과 맞는 증상이지만 확인하지는 않았습니다. `fortio-client`를 재시작한 뒤의 세 번째 실행은 12회를 모두 마쳤고, 위 표는 그 결과입니다. script는 고치지 않았습니다.

<details class="code" data-src="measured/rerun-latency.txt" markdown="1">
<summary>측정값: 재실행 12회의 지연 <code>measured/rerun-latency.txt</code></summary>

```text
run                  actual_qps  avg_ms  p50_ms  p75_ms  p90_ms  p99_ms  p999_ms  ret_codes
cross-64k-1          49.9        5.86    5.68    5.90    6.33    8.42    18.00   {"200":3000}
cross-64k-2          49.9        5.97    5.78    5.98    6.63    8.33    20.00   {"200":3000}
cross-64k-3          49.9        5.90    5.74    5.94    6.47    8.67    16.00   {"200":3000}
cross-qps200-1       199.9       4.73    4.60    4.83    4.97    6.83    17.00   {"200":12000}
cross-qps200-2       199.9       4.92    4.61    4.87    5.25    10.80   33.00   {"200":12000}
cross-qps200-3       199.9       4.76    4.64    4.86    4.99    7.06    15.75   {"200":12000}
in-cluster-64k-1     49.9        3.17    3.29    3.67    3.90    4.94    13.00   {"200":3000}
in-cluster-64k-2     49.9        3.25    3.34    3.71    3.93    6.55    14.00   {"200":3000}
in-cluster-64k-3     49.9        3.15    3.15    3.61    3.88    5.88    12.00   {"200":3000}
in-cluster-qps200-1  199.9       2.31    2.50    2.76    2.92    4.19    13.14   {"200":12000}
in-cluster-qps200-2  199.9       2.34    2.49    2.76    2.92    4.31    26.25   {"200":12000}
in-cluster-qps200-3  199.9       2.40    2.51    2.77    2.93    4.87    22.00   {"200":11999,"503":1}
```

</details>

`fortio` histogram의 이 구간 bucket 폭은 1ms이고 percentile은 bucket 안에서 보간한 값입니다. 작은 요청의 percentile은 대부분 3~4ms bucket 하나에 걸리므로, 경로 간 차이는 평균으로 비교합니다.

cross 경로에는 resource endpoint, resource gateway, NLB, east-west gateway가 모두 포함됩니다. 직접 routing이 가능한 구성과는 비교하지 않았고, AZ를 고정하지 않았습니다.

<details class="code" data-src="measured/latency.txt" markdown="1">
<summary>측정값: 12회 실행의 지연 <code>measured/latency.txt</code></summary>

```text
run                  actual_qps  avg_ms  p50_ms  p75_ms  p90_ms  p99_ms  p999_ms  ret_codes
cross-64k-1          49.9        4.62    4.54    4.81    4.98    9.43    40.52    {"200":3000}
cross-64k-2          49.9        4.72    4.56    4.84    5.05    9.00    18.00    {"200":3000}
cross-64k-3          49.9        4.64    4.54    4.82    4.99    9.17    25.00    {"200":3000}
cross-qps200-1       199.9       3.42    3.43    3.74    3.93    7.67    26.67    {"200":12000}
cross-qps200-2       199.9       3.58    3.49    3.77    3.94    9.46    55.00    {"200":12000}
cross-qps200-3       199.9       3.64    3.43    3.76    3.96    14.53   65.00    {"200":12000}
in-cluster-64k-1     49.9        3.16    3.18    3.62    3.88    5.12    15.00    {"200":3000}
in-cluster-64k-2     49.9        3.17    3.23    3.64    3.88    5.08    18.00    {"200":3000}
in-cluster-64k-3     49.9        3.18    3.17    3.61    3.88    5.42    16.00    {"200":3000}
in-cluster-qps200-1  199.9       2.26    2.47    2.75    2.92    4.11    12.67    {"200":12000}
in-cluster-qps200-2  199.9       2.24    2.45    2.74    2.91    3.84    15.00    {"200":12000}
in-cluster-qps200-3  199.9       2.25    2.47    2.75    2.91    3.86    12.33    {"200":12000}
```

</details>

<details class="code" data-src="scripts/ops/90-measure.sh" markdown="1">
<summary>script: fortio 지연 측정 <code>scripts/ops/90-measure.sh</code></summary>

```bash
#!/usr/bin/env bash
# Same load from cluster1 (crosses VPCs) and from cluster2 (stays in cluster2), alternating, same server.
source "$(dirname "$0")/common.sh"
IMG=fortio/fortio:1.76.0
for k in k1 k2; do
  $k apply -n sample -f - <<YAML
apiVersion: v1
kind: Service
metadata: {name: fortio-server}
spec:
  selector: {app: fortio-server}
  ports: [{name: http, port: 8080}]
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: fortio-client}
spec:
  selector: {matchLabels: {app: fortio-client}}
  template:
    metadata: {labels: {app: fortio-client}}
    spec: {containers: [{name: fortio, image: $IMG, args: [server]}]}
YAML
done
k2 apply -n sample -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata: {name: fortio-server}
spec:
  selector: {matchLabels: {app: fortio-server}}
  template:
    metadata: {labels: {app: fortio-server}}
    spec: {containers: [{name: fortio, image: $IMG, args: [server]}]}
YAML
k1 -n sample rollout status deploy/fortio-client --timeout=180s
k2 -n sample rollout status deploy/fortio-client --timeout=180s
k2 -n sample rollout status deploy/fortio-server --timeout=180s
sleep 20
mkdir -p ~/results
run() { # context qps connections payload label
  kubectl --context "$1" -n sample exec deploy/fortio-client -c fortio -- \
    fortio load -quiet -qps "$2" -c "$3" -t 60s -payload-size "$4" -uniform -json - http://fortio-server:8080/echo \
    > ~/results/"$5".json 2>/dev/null
  jq -r --arg l "$5" '[$l, .ActualQPS, .DurationHistogram.Avg, (.DurationHistogram.Percentiles[]|.Value), (.RetCodes|tostring)] | @tsv' ~/results/"$5".json
}
for n in 1 2 3; do
  run c2 200 8 0 in-cluster-qps200-$n
  run c1 200 8 0 cross-qps200-$n
done
for n in 1 2 3; do
  run c2 50 4 65536 in-cluster-64k-$n
  run c1 50 4 65536 cross-64k-$n
done
```

</details>

연결에 드는 시간 요금(서울, Pricing API, 2026-12-30 조회)은 resource endpoint가 resource당 $0.026/h, NLB가 $0.0225/h입니다. 4개 endpoint와 2개 NLB를 730시간 두면 약 $109이며, endpoint 요금이 AZ별이면 약 $185입니다. Pricing API의 단위는 "per hour per VPC resource"이고 [PrivateLink 요금 페이지](https://aws.amazon.com/privatelink/pricing/)의 resource endpoint 계산 예시도 AZ 수를 곱하지 않아 $109 쪽으로 보이지만, 청구로 확인하지 않았습니다. 데이터 처리 요금은 별도입니다(서울 첫 구간, Pricing API 항목 기준 consumer $0.01/GB, provider $0.006/GB).

<h2 id="options">10. 다른 방안의 선택 기준</h2>

아래는 문서를 검토한 결과이며 **시험한 것은 resource endpoint와 Lattice TLS passthrough 두 가지입니다.** 비용은 클러스터 2개 양방향, 730시간 추정입니다.

| 방안 | 맞는 경우 | 제약 | 연결 비용/월 |
|---|---|---|---|
| 직접 routing (peering, TGW) | CIDR이 겹치지 않을 때 | VPC CIDR 중복에는 불가 | NLB 약 $33 |
| **resource endpoint** (이 글) | CIDR 중복, 연결 대상이 적을 때 | 단방향, 350초 idle timeout, endpoint와 gateway의 AZ가 겹쳐야 함 | 약 $109~185 |
| PrivateLink endpoint service | NLB 기반 구성이 표준일 때 | gateway 이름을 Route 53 private hosted zone으로 바꿔야 하고, API용 NLB는 ENI 교체에 맞춘 target 갱신 자동화 필요 | 약 $142 (2 AZ) |
| TGW + private NAT | 이미 TGW가 중심일 때 | 겹치지 않는 secondary CIDR, route 설계 | 약 $221 + 데이터 |
| VPC Lattice HTTP/HTTPS service로 서비스만 공개 | mesh identity가 필요 없을 때 | Lattice가 HTTP를 처리하고 HTTPS는 TLS를 종료하므로 Istio mTLS identity가 이어지지 않음 | 별도 |
| VPC Lattice TLS passthrough service와 클러스터마다 Istio L7 gateway | 클러스터가 많고 gateway에서 TLS를 끝내도 될 때 | 원래 호출자의 identity는 gateway까지, 자동 failover 없음, 연결 최대 10분 | 별도 |
| IPv6 클러스터 | 새로 만들 수 있을 때 | 클러스터 재생성 | 검토 부족 |

custom networking과 prefix delegation은 IP 부족 대책이며 겹치는 VPC 사이의 연결 수단이 아닙니다. ambient multicluster는 data plane 선택이므로 위 연결 방안 중 하나가 여전히 필요합니다. 클러스터가 3개 이상이면 endpoint 수가 방향 수에 비례해 늘어나므로 service network 방식과 다시 비교해야 합니다. 장기적으로는 IPAM으로 중복을 만들지 않는 편이 낫습니다.

service network 방식의 한 가지는 [Lattice TLS passthrough](https://docs.aws.amazon.com/vpc-lattice/latest/ug/tls-listeners.html)를 쓰는 설계입니다. 요청을 받는 클러스터마다 Istio L7 gateway 하나를 Lattice service로 등록하고, Lattice는 SNI로 클러스터를 고릅니다. 호출 클러스터의 sidecar는 `ServiceEntry`와 [`DestinationRule`](https://istio.io/latest/docs/reference/config/networking/destination-rule/)(`ISTIO_MUTUAL`, `subjectAltNames`에 상대 gateway의 SPIFFE ID)로 연결합니다. gateway는 [`ISTIO_MUTUAL`](https://istio.io/latest/docs/reference/config/networking/gateway/)로 mTLS를 받아 HTTP `Host`로 서비스를 고르고, 호출자 principal을 `AuthorizationPolicy`로 검사합니다. Lattice에 등록하는 대상은 서비스 수가 아니라 클러스터 수만큼 늘어납니다. remote secret을 쓰지 않고 클러스터마다 별도 mesh(공통 root CA, 클러스터별 trust domain)를 두므로, 이 글의 multi-primary 구성과 다릅니다.

2026-12-31에 이 설계를 [별도 샘플](../assets/data/istio-multicluster-overlap/lattice-gateway/README.md)로 서울 리전에서 실행했습니다. script, chart, GitOps values는 [GitHub의 샘플 폴더](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/istio-multicluster-overlap/lattice-gateway)에서 받습니다. `10.0.0.0/16`인 VPC 2개에 private-only EKS 3개를 두고, 호출 클러스터 1개와 서버 클러스터 2개를 서로 다른 VPC에 배치했습니다. Lattice service network는 호출 쪽 VPC에만 연결했습니다. 처음에는 commit `a21a93c`의 script로 실행했고, 삭제 대상 확인 등을 고친 뒤 commit `2c33e33`의 script로 생성부터 삭제까지 수정 없이 다시 실행했습니다. 아래 결과는 두 번 모두 같았습니다. 다른 account, region, prefix를 거부하는 분기, 공유받은 Lattice service를 건너뛰는 분기, 다른 `PREFIX`의 자원을 세지 않는 분기는 mock test로만 확인했습니다.

| 확인한 항목 | 결과 |
|---|---|
| 호출 클러스터에서 두 서버 클러스터의 서비스 호출 | 성공 |
| 허용하지 않은 ServiceAccount의 호출 | `403` |
| identity | gateway는 호출자의 SPIFFE ID를, 서버 app의 sidecar는 gateway의 SPIFFE ID를 받음 |
| 호출 sidecar의 endpoint 주소 | 두 서버 클러스터 모두 `169.254.171.x:443`(link-local) |
| Argo Rollouts canary | 정상 버전은 승격, 오류를 내는 버전은 10% 단계에서 자동 abort |

Lattice service는 [link-local 주소를 써서 겹치는 IPv4 대역에도 쓸 수 있다](https://aws.amazon.com/blogs/networking-and-content-delivery/build-secure-multi-account-multi-vpc-connectivity-for-your-applications-with-amazon-vpc-lattice/)는 AWS의 설명과 같은 결과였습니다. 지연, 장애 전환, 연결 시간 제한의 동작은 시험하지 않았습니다. 문서상 한계를 포함해 다음을 고려해야 합니다.

- 호출자의 TLS는 gateway에서 끝나고 gateway에서 app까지는 새 mTLS입니다. app의 sidecar가 보는 identity는 gateway이므로 원래 호출자는 gateway에서 검사해야 합니다.
- 클러스터 사이의 자동 failover가 없습니다.
- VPC association으로는 VPC 하나를 service network 하나에만 연결할 수 있습니다. 더 연결하려면 service network 유형의 VPC endpoint를 씁니다.
- TLS listener의 auth policy는 anonymous principal만 지원합니다.
- Lattice **service** 연결은 [최대 10분이고 idle timeout 기본값은 60초(60~600초)](https://docs.aws.amazon.com/vpc-lattice/latest/ug/quotas.html)입니다. [7절](#idle)의 350초는 Lattice **resource** 연결의 값이며 resource에는 최대 연결 시간이 없습니다. 위 설계는 sidecar의 `maxConnectionDuration`을 540초, `idleTimeout`을 50초로 둡니다. 10분을 넘는 streaming에는 맞지 않습니다.

sidecar의 [multicluster mesh와 multi-network는 Beta](https://istio.io/latest/docs/releases/feature-stages/)입니다.

<h2 id="caveats">11. 주의점</h2>

- resource VPC endpoint의 상태값은 `Available`(대문자 A)입니다. interface endpoint의 `available`만 기다리는 script는 끝나지 않습니다.
- cross-cluster 확인은 `remote-clusters`의 `synced`나 endpoint의 `HEALTHY`가 아니라 **실제 요청**으로 합니다.
- failover 시험의 client timeout이 `connectTimeout`보다 짧으면 `outlierDetection`이 동작하지 않는 것처럼 보입니다.
- 짧은 연속 요청만으로는 idle timeout 문제가 드러나지 않습니다. 420초 이상 쉰 뒤의 요청을 따로 확인합니다. 부하 시험도 connection pool에 남은 idle 연결 때문에 시작에서 실패할 수 있습니다(`90-measure.sh`, 원인 미확인).
- gateway Service를 만든 직후에는 istiod가 NLB 이름을 해석하지 못해 endpoint가 상대 Pod IP일 수 있습니다.
- failover 시험 전에 client와 server Pod의 zone을 확인합니다. `outlierDetection`의 locality 우선 때문에 요청이 상대 클러스터로 가지 않을 수 있습니다.
- `kind`에서 MetalLB 주소 범위는 `kind` docker network의 실제 subnet 안에서 잡아야 합니다. `/16`으로 가정해 범위를 잡았더니 subnet 밖이 되어 모든 요청이 timeout이었습니다.
- 정리할 때 `delete-resource-configuration`이 `ThrottlingException`으로, `eks delete-cluster`가 "update in progress"로 거부됐습니다. 삭제 호출은 재시도해야 합니다.
- 클러스터를 지운 뒤에도 EKS cluster security group(`eks-cluster-sg-*`)이 남았습니다. endpoint SG의 rule이 이 SG를 참조하고 있었기 때문으로 판단합니다. rule을 먼저 지우고 직접 삭제해야 했습니다.
- load가 높은 host에서는 `kind` 생성이 kubeadm timeout으로 실패해 timeout을 늘렸습니다.

<h2 id="scope">12. 미검증 항목과 정리</h2>

측정 조건은 같은 리전, 같은 account, 클러스터 2개, 2026-12-30의 몇 시간과 2026-12-31 재실행 약 3시간입니다. 10절의 Lattice 샘플은 2026-12-31에 클러스터 3개로 따로 약 50분 실행했습니다. 그 뒤 같은 날 두 샘플을 각각 약 50분 다시 실행했고, 이때 지연 같은 측정값은 새로 만들지 않았습니다. 다음은 확인하지 않았습니다.

- 리전 간, account 간 구성, Istio multi-primary에서 클러스터 3개 이상
- ambient, IPv6, TGW, PrivateLink endpoint service 방식
- 10절의 Lattice TLS passthrough 설계의 연결 시간 제한, 장애 때의 동작, 지연, Argo CD와 GitHub Actions 연동
- headless Service와 StatefulSet
- resource gateway의 domain 재조회 주기와 ENI 교체 시 중단 시간
- idle 뒤 packet이 VPC Lattice 안에서 버려지는지의 직접 확인, NLB 350초 timeout만으로 실패가 생기는지
- `90-measure.sh`가 두 번 실패한 원인
- 장시간(하루 이상) 운영, 대역폭 한계
- resource endpoint 요금의 AZ별 과금 여부
- `outlierDetection` 없이 `connectTimeout`만 둔 failover, `outlierDetection`만 둔 시험에서 15.0초 실패 1건의 원인
- sidecar에 resource endpoint 주소가 하나만 보인 이유와 AZ 장애 때의 동작
- 첫 장애 시험의 "정상" 실패 3건의 원인

실행 script와 `kind` 재현은 [`assets/data/istio-multicluster-overlap/`](../assets/data/istio-multicluster-overlap/README.md)에 있습니다. 파일은 [GitHub의 자료 폴더](https://github.com/Atom-oh/tech-blog/tree/main/assets/data/istio-multicluster-overlap)에서 받습니다. script는 기존 VPC를 Name tag로 조회하며 VPC를 만들지 않습니다. 정리는 `99-teardown.sh`(LoadBalancer Service → resource endpoint → resource configuration → resource gateway → node group, cluster → NAT, EIP → SG, subnet → IAM 순서)와 `98-verify-gone.sh`를 씁니다.

삭제 script는 삭제 호출을 재시도하고, `NotFound` 계열 오류만 삭제 완료로 봅니다. IAM과 EKS 자원은 state에 "이 lab이 만들었다"는 표시가 있는 것만 지우므로, 이름이 같은 다른 lab의 것은 남습니다. NAT gateway, EIP, resource endpoint, SG, subnet, route table은 state 파일의 ID를 지우고, IAM 표시가 있을 때만 tag와 정확한 이름으로 찾은 것도 지웁니다. `98-verify-gone.sh`의 모든 줄이 비어야 state 파일을 치웁니다. preflight는 같은 이름의 자원이 이미 있으면 exit 1로 끝납니다. 만드는 script는 state에 ID가 있으면 멈추므로, 중간에 실패하면 `99-teardown.sh`를 먼저 실행합니다.

**생성, 삭제 script는 첫 시험 뒤에 고쳤고, 고친 script(commit `7b8cea3`)를 2026-12-31에 새 clone에서 수정 없이 처음부터 끝까지 실행했습니다.** 생성, 생성 재실행(모든 생성 단계가 중단됐고 자원이 늘지 않음), gateway 연결 전과 후의 10회 요청(전부 timeout, 전부 `200`), `60`~`90` 시험, 삭제, 빈 state에서의 삭제 재실행(지운 것 없음)입니다. 삭제는 `98-verify-gone.sh`의 모든 줄이 비는 것까지 확인했습니다. `90-measure.sh`는 두 번 실패한 뒤 세 번째에 성공했습니다([9절](#cost)). `variants.sh`의 `kind` 재현은 다시 실행하지 않았습니다. 중간에 실패한 상태에서의 삭제처럼 정상 경로가 아닌 분기는 mock `aws` CLI test로만 확인했습니다.

**그 뒤에 삭제 대상 확인, 환경 변수 차단, `98-verify-gone.sh`의 조회 조건을 고쳤고, commit `2c33e33`의 script를 2026-12-31에 다시 실행했습니다.** 생성, gateway 연결 전과 후의 10회 요청(전부 timeout, 전부 `200`), `60-verify.sh`, 삭제, 빈 state에서의 삭제 재실행(지운 것 없음)입니다. 이번의 연결 전 timeout은 sidecar의 endpoint가 NLB 주소가 아니라 상대 Pod IP인 상태에서 확인했습니다. `70-failure.sh`부터 `90-measure.sh`까지와 생성 재실행은 이번에 실행하지 않았습니다. 이 시험들의 script는 `7b8cea3` 뒤에 바뀌지 않았습니다. 첫 번째 `99-teardown.sh`는 자원을 지운 뒤 마지막 확인에서 IAM `ListRoles`가 `Throttling`으로 거부되어 exit 1로 끝나고 state를 남겼고, 다시 실행해 성공했습니다. `Throttling`의 원인은 확인하지 않았습니다. 다른 account, region, prefix의 state나 export한 환경 변수를 거부하는 분기와 다른 `PREFIX`의 자원을 세지 않는 분기는 mock test로만 확인했습니다.

<details class="code" data-src="scripts/99-teardown.sh" markdown="1">
<summary>script: 시험 자원 삭제 <code>scripts/99-teardown.sh</code></summary>

```bash
#!/usr/bin/env bash
# Delete everything the lab created, then verify. Safe to run again after a partial failure.
source "$(dirname "$0")/env.sh"
# Delete nothing from another account, region or PREFIX than the one that made the state.
if recorded; then same_target; fi
set +e
H="$(dirname "$0")"
# Deletes can be refused for a while (API throttling, "update in progress"): try again.
retry() {
  local err
  for _ in $(seq 60); do
    err=$("$@" 2>&1 >/dev/null) && return 0
    [[ $err == *NotFound* || $err == *NoSuchEntity* ]] && return 0   # already deleted: safe to run again
    sleep 10
  done
  echo "$err" >&2; return 1
}
# gone NAME CHECK...: the check has to fail with a "not found" error. Any other error (throttling,
# expired credentials) says nothing about the resource, so it is checked again.
gone() {
  local d=$1 err; shift
  for _ in $(seq 90); do
    if ! err=$("$@" 2>&1 >/dev/null); then
      grep -qiE 'NotFound|NoSuchEntity|does not exist' <<<"$err" && { log "gone: $d"; return 0; }
      log "$d: check failed, retrying: $err"
    fi
    sleep 10
  done
  log "STILL PRESENT: $d"; return 1
}
endpoint_live() { # a deleted endpoint can still be described for a while
  local s
  s=$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$1" --query 'VpcEndpoints[0].State' --output text) || return
  [[ ${s,,} != deleted ]] || { echo "NotFound: $1 is deleted" >&2; return 1; }
}
union() { tr ' \t' '\n\n' <<<"$*" | grep -vxE '(None)?' | sort -u; }

# IAM role names are unique in the account: with the mark of $P-cluster-role, this state owns the PREFIX.
# Without it, only the IDs recorded in the state file are deleted (no tag or name lookups).
owner=0; made CLUSTER_ROLE "$P-cluster-role" && owner=1
((owner)) || log "no mark for $P-cluster-role in $STATE: deleting only what the state records"
mine=(); made C1 "$C1" && mine+=("$C1"); made C2 "$C2" && mine+=("$C2")
# Tag lookups are limited to the two lab VPCs (the Elastic IP lookup has no VPC to filter on).
# Without both VPC IDs, the VPC lookups are skipped.
V1=${V1:-$(vpc_id "$C1_VPC_NAME")}; V2=${V2:-$(vpc_id "$C2_VPC_NAME")}
vpcs=""
[[ $V1 == vpc-* && $V2 == vpc-* ]] && vpcs="$V1,$V2"
[[ -n $vpcs ]] || log "VPC IDs unknown: skipping VPC tag lookups"
look=""; ((owner)) && look=$vpcs
tag="Name=tag:$TAG_KEY,Values=$TAG_VALUE"

# 1. LoadBalancer Services first, so the controller removes its NLBs and security groups.
if [[ -n ${OPS:-} ]]; then
  "$H/ssh-ops.sh" run 'for c in c1 c2; do kubectl --context $c -n istio-system delete svc istio-eastwestgateway --timeout=300s; done'
fi
for c in "${mine[@]}"; do
  n="$c-eastwest"
  gone "NLB $n" aws elbv2 describe-load-balancers --names "$n" && continue
  # The controller did not remove it, and nothing will once the cluster is gone.
  arn=$(aws elbv2 describe-load-balancers --names "$n" --query 'LoadBalancers[0].LoadBalancerArn' --output text) &&
    retry aws elbv2 delete-load-balancer --load-balancer-arn "$arn"
  gone "NLB $n" aws elbv2 describe-load-balancers --names "$n" || { log "delete $n, then run this again"; exit 1; }
done

# 2. Resource endpoints -> resource configurations -> resource gateways.
ids="${VPCE_GW1:-} ${VPCE_GW2:-} ${VPCE_API1:-} ${VPCE_API2:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-vpc-endpoints --filters "Name=vpc-id,Values=$vpcs" "$tag" "Name=tag:Name,Values=$P-api1,$P-api2,$P-gw1,$P-gw2" \
  --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text)"
endpoints=$(union "$ids")
for id in $endpoints; do retry aws ec2 delete-vpc-endpoints --vpc-endpoint-ids "$id"; done
for id in $endpoints; do gone "$id" endpoint_live "$id"; done
for v in RC_GW1 RC_GW2 RC_API1 RC_API2; do
  [[ -n ${!v:-} ]] && retry aws vpc-lattice delete-resource-configuration --resource-configuration-identifier "${!v}"
done
for v in RC_GW1 RC_GW2 RC_API1 RC_API2; do
  [[ -n ${!v:-} ]] && gone "${!v}" aws vpc-lattice get-resource-configuration --resource-configuration-identifier "${!v}"
done
for v in RGW1 RGW2; do
  [[ -n ${!v:-} ]] && retry aws vpc-lattice delete-resource-gateway --resource-gateway-identifier "${!v}"
done
for v in RGW1 RGW2; do
  [[ -n ${!v:-} ]] && gone "${!v}" aws vpc-lattice get-resource-gateway --resource-gateway-identifier "${!v}"
done

# 3. Node groups, clusters, the controller's target groups, instance.
for c in "${mine[@]}"; do retry aws eks delete-nodegroup --cluster-name "$c" --nodegroup-name ng; done
for c in "${mine[@]}"; do aws eks wait nodegroup-deleted --cluster-name "$c" --nodegroup-name ng; retry aws eks delete-cluster --name "$c"; done
deleted=()   # marks to clear once the steps that still use the cluster names are done
for k in C1 C2; do
  c=${!k}
  made "$k" "$c" || continue
  aws eks wait cluster-deleted --name "$c"; gone "$c" aws eks describe-cluster --name "$c" && deleted+=("$k")
done
if ((${#mine[@]})); then
  for a in $(C1=${mine[0]} C2=${mine[1]:-${mine[0]}} lbc_target_groups); do retry aws elbv2 delete-target-group --target-group-arn "$a"; done
fi
if [[ -n ${OPS:-} ]]; then
  retry aws ec2 terminate-instances --instance-ids "$OPS"; aws ec2 wait instance-terminated --instance-ids "$OPS"
fi

# 4. NAT gateway and EIP (billed per hour, delete before the slow leftovers).
ids="${NAT:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-nat-gateways --filter "Name=vpc-id,Values=$V2" "$tag" "Name=tag:Name,Values=$P-nat" \
  Name=state,Values=pending,available,failed --query 'NatGateways[].NatGatewayId' --output text)"
for id in $(union "$ids"); do
  retry aws ec2 delete-nat-gateway --nat-gateway-id "$id"
  aws ec2 wait nat-gateway-deleted --nat-gateway-ids "$id"
done
ids="${EIP:-}"
((owner)) && ids="$ids $(aws ec2 describe-addresses --filters "$tag" "Name=tag:Name,Values=$P-nat" --query 'Addresses[].AllocationId' --output text)"
for id in $(union "$ids"); do retry aws ec2 release-address --allocation-id "$id"; done

# 5. Security groups (lab ones, the controller's and EKS's), subnets, route tables. ENIs take a while to disappear.
ids="${SG_OPS:-} ${SG_GW1:-} ${SG_GW2:-} ${SG_RGW1:-} ${SG_RGW2:-} ${SG_EP1:-} ${SG_EP2:-} ${CSG1:-} ${CSG2:-}"
if [[ -n $look ]]; then
  ids="$ids $(aws ec2 describe-security-groups --filters "Name=vpc-id,Values=$look" "$tag" "Name=group-name,Values=$P-ops,$P-gw1,$P-gw2,$P-rgw1,$P-rgw2,$P-ep1,$P-ep2" --query 'SecurityGroups[].GroupId' --output text)"
fi
if [[ -n $vpcs ]]; then
  for c in "${mine[@]}"; do
    for key in elbv2.k8s.aws/cluster aws:eks:cluster-name; do
      # EKS cannot delete a cluster security group that our rules still reference, so it can be left behind.
      ids="$ids $(aws ec2 describe-security-groups --filters "Name=vpc-id,Values=$vpcs" "Name=tag:$key,Values=$c" --query 'SecurityGroups[].GroupId' --output text)"
    done
  done
fi
sgs=$(union "$ids")
for g in $sgs; do # show every target before touching its rules
  log "security group to delete: $(aws ec2 describe-security-groups --group-ids "$g" --query 'SecurityGroups[0].[GroupId,GroupName,VpcId]' --output text 2>/dev/null || echo "$g (already gone)")"
done
for g in $sgs; do # break cross-references first
  rules=$(aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$g" --query 'SecurityGroupRules[?!IsEgress].SecurityGroupRuleId' --output text)
  [[ -n $rules && $rules != None ]] && aws ec2 revoke-security-group-ingress --group-id "$g" --security-group-rule-ids $rules >/dev/null
done
for g in $sgs; do
  for _ in $(seq 60); do aws ec2 delete-security-group --group-id "$g" >/dev/null 2>&1 && break
    aws ec2 describe-security-groups --group-ids "$g" >/dev/null 2>&1 || break; sleep 10; done
  gone "$g" aws ec2 describe-security-groups --group-ids "$g"
done
# A deleted cluster's name is free again: without this, a later run would delete a new cluster of that name.
for k in "${deleted[@]}"; do unmake "$k"; done
ids="${S2_1:-} ${S2_2:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V2" "$tag" "Name=tag:Name,Values=$P-private-1,$P-private-2" --query 'Subnets[].SubnetId' --output text)"
for id in $(union "$ids"); do
  for _ in $(seq 60); do aws ec2 delete-subnet --subnet-id "$id" 2>/dev/null && break
    aws ec2 describe-subnets --subnet-ids "$id" >/dev/null 2>&1 || break; sleep 10; done
  gone "$id" aws ec2 describe-subnets --subnet-ids "$id"
done
ids="${RTB2:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$V2" "$tag" "Name=tag:Name,Values=$P-private" --query 'RouteTables[].RouteTableId' --output text)"
for id in $(union "$ids"); do
  retry aws ec2 delete-route-table --route-table-id "$id" && gone "$id" aws ec2 describe-route-tables --route-table-ids "$id"
done

# 6. IAM, only what this state made. $P-cluster-role is the last to go (below).
ACCT=$(aws sts get-caller-identity --query Account --output text)
if made PROFILE "$P-ops"; then
  retry aws iam remove-role-from-instance-profile --instance-profile-name "$P-ops" --role-name "$P-ops-role"
  retry aws iam delete-instance-profile --instance-profile-name "$P-ops" && unmake PROFILE
fi
made OPS_ROLE "$P-ops-role" && retry aws iam delete-role-policy --role-name "$P-ops-role" --policy-name eks-describe
drop_role() { # mark name
  local a
  made "$1" "$2" || return 0
  for a in $(aws iam list-attached-role-policies --role-name "$2" --query 'AttachedPolicies[].PolicyArn' --output text); do
    retry aws iam detach-role-policy --role-name "$2" --policy-arn "$a"
  done
  retry aws iam delete-role --role-name "$2"; gone "$2" aws iam get-role --role-name "$2" && unmake "$1"
}
drop_role NODE_ROLE "$P-node-role"; drop_role OPS_ROLE "$P-ops-role"; drop_role LBC_ROLE "$P-lbc-role"
made LBC_POLICY "$P-lbc-policy" &&
  retry aws iam delete-policy --policy-arn "arn:aws:iam::$ACCT:policy/$P-lbc-policy" && unmake LBC_POLICY
rm -f "$(dirname "$STATE")/ops_key" "$(dirname "$STATE")/ops_key.pub" "$(dirname "$STATE")/known_hosts" "$(dirname "$STATE")/ops.env"
# Set the state file aside only when every line of the check is empty, so the create steps can run again.
left=$("$H/98-verify-gone.sh"); rc=$?
# $P-cluster-role marks this state as the owner of the PREFIX, so it stays while anything else is left:
# the next run then still finds the leftovers by tag.
if ((!rc)) && made CLUSTER_ROLE "$P-cluster-role" &&
  ! grep -vxE "IAM roles: $P-cluster-role *" <<<"$left" | grep -qvE ': *$'; then
  drop_role CLUSTER_ROLE "$P-cluster-role"
  left=$("$H/98-verify-gone.sh"); rc=$?
fi
echo "$left"
if ((rc)) || grep -qvE ': *$' <<<"$left"; then log "resources remain (or the check failed): $STATE is kept. Run this again; what this state did not create is not deleted"; exit 1; fi
mv "$STATE" "$STATE.deleted-$(date -u +%Y%m%dT%H%M%SZ)"
```

</details>

<details class="code" data-src="scripts/98-verify-gone.sh" markdown="1">
<summary>script: 남은 자원 확인 <code>scripts/98-verify-gone.sh</code></summary>

```bash
#!/usr/bin/env bash
# Read-only: every line must be empty.
source "$(dirname "$0")/env.sh"
if recorded; then same_target; fi
log "checking region $AWS_REGION, PREFIX=$P"
# Every PREFIX uses the same project tag, so only the Name tags these scripts give are counted.
# Add the name here when a script creates a new one. No wildcard: "$P-*" also matches a PREFIX such as "$P-b".
names="$P-nat,$P-private,$P-private-1,$P-private-2,$P-ops,$P-gw1,$P-gw2,$P-rgw1,$P-rgw2,$P-ep1,$P-ep2,$P-api1,$P-api2"
f=("Name=tag:$TAG_KEY,Values=$TAG_VALUE" "Name=tag:Name,Values=$names")
q() { echo "$1: $("${@:2}" 2>&1 | tr '\n' ' ')"; }
q "EKS clusters"            aws eks list-clusters --query "clusters[?starts_with(@,'$P-')]" --output text
q "instances"               aws ec2 describe-instances --filters "${f[@]}" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text
q "volumes"                 aws ec2 describe-volumes --filters "${f[@]}" --query 'Volumes[].VolumeId' --output text
q "NAT gateways"            aws ec2 describe-nat-gateways --filter "${f[@]}" Name=state,Values=pending,available,deleting --query 'NatGateways[].NatGatewayId' --output text
q "Elastic IPs"             aws ec2 describe-addresses --filters "${f[@]}" --query 'Addresses[].AllocationId' --output text
q "VPC endpoints"           aws ec2 describe-vpc-endpoints --filters "${f[@]}" --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text
q "subnets"                 aws ec2 describe-subnets --filters "${f[@]}" --query 'Subnets[].SubnetId' --output text
q "route tables"            aws ec2 describe-route-tables --filters "${f[@]}" --query 'RouteTables[].RouteTableId' --output text
q "security groups"         aws ec2 describe-security-groups --filters "${f[@]}" --query 'SecurityGroups[].GroupId' --output text
q "controller SGs"          aws ec2 describe-security-groups --filters "Name=tag:elbv2.k8s.aws/cluster,Values=$C1,$C2" --query 'SecurityGroups[].GroupId' --output text
q "EKS cluster SGs"         aws ec2 describe-security-groups --filters "Name=tag:aws:eks:cluster-name,Values=$C1,$C2" --query 'SecurityGroups[].GroupId' --output text
q "network interfaces"      aws ec2 describe-network-interfaces --query "NetworkInterfaces[?contains(Description,'$P-')].NetworkInterfaceId" --output text
q "load balancers"          aws elbv2 describe-load-balancers --query "LoadBalancers[?starts_with(LoadBalancerName,'$P-')].LoadBalancerName" --output text
q "target groups"           lbc_target_groups
q "resource gateways"       aws vpc-lattice list-resource-gateways --query "items[?starts_with(name,'$P-')].id" --output text
q "resource configurations" aws vpc-lattice list-resource-configurations --query "items[?starts_with(name,'$P-')].id" --output text
q "IAM roles"               aws iam list-roles --query "Roles[?starts_with(RoleName,'$P-')].RoleName" --output text
q "instance profiles"       aws iam list-instance-profiles --query "InstanceProfiles[?starts_with(InstanceProfileName,'$P-')].InstanceProfileName" --output text
q "IAM policies"            aws iam list-policies --scope Local --query "Policies[?starts_with(PolicyName,'$P-')].PolicyName" --output text
q "log groups"              aws logs describe-log-groups --log-group-name-prefix "/aws/eks/$P-" --query 'logGroups[].logGroupName' --output text
```

</details>

<h2 id="refs">13. 참고 자료</h2>

- [Istio multi-primary on different networks](https://istio.io/latest/docs/setup/install/multicluster/multi-primary_multi-network/)
- [Istio deployment models](https://istio.io/latest/docs/ops/deployment/deployment-models/)
- [VPC Lattice resource configuration](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-configuration.html)
- [VPC Lattice resource gateway](https://docs.aws.amazon.com/vpc-lattice/latest/ug/resource-gateway.html)
- [VPC Lattice quotas](https://docs.aws.amazon.com/vpc-lattice/latest/ug/quotas.html)
- [VPC Lattice TLS listener](https://docs.aws.amazon.com/vpc-lattice/latest/ug/tls-listeners.html)
- [EKS cluster API server endpoint](https://docs.aws.amazon.com/eks/latest/userguide/cluster-endpoint.html)
