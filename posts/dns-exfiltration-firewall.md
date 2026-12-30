---
title: "DNS 조회로 새는 데이터의 탐지와 차단"
date: 2026-12-26
updated: 2026-12-27
order: 13
description: "인터넷을 막은 서버에서도 DNS 조회는 나갑니다. 가짜 데이터를 실은 조회와 정상 조회를 섞어 Route 53 Resolver DNS Firewall의 도메인 목록과 Advanced 탐지가 무엇을 잡고 무엇을 놓치는지 서울 리전에서 쟀습니다."
tags: security, aws, route53, dns, reinvent
---

# DNS 조회로 새는 데이터의 탐지와 차단

<p class="lead">서버의 인터넷 접속을 모두 막았습니다. 웹 사이트도 열리지 않습니다. 그런데 <code>example.com</code>의 주소를 물으면 <strong>답이 옵니다.</strong> 이름을 물어보는 DNS 조회는 여전히 되기 때문입니다. 그렇다면 물어보는 이름 자체에 비밀을 잘라 넣으면 어떻게 될까요? 정답을 아는 조회를 섞어 보내, Route 53 Resolver DNS Firewall이 무엇을 잡고 무엇을 놓치는지 쟀습니다. 숫자는 2026년 12월 26일 서울 리전의 결과입니다.</p>

