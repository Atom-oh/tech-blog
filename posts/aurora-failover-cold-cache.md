---
title: "Aurora 장애 조치 뒤에 남는 느린 2분"
date: 2026-12-26
updated: 2026-12-27
order: 22
description: "Aurora PostgreSQL의 쓰기는 1초 안에 돌아왔는데 응답은 2분 가까이 느렸습니다. 끊긴 시간과 캐시가 비어 느린 시간을 나눠 재고, 클러스터 캐시 관리(CCM)를 켰을 때와 껐을 때, 켜져 있는데도 채우지 않는 경우까지 서울 리전에서 확인했습니다."
tags: aws, aurora, postgresql, failover, reinvent
---

# Aurora 장애 조치 뒤에 남는 느린 2분

<p class="lead">Aurora의 라이터와 리더는 저장소를 함께 쓰지만 버퍼 캐시는 따로 가집니다. 장애 조치로 리더가 라이터가 되면 접속은 바로 되지만, 캐시에 없는 페이지는 저장소에서 읽어 와야 합니다. <strong>그래서 다시 접속되는 순간과 다시 빨라지는 순간이 다릅니다.</strong> 끊긴 시간과 느린 시간을 나눠서, 2026년 12월 26일 서울 리전의 Aurora PostgreSQL에서 쟀습니다.</p>

