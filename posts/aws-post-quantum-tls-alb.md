---
title: "AWS 양자내성 TLS 점검: 콘솔과 CDK의 ALB 기본 정책 차이"
date: 2026-12-22
description: "내 AWS 트래픽이 양자내성 키 교환을 쓰는지 패킷 캡처, ALB connection log, CloudTrail로 확인하고 켜는 방법을 정리했습니다. CLI로 만든 ALB와 기능 플래그가 없는 CDK 프로젝트의 ALB는 기본값이 2016년 정책이고, OpenSSL 3.5가 있어도 꺼져 있는 클라이언트가 있었습니다."
tags: security, elb, tls, post-quantum, reinvent
---

# AWS 양자내성 TLS 점검: 콘솔과 CDK의 ALB 기본 정책 차이

<p class="lead">누군가 오늘 내 HTTPS 트래픽을 통째로 저장해 두었다가, 10년 뒤 양자컴퓨터로 풀려고 할 수 있습니다. AWS는 이미 이 위험을 막는 키 교환을 대부분의 API 엔드포인트와 로드 밸런서에 넣었습니다. 그렇다면 <strong>지금 내 AWS 트래픽은 이 위험에서 벗어났을까요?</strong> 여러 클라이언트와 ALB 두 대를 서울 리전의 VPC 안에 두고 패킷, connection log, CloudTrail을 직접 열어 봤습니다. 측정은 2026년 12월 22일에 했습니다.</p>