<div class="callout warn"><strong>먼저 결론: 모양을 보는 탐지는 허락 목록을 대신하지 못합니다</strong>DNS Firewall Advanced의 터널링 탐지는 가장 엄격한 HIGH에서 정상 이름을 하나도 의심하지 않았지만, 데이터를 실은 모양의 조회는 <strong>30%만</strong> 잡았습니다. 가장 넓게 보는 LOW도 61%였습니다. 반면 <strong>허락한 도메인만 통과시키는 목록</strong>은 시험용 도메인 안에서, 처음 보는 이름으로 나가는 조회를 전부 막았습니다. 목록으로 막고, 탐지로 살피고, 조회 기록에서 다시 찾으세요. 바로 적용하려면 <a href="#layers">네 겹으로 막기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [인터넷을 막은 서버에 남은 길](#path)
2. [이름 속에 숨은 데이터](#name)
3. [실험: 정답을 아는 조회](#setup)
4. [도메인 목록으로 막기](#lists)
5. [모양으로 찾아내기](#detect)
6. [규칙의 순서](#order)
7. [네 겹으로 막기](#layers)
8. [측정 범위와 비용](#scope)
9. [참고 자료](#refs)

</nav>

<h2 id="path">1. 인터넷을 막은 서버에 남은 길</h2>

공인 IP가 없고, 나가는 규칙은 VPC 안의 443번 포트만 허락한 서버입니다. 여기서 네 가지를 해 봤습니다. 필요한 줄만 옮겼습니다. `my-domain.example`은 제가 소유한 도메인을 바꿔 적은 이름입니다.

```text
$ curl -sS -m 5 https://example.com
curl: (28) Connection timed out after 5001 milliseconds
$ dig +short example.com
104.20.23.154
172.66.147.243
$ dig @1.1.1.1 example.com +time=3 +tries=1
;; communications error to 1.1.1.1#53: timed out
$ dig made-up-just-now-13858.lab.my-domain.example
;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 11925
my-domain.example. 900 IN SOA ns-0.awsdns-00.com. awsdns-hostmaster.amazon.com. 1 7200 900 1209600 86400
```

웹 접속도, 다른 DNS 서버(`1.1.1.1`)도 막혔습니다. 그런데 VPC의 기본 DNS(Route 53 VPC Resolver, 이하 Resolver)는 답합니다. 보안 그룹에 구멍이 있어서가 아닙니다. AWS 문서는 이 DNS 서버로 오가는 트래픽을 [보안 그룹이나 네트워크 ACL로 막을 수 없다](https://docs.aws.amazon.com/vpc/latest/userguide/AmazonDNS-concepts.html)고 적습니다.

<figure class="diagram" id="fig-path">
  <a href="/assets/dnsexfil-path.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/dnsexfil-path-mobile.svg" width="360" height="582">
    <img class="dnsexfil-figure" src="/assets/dnsexfil-path.svg" width="960" height="486" loading="lazy" alt="인터넷을 막은 서버에서 웹 접속(443), 다른 DNS 서버(53), HTTPS로 감싼 DNS(443)는 보안 그룹에서 막힌다. VPC 기본 DNS로 가는 조회는 보안 그룹을 거치지 않고 Route 53 VPC Resolver로 가며, Resolver가 도메인 주인의 DNS 서버에 이름 전체를 전달한다.">
  </picture></a>
  <figcaption>같은 이름을 네 가지 길로 물은 결과입니다. HTTPS로 감싼 DNS의 결과는 7장의 표에 있습니다. <a href="/assets/dnsexfil-path.svg">데스크톱 그림 확대</a> · <a href="/assets/dnsexfil-path-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

마지막 조회의 `NXDOMAIN`은 "그런 이름은 없다"는 답입니다. 방금 지어낸 이름이니 당연합니다. 중요한 것은 **누가 그렇게 답했느냐**입니다. `SOA` 줄은 이 도메인을 관리하는 서버의 정보입니다. 지어낸 이름이 VPC를 나가 **도메인 주인의 DNS 서버까지 갔다 온 것**입니다.

<h2 id="name">2. 이름 속에 숨은 데이터</h2>

이름의 앞부분은 묻는 사람이 마음대로 씁니다. 그 자리에 `www` 대신 비밀을 잘라 넣으면, 도메인 주인은 조회 기록만 봐도 조각을 받습니다. **웹 접속도, 파일 전송도 필요 없습니다.** 이런 방식을 DNS 터널링이라고 부릅니다.

<figure class="diagram" id="fig-name">
  <a href="/assets/dnsexfil-name.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/dnsexfil-name-mobile.svg" width="360" height="508">
    <img class="dnsexfil-figure" src="/assets/dnsexfil-name.svg" width="960" height="476" loading="lazy" alt="평소의 조회는 www.example.com이 어디인지 묻는다. 데이터를 실은 조회는 앞부분에 잘게 자른 조각을 넣는다. 도메인 주인의 DNS 서버는 답을 주지 않아도 물어본 이름을 통째로 받는다. 이름은 점과 점 사이 63자, 전체 253자까지다.">
  </picture></a>
  <figcaption>도메인 주인은 답을 줄 필요도 없습니다. 물어본 이름이 곧 데이터입니다. <a href="/assets/dnsexfil-name.svg">데스크톱 그림 확대</a> · <a href="/assets/dnsexfil-name-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| | 조회 기록에 남는 이름 |
|---|---|
| 평소 | `www.example.com` |
| 데이터를 실음 | `k3v9…(무작위처럼 보이는 글자)….example.com` |

<div class="callout"><strong>확인 문제 1</strong>서버의 보안 그룹에서 나가는 규칙을 전부 지웠습니다. DNS로 데이터가 나가는 길도 닫혔을까요?
<details><summary>답 보기</summary>아닙니다. VPC 기본 DNS로 가는 조회는 보안 그룹이 거르지 않습니다. 이 길은 DNS Firewall로 막아야 합니다.</details></div>

<h2 id="setup">3. 실험: 정답을 아는 조회</h2>

위의 막힌 서버에서 조회를 보내고, Resolver의 조회 기록으로 판정했습니다. 진짜 비밀은 쓰지 않았습니다. 이름에 넣은 것은 **그 자리에서 만든 무작위 글자**이고, 조각을 다시 합치는 쪽은 만들지 않았습니다.

| 정답 | 보낸 조회 |
|---|---|
| 의심해야 함 | 제가 소유한 도메인 아래에 무작위 글자를 실은 이름. 길이, 속도, 레코드 종류(주소, 메일 서버처럼 묻는 항목)를 바꾼 여러 조건 |
| 의심해야 함 | 악성코드가 매일 만들어 쓰는 접속 주소(DGA)처럼 생긴 `무작위글자.test`, `단어단어단어.test` |
| 정상 | 유명 사이트, CDN(콘텐츠를 가까운 곳에서 내려 주는 서버), S3와 AWS API의 실제 이름 413개 |
| 정상 모양 | 로드 밸런서와 DB의 내부 이름, 메일 서명과 인증서 확인용 이름처럼 길고 무작위로 보이는 이름 |

`.test`는 누구도 등록할 수 없는 [시험용 도메인](https://www.rfc-editor.org/rfc/rfc6761)입니다. 정답표와 판정 기준은 [본 측정 전에 고정했습니다](/assets/data/dns-exfil-firewall/plan.md). **어떤 조건이 탐지를 빠져나갔는지는 싣지 않습니다.** 그대로 우회 방법이 되기 때문입니다. 이 글에는 종류별 비율만 있습니다.

규칙이 없을 때부터 확인했습니다. 데이터를 실은 모양의 조회 360개가 **하나도 막히지 않았고 경고도 없었습니다.**

<h2 id="lists">4. 도메인 목록으로 막기</h2>

DNS Firewall은 VPC에서 나가는 조회의 이름을 보고 통과, 경고, 차단을 정합니다. 규칙을 묶은 것이 **규칙 그룹**이고, VPC에 붙여야 동작합니다. 목록을 쓰는 방법은 둘입니다.

- **금지 목록**: 나쁜 도메인을 적고 나머지는 통과
- **허락 목록**: 쓰는 도메인을 적고 나머지는 차단

여러 서비스가 함께 쓰는 VPC라서, 차단은 시험용 도메인의 하위 이름에만 걸었습니다. 이 도메인은 VPC 안에서만 답하는 주소록인 private hosted zone에 두었습니다.

<figure class="diagram" id="fig-lists">
  <a href="/assets/dnsexfil-lists.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/dnsexfil-lists-mobile.svg" width="360" height="570">
    <img class="dnsexfil-figure" src="/assets/dnsexfil-lists.svg" width="960" height="472" loading="lazy" alt="데이터를 실은 모양의 조회를 세 도메인으로 보낸 결과. 금지한 도메인: 규칙 없음은 통과, 금지 목록 막음(90/90), 허락 목록 막음(90/90). 처음 보는 도메인: 규칙 없음은 통과, 금지 목록 통과(막음 0/90), 허락 목록 막음(90/90). 허락한 도메인: 규칙 없음은 통과, 금지 목록 통과(막음 0/90), 허락 목록 통과(막음 0/90).">
  </picture></a>
  <figcaption>3회 모두 같았습니다. 규칙 없음은 시험용 도메인의 조회 60개로 확인했습니다. <a href="/assets/dnsexfil-lists.svg">데스크톱 그림 확대</a> · <a href="/assets/dnsexfil-lists-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

금지 목록은 **적어 둔 것만** 막습니다. 공격자가 오늘 산 도메인은 목록에 없습니다. 허락 목록은 처음 보는 도메인을 전부 막았습니다. 하지만 **허락한 도메인 아래로 나가는 조회는 그대로 통과했습니다.** 그래서 넓은 허락은 위험합니다. 하위 이름을 다른 사람에게 떼어 주는 도메인이라면 더 그렇습니다.

```text
넓음:  *.partner.example      # 하위 이름의 조회를 누가 받는지 모름
좁음:  api.partner.example    # 실제로 쓰는 이름만
```

허락 목록을 만들 때는 세 가지를 더 확인하세요. 목록 규칙은 private hosted zone의 이름에도 적용되므로, **내부 이름과 서버가 쓰는 AWS 주소**(SSM, STS, S3 등)도 넣어야 합니다. DNS Firewall은 기본으로 CNAME(다른 이름을 가리키는 별명)을 따라간 이름까지 검사하므로 [그 이름들도 목록에 있어야](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-rule-settings.html) 합니다. 어떤 도메인을 쓰는지 모르면, VPC의 조회를 모아 목록 후보를 만들어 주는 [자동 허용 목록(Automated Allowlists)](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/firewall-advanced-automated-allowlists.html)이 [2026년 11월](https://aws.amazon.com/about-aws/whats-new/2026/11/route-53-dns-firewall-auto-allowlists/)에 나왔습니다. 요금은 Advanced 규칙과 같습니다. 다른 팀의 조회까지 모으게 되어 이 실험에서는 켜지 않았습니다.

<h2 id="detect">5. 모양으로 찾아내기</h2>

DNS Firewall Advanced는 목록 없이 **이름의 모양과 조회 방식**으로 의심합니다. 규칙마다 신뢰도를 고릅니다. HIGH는 확실한 것만, LOW는 넓게 잡습니다. 여기서는 모두 막지 않고 경고(ALERT)만 했습니다.

<figure class="diagram" id="fig-detect">
  <a href="/assets/dnsexfil-detect.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/dnsexfil-detect-mobile.svg" width="360" height="864">
    <img class="dnsexfil-figure" src="/assets/dnsexfil-detect.svg" width="960" height="644" loading="lazy" alt="숨긴 데이터 모양(여러 조건을 섞음): 평가 1080개, LOW 61%, MEDIUM 39%, HIGH 30%. 같은 모양, private zone(VPC 안에서 답함): 평가 180개, LOW 0%, MEDIUM 0%, HIGH 0%. 무작위 도메인(.test)(DGA 규칙): 평가 120개, LOW 93%, MEDIUM 91%, HIGH 87%. 실제 서비스 이름(웹, CDN, AWS): 평가 380개, LOW 0.3%, MEDIUM 0.3%, HIGH 0%. 정상 모양의 이름(길고 무작위로 보임): 평가 300개, LOW 40%, MEDIUM 4.7%, HIGH 0%.">
  </picture></a>
  <figcaption>3회를 합친 비율입니다. 제가 고른 조건의 비율이며 실제 공격의 탐지율이 아닙니다. 정상 이름의 막대는 터널링 규칙의 결과입니다. <a href="/assets/dnsexfil-detect.svg">데스크톱 그림 확대</a> · <a href="/assets/dnsexfil-detect-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### HIGH는 조용하고, LOW는 시끄럽다

HIGH는 정상 이름 680개를 한 번도 의심하지 않았습니다. 대신 데이터를 실은 조회의 70%를 지나쳤습니다. LOW는 61%를 잡았지만, 길고 무작위로 보이는 정상 모양의 이름도 **40%**를 의심했습니다. 둘 다 사람이 읽을 수 없는 글자라서 구분하기 어려운 것으로 추정합니다. 실제 서비스 이름 중에서 의심받은 것은 380개 중 1개, CDN 이름이었습니다.

LOW로도 놓친 것이 39%입니다. 고르게 놓친 것도 아닙니다. 시험한 조건의 3분의 1은 **어느 단계에서도 한 번도 걸리지 않았습니다**(공개하지 않은 조건별 기록에서 센 값). "경고가 없으니 새는 것이 없다"고 말할 수 없습니다.

### 같은 모양인데 0%였던 경우

모양이 같은 조회를 VPC 안의 private hosted zone이 답하게 했더니 180개 중 하나도 걸리지 않았습니다. 이 이름은 VPC 밖으로 나가지 않으니 유출은 아닙니다. 두 경우는 다른 조건도 달라서 **원인은 가리지 못했습니다.** 하지만 **탐지가 켜졌는지 private zone으로 시험하면 "고장"으로 오해합니다.** 저도 처음에 그랬습니다. 도메인 목록 규칙은 private zone의 이름에도 적용됐습니다. 이 차이를 설명한 공식 문서는 찾지 못했습니다.

### DGA는 다른 것을 본다

DGA 규칙은 `무작위글자.test`를 LOW에서 93% 잡았습니다. 같은 무작위 글자를 제 도메인 **아래에** 붙이면 120개 중 0개였습니다. 하위 이름이 아니라 등록하는 도메인 부분을 보는 것으로 **추정**합니다. 터널링과 DGA 규칙은 서로를 대신하지 못하니 따로 켜야 합니다. 단어를 이은 이름은 사전 단어 DGA 규칙이 120개 중 하나도 잡지 않았는데, 잡히는 예를 하나도 만들지 못해 규칙의 성능은 **판단하지 않습니다.**

### 경고 하나 읽기

조회 기록에는 이렇게 남습니다. 실제 기록에서 고른 필드이고, 이름과 ID는 줄였습니다.

```json
{
  "query_name": "3f7k…qz2m.t1.lab.my-domain.example.",
  "query_type": "A",
  "rcode": "NXDOMAIN",
  "srcids": { "instance": "i-…" },
  "firewall_rule_action": "ALERT",
  "firewall_rule_group_id": "rslvr-frg-…",
  "firewall_protection": "DNS_TUNNELING"
}
```

**신뢰도 단계는 적히지 않습니다.** 단계별로 세고 싶으면 규칙 그룹을 나누고 그룹 ID로 구분해야 합니다. 저도 그렇게 쟀습니다. 대신 Advanced 요금이 그룹마다 붙습니다.

<div class="callout"><strong>확인 문제 2</strong>터널링 LOW 규칙을 일주일 켰는데 경고가 0건입니다. DNS로 새는 데이터가 없다고 보고해도 될까요?
<details><summary>답 보기</summary>안 됩니다. LOW도 시험한 조회의 39%를 놓쳤습니다. 먼저 내가 소유한 공개 도메인으로 시험 조회를 보내 경고가 뜨는지 보고, 조회 기록에서도 따로 찾아야 합니다.</details></div>

<h2 id="order">6. 규칙의 순서</h2>

DNS Firewall은 숫자가 작은 규칙부터 보고, **처음 일치한 규칙에서 멈춥니다.** ALERT도 마찬가지입니다. "경고하고 계속 검사"가 아니라 **"경고하고 통과"**입니다([문서](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-rule-actions.html)). 같은 규칙 두 개를 순서만 바꿔 보냈습니다.

<figure class="diagram" id="fig-order">
  <a href="/assets/dnsexfil-order.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/dnsexfil-order-mobile.svg" width="360" height="668">
    <img class="dnsexfil-figure" src="/assets/dnsexfil-order.svg" width="960" height="402" loading="lazy" alt="경고 규칙이 앞이면 조회는 경고만 남기고 통과해 뒤의 차단 규칙에 닿지 않는다(막음 0/90). 차단 규칙이 앞이면 막힌다(막음 90/90).">
  </picture></a>
  <figcaption>3회 합계입니다. 시험용 도메인 전체에 경고를, 그 안의 금지한 이름에 차단을 걸었습니다. <a href="/assets/dnsexfil-order.svg">데스크톱 그림 확대</a> · <a href="/assets/dnsexfil-order-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

경고를 하나 더했을 뿐인데 차단이 풀린 셈입니다. 규칙 그룹 사이에도 같은 순서가 적용됩니다. 이미 차단 규칙이 있는 VPC에 시험용 경고를 붙일 때는 **반드시 뒤 번호로** 붙이세요. 허락 목록과 탐지를 함께 쓸 때의 순서는 이렇습니다.

```text
10  BLOCK  터널링 탐지, HIGH       # 허락한 도메인 아래의 유출 모양도 여기서 봄
20  ALLOW  허락한 도메인
30  BLOCK  *                      # 나머지 전부
```

여기에 `ALERT 터널링 LOW`를 30번보다 앞에 넣으면, 걸린 조회는 30번에 닿지 않고 나갑니다. 이 세 줄은 문서의 동작을 바탕으로 한 제안입니다. 함께 쓰는 VPC에서 `*`를 막을 수 없어 통째로 시험하지는 않았습니다.

<div class="callout"><strong>확인 문제 3</strong>허락 목록으로 잘 막고 있던 VPC에 "일단 지켜보자"며 터널링 LOW를 ALERT로 맨 앞에 넣었습니다. 무엇이 달라질까요?
<details><summary>답 보기</summary>전에는 <code>*</code> 차단에 걸리던 터널링 모양의 조회가 경고만 남기고 통과합니다. 보안을 더하려다 구멍을 냈습니다.</details></div>

<h2 id="layers">7. 네 겹으로 막기</h2>

<figure class="diagram" id="fig-layers">
  <a href="/assets/dnsexfil-layers.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/dnsexfil-layers-mobile.svg" width="360" height="582">
    <img class="dnsexfil-figure" src="/assets/dnsexfil-layers.svg" width="960" height="476" loading="lazy" alt="1. 다른 길 막기(보안 그룹): 53번과 DoH 서버로 나가는 길을 닫음. 조회가 모두 한곳을 지나게 함. 2. 허락 목록(DNS Firewall): 업무에 쓰는 도메인만 통과. 처음 보는 도메인을 막음. 3. 모양 탐지(DNS Firewall Advanced): ALERT로 오탐을 본 뒤 HIGH부터 BLOCK. 허락한 도메인 아래의 유출도 살핌. 4. 기록에서 찾기(Resolver 조회 기록): 한 도메인에 다른 이름을 몇 개 물었나. 탐지가 놓친 것을 사람이 확인.">
  </picture></a>
  <figcaption>1번이 빠지면 나머지 세 겹은 그 조회를 보지 못합니다. <a href="/assets/dnsexfil-layers.svg">데스크톱 그림 확대</a> · <a href="/assets/dnsexfil-layers-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### 1겹. 다른 길을 닫는다

DNS Firewall은 VPC 기본 DNS로 온 조회만 봅니다. 서버가 다른 DNS 서버에 직접 묻거나 HTTPS로 감싼 DNS(DoH)를 쓰면 보지 못합니다. 나가는 규칙이 다른 두 서버에서 같은 이름을 물었습니다.

| 길 | 나가는 규칙이 기본값(전부 허용) | VPC 안 443만 허용 |
|---|---|---|
| VPC 기본 DNS | 됨 | 됨 |
| 웹 접속, 443번 | **됨** | 막힘 |
| `1.1.1.1`에 직접, UDP와 TCP 53번 | **됨** | 막힘 |
| `dns.google`의 DoH, 443번 | **됨** | 막힘 |

53번은 보안 그룹에서 허락하지 않으면 끝입니다. VPC 기본 DNS는 그래도 됩니다. DoH는 웹과 같은 443번이라 포트로는 구분되지 않습니다. 나가는 443번을 목적지로 좁히거나 Network Firewall로 걸러야 합니다.

### 2겹과 3겹. 목록과 탐지를 붙인다

허락 목록은 [도메인 목록 만들기](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-user-managed-domain-lists.html) 문서의 순서로 만들고, 여기서는 탐지 규칙을 붙입니다.

지금 붙어 있는 규칙부터 확인합니다. 우리 규칙은 그 뒤 번호로 붙입니다. Route 53 Profile을 쓴다면 Profile에 든 규칙 그룹의 번호도 따로 확인하세요.

```bash
VPC_ID=<내 VPC ID>
aws route53resolver list-firewall-rule-group-associations --vpc-id "$VPC_ID" \
  --query 'FirewallRuleGroupAssociations[].[Name,Priority,Status]' --output table
```

**경고를 받을 곳부터 준비하세요.** 규칙만 붙이면 경고가 떠도 볼 곳이 없습니다. VPC의 [Resolver 조회 기록](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-query-logs.html)을 켜거나, 경고를 받을 [EventBridge](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-firewall-eventbridge-integration.html) 규칙을 먼저 만드세요.

경고만 하는 터널링 규칙입니다. **붙어 있는 동안 시간당 0.16달러가 나갑니다.** 기존 규칙이 있다면 `9000`이 그 번호들보다 큰지 보세요.

```bash
G=$(aws route53resolver create-firewall-rule-group --name dns-tunnel-alert \
  --query FirewallRuleGroup.Id --output text)
aws route53resolver create-firewall-rule --firewall-rule-group-id "$G" \
  --name tunnel-low --priority 10 --action ALERT \
  --dns-threat-protection DNS_TUNNELING --confidence-threshold LOW
aws route53resolver associate-firewall-rule-group --firewall-rule-group-id "$G" \
  --vpc-id "$VPC_ID" --priority 9000 --name dns-tunnel-alert
```

그만 쓸 때는 먼저 이름으로 ID를 찾습니다. **세 줄에 ID가 하나씩** 나와야 합니다. 비어 있거나 `None`이거나 둘 이상이면 멈추고 콘솔에서 확인하세요. 이 명령들은 VPC에 붙이지 않은 규칙 그룹으로 확인했습니다.

```bash
G=$(aws route53resolver list-firewall-rule-groups --output text \
  --query "FirewallRuleGroups[?Name=='dns-tunnel-alert'].Id")
A=$(aws route53resolver list-firewall-rule-group-associations --output text \
  --firewall-rule-group-id "$G" --query 'FirewallRuleGroupAssociations[].Id')
T=$(aws route53resolver list-firewall-rules --output text \
  --firewall-rule-group-id "$G" --query 'FirewallRules[0].FirewallThreatProtectionId')
printf '%s\n' "$G" "$A" "$T"
```

떼고 지웁니다. 마지막 줄이 `0`이면 끝입니다. 조회에 실패하면 지우지 않고 멈춥니다. 로그인을 확인한 뒤 `while`부터 다시 실행하세요.

```bash
aws route53resolver disassociate-firewall-rule-group --firewall-rule-group-association-id "$A"
while N=$(aws route53resolver list-firewall-rule-group-associations --output text \
  --firewall-rule-group-id "$G" --query 'length(FirewallRuleGroupAssociations)'); do
  [ "$N" = 0 ] && break; sleep 5
done
[ "$N" = 0 ] && aws route53resolver delete-firewall-rule --firewall-rule-group-id "$G" \
  --firewall-threat-protection-id "$T" &&
aws route53resolver delete-firewall-rule-group --firewall-rule-group-id "$G"
aws route53resolver list-firewall-rule-groups --output text \
  --query "length(FirewallRuleGroups[?Name=='dns-tunnel-alert'])"
```

이 실험에서는 조회 기록을 썼고 EventBridge는 쓰지 않았습니다. 경고 없이 지나간 조회까지 보려면 조회 기록이 필요합니다. 내 정상 이름이 얼마나 걸리는지(오탐) 본 뒤 HIGH부터 BLOCK으로 막으세요. HIGH 차단은 LOW 경고보다 **앞 번호**에 두어야 합니다. 뒤에 두면 경고만 뜨고 통과합니다. 허락 목록의 `*` 차단도 같은 방법으로 먼저 경고로 돌려 봅니다.

<div class="callout warn"><strong>뒤에 붙인 경고가 0건이면</strong><code>*</code> 차단이 이미 앞에 있으면 모든 조회가 거기서 끝나, 뒤에 붙인 경고는 <strong>하나도 뜨지 않습니다.</strong> 앞에서 허락(ALLOW)한 이름도 마찬가지입니다. 0건은 안전하다는 뜻이 아닙니다. LOW는 <code>*</code> 차단을 걸기 전에 지켜보고, 그 뒤에는 6장의 순서대로 HIGH 차단을 ALLOW보다 앞에 두세요.</div>

DNS Firewall이 응답하지 않으면 기본 설정은 조회를 **막습니다.** 서비스가 멈추는 것과 검사 없이 통과하는 것 중 무엇이 나은지 [VPC 설정](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-vpc-configuration.html)에서 정하세요.

### 4겹. 조회 기록에서 찾는다

탐지가 놓쳐도 조회 기록에는 남습니다. 데이터를 실으려면 **매번 다른 이름**을 물어야 합니다. 그래서 한 서버가 한 도메인에 서로 다른 이름을 몇 개 물었는지 셉니다. CloudWatch Logs Insights에서 실행합니다.

```text
filter ispresent(srcids.instance)
| parse query_name /(?<parent>[^.]+\.[^.]+)\.$/
| stats count_distinct(query_name) as names, count(*) as lookups by srcids.instance, parent
| sort names desc
| limit 20
```

실험용 규칙을 하나도 붙이지 않은 1분 동안의 실제 결과 중 위 다섯 줄입니다. 시험 서버만 걸러 서버 열은 뺐고, 제 도메인은 바꿔 적었습니다. 520개는 제가 보낸 시험 이름 전부입니다.

```text
names  lookups  parent
  520      520  my-domain.example
   14       14  edgekey.net
   13       15  amazonaws.com
   12       12  akamaiedge.net
    8        8  fastly.net
```

탐지가 놓친 조건까지 한 줄에 모여 맨 위에 올라왔습니다. 물론 제가 짧은 시간에 많이 물었기 때문입니다. 조회가 적으면 눈에 덜 띄고, `amazonaws.com`처럼 원래 이름이 많은 도메인도 위에 옵니다. **순위는 범인이 아니라 확인할 순서입니다.** `co.kr` 같은 도메인은 마지막 두 칸만으로 구분되지 않으니 정규식을 늘리세요.

이 시리즈의 근거가 된 re:Invent 2026의 쿠팡 발표([SEC364](https://youtu.be/N22qT-aULaE))는 공급망 공격을 다루며 "출처를 승인하고, 콜백을 막으라"(So approve the source and block the callback)고 말합니다. 콜백은 침입한 코드가 바깥의 공격자에게 거는 연결입니다. 발표의 중심은 Network Firewall입니다. 코드에 IP를 직접 적어 **DNS를 아예 거치지 않는 연결**은 이 글의 방법으로 보이지 않습니다. 그 길은 [SNI를 속인 나가는 연결의 차단과 오탐](/sni-spoofing-egress/)에서 다룹니다.

<h2 id="scope">8. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 규칙 없음(1회), 금지와 허락 목록, 터널링, DGA, 사전 단어 DGA, 규칙 순서(각 3회). 목록과 순서는 private hosted zone의 이름으로 쟀습니다. 터널링은 데이터를 실은 조회 1,080개와 정상 이름 680개. 막힌 서버와 열린 서버의 네 가지 길 |
| 단계의 누적 | 같은 이름 648개를 LOW 하나만 붙였을 때와 세 단계를 모두 붙였을 때의 판정이 **모두 같았습니다** |
| 문서로만 확인한 것 | 보안 그룹이 기본 DNS를 거르지 않는다는 원칙, 규칙 그룹 사이의 순서, 장애 때의 기본 동작, CNAME 검사, 자동 허용 목록, 요금 |
| 추정한 것 | LOW가 정상 모양의 이름을 의심한 까닭, DGA 규칙이 등록 도메인 부분을 본다는 것, 비용 |
| 확인하지 못한 것 | 실제 악성코드와 실제 악성 도메인, 등록된 도메인의 DGA, 답을 주고받는 터널, 붙은 상태에서 본문의 지우기 명령을 끝까지 이어 실행한 결과, 며칠 동안 이어지는 조회, 다른 리전, `*` 차단을 넣은 전체 구성 |

**비율을 실제 공격의 탐지율로 읽지 마세요.** 제가 고른 조건을 섞은 결과라, 조건이 바뀌면 달라집니다. 조건은 사전 확인의 결과를 보고 골랐습니다. 터널링의 3회는 약 4분 안에 이어서 보낸 것이라 시간대에 따른 차이는 모릅니다.

`.test`는 진짜 악성 도메인과 다르고 표본도 종류마다 120개뿐입니다. 정상 모양의 이름은 실제 이름의 틀만 흉내 내 제 도메인 아래에 만든 것입니다. 이 이름들과 데이터를 실은 조회를 같은 도메인 아래로 동시에 보냈으므로, 서로 **영향을 주었는지는 확인하지 못했습니다.** 제 도메인으로 보낸 조회는 모두 "없는 이름"이라는 답을 받았습니다. 정상 이름 중 캐시가 답해 기록에 없던 것은 비율에서 뺐습니다.

조건별 결과를 공개하지 않으므로 **독자가 이 비율을 그대로 재현할 수는 없습니다.** 조건 파일의 해시만 미리 적어 두었는데, 공개하기 전에 커밋을 다시 만들어 **공개된 커밋 시각만으로는 미리 적었다는 증명이 되지 않습니다.**

쓴 기능은 모두 정식 출시된 것입니다. 터널링과 DGA 탐지는 [2024년 11월](https://aws.amazon.com/about-aws/whats-new/2024/11/amazon-route-53-resolver-dns-firewall-advanced/), 사전 단어 DGA는 [2025년 11월](https://aws.amazon.com/about-aws/whats-new/2025/11/amazon-route-53-dns-firewall-protection-dictionary-dga-attacks/)에 모든 리전으로 나왔습니다. 탐지 방식은 AWS가 계속 바꾸므로 결과도 달라질 수 있습니다.

요금은 Advanced 규칙이 든 그룹을 VPC에 붙인 시간에 **시간당 0.16달러**(30일이면 115.20달러)입니다. 한 그룹에 Advanced 규칙을 여러 개 넣어도 같습니다. 목록 규칙은 조회 100만 건에 0.60달러, 직접 만든 목록은 도메인 하나에 월 0.0005달러입니다. 조회 기록을 CloudWatch Logs에 쌓으면 그 요금이 따로 붙습니다([요금표](https://aws.amazon.com/route53/pricing/), 2026년 12월 26일 확인).

이 실험은 붙인 시간만큼 나눠 청구된다고 보면 **2달러 미만**, 붙일 때마다 한 시간으로 올리면 6달러 안팎으로 추정합니다. 청구서로 확인하지는 않았습니다. 끝난 뒤 규칙 연결, 조회 기록, 시험용 zone, 서버를 지우고 [없어진 것을 확인했습니다](/assets/data/dns-exfil-firewall/measured/teardown.txt).

<h2 id="refs">9. 참고 자료</h2>

- DNS Firewall: [동작 방식](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-overview.html) · [규칙의 동작](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resolver-dns-firewall-rule-actions.html) · [Advanced 탐지와 오탐 줄이기](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/firewall-advanced-protections.html)
- AWS 블로그: [DNS 터널링과 DGA를 막는 방법](https://aws.amazon.com/blogs/security/protect-against-advanced-dns-threats-with-amazon-route-53-resolver-dns-firewall/) · [데이터 유출을 막는 나가는 길 통제](https://aws.amazon.com/blogs/security/prevent-data-exfiltration-aws-egress-controls-for-cloud-workloads/)
- DNS 이름의 길이: [RFC 1035](https://www.rfc-editor.org/rfc/rfc1035)
- 발표: [re:Invent 2026 SEC364](https://youtu.be/N22qT-aULaE)
- 이 글의 [스크립트와 종류별 집계](/assets/data/dns-exfil-firewall/README.md)
