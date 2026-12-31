---
title: "SNI를 속인 나가는 연결의 차단과 오탐"
date: 2026-12-27
updated: 2026-12-31
order: 14
description: "허용 목록이 TLS의 이름(SNI)만 보면 다른 서버로 가는 연결도 통과합니다. AWS Network Firewall의 Resolved IP Validation이 무엇을 막고, 어떤 정상 연결을 끊고, 무엇을 놓치는지 서울 리전에서 쟀습니다."
tags: security, aws, network, network-firewall, reinvent
---

# SNI를 속인 나가는 연결의 차단과 오탐

<p class="lead">나가는 연결을 도메인으로 거르는 방화벽은 대부분 TLS 첫 메시지에 적힌 이름, <strong>SNI</strong>를 봅니다. 그런데 SNI는 접속하는 쪽이 적는 값입니다. <code>example.com</code>만 허용한 AWS Network Firewall에서, 이름만 <code>example.com</code>으로 적고 다른 서버로 접속했더니 <strong>60번 모두 통과</strong>했습니다. 2026년 10월에 나온 Route 53 Resolved IP Validation으로 이 틈을 막고, 그때 끊기는 정상 연결까지 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 정책 설정만 켜면 절반만 막힙니다</strong><ul>
<li><b>정책 설정</b>은 VPC에서 <b>아무 이름으로든</b> 조회된 IP면 통과시킵니다. 누군가 그 서버의 진짜 이름을 조회하면 위조한 연결이 다시 30/30 통과했습니다.</li>
<li><b>규칙에 조회 이름 조건</b>을 더해야 "이 이름으로 조회된 IP"인지 봅니다. 같은 위조를 60/60 막았습니다.</li>
<li><b>오탐</b>: 켜기 전에 조회해 둔 IP, 다른 DNS로 조회한 IP, 방화벽과 다른 가용 영역의 서버가 막혔습니다.</li>
<li><b>못 막는 것</b>: 허용한 도메인 안의 다른 사용자(S3의 남의 버킷 등)와, 바깥 이름을 허용한 ECH 연결입니다.</li>
</ul></div>

<nav class="toc" markdown="1">

**목차**