<div style="font-size:15px" class="callout warn"><strong>먼저 결론</strong>쓰기는 <b>0.5초</b> 만에 돌아왔지만 응답 시간의 중앙값(p50)은 <b>118초</b> 동안 평소보다 느렸습니다. 가장 심한 첫 30초에는 응답 하나에 1초 안팎이 걸리기도 했습니다. 그 뒤 5ms에서 1ms 아래로 천천히 내려와 평소의 0.4ms에 가까워졌습니다. 교대할 서버의 캐시를 미리 채우는 클러스터 캐시 관리(CCM)를 켜자 느린 시간이 <b>약 3초</b>로 줄었습니다(조건마다 6회의 중앙값). 표가 메모리에 다 들어가는 등 CCM에 유리하게 맞춘 조건입니다(<a href="#setup">2장</a>). 게다가 CCM은 켜져 있어도 채우지 않을 때가 있고, 그 서버에 다른 표의 조회를 맡기면 처음의 충격은 줄어도 평소로 돌아오는 시간은 거의 줄지 않았습니다(4회). 켤지 고민 중이라면 <a href="#decide">8장</a>, 이미 켰다면 <a href="#silent">6장</a>의 점검부터 보세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [버퍼 캐시와 저장소](#cache)
2. [실험: 두 시간을 나눠 재기](#setup)
3. [결과: 끊긴 1초, 느린 2분](#result)
4. [빈 캐시가 차오르는 모습](#warm)
5. [CCM: 지정 리더의 캐시를 미리 채우기](#ccm)
6. [켜져 있는데 비어 있는 리더](#silent)
7. [리더가 다른 일을 하고 있을 때](#reader)
8. [내 부하에서 켤지 정하기](#decide)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="cache">1. 버퍼 캐시와 저장소</h2>

데이터베이스는 자주 읽는 데이터를 메모리에 올려 둡니다. 이 자리가 **버퍼 캐시**입니다. 데이터는 8KB짜리 **페이지** 단위로 오르내립니다. 찾는 페이지가 메모리에 있으면 바로 답하고, 없으면 저장소까지 다녀옵니다. 메모리에서 찾은 비율이 **적중률**입니다.

이번 실험의 평소 상태와 장애 조치 직후를 같은 조회로 비교하면 이렇습니다.

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">언제</th><th scope="col" style="white-space:normal">표 페이지의 적중률</th><th scope="col" style="white-space:normal">응답 시간의 중앙값(p50)</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">평소</th><td>100%</td><td>0.4ms</td></tr>
<tr><th scope="row" style="white-space:normal">쓰기가 돌아온 뒤 처음 10초(CCM 끔)</th><td>8%</td><td>1,017ms</td></tr>
</tbody>
</table>

1,017ms도 실제보다 좋게 나온 값입니다. 1초가 지나도록 보내지 못한 요청은 실패로 세고 응답 시간에서 뺐기 때문에 1초 남짓에서 막힙니다. 이 10초 동안 요청의 약 3분의 1이 그렇게 실패했습니다.

Aurora에는 쓰기를 맡는 **라이터**와 읽기를 맡는 **리더**가 있습니다. 둘은 저장소를 함께 쓰지만 **메모리는 따로**입니다. 라이터가 고장 나면 리더가 라이터가 됩니다. 커밋된 데이터는 그대로 남습니다. 그런데 새 라이터의 메모리에는 리더로서 읽던 것만 들어 있습니다. 라이터를 맡은 적 없이 놀기만 한 리더라면 거의 비어 있습니다. 얼마 전까지 라이터였던 리더는 다릅니다. 이 실험에서 CCM을 끈 6회를 보면, 물러난 옛 라이터에는 7분 뒤에도 주문 표가 99.9% 남아 있었습니다.

<h2 id="setup">2. 실험: 두 시간을 나눠 재기</h2>

메모리 16GB인 같은 크기의 서버 두 대로 라이터와 리더를 두고, 약 8GB짜리 주문 표를 만들었습니다. 캐시(약 10GB)에 다 들어가는 크기입니다. 여기에 초당 3,000건의 요청을 보내며 장애 조치를 일으켰습니다. 95%는 주문 8건을 읽는 조회, 5%는 한 줄 수정입니다.

- **요청은 정해진 시각에 보냅니다.** 응답이 늦어도 다음 요청을 미루지 않습니다. 실제 사용자의 요청도 서버가 느려졌다고 줄어들지 않기 때문입니다(열린 루프 부하). 응답 시간도 보내기로 한 시각부터 잽니다. 실패는 세 가지입니다. 보내기로 한 시각에서 1초가 지나도록 보내지 못한 요청, 보냈지만 2초 안에 답이 없는 요청, 보낸 뒤 연결이 끊기거나 오류가 난 요청입니다. p50과 p99는 성공한 조회만으로 구합니다. **p50**은 100건 중 가운데, **p99**는 100건 중 가장 느린 1건의 경계입니다.
- **끊긴 시간**은 0.1초마다 한 줄씩 써 보는 별도 연결로 쟀습니다. 새 라이터로 직접 접속하므로 DNS가 늦게 바뀌는 시간이 섞이지 않습니다.
- **느린 시간**은 쓰기가 돌아온 때부터 p50이 평소 수준으로 돌아올 때까지입니다. 평소의 1.5배와 평소+0.5ms 가운데 큰 값까지 내려오면 돌아온 것으로 봤습니다. 평소가 0.42ms라면 약 0.9ms입니다. 서버마다 평소 p50이 0.28~0.58ms로 달라서 여유를 뒀습니다.
- 회차마다 리더의 캐시를 비우고 라이터의 캐시를 채운 뒤, `pg_buffercache`로 확인하고 시작했습니다. 라이터에서는 표를 인덱스로 다섯 번 훑어 거의 모든 페이지를 '자주 쓴 페이지'로 만들었습니다. CCM은 자주 쓴 페이지만 보내므로 **CCM에 유리한 출발**입니다. CCM을 켠 회차와 끈 회차의 순서는 섞었습니다.

조건과 판정 기준은 [측정 전에 파일로 고정](/assets/data/aurora-cold-cache/plan.md)했습니다. 고정한 방식은 10초씩 묶어 판정하는 것이었는데, 켠 쪽이 너무 짧아 0초로 나왔습니다. 그래서 같은 기준을 **1초 단위로 다시 센 값**(10초 이어져야 인정)을 결과를 본 뒤 더했고, 이 글의 118초와 3초가 그 값입니다. 원래 방식으로는 115초와 0초입니다.

회복은 장애 조치 전 120초의 값을 기준으로 판정합니다. p50은 기준의 1.5배 이하이거나 기준보다 0.5ms 넘게 높지 않으면 돌아온 것으로 봅니다. 적중률은 주문 표의 적중률이 기준보다 **1%포인트 넘게 낮지 않은 10초 구간이 세 번 이어질 때**, 그 첫 구간이 시작된 때를 회복으로 봅니다. 적중률의 210초는 이렇게 10초 단위로 센 값이라 1초 단위로 센 p50의 118초보다 거칩니다.

사전 확인에서 뜻밖의 사실도 하나 나왔습니다. **재시작만으로는 캐시가 비지 않았습니다.** Aurora 문서가 [survivable page cache](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Overview.Reliability.html)로 설명하는 동작입니다. 캐시를 데이터베이스와 다른 프로세스가 관리해서 재시작해도 남습니다. 본 측정이 끝난 뒤 다시 확인했을 때도 주문 표의 페이지 약 102만 장이 재시작 뒤에 그대로 남았습니다. 그래서 회차마다 `shared_buffers`(버퍼 캐시의 크기)를 잠깐 바꿔 재시작하는 방법으로 비웠습니다.

### 부하 생성기가 시각을 지키는 방법

열린 루프 부하는 "보내기로 한 시각"을 요청마다 갖고 다녀야 합니다. [부하 생성기](/assets/data/aurora-cold-cache/scripts/loadgen/main.go)는 시각을 정하는 스레드 하나와 연결을 하나씩 쥔 작업자 64개로 나뉩니다. 앞의 스레드는 `i / rate`로 계산한 시각이 되면 그 시각을 채널에 넣기만 합니다. 작업자가 모두 저장소 읽기를 기다리는 동안에도 시각은 계속 쌓입니다. 아래는 발췌이고 한글 주석은 설명하려고 더했습니다.

```go
// 시각을 정하는 스레드
due := base.Add(time.Duration(float64(i) / float64(rate) * 1e9))
…
syscall.Nanosleep(&syscall.Timespec{Nsec: 100_000}, nil) // time.Sleep wakes up to 1 ms late here

// 작업자: 꺼냈을 때 이미 1초가 지났으면 보내지 않고 실패로 센다
if time.Since(due) > *expire {
	s.fail(due, "expired")
	continue
}
…
q, cancel := context.WithTimeout(ctx, 2*time.Second)
…
x.read.add(done.Sub(due))
```

마지막 줄이 응답 시간입니다. 보낸 시각(`sent`)이 아니라 정해진 시각(`due`)에서 뺍니다. `sent`에서 빼면 대기열에서 기다린 시간이 사라져, 가장 나쁜 첫 30초가 실제보다 좋아 보입니다. 조회는 `SELECT sum(amount) FROM orders WHERE id = ANY($1)`이고 번호 8개는 표 전체에서 고르게 뽑습니다. 이 "고르게"가 4장과 8장의 계산을 가능하게 하는 조건입니다.

### 캐시를 비우고 채우는 순서

회차마다 [같은 출발 상태](/assets/data/aurora-cold-cache/scripts/lab.py)를 만듭니다. 리더는 `shared_buffers`를 2,000페이지 줄여 재시작했다가 원래 값으로 다시 재시작합니다. 크기가 바뀌면 캐시가 비고, 두 번째 재시작은 6장의 문제를 피하려고 라이터와 크기를 맞추는 단계입니다. 라이터에는 다음을 실행합니다.

```sql
SELECT pg_prewarm('orders'), pg_prewarm('orders_pkey');
SET enable_seqscan = off; SET enable_bitmapscan = off;
SET max_parallel_workers_per_gather = 0;
SELECT count(amount) FROM orders WHERE id > 0;   -- 다섯 번
```

`pg_prewarm`은 페이지를 올리기만 하고 사용 횟수(`usagecount`)를 3 위로 올리지는 않습니다. CCM은 이 횟수가 3보다 큰 페이지만 보내므로 `pg_prewarm`만 하면 라이터가 가득 차 있어도 보낼 것이 없습니다. 그래서 순차 스캔과 비트맵 스캔을 끄고 인덱스로 다섯 번 훑습니다. 리더에 주문 표가 1% 미만이고, 라이터에는 99% 넘게 있으면서 그만큼이 횟수 3을 넘겨야 회차를 인정했습니다.

<h2 id="result">3. 결과: 끊긴 1초, 느린 2분</h2>

<figure class="diagram" id="fig-split">
  <a href="/assets/cold-cache-split.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/cold-cache-split-mobile.svg" width="360" height="410">
    <img class="cold-cache-figure" src="/assets/cold-cache-split.svg" width="960" height="364" loading="lazy" alt="장애 조치 뒤의 시간을 둘로 나눈 막대. CCM 끔: 쓰기가 끊긴 시간 0.5초, 쓰기가 돌아온 뒤 p50이 평소 수준이 될 때까지 118초. CCM 켬: 쓰기가 끊긴 시간 0.7초, 쓰기가 돌아온 뒤 p50이 평소 수준이 될 때까지 3.0초. 조건마다 6회의 중앙값.">
  </picture></a>
  <figcaption style="font-size:14px">쓰기가 끊긴 시간(검정)과 돌아온 뒤 느린 시간(색). 중앙값으로 보면 두 조건 모두 쓰기는 1초 안에 돌아왔습니다. <a href="/assets/cold-cache-split.svg">데스크톱 그림 확대</a> · <a href="/assets/cold-cache-split-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">중앙값(최소~최대)</th><th scope="col" style="white-space:normal">CCM 끔</th><th scope="col" style="white-space:normal">CCM 켬</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">쓰기가 끊긴 시간</th><td>0.5초(0.3~0.6)</td><td>0.7초(0.6~1.8)</td></tr>
<tr><th scope="row" style="white-space:normal">p50 회복까지</th><td><strong>118초</strong>(110~127)</td><td><strong>3.0초</strong>(2.5~3.5)</td></tr>
<tr><th scope="row" style="white-space:normal">적중률 회복까지</th><td>210초(6회 모두)</td><td>0초(처음부터)</td></tr>
<tr><th scope="row" style="white-space:normal">장애 조치 명령을 내린 뒤 실패한 요청</th><td>11,018건(9,264~16,976)</td><td>2,863건(1,659~3,258)</td></tr>
</tbody>
</table>

CCM을 켠 6회의 p50 회복은 2.5, 2.6, 2.8, 3.3, 3.3, 3.5초입니다. 가운데 두 값의 평균은 3.05초이고, 이 글에서는 3.0초로 적었습니다.

쓰기가 되는지만 확인하는 감시라면 두 조건을 구분하지 못합니다. CCM을 켜도 공짜는 아닙니다. 켠 쪽도 3천 건 가까이 실패하고 3초쯤 느렸습니다. 연결이 끊긴 동안 1초 넘게 기다린 요청은 실패로 셌습니다. 끊긴 연결 64개를 다시 맺는 데 2초 남짓 걸렸고, 그동안 밀린 요청이 풀리느라 느린 것으로 보입니다.

두 가지를 덧붙입니다.

- **이 끊긴 시간은 건강한 서버에 일부러 장애 조치를 일으켰을 때의 값입니다.** 진짜 고장은 시험하지 않았고, 알아차리는 시간이 더해질 수 있습니다. 일부러 일으켜도 환경마다 다릅니다. AWS 발표자의 시험에서는 장애 조치에 23초가 걸렸습니다. 명령을 내린 때부터 잰 값으로 보이며, 이 실험을 같은 식으로 재면 6~13초입니다. 느린 시간은 그 뒤에 따로 붙습니다.
- **클러스터 엔드포인트(현재 라이터를 가리키는 주소)로 접속하면 더 늦을 수 있습니다.** 같은 쓰기를 엔드포인트 주소로 보냈더니, CCM을 끄고 켠 12회 중 7회는 직접 접속보다 0.1초 넘게 늦었고(최대 3.5초), 5회는 같거나 먼저 성공했습니다. DNS가 바뀌는 때의 차이로 보이지만 원인을 따로 확인하지는 않았습니다.

<details markdown="1"><summary>세는 방법을 바꾸면: 30초 유지, p99 기준</summary>

118초와 3초는 10초 이어질 때 인정한 값입니다. 30초 이어질 때로 바꿔 세어도 그대로였습니다. 10초씩 묶은 값은 쓰기가 돌아온 다음 정각 초부터 세므로 최대 1초 늦게 시작합니다.

p99에도 기준을 정해 뒀습니다. "평소의 1.5배 이하이고 실패한 요청이 없는 상태가 30초 이어질 때"입니다. 이 기준은 잘 맞지 않았습니다. 평소 p99가 회차마다 1.2~3.0ms로 달라서, 캐시가 다 찬 뒤의 작은 흔들림도 "아직 느림"으로 나왔습니다. CCM을 끈 6회 중 4회는 150~320초에 돌아왔고 2회는 420초 안에 돌아오지 않았습니다. 켠 6회는 10~270초로 흩어졌습니다.

그래서 결과를 본 뒤 알아보기 쉬운 값을 하나 더했습니다. **p99가 10ms를 넘은 마지막 시각**은 끈 쪽이 100~170초, 켠 쪽이 10~20초입니다.

</details>

<div style="font-size:15px" class="callout"><strong>확인 문제 1</strong>장애 조치 훈련에서 "쓰기 복구 1초"를 확인하고 합격 처리했습니다. 무엇이 빠졌을까요?
<details><summary>답 보기</summary>쓰기가 돌아온 뒤의 응답 시간과 실패한 요청입니다. 이번 실험에서 CCM을 끈 쪽은 쓰기가 0.5초 만에 돌아왔지만, 그 뒤로 약 1만 건의 요청이 1초가 지나도록 차례를 얻지 못해 실패했습니다.</details></div>

<h2 id="warm">4. 빈 캐시가 차오르는 모습</h2>

<figure class="diagram" id="fig-series">
  <a href="/assets/cold-cache-series.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/cold-cache-series-mobile.svg" width="360" height="566">
    <img class="cold-cache-figure" src="/assets/cold-cache-series.svg" width="960" height="350" loading="lazy" alt="쓰기가 돌아온 때부터 10초씩 묶은 값의 중앙값. CCM 끔: 표 페이지의 적중률은 처음 10초 8%, 60초 뒤 75%, 180초 뒤 98%. p50은 처음 10초 1.0초, 60초 뒤 2.6ms, 180초 뒤 0.5ms. CCM 켬: 표 페이지의 적중률은 처음 10초 99.7%, 60초 뒤 99.9%, 180초 뒤 거의 100%. p50은 처음 10초 0.5ms, 60초 뒤 0.4ms, 180초 뒤 0.4ms.">
  </picture></a>
  <figcaption style="font-size:14px">쓰기가 돌아온 때를 0초로 놓고 10초씩 묶은 값. 조건마다 6회의 중앙값입니다. <a href="/assets/cold-cache-series.svg">데스크톱 그림 확대</a> · <a href="/assets/cold-cache-series-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

CCM을 끈 쪽의 첫 30초가 가장 나쁩니다. 조회 한 건이 페이지 8장을 찾는데 거의 다 저장소까지 다녀와야 합니다. 요청은 계속 들어오니 연결 64개가 모두 저장소 읽기를 기다리는 데 묶이고, 그 뒤의 요청은 빈 연결이 날 때까지 부하 생성기의 대기열에 쌓입니다. 보내기로 한 시각에서 1초가 지나도록 보내지 못하면 실패로 셉니다.

대기열은 22~37초 뒤에 풀렸습니다. 적중률이 35~51%에 이른 때입니다(p50이 처음 20ms 아래로 내려온 때로 셈). 그 뒤 p50은 5ms 안팎이 됐습니다.

새 라이터의 CPU도 바빴습니다. 1분 평균으로 75~91%까지 올랐습니다. CCM을 켠 쪽은 40~44%였습니다. 저장소를 기다리는 시간만이 아니라 CPU도 느린 데 한몫했을 수 있습니다.

### 적중률과 p50을 잇는 계산

조회 하나가 서로 다른 페이지 8장을 읽습니다. 적중률이 h이고 페이지가 고르게 뽑힌다면, 8장이 모두 메모리에 있을 확률은 h<sup>8</sup>입니다. 적중률 75%는 높아 보이지만 0.75<sup>8</sup>은 약 10%입니다. 조회 열 개 중 아홉은 적어도 한 번 저장소에 다녀옵니다.

p50이 평소로 돌아오려면 조회의 절반이 메모리만으로 끝나야 합니다. h<sup>8</sup> = 0.5를 풀면 h는 **91.7%**입니다. CCM을 끈 회차에서 p50이 돌아온 때의 적중률이 91~94%였으니 이 계산과 가깝습니다. 적중률이 210초에 돌아왔는데 p50은 118초에 돌아온 까닭도 이것으로 설명됩니다. 결과를 본 뒤 맞춰 본 계산이고, 7장의 다른 표를 읽던 리더에는 맞지 않습니다.

대기열이 생기고 풀리는 조건도 계산할 수 있습니다. 연결은 64개이고 요청은 초당 3,000건입니다. 요청 하나가 연결을 평균 64 ÷ 3,000 ≈ **21ms**보다 오래 쥐면 들어오는 속도를 따라가지 못합니다. 저장소를 거치는 조회가 줄어 평균이 이 값 아래로 내려와야 밀린 요청이 풀립니다. 연결 수를 늘리면 이 한계는 올라가지만, 새 라이터의 CPU와 저장소로 한꺼번에 가는 읽기도 늘어납니다. 연결 수를 바꾼 시험은 하지 않았습니다.

### 어떤 적중률을 볼 것인가

**적중률은 어떤 값을 보느냐에 따라 달라집니다.** 같은 첫 10초를 두 가지로 읽으면 이렇습니다.

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">어디서 읽었나</th><th scope="col" style="white-space:normal">처음 10초의 적중률</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">데이터베이스 전체(<code>pg_stat_database</code>)</th><td>73%</td></tr>
<tr><th scope="row" style="white-space:normal">주문 표만(<code>pg_statio_user_tables</code>)</th><td>8%</td></tr>
</tbody>
</table>

전체 값에는 인덱스의 윗부분처럼 몇 장 안 되지만 조회마다 거치는 페이지가 섞입니다. 그래서 73%여도 표는 거의 비어 있을 수 있습니다. 장애 조치 뒤의 감시에는 표를 따로 보는 편이 낫습니다.

re:Invent 2026의 DAT451 세션에도 비교할 숫자가 있습니다. 서버와 부하가 달라 같은 값을 기대할 수는 없습니다. 재기 시작한 때도 다릅니다. AWS 발표자의 숫자는 장애 조치 명령을 내린 때부터로 보이고, 이 글의 숫자는 쓰기가 돌아온 때부터입니다.

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">시험</th><th scope="col" style="white-space:normal">캐시가 빈 채로</th><th scope="col" style="white-space:normal">CCM을 켜고</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">AWS 발표자의 pgbench 시험</th><td>성능이 다 돌아오기까지 340초</td><td>23초(장애 조치 시간과 같음)</td></tr>
<tr><th scope="row" style="white-space:normal">Netflix의 C Drive</th><td>응답 시간이 늘어남</td><td>적중률 약 60%에서 시작</td></tr>
<tr><th scope="row" style="white-space:normal">이 글</th><td>p50 118초, 적중률 210초</td><td>p50 약 3초, 적중률 99.7%에서 시작</td></tr>
</tbody>
</table>

pgbench는 PostgreSQL에 딸린 부하 시험 도구이고, C Drive는 Netflix가 영상 제작에 쓰는 파일 시스템입니다. AWS 발표자는 CCM을 켠 쪽도 100%까지는 몇 초 더 걸렸을 것이라고 덧붙였습니다.

Netflix의 60%와 이 글의 99.7%가 다른 까닭은 데이터의 크기로 보입니다. Netflix는 데이터가 55TB라서 메모리가 1TB인 서버에서도 1%만 캐시에 들어간다고 했습니다. 이 실험의 표는 전부 들어가고, 거의 모든 페이지가 CCM이 보낼 기준을 넘긴 채로 시작했습니다. 세는 방법도 다를 수 있습니다. 이 글의 99.7%는 주문 표만 센 값이고(데이터베이스 전체로는 99.9%), Netflix는 무엇을 셌는지 밝히지 않았습니다.

<h2 id="ccm">5. CCM: 지정 리더의 캐시를 미리 채우기</h2>

[클러스터 캐시 관리](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.cluster-cache-mgmt.html)(Cluster Cache Management, CCM)는 다음에 라이터가 될 리더를 하나 정해 두고 그 캐시를 라이터와 비슷하게 유지합니다. 이 리더를 **지정 리더**라고 부르겠습니다. Aurora PostgreSQL의 정식 기능입니다.

<figure class="diagram" id="fig-ccm">
  <a href="/assets/cold-cache-ccm.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/cold-cache-ccm-mobile.svg" width="360" height="576">
    <img class="cold-cache-figure" src="/assets/cold-cache-ccm.svg" width="960" height="430" loading="lazy" alt="라이터의 캐시는 자주 쓰는 페이지로 차 있고 리더의 캐시는 절반쯤 차 있다. 1. 리더가 이미 가진 페이지의 요약을 라이터에 보낸다. 2. 라이터가 리더에 없는 페이지 가운데 자주 쓴 것의 주소만 보낸다. 3. 리더가 그 페이지를 저장소에서 직접 읽어 캐시에 올린다. 이 일을 되풀이한다.">
  </picture></a>
  <figcaption style="font-size:14px">라이터가 보내는 것은 페이지의 내용이 아니라 주소입니다. 채우는 읽기는 리더가 합니다. <a href="/assets/cold-cache-ccm.svg">데스크톱 그림 확대</a> · <a href="/assets/cold-cache-ccm-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

리더가 먼저 "나는 이런 페이지를 갖고 있다"는 요약을 보냅니다. 전체 목록 대신 아주 작게 줄인 표시(블룸 필터)입니다. 라이터는 이것을 보고 리더에게 없는 페이지를 알아냅니다. 라이터가 주소를 보낸다는 설명은 [AWS의 CCM 소개 글](https://aws.amazon.com/blogs/database/introduction-to-aurora-postgresql-cluster-cache-management/)에 있고, 발표자도 내용은 보내지 않는다고 말했습니다. 리더가 채우느라 저장소를 읽는 모습은 CloudWatch에서도 보였습니다. 1분 평균으로 초당 약 1만 7천 번이고, 실제로는 1분보다 짧은 동안 몰아서 읽었으니 그 순간에는 더 빨랐습니다.

라이터는 자주 쓴 페이지만 고릅니다. PostgreSQL은 페이지마다 최근에 쓰인 횟수를 5까지 세는데, [기본값](https://docs.aws.amazon.com/prescriptive-guidance/latest/ccm-and-qpm-aurora-postgresql/cluster-cache-management.html)에서는 3보다 큰 것만 보냅니다(AWS 발표자는 3도 포함된다고 말했습니다). 빈 리더의 약 8GB는 **부하를 건 지 32초 뒤 첫 확인에서 이미 차 있었습니다.**

켜는 방법은 두 가지 설정입니다. 클러스터 파라미터 `apg_ccm_enabled`를 1로, 라이터와 리더 한 대의 승격 우선순위(promotion tier)를 0으로 둡니다. 재시작은 필요 없었습니다. 기본 파라미터 그룹은 고칠 수 없으니 따로 만든 그룹이 연결돼 있어야 합니다.

```bash
CLUSTER=my-cluster PARAMS=my-cluster-params WRITER=my-db-1 READER=my-db-2

aws rds modify-db-cluster-parameter-group --db-cluster-parameter-group-name $PARAMS \
  --parameters ParameterName=apg_ccm_enabled,ParameterValue=1,ApplyMethod=immediate
for i in $WRITER $READER; do
  aws rds modify-db-instance --db-instance-identifier $i --promotion-tier 0 --apply-immediately \
    --query DBInstance.PromotionTier; done
aws rds describe-db-clusters --db-cluster-identifier $CLUSTER --output table \
  --query 'DBClusters[0].DBClusterMembers[].[DBInstanceIdentifier,IsClusterWriter,PromotionTier]'
```

```text
|  my-db-1   |  True   |  0 |
|  my-db-2   |  False  |  0 |
```

위 출력은 20초 뒤에 다시 조회한 것입니다(이름을 바꾸고 표의 제목과 테두리는 뺌). 바로 조회했을 때는 리더의 우선순위가 아직 옛 값인 1이었습니다. 문서는 CCM이 완전히 동작하기까지 1분 이상 두라고 합니다.

### CCM이 멈추는 조건과 볼 수 있는 값

CCM은 설정 하나로 켜지지만 도는 데는 조건이 더 필요합니다. [문서](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.cluster-cache-mgmt.html)가 요구하는 것은 라이터의 우선순위 0, 우선순위 0인 리더 **한 대**, 라이터와 같은 인스턴스 종류와 크기입니다. 리더를 늘리면서 우선순위를 0으로 복사하거나, 라이터만 큰 인스턴스로 바꾸면 이 조건이 깨집니다.

상태는 라이터에서 `aurora_ccm_status()`로 봅니다. 라이터는 캐시를 처음부터 끝까지 훑는 일을 되풀이하고, 함수는 그 훑기를 기준으로 셉니다. 장애 조치 직전에 읽은 값을 조건별로 모으면 이렇습니다(최소~최대).

| 열 | 노는 리더(6회) | 다른 표를 읽던 리더(4회) |
|---|---|---|
| `buffers_found_last_scan`: 지난 훑기에서 찾은 자주 쓰는 페이지 | 약 105만 | 105만~107만 |
| `buffers_sent_last_scan`: 그중 주소를 보낸 페이지 | **1,343~2,069** | **21만~39만** |
| `buffers_found_last_minute`: 최근 1분 동안 찾은 수의 합 | 약 3,040만 | 645만~766만 |
| `buffers_sent_last_minute`: 최근 1분 동안 보낸 수의 합 | 3.9만~6.0만 | 약 215만 |

여기서 세 가지를 읽을 수 있습니다.

- **훑는 주기**: 1분 값을 지난 훑기의 값으로 나누면 노는 리더에서는 분당 약 29번, 다른 표를 읽던 리더에서는 6~7번입니다. 보낼 것이 많을수록 한 바퀴가 오래 걸렸습니다.
- **부하가 있으면 다 찬 리더에도 조금은 보냅니다.** 쓰기가 섞인 부하를 준 여섯 번 모두 0이 아니었습니다. 하지만 0이라고 해서 고장은 아닙니다. 6장처럼 부하 없이 쟀을 때는 채우지 않는 리더도, 99.9% 찬 정상 리더도 0이나 그에 가까운 값이었습니다. 이 값만으로는 둘을 가를 수 없으니 6장의 방법으로 리더의 캐시를 직접 보세요.
- **밀려나고 다시 채우는 일이 보입니다.** 다른 표를 읽던 리더에는 훑을 때마다 찾은 페이지의 20~37%를 다시 보냈습니다. 7장의 "자리 싸움"과 맞는 숫자입니다.

CCM이 꺼져 있으면 이 함수는 값 대신 `ERROR:  Cluster Cache Manager is disabled`를 냅니다. 감시 스크립트에서는 이 오류를 0이나 빈 값으로 바꾸지 말고 "꺼짐"으로 따로 다루세요.

### 쓸 수 없는 곳과 대가

Aurora Global Database라면 먼저 문서를 확인하세요. 사용 설명서는 보조 클러스터에서, 권장 가이드는 글로벌 데이터베이스에 속한 모든 클러스터에서 CCM을 지원하지 않는다고 합니다. 쓸 수 있는 곳에서도 대가가 두 가지 있습니다.

- **라이터와 같은 크기의 리더가 필요합니다.** 문서는 이 리더에 부하를 주지 말라고 권합니다. 7장에서 이유를 봅니다.
- **리더가 캐시를 채우려고 저장소를 읽습니다.** 읽기 요금을 따로 받는 Aurora Standard라면 8GB를 한 번 채울 때 약 0.25달러입니다(읽기 약 105만 번, 서울 100만 번당 $0.24, 2026년 12월 26일 AWS 가격표). 이 실험은 읽기 요금이 없는 I/O-Optimized로 했습니다.

놀고 있는 리더의 CPU는 CCM을 끄면 약 9%, 켜고 다 채운 뒤에는 약 12%였습니다. 라이터의 CPU는 37%와 39%로 차이가 작았습니다.

<h2 id="silent">6. 켜져 있는데 비어 있는 리더</h2>

실험을 준비하다가 함정을 하나 만났습니다. CCM을 켰고 우선순위도 맞는데 리더의 주문 표가 113장에서 늘지 않았습니다. 두 서버의 `shared_buffers`가 1,301,015장과 1,300,000장으로 0.1%쯤 달랐습니다. 같게 맞추자 약 30초 만에 100만 장이 찼습니다.

이때는 원자료를 남기지 않아서 조건을 정해 **따로 재현했습니다.** 아래 그림과 출력은 모두 재현한 결과입니다. 재현할 때는 리더를 2,000장, 곧 0.15% 작게 뒀습니다.

<figure class="diagram" id="fig-silent">
  <a href="/assets/cold-cache-silent.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/cold-cache-silent-mobile.svg" width="360" height="562">
    <img class="cold-cache-figure" src="/assets/cold-cache-silent.svg" width="960" height="344" loading="lazy" alt="shared_buffers가 다를 때: 문서의 warm_percent 식은 100%, 리더에 실제로 찬 표는 0%. shared_buffers가 같을 때: 문서의 warm_percent 식은 100%, 리더에 실제로 찬 표는 99.9%.">
  </picture></a>
  <figcaption style="font-size:14px">CCM이 잘 돌던 중에 리더의 shared_buffers만 0.15% 줄여 재시작했을 때와, 두 서버가 같을 때. 각각 90초 뒤에 확인했습니다. <a href="/assets/cold-cache-silent.svg">데스크톱 그림 확대</a> · <a href="/assets/cold-cache-silent-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

더 곤란한 것은 상태 함수의 답입니다. 문서에는 `aurora_ccm_status()`로 리더가 채워진 비율(warm_percent)을 구하는 식이 있습니다. "자주 쓰는 페이지 중 방금 보낸 것"이 적을수록 100%에 가까워지는 식입니다. 리더가 이미 다 갖고 있어서 안 보낸 것과, 보내지 못하는 것을 구분하지 못합니다. 그래서 **리더의 캐시를 직접 봐야 합니다.** [점검용 SQL](/assets/data/aurora-cold-cache/scripts/check-ccm.sql)을 쓰려면 먼저 라이터에서 `CREATE EXTENSION pg_buffercache`를 한 번 실행해 두세요. 파일에는 조회문이 세 개 있습니다. 1번 조회문은 라이터에서, 2번과 3번은 라이터와 리더에서 모두 실행하세요. 2번과 3번은 캐시 전체를 훑느라 CPU를 쓰니 한가할 때 돌리세요. 아래는 채우지 않는 상태에서 1번과 2번 조회문이 낸 답입니다.

```text
라이터에서 1번 조회문
buffers_sent_last_scan | buffers_found_last_scan | warm_percent
-----------------------+-------------------------+-------------
                     0 |                 1048060 |       100.00

라이터에서 2번 조회문
shared_buffers |   pages | filled_pages
---------------+---------+-------------
       1301015 | 1301015 |      1048633

리더에서 2번 조회문
shared_buffers |   pages | filled_pages
---------------+---------+-------------
       1299015 | 1299015 |          450
```

450은 표를 가리지 않고 리더의 캐시 전체에 찬 장수입니다. 준비 중에 본 113장은 주문 표만 센 값이라 서로 견줄 수 없습니다. 재현 때 주문 표는 0장이었습니다.

**`filled_pages`가 비슷하다고 안심하면 안 됩니다.** 이 값은 어느 표의 페이지인지 가리지 않습니다. 7장에서 다른 표를 읽던 리더는 네 번 모두 약 130만 장이 차서 라이터(세 번은 약 105만 장, 한 번은 130만 장)와 비슷하거나 더 많았습니다. 그런데 주문 표는 70~79%만 있었습니다. 2번 조회문으로는 텅 빈 리더만 찾을 수 있습니다. 내 서비스가 자주 읽는 표가 있는지는 3번 조회문의 `percent_of_table`을 **표와 인덱스마다** 라이터와 리더에서 견줘 확인하세요.

3번 조회문은 표마다 몇 장이 메모리에 있는지 셉니다. `pg_buffercache`는 버퍼 한 칸을 한 줄로 보여 주고, 표 이름 대신 파일 번호(`relfilenode`)만 갖고 있어서 `pg_class`와 이어야 합니다.

```sql
SELECT c.relname, count(*) AS pages, round(100.0 * count(*) / greatest(c.relpages, 1), 1) AS percent_of_table
FROM pg_buffercache b JOIN pg_class c ON b.relfilenode = pg_relation_filenode(c.oid) AND b.reldatabase = (SELECT oid FROM pg_database WHERE datname = current_database())
WHERE c.relkind IN ('r', 'i', 'm') AND c.relnamespace NOT IN ('pg_catalog'::regnamespace, 'information_schema'::regnamespace)
GROUP BY c.relname, c.relpages ORDER BY pages DESC LIMIT 10;
```

`reldatabase` 조건이 없으면 다른 데이터베이스에 있는 같은 파일 번호의 표가 섞입니다. [PostgreSQL 문서](https://www.postgresql.org/docs/17/pgbuffercache.html)에 따르면 이 뷰는 버퍼 관리자의 잠금을 잡지 않아 정상 동작을 덜 방해하는 대신, 전체가 한순간의 모습은 아닙니다.

문서는 두 서버의 인스턴스 종류와 크기가 같아야 한다고 설명합니다. 여기서는 그 둘이 같아도 `shared_buffers`가 다르면 **일곱 번 중 여섯 번**은 채우지 않았습니다.

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">크기를 다르게 둔 시험</th><th scope="col" style="white-space:normal">리더에 찬 주문 표</th><th scope="col" style="white-space:normal">상태 함수로 구한 비율</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">네 번(원자료 공개)</th><td>0%</td><td>100%</td></tr>
<tr><th scope="row" style="white-space:normal">한 번(원자료 공개)</th><td>43%</td><td>58%</td></tr>
<tr><th scope="row" style="white-space:normal">두 번(준비 중에 봄, 원자료 없음)</th><td>거의 0%(0장, 113장)</td><td>한 번은 99.99%, 한 번은 상태 값이 모두 0</td></tr>
</tbody>
</table>

한 번만 43%가 찬 까닭은 알아내지 못했습니다. 제가 찾은 문서에는 없는 동작이니 "`shared_buffers`가 다르면 믿을 수 없다"까지만 받아들이세요.

두 서버가 같은 기본값을 쓰면 `shared_buffers`도 같을 것으로 보이지만, 따로 확인하지는 않았습니다. 두 서버에서 `SHOW shared_buffers`를 실행해 비교하세요. 특히 인스턴스마다 파라미터 그룹을 따로 두거나, 값을 바꾸고 한쪽만 재시작했다면 꼭 확인하세요. 리더가 여러 대라면 우선순위가 0인 리더가 한 대뿐인지도 보세요. 문서는 지정 리더를 한 대만 두라고 합니다.

<div style="font-size:15px" class="callout"><strong>확인 문제 2</strong><code>aurora_ccm_status()</code>로 구한 비율이 99.9%입니다. 장애 조치를 해도 안전할까요?
<details><summary>답 보기</summary>그 값만으로는 모릅니다. 리더에서 <code>pg_buffercache</code>로 자주 쓰는 표가 실제로 얼마나 올라와 있는지 확인해야 합니다. 이번 실험에서는 비어 있는 리더에서도 100%가 나왔습니다.</details></div>

<h2 id="reader">7. 리더가 다른 일을 하고 있을 때</h2>

노는 리더는 드뭅니다. 보통은 조회를 나눠 맡깁니다. 그래서 두 가지를 더 쟀습니다. 리더에 라이터와 같은 양의 조회(초당 3,000건)를 보내되, 하나는 **같은 표**를, 하나는 크기가 같은 **다른 표**를 읽게 했습니다.

<figure class="diagram" id="fig-reader">
  <a href="/assets/cold-cache-reader.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/cold-cache-reader-mobile.svg" width="360" height="410">
    <img class="cold-cache-figure" src="/assets/cold-cache-reader.svg" width="960" height="418" loading="lazy" alt="끔, 노는 리더(6회): 장애 조치 직전 표가 0% 차 있었고 p50이 평소로 돌아오는 데 118초. 끔, 같은 표를 읽던 리더(3회): 장애 조치 직전 표가 97% 차 있었고 p50이 평소로 돌아오는 데 3.6초. 켬, 노는 리더(6회): 장애 조치 직전 표가 99.7% 차 있었고 p50이 평소로 돌아오는 데 3.0초. 켬, 다른 표를 읽던 리더(4회): 장애 조치 직전 표가 73% 차 있었고 p50이 평소로 돌아오는 데 116초. 값은 모두 중앙값이다.">
  </picture></a>
  <figcaption style="font-size:14px">막대는 장애 조치 직전 리더의 캐시에 있던 주문 표의 비율, 오른쪽은 p50이 평소로 돌아오는 데 걸린 시간입니다. <a href="/assets/cold-cache-reader.svg">데스크톱 그림 확대</a> · <a href="/assets/cold-cache-reader-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">측정 항목</th><th scope="col" style="white-space:normal">끔 · 같은 표(3회)</th><th scope="col" style="white-space:normal">켬 · 다른 표(4회)</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">직전에 주문 표가 있던 비율</th><td>97%</td><td>73%(70~79%)</td></tr>
<tr><th scope="row" style="white-space:normal">처음 10초의 p50</th><td>0.9ms</td><td>16ms(8~240ms)</td></tr>
<tr><th scope="row" style="white-space:normal">p50이 평소로 돌아올 때까지</th><td>3.6초(2.8~5.5)</td><td>116초(88~123)</td></tr>
<tr><th scope="row" style="white-space:normal">장애 조치 명령을 내린 뒤 실패한 요청</th><td>1,450건(63~3,109)</td><td>4,276건(2,270~5,090)</td></tr>
</tbody>
</table>

<details markdown="1"><summary>세는 방법을 바꾸면</summary>

측정 전에 고정한 10초 묶음 방식으로는 같은 표가 0초(0~10), 다른 표가 100초(80~110)입니다. CCM을 끄고 놀던 리더의 115초보다 조금 짧습니다. 1초 단위에서 30초 이어질 때로 세면 같은 표가 5.5초(3.6~27.8), 다른 표가 126초(88~142)입니다. 어느 쪽으로 세도 다른 표를 읽던 리더는 1분을 훌쩍 넘깁니다.

</details>

**같은 표를 읽던 리더는 CCM 없이도 이미 차 있었습니다.** 리더가 처리한 조회가 라이터의 조회와 같은 페이지를 이미 버퍼 캐시에 올려 두었기 때문입니다.

**다른 표를 읽던 리더에서는 CCM이 켜져 있어도 느린 시간이 거의 줄지 않았습니다.** 처음의 충격은 작았습니다. CCM을 끄고 놀던 리더와 견주면 처음 10초의 p50은 1,017ms에서 16ms로, 실패한 요청은 11,018건에서 4,276건으로 줄었습니다. 그러나 평소로 돌아오는 데는 비슷하게 걸렸습니다. 다만 CCM을 끄고 다른 표를 읽던 리더는 재지 않았습니다. 그래서 이 차이가 모두 CCM 덕분인지는 알 수 없습니다.

까닭은 자리 싸움으로 보입니다. 표 두 개는 합쳐 16GB인데 캐시는 10GB입니다. 리더에 있는 주문 표의 비율이 처음에는 94~100%였다가 그 뒤 68~86% 사이를 오르내린 것을 보면, CCM이 채운 것을 리더의 조회가 밀어내고 다시 채우기를 되풀이한 것으로 보입니다. 다만 이것은 리더가 73%만 차 있던 까닭입니다. 그 상태에서 평소로 돌아오는 데 116초나 걸린 까닭은 이 시험으로 밝히지 못했습니다.

리더도 힘들었습니다. 장애 조치 직전 이 리더는 저장소를 초당 약 3만 번 읽었고 CPU는 91%였습니다. Standard였다면 읽기 요금만 시간당 약 26달러입니다(리더의 조회가 읽은 몫을 포함한 계산). 부하를 주지 말라는 권고에는 이유가 있습니다.

<h2 id="decide">8. 내 부하에서 켤지 정하기</h2>

<figure class="diagram" id="fig-decide">
  <a href="/assets/cold-cache-decide.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/cold-cache-decide-mobile.svg" width="360" height="770">
    <img class="cold-cache-figure" src="/assets/cold-cache-decide.svg" width="960" height="480" loading="lazy" alt="1. 자주 읽는 데이터가 캐시에 들어가나? 아니요: 다 채우지 못함. 시험 환경에서 켜고 장애 조치해 보기. 빨라지면 2번으로, 그대로면 끔. 2. 지금 리더가 같은 표를 읽나? 예: 이미 차 있을 수 있음. 리더에 찬 표의 비율을 확인. 97%쯤이면 그대로, 낮으면 3번으로. 3. 몇 분 느린 것이 문제가 되나? 아니요: 끔. 느린 시간을 알림에 적어 둠. 4. 같은 크기 리더를 비워 둘 수 있나? 아니요: 처음 충격만 줄어들 수 있음. 리더 CPU와 요금 보고 결정. 모두 지나면 켬. 두 서버의 shared_buffers를 맞추고 리더의 캐시를 직접 확인한다.">
  </picture></a>
  <figcaption style="font-size:14px">이 실험의 결과로 정리한 제 판단입니다. <a href="/assets/cold-cache-decide.svg">데스크톱 그림 확대</a> · <a href="/assets/cold-cache-decide-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**먼저, 얼마나 느릴지 어림합니다.** 빈 캐시는 요청이 읽는 만큼만 찹니다. 그래서 두 숫자면 됩니다. 라이터에서 자주 읽는 표를 10초 간격으로 두 번 봅니다.

```sql
SELECT heap_blks_hit, heap_blks_read
FROM pg_statio_user_tables WHERE relname = 'orders' \watch i=10 c=2
```

```text
 heap_blks_hit | heap_blks_read
---------------+----------------
       1166225 |           4999
       1394555 |           4999     (10초 뒤)
```

`\watch`의 `c=2`(두 번만 실행)는 psql 16부터 됩니다. 그보다 낮으면 같은 조회를 10초 뒤에 한 번 더 실행하세요.

두 값의 합이 10초 동안 늘어난 양을 10으로 나누면 **초당 읽는 페이지 수**입니다. 위 출력이라면 22,833장입니다. 자주 읽는 데이터의 크기를 8KB로 나누면 **페이지 수**입니다.

> 적중률이 99%가 될 때까지 ≈ 4.6 × 페이지 수 ÷ 초당 읽는 페이지 수

4.6은 빈 자리가 1%로 줄 때까지의 배수(ln 100)입니다. 95%까지만 본다면 3.0을 넣으세요.

이 실험에 넣으면 4.6 × 1,025,293 ÷ 22,833 ≈ **207초**이고, 실제로는 210초였습니다. p50은 그보다 이른 118초에, 적중률이 91~94%일 때 돌아왔습니다. 그러니 체감하는 느린 시간은 이 식보다 짧을 수 있습니다. 자주 읽는 데이터가 100GB이고 초당 5만 장을 읽는 서비스라면 약 20분입니다. 모든 줄을 고르게 읽는다고 본 계산이라, 일부만 자주 읽는 서비스는 체감이 더 빨리 돌아올 수 있습니다. 맞는지 확인한 부하는 이 실험 하나뿐입니다.

**4.6이 나오는 과정**은 이렇습니다. 페이지가 N장이고 초당 r장을 고르게 읽는다면, 빈 페이지 하나가 1초 동안 읽힐 기회는 r ÷ N입니다. 빈 비율이 클수록 빨리 차고 적을수록 느리게 차므로, 빈 비율은 지수로 줄어듭니다.

> 빈 비율(t) = e<sup>−r·t/N</sup>, 적중률(t) = 1 − e<sup>−r·t/N</sup>

이 실험에서 N ÷ r은 약 45초입니다. 식과 실제를 같은 시각에 놓으면 이렇습니다. 실제 값은 CCM을 끈 6회의 앞뒤 1.5초 평균에서 구한 중앙값과 범위입니다.

| 쓰기가 돌아온 뒤 | 식 | 실제 적중률 |
|---|---|---|
| 10초 | 20% | 13%(13~14%) |
| 30초 | 49% | 46%(43~46%) |
| 60초 | 74% | 72%(71~73%) |
| 120초 | 93% | 93%(92~93%) |
| 180초 | 98% | 98%(98.0~98.1%) |

처음에는 식이 더 낙관적입니다. 식은 초당 r장을 처음부터 읽는다고 보지만, 실제로는 대기열에서 실패한 요청이 페이지를 읽지 못했기 때문으로 보입니다. 저장소가 느려 실패가 더 많은 서비스라면 차이도 커집니다.

p50은 조회 하나가 읽는 페이지 수 k에도 달려 있습니다. 4장의 계산을 식에 넣으면, 조회의 절반이 메모리만으로 끝나는 때는 다음과 같습니다.

> p50이 돌아올 때까지 ≈ ln(1 ÷ (1 − 0.5<sup>1/k</sup>)) × N ÷ r

앞의 배수는 k가 1이면 0.7, 8이면 2.5, 100이면 5.0입니다. 이 실험(k = 8)에서는 약 112초이고 실제는 118초(110~127)였습니다. **조회 하나가 페이지를 많이 읽을수록 적중률이 거의 다 올라야 빨라집니다.** k가 1과 100인 경우는 재지 않은 계산입니다. 리더가 73% 차 있던 7장의 시험에 같은 식을 넣으면 53초가 나오는데 실제는 116초였습니다. 놀던 빈 리더에서 시작하는 경우에만 어림값으로 쓰세요.

**그다음, 그 시간의 값과 리더의 값을 견줍니다.** 이 실험의 서버라면 비워 둘 리더 한 대가 한 달에 약 316달러입니다(db.r8g.large, I/O-Optimized, 시간당 $0.433 × 730시간). 이미 같은 크기의 리더를 대기용으로만 두고 있다면 추가로 낼 것이 거의 없으니 켤 이유가 충분합니다. 다만 Standard라면 자주 읽는 데이터가 바뀔 때마다 리더가 채우는 읽기 요금이 붙을 수 있습니다.

리더가 다른 조회로 바쁘다면 CCM을 켜도 처음의 충격만 줄어들 수 있습니다. 리더의 CPU와 읽기 요금에 여유가 있을 때 켜고, 돌아오는 시간까지 줄이려면 대기용 리더를 따로 두세요. 둘 다 어렵다면 장애 조치 뒤의 요청을 조금씩 늘리는 방법이 남습니다.

**마지막으로 시험 환경에서 실제로 장애 조치를 일으켜 봅니다.** 연결이 끊기니 운영 DB에서 바로 하지 마세요.

```bash
aws rds failover-db-cluster --db-cluster-identifier $CLUSTER \
  --target-db-instance-identifier $READER --query DBCluster.Status
```

명령을 내리고 실제로 끊기기까지 6~13초 걸렸습니다(CCM을 끄고 켠 12회). 명령을 내리기 몇 분 전부터 쓰기 성공, p50, 실패한 요청, 표의 적중률을 함께 기록하세요. 평소 값이 있어야 언제 돌아왔는지 알 수 있습니다. 데이터가 메모리보다 훨씬 크다면 CCM으로도 다 채울 수 없습니다. DAT451 세션은 그런 경우의 방법으로 서버의 로컬 SSD까지 캐시로 쓰는 계층형 캐시를 소개했습니다. 이 글에서는 시험하지 않았습니다.

<div style="font-size:15px" class="callout"><strong>확인 문제 3</strong>대시보드용 조회를 전담하는 리더가 한 대 있습니다. 주문 서비스는 라이터만 씁니다. 이 리더를 CCM 대상으로 정하면 될까요?
<details><summary>답 보기</summary>처음의 충격은 줄어도, 평소로 돌아오는 시간은 거의 줄지 않을 가능성이 큽니다. 대시보드가 읽는 표와 주문 표가 한 캐시를 두고 다툽니다. 둘을 합쳐도 캐시에 들어간다면 괜찮을 수 있으니, 리더의 <code>pg_buffercache</code>에서 주문 표의 비율이 유지되는지 확인하고 정하세요.</details></div>

<h2 id="scope">9. 측정 범위와 비용</h2>

<table style="font-size:14px">
<thead><tr><th scope="col" style="white-space:normal">구분</th><th scope="col" style="white-space:normal">항목</th></tr></thead>
<tbody>
<tr><th scope="row" style="white-space:normal">직접 잰 것</th><td>CCM 끔·켬 각 6회, 리더 부하 두 조건(3회, 4회), <code>shared_buffers</code>가 다를 때(7번. 준비 중에 본 2번은 원자료를 남기지 않음), 재시작 뒤 남은 캐시(2번. 1번은 원자료 없음), 본문의 명령</td></tr>
<tr><th scope="row" style="white-space:normal">문서와 발표로만 확인한 것</th><td>CCM이 주소만 보낸다는 설명, 사용 횟수 기준, CCM이 도는 조건, <code>pg_buffercache</code>의 동작, AWS 발표자와 Netflix의 숫자, 계층형 캐시</td></tr>
<tr><th scope="row" style="white-space:normal">추정한 것</th><td>CCM을 켰을 때 남는 약 3초의 원인, 엔드포인트 접속이 늦은 까닭, CPU가 느린 데 한몫했는지, 다른 표를 읽던 리더에서 캐시가 밀려난 까닭, Netflix와 값이 다른 까닭, 캐시가 차는 시간의 식, 적중률과 p50을 잇는 계산, 요금 계산</td></tr>
<tr><th scope="row" style="white-space:normal">제 판단</th><td>켤지 정하는 순서</td></tr>
<tr><th scope="row" style="white-space:normal">확인하지 못한 것</th><td><code>shared_buffers</code>가 다른데도 한 번은 43%가 찬 까닭, 다른 표를 읽던 리더가 73%나 차 있었는데도 116초 걸린 까닭, 리더에도 부하를 줄 때 평소 p99가 14~18ms로 높았던 까닭, CCM을 끄고 다른 표를 읽던 리더, 진짜 고장, 다른 가용 영역으로의 장애 조치, 일부 데이터만 자주 읽는 부하, 캐시보다 큰 데이터, 더 큰 서버, 다른 엔진 버전, 리더가 여러 대일 때, 장애 조치 뒤 <code>pg_prewarm</code>으로 직접 채우는 방법</td></tr>
</tbody>
</table>

Aurora PostgreSQL 17.9, db.r8g.large 두 대씩의 클러스터 두 개, 부하 서버 c7g.large 두 대입니다. 네트워크 거리가 섞이지 않게 **모두 한 가용 영역에** 뒀습니다. 운영에서는 라이터와 리더를 다른 영역에 두세요. 부하 생성기는 `SELECT 1`을 초당 9,000건 보내도 밀리지 않았고(p99 1.7ms 이하), 본 측정에서 부하 서버의 CPU는 최대 54%였습니다.

알아 둘 점이 세 가지 있습니다. 전체 20회 가운데 한 번은 새 라이터가 쓰기를 받은 지 약 9초 만에 Aurora가 라이터를 원래 서버로 되돌려 집계에서 뺐습니다. 리더에도 부하를 준 두 조건은 평소 p99가 14~18ms로 높았고 원인을 찾지 못해 p50으로만 비교했습니다. 계정의 자동화 도구가 부하 서버의 역할에 네트워크 감시 정책을 붙였는데, 부하 서버의 CPU에 여유가 있어 영향은 작다고 봤습니다.

이 글은 문서로 정리한 [Aurora MySQL의 장애 조치](/aurora-mysql-failover/)의 실측 후속편입니다. **엔진이 다릅니다.** CCM은 Aurora PostgreSQL의 기능이므로 이 글의 숫자와 설정을 MySQL에 옮기지 마세요. 끊긴 연결을 다시 맺는 방법은 앞 글에서 다뤘습니다.

모든 서버는 사설 서브넷에 두고 Session Manager로만 접속했습니다. DB에는 IAM 인증으로 접속했습니다. 접속 계정을 처음 만들 때만 RDS가 관리하는 암호를 썼고, 값은 꺼내 보지 않았습니다.

끝난 뒤 자원을 지우고 조회로 확인했습니다([본 측정](/assets/data/aurora-cold-cache/measured/teardown.txt), [재실행](/assets/data/aurora-cold-cache/measured/teardown-rerun.txt)). 예약 삭제로 지운 클러스터의 자동 스냅샷은 약 20분 뒤에야 사라졌습니다([사라진 기록](/assets/data/aurora-cold-cache/measured/auto-delete.txt)).

공개한 스크립트는 새 클러스터 하나에서 단계별로 다시 실행해 봤습니다. 장애 조치 회차는 10회 전부가 아니라 CCM을 켠 짧은 1회만 돌렸습니다. 한 번 멈춰서, 고친 뒤 그 단계부터 이어서 끝냈습니다([고친 내용](/assets/data/aurora-cold-cache/plan.md)). 비용은 **약 9달러**로 추정합니다. 사용 시간과 공개 단가로 계산했고 청구서로 확인한 값은 아닙니다.

<h2 id="refs">10. 참고 자료</h2>

- AWS 문서: [클러스터 캐시 관리](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.cluster-cache-mgmt.html) · [CCM 권장 가이드](https://docs.aws.amazon.com/prescriptive-guidance/latest/ccm-and-qpm-aurora-postgresql/cluster-cache-management.html) · [CCM 소개 글](https://aws.amazon.com/blogs/database/introduction-to-aurora-postgresql-cluster-cache-management/) · [Aurora 요금](https://aws.amazon.com/rds/aurora/pricing/)
- 발표: [re:Invent 2026 DAT451, Netflix의 Aurora PostgreSQL 운영](https://youtu.be/DnZq5LOL780)
- PostgreSQL: [pg_buffercache](https://www.postgresql.org/docs/17/pgbuffercache.html) · [통계 뷰](https://www.postgresql.org/docs/17/monitoring-stats.html)
- 앞 글: [Aurora MySQL Failover](/aurora-mysql-failover/)
- 이 글의 [스크립트와 원자료](/assets/data/aurora-cold-cache/README.md)