<div class="callout warn"><strong>먼저 결론: 아직 아닐 수 있습니다. 세 곳을 확인하세요</strong>양자내성 TLS는 클라이언트와 서버가 <strong>둘 다</strong> 지원해야 켜지고, 한쪽이라도 모르면 오류 없이 기존 방식으로 연결됩니다. 이번 측정에서 걸린 곳은 셋이었습니다. <strong>첫째, ALB 기본값.</strong> CLI와, 새 기능 플래그가 없는 CDK 프로젝트에서 보안 정책을 적지 않고 만든 리스너는 <code>ELBSecurityPolicy-2016-08</code>이 됐고, 최신 클라이언트로 붙어도 TLS 1.2로 연결됐습니다. <strong>둘째, 클라이언트 설정.</strong> Amazon Linux 2023은 OpenSSL 3.5.8이 있어도 기본 상태에서 양자내성 키 교환을 제안하지 않았고, Go 1.25로 빌드한 프로그램도 <code>go.mod</code>에 <code>go 1.23</code>이라고 적혀 있으면 꺼졌습니다. <strong>셋째, ALB 뒤 구간.</strong> 앞 구간과 따로 협상하므로 타깃도 지원해야 합니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [왜 지금인가: 저장해 두고 나중에 풀기](#why)
2. [TLS 1.3 핸드셰이크에서 바뀌는 한 곳](#handshake)
3. [내 클라이언트는 제안하고 있을까](#client)
4. [AWS는 어디까지 받아 주나](#aws)
5. [ALB 기본값의 함정](#alb-default)
6. [ALB 뒤 구간](#backend)
7. [증명하기: 로그 세 가지](#proof)
8. [아직 고전 암호인 것](#classical)
9. [체크리스트](#checklist)
10. [측정 방법, 확인 범위, 비용](#method)
11. [참고 자료](#refs)

</nav>

이 글은 re:Invent 2026 시리즈 16편입니다. 출발점은 세션 [SEC204 「Post-quantum readiness at scale with AWS and DXC Technology」](https://youtu.be/AAWK9hHLnGo)입니다. 세션 소개문은 양자내성(post-quantum, PQ) 전환이 성공하려면 조직이 암호화 자산을 **발견하고, 소유자를 정하고, 계속 관리**할 수 있어야 한다고 말합니다. 저는 소개문까지만 확인했습니다. 그래서 아래의 TLS와 ALB 이야기는 세션 내용이 아니라 AWS 문서와 직접 잰 결과입니다.

글 전체를 한 장으로 먼저 보면 이렇습니다. 이 글에서 **고전**은 x25519나 secp256r1처럼 양자내성이 아닌 기존 키 교환과, RSA처럼 양자내성이 아닌 서명을 가리킵니다. 로그와 도구에 따라 `x25519`와 `X25519`로 다르게 적히지만 같은 방식입니다. 나머지 용어는 뒤에서 하나씩 설명합니다. 앞 구간, 뒤 구간, AWS API 호출은 서로 다른 TLS 연결이라 **갈림길도, 확인하는 곳도 따로**입니다.

<style>@media (min-width: 541px) and (max-width: 831px) { #flow img, #keyshare img, #paths img { max-width: 420px; margin-inline: auto; } }</style>

<figure class="diagram" id="flow">
  <a href="/assets/aws-pq-tls-flow.svg"><picture>
    <source media="(max-width: 831px)" srcset="../assets/aws-pq-tls-flow-mobile.svg" width="330" height="1370">
    <img src="/assets/aws-pq-tls-flow.svg" width="960" height="790" loading="lazy" alt="세 연결의 갈림길. 앞 구간은 클라이언트가 양자내성 그룹을 제안하고 리스너가 PQ 정책일 때만 X25519MLKEM768이고, 아니면 고전입니다. connection log 13번째 필드로 확인합니다. 뒤 구간은 이 ALB에 PQ 정책 리스너가 하나라도 있고 타깃이 양자내성 그룹을 지원할 때만 X25519MLKEM768이고, 아니면 고전입니다. 타깃 로그나 패킷으로 확인합니다. S3와 KMS API 호출은 클라이언트가 제안하면 X25519MLKEM768, 아니면 고전이고 CloudTrail의 keyExchange로 확인합니다.">
  </picture></a>
  <figcaption>연결마다 양자내성과 고전으로 갈리는 지점. 고전 쪽 값은 적어 둔 예시에서 잰 결과이고, 조건이 다르면 다른 고전 그룹이 나올 수 있습니다. <a href="/assets/aws-pq-tls-flow.svg">데스크톱 그림 확대</a> · <a href="/assets/aws-pq-tls-flow-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<h2 id="why">1. 왜 지금인가: 저장해 두고 나중에 풀기</h2>

지금의 TLS는 대부분 타원곡선 키 교환으로 세션 키를 만듭니다. 충분히 큰 양자컴퓨터가 나오면 이 키 교환을 풀 수 있습니다. 그런 컴퓨터는 아직 없습니다. 문제는 **공격자가 기다릴 수 있다**는 점입니다. 오늘 암호화된 트래픽을 저장해 두고, 나중에 푸는 방법이 생기면 그때 읽으면 됩니다. 이것을 harvest now, decrypt later라고 부릅니다.

**예시.** 오늘 오후에 병원이 환자의 유전자 검사 결과를 HTTPS로 보냈다고 해 보겠습니다. 이 정보는 15년 뒤에도 비밀이어야 합니다. 양자컴퓨터가 10년 뒤에 나온다면, 오늘 저장된 트래픽은 비밀이어야 할 기간이 끝나기 전에 풀립니다. 10년 뒤에 서버를 아무리 잘 고쳐도 이미 저장된 것은 되돌릴 수 없습니다. 반면 1분 뒤에 만료되는 일회용 코드라면 걱정할 이유가 훨씬 작습니다.

인터넷은 이미 움직이고 있습니다. Cloudflare는 2026년 12월 3일 글에서 자사로 들어오는 **브라우저 연결의 73%**가 양자내성 암호화를 쓴다고 밝혔고, 모든 제품과 내부 인프라를 양자내성으로 바꾸는 목표를 2029년에서 **2027년**으로 앞당겼습니다. 브라우저는 자동으로 업데이트되니 빨리 바뀝니다. 서버끼리 주고받는 API 호출, 배치 작업, 오래된 컨테이너 이미지는 누군가 챙겨야 바뀝니다. 이 글은 그쪽을 다룹니다.

<div class="callout"><strong>확인 문제 1</strong>양자컴퓨터가 나온 다음에 서버를 양자내성 TLS로 바꾸면, 그전에 오간 트래픽도 보호될까요?
<details><summary>정답 보기</summary>아닙니다. 이미 저장된 트래픽은 저장될 때의 키 교환으로 잠겨 있습니다. 그래서 오래 비밀이어야 하는 데이터일수록 키 교환부터 먼저 바꿉니다.</details></div>

<h2 id="handshake">2. TLS 1.3 핸드셰이크에서 바뀌는 한 곳</h2>

TLS 1.3에서 클라이언트는 첫 메시지 `ClientHello`에 “이런 키 교환 그룹을 쓸 수 있어요”라는 목록(`supported_groups`)과, 그중 몇 개에 대해 미리 만든 공개 키(`key_share`)를 함께 보냅니다. 서버는 하나를 골라 `ServerHello`로 자기 몫을 돌려줍니다. 양자내성 TLS가 바꾸는 곳이 바로 이 `key_share`입니다.

새 그룹의 이름은 **X25519MLKEM768**입니다. 이름 그대로 두 가지를 붙인 하이브리드입니다.

- **X25519**: 지금까지 쓰던 타원곡선 키 교환
- **ML-KEM-768**: NIST가 FIPS 203으로 표준화한 양자내성 키 캡슐화 방식

**예시.** Debian 13의 OpenSSL 3.5.10으로 ALB에 붙을 때 잡은 패킷입니다. tshark 출력에서 필요한 줄만 골랐습니다.

```text
== ClientHello
Extension: key_share (len=1258) X25519MLKEM768, x25519
    Key Share Entry: Group: X25519MLKEM768, Key Exchange length: 1216
    Key Share Entry: Group: x25519, Key Exchange length: 32
== ServerHello
Extension: key_share (len=1124) X25519MLKEM768
    Key Share Entry: Group: X25519MLKEM768, Key Exchange length: 1120
```

숫자를 더해 보면 하이브리드라는 것이 보입니다. ML-KEM에서 클라이언트는 공개 키를 보내고, 서버는 그 키로 비밀 값을 감싼 암호문을 돌려줍니다. ML-KEM-768 공개 키는 1184바이트, 암호문은 1088바이트이고 X25519는 양쪽 모두 32바이트입니다. 1184 + 32 = **1216**, 1088 + 32 = **1120**입니다. 서버가 새 그룹을 모를 때를 대비해 x25519 32바이트도 따로 보냈습니다.

<figure class="diagram" id="keyshare">
  <a href="/assets/aws-pq-tls-keyshare.svg"><picture>
    <source media="(max-width: 831px)" srcset="../assets/aws-pq-tls-keyshare-mobile.svg" width="330" height="494">
    <img src="/assets/aws-pq-tls-keyshare.svg" width="960" height="466" loading="lazy" alt="고전 클라이언트의 key_share는 x25519 32바이트뿐입니다. 양자내성 클라이언트는 ML-KEM-768 공개 키 1184바이트와 X25519 32바이트를 합친 1216바이트에 예비 x25519 32바이트를 더 보냅니다. ALB는 ML-KEM-768 암호문 1088바이트와 X25519 32바이트를 합친 1120바이트로 답합니다.">
  </picture></a>
  <figcaption>캡처한 key_share의 크기. <a href="/assets/aws-pq-tls-keyshare.svg">데스크톱 그림 확대</a> · <a href="/assets/aws-pq-tls-keyshare-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

비용은 크기입니다. 같은 명령의 `ClientHello`가 OpenSSL 3.0.22에서는 332바이트, 3.5.10에서는 1,568바이트였습니다. 한 번에 보낼 수 있는 패킷 크기(MTU)가 1,500바이트인 구간에서는 패킷 하나에 다 담기지 않습니다. AWS 문서도 오래된 프록시나 심층 패킷 검사 방화벽이 커진 메시지나 낯선 그룹을 막을 수 있으니 실제 네트워크 경로에서 시험해 보라고 안내합니다. 시간 차이는 작았습니다. 같은 VPC에서 ALB까지 TLS 핸드셰이크를 200번씩 번갈아 재니 중앙값이 X25519 4.82ms, X25519MLKEM768 5.05ms로 **약 0.2ms** 차이였습니다.

TLS 1.2에는 `key_share`를 이렇게 주고받는 구조가 없습니다. ALB, CloudFront, S3 문서는 모두 양자내성 키 교환을 **TLS 1.3 연결에서만** 지원한다고 적습니다. 이 조건이 5장에서 중요해집니다.

<div class="callout"><strong>확인 문제 2</strong>ML-KEM이 비교적 새 알고리즘이라 나중에 약점이 발견되면, X25519MLKEM768 연결은 지금의 X25519 연결보다 위험해질까요?
<details><summary>정답 보기</summary>하이브리드는 두 비밀을 함께 써서 세션 키를 만듭니다. ML-KEM이 깨져도 X25519가 남으므로, 적어도 지금의 X25519만큼은 안전하도록 설계됐습니다. 반대로 양자컴퓨터가 X25519를 풀면 ML-KEM이 버팁니다.</details></div>

<h2 id="client">3. 내 클라이언트는 제안하고 있을까</h2>

협상은 클라이언트가 먼저 제안해야 시작됩니다. 그래서 보안 정책이 `ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09`인 같은 리스너에 여러 클라이언트를 붙이고, `ClientHello`에 무엇이 담기는지와 실제로 무엇이 선택됐는지를 함께 봤습니다.

| 클라이언트 | TLS 라이브러리 | 캡처한 key_share | ALB가 고른 그룹 |
|---|---|---|---|
| Debian 12 `openssl`, `curl` 7.88.1 | OpenSSL 3.0.22 | x25519 | x25519 |
| Ubuntu 24.04 `openssl` | OpenSSL 3.0.13 | x25519 | x25519 |
| Debian 13 `openssl`, `curl` 8.14.1 | OpenSSL 3.5.10 | X25519MLKEM768 + x25519 | **X25519MLKEM768** |
| Amazon Linux 2023 `openssl`, `curl` (기본 상태) | OpenSSL **3.5.8** | x25519 | **x25519** |
| Amazon Linux 2023, `DEFAULT:PQ` 적용 | OpenSSL 3.5.8 | X25519MLKEM768 + x25519 | **X25519MLKEM768** |
| Node.js 22.10.0 | OpenSSL 3.0.15 | x25519 | x25519 |
| Node.js 24.24.0 | OpenSSL 3.5.10 | X25519MLKEM768 + x25519 | **X25519MLKEM768** |
| Go 1.23.12 | Go 표준 라이브러리 | X25519Kyber768Draft00 + x25519 | x25519 |
| Go 1.25.14, `go.mod`에 `go 1.23` | Go 표준 라이브러리 | x25519 | **x25519** |
| Go 1.25.14, `go.mod`에 `go 1.25` | Go 표준 라이브러리 | X25519MLKEM768 + x25519 | **X25519MLKEM768** |

OpenSSL 3.5의 릴리스 노트는 기본 key share를 X25519MLKEM768과 X25519로 바꿨다고 적고 있고, Debian 13에서는 그대로였습니다. 그런데 **버전만 보고 판단하면 틀리는 경우**가 두 번 나왔습니다.

### OpenSSL 3.5인데 꺼져 있는 Amazon Linux 2023

**예시.** 실습에 쓴 AL2023에는 OpenSSL 3.5.8이 들어 있습니다. 하지만 시스템 전체 암호화 정책이 그룹 목록을 따로 정하고, 기본 정책 `DEFAULT`의 목록에는 ML-KEM이 없습니다. AWS 문서가 안내하는 하위 정책 `PQ`(AL2023.12 이상)를 더하면 켜집니다. 5장에 나오는 ALB의 PQ 보안 정책과는 다른, 운영체제의 설정입니다.

```text
$ openssl version; update-crypto-policies --show
OpenSSL 3.5.8 25 Aug 2026 (Library: OpenSSL 3.5.8 25 Aug 2026)
DEFAULT

$ openssl s_client -connect pq.lab:443 </dev/null 2>/dev/null | grep -E "Temp Key|TLS1.3 group|^New"
Peer Temp Key: X25519, 253 bits
New, TLSv1.3, Cipher is TLS_AES_128_GCM_SHA256

$ sudo update-crypto-policies --set DEFAULT:PQ 2>/dev/null | head -1
Setting system policy to DEFAULT:PQ

$ openssl s_client -connect pq.lab:443 </dev/null 2>/dev/null | grep -E "Temp Key|TLS1.3 group|^New"
Negotiated TLS1.3 group: X25519MLKEM768
New, TLSv1.3, Cipher is TLS_AES_128_GCM_SHA256
```

영상에는 이 과정에 이어, 같은 클라이언트로 기본값 ALB에 붙는 장면까지 담았습니다. 마지막에 나오는 `prime256v1`은 secp256r1의 다른 이름입니다. `pq.lab`과 `classic.lab`은 실습 호스트에만 등록한 이름입니다.

<figure class="video" id="video-negotiate">
<iframe src="https://www.youtube-nocookie.com/embed/5gvneA9s9Bo?playsinline=1" title="Amazon Linux 2023과 ALB의 양자내성 TLS 키 교환 협상 확인" data-poster="../assets/videos/aws-post-quantum-tls-alb/negotiate.jpg" width="800" height="450" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
<figcaption><strong>AL2023의 PQ 하위 정책 전후와 기본값 ALB 비교 · 41초 · 한국어 해설</strong> <span><a href="https://youtu.be/5gvneA9s9Bo">YouTube에서 보기</a> · <a href="/assets/data/aws-post-quantum-tls-alb/terminal/negotiate.txt">터미널 출력</a> · <a href="../assets/videos/aws-post-quantum-tls-alb/negotiate.mp4" data-other-cut>무음 원본 MP4 파일</a></span></figcaption>
</figure>

### Go 1.25인데 꺼져 있는 프로그램

Go는 1.24부터 X25519MLKEM768을 기본으로 켭니다. 그런데 Go는 호환성을 위해 `go.mod`의 `go` 줄에 적힌 버전의 기본 동작을 따릅니다. 처음 시험할 때 저는 `go.mod`에 `go 1.23`을 적어 둔 채 1.25.14로 빌드했고, 결과는 x25519였습니다. 바이너리를 열어 보니 이유가 적혀 있었습니다.

```text
$ go version -m ./client | grep -oE 'tlsmlkem=.'
tlsmlkem=0
```

`go.mod`를 `go 1.25`로 올리거나 실행할 때 `GODEBUG=tlsmlkem=1`을 주자 둘 다 X25519MLKEM768로 연결됐습니다. 참고로 Go 1.23은 표준화 전의 초안인 X25519Kyber768Draft00을 제안합니다. key share 크기는 1216바이트로 같지만 다른 그룹이라 ALB가 고르지 않았습니다.

<div class="callout"><strong>확인 문제 3</strong>동료가 “컨테이너 이미지의 OpenSSL을 3.5로 올렸으니 양자내성 TLS는 끝났다”고 합니다. 무엇을 더 확인해야 할까요?
<details><summary>정답 보기</summary>실제로 협상된 그룹입니다. <code>openssl s_client</code> 출력에 <code>Negotiated TLS1.3 group: X25519MLKEM768</code>이 나오는지 봅니다. 배포판의 암호화 정책이 그룹을 뺄 수 있고, Go나 Java처럼 OpenSSL을 쓰지 않는 런타임은 따로 확인해야 합니다.</details></div>

<h2 id="aws">4. AWS는 어디까지 받아 주나</h2>

AWS의 준비 현황 페이지는 서비스마다 누가 무엇을 켜야 하는지 적습니다. 자주 쓰는 것을 추리면 이렇습니다.

| 구분 | 누가 켜나 | 예 |
|---|---|---|
| AWS가 소유한 공개 엔드포인트 | 서버 쪽은 AWS가 켜 둠. 고객은 **클라이언트를 업데이트** | S3, KMS, STS, Secrets Manager API |
| 고객 소유 리소스를 AWS가 운영 | 고객이 **보안 정책을 골라야** 함 | ALB와 NLB 리스너, API Gateway REST API |
| CloudFront의 뷰어(최종 사용자) 구간 | 기존 보안 정책 모두에서 자동 | 브라우저 → CloudFront |

CloudFront는 뷰어 쪽만 해당합니다. 같은 페이지는 CloudFront에서 **오리진으로 가는 연결은 곧 지원 예정**이라고 적습니다. CloudFront 뒤에 ALB를 둔 구성이라면, 브라우저가 양자내성으로 붙어도 그다음 구간은 아직 아닐 수 있다는 뜻입니다. S3에도 예외가 있습니다. 다중 리전 액세스 포인트는 지원 대상이 아닙니다.

클라이언트 쪽은 AWS SDK와 CLI로 S3 `ListBuckets`와 KMS `ListKeys`를 불러 확인했습니다. 두 서비스의 결과가 모든 클라이언트에서 같은 쪽(양자내성 또는 고전)이었으므로 한 줄로 적었습니다.

| 클라이언트 | 협상된 키 교환 |
|---|---|
| AWS CLI 2.15.0 (공식 이미지) | 고전 |
| AWS CLI 2.44.6 (공식 이미지) | **양자내성** |
| AWS CLI 2.38.0 (AL2023에 포함된 패키지, 기본 정책) | 고전 |
| boto3 1.45.6 + OpenSSL 3.0.22 | 고전 |
| boto3 1.45.6 + OpenSSL 3.5.10 | **양자내성** |
| Java 21, SDK 2.61.5, Apache 클라이언트 | 고전 |
| Java 27, SDK 2.61.5, Apache 클라이언트 | **양자내성** |
| Java 21, SDK 2.61.5, CRT 클라이언트 (설정 없음) | **양자내성** |
| Java 21, SDK 2.35.10, CRT 클라이언트 (설정 없음) | 고전 |
| Java 21, SDK 2.35.10, CRT + `postQuantumTlsEnabled(true)` | **양자내성** |

AWS CLI에서도 버전만으로는 알 수 없었습니다. SDK 문서는 리눅스용 공식 설치 프로그램이 2.34.54부터 OpenSSL 3.5를 함께 담는다고 안내합니다. AL2023에 포함된 2.38.0은 그보다 새 버전인데도 고전으로 연결됐습니다. 이 CLI가 제안한 그룹 목록이 `DEFAULT` 정책의 목록과 같았으니, 시스템 OpenSSL과 정책을 따르기 때문으로 보입니다. 정책을 바꿔 다시 재지는 않았습니다.

**예시.** Java를 21에 둔 채 켜려면 HTTP 클라이언트를 AWS CRT(Common Runtime, AWS가 만든 네이티브 통신 라이브러리)로 바꿉니다. SDK 문서에 따르면 2.35.11부터는 양자내성이 기본이라 아래의 `postQuantumTlsEnabled(true)`가 없어도 됩니다. 저는 바로 앞 버전인 2.35.10과 최신 2.61.5만 재서 바뀐 것을 확인했고, 2.35.11 자체는 재지 않았습니다. 2.35.11 이전 버전에서는 꼭 필요하고, 새 버전에서도 의도를 드러내는 역할은 합니다.

```java
SdkHttpClient http = AwsCrtHttpClient.builder()
    .postQuantumTlsEnabled(true)   // 2.35.11 이상에서는 기본값 (문서)
    .build();
S3Client s3 = S3Client.builder().httpClient(http).build();
```

<div class="callout"><strong>확인 문제 4</strong>S3 엔드포인트는 이미 양자내성 TLS를 지원합니다. Java 21과 Apache HTTP 클라이언트를 쓰는 서비스의 S3 트래픽도 보호되고 있을까요?
<details><summary>정답 보기</summary>아닙니다. 서버가 지원해도 클라이언트가 제안하지 않으면 고전 키 교환으로 연결됩니다. CRT 클라이언트로 바꾸거나 JDK 27 이상으로 올려야 합니다.</details></div>

<h2 id="alb-default">5. ALB 기본값의 함정</h2>

ALB는 고객이 정책을 골라야 하는 쪽입니다. 그런데 고르지 않았을 때의 값이 **만드는 방법마다 다릅니다.**

| 만드는 방법 | 정책을 적지 않았을 때 | 확인 방법 |
|---|---|---|
| 콘솔 | `ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09` | [문서](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/describe-ssl-policies.html) (콘솔에서 직접 만들어 보지는 않음) |
| AWS CLI `create-listener` | `ELBSecurityPolicy-2016-08` | 실측 |
| CDK `ApplicationListener`, 기능 플래그 없음 | `ELBSecurityPolicy-2016-08` | 실측 (`aws-cdk-lib` 2.279.0으로 배포) |
| CDK `ApplicationListener`, `usePostQuantumTlsPolicy` 플래그 켬 | `ELBSecurityPolicy-TLS13-1-2-PQ-2025-09` | 템플릿 합성으로 확인 (배포하지는 않음) |

콘솔로 시험해 보고 “양자내성이 기본이네”라고 확인한 다음 운영 환경을 기존 CDK 프로젝트로 만들면, 운영 쪽은 2016년 정책이 될 수 있습니다. 플래그 없이 CDK가 합성한 템플릿에는 `SslPolicy` 속성이 아예 없었습니다. CDK가 옛 정책을 고른 것이 아니라, 비워 둔 자리를 서비스 기본값이 채운 것입니다.

CDK에서는 **프로젝트를 언제 만들었는지**가 결과를 가릅니다. `aws-cdk-lib` 2.245.0에 기능 플래그 `@aws-cdk/aws-elasticloadbalancingv2:usePostQuantumTlsPolicy`가 생겼고, 최신 CDK CLI(2.1151.0)의 `cdk init`은 이 값을 `cdk.json`에 `true`로 넣어 줍니다. 라이브러리만 올린 예전 프로젝트에는 플래그가 없으므로 2016-08이 그대로 나옵니다. 플래그가 고르는 정책은 이름에 `Res`가 없는 쪽이라, 콘솔 기본값과 달리 TLS 1.2에서 AES-CBC 암호 스위트도 받습니다. `cdk.json`을 확인하고, 어느 쪽이든 아래처럼 정책을 직접 적는 편이 분명합니다.

`ELBSecurityPolicy-2016-08`은 TLS 1.0, 1.1, 1.2만 지원합니다. **TLS 1.3이 없으니 양자내성도 있을 수 없습니다.** 같은 클라이언트들을 두 리스너에 붙인 connection log입니다.

| 클라이언트 | PQ 정책 리스너 | 기본값(2016-08) 리스너 |
|---|---|---|
| Debian 13 OpenSSL 3.5.10 | TLSv1.3, **X25519MLKEM768** | TLSv1.2, secp256r1 |
| Node.js 24.24.0 | TLSv1.3, **X25519MLKEM768** | TLSv1.2, secp256r1 |
| Debian 12 OpenSSL 3.0.22 | TLSv1.3, x25519 | TLSv1.2, secp256r1 |
| Debian 13 `curl --tls-max 1.2` | TLSv1.2, x25519 | TLSv1.2, secp256r1 |

이번에 쓴 `ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09`는 양자내성을 모르는 클라이언트를 끊지 않았습니다. ML-KEM을 모르는 클라이언트도, TLS 1.2로 제한한 클라이언트도 그대로 붙었습니다. 뒤집어 말하면 **PQ 정책은 양자내성을 강제하지 않습니다.** AWS 문서에 따르면 이름에 `PQ`가 든 정책은 호환성을 위해 고전 키 교환도 함께 지원합니다. 다만 위 정책은 TLS 1.1 이하와, ECDHE와 GCM을 함께 쓰지 않는 TLS 1.2 암호 스위트를 받지 않습니다. 이름이 `TLS13-1-3`으로 시작하는 PQ 정책은 TLS 1.3 전용이라 TLS 1.2 클라이언트도 받지 않습니다. 바꾸기 전에 connection log의 5번째(TLS 버전)와 6번째(암호 스위트) 필드로 그런 클라이언트가 있는지 확인하세요.

**예시.** 한 줄이면 고쳐집니다. CLI와 CDK에서 정책을 명시합니다.

```bash
# 지금 상태 보기
aws elbv2 describe-listeners --load-balancer-arn "$ALB_ARN" \
  --query 'Listeners[].[Port,SslPolicy]' --output text

# 바꾸기
aws elbv2 modify-listener --listener-arn "$LISTENER_ARN" \
  --ssl-policy ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09
```

```javascript
new elbv2.ApplicationListener(stack, 'Https', {
  loadBalancer: alb,
  port: 443,
  certificates: [cert],
  sslPolicy: elbv2.SslPolicy.TLS13_12_RES_PQ, // ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09
  open: false, // 기본값 true는 보안 그룹에 0.0.0.0/0 인바운드를 추가한다
  defaultTargetGroups: [tg],
});
```

상수 이름에 속기 쉽습니다. `aws-cdk-lib` 2.279.0에서 `SslPolicy.RECOMMENDED`는 **`ELBSecurityPolicy-2016-08`**이고, `RECOMMENDED_TLS`는 양자내성이 없는 `ELBSecurityPolicy-TLS13-1-2-2021-06`입니다. 이름이 `_PQ`로 끝나는 상수를 고르되, TLS 1.2 클라이언트가 남아 있다면 TLS 1.3 전용인 `TLS13_13_PQ`와 `FIPS_TLS13_13_PQ`는 피하세요.

### 사람이 잊어도 막히게 하기

ELB에는 IAM 조건 키 `elasticloadbalancing:SecurityPolicy`가 있습니다. 처음에는 “HTTPS 리스너인데 정책 이름에 `-PQ-`가 없으면 거부”라는 문장 하나를 생성과 수정에 함께 걸었습니다. 만들기는 막혔는데 **이미 있는 PQ 리스너를 2016-08로 바꾸는 요청은 통과했습니다.** 정책만 바꾸는 `ModifyListener` 요청에서는 `ListenerProtocol` 조건이 맞지 않은 것으로 보입니다. 두 작업을 나누자 의도대로 동작했습니다. 아래는 정책의 `Statement` 가운데 Deny 문장 두 개만 옮긴 것이고, 전체 문서는 [guard-policy-v2.json](/assets/data/aws-post-quantum-tls-alb/iam/guard-policy-v2.json)에 있습니다.

```json
[
  { "Sid": "DenyCreateHttpsWithoutPq", "Effect": "Deny",
    "Action": "elasticloadbalancing:CreateListener", "Resource": "*",
    "Condition": {
      "StringEquals": { "elasticloadbalancing:ListenerProtocol": "HTTPS" },
      "StringNotLike": { "elasticloadbalancing:SecurityPolicy": "*-PQ-*" } } },
  { "Sid": "DenyDowngradeFromPq", "Effect": "Deny",
    "Action": "elasticloadbalancing:ModifyListener", "Resource": "*",
    "Condition": {
      "Null": { "elasticloadbalancing:SecurityPolicy": "false" },
      "StringNotLike": { "elasticloadbalancing:SecurityPolicy": "*-PQ-*" } } }
]
```

| 요청 | 결과 |
|---|---|
| HTTPS 리스너 생성, 정책 생략 | 거부 |
| HTTPS 리스너 생성, 2016-08 | 거부 |
| HTTPS 리스너 생성, PQ 정책 | 허용 |
| PQ 리스너를 2016-08로 변경 | 거부 |
| 기본 동작만 변경 | 허용 |
| HTTP 리스너 생성 | 허용 |

역할에 붙인 IAM 정책으로 ALB에서만 시험했습니다. 두 번째 문장은 요청에 보안 정책이 들어 있을 때만 거부합니다. 그래서 HTTP 리스너를 HTTPS로 바꾸면서 정책을 생략하는 `ModifyListener` 요청은 막지 못할 수 있고, 이 경우는 시험하지 않았습니다. 서비스 제어 정책(SCP)으로 조직 전체에 걸거나 NLB(리스너 프로토콜이 TLS)에 쓰려면 조건을 맞춰 따로 시험해야 합니다.

<div class="callout"><strong>확인 문제 5</strong>2년 전에 만든 CDK 프로젝트의 코드에 <code>sslPolicy</code>가 없고, <code>cdk.json</code>에도 <code>usePostQuantumTlsPolicy</code> 플래그가 없습니다. 콘솔에서 만든 시험용 ALB는 양자내성으로 연결됐습니다. 이 CDK 스택을 배포하면 어떻게 될까요?
<details><summary>정답 보기</summary><code>ELBSecurityPolicy-2016-08</code> 리스너가 만들어지고, 최신 클라이언트로 붙어도 TLS 1.2와 고전 키 교환으로 연결됩니다. 코드에 정책 이름을 직접 적어야 합니다.</details></div>

<h2 id="backend">6. ALB 뒤 구간</h2>

ALB는 HTTPS를 풀어서 읽고, 타깃 그룹이 HTTPS라면 타깃과 **새 TLS 연결**을 맺습니다. 이 뒤 구간의 정책은 직접 고를 수 없고 리스너 정책에 따라 정해집니다. 문서의 규칙 가운데 자주 만날 세 가지를 실측과 함께 적었습니다.

| 이 ALB의 리스너 정책 | 뒤 구간 정책 (문서) | OpenSSL 3.5 타깃에서 협상된 값 (실측) |
|---|---|---|
| PQ 정책이 하나라도 있음 | `ELBSecurityPolicy-TLS13-1-0-PQ-2025-09` | TLSv1.3, **X25519MLKEM768** |
| PQ가 아닌 TLS 1.3 정책 (`TLS13-1-2-Res-2021-06`) | `ELBSecurityPolicy-TLS13-1-0-2021-06` | TLSv1.3, X25519 |
| 2016-08 같은 그 밖의 정책 | `ELBSecurityPolicy-2016-08` | TLSv1.2, prime256v1 |

FIPS와 CNSA 정책에는 별도의 뒤 구간 정책이 있습니다. prime256v1은 connection log의 secp256r1과 같은 곡선입니다.

첫 줄의 “하나라도”가 눈에 띕니다. ALB 한 대에 PQ 리스너(443)와 2016-08 리스너(8443)를 함께 두고 8443으로 요청을 보내 봤습니다. 앞 구간은 TLS 1.2와 secp256r1인데, 뒤 구간은 X25519MLKEM768이었습니다. 뒤 구간 정책은 리스너가 아니라 **로드 밸런서 단위**로 정해집니다.

<figure class="diagram" id="paths">
  <a href="/assets/aws-pq-tls-alb-paths.svg"><picture>
    <source media="(max-width: 831px)" srcset="../assets/aws-pq-tls-alb-paths-mobile.svg" width="330" height="1050">
    <img src="/assets/aws-pq-tls-alb-paths.svg" width="960" height="520" loading="lazy" alt="PQ 정책 ALB에 양자내성 클라이언트가 붙으면 앞뒤 모두 X25519MLKEM768입니다. 구형 클라이언트가 붙으면 앞은 x25519, 뒤는 X25519MLKEM768입니다. PQ 정책이라도 타깃이 OpenSSL 3.0이면 뒤가 x25519입니다. 기본값 2016-08 ALB에서는 양자내성 클라이언트도 앞뒤 모두 TLS 1.2 secp256r1입니다.">
  </picture></a>
  <figcaption>실측한 네 가지 조합. 둘째와 셋째 줄은 앞 구간이 똑같이 x25519인데 뒤 구간은 다릅니다. 앞만 보고 뒤를 짐작할 수 없습니다. <a href="/assets/aws-pq-tls-alb-paths.svg">데스크톱 그림 확대</a> · <a href="/assets/aws-pq-tls-alb-paths-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**예시.** 타깃이 모르면 뒤 구간도 고전으로 내려갑니다. PQ 정책 ALB 뒤에 OpenSSL 3.0으로 도는 nginx를 두고 `$ssl_curve`(고른 그룹)와 `$ssl_curves`(제안받은 그룹)를 로그에 남겼습니다. 필요한 필드만 옮겼습니다.

```text
/old/x  proto=TLSv1.3 curve=X25519  curves=0x11ec:0x11eb:0x11ed:X25519:prime256v1:secp384r1:secp521r1
```

앞의 `0x11ec:0x11eb:0x11ed`가 ALB가 제안한 하이브리드 그룹 세 개입니다. OpenSSL 3.0은 이름을 몰라 숫자로만 적었고, X25519를 골랐습니다. 같은 ALB 뒤에 나란히 둔 OpenSSL 3.5 nginx는 X25519MLKEM768로 연결됐습니다. 타깃 그룹이 HTTP라면 뒤 구간에는 TLS 자체가 없습니다.

<div class="callout"><strong>확인 문제 6</strong>connection log에 X25519MLKEM768이 찍혔습니다. ALB에서 타깃까지도 양자내성으로 보호된다고 말할 수 있을까요?
<details><summary>정답 보기</summary>아닙니다. connection log는 클라이언트와 ALB 사이만 기록합니다. 뒤 구간은 타깃 웹 서버의 로그나 패킷으로 따로 확인해야 합니다.</details></div>

<h2 id="proof">7. 증명하기: 로그 세 가지</h2>

양자내성 협상이 안 돼도 요청은 성공합니다. 오류로는 알 수 없으니 기록을 찾아야 합니다.

### ALB connection log의 13번째 필드

**connection log**는 기본으로 꺼져 있고 access log와 따로 켭니다. 13번째 필드 `tls_keyexchange`에 키 교환이 남습니다. IP와 식별자를 가린 실제 두 줄입니다.

```text
2026-12-22T02:32:12.368366Z <CLIENT_IP> 43012 443 TLSv1.3 TLS_AES_128_GCM_SHA256 0.006 "-" - - Success <TID> x25519 app/pqc-lab-a/<ID> <ALB_NODE_IP>
2026-12-22T02:32:12.493228Z <CLIENT_IP> 40172 8443 TLSv1.2 ECDHE-RSA-AES128-GCM-SHA256 0.005 "-" - - Success <TID> secp256r1 app/pqc-lab-a/<ID> <ALB_NODE_IP>
```

**예시.** ALB, 포트, TLS 버전, 키 교환별로 세면 남은 일의 크기가 보입니다. 클라이언트를 구분해 둔 연결 48건만 모은 [가린 로그](/assets/data/aws-post-quantum-tls-alb/results/connection-log-masked.txt)를 이렇게 셌습니다.

```text
$ awk '{split($14, a, "/"); print a[2], $4, $5, $13}' connection-log-masked.txt | sort | uniq -c
      1 pqc-lab-a 443 TLSv1.2 x25519
      8 pqc-lab-a 443 TLSv1.3 X25519MLKEM768
     11 pqc-lab-a 443 TLSv1.3 x25519
      1 pqc-lab-a 8443 TLSv1.2 -
     12 pqc-lab-a 8443 TLSv1.2 secp256r1
      1 pqc-lab-b 443 TLSv1.2 -
     12 pqc-lab-b 443 TLSv1.2 secp256r1
      1 pqc-lab-b 443 TLSv1.3 x25519
      1 pqc-lab-b 9443 TLSv1.2 secp256r1
```

`pqc-lab-a`의 443이 PQ 정책 리스너이고 8443은 2016-08입니다. `pqc-lab-b`의 443은 2016-08로 재다가 마지막에 PQ가 아닌 TLS 1.3 정책으로 바꿔 한 번 더 쟀고(6장 표의 둘째 줄), 9443은 CDK로 만든 리스너입니다.

실제 로그는 gzip으로 압축돼 S3에 쌓이므로, 내려받은 파일을 `zcat`으로 풀어 같은 `awk`에 넘깁니다. 이때 `client_ip`(2번째 필드)로 묶어 아직 고전인 클라이언트의 주인을 찾으면 됩니다. 클라이언트 인증서까지 확인하는 상호 TLS(mTLS)를 켰다면 따옴표로 묶인 인증서 주체 이름에 공백이 들어갈 수 있으니, 단순한 `awk` 대신 따옴표를 처리하는 도구를 쓰세요. `-`로 찍힌 두 건은 2016-08 리스너에서 `AES128-GCM-SHA256`, 즉 RSA 키 교환으로 연결된 것입니다. 이 경우 순방향 비밀성(forward secrecy)도 없습니다. secp256r1을 빼고 그룹을 제안하도록 일부러 설정한 클라이언트였는데, 2016-08 정책이 이런 방식까지 허용한다는 증거입니다.

### CloudTrail의 tlsDetails.keyExchange

AWS API 호출은 CloudTrail에 남습니다. `ListBuckets`와 `ListKeys`는 관리 이벤트라 추적을 새로 만들지 않아도 이벤트 기록에서 바로 찾을 수 있습니다.

```bash
aws cloudtrail lookup-events --max-results 50 \
  --lookup-attributes AttributeKey=EventName,AttributeValue=ListKeys \
  --query 'Events[].CloudTrailEvent' --output text \
| jq -c 'select(.userIdentity.invokedBy == null)
    | {eventTime, userAgent, keyExchange: .tlsDetails.keyExchange}'
```

최근 이벤트 50건만 봅니다. `select`로 AWS 서비스가 대신 부른 호출을 뺐습니다. KMS 문서에 따르면 그런 이벤트에는 `tlsDetails`가 없어서, 그대로 두면 `keyExchange`가 `null`로 나옵니다. 고전이라는 뜻이 아닙니다.

boto3를 OpenSSL만 바꿔 부른 KMS `ListKeys` 이벤트의 `tlsDetails`입니다.

```json
{"tlsVersion":"TLSv1.3","cipherSuite":"TLS_AES_256_GCM_SHA384","clientProvidedHostHeader":"kms.ap-northeast-2.amazonaws.com","keyExchange":"x25519"}
{"tlsVersion":"TLSv1.3","cipherSuite":"TLS_AES_256_GCM_SHA384","clientProvidedHostHeader":"kms.ap-northeast-2.amazonaws.com","keyExchange":"X25519MLKEM768"}
```

두 줄은 TLS 버전도 암호 스위트도 똑같습니다. **`keyExchange`를 봐야만 구분됩니다.** S3와 KMS에 보낸 22건(4장 표의 20건과, 비교용으로 CRT의 양자내성을 끈 2건) 모두 이 필드가 남았고, 패킷 캡처에서 서버가 고른 그룹과 같았습니다. 다만 모든 서비스가 그런 것은 아닙니다. AWS 준비 현황 페이지에는 아직 키 교환이 CloudTrail에 나오지 않고 “곧 지원”이라고 적힌 서비스가 많습니다. S3 서버 액세스 로그에도 키 교환은 없습니다.

### 패킷 캡처

로그가 없는 구간은 패킷이 답입니다. TLS 1.3이라도 `ClientHello`와 `ServerHello`는 암호화되지 않아 키 없이 읽을 수 있습니다.

```bash
sudo tcpdump -i any -s0 -w tls.pcap 'tcp port 443'
tshark -r tls.pcap -Y 'tls.handshake.type==1' -T fields \
  -e tls.handshake.extensions_server_name \
  -e tls.handshake.extensions_key_share_group
```

4588이 X25519MLKEM768, 29가 x25519, 23이 secp256r1입니다. 위 명령은 클라이언트의 제안을 보여 줍니다. 서버의 선택을 보려면 `tls.handshake.type==2`로 바꿉니다. ALB 뒤 구간을 볼 때는 443을 타깃 포트로 바꾸고, `tshark`에 `-d tcp.port==<타깃 포트>,tls`를 더합니다.

<div class="callout"><strong>확인 문제 7</strong>로그에 <code>TLSv1.3</code>과 <code>TLS_AES_256_GCM_SHA384</code>가 찍혔습니다. 양자내성 연결이라고 볼 수 있을까요?
<details><summary>정답 보기</summary>알 수 없습니다. TLS 1.3의 암호 스위트 이름에는 키 교환이 들어 있지 않습니다. ALB connection log의 13번째 필드나 CloudTrail의 <code>keyExchange</code>를 봐야 합니다.</details></div>

<h2 id="classical">8. 아직 고전 암호인 것</h2>

지금까지는 **내용을 감추는 키 교환** 이야기였습니다. TLS에는 하나가 더 있습니다. **상대가 진짜인지 확인하는 서명**, 곧 인증서입니다.

**예시.** S3, KMS와 CloudFront로 제공되는 AWS 문서 사이트에 X25519MLKEM768로 연결한 다음 인증서 체인을 봤습니다. S3의 결과에서 필요한 줄만 골라 순서를 바꿔 적었습니다.

```text
Negotiated TLS1.3 group: X25519MLKEM768
Peer signature type: rsa_pss_rsae_sha256
 0 s:CN=s3.ap-northeast-2.amazonaws.com
   a:PKEY: RSA, 2048 (bit); sigalg: sha256WithRSAEncryption
```

세 곳 모두 키 교환은 양자내성인데 핸드셰이크 서명과 체인은 RSA였습니다. 급한 순서가 다르기 때문입니다. 서명은 **연결하는 그 순간에** 위조할 수 있어야 공격이 됩니다. 나중에 RSA가 깨져도 오늘 이미 끝난 연결을 가로챌 수는 없습니다. 그래서 키 교환이 먼저이고, 인증서는 양자컴퓨터가 나오기 전까지 교체를 마치면 됩니다. 다만 교체에는 시간이 걸리므로 준비는 미리 해야 합니다. Cloudflare는 이 일정도 서두르고 있습니다. 양자내성 인증서인 Merkle Tree Certificates를 발급할 준비를 **2027년 1분기**까지 마치겠다고 했습니다.

AWS 안에서도 “양자내성 서명”이 여러 곳에 나와 헷갈리기 쉽습니다.

| 서비스 | 양자내성 서명 | 상태 |
|---|---|---|
| KMS의 ML-DSA 키 | 데이터와 아티팩트에 서명 (FIPS 204) | 지원 (문서). **TLS 인증서가 아님** |
| AWS Private CA | ML-DSA 키로 사설 인증서 발급 | 지원 알고리즘 목록에 있음 (문서) |
| ACM | ML-DSA 인증서 요청과 가져오기 | 서울 리전에서 둘 다 거부됨 (실측) |

KMS의 ML-DSA 키는 펌웨어, 코드, 문서처럼 오래 검증해야 할 것에 서명할 때 씁니다. `RAW` 방식으로는 4KB까지 서명할 수 있고, 더 큰 메시지는 64바이트 대표값 μ를 밖에서 계산해 `EXTERNAL_MU`로 넘깁니다. ACM은 ML-DSA-65 자체 서명 인증서를 가져오려 하자 “Encryption Algorithm ML-DSA_65 is not supported in ap-northeast-2 region”이라는 오류를 돌려줬습니다. 따라서 이날 서울 리전에서는 ACM 인증서를 쓰는 ALB에 ML-DSA 인증서를 걸 수 없었습니다.

### SSH는 어떨까

SSH도 저장해 두고 나중에 풀 수 있습니다. OpenSSH는 9.0부터 양자내성 키 교환을 기본으로 제안하고, 10.0부터는 ML-KEM 방식이 첫 순서이며, 10.1은 양자내성이 아닌 연결에 경고를 띄웁니다. 배포판에서 `ssh -G`로 본 기본값은 다음과 같았습니다.

| 배포판 | OpenSSH | 기본 키 교환 1순위 |
|---|---|---|
| Debian 12 | 9.2p1 | `sntrup761x25519-sha512` (양자내성) |
| Ubuntu 24.04 | 9.6p1 | `sntrup761x25519-sha512@openssh.com` (양자내성) |
| Debian 13 | 10.0p2 | `mlkem768x25519-sha256` (양자내성) |
| Amazon Linux 2023, `DEFAULT` 정책 | 9.9p1 | `curve25519-sha256` (고전, 목록에 양자내성 없음) |

OpenSSH 9.9는 양자내성 방식을 지원하는 버전인데도 AL2023의 기본 목록에는 없습니다. 시스템 암호화 정책이 SSH의 키 교환 목록도 따로 정하기 때문으로 보입니다. `PQ` 하위 정책을 더하면 SSH의 키 교환도 양자내성으로 바뀝니다. [EC2 양자내성 SSH 로그인 키](/ec2-post-quantum-ssh-login-key/#parts)에서 쟀습니다.

<div class="callout"><strong>확인 문제 8</strong>KMS에서 ML-DSA 키를 만들면 내 웹사이트의 TLS 인증서도 양자내성이 될까요?
<details><summary>정답 보기</summary>아닙니다. KMS의 ML-DSA 키는 내가 넘긴 데이터에 서명하는 키입니다. TLS 인증서가 양자내성이 되려면 인증 기관이 그런 인증서를 발급하고, 서버와 클라이언트가 모두 받아들여야 합니다.</details></div>

<h2 id="checklist">9. 체크리스트</h2>

처음 질문으로 돌아가겠습니다. 지금 내 AWS 트래픽은 위험에서 벗어났을까요? 아래 항목에 답할 수 있으면 알 수 있습니다.

1. **오래 비밀이어야 하는 데이터**가 지나는 연결부터 고릅니다.
2. **리스너 정책을 조회합니다.** `describe-listeners`의 `SslPolicy`에 `-PQ-`가 없으면 후보입니다. CLI, CloudFormation, 플래그가 없는 CDK 프로젝트로 만든 ALB부터 봅니다.
3. **코드에 정책 이름을 적습니다.** 권장 정책 `ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09`는 TLS 1.2 클라이언트도 받습니다.
4. **connection log를 켜고** 13번째 필드로 아직 고전인 클라이언트를 찾습니다.
5. **타깃을 확인합니다.** HTTPS 타깃의 TLS 라이브러리가 ML-KEM을 지원하는지, 실제로 협상되는지 봅니다.
6. **AWS API를 부르는 클라이언트**는 CloudTrail의 `keyExchange`로 확인합니다. 업데이트할 때는 버전 숫자가 아니라 이 값으로 끝났는지 판단합니다.
7. **AL2023**은 `update-crypto-policies --set DEFAULT:PQ`, **Go**는 `go.mod`의 버전, **Java**는 CRT 클라이언트나 JDK 27을 확인합니다.
8. **되돌아가지 않게 막습니다.** IAM 조건 키로 PQ가 아닌 리스너를 거부하고, KMS 문서의 CloudWatch 지표 필터로 KMS의 고전 호출에 경보를 겁니다. 다른 서비스는 CloudTrail에 `keyExchange`가 남는지부터 확인하고 필터를 따로 만들어야 합니다. 이 경보에는 CloudTrail 추적을 CloudWatch Logs로 보내는 설정이 먼저 필요합니다.

**예시.** 한 계정과 리전에서 PQ가 아닌 **ALB**의 HTTPS 리스너를 찾는 명령입니다. NLB의 TLS 리스너는 조건을 바꿔 따로 조회하세요. Classic Load Balancer는 이 명령에 나오지 않습니다. AWS 준비 현황 페이지는 양자내성 지원 계획이 없으니 다른 로드 밸런서로 옮기라고 안내합니다.

```bash
for lb in $(aws elbv2 describe-load-balancers \
    --query 'LoadBalancers[?Type==`application`].LoadBalancerArn' --output text); do
  aws elbv2 describe-listeners --load-balancer-arn "$lb" --output text \
    --query 'Listeners[?Protocol==`HTTPS` && !contains(SslPolicy, `-PQ-`)].[ListenerArn,SslPolicy]'
done
```

<div class="callout"><strong>확인 문제 9</strong>ALB 정책을 바꾸고 배포까지 마쳤습니다. 작업이 끝났다고 말하기 전에 봐야 할 값 하나를 고른다면 무엇일까요?
<details><summary>정답 보기</summary>실제 연결에서 협상된 키 교환입니다. ALB라면 connection log의 13번째 필드, AWS API라면 CloudTrail의 <code>tlsDetails.keyExchange</code>입니다. 설정은 “쓸 수 있다”를, 로그는 “썼다”를 말해 줍니다.</details></div>

다음 편에서는 이번에 남겨 둔 절반, **인증서 체인과 키 관리**를 다룹니다. 루트에서 내 서버까지 신뢰가 어떻게 이어지는지, 그 키를 누가 어디에 보관하는지 따라가 보겠습니다.

<h2 id="method">10. 측정 방법, 확인 범위, 비용</h2>

서울 리전의 기존 VPC에 내부(internal) ALB 두 대와 퍼블릭 IP가 없는 t4g.large 한 대를 두었습니다. 이 인스턴스가 클라이언트이면서 HTTPS 타깃이었습니다. 클라이언트마다 접속할 서버 이름(SNI)에 이름표를 넣어 패킷을 구분했고, 패킷의 출발지 포트를 connection log의 `client_port`와 맞춰 48건을 모두 연결했습니다. 스크립트와 가린 원자료는 [데이터 폴더](/assets/data/aws-post-quantum-tls-alb/README.md)에 있습니다. 8장의 공개 엔드포인트 인증서와 CloudFront 협상만 VPC 밖의 작업 PC에서 확인했습니다. 원본 패킷 파일은 내부 IP가 들어 있어 올리지 않았습니다.

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 클라이언트별 key share와 협상 결과, CLI와 CDK(플래그 없음)의 ALB 기본 정책, ALB 앞뒤 구간, connection log 13번째 필드, S3와 KMS의 CloudTrail `keyExchange`, IAM 조건, ACM의 ML-DSA 거부, 배포판별 OpenSSH 기본값, 핸드셰이크 시간 |
| 합성으로만 확인한 것 | CDK 기능 플래그를 켰을 때의 정책 |
| 문서로만 확인한 것 | 콘솔의 기본 정책, Java SDK CRT 클라이언트의 기본값이 바뀐 버전(2.35.11), CloudFront 오리진 구간, NLB와 API Gateway, KMS ML-DSA와 Private CA, OpenSSH 10.1의 경고, TLS 1.3 전용 PQ 정책의 동작, Classic Load Balancer의 지원 계획, 서비스별 CloudTrail 지원 범위 |
| 확인하지 못한 것 | 다른 리전의 ACM, 인터넷 구간 방화벽이 커진 ClientHello를 막는지, NLB와 SCP에서의 IAM 조건 |

측정이 끝난 뒤 ALB, 타깃 그룹, 인스턴스, 보안 그룹, 인증서, 버킷, IAM 역할, CloudFormation 스택을 지웠습니다. 하나씩 다시 조회해 not found(인스턴스는 terminated)로 확인했습니다. 비용은 ALB 두 대가 각 1시간분으로 약 $0.05, EC2가 $0.02, 컨테이너 이미지를 받은 NAT 데이터 처리가 $0.3 안팎으로, 모두 합쳐 **$0.5 이하**로 추정합니다. 단가는 Price List API로 확인했지만 NAT를 지난 데이터양은 재지 않고 어림한 값입니다.

<h2 id="refs">11. 참고 자료</h2>

- ALB: [보안 정책과 기본값, 백엔드 연결](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/describe-ssl-policies.html) · [connection log 필드](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-connection-logs.html) · [IAM 조건 키](https://docs.aws.amazon.com/elasticloadbalancing/latest/userguide/security_iam_service-with-iam.html)
- AWS 전반: [서비스별 양자내성 키 교환 현황](https://aws.amazon.com/security/post-quantum-cryptography/aws-pq-readiness-confidentiality/) · [SDK와 도구에서 켜는 법](https://docs.aws.amazon.com/sdkref/latest/guide/pqtls-details.html) · [AL2023의 PQ 정책](https://docs.aws.amazon.com/linux/al2023/ug/crypto-policies-pq.html) · [AWS-LC FIPS 3.0과 ML-KEM](https://aws.amazon.com/blogs/security/aws-lc-fips-3-0-first-cryptographic-library-to-include-ml-kem-in-fips-140-3-validation/)
- 서비스: [CloudFront의 키 교환](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/secure-connections-supported-viewer-protocols-ciphers.html) · [S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingEncryptionInTransit.PQ-TLS.html) · [KMS의 양자내성 TLS와 경보](https://docs.aws.amazon.com/kms/latest/developerguide/pqtls.html) · [KMS의 양자내성 키](https://docs.aws.amazon.com/kms/latest/developerguide/pqkeys.html) · [Private CA 지원 알고리즘](https://docs.aws.amazon.com/privateca/latest/userguide/PcaWelcome.html)
- 라이브러리: [OpenSSL의 하이브리드 ML-KEM](https://docs.openssl.org/master/man7/EVP_PKEY-MLX-KEM) · [OpenSSL 3.5 변경 사항](https://github.com/openssl/openssl/blob/openssl-3.5/NEWS.md) · [Go의 GODEBUG 기록](https://go.dev/doc/godebug) · [OpenSSH와 양자내성](https://www.openssh.com/pq.html)
- 업계: [Cloudflare Project Quantum Leap](https://blog.cloudflare.com/project-quantum-leap/)
- 이 글의 [측정 스크립트와 결과](/assets/data/aws-post-quantum-tls-alb/README.md)
