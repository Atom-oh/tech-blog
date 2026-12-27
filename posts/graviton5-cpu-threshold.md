---
title: "Graviton5 서버와 CPU 85% 확장 기준의 조건"
date: 2026-12-26
updated: 2026-12-27
order: 25
description: "새 Graviton으로 바꾸면 오토스케일링의 CPU 기준을 85%까지 올려도 될까요? m7g, m8g, m9g, m7i에 같은 PostgreSQL과 웹 부하를 걸어 처리량, 달러당 처리량, CPU별 지연을 서울 리전에서 재고, 내 부하로 기준을 정하는 방법을 정리했습니다."
tags: aws, ec2, graviton, autoscaling, performance, reinvent
---

# Graviton5 서버와 CPU 85% 확장 기준의 조건

<p class="lead">오토스케일링의 CPU 기준을 50%로 두면 서버마다 CPU의 절반쯤이 늘 비고, 85%로 두면 새 서버가 응답하기 전에 요청이 대기열에 쌓일 수 있습니다. <strong>어디까지 올려도 되는지는 사용률별 지연과 새 서버가 뜨는 시간이 정합니다.</strong> re:Invent 2026에서 AWS는 Graviton이라면 85~90%까지 기다려도 된다고 했습니다. 정말 그런지 2026년 12월 26일 서울 리전에서 쟀습니다.</p>