1. [SNI만 보는 허용 목록의 틈](#gap)
2. [실험 구성](#setup)
3. [검사가 일어나는 두 시점](#checks)
4. [위조한 연결의 결과](#matrix)
5. [정상인데 막히는 연결](#false)
6. [막지 못하는 연결](#limits)
7. [오탐을 고치며 켜는 순서](#rollout)
8. [쿠팡의 구성과 승인 흐름](#coupang)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="gap">1. SNI만 보는 허용 목록의 틈</h2>

HTTPS 연결은 세 단계로 시작합니다. DNS로 이름의 IP를 찾고, 그 IP로 TCP 연결을 맺고, TLS 첫 메시지(ClientHello)를 보냅니다. SNI(Server Name Indication)는 ClientHello에 평문으로 들어가는 이름입니다. 서버 하나가 여러 사이트를 맡을 때 어느 인증서를 줄지 고르라고 넣는 값이라, **방화벽은 암호를 풀지 않고도 이름을 볼 수 있습니다.**

문제는 앞의 두 단계와 SNI가 서로 묶여 있지 않다는 것입니다. IP는 A 서버로, SNI는 B로 적을 수 있습니다. `curl`에서는 옵션 하나입니다.

```bash
# 정상: 이름을 조회해 그 IP로 접속
curl -sS -m 5 -o /dev/null -w '%{http_code}\n' https://example.com

# 위조: 이름은 example.com, IP는 www.howsmyssl.com의 서버
curl -sS -m 5 -o /dev/null --resolve example.com:443:34.71.45.200 https://example.com
```

`example.com`만 허용한 도메인 목록 뒤에서 둘째 명령을 실행한 결과의 첫 줄입니다.

```text
curl: (60) SSL: no alternative certificate subject name matches target hostname 'example.com'
```

오류처럼 보이지만 **방화벽은 통과했습니다.** 다른 서버의 인증서를 받은 `curl`이 이름이 다르다며 스스로 멈춘 것입니다. 접속하는 프로그램이 인증서를 확인하지 않으면 그대로 통신합니다. 악성 코드는 확인할 이유가 없습니다.

[13편](/dns-exfiltration-firewall/)에서는 DNS 조회로 새는 데이터를 막았습니다. 그 글의 끝에 남긴 것이 "코드에 IP를 직접 적어 DNS를 아예 거치지 않는 연결"입니다. 이 글은 그 길을 다룹니다.

<h2 id="setup">2. 실험 구성</h2>

이미 있는 VPC에 서브넷과 라우팅 테이블을 새로 만들고, 서버에서 나가는 길과 돌아오는 길이 모두 방화벽을 지나게 했습니다.

<figure class="diagram" id="fig-path">
  <a href="/assets/sniegress-path.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/sniegress-path-mobile.svg" width="360" height="568">
    <img class="sniegress-figure" src="/assets/sniegress-path.svg" width="960" height="400" loading="lazy" alt="한 VPC 안에 새로 만든 서브넷 세 개. 시험 서버 서브넷의 라우팅 테이블은 0.0.0.0/0을 방화벽 엔드포인트로 보낸다. 방화벽 서브넷은 0.0.0.0/0을 NAT 게이트웨이로 보낸다. NAT 서브넷은 0.0.0.0/0을 인터넷 게이트웨이로 보내고, 시험 서버의 대역은 방화벽 엔드포인트로 되돌린다. DNS 조회는 방화벽을 지나지 않고 Route 53 Resolver로 가며, 방화벽은 Resolver의 답을 참조한다.">
  </picture></a>
  <figcaption>돌아오는 길을 빼먹으면 방화벽이 연결의 절반만 봅니다. NAT 서브넷의 라우팅 테이블에 서버 대역을 방화벽으로 보내는 경로가 필요합니다. <a href="/assets/sniegress-path.svg">데스크톱 그림 확대</a> · <a href="/assets/sniegress-path-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

시험 서버 하나에 IP를 다섯 개 붙이고, **출발 IP마다 다른 규칙**을 걸었습니다. 같은 시각에 같은 방화벽으로 같은 목적지에 접속해 비교하려는 것입니다.

| 조건 | 정책의 IP 검증 | 규칙 |
|---|---|---|
| 대조군 | 끔 | 443번 모두 통과 |
| SNI만 | 끔 | SNI가 허용 목록에 있으면 통과 |
| SNI + 정책 검증 | REJECT | 위와 같음 |
| SNI + 조회 이름 | REJECT | SNI가 목록에 있고, 목적지가 **그 이름으로 조회된 IP**면 통과 |
| 조회 이름만 | REJECT | SNI는 보지 않고, 목적지가 허용한 이름으로 조회된 IP면 통과 |

정책의 IP 검증이 "끔"인 조건은 그 출발 IP를 `SourceIPRanges`(검증할 출발지를 정하는 항목)에서 빼서 만들었습니다.

목적지는 누구나 접속해도 되는 시험용 사이트입니다. TLS 악수까지만 하고 끊었고, 이름을 속인 연결로는 데이터를 보내지 않았습니다. 서버의 인증서를 받으면 "통과"로 셌습니다. 방화벽이 끊으면 RST가 돌아옵니다. 조건과 예상은 [측정 전에 고정했습니다](/assets/data/sni-spoofing-egress/plan.md).

<h2 id="checks">3. 검사가 일어나는 두 시점</h2>

Resolved IP Validation은 Route 53 Resolver가 VPC에 준 답을 기록해 두고, 방화벽이 목적지 IP를 그 기록과 비교하는 기능입니다. 켜는 곳이 둘이고, **보는 시점과 묻는 말이 다릅니다.**

<figure class="diagram" id="fig-checks">
  <a href="/assets/sniegress-checks.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/sniegress-checks-mobile.svg" width="360" height="460">
    <img class="sniegress-figure" src="/assets/sniegress-checks.svg" width="960" height="404" loading="lazy" alt="첫 패킷 SYN에서는 목적지 IP만 보인다. 정책의 Resolved IP Validation이 이때, 그 IP가 어떤 이름으로든 조회된 적이 있는지 본다. TCP 연결 뒤 ClientHello에서 SNI가 보인다. SNI 규칙은 이름만 비교하고, aws_route_53_resolved_domain을 더한 규칙은 목적지 IP가 그 이름으로 조회됐는지까지 본다.">
  </picture></a>
  <figcaption>SYN에는 이름이 없습니다. 그래서 정책 검증은 "조회된 적 있는 IP인가"까지만 물을 수 있습니다. <a href="/assets/sniegress-checks.svg">데스크톱 그림 확대</a> · <a href="/assets/sniegress-checks-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**정책 설정**은 첫 패킷에서 IP만 봅니다. 방화벽 정책에 이 블록을 넣습니다.

```json
"Route53ResolvedIPValidation": {
  "Action": "REJECT",
  "DNSFirewallRuleGroupId": "rslvr-frg-…",
  "DNSExpiryExceptionPolicy": "CONTINUE"
}
```

`Action`은 `ALERT`(기록만), `DROP`(조용히 버림), `REJECT`(버리고 RST를 보냄)입니다. `DNSExpiryExceptionPolicy`는 조회 기록이 만료된 IP를 어떻게 할지 정합니다. `CONTINUE`는 만료돼도 유효하게 봅니다. 이미 열린 연결에만 해당한다고 읽히는 문서도 있습니다. 이 실험은 모두 `CONTINUE`로 쟀습니다. DNS Firewall 규칙 그룹은 조회 기록을 받아 오는 통로라서 **비어 있어도 되지만, VPC에 연결돼 있어야** 합니다.

**규칙의 조회 이름 조건**은 SNI와 IP를 함께 봅니다. Suricata 규칙에서는 `aws_route_53_resolved_domain`입니다.

```text
# 전: 이름만
pass tls $HOME_NET any -> any 443 (tls.sni; content:"example.com"; nocase; startswith; endswith; flow:to_server,established; sid:10;)

# 후: 이름, 그리고 그 이름으로 조회된 IP
pass tls $HOME_NET any -> any 443 (tls.sni; content:"example.com"; nocase; startswith; endswith; aws_route_53_resolved_domain:"example.com"; flow:to_server,established; sid:20;)
```

이 규칙은 **정책 설정이 켜져 있을 때만** 동작합니다. `ALERT`여도 됩니다.

도메인 목록을 쓴다면 `TargetTypes`에 값 하나를 더합니다. 7장에 그 명령이 있습니다.

```json
"TargetTypes": ["TLS_SNI", "AWS_ROUTE_53_RESOLVED_DOMAIN"]
```

<h2 id="matrix">4. 위조한 연결의 결과</h2>

<figure class="diagram" id="fig-matrix">
  <a href="/assets/sniegress-matrix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/sniegress-matrix-mobile.svg" width="360" height="888">
    <img class="sniegress-figure" src="/assets/sniegress-matrix.svg" width="960" height="530" loading="lazy" alt="조건별 결과. 허용한 이름, 정상 연결: SNI만 통과 10/10, SNI + 정책 검증 통과 10/10, SNI + 조회 이름 통과 10/10. 허용하지 않은 이름: SNI만 막음 10/10 · ClientHello, SNI + 정책 검증 막음 10/10 · ClientHello, SNI + 조회 이름 막음 10/10 · ClientHello. SNI 위조, 조회 안 된 IP: SNI만 통과 · 샘 30/30, SNI + 정책 검증 막음 30/30 · SYN, SNI + 조회 이름 막음 30/30 · SYN. SNI 위조, 조회된 IP: SNI만 통과 · 샘 30/30, SNI + 정책 검증 통과 · 샘 30/30, SNI + 조회 이름 막음 30/30 · ClientHello. 같은 IP의 다른 이름: SNI만 막음 10/10 · ClientHello, SNI + 정책 검증 막음 10/10 · ClientHello, SNI + 조회 이름 막음 10/10 · ClientHello. 막지 않는 대조군에서는 모두 통과했다.">
  </picture></a>
  <figcaption>대조군은 모두 통과했습니다. 위조는 서버 3곳에 10번씩, 나머지는 10번씩입니다. SYN은 연결 자체가 거부된 것, ClientHello는 연결된 뒤 이름을 보고 끊은 것입니다. <a href="/assets/sniegress-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/sniegress-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

SNI만 본 규칙은 위조한 연결을 60번 중 60번 통과시켰습니다. 받은 인증서도 `example.com`이 아니라 실제로 닿은 서버의 것이었습니다.

정책 검증은 결과가 갈렸습니다. 조회된 적 없는 IP는 30번 모두 막았지만, **그 서버의 진짜 이름을 한 번 조회한 뒤에는 30번 모두 통과**시켰습니다. 두 경우의 차이는 조회 기록 한 줄입니다.

<figure class="diagram" id="fig-record">
  <a href="/assets/sniegress-record.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/sniegress-record-mobile.svg" width="360" height="626">
    <img class="sniegress-figure" src="/assets/sniegress-record.svg" width="960" height="412" loading="lazy" alt="SNI는 example.com, 목적지는 www.howsmyssl.com의 IP 34.71.45.200인 같은 연결. 조회 기록에 이 IP가 없을 때는 정책 검증과 이름별 규칙이 모두 막는다. VPC의 누군가 www.howsmyssl.com을 조회하면 기록에 한 줄이 생긴다. 정책 검증은 기록에 있는 IP라 통과시키고, 이름별 규칙은 example.com으로 조회된 IP가 아니라 막는다.">
  </picture></a>
  <figcaption>목적지 서버의 이름을 VPC의 누가 조회해도 기록에 남습니다. 위조하는 프로그램이 직접 조회해도 마찬가지입니다. <a href="/assets/sniegress-record.svg">데스크톱 그림 확대</a> · <a href="/assets/sniegress-record-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

조회 기록은 규칙 그룹이 연결된 **모든 VPC가 함께 씁니다**([문서](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-how-it-works.html)). 다른 팀이 자주 쓰는 서비스의 IP는 이미 기록에 있다고 봐야 합니다. 그래서 정책 검증은 IP를 코드에 직접 적은 연결을 막는 층이고, SNI 위조를 막는 것은 이름별 규칙입니다.

반대로 IP만 보고 SNI를 보지 않으면 어떻게 될까요? `www.example.com`은 `example.com`과 같은 IP를 씁니다. SNI 조건을 뺀 규칙은 허용하지 않은 `www.example.com`을 10번 모두 통과시켰습니다. CDN에서는 수많은 사이트가 IP를 나눠 씁니다. **SNI와 IP를 둘 다 봐야 합니다.**

로그에서도 구분됩니다. 다음은 조회된 IP로 위조한 연결을 이름별 규칙이 막은 기록이고, 필요한 필드만 남겼습니다.

```json
{
  "src_ip": "10.0.x.x", "dest_ip": "34.71.45.200",
  "tls": { "sni": "example.com" },
  "route53_resolved_ip": true,
  "alert": { "action": "blocked", "signature": "not allowed" }
}
```

`route53_resolved_ip`가 **`true`인데 막혔습니다.** 이 필드는 "아무 이름으로든 조회됐나"의 답이라, `true`만 보고 정상 연결이라고 판단하면 안 됩니다.

<div class="callout"><strong>확인 문제 1</strong>정책 검증을 REJECT로 켰고, 규칙은 SNI만 봅니다. 악성 코드가 자기 서버의 이름을 VPC 기본 DNS로 먼저 조회한 뒤, SNI에 <code>example.com</code>을 적고 그 IP로 접속하면 막힐까요?
<details><summary>답 보기</summary>안 막힙니다. 자기가 조회했으므로 IP가 기록에 있고, SNI도 허용한 이름입니다. 규칙에 <code>aws_route_53_resolved_domain</code>을 더하거나, DNS Firewall의 허락 목록으로 그 이름의 조회 자체를 막아야 합니다.</details></div>

<h2 id="false">5. 정상인데 막히는 연결</h2>

이 기능은 "VPC의 Resolver가 답한 IP"만 믿습니다. 정상 프로그램도 그 전제에서 벗어나면 끊깁니다. 가용 영역을 뺀 나머지는 대조군에서 모두 통과한 연결입니다. 가용 영역은 대조군 없이 방화벽 로그의 `false`로 확인했습니다.

| 정상 연결 | 결과 | 고치는 법 |
|---|---|---|
| 켜기 전에 조회해 둔 IP로 새 연결 | 15/15 막힘. 다시 조회한 뒤 14/15 통과 | ALERT로 먼저 켜서 기록을 쌓음 |
| `8.8.8.8`이 답한 S3 IP로 연결 | 24/50 막힘 | VPC 기본 DNS를 쓰게 함 |
| 방화벽과 다른 가용 영역의 서버가 조회하고 연결 | 20/20 막힘 | 가용 영역마다 방화벽 엔드포인트를 둠 |
| 규칙에 CNAME이 가리키는 이름만 적음 | 10/10 막힘 | 프로그램이 **묻는 이름**을 적음 |

**켜기 전 조회**에서 다시 조회하고도 막힌 1번은 검증을 켠 지 8초 만의 일입니다(7장). 빈 규칙 그룹만 연결하고 정책 검증을 끈 동안의 조회는 기록되지 않았습니다. **기록은 ALERT를 켠 때부터 쌓입니다.**

**다른 DNS**는 두 가지로 실패합니다. 검증을 켠 서버가 `8.8.8.8`에 53번으로 직접 물으면, `8.8.8.8` 자체가 조회된 적 없는 IP라서 **조회부터 막힙니다.** 주소를 이미 받았다면 결과가 고르지 않습니다. 그 경우를 보려고 검증을 끈 IP로 `8.8.8.8`에 묻고, 받은 주소로 연결했습니다. 도쿄 S3처럼 IP가 많은 서비스는 리졸버마다 다른 IP를 줍니다. 받은 IP를 VPC DNS가 앞서 답한 적이 있으면 22번 모두 통과했고, 없으면 28번 중 24번 막혔습니다. IP가 고정된 `example.com`은 `8.8.8.8`로 물어도 10번 모두 통과했습니다. **"가끔만 실패하는 장애"가 됩니다.** 외부 DNS가 답한 주소를 다른 곳에서 받아 오거나, HTTPS로 감싼 DNS(DoH) 서버의 IP가 이미 기록에 있을 때 이렇게 될 수 있습니다. DoH는 직접 재지 않았습니다.

**가용 영역**도 비슷합니다. 조회 기록은 가용 영역마다 따로입니다. 2b의 서버가 조회한 IP는 2a의 방화벽이 몰랐습니다. 그런데 2a의 서버가 이미 조회한 IP로는 2b의 서버도 10번 모두 연결됐습니다. 비용을 아끼려고 방화벽 엔드포인트를 한 곳에만 둔 구성이라면 켜기 전에 고쳐야 합니다.

**CNAME**은 `alias → target`일 때 프로그램이 묻는 `alias`만 적으면 10번 모두 통과했습니다("조회 이름만" 규칙으로 잼). 콘솔에서 확인한 최종 이름(`…cloudfront.net` 등)을 적으면 막힙니다.

### 걱정했지만 괜찮았던 것

**IP가 자주 바뀌는 서비스.** 도쿄 S3 주소를 200번 조회하고 바로 연결했습니다. 그중 80번 이상은 그 순간 처음 나온 IP였습니다. 답을 받고 가장 짧게는 0.03ms 뒤에 연결했는데도, 정책 검증과 이름별 규칙 모두 한 번도 막지 않았습니다. 아무도 조회한 적 없는 IP 200개로 정책 검증을 다시 시험했을 때도 방화벽의 거부는 없었습니다(81개 연결, 119개는 그 IP의 서버가 응답하지 않음).

**TTL이 지난 IP를 계속 쓰는 프로그램.** 답의 TTL이 1초에서 300초인 이름 14개를 한 번만 조회하고, 3시간 동안 1분(3개는 10분)마다 새로 연결했습니다. 정책 검증과 "조회 이름만" 규칙에서 2,012번씩, **한 번도 막히지 않았습니다.** TTL이 1초인 이름도 그랬습니다. 기록이 남아 있던 것인지, 만료됐는데 `CONTINUE`가 통과시킨 것인지는 가리지 못했습니다. 문서는 "TTL보다 오래" 둔다고만 적고 기간은 밝히지 않습니다. 문제 해결 문서는 만료되면 새 연결이 막힌다고도 적으므로, 오래 재조회하지 않는 프로그램은 고치세요. 뒤집어 말하면 `CONTINUE`에서는 **위조에 쓸 수 있는 IP도 그만큼 오래 통합니다.**

<div class="callout"><strong>확인 문제 2</strong>REJECT로 켠 뒤 한 서비스만 하루에 몇 번씩 연결이 거부됩니다. 이름 조회는 되고, 다시 시도하면 연결될 때도 있습니다. 무엇부터 볼까요?
<details><summary>답 보기</summary>그 서비스가 주소를 어디서 받는지(DoH, 외부에서 받아 온 IP)와 가용 영역입니다. 둘 다 다른 서버의 조회와 IP가 겹칠 때만 통과해서 간헐적인 장애로 보입니다.</details></div>

<h2 id="limits">6. 막지 못하는 연결</h2>

### 허용한 도메인 안의 다른 사용자

`s3.ap-northeast-2.amazonaws.com`을 허용한 상태에서 제 버킷 두 개에 자격 증명 없이 요청했습니다. "조회 이름만"을 뺀 네 조건의 결과가 같았습니다. 하나는 업무용, 하나는 "남의 버킷" 역할입니다.

```text
업무용 버킷     HTTP 403  10/10
다른 버킷       HTTP 403  10/10
```

403은 방화벽이 아니라 **S3가 한 대답**입니다. 두 요청 모두 S3까지 갔습니다. 이름도 IP도 진짜라서 방화벽은 둘을 구분할 수 없습니다. 이 틈은 [S3용 VPC 엔드포인트 정책](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints-s3.html)처럼 버킷과 계정을 보는 장치로 막아야 합니다. 파일 공유, 코드 저장소, 메신저처럼 누구나 계정을 만드는 도메인도 같습니다.

### ECH

ECH(Encrypted Client Hello)는 진짜 이름을 암호화하고, 평문 SNI에는 서비스 제공자가 정한 바깥 이름만 적습니다. 누구를 속이려는 것이 아니라 사생활을 지키는 표준 기능입니다. 시험용 프로그램으로 ECH를 켜고 연결했습니다(모두 서버가 ECH를 받아들임).

<figure class="diagram" id="fig-ech">
  <a href="/assets/sniegress-ech.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/sniegress-ech-mobile.svg" width="360" height="628">
    <img class="sniegress-figure" src="/assets/sniegress-ech.svg" width="960" height="406" loading="lazy" alt="바깥 이름만 허용한 목록: 방화벽에 보이는 이름은 public.tls-ech.dev이고 실제로는 tls-ech.dev에 닿으려 한다. 막아야 하는 안쪽 이름이 나감. SNI만 통과 10/10, 정책 검증 통과 10/10, 이름별 규칙 통과 10/10. 안쪽 이름만 허용한 목록: 방화벽에 보이는 이름은 cloudflare-ech.com이고 실제로는 crypto.cloudflare.com에 닿으려 한다. 허용한 이름인데 막힘. SNI만 막음 10/10, 정책 검증 막음 10/10, 이름별 규칙 막음 10/10. 바깥 이름을 아무도 조회하지 않았을 때 이름별 규칙은 막음 10/10.">
  </picture></a>
  <figcaption>두 이름을 모두 VPC에서 조회한 뒤의 결과입니다. 바깥 이름을 아무도 조회하지 않았을 때 이름별 규칙은 10/10 막았습니다. <a href="/assets/sniegress-ech.svg">데스크톱 그림 확대</a> · <a href="/assets/sniegress-ech-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

바깥 이름을 허용하면 그 뒤의 어떤 사이트로 가는지 알 수 없습니다. 바깥 이름과 안쪽 이름이 같은 IP를 쓰므로, **바깥 이름이 한 번만 조회돼도 이름별 규칙까지 통과**했습니다. `cloudflare-ech.com` 같은 바깥 이름은 허용 목록에 넣지 마세요.

반대로 안쪽 이름만 허용하면 정상 연결이 막힙니다. ECH를 끄면 통과했습니다. ECH에 필요한 키는 DNS의 HTTPS 레코드로 받으므로, 관리하는 서버와 브라우저에서 ECH를 끄는 것이 현실적입니다. AWS의 [교육기관용 웹 필터링 글](https://aws.amazon.com/blogs/publicsector/web-filtering-for-education-using-aws-network-firewall/)은 ECH로 SNI를 읽지 못하면 방화벽이 연결을 끊는다고 적습니다. 이번 실험에서는 바깥 이름이 평문 SNI로 읽혔고, 그 이름을 허용했을 때는 통과했습니다.

<h2 id="rollout">7. 오탐을 고치며 켜는 순서</h2>

<figure class="diagram" id="fig-order">
  <a href="/assets/sniegress-order.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/sniegress-order-mobile.svg" width="360" height="566">
    <img class="sniegress-figure" src="/assets/sniegress-order.svg" width="960" height="398" loading="lazy" alt="네 단계. 1. 준비: 빈 DNS Firewall 규칙 그룹 연결. 조회를 막지 않음. 기록은 아직 없음. 상태: 위조 통과. 2. ALERT: 정책 검증을 기록만. 조회 기록 시작. 로그의 false를 고침. 상태: 위조 통과, 로그에 false. 3. 규칙: 허용 목록에 조회 이름 조건. 이름과 IP가 맞지 않으면 막힘. 상태: TLS 위조 막음. 4. REJECT: 정책 검증으로 막기. 첫 패킷에서, TLS가 아니어도 막힘. 상태: 조회 안 된 IP 모두 막음.">
  </picture></a>
  <figcaption>5장의 오탐은 대부분 2단계의 로그에서 미리 찾을 수 있습니다. <a href="/assets/sniegress-order.svg">데스크톱 그림 확대</a> · <a href="/assets/sniegress-order-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

아래 절차를 도메인 목록 하나로 `example.com`과 S3를 허용한 방화벽에서 실행했습니다. 그 뒤 검증 범위 보존과 되돌리기를 더해 다듬은 아래 명령은, 방화벽에 붙이지 않은 정책과 규칙 그룹으로 다시 확인했습니다. Classic 정책, strict order 기준이고 `jq`와 **최신 AWS CLI**가 필요합니다.

<div class="callout bad"><strong>옛 AWS CLI로 정책을 수정하지 마세요</strong>2.35.11은 이 설정을 모릅니다. 2.44.8에서 확인했습니다. <code>update-firewall-policy</code>는 정책 전체를 덮어쓰므로, 설정을 모르는 도구로 읽어서 다시 쓰면 켜 둔 검증이 사라질 수 있습니다. Terraform 같은 도구도 지원하는 버전인지 먼저 확인하세요.</div>

### 점검

정책 설정과 규칙을 읽어 이름만 믿는 규칙을 찾는 [스크립트](/assets/data/sni-spoofing-egress/scripts/check-egress.py)입니다. 읽기만 합니다. 웹 포트로 나가는데 SNI나 HTTP Host 헤더를 보지 않는 통과 규칙도 틈으로 셉니다. 목적지가 `any`나 `/1`처럼 넓은 규칙, 2장 표의 "조회 이름만"처럼 `aws_route_53_resolved_domain`만 적은 규칙이 그렇습니다. 정책의 Resolved IP Validation 설정은 규칙과 따로 점검해 출력도 따로 냅니다.

```text
$ python3 check-egress.py <방화벽 이름>
틈    정책의 Resolved IP Validation: 꺼짐. 조회한 적 없는 IP로도 나갈 수 있음
틈    re-14-allow · 도메인 목록: 이름만 보고 통과 (example.com, s3.ca-central-1.amazonaws.com)
요약: 틈 있음
```

### 켜기 전에 볼 것

```bash
FW=<방화벽 이름>
# 로그: FLOW와 ALERT가 둘 다 있어야 함
aws network-firewall describe-logging-configuration --firewall-name "$FW" \
  --query 'LoggingConfiguration.LogDestinationConfigs[].LogType' --output text
# 엔진이 다시 시작될 때 기존 연결을 어떻게 할지, 허용하지 않은 연결을 어떻게 할지
POLICY=$(aws network-firewall describe-firewall --firewall-name "$FW" \
  --query Firewall.FirewallPolicyArn --output text)
aws network-firewall describe-firewall-policy --firewall-policy-arn "$POLICY" \
  | jq '(.FirewallPolicyResponse | {NumberOfAssociations})
      + (.FirewallPolicy | {StatefulEngineOptions, StatefulDefaultActions})'
# 고칠 규칙 그룹을 쓰는 정책의 수
aws network-firewall describe-rule-group --type STATEFUL --rule-group-name <규칙 그룹 이름> \
  --query RuleGroupResponse.NumberOfAssociations --output text
```

- **공유하는 정책과 규칙 그룹**인지 보세요. 두 수가 모두 1이어야 이 절차가 그대로 맞습니다. 정책을 여러 방화벽이 쓰면 설정이 모두에 적용되고, 규칙 그룹을 검증이 꺼진 다른 정책도 쓰면 그쪽에서는 이름 조건 규칙이 꺼집니다.
- **서버가 다른 VPC에 있다면** 1단계의 규칙 그룹을 그 VPC들에도 모두 연결해야 합니다. 조회는 연결된 VPC의 것만 기록됩니다.
- **점검 시간에 켜세요.** 처음 켜거나 끌 때는 [엔진이 다시 시작될 수 있고](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-policy-setting.html), 그때 기존 연결은 `StreamExceptionPolicy`를 따릅니다. [API나 CLI로 만들며 정하지 않았다면 `DROP`](https://docs.aws.amazon.com/network-firewall/latest/developerguide/stream-exception-policy.html)이라 기존 연결이 끊길 수 있습니다. `ALERT`에서 `REJECT`로 바꿀 때는 다시 시작하지 않습니다.
- **기본 동작**에 `aws:drop_established_app_layer_to_server` 같은 거부와 `aws:alert_established_app_layer_to_server`가 함께 있어야 합니다. strict order에서는 도메인 목록이 거부 규칙을 자동으로 만들지 않습니다. alert가 없으면 막힌 연결의 로그도 없습니다.

### 1단계. 빈 DNS Firewall 규칙 그룹 연결

규칙이 없는 그룹이라 조회를 막지 않습니다. 13편의 규칙 그룹도 `9000`번이므로 여기서는 `9001`을 씁니다. 이미 붙은 번호와 겹치지 않는지 보세요. DNS Firewall이 응답하지 않을 때의 [기본 동작은 조회 차단](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-vpc-configuration.html)이라는 점도 13편과 같습니다.

```bash
VPC_ID=$(aws network-firewall describe-firewall --firewall-name "$FW" \
  --query Firewall.VpcId --output text)
G=$(aws route53resolver create-firewall-rule-group --name egress-resolved-ip \
  --query FirewallRuleGroup.Id --output text)
aws route53resolver associate-firewall-rule-group --firewall-rule-group-id "$G" \
  --vpc-id "$VPC_ID" --priority 9001 --name egress-resolved-ip \
  --query FirewallRuleGroupAssociation.Status --output text
```

연결 상태가 `COMPLETE`가 될 때까지 1분쯤 기다립니다.

### 2단계. ALERT로 켜기

정책 전체를 읽어 설정 하나만 바꾸고 다시 씁니다. 이미 정해 둔 검증 범위는 그대로 둡니다.

```bash
set_validation() {   # set_validation ALERT|DROP|REJECT ['{범위}']
  POLICY=$(aws network-firewall describe-firewall --firewall-name "$FW" \
    --query Firewall.FirewallPolicyArn --output text) &&
  aws network-firewall describe-firewall-policy --firewall-policy-arn "$POLICY" > policy.json &&
  jq --arg g "$G" --arg a "$1" '.FirewallPolicy | .Route53ResolvedIPValidation =
    ((.Route53ResolvedIPValidation // {DNSFirewallRuleGroupId: $g,
      DNSExpiryExceptionPolicy: "CONTINUE"}) + {Action: $a}
      + '"${2:-null}"')' policy.json > new.json &&
  aws network-firewall update-firewall-policy --firewall-policy-arn "$POLICY" \
    --update-token "$(jq -r .UpdateToken policy.json)" --firewall-policy file://new.json \
    --query FirewallPolicyResponse.FirewallPolicyStatus --output text
}
set_validation ALERT
```

AWS는 [약 24시간 관찰](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-recommendations.html)한 뒤 막으라고 권합니다. 그동안 flow 로그에서 `false`를 찾습니다. 로그를 S3에 쌓는다면 내려받아 이렇게 셉니다. 아래 결과는 실험 초반의 로그입니다.

```bash
find fwlogs -path '*flow*' -name '*.gz' -exec zcat {} + \
  | jq -r '.event | select(.netflow.route53_resolved_ip == false)
      | [.src_ip, .dest_ip, .dest_port, .proto] | @tsv' | sort | uniq -c | sort -rn
```

```text
      1 10.0.x.x	8.8.8.8	53	UDP
      1 10.0.x.x	34.71.45.200	443	TCP
      1 10.0.x.x	34.138.246.121	443	TCP
      1 10.0.x.x	3.221.253.123	443	TCP
```

첫 줄이 5장에서 본 "다른 DNS를 쓰는 서버"이고, 나머지는 제가 위조한 연결입니다. **출발 IP를 고칠 목록**으로 쓰세요. CNAME을 잘못 적은 규칙은 여기에 나오지 않습니다. IP는 조회된 것이라 `true`이기 때문입니다. 허용 목록의 이름이 프로그램이 묻는 이름인지 따로 확인하세요.

고칠 수 없는 정상 연결이 있으면 검증할 범위를 조정합니다. 두 항목은 뜻이 반대입니다.

- `BypassDestinationValidationIPRanges`: 검증에서 **뺄 목적지**. IP로 직접 접속해야 하는 곳만 적습니다. 많이 적을수록 틈도 커집니다.
- `SourceIPRanges`: **검증할 출발지**. 적으면 그 대역만 검증하고 나머지 출발지는 검증하지 않습니다. 항목을 **적지 않으면** 방화벽의 VPC와 방화벽에 추가로 붙인 VPC의 대역만 검증합니다. Transit Gateway로 다른 VPC의 연결을 받는 중앙 구성에서는 클라이언트 대역을 직접 적어야 합니다. Transit Gateway에 직접 붙인 방화벽은 자체 VPC가 없어 생략 시 기본값이 `10.0.0.0/16`이므로 [클라이언트 대역을 모두 적습니다](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-policy-setting.html). **빈 목록 `[]`은 [아무것도 검증하지 않습니다](https://docs.aws.amazon.com/network-firewall/latest/APIReference/API_Route53ResolvedIPValidation.html)**

두 항목은 `set_validation`의 둘째 인자로 넣습니다. 이미 REJECT로 켰다면 첫 인자도 REJECT로 적으세요.

```bash
set_validation ALERT '{BypassDestinationValidationIPRanges: [
  {AddressDefinition: "203.0.113.10/32"}]}'
```

넣은 값은 다음 `set_validation`에서도 남고, 같은 항목을 다시 넣으면 목록 전체가 바뀝니다. 뺄 목적지는 `[]`로 비우면 되지만, `SourceIPRanges`를 `[]`로 비우면 검증이 꺼집니다. 기본값으로 되돌리려면 정책에서 그 항목 자체를 지워야 합니다. 두 항목은 정책 검증에만 해당하고, 이름별 규칙은 이 범위와 상관없이 검사합니다.

<div class="callout warn"><strong>3단계로 가기 전에 지표 하나</strong>CloudWatch의 <code>DnsAzUnavailableFlows</code>가 0인지 보세요. 0이 아니면 이 기능을 지원하지 않는 가용 영역입니다. 그곳에서는 정책이 ALERT여도 이름별 규칙이 <a href="https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-troubleshooting.html">트래픽을 버린다고</a> 문서는 적습니다. 이 실험에서는 0이었습니다.</div>

### 3단계. 허용 목록에 조회 이름 조건 더하기

하루 뒤에 새 터미널에서 이어 한다면 `FW`와 `set_validation`부터 다시 정의합니다.

```bash
RULES=<도메인 목록 규칙 그룹 이름>
edit_types() {   # edit_types <jq 식>: 지금 규칙을 읽어 TargetTypes만 고쳐 쓴다
  aws network-firewall describe-rule-group --type STATEFUL \
    --rule-group-name "$RULES" > rules.json &&
  jq ".RuleGroup | .RulesSource.RulesSourceList.TargetTypes |= ($1)" rules.json > rules-new.json &&
  aws network-firewall update-rule-group --type STATEFUL --rule-group-name "$RULES" \
    --update-token "$(jq -r .UpdateToken rules.json)" --rule-group file://rules-new.json \
    --query RuleGroupResponse.RuleGroupStatus --output text
}
edit_types '. + ["AWS_ROUTE_53_RESOLVED_DOMAIN"] | unique'
```

**아직 ALERT인데도** 위조한 연결은 여기서 끊겼습니다.

```text
# 위조, 조회된 IP
$ curl -sS -m 5 -o /dev/null --resolve example.com:443:34.71.45.200 https://example.com
curl: (28) Connection timed out after 5001 milliseconds
# 위조, 조회된 적 없는 IP
$ curl -sS -m 5 -o /dev/null --resolve example.com:443:3.5.254.214 https://example.com
curl: (28) Connection timed out after 5002 milliseconds
# 정상
$ curl -sS -m 5 -o /dev/null -w '%{http_code}\n' https://example.com
200
```

허용 목록에 맞지 않는 연결을 정책의 기본 동작이 조용히 버려서 시간 초과로 보입니다.

### 4단계. REJECT로 막기

```bash
set_validation REJECT
```

조회된 적 없는 IP는 이제 첫 패킷에서 바로 거부됩니다. TLS가 아닌 연결에도 적용됩니다. UDP 53번으로 `8.8.8.8`에 묻는 조회는 통과 규칙이 있는데도 막혔습니다.

```text
# 위조, 조회된 적 없는 IP
$ curl -sS -m 5 -o /dev/null --resolve example.com:443:3.5.254.214 https://example.com
curl: (7) Failed to connect to example.com:443 after 1 ms: Could not connect to server
```

점검 스크립트를 다시 실행하면 `찾은 틈 없음`이 나옵니다. 범위를 조정했다면 스크립트가 그 범위의 옳고 그름을 알 수 없어 `확인하지 못한 것이 있음`이 나옵니다. 방화벽 상태(`IN_SYNC`)만 믿지 말고 **실제 연결로 확인하세요.** 따로 두 번 쟀을 때는 요청 후 8초와 10초에 막히기 시작했지만, 위 명령을 처음 실행했을 때는 `IN_SYNC`가 나온 직후에도 첫 패킷이 통과했습니다(3단계의 규칙이 막아 시간 초과). 켠 지 8초 만에는 방금 조회한 IP가 한 번 막히기도 했습니다. 바꾼 직후에는 양쪽으로 어긋날 수 있습니다.

### 되돌리기

새 터미널이라면 `FW`, `RULES`와 두 함수부터 다시 정의합니다.

```bash
set_validation ALERT                               # 정책 검증만 풀림
edit_types '. - ["AWS_ROUTE_53_RESOLVED_DOMAIN"]'   # 이름 조건까지 풀림
```

**검증 설정을 정책에서 아예 지우려면 규칙부터 되돌리세요.** 설정이 없으면 이름 조건을 쓰는 규칙이 꺼지고, 허용한 연결까지 기본 동작에 걸려 막힐 수 있습니다.

### 막힌 연결 찾기

어디서 막았느냐에 따라 남는 로그가 다릅니다.

| 막은 곳 | alert 로그 | flow 로그의 `route53_resolved_ip` |
|---|---|---|
| 정책 검증(SYN) | **없음** | `false` |
| 이름별 규칙(ClientHello) | 있음 | `true` 또는 `false` |

alert 로그만 모으면 정책 검증이 막은 연결은 보이지 않습니다. flow 로그도 바로 나오지 않았습니다. 막은 지 10분 넘게 비어 있다가 나타났습니다. 빠른 경보는 CloudWatch 지표 `DnsUnresolvedFlows`에 거세요.

DNS 쪽도 함께 닫아야 합니다. `8.8.8.8` 같은 외부 DNS와 DoH로 나가는 길을 막고, [13편의 허락 목록](/dns-exfiltration-firewall/#lists)으로 조회할 수 있는 이름을 줄이면 기록에 들어가는 IP도 줄어듭니다. DNS의 목록에는 CNAME이 가리키는 이름까지 필요하고, 이 글의 규칙에는 묻는 이름만 필요하다는 점이 다릅니다.

<div class="callout"><strong>확인 문제 3</strong>정책 검증을 아직 ALERT로 두고 3단계의 규칙만 넣었습니다. 위조한 TLS 연결은 막힐까요?
<details><summary>답 보기</summary>막힙니다. ALERT는 정책 검증에만 해당합니다. 이름 조건을 넣은 규칙은 맞지 않는 연결을 통과시키지 않고, 기본 동작이 버립니다. 그래서 3단계 전에 로그의 <code>false</code>를 정리해야 합니다.</details></div>

<h2 id="coupang">8. 쿠팡의 구성과 승인 흐름</h2>

이 글의 출발점은 re:Invent 2026의 [SEC364 발표](https://youtu.be/N22qT-aULaE)입니다. AWS와 쿠팡이 함께 공급망 공격을 다룹니다. 패키지의 출처를 승인하는 데서 그치지 말고, 감염된 코드가 바깥에 거는 연결(콜백)도 막자는 내용입니다.

> So approve the source and block the callback.
>
> 출처를 승인하고, 콜백을 막으세요.

쿠팡이 설명한 흐름은 이렇습니다.

1. **길을 하나로**: 여러 계정의 워크로드 VPC에서 나가는 연결을 Transit Gateway로 모아 전용 검사 VPC의 Network Firewall을 지나게 합니다
2. **기본은 거부**: Suricata 규칙과 도메인 목록으로 허용한 이름만 통과시킵니다. ClientHello의 SNI를 암호를 풀지 않고 봅니다
3. **통과도 기록**: `pass` 규칙만 쓰면 로그가 남지 않으니 `alert`를 함께 적으라고 권했습니다. 이 글의 실험 규칙도 그렇게 써서 통과한 연결을 확인했습니다
4. **승인은 빠르게**: 허용 요청을 티켓 → AI 사전 점검 → PR → CI/CD 검사 → 코드형 인프라 적용 → 방화벽 반영으로 자동화해, 며칠 걸리던 일을 몇 시간으로 줄였다고 말했습니다

Resolved IP Validation은 AWS 발표자가 소개했습니다. IP가 조회됐는지 보고, 그다음 SNI와 맞는지 보며, "두 조건이 모두 참일 때만" 허용한다고 설명했습니다.

> If both conditions are true, only then the connection is allowed.

이번 측정에서 **그 두 조건을 모두 얻으려면 정책 설정과 규칙을 둘 다 바꿔야 했습니다.** 쿠팡 발표자도 가장 눈에 띄는 새 기능 셋 중 첫째로 이 기능을 꼽았습니다. 웹이 아닌 트래픽을 도메인으로 통제하기 어렵다는 이유였습니다. 이미 쓰고 있다고 말하지는 않았고, 이 글도 쿠팡의 구성을 재현한 실험이 아닙니다. Transit Gateway를 거치는 중앙 구성이라면 [방화벽을 Transit Gateway에 직접 붙여야](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-how-it-works.html) 가용 영역 정보가 전달된다고 문서는 적습니다. 직접 시험하지는 않았습니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 위조와 정상 연결의 결과(경우마다 10~30번), 켜기 전 조회 15개, 다른 리졸버 50번, 다른 가용 영역, CNAME, ECH(각 10번, 조회 상태를 바꿔 3회), 조회 직후 연결(S3 200번, 조회된 적 없는 IP 200개), 3시간 동안의 재연결, 7장의 명령, `SourceIPRanges`에 `/32`로 넣은 출발지와 뺀 출발지의 차이 |
| 로그와 대조 | 대조한 연결 7,926건 중 7,886건을 방화벽 로그에서 찾았고 판정이 모두 맞았습니다. 나머지 40건은 ECH 도구가 출발 포트를 남기지 않아 대조하지 못했습니다 |
| 문서로만 확인한 것 | 조회 기록을 여러 VPC가 함께 쓴다는 것, Transit Gateway 연결 방식, 24시간 관찰, 지원하지 않는 가용 영역의 동작, 기록이 만료된 뒤의 동작, `BypassDestinationValidationIPRanges`가 실제 연결에 미치는 효과(설정이 저장되는 것만 확인), `SourceIPRanges`를 빈 목록이나 `/32`보다 넓은 대역으로 적었을 때의 동작 |
| 추정한 것 | flow 로그가 늦은 까닭(연결의 유휴 시간과 전달 지연), 설정을 바꾼 직후 어긋난 까닭(여러 장비에 차례로 반영), 비용 |
| 확인하지 못한 것 | 조회 기록이 사라지는 때와 `CONTINUE`가 아닌 설정, 엔진이 다시 시작될 때의 기존 연결, DoH, 운영 트래픽의 오탐 비율, 중앙 집중 구성, IPv6와 QUIC, Next Generation 정책, 다른 리전, 실제 악성 코드 |

2026년 12월 27일 서울 리전에서 쟀습니다. AWS CLI 2.44.8, 시험 서버는 Amazon Linux 2023(arm64), Python 3.9.25, OpenSSL 3.5.8, ECH 도구는 Go 1.25.0입니다. **5장의 비율을 운영 환경의 오탐률로 읽지 마세요.** 문제가 생길 조건을 골라 만든 결과입니다. VPC를 다른 데모와 함께 쓰므로 그쪽의 조회가 섞였을 수 있습니다. 위조에 쓴 IP는 먼저 로그에서 `false`인 것을 확인하고 시작했습니다.

같은 IP의 다른 이름은 처음에 `badssl.com`으로 쟀지만, 대조군에서도 응답이 끊겨 `example.com`으로 다시 쟀습니다. 막지 못하는 경우는 방어하는 쪽이 알아야 할 범위까지만 적었습니다.

이 기능은 정식 출시됐고 [추가 요금이 없습니다](https://aws.amazon.com/about-aws/whats-new/2026/10/network-firewall-route-53-ip-validation/). 방화벽 자체는 서울에서 엔드포인트 하나에 시간당 0.395달러, 처리한 데이터 1GB에 0.065달러입니다([요금표](https://aws.amazon.com/network-firewall/pricing/), 2026년 12월 27일 확인). 이 실험은 방화벽을 약 3시간 30분 켰고, NAT 게이트웨이와 서버까지 더해 약 2달러로 추정합니다. 청구서로 확인하지는 않았습니다. 끝난 뒤 만든 자원을 지우고, 없어진 것과 VPC의 기존 설정이 그대로인 것을 [확인했습니다](/assets/data/sni-spoofing-egress/measured/teardown.txt).

<h2 id="refs">10. 참고 자료</h2>

- Resolved IP Validation: [출시 공지](https://aws.amazon.com/about-aws/whats-new/2026/10/network-firewall-route-53-ip-validation/) · [AWS 보안 블로그](https://aws.amazon.com/blogs/security/introducing-route-53-resolved-ip-validation-for-aws-network-firewall/) · [동작 방식](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-how-it-works.html) · [정책 설정](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-policy-setting.html) · [규칙](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-rules.html) · [문제 해결](https://docs.aws.amazon.com/network-firewall/latest/developerguide/route53-resolved-ip-validation-troubleshooting.html)
- Network Firewall: [도메인 목록](https://docs.aws.amazon.com/network-firewall/latest/developerguide/stateful-rule-groups-domain-names.html) · [규칙 평가 순서](https://docs.aws.amazon.com/network-firewall/latest/developerguide/suricata-rule-evaluation-order.html) · [NAT 게이트웨이와 함께 쓰는 라우팅](https://repost.aws/knowledge-center/network-firewall-set-up-with-nat-gateway)
- 표준: [SNI, RFC 6066](https://www.rfc-editor.org/rfc/rfc6066#section-3)
- 발표: [re:Invent 2026 SEC364](https://youtu.be/N22qT-aULaE)
- 13편: [DNS 조회로 새는 데이터의 탐지와 차단](/dns-exfiltration-firewall/)
- 이 글의 [스크립트와 원자료](/assets/data/sni-spoofing-egress/README.md)