<div class="callout"><strong>먼저 결론: 기준은 85%가 아니라 재서 정하는 값입니다</strong>같은 크기에서 Graviton5(m9g)는 Graviton4(m8g)보다 웹 33%, PostgreSQL 읽기 35%를 더 처리했고, CPU 80%까지는 같은 사용률에서 m7i보다 지연도 낮았습니다. 그런데 CPU 85%에서 시작해 요청이 분당 5%씩 늘자 m9g의 p99(가장 느린 1%의 응답 시간)는 2분 안팎에 두 배가 되고 <b>4분쯤 100ms를 넘었습니다.</b> 1분 지표로는 새 서버가 답하기까지 약 5분이 걸렸으니 늦습니다. p99 한도를 10ms로 잡고 계산한 m9g의 기준은 <b>1분 지표면 65%, 10초 지표면 75%</b>였습니다. 내 서비스의 값은 <a href="#pick">7장</a>의 명령으로 구하세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [CPU 기준과 새 서버의 시작 시간](#shop)
2. [vCPU와 물리 코어](#core)
3. [실험과 부하 생성기 점검](#setup)
4. [결과: 처리량과 가격](#throughput)
5. [결과: CPU 사용률과 지연](#latency)
6. [새 서버를 기다리는 시간](#wait)
7. [내 서비스의 기준 정하기](#pick)
8. [85%를 그대로 쓰면 안 되는 때](#not)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="shop">1. CPU 기준과 새 서버의 시작 시간</h2>

<figure class="diagram" id="fig-shop">
  <a href="/assets/graviton-shop.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/graviton-shop-mobile.svg" width="360" height="744">
    <img class="graviton-figure" src="/assets/graviton-shop.svg" width="960" height="462" loading="lazy" alt="서버의 CPU를 열 칸으로 나눈 개념도다. 왼쪽은 확장 기준이 50%라서 다섯 칸이 찼을 때 새 서버를 요청한다. 대기하는 요청은 없지만 CPU 절반이 늘 비어 있다. 오른쪽은 기준이 90%라서 아홉 칸이 찼을 때 요청한다. 비는 CPU는 적지만 새 서버가 응답하기 전에 부하가 더 늘면 요청이 대기열에 쌓인다. 정할 것은 두 가지다. CPU 사용률이 몇 %일 때까지 지연이 늘지 않는가, 새 서버가 응답할 때까지 부하가 얼마나 느는가.">
  </picture></a>
  <figcaption>이 글이 답할 두 질문입니다. <a href="/assets/graviton-shop.svg">데스크톱 그림 확대</a> · <a href="/assets/graviton-shop-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

먼저 말을 맞춥니다.

- **오토스케일링**: 바쁘면 서버를 늘리고 한가하면 줄이는 기능. AWS에서는 Auto Scaling 그룹이 맡습니다
- **CPU 기준(목표값)**: "평균 CPU를 이 정도로 유지하라"는 숫자. 넘으면 서버를 늘립니다
- **p50, p99**: 요청 100개를 빠른 순서로 세웠을 때 50번째와 99번째의 응답 시간. p99가 10ms면 요청 100개 중 99개는 10ms 안에 응답을 받습니다
- **중앙값**: 여러 번 잰 값을 크기 순서로 세웠을 때 가운데 값

CPU 기준이 낮으면 노는 서버에 돈을 내고, 높으면 새 서버가 뜨기 전에 느려집니다. 그래서 둘을 재야 합니다. **몇 %까지 차도 느려지지 않는가**, **새 서버가 답할 때까지 요청이 얼마나 느는가**입니다.

<h2 id="core">2. vCPU와 물리 코어</h2>

AWS의 [CMP358 발표](https://youtu.be/vXMzY7Bjr34)는 확장 기준에 대해 이렇게 말했습니다.

> I've seen customers that they would start to scale at around 45, 50% CPU utilization. Go back and tweak those to where they don't start to worry about scaling until they hit 85, 90% CPU utilization.
>
> 45~50%에서 확장을 시작하는 고객을 봤습니다. 85~90%가 될 때까지는 확장을 걱정하지 않도록 고치세요.

근거는 코어입니다. EC2의 **vCPU**는 서버 크기를 세는 단위인데, 뜻이 서버마다 다릅니다. m7i 같은 인텔 서버의 vCPU는 물리 코어 하나를 둘이 나눠 쓰는 **스레드**입니다(SMT, 하이퍼스레딩). [Graviton의 vCPU는 물리 코어 하나](https://aws.amazon.com/ec2/graviton/getting-started/)입니다. x86이 모두 그런 것은 아니어서, AMD의 M7a처럼 [vCPU가 코어 하나인 x86 서버](https://aws.amazon.com/ec2/instance-types/m7a/)도 있습니다. 내 서버는 이렇게 확인합니다.

```text
$ lscpu | grep 'Thread(s) per core'
Thread(s) per core:  2        ← m7i.xlarge
Thread(s) per core:  1        ← m9g.xlarge
```

<figure class="diagram" id="fig-cores">
  <a href="/assets/graviton-cores.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/graviton-cores-mobile.svg" width="360" height="872">
    <img class="graviton-figure" src="/assets/graviton-cores.svg" width="960" height="496" loading="lazy" alt="m7i.xlarge는 물리 코어 2개에 vCPU가 두 개씩 붙는다. m9g.xlarge는 코어 4개에 vCPU가 하나씩이다. vCPU 하나의 일을 1이라 하면 m7i에서 같은 코어의 vCPU 둘은 1.28, 다른 코어의 둘은 1.98. m9g의 둘은 2.00. CPU 50%일 때 이미 쓰고 있는 최대 처리량의 비율은 웹에서 m7i 52%, m9g 47%, PostgreSQL에서 m7i 57%, m9g 50%.">
  </picture></a>
  <figcaption>막대는 서버 5대씩의 중앙값, 아래 숫자는 웹 3대씩, PostgreSQL 5대씩의 중앙값입니다. <a href="/assets/graviton-cores.svg">데스크톱 그림 확대</a> · <a href="/assets/graviton-cores-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

같은 코어의 vCPU 둘을 함께 쓰니 일은 두 배가 아니라 **1.28배**였습니다. 그래서 m7i의 CPU 50%는 "절반 남았다"는 뜻이 아닐 수 있습니다. PostgreSQL에서 m7i는 CPU 50%일 때 이미 최대 처리량의 57%를 쓰고 있었고, m9g는 50%였습니다. 비교용으로 코어가 4개인 m7i.2xlarge의 스레드를 코어당 1개로 줄여 vCPU를 4개로 맞춘 서버(3대)도 50%였습니다. 메모리와 가격이 다른 서버라 딱 떨어지는 증거는 아니지만, 차이는 스레드에서 왔을 가능성이 큽니다.

### 1.28배는 어떻게 쟀나

서버가 켜질 때 웹 부하와 같은 계산을 4초 동안 되풀이하는 프로그램을 `taskset`으로 정해진 vCPU에 묶어 돌렸습니다. vCPU 하나, **같은 코어의 vCPU 둘**, 서로 다른 코어의 vCPU 둘을 세 번씩 견줍니다. 어느 vCPU가 같은 코어인지는 리눅스가 알려 줍니다.

```bash
S=$(cat /sys/devices/system/cpu/cpu0/topology/thread_siblings_list | tr ',-' '  '); SIB=$(echo $S | awk '{print $2}'); OTHER=1; [ "$SIB" = 1 ] && OTHER=2
pair(){ local p=(); for c in $1; do taskset -c $c /opt/loadlab bench -t 4s > /tmp/b$c & p+=($!); done; wait "${p[@]}"; local s=0; for c in $1; do s=$((s + $(cat /tmp/b$c))); done; echo "$s"; }
```

m7i.xlarge 5대에서 같은 코어의 둘은 1.26~1.29배, 다른 코어의 둘은 1.97~2.00배였습니다. m9g는 vCPU마다 코어가 따로라 둘을 쓰면 2.00배입니다.

이 값으로 "CPU 50%는 최대의 몇 %인가"를 어림할 수 있습니다. 코어 하나의 최대를 1.28이라고 하면 스레드 하나만 돌 때는 1입니다.

- 일이 코어마다 스레드 하나씩에 완벽하게 나뉘면: 1 ÷ 1.28 = **78%**를 이미 씀
- 스레드마다 절반의 확률로 아무렇게나 바쁘면: (0.5 × 1 + 0.25 × 1.28) ÷ 1.28 = **64%**

측정 전의 예상 60~70%는 이런 계산과 비슷한 범위입니다. 그런데 실제는 PostgreSQL 57%, 웹 52%로 더 낮았습니다. `taskset` 시험은 같은 계산을 쉬지 않고 돌린 것이라, 네트워크를 오가며 자주 깨고 자는 실제 부하와는 조건이 다릅니다. 어느 차이가 원인인지는 확인하지 못했습니다. **이론값으로 기준을 정하지 말고 요청 수로 재야 하는 까닭**입니다.

### 예상과 견주면

다만 **제 예상보다 작은 차이입니다.** 저는 m7i가 60~70%를 쓰고 있을 것이라고 [측정 전에 적었습니다](/assets/data/graviton5-cpu-threshold/plan.md). 웹에서는 52%와 47%로 더 가까웠습니다.

<div class="callout"><strong>확인 문제 1</strong>m7i 서버의 CPU가 50%입니다. 요청이 두 배로 늘어도 버틸까요?
<details><summary>답 보기</summary>버티지 못한다고 봐야 합니다. PostgreSQL 실험에서는 이미 최대의 57%를 쓰고 있어 1.7배쯤이 끝이었습니다. 게다가 최대에 가까워지면 처리는 되더라도 지연이 먼저 나빠집니다.</details></div>

<h2 id="setup">3. 실험과 부하 생성기 점검</h2>

| 항목 | 내용 |
|---|---|
| 서버 | m7g, m8g, m9g, m7i의 xlarge(vCPU 4개, 메모리 16GiB). 종류마다 **새 서버 5대**. 스레드의 영향을 볼 m7i.2xlarge(코어당 스레드 1개) 3대 |
| 웹 | 주문 목록을 정렬하고 JSON으로 만들어 압축하는 Go 프로그램 |
| PostgreSQL 18.7 | 500만 행을 메모리에 올리고 한 건 조회와 2,000행 집계. **읽기만** |
| 부하 생성기 | 서버마다 따로 둔 c7g.xlarge. 같은 배치 그룹에 두어 네트워크 거리를 맞춤 |

서버 종류는 동시에 재고, 부하와 CPU 단계의 순서는 섞었습니다.

### 한 대를 재는 순서

[measure.py](/assets/data/graviton5-cpu-threshold/scripts/measure.py)는 서버 한 대를 이 순서로 잽니다.

1. **최대 처리량**: 연결 64개가 답을 받자마자 다음 요청을 보내게 해(닫힌 루프) 25초씩 세 번. 가운데 값을 씁니다. 연결 16개로도 한 번 재서 연결 수가 결과를 정하지 않는지 봅니다.
2. **보정**: 최대의 35, 65, 88%를 보내 CPU를 재고, "CPU 몇 %를 만들려면 초당 몇 개"인지 선으로 잇습니다.
3. **단계**: 50, 60, 70, 80, 85, 90, 95%를 **섞은 순서로** 열린 루프로 보냅니다. 10초 데운 뒤 60초를 잽니다. 웹은 처음에 CloudWatch의 1분이 통째로 들어가게 110초로 쟀지만, 아래에서 설명할 부하 생성기의 결함 때문에 버리고 60초로 다시 쟀습니다. 이 글의 웹 지연은 다시 잰 값입니다.
4. **넘침과 증가**(웹만): 최대의 1.1배, 그리고 50, 70, 85%에서 시작해 분당 5%씩 5분 동안 늘리기.

가로축의 CPU는 겨냥한 값이 아니라 `/proc/stat`을 앞뒤로 읽어 구한 값입니다. 전체에서 idle과 iowait를 뺍니다.

```python
pct = {k: 100 * (sum(v) - v[3] - v[4]) / max(1, sum(v)) for k, v in d.items()}
```

버리는 규칙도 측정 전에 정했습니다. 최대일 때 서버 CPU가 95%에 못 미치거나 iowait가 2%를 넘으면 CPU가 먼저 막힌 것이 아니므로 처리량 비교에서 뺍니다. 생성기 쪽 규칙은 [아래](#generator)에 있습니다. 비교할 때는 두 종류의 최소~최대가 **겹치지 않을 때만** 어느 쪽이 빠르다고 적었습니다.

### 정한 시각에 보내기

<figure class="diagram" id="fig-openloop">
  <a href="/assets/graviton-openloop.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/graviton-openloop-mobile.svg" width="360" height="748">
    <img class="graviton-figure" src="/assets/graviton-openloop.svg" width="960" height="434" loading="lazy" alt="답을 받아야 다음을 보내는 방식은 서버가 느려지면 요청도 줄어든다. 정한 시각에 보내는 방식은 서버가 느려져도 계속 보내므로 밀린 시간이 지연에 드러난다. 한계에 이른 m9g에서 앞의 방식은 p99 26ms, 한계보다 10% 많이 보낸 뒤의 방식은 p99 3.5초.">
  </picture></a>
  <figcaption>막대 그림은 원리를 그린 것이고, 아래 숫자는 m9g 3대의 중앙값입니다. <a href="/assets/graviton-openloop.svg">데스크톱 그림 확대</a> · <a href="/assets/graviton-openloop-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

답을 받아야 다음 요청을 보내는 도구로 재면, 서버가 느려질 때 요청도 함께 줄어 느린 순간이 가려집니다. 실제 사용자의 요청은 앞 요청의 응답과 상관없이 들어옵니다. 그래서 지연은 **정한 시각에 보내고, 보내기로 한 시각부터** 쟀습니다.

도착 간격은 일정하지 않고 지수 분포에서 뽑습니다(포아송 도착). 사용자들이 서로 상의하지 않고 들어올 때의 모습에 가깝습니다. 간격이 일정하면 요청이 겹치는 순간이 적어 p99가 좋게 나올 수 있습니다. [load.go](/assets/data/graviton5-cpu-threshold/scripts/loadlab/load.go)의 핵심입니다.

```go
next += rand.ExpFloat64() / r
…
if d := next - at(); d > 0 {
	ts := syscall.NsecToTimespec(int64(d * 1e9))
	syscall.Nanosleep(&ts, nil)
}
…
go func(sched float64) {
	defer in.Done()
	sent := at()
	call()
	s := sample{sched, sent, at()}
```

보내는 스레드는 요청마다 고루틴을 새로 띄우고 바로 다음 시각을 기다리므로, 답이 늦어도 다음 요청이 밀리지 않습니다. 지연은 `end - sched`, 생성기가 늦은 시간은 `sent - sched`입니다. **두 값을 따로 남겨야** 느린 것이 서버인지 생성기인지 가릴 수 있습니다.

<h3 id="generator">부하 생성기부터 의심하기</h3>

부하 생성기가 느리면 서버가 느린 것처럼 보입니다. 그래서 미리 규칙을 정했습니다. 생성기의 가장 바쁜 vCPU가 90%를 넘거나, 요청이 제시각보다 1ms 넘게 늦게 나가면(p99) 그 값을 버린다는 것입니다(늦음은 CPU 90% 이하 단계에만 적용). 이 규칙이 **제 도구의 결함을 잡았습니다.**

| m9g, 웹, CPU 50% (3대) | 고치기 전 | 고친 뒤 |
|---|---|---|
| 부하 생성기의 가장 바쁜 vCPU | 9~12% | 11~12% |
| 요청이 늦게 나간 시간 p99 | 1.8~2.3ms | 0.1ms |
| 서버의 지연으로 보인 p99 | **5.3~5.7ms** | **2.6ms** |

생성기의 CPU는 한가했습니다. 요청을 보내는 스레드가 잠든 동안 Go의 실행 자리를 붙잡고 있어서, 새 요청이 자리를 기다린 것이었습니다.

고친 것은 한 줄입니다.

```go
// With one P per vCPU, a sender asleep in nanosleep keeps its P for a while, and the request it just started waits
// for a free one: 1 to 3 ms late at p99 on a generator that was 80% idle. More Ps than sleeping threads fixes it.
runtime.GOMAXPROCS(32)
```

Go는 고루틴을 실행할 자리(P)를 기본으로 vCPU 수만큼, 여기서는 4개 둡니다. 보내는 스레드도 4개입니다. 넷이 `Nanosleep`으로 잠든 채 자리를 쥐고 있으면 방금 만든 요청의 고루틴이 들어갈 자리가 없습니다. 자리를 32개로 늘리니 잠든 스레드 4개가 자리를 쥐어도 남는 자리가 생겼습니다. CPU를 더 준 것이 아니어서 CPU 사용률은 거의 그대로입니다.

고친 뒤 웹의 지연은 m7i와 m9g **3대씩**만 처음부터 다시 쟀고, 고치기 전 값은 모두 버렸습니다. 최대 처리량과 PostgreSQL의 측정은 이 결함과 무관합니다. **"생성기의 CPU가 남는다"만으로는 부족합니다. 제시각에 나갔는지도 재세요.**

측정 중에 계정의 관리 도구가 에이전트를 설치하고 보안 검사를 하면서 p99가 수백 ms로 튀기도 했습니다. 이런 명령과 겹친 단계는 값이 멀쩡해도 모두 뺐습니다. 새로 뜬 서버는 처음 몇 분이 평소와 다를 수 있다는 뜻이기도 합니다.

<h2 id="throughput">4. 결과: 처리량과 가격</h2>

<figure class="diagram" id="fig-generations">
  <a href="/assets/graviton-generations.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/graviton-generations-mobile.svg" width="360" height="760">
    <img class="graviton-figure" src="/assets/graviton-generations.svg" width="960" height="440" loading="lazy" alt="웹: m7g (Graviton3) 초당 5,465개(최소 5,351, 최대 5,514), 1달러에 0.98억 개, m8g (Graviton4) 초당 6,684개(최소 6,595, 최대 6,919), 1달러에 1.09억 개, m9g (Graviton5) 초당 8,860개(최소 8,635, 최대 9,120), 1달러에 1.33억 개, m7i (Intel) 초당 4,079개(최소 3,841, 최대 4,718), 1달러에 0.59억 개. PostgreSQL 읽기: m7g (Graviton3) 초당 7,715개(최소 7,374, 최대 7,890), 1달러에 1.38억 개, m8g (Graviton4) 초당 10,849개(최소 10,579, 최대 11,440), 1달러에 1.77억 개, m9g (Graviton5) 초당 14,683개(최소 14,546, 최대 14,795), 1달러에 2.20억 개, m7i (Intel) 초당 8,014개(최소 7,562, 최대 9,221), 1달러에 1.16억 개.">
  </picture></a>
  <figcaption>1달러에 처리한 양은 서울 리전의 온디맨드 가격으로 계산했습니다. <a href="/assets/graviton-generations.svg">데스크톱 그림 확대</a> · <a href="/assets/graviton-generations-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 최대 처리량 | m8g → m9g | 1달러당 | AWS의 발표(m8g 대비) |
|---|---|---|---|
| 웹 | **+33%** | +22% | 최대 35% |
| PostgreSQL 읽기 | **+35%** | +24% | 최대 30% |

AWS는 [M9g를 정식 출시하며](https://aws.amazon.com/about-aws/whats-new/2026/06/ec2-m9g-m9gd-instances-graviton5-processors-available/) Graviton4보다 컴퓨팅 성능은 최대 25%, 데이터베이스는 최대 30%, 웹은 최대 35% 좋다고 밝혔습니다. 이 25%에 대해 발표자는 "25~46%의 향상을 봤지만 과장하고 싶지 않아 최대 25%라고 부른다"고 했습니다(CMP358). 우리 값도 25~46% 안에 있지만, PostgreSQL은 "데이터베이스 최대 30%"보다 높습니다. 메모리에서 읽기만 한 부하라 그럴 수 있습니다. 부하가 다르니 AWS의 숫자를 확인하거나 반박한 것은 아닙니다.

m9g는 m8g보다 9% 비싸서(시간당 0.24056달러와 0.22068달러) 1달러당 차이는 더 작습니다. Graviton 세 세대는 서버 5대의 값이 서로 겹치지 않아 순서가 분명합니다. m9g는 m7i보다 웹 2.2배, PostgreSQL 1.8배였고 이것도 겹치지 않았습니다. PostgreSQL에서 m7i와 m7g는 값이 겹쳐 어느 쪽이 빠르다고 말할 수 없습니다. **m7i는 서버마다 편차도 컸습니다.** 같은 CPU 모델인데 웹의 최댓값이 최솟값보다 23% 높았습니다(m9g는 6%). 한 대만 재고 비교하면 틀릴 수 있습니다.

M9g는 AWS의 격리 엔진인 Nitro Isolation Engine을 처음 쓰는 인스턴스이기도 한데, 이 글에서는 성능만 다룹니다.

<h2 id="latency">5. 결과: CPU 사용률과 지연</h2>

<figure class="diagram" id="fig-latency">
  <a href="/assets/graviton-latency.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/graviton-latency-mobile.svg" width="360" height="732">
    <img class="graviton-figure" src="/assets/graviton-latency.svg" width="960" height="444" loading="lazy" alt="웹, m7i (Intel): CPU 49%에서 4.6ms, CPU 59%에서 6.2ms, CPU 69%에서 8.4ms, CPU 80%에서 14.0ms, CPU 85%에서 16.7ms, CPU 91%에서 24.2ms, CPU 95%에서 45.8ms. 웹, m9g (Graviton5): CPU 50%에서 2.6ms, CPU 60%에서 3.8ms, CPU 70%에서 5.9ms, CPU 80%에서 9.3ms, CPU 85%에서 11.0ms, CPU 90%에서 13.4ms, CPU 96%에서 20.5ms. PostgreSQL 읽기, m7i (Intel): CPU 48%에서 1.3ms, CPU 57%에서 1.5ms, CPU 67%에서 2.0ms, CPU 77%에서 2.7ms, CPU 82%에서 3.5ms, CPU 88%에서 4.5ms, CPU 94%에서 13.4ms. PostgreSQL 읽기, m9g (Graviton5): CPU 49%에서 0.9ms, CPU 59%에서 1.0ms, CPU 68%에서 1.2ms, CPU 78%에서 1.6ms, CPU 83%에서 2.0ms, CPU 88%에서 2.4ms, CPU 94%에서 5.4ms.">
  </picture></a>
  <figcaption>가로축은 서버 안에서 잰 실제 CPU 사용률입니다. 띠가 그림 위로 넘친 곳은 한 대가 튀었거나, 95%처럼 모두 느려진 단계입니다. <a href="/assets/graviton-latency.svg">데스크톱 그림 확대</a> · <a href="/assets/graviton-latency-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 웹의 p99(3대의 중앙값) | CPU 50% | 70% | 85% | 90% |
|---|---|---|---|---|
| m7i | 4.6ms | 8.4ms | 16.7ms | 24.2ms |
| m9g | **2.6ms** | **5.9ms** | 11.0ms | 13.4ms |
| p50: m7i / m9g | 0.8 / 0.5ms | 0.9 / 0.6ms | 1.6 / 1.0ms | 2.2 / 1.4ms |

열은 겨냥한 CPU이고, m7i 한 대는 70%와 85% 단계에서 실제로 63%와 78%였습니다.

**CPU 80%까지는** m9g가 더 많은 요청을 처리하면서도 더 빨랐습니다. 웹의 85% 이상에서는 두 종류의 값이 서로 겹쳐, 중앙값은 m9g가 낮아도 **어느 쪽이 빠르다고 말할 수 없습니다.** PostgreSQL에서는 95%까지 m9g가 더 빨랐습니다.

그리고 m9g도 **85%까지 평평하지는 않았습니다.** p99가 50%에서 85%로 가는 동안 4배가 됐습니다. 웹의 85% 이상에서는 두 종류 모두 어떤 단계에서 한 대의 p99가 50~100ms로 튀었고, 원인은 찾지 못했습니다.

그러니 "몇 %까지 괜찮나"는 한도를 정해야 답할 수 있습니다. 아래는 서버마다 한도를 지킨 가장 높은 단계의 실제 CPU입니다.

| 웹의 p99 한도 | m7i(3대) | m9g(3대) |
|---|---|---|
| 5ms | 48~49%, 1대는 51%에서 이미 넘김 | **60~61%** |
| 10ms | 61~69% | **80%** |
| 20ms | 78~86% | 85~90% |

한도가 5ms나 10ms면 m9g를 더 바쁘게 쓸 수 있었습니다. 20ms에서는 두 종류의 값이 겹쳐 차이를 말할 수 없습니다. "Graviton은 더 뜨겁게 돌려도 된다"는 말의 방향은 맞았습니다. 그러나 **85%가 통하는 것은 한도가 넉넉할 때뿐**이었습니다. m9g 3대의 p99가 85%에서 10.8~12.3ms였으니 한도가 13ms는 되어야 합니다.

미리 정해 둔 다른 잣대도 적어 둡니다. "자기 50% 때 p99의 2배까지"로 보면 웹에서 m9g는 60%, m7i는 60~70%로 **m9g가 더 높지 않습니다.** m9g는 출발점이 워낙 낮아 2배에도 빨리 닿기 때문입니다. 사용자가 느끼는 것은 배수가 아니라 밀리초이므로, 기준은 절대 한도로 정하세요.

<div class="callout"><strong>확인 문제 2</strong>모니터링 화면에 p50이 1ms로 나옵니다. CPU 85%까지 올려도 될까요?
<details><summary>답 보기</summary>p50만으로는 알 수 없습니다. m9g의 CPU 85%에서 p50은 1.0ms, 평균은 2ms 가까이였지만 p99는 11ms였습니다. 요청 100개 중 가장 느린 1개는 중앙값의 열 배 넘게 걸린 셈입니다. p99와 한도를 견줘야 합니다.</details></div>

<h2 id="wait">6. 새 서버를 기다리는 시간</h2>

버틸 수 있는 CPU를 그대로 확장 기준으로 쓰면 안 됩니다. 기준을 넘은 뒤에도 새 서버가 답할 때까지 요청은 계속 늘어나기 때문입니다. m9g 1대에 기준을 넘는 부하를 걸고, 새 서버가 첫 응답을 줄 때까지 쟀습니다. 기준은 50%, 부하는 CPU 80%대 초반(추정)이고, 첫 응답은 로드 밸런서 없이 새 서버에 직접 물어 확인했습니다.

<figure class="diagram" id="fig-wait">
  <a href="/assets/graviton-wait.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/graviton-wait-mobile.svg" width="360" height="498">
    <img class="graviton-figure" src="/assets/graviton-wait.svg" width="960" height="316" loading="lazy" alt="지표마다 3회 잰 중앙값. 1분 지표: 부하 시작 4분 44초 뒤 경보, 5분 4초 뒤 새 서버의 첫 응답. 10초 지표: 부하 시작 58초 뒤 경보, 1분 12초 뒤 새 서버의 첫 응답. 요청이 분당 5%씩 5분 동안 늘 때 m9g의 p99: CPU 50%에서 시작하면 2.6ms에서 마지막 1분 최대 4.1ms, CPU 70%에서 시작하면 6.5ms에서 마지막 1분 최대 11.1ms, CPU 85%에서 시작하면 12.1ms에서 마지막 1분 최대 1.6초.">
  </picture></a>
  <figcaption>왼쪽은 지표마다 3회 잰 시간의 중앙값입니다. 오른쪽은 처음 1분의 p99(중앙값)와 마지막 1분에서 가장 높은 10초의 p99입니다. m9g 3대의 중앙값입니다. <a href="/assets/graviton-wait.svg">데스크톱 그림 확대</a> · <a href="/assets/graviton-wait-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

기다린 시간의 대부분은 서버를 켜는 시간이 아니라 **알아채는 시간**이었습니다. 목표 추적 정책이 만든 경보는 1분 지표가 세 번 잇달아 기준을 넘어야 울립니다. 2026년 11월에 나온 [10초 CPU 지표](https://aws.amazon.com/about-aws/whats-new/2026/11/ec2-performance-status-checks/)로 바꾸자 세 번이 30초가 되어, 첫 응답까지의 중앙값이 **5분 4초에서 1분 12초로** 줄었습니다(3회씩, 범위는 4분 42초~5분 11초와 71~77초).

그동안 요청이 분당 5%씩 는다면 어떻게 될까요?

- **CPU 70%에서 시작**: m9g는 5분 뒤에도 p99가 11ms 안팎. m7i는 13~23ms
- **CPU 85%에서 시작**: 6대 모두 90~150초 사이에 p99가 처음의 2배를 넘었고, m9g는 5분 뒤 0.4~1.9초까지 치솟음

즉 85%에서 시작해 5분을 기다리면 늦습니다. 75초 만에 새 서버가 온다면 p99가 두 배가 되기 전입니다. 다만 이것은 두 실험을 이어 붙인 **추정**입니다. 요청이 느는 도중에 서버를 늘려 보지는 않았고, 부하가 기준을 조금만 넘으면 알아채는 시간이 더 길 수 있습니다. 실험의 웹 서버는 실행 파일 하나라, 경보가 울린 뒤 12~20초 만에 답했습니다. 여러분의 앱이 뜨는 데 3분이 걸리면 그만큼 더해야 합니다.

### 85%에서 시작하면 왜 5분을 못 버티나

최대 처리량을 알면 언제 넘치는지 계산할 수 있습니다. 웹에서 m9g는 CPU 85%일 때 최대의 84%를, m7i는 86%를 쓰고 있었습니다. 요청이 시작값의 5%씩 매분 늘면 다음과 같습니다.

| 시작 | 5분 뒤의 요청(최대 대비) | 최대에 닿는 때 |
|---|---|---|
| m9g, CPU 85% | 0.84 × 1.25 = **105%** | 약 3.8분 |
| m7i, CPU 85% | 0.86 × 1.25 = **107%** | 약 3.3분 |
| m9g, CPU 70% | 0.675 × 1.25 = 84% | 닿지 않음 |
| m7i, CPU 70% | 0.72 × 1.25 = 90% | 닿지 않음 |

최대를 넘긴 뒤에는 처리하지 못한 요청이 매초 쌓입니다. 그래서 지연이 조금 나빠지는 데서 그치지 않고 시간에 비례해 늘어납니다. m9g의 마지막 1분 p99가 0.4~1.9초까지 치솟은 것이 이 구간입니다. 최대에 닿기 **전**인 90~150초에 이미 p99가 두 배가 된 것도 5장의 곡선과 맞습니다. 150초면 요청이 12.5% 늘어 최대의 94%이고, 5장에서 그 근처인 CPU 95% 단계의 p99는 85% 단계의 약 두 배였습니다.

70%에서 시작한 m9g는 5분 뒤 최대의 84%, 즉 CPU 85% 단계와 같은 자리에 옵니다. 5분 뒤 p99가 11ms 안팎이었던 것과 5장의 85%에서 11.0ms가 나온 것이 같은 이야기입니다. 이렇게 **단계별 측정만 있으면 요청이 늘 때의 지연도 미리 짚을 수 있습니다.**

### 경보가 울리기까지

목표 추적 정책은 경보 두 개를 스스로 만듭니다. 이 실험에서 만들어진 것을 조회한 값입니다(목표 50%).

| 지표 | 늘리는 경보 | 줄이는 경보 |
|---|---|---|
| 1분 | 50%를 넘은 60초 구간 **3번** | 45%보다 낮은 60초 구간 15번 |
| 10초 | 50%를 넘은 10초 구간 **3번** | 45%보다 낮은 10초 구간 45번 |

세 번 이어지는 데만 180초와 30초가 듭니다. 실제로 부하를 건 때부터 경보까지는 264~293초와 57~60초였습니다. 나머지 84~113초와 27~30초가 구간의 시작을 맞추느라 든 것인지 지표가 늦게 도착한 것인지는 나눠 재지 않았습니다. 경보에서 새 서버의 첫 응답까지는 12~20초였습니다. 1분 지표를 쓰면 서버를 아무리 빨리 띄워도 경보까지의 시간이 남습니다. 적어도 180초이고, 세 번의 시험에서는 모두 4분이 넘었습니다.

줄이는 쪽은 일부러 느립니다. 10초 지표를 써도 7분 30초 동안 낮아야 줄입니다. 새 서버가 뜬 뒤의 동작도 알아 두세요([목표 추적 문서](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html)).

- **데우는 동안(instance warmup)의 새 서버는 평균 CPU에 들어가지 않습니다.** 그동안 줄이기도 막힙니다. 이 값은 기본으로 켜져 있지 않고, 없으면 기본 쿨다운 값을 씁니다. 이 실험은 60초로 뒀습니다. 앱이 뜨는 시간보다 짧으면 아직 한가하거나 켜지느라 바쁜 서버의 CPU가 평균을 흔듭니다.
- **지표가 비면 확장도 멈춥니다.** 경보가 `INSUFFICIENT_DATA`가 되고 새 값이 들어올 때까지 늘리지도 줄이지도 않습니다. 아래의 이름 문제가 바로 이 상태입니다.
- **서버 수는 올림합니다.** 1.5대가 필요하면 2대를 늘립니다. 서버가 몇 대뿐인 그룹은 목표보다 한참 낮은 CPU에 머물 수 있습니다.

### 10초 지표 켜기

10초 지표는 저절로 나오지 않습니다. **지표 묶음(metric category)**을 만들어 서버에 붙이고, 정책에서 고해상도 지표를 고릅니다.

```bash
# 1. 지표 묶음 만들기. 출력에 나오는 mc-... 값을 적어 둔다
aws ec2 create-metric-category --metrics CPUUtilization10Sec

# 2. 시작 템플릿(launch template)의 데이터에 넣기
#    "Monitoring": {"Enabled": true, "MetricCategoryIds": ["mc-..."]}
#    이미 켜져 있는 서버에는 따로 붙인다
aws ec2 monitor-instances --instance-ids i-... --metric-category-ids mc-...

# 3. 확장 정책
aws autoscaling put-scaling-policy --auto-scaling-group-name my-asg \
  --policy-name cpu --policy-type TargetTrackingScaling \
  --target-tracking-configuration '{
    "PredefinedMetricSpecification":
      {"PredefinedMetricType": "ASGAverageCPUUtilizationHighResolution"},
    "TargetValue": 75}'
```

실험에서는 `TargetValue`에 50을 넣었습니다. 켜져 있는 서버에 붙이는 명령은 [문서](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/manage-detailed-monitoring.html)의 방법이고 직접 실행하지는 않았습니다. 빠뜨리면 기존 서버의 값이 정책에 들어오지 않습니다. 여러분은 7장에서 구한 값을 넣으세요.

**이름을 조심하세요.** 같은 값을 `instance.cpu.utilization`이라는 이름으로도 고를 수 있는데, 이것은 OpenTelemetry용입니다. 처음에 이것을 골랐더니 정책은 오류 없이 만들어졌지만 경보가 `INSUFFICIENT_DATA`(값 없음)에 머물렀습니다. 3분 넘게 서버가 늘지 않았습니다. 정책을 만든 뒤에는 경보 상태를 꼭 보세요.

```bash
aws cloudwatch describe-alarms --alarm-name-prefix TargetTracking-my-asg \
  --query 'MetricAlarms[].[MetricName,StateValue]' --output text
```

상세 모니터링, 추가 지표, 고해상도 경보에는 [CloudWatch 요금](https://aws.amazon.com/cloudwatch/pricing/)이 붙습니다.

<h2 id="pick">7. 내 서비스의 기준 정하기</h2>

순서는 네 단계입니다.

1. p99 한도를 정합니다. 예: 10ms
2. CPU를 50%부터 95%까지 올리며 p99를 재고, 한도를 지킨 가장 높은 **요청 수**를 찾습니다
3. 새 서버가 답할 때까지 늘어날 비율로 나눕니다. **요청 수 ÷ (1 + 분당 증가율 × 기다리는 분)**
4. 그 요청 수일 때의 CPU 사용률이 확장 기준입니다

CPU가 아니라 요청 수로 나누는 이유는 2장에서 봤습니다. CPU 사용률과 실제로 쓴 힘이 꼭 비례하지 않기 때문입니다.

측정할 서버와 부하 생성기를 한 대씩 따로 준비하세요. 최대 처리량까지 밀어붙이므로 **운영 중인 서버에는 하지 마세요.** 준비 방법은 [README](/assets/data/graviton5-cpu-threshold/README.md)에 있습니다.

```bash
# 측정할 서버: CPU 사용률을 HTTP로 돌려주는 엔드포인트. 9101 포트는 부하 생성기에만 연다
./loadlab/loadlab stat -addr :9101

# 부하 생성기: 약 11분
python3 measure.py --url 'http://<서버>:8080/orders?start=1&n=300' \
  --stat http://<서버>:9101/stat --out mine.jsonl --no-align
python3 pick-target.py mine.jsonl --p99-ms 10 --ready-min 5 --growth 5
```

m9g 1대에서 실제로 실행한 결과입니다. 4~6장보다 가벼운 요청 하나를 되풀이해서 숫자가 다릅니다.

```text
지연 한도를 지킨 가장 높은 단계: 초당 13,754개, CPU 85%, p99 9.6ms
그 전에 시작해야 하는 지점(새 서버를 기다리는 5분 동안 분당 5%씩 늘어남): 초당 11,003개
확장 기준: CPU 69%
```

계산은 [pick-target.py](/assets/data/graviton5-cpu-threshold/scripts/pick-target.py)의 몇 줄입니다.

```python
for r in rows:                    # stop at the first step over the limit; a later lucky step does not count
    if r["p99_ms"] > limit or r["errors"]: break
    ok = r
…
grow = ok["offered_rps"] / (1 + growth / 100 * ready); lose = ok["offered_rps"] * (servers - 1) / servers if servers else float("inf")
rate = min(grow, lose)
```

낮은 단계부터 올라가다가 한도를 처음 넘으면 멈춥니다. 90%가 넘었는데 95%가 우연히 통과해도 치지 않습니다. 요청이 느는 몫과 한 대를 잃는 몫 가운데 더 엄한 쪽을 고르고, 그 요청 수의 CPU는 이웃한 두 단계를 직선으로 이어 구합니다. 위 출력을 손으로 따라가면 이렇습니다.

| 단계 | 초당 요청 | CPU | p99 |
|---|---|---|---|
| 60% | 9,521 | 61.4% | 3.2ms |
| 70% | 11,180 | 70.6% | 5.4ms |
| 80% | 12,888 | 80.2% | 8.9ms |
| 85% | **13,754** | 85.2% | **9.6ms** |
| 90% | 14,590 | 89.9% | 10.9ms, 한도를 넘음 |

13,754 ÷ 1.25 = 11,003이고, 이 값은 60%와 70% 단계 사이에 있습니다. 61.4 + 9.2 × (11,003 − 9,521) ÷ (11,180 − 9,521) ≈ 69.6이라 내림해서 **69%**입니다. 4대 중 1대가 멈추는 조건을 넣으면 13,754 × 3 ÷ 4 = 10,316이 더 작아 기준이 65%로 내려갑니다.

4~6장의 웹 부하(m9g 3대)에 같은 계산을 하면 세 대 모두 65%였고, 10초 지표라면 75%였습니다. **부하가 바뀌면 같은 서버의 기준도 바뀝니다.**

이번에는 위 명령의 출력(가벼운 요청, 1대)에서 조건만 바꿔 봅니다. 마지막 열은 초당 10만 개를 받을 때 필요한 서버 수를 계산한 것입니다.

| 조건 | 확장 기준 | 서버 수(계산) |
|---|---|---|
| p99 10ms, 새 서버까지 5분(1분 지표) | **69%** | 10대 |
| p99 10ms, 새 서버까지 1.3분(10초 지표) | **80%** | 8대 |
| p99 10ms, 1.3분, 4대 중 1대가 멈춰도 버팀 | **65%** | 계산하지 않음(4대일 때의 기준) |
| p99 5ms, 새 서버까지 5분 | **49%** | 14대 |

10초 지표의 1.3분은 6장의 중앙값 1분 12초(1.2분)보다 조금 깁니다. 세 번 중 **가장 오래 걸린 77초**(77 ÷ 60 ≈ 1.28분)에 맞는 값입니다. 기다리는 시간을 짧게 잡으면 기준이 너무 높아지니 느린 쪽을 넣는 편이 안전합니다. 중앙값인 1.2분을 넣어도 이 서버의 기준은 똑같이 80%입니다. 1분 지표에 넣은 5분은 중앙값 5분 4초와 거의 같고, 가장 오래 걸린 때는 5분 11초였습니다.

서버는 그대로인데 기준은 49%에서 80%까지 움직였습니다. **서버를 바꾸지 않아도 지연 한도와 기다리는 시간이 기준을 이만큼 바꿉니다.** 구한 값을 넣은 뒤에는 며칠 동안 p99를 보며 조금씩 올리는 편이 안전합니다.

<div class="callout"><strong>확인 문제 3</strong>측정해 보니 CPU 85%까지 한도를 지켰습니다. 앱이 뜨는 데 4분이 걸리고 10초 지표를 씁니다. 요청은 분당 5%씩 늡니다. 85%를 기준으로 넣어도 될까요?
<details><summary>답 보기</summary>안 됩니다. 알아채는 데 약 1분, 앱이 뜨는 데 4분이면 5분쯤이고 그동안 요청은 25% 늡니다. 요청 수를 1.25로 나누면 기준은 위의 예처럼 69% 근처입니다. 기준을 올리고 싶다면 CPU가 아니라 앱이 뜨는 시간을 줄여야 합니다.</details></div>

<h2 id="not">8. 85%를 그대로 쓰면 안 되는 때</h2>

- **지연 한도가 빠듯할 때.** m9g도 한도가 5ms면 60%에서 멈췄습니다
- **새 서버가 늦게 뜰 때, 요청이 갑자기 몰릴 때.** 정시 이벤트처럼 몇 초 만에 두 배가 되면 어떤 기준으로도 늦습니다. 시간을 정해 미리 늘리세요
- **서버가 몇 대 없을 때.** 2대 중 1대가 멈추면 남은 1대가 두 배를 받습니다. 최대의 절반까지만 써야 버팁니다
- **CPU가 먼저 막히지 않을 때.** 디스크, 네트워크, 데이터베이스 연결, 잠금이 먼저 막히면 CPU가 40%여도 느려집니다. 요청 수나 대기열 길이가 더 나은 기준입니다. Kubernetes라면 [EKS의 확장 신호](/eks-scaling-signals/) 글을 참고하세요
- **코어 하나만 바쁠 때.** 스레드 하나로 도는 프로그램은 vCPU 4개 중 하나를 다 써도 평균이 25%입니다
- **vCPU가 스레드인 서버와 섞어 쓸 때.** m7i와 m9g를 한 그룹에 두면 같은 CPU%가 다른 여유를 뜻합니다. 종류마다 재고 낮은 쪽에 맞추세요

앞의 세 가지는 실험 결과와 계산에서, 뒤의 세 가지는 원리에서 나온 제 판단입니다. 새 서버의 물량도 확인하세요. 이번 실험에서 M9g는 모두 떴지만, 부하 생성기로 쓴 c7g.xlarge가 한 가용 영역에서 물량이 모자라 세 번 거절됐습니다(기록에 `InsufficientInstanceCapacity`가 남은 것은 두 번). 기준을 높이 잡을수록 새 서버가 뜨지 않을 때의 여유도 줄어듭니다. 인스턴스 종류와 가용 영역을 여럿 허용해 두는 편이 안전합니다.

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 처리량(종류마다 5대), PostgreSQL 지연(단계마다 m7i 4~5대, m9g 2~5대), 웹 지연과 요청이 느는 5분(3대씩), 새 서버가 답하기까지(지표마다 3회), 스레드를 줄인 m7i.2xlarge(3대) |
| 한 대로만 본 것 | 7장의 명령과 출력 |
| 발표와 문서에서 인용한 것 | AWS의 25%, 30%, 35%와 "85~90%", vCPU와 코어의 관계, 가격, 새 서버를 데우는 동안과 지표가 빌 때의 목표 추적 동작 |
| 계산하거나 추정한 것 | 1달러당 처리량, CPU 50%에서 쓴 몫의 이론값, 요청이 최대에 닿는 때, 확장 기준과 서버 수, 새 서버가 75초 만에 오면 늦지 않는다는 말, 비용 |
| 확인하지 못한 것 | 쓰기가 많은 데이터베이스, xlarge가 아닌 크기, AMD와 최신 인텔(m8i), Java나 Python 앱, 85% 이상에서 가끔 튄 p99의 원인, m7g와 m8g의 웹 지연 |

두 부하는 모두 CPU가 먼저 막히도록 만든 것입니다. **이 결과를 Graviton5나 PostgreSQL 전체의 성능으로 읽지 마세요.** m7i는 2023년에 나온 세대라 "인텔과 Graviton의 비교"도 아닙니다. M9g 5대는 모두 한 가용 영역(2b)에서 쟀습니다.

측정 계획은 [본 측정 전에 고정했고](/assets/data/graviton5-cpu-threshold/plan.md), 바꾼 점은 그 문서의 끝에 적었습니다. 운영체제는 Amazon Linux 2023(2023.12.20261219, 커널 6.18)입니다. CloudWatch의 1분 CPU와 서버 안에서 잰 값은 161번 견줘 차이의 중앙값이 0.1%p(-1.0~+2.8%p)였으니, 이 글의 CPU%를 CloudWatch의 값처럼 읽어도 됩니다.

서버는 모두 사설 서브넷에 두고 공인 IP 없이 Session Manager로만 관리했습니다. 끝난 뒤 자원을 지우고 [조회로 확인했습니다](/assets/data/graviton5-cpu-threshold/measured/teardown.txt). 비용은 서버의 가동 시간과 가격으로 계산해 **약 9.6달러**입니다. CloudWatch와 NAT 요금은 넣지 않았고 청구서로 확인하지도 않았습니다.

<h2 id="refs">10. 참고 자료</h2>

- 발표: [CMP358](https://youtu.be/vXMzY7Bjr34)(확장 기준과 25%), [CMP307](https://youtu.be/QcyeMCeEVdo)("vCPU가 물리 코어라 더 바쁘게 돌릴 수 있다")
- 출시: [M9g와 M9gd 정식 출시](https://aws.amazon.com/about-aws/whats-new/2026/06/ec2-m9g-m9gd-instances-graviton5-processors-available/)(2026년 6월 10일), [서울 리전 추가](https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-ec2-m9g-instances-additional-regions/)(11월 25일), [10초 CPU 지표](https://aws.amazon.com/about-aws/whats-new/2026/11/ec2-performance-status-checks/)(11월 19일)
- 문서: [Graviton 시작하기](https://aws.amazon.com/ec2/graviton/getting-started/), [목표 추적 정책](https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html), [고해상도 지표로 확장하기](https://docs.aws.amazon.com/autoscaling/ec2/userguide/policy-creating-high-resolution-metrics.html), [상세 모니터링과 지표 묶음](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/manage-detailed-monitoring.html)
- 이 글의 [스크립트와 원자료](/assets/data/graviton5-cpu-threshold/README.md)
