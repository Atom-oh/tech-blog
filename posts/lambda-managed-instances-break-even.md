---
title: "Lambda Managed Instances의 손익분기"
date: 2026-12-26
updated: 2026-12-27
order: 24
description: "Lambda를 내 계정의 EC2 인스턴스에서 돌리면 언제부터 싸질까요? 같은 코드를 일반 Lambda와 Managed Instances에 올려 네 가지 부하에서 비용과 응답 시간을 재고, 내 함수의 손익분기를 구하는 계산기를 만들었습니다."
tags: serverless, lambda, cost, reinvent
---

# Lambda Managed Instances의 손익분기

<p class="lead">일반 Lambda는 실행 시간 × 메모리로 요금을 냅니다. Lambda Managed Instances는 내 계정에 뜬 EC2 인스턴스의 시간 요금과 관리비 15%를 냅니다. 호출이 없어도 최소 대수의 요금은 그대로입니다. <strong>평균 몇 개가 동시에 실행돼야 Managed Instances가 쌀까요?</strong> 같은 코드를 양쪽에 올려 쟀습니다. 숫자는 2026년 12월 26일 서울 리전에서 쟀습니다.</p>

<div class="callout warn"><strong>먼저 결론: 사용률이 아니라 "평균 몇 개가 동시에 실행 중인가"를 보세요</strong>서버 3대로 충분하다면, 2 GB 함수는 <strong>평균 4개쯤 늘 실행 중일 때 본전</strong>입니다(서울 공개 가격). 동시 14개일 때는 3.4배 쌌습니다. 지금 <strong>512 MB로 충분한 함수</strong>라면 본전이 16개로 멀어지고, <strong>평균보다 크게 몰리는 함수</strong>는 서버가 더 떠서 본전이 더 멀어지거나 아예 없어집니다. 계산이 많은 함수는 자리가 비어 있어도 느려졌습니다. 바로 계산하려면 <a href="#try">내 함수로 계산하기</a>로 가세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [실행 시간 요금과 인스턴스 요금](#idea)
2. [사용률을 세는 법](#slots)
3. [실험: 네 가지 부하](#results)
4. [Honeycomb의 13%와 다른 이유](#honeycomb)
5. [계산이 많은 함수](#cpu)
6. [자리가 없을 때: 429와 넘기기](#spill)
7. [옮기기 전에 고칠 코드](#code)
8. [내 함수로 계산하기](#try)
9. [고르는 순서와 다른 실행 방식](#choose)
10. [측정 범위와 비용](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="idea">1. 실행 시간 요금과 인스턴스 요금</h2>

**일반 Lambda**는 실행한 시간과 정해 둔 메모리를 곱한 만큼 냅니다. 부르지 않으면 0원입니다.

**Lambda Managed Instances**는 내 계정에 EC2 인스턴스를 띄우고 그 위에서 Lambda 함수를 돌립니다. 서버를 고르고, 패치하고, 늘리는 일은 AWS가 합니다. 대신 EC2 요금과 관리비를 **떠 있는 시간만큼** 냅니다. 관리비는 EC2 온디맨드 가격의 15%입니다.

| 구분 | 일반 Lambda | Managed Instances |
|---|---|---|
| 내는 돈 | 실행 시간 × 메모리 | 인스턴스가 떠 있는 시간 |
| 아무도 안 부르면 | 0원 | 최소 대수의 요금 |
| 실행 환경(함수가 도는 컨테이너) 하나가 받는 요청 | 한 번에 1개 | 한 번에 여러 개 |
| 요청 요금 | 100만 건에 0.20달러 | 같음 |

두 요금을 한 그래프에 그리면 만나는 점이 생깁니다. 그 점이 **손익분기**입니다.

<figure class="diagram" id="fig-lines">
  <a href="/assets/lmi-lines.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/lmi-lines-mobile.svg" width="360" height="442">
    <img class="lmi-figure" src="/assets/lmi-lines.svg" width="960" height="484" loading="lazy" alt="가로축은 평균 동시 실행 수, 세로축은 한 시간 요금이다. Managed Instances 3대는 바쁘든 한가하든 시간당 0.38달러다. 일반 Lambda 2,048 MB는 동시 실행 하나마다 0.096달러씩 올라 4.0개에서 만난다. 512 MB로 충분한 일은 15.9개에서야 만난다. 공개 가격으로 계산했고 요청 요금은 같아서 뺐다.">
  </picture></a>
  <figcaption>서울 리전 공개 가격으로 계산했습니다. 서버를 m8g.large 3대로 묶었을 때입니다. <a href="/assets/lmi-lines.svg">데스크톱 그림 확대</a> · <a href="/assets/lmi-lines-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

가로축의 **평균 동시 실행 수**는 "지금 이 순간 평균 몇 개가 실행 중인가"입니다. 이렇게 구합니다.

```text
평균 동시 실행
  = 초당 호출 수 × 실행 시간(초)
  = 20번 × 0.2초 = 4개
```

손익분기는 나눗셈 한 번입니다.

```text
한 시간 요금
  인스턴스 3대      $0.3807
  일반 Lambda 1개   $0.0960
손익분기
  0.3807 ÷ 0.0960 = 3.97개
```

일반 Lambda 1개는 2,048 MB 함수 하나가 한 시간 내내 실행될 때의 요금입니다.

**평균 4개가 늘 실행 중이면 본전**입니다. 200 ms짜리 함수라면 초당 20번, 한 달 5,200만 번입니다.

여기에는 함정이 하나 있습니다. Managed Instances의 함수는 **최소 메모리가 2 GB**입니다. 지금 512 MB로 충분한 함수라면 2 GB끼리 견주면 안 됩니다. 512 MB 요금과 견주면 손익분기가 **15.9개**로 네 배 멀어집니다. 몰릴 때 서버가 늘어나는 것까지 치면 더 멀어지거나 아예 없어집니다.

<div class="callout"><strong>확인 문제 1</strong>100 ms 걸리는 512 MB 함수를 한 달에 500만 번 부릅니다. 옮기면 쌀까요?<details><summary>답 보기</summary>아닙니다. 평균 동시 실행이 0.19개입니다. 일반 Lambda는 한 달 4.33달러, 인스턴스 3대는 278.88달러입니다. 손익분기인 15.9개에 한참 못 미칩니다.</details></div>

<h2 id="slots">2. 사용률을 세는 법</h2>

발표나 문서에서는 손익분기를 "사용률 몇 %"로 말하곤 합니다. 분모부터 확인해야 합니다.

- **자리(슬롯)**: 실행 환경 하나가 동시에 받는 요청 수입니다. 제가 정하는 설정값입니다.
- **사용률**: 실행 중인 요청 수 ÷ 전체 자리 수

<figure class="diagram" id="fig-slots">
  <a href="/assets/lmi-slots.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/lmi-slots-mobile.svg" width="360" height="788">
    <img class="lmi-figure" src="/assets/lmi-slots.svg" width="960" height="444" loading="lazy" alt="인스턴스 3대가 떠 있다. 한 대는 2 vCPU이고 그중 1 vCPU에 실행 환경이 하나씩 있다. 나머지 1 vCPU는 이미 할당된 것으로 나와 실행 환경을 더 올리지 못했다. 실행 환경마다 요청을 받는 자리가 16개라 모두 48개다. 요청 4개가 실행 중이면 사용률은 8.3%다. 자리를 실행 환경마다 64개로 늘리면 같은 4개가 192개 중 2.1%가 된다. 인스턴스 요금은 두 경우가 같다. 아무도 부르지 않아도 최소 대수의 요금은 나간다.">
  </picture></a>
  <figcaption>이 글의 실험은 초록색 칸의 설정(실행 환경마다 16자리)입니다. <a href="/assets/lmi-slots.svg">데스크톱 그림 확대</a> · <a href="/assets/lmi-slots-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

같은 4개가 실행 중인데 사용률은 8.3%일 수도, 2.1%일 수도 있습니다. 자리 수를 바꿔도 인스턴스 요금은 그대로니, 서버 대수가 같다면 **본전인 "4개"는 변하지 않습니다.** 그래서 남의 "%"를 내 함수에 옮겨 쓰면 안 됩니다.

분모를 만드는 값은 세 가지입니다.

```text
전체 자리
  = 인스턴스 수       3
  × 대당 실행 환경    1
  × 실행 환경당 자리  16
  = 48
```

- **최소 대수가 바닥 요금입니다.** 문서에 따르면 기본으로 [인스턴스 3대와 실행 환경 3개](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances.html)가 뜹니다. 가용 영역(서로 떨어진 데이터센터 묶음) 하나가 멈출 때를 대비한 수입니다.
- **서버 한 대에 실행 환경이 몇 개 들어가는지도 봐야 합니다.** 이 실험에서는 하나였습니다. m8g.large는 vCPU가 2개인데, 실행 환경을 올리기 전부터 1개가 할당된 것으로 나왔습니다(`vCPUAllocated` 지표). 무엇이 쓰는지는 문서에서 찾지 못했습니다.
- **자리의 기본값은 언어마다 다릅니다.** Node.js는 vCPU당 64개, Java와 .NET은 32개, Python은 16개입니다.
- **0까지 줄일 수도 있습니다.** 최소를 0으로 두면 쉴 때 요금이 없지만, 다시 부르면 서버가 뜨는 몇 분 동안 429 오류(지금은 받을 자리가 없다는 답)가 납니다.
- **여러 함수가 서버를 나눠 쓸 수 있습니다.** 같은 용량 공급자(서버를 띄우는 설정)를 쓰는 함수들은 빈자리가 있는 서버를 함께 씁니다. 그때는 함수들의 평균 동시 실행을 **더해서** 견주세요. 이 글은 함수 하나만 쟀습니다.

### 이 값들을 정하는 설정

실험에 쓴 [lab.yaml](/assets/data/lambda-managed-instances-break-even/scripts/lab.yaml)에서 자리와 대수를 정하는 부분입니다. 앞은 용량 공급자, 뒤는 함수의 설정입니다.

```yaml
      InstanceRequirements: { Architectures: [arm64], AllowedInstanceTypes: [!Ref InstanceType] }
      CapacityProviderScalingConfig: { ScalingMode: Auto, MaxVCpuCount: !Ref MaxVCpu }
…
      MemorySize: 2048
…
      CapacityProviderConfig:
        LambdaManagedInstancesCapacityProviderConfig:
          CapacityProviderArn: !GetAtt Provider.Arn
          PerExecutionEnvironmentMaxConcurrency: !Ref Slots
          ExecutionEnvironmentMemoryGiBPerVCpu: 2
…
      FunctionScalingConfig: { MinExecutionEnvironments: 3, MaxExecutionEnvironments: 3 }
```

- `ExecutionEnvironmentMemoryGiBPerVCpu`는 vCPU 하나에 붙는 메모리입니다. 2이고 메모리가 2 GB라서 실행 환경 하나가 vCPU 1개를 받습니다.
- `FunctionScalingConfig`는 실행 환경의 수를 정합니다. **대수를 직접 정하는 값은 없습니다.** 실행 환경을 3개로 묶었더니 서버도 3대에 머문 것입니다.
- `MaxVCpuCount`는 용량 공급자 전체의 상한입니다. m8g.large는 vCPU가 2개이니 12로 두면 6대까지입니다.

### 서버를 늘리는 순서

일반 Lambda는 **요청이 왔는데 빈 실행 환경이 없을 때** 새로 만듭니다. Managed Instances는 요청을 보고 만들지 않습니다. [문서](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-scaling.html)가 설명하는 흐름은 이렇습니다.

1. 서버마다 있는 Lambda Agent가 CPU 사용량과 자리가 찬 정도를 Scaler에 알립니다.
2. Scaler가 실행 환경을 더 띄울지, 서버를 더 띄울지 정합니다.
3. 그사이 온 요청은 Router가 이미 있는 실행 환경으로 보냅니다. 그 서버가 너무 바쁘면 Agent가 다른 곳에 보내라고 답합니다.

그래서 늘어나는 일과 요청을 받는 일이 따로 움직이고, 늘어나기 전에 자리가 다 차면 429가 나옵니다. 받지 못한 이유는 CloudWatch의 `CPUThrottles`, `ConcurrencyThrottles`, `MemoryThrottles`, `DiskThrottles`로 나눠 볼 수 있습니다. [5장](#cpu)에서 이 지표를 씁니다.

<h2 id="results">3. 실험: 네 가지 부하</h2>

같은 코드를 세 곳에 올리고 **똑같은 시각표로 동시에** 불렀습니다.

| 조건 | 값 |
|---|---|
| 하는 일 | 약 4 ms 계산하고 195 ms 기다림. DB나 API를 기다리는 함수를 흉내 냄 |
| Managed Instances | m8g.large 3대, 메모리 2,048 MB, 자리 48개로 고정 |
| 일반 Lambda | 같은 코드, 2,048 MB와 512 MB |
| 부하 | 사용률 5, 13, 30, 60%를 목표로 60초씩 3번. 순서는 섞음 |

요청은 [load.mjs](/assets/data/lambda-managed-instances-break-even/scripts/load.mjs)가 미리 만든 시각표대로 보냅니다. 앞 요청의 답을 기다리지 않습니다. 답을 받고 다음 것을 보내면 함수가 느려질 때 부하도 함께 줄어, 밀리는 모습이 가려지기 때문입니다. 요청 사이의 간격은 일정하지 않고 무작위(지수 분포)이며, 같은 시각에 세 함수를 순서만 섞어 함께 부릅니다. SDK의 자동 재시도는 껐습니다.

사용률은 요청마다 handler가 돈 시간을 모두 더해 `60초 × 자리 48개`로 나눴습니다.

예상 비용과 판정 기준은 [재기 전에 적어 뒀습니다](/assets/data/lambda-managed-instances-break-even/plan.md).

<figure class="diagram" id="fig-results">
  <a href="/assets/lmi-results.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/lmi-results-mobile.svg" width="360" height="830">
    <img class="lmi-figure" src="/assets/lmi-results.svg" width="960" height="574" loading="lazy" alt="100만 회당 비용. 사용률 4.9%(동시 실행 2.4개): Managed Instances 9.17달러, p50 214ms, p99 229ms, 일반 2,048 MB 5.57달러, p50 215ms, p99 224ms, 일반 512 MB 1.54달러, p50 216ms, p99 226ms. 사용률 12.9%(동시 실행 6.2개): Managed Instances 3.60달러, p50 213ms, p99 227ms, 일반 2,048 MB 5.57달러, p50 215ms, p99 223ms, 일반 512 MB 1.54달러, p50 215ms, p99 225ms. 사용률 30.1%(동시 실행 14.4개): Managed Instances 1.66달러, p50 213ms, p99 225ms, 일반 2,048 MB 5.57달러, p50 215ms, p99 223ms, 일반 512 MB 1.54달러, p50 215ms, p99 224ms. 사용률 60.4%(동시 실행 29.0개): Managed Instances 0.93달러, p50 213ms, p99 226ms, 일반 2,048 MB 5.57달러, p50 215ms, p99 223ms, 일반 512 MB 1.54달러, p50 215ms, p99 225ms.">
  </picture></a>
  <figcaption>사용률은 목표가 아니라 실제로 잰 값입니다. 비용은 공개 가격으로 계산했고 디스크와 로그는 빠져 있습니다. <a href="/assets/lmi-results.svg">데스크톱 그림 확대</a> · <a href="/assets/lmi-results-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**비용은 예상과 2% 안에서 맞았습니다.** 호출 수와 과금 시간을 재서 같은 단가로 계산한 값이고, 청구액을 확인한 것은 아닙니다. 5%에서는 일반 Lambda가, 13%부터는 Managed Instances가 쌌습니다. 바뀐 것은 한쪽뿐입니다. 일반 Lambda는 얼마나 바쁘든 100만 번에 5.57달러였습니다.

**512 MB와 견주면 이야기가 다릅니다.** 30%에서도 일반 Lambda 512 MB(1.54달러)가 Managed Instances(1.66달러)보다 쌌습니다. 계산으로는 33%에서 만나고, 다음 측정 단계인 60%에서 뒤집혔습니다.

**응답 시간은 미리 정한 기준(10%)을 넘는 차이가 없었습니다.** p50은 모두 213~216 ms, p99는 223~229 ms입니다. p50은 절반의 요청이, p99는 100번 중 99번이 이 시간 안에 끝났다는 뜻입니다.

세 번의 결과도 거의 같았습니다. Managed Instances의 60% 부하는 세 번 모두 p50이 213 ms였고 p99는 225~226 ms였습니다. 요청이 5%에서 60%로 12배가 되는 동안에도 handler 밖에서 쓴 시간(네트워크, 라우팅, 대기)의 중앙값은 14~15 ms로 그대로였습니다. **자리가 비어 있고 CPU가 남으면 한 실행 환경에 요청을 겹쳐 넣어도 느려지지 않았습니다.**

### 60%를 계속 유지할 수 있을까

위 실험은 서버를 3대로 **묶어 둔** 결과입니다. 서버가 늘어날 수 있게 풀고 같은 부하를 10분씩 보냈더니 60%에 머물지 않았습니다.

| 서버 | 3대로 고정 | 새로 시작해서 | 몰린 직후 |
|---|---|---|---|
| 대수 | 3대 | **4대** | **6대** |
| 실제 사용률 | 60.4% | 44.9% | 29.9% |
| 100만 회당 | 0.93달러 | 1.18달러 | 1.67달러 |

4대와 6대의 값은 서버가 늘어나는 처음 60초를 빼고 계산했습니다.

AWS는 5분 안에 부하가 두 배가 돼도 받을 수 있게 [여유를 둡니다](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-scaling.html). 그 여유도 요금에 들어갑니다. **계산할 때는 60%가 아니라 45% 아래로 잡으세요.**

같은 부하인데 대수가 다른 것은 **직전에 무엇을 겪었느냐** 때문으로 보입니다. "몰린 직후"는 6장의 몰리는 부하가 끝난 바로 뒤에 쟀습니다. 게다가 그때는 최대 vCPU를 12개로 막아 둬서 6대가 상한이었습니다. 막지 않았다면 더 늘었을 수도 있습니다. 두 경우 모두 한 번씩 관찰했습니다.

늘어나는 데 걸린 시간도 재 봤습니다. "몰린 직후"의 시험에서 상한을 푼 때를 0초로 적으면 이렇습니다.

```text
 0초       실행 환경의 최대를 3에서 12로 올림
13~16초    EC2 인스턴스 3대가 시작됨
50초       새 실행 환경을 만들기 시작
57~58초    실행 환경이 준비됨
```

1분 가까운 시간의 대부분은 서버가 떠서 준비되는 시간이었습니다. 서버가 있는 상태에서 실행 환경을 만드는 데는 7~8초가 걸렸습니다. "새로 시작해서"에서도 네 번째 실행 환경은 부하를 보낸 지 56초 뒤에 첫 답을 줬습니다. 이 함수는 의존성이 없는 작은 코드입니다. 큰 컨테이너 이미지라면 내려받고 푸는 시간이 [더해집니다](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-execution-environment.html).

줄어들기도 합니다. "새로 시작해서"의 부하를 동시 4개로 낮추자 **약 3분 반 뒤 서버가 스스로 3대로** 돌아왔습니다.

<div class="callout"><strong>확인 문제 2</strong>동료가 "사용률이 60%까지 올라가니 6배 싸진다"고 합니다. 무엇을 물어봐야 할까요?<details><summary>답 보기</summary>두 가지입니다. "서버가 늘어나도 60%인가?"와 "지금 함수가 정말 2 GB를 쓰나?"입니다. 늘어나게 풀자 60%는 45%나 30%가 됐습니다. 512 MB로 충분한 함수라면 30%에서는 일반 Lambda가 더 쌌습니다.</details></div>

<h2 id="honeycomb">4. Honeycomb의 13%와 다른 이유</h2>

Honeycomb은 관측 데이터를 다루는 회사입니다. [re:Invent 2026 COM303 세션](https://youtu.be/LgdiV_LFQbM)에서 이 회사의 발표자가 Lambda 작업을 Managed Instances로 옮긴 이야기를 했습니다. "자리의 13%쯤 차면 본전"이라는 말도 여기서 나왔습니다. 제 실험은 8.3%입니다. 누가 틀린 것이 아니라 **나누는 값이 다릅니다.**

```text
손익분기 사용률
  = 1 ÷ 꽉 찼을 때 몇 배 싼가

Honeycomb  1 ÷ 7.5  = 13%
이 글      1 ÷ 12.1 = 8.3%
```

"몇 배 싼가"는 다음에 따라 바뀝니다.

| 무엇이 | Honeycomb | 이 글 |
|---|---|---|
| 견준 일반 Lambda | 5 GB | 2 GB |
| 실행 환경 하나 | 5 vCPU에 16자리 | 1 vCPU에 16자리 |
| 인스턴스 | Graviton5 | m8g.large(Graviton4) |
| 하는 일 | 데이터 조회 | 4 ms 계산하고 195 ms 기다림 |
| 가격 | Savings Plans 사용 | 공개 온디맨드 가격 |

표의 "5 vCPU"는 자동 자막에 "5G CPU"로 나와서, 일반 Lambda의 2.5 vCPU에서 약 두 배로 늘렸다는 앞뒤 설명을 보고 해석한 값입니다.

발표에서는 옮긴 뒤 컴퓨팅 비용이 미국에서 53%, 유럽에서 61% 줄었다고 했습니다. 할인 계약과 작업이 섞인 결과이니 **비율만 가져오지 말고 식에 자기 숫자를 넣으세요.** 발표 내용은 자동 자막으로 확인했습니다.

돈 말고 배울 점도 있습니다. 처음에는 EC2와 EBS 할당량이 바닥나 같은 계정의 Kubernetes가 노드를 띄우지 못했다고 합니다. Managed Instances는 **내 계정의 할당량을 함께 씁니다.** 용량 공급자에 최대 vCPU를 꼭 정하세요.

<h2 id="cpu">5. 계산이 많은 함수</h2>

지금까지의 함수는 200 ms 중 195 ms를 기다렸습니다. 기다리는 동안에는 다른 요청을 받을 수 있습니다. **계산은 다릅니다.** vCPU 하나는 한 번에 하나만 계산합니다.

응답 시간은 비슷하게 두고 계산만 4 ms에서 46 ms로 늘려 봤습니다.

<figure class="diagram" id="fig-cpu">
  <a href="/assets/lmi-cpu.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/lmi-cpu-mobile.svg" width="360" height="530">
    <img class="lmi-figure" src="/assets/lmi-cpu.svg" width="960" height="446" loading="lazy" alt="vCPU 하나에서 요청 세 개를 함께 처리할 때, 기다리는 시간은 겹칠 수 있지만 계산은 차례로 한다. 측정: 사용률 목표 5%: 대기 위주 p50 214ms, 계산이 많은 요청 p50 204ms, p99 277ms, 실패 0.0%. 사용률 목표 13%: 대기 위주 p50 213ms, 계산이 많은 요청 p50 225ms, p99 372ms, 실패 0.0%. 사용률 목표 30%: 대기 위주 p50 213ms, 계산이 많은 요청 p50 585ms, p99 958ms, 실패 27.7%.">
  </picture></a>
  <figcaption>위는 원리를 그린 것이고 아래 표는 측정값입니다. 60초씩 2번 쟀습니다. 빨간 글씨는 대기 위주보다 크게 나빠진 값입니다. <a href="/assets/lmi-cpu.svg">데스크톱 그림 확대</a> · <a href="/assets/lmi-cpu-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

30%가 목표일 때 요청의 27.7%가 429로 실패했습니다. handler가 돈 시간으로 세면 사용률은 33.8%였는데 **CPU가 먼저 바닥났습니다.** 밀린 요청은 handler가 시작되기도 전에 기다리며 자리까지 붙잡았습니다. CloudWatch에 남은 429의 이유도 CPU 부족 934건, 자리 부족 1,285건으로 나뉩니다(전체 2,401건 중 182건은 이유가 남지 않았습니다).

어디서 기다렸는지는 시간을 둘로 나누면 보입니다. handler 안에서 잰 시간과, 클라이언트가 잰 시간에서 그것을 뺀 나머지입니다.

| Managed Instances | 429 | 계산(p50) | handler 안(p50) | handler 밖(p50) | handler 밖(p99) |
|---|---|---|---|---|---|
| 대기 위주 30% | 0% | 3.9 ms | 199 ms | 14 ms | 26 ms |
| 계산 위주 5% | 0% | 45.9 ms | 187 ms | 16 ms | 68 ms |
| 계산 위주 13% | 0% | 45.9 ms | 188 ms | 19 ms | 149 ms |
| 계산 위주 30% | 27.7% | 45.9 ms | **290 ms** | **285 ms** | 527 ms |

(두세 번 잰 값의 평균) **계산 자체는 느려지지 않았고 줄을 섰습니다.** Node.js는 worker thread 하나에서 한 번에 하나만 계산하고, 이 실행 환경에는 worker thread가 1개였습니다. 앞 요청이 46 ms 동안 계산하면 뒤 요청은 handler의 첫 줄도 실행하지 못합니다. 5%에서 30%로 갈 때 handler 밖의 시간이 약 270 ms 늘어난 것은 대부분 이 줄 때문으로 보입니다(줄 선 시간만 따로 재지는 않았습니다).

handler 안의 시간도 약 100 ms 늘었습니다. 이 함수는 계산을 마치고 140 ms를 기다리는데, 기다림이 끝나도 그때 다른 요청이 계산 중이면 바로 이어서 실행되지 못하기 때문으로 보입니다. 늘어난 지연의 70%가량은 handler 밖에 있으니, handler 안에서 잰 시간만 기록하면 **대부분을 놓칩니다.** 부르는 쪽의 시간도 함께 재세요.

부르기 전에 계산할 수 있는 일입니다.

```text
필요한 vCPU
  = 초당 호출 수 × 계산 시간(초)
  = 72 × 0.046 = 3.3개
가진 vCPU
  = 실행 환경 3 × 1 = 3개
```

일반 Lambda(2,048 MB)는 요청마다 실행 환경이 따로라 같은 부하에서도 p50 206 ms, p99 222 ms로 그대로였습니다. 512 MB로 줄이면 331 ms와 367 ms였지만, 이것도 부하가 늘어서가 아니라 CPU를 적게 받아서입니다. 요청이 적은 5% 부하에서도 331 ms와 367 ms였습니다.

429가 없던 13%에서도 차이가 났습니다.

| 함수 | 100만 회당 | p50 | p99 |
|---|---|---|---|
| Managed Instances | 3.57달러 | 225 ms | 372 ms |
| 일반 2,048 MB | 5.37달러 | 207 ms | 221 ms |
| 일반 512 MB | 2.32달러 | 332 ms | 368 ms |

빠른 것은 일반 2 GB, 싼 것은 일반 512 MB입니다. Managed Instances는 비용과 p50이 그 사이이고, p99는 512 MB와 비슷하게 깁니다.

어느 쪽인지 모르겠다면 메모리를 바꿔 보세요. 일반 Lambda는 메모리를 줄이면 CPU도 줄어듭니다.

| 13% 부하의 p50 | 2,048 MB | 512 MB |
|---|---|---|
| 대기 위주 | 215 ms | 215 ms |
| 계산 위주 | 207 ms | **332 ms** |

줄여도 그대로면 기다리는 함수입니다. 크게 느려지면 계산하는 함수일 가능성이 큽니다. 메모리가 모자라도 느려지니 메모리 사용량도 함께 보세요.

AWS 문서는 계산이 많은 함수라면 실행 환경에 [vCPU를 1개보다 많이 주라고](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-best-practices.html) 권합니다. 이 글에서는 1개로만 쟀습니다.

<h2 id="spill">6. 자리가 없을 때: 429와 넘기기</h2>

일반 Lambda는 요청이 몰리면 실행 환경을 바로 더 만듭니다. Managed Instances는 서버를 띄워야 하니 시간이 걸립니다. 그사이 자리가 다 차면 **429 오류**를 돌려줍니다.

Honeycomb은 잠깐 다시 시도해 보고, 그래도 안 되면 똑같은 코드를 올려 둔 일반 Lambda로 넘긴다고 했습니다. 이것을 **넘기기**(spillover)라고 부르겠습니다.

```js
try {
  return await invoke(managed, event);
} catch (e) {
  // 429만 넘긴다
  if (e.name !== 'TooManyRequestsException')
    throw e;
  return await invoke(standard, event);
}
```

자리 48개에 30초마다 10초씩, 동시에 약 80개가 오게 했습니다. 나머지 시간에는 약 14개입니다. 다시 시도하기 전에는 0~100 ms를 무작위로 쉬었습니다.

<figure class="diagram" id="fig-spill">
  <a href="/assets/lmi-spill.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/lmi-spill-mobile.svg" width="360" height="678">
    <img class="lmi-figure" src="/assets/lmi-spill.svg" width="960" height="482" loading="lazy" alt="요청은 Managed Instances로 먼저 간다. 429를 받으면 잠깐 쉬고 다시 시도하고, 그래도 자리가 없으면 일반 Lambda로 넘긴다. 측정: 다시 시도만: 한 번에 40.9%, 재시도 28.8%, 실패 30.3%, p50 216ms, p99 464ms. 바로 넘기기: 한 번에 68.7%, 넘김 31.3%, p50 216ms, p99 233ms. 다시 시도 뒤 넘기기: 한 번에 41.7%, 재시도 28.3%, 넘김 30.0%, p50 284ms, p99 496ms. 일반 Lambda만: 일반 100.0%, p50 215ms, p99 229ms.">
  </picture></a>
  <figcaption>60초씩 3번, 방법마다 약 3만 3천 번입니다. 서버는 3대로 고정했습니다. “다시 시도만”의 응답 시간은 성공한 요청만 센 값입니다. <a href="/assets/lmi-spill.svg">데스크톱 그림 확대</a> · <a href="/assets/lmi-spill-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**바로 넘기는 쪽이 나았습니다.** 넘긴 요청에 더 걸린 시간은 10.6 ms뿐이었습니다. 세 번 다시 시도한 뒤 넘기면 186.9 ms가 더 걸렸습니다. 그런데 넘어간 비율은 31.3%에서 30.0%로 거의 줄지 않았습니다.

**예상과 달랐던 부분**입니다. 이유는 부하의 모양에 있다고 봅니다. 10초 내내 자리가 모자라면 다시 시도한 요청이 자리를 얻는 만큼 **새 요청이 자리를 잃습니다.** 첫 시도에 429를 받은 비율이 31%에서 58%로 늘었습니다. Honeycomb은 다시 시도할 때마다 막힌 요청의 10~12%를 살렸다고 했습니다. 한 번에 몇 초씩 도는 작업의 이야기입니다. 순간적으로 부딪치는 부하라면 다시 시도가 도움이 될 수 있습니다.

다시 시도할 때마다 얼마나 건졌는지 세어 봤습니다. "세 번 다시 시도한 뒤 넘기기"의 요청 32,751개입니다.

| 시도 | 부른 요청 | 자리를 얻음 | 비율 |
|---|---|---|---|
| 처음 | 32,751 | 13,644 | 41.7% |
| 다시 1번 | 19,107 | 3,759 | 19.7% |
| 다시 2번 | 15,348 | 3,059 | 19.9% |
| 다시 3번 | 12,289 | 2,460 | 20.0% |
| 넘김 | 9,829 | 9,829 | 일반 Lambda가 모두 답함 |

다시 시도할 때마다 다섯 중 하나는 건졌으니 이 줄만 보면 효과가 있어 보입니다. 하지만 "바로 넘기기"는 처음에 68.7%가 자리를 얻었습니다. **다시 시도가 건진 만큼 처음 온 요청이 떨어졌고**, 마지막에 넘어간 비율은 거의 같았습니다. 다시 시도의 효과는 건진 수가 아니라 끝까지 못 얻은 비율로 재야 합니다.

| 방법 | 100만 회당 비용 |
|---|---|
| 일반 Lambda만 | 5.57달러 |
| Managed Instances + 바로 넘기기 | 2.46달러 |

열 번 중 세 번을 넘겨도 절반 이하입니다. 평균 동시 실행이 약 36개로 본전보다 훨씬 바쁜 부하였기 때문입니다. 바쁜 함수라면 서버를 가장 몰리는 순간에 맞춰 늘리지 않아도 됩니다.

세 가지를 조심하세요.

- **SDK가 먼저 다시 시도합니다.** AWS SDK는 429를 스스로 몇 번 다시 부릅니다. 넘기는 시점을 직접 정하려면 `maxAttempts: 1`로 끄세요.
- **429만 넘기세요.** 시간 초과나 다른 오류는 이미 실행됐을 수 있습니다. 넘기면 주문이 두 번 들어갈 수 있습니다.
- **일반 Lambda의 여유를 확인하세요.** 넘친 요청은 계정의 동시 실행 한도를 씁니다.

재시도까지 넣은 전체 코드는 [invoke-with-fallback.mjs](/assets/data/lambda-managed-instances-break-even/scripts/invoke-with-fallback.mjs)에 있습니다.

<h2 id="code">7. 옮기기 전에 고칠 코드</h2>

일반 Lambda의 실행 환경은 한 번에 요청 하나만 받습니다. 그래서 요청의 값을 전역 변수에 둬도 우연히 문제가 없었습니다. Managed Instances에서는 여러 요청이 같은 변수를 볼 수 있습니다.

**예시 1. 요청의 값은 handler 안에**

<div class="policy-pair"><div><strong>전</strong><pre><code><mark>let currentUser;</mark>

exports.handler = async (event) =&gt; {
  currentUser = event.user;
  await loadOrders();
  return { user: currentUser };
};</code></pre></div><div><strong>후</strong><pre><code>exports.handler = async (event) =&gt; {
  <mark>const user = event.user;</mark>
  await loadOrders();
  return { user };
};</code></pre></div></div>

양쪽에 같은 코드를 올리고 20명이 동시에, 모두 200번 불렀습니다. `loadOrders()` 자리에서는 50 ms를 기다리게 했습니다.

| 남의 이름이 온 횟수 | 일반 Lambda | Managed Instances |
|---|---|---|
| 전(전역 변수) | 0 / 200 | **170 / 200** |
| 후(handler 안) | 0 / 200 | 0 / 200 |

오류도 로그도 남지 않습니다. **비용을 따지기 전에 이것부터 확인하세요.**

섞이는 순간은 `await`입니다. Node.js는 `await`에서 기다리는 동안 다른 요청의 handler를 실행합니다. 그 요청이 전역 변수를 자기 값으로 바꾸고, 기다림이 끝난 첫 요청은 **바뀐 값을 읽습니다.** 기록에 남은 예를 보면 `user-0-0`이 물었는데 `user-0-6`이 돌아왔습니다. `await`이 없는 짧은 handler라면 이 문제가 숨어 있다가, 나중에 DB 호출을 한 줄 넣는 순간 나타날 수 있습니다.

**시간이 초과돼도 코드는 멈추지 않습니다.** 문서에 따르면 Managed Instances는 제한 시간을 넘긴 호출에 오류를 돌려주지만, 그 코드를 [강제로 끝내지는 않습니다](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-execution-environment.html). 같은 실행 환경에서 다른 요청이 돌고 있기 때문으로 보입니다. 멈추는 일은 `context`의 남은 시간을 보고 직접 해야 합니다. 그러지 않으면 이미 실패로 끝난 요청이 자리를 계속 붙잡습니다. 이 동작은 시험하지 않았습니다.

**예시 2. 연결은 handler 밖에서 한 번만**

<div class="policy-pair"><div><strong>전</strong><pre><code>exports.handler = async (event) =&gt; {
  <mark>const db = await connect();</mark>
  return db.query(sql, [event.id]);
};</code></pre></div><div><strong>후</strong><pre><code><mark>const pool = createPool({ max: 4 });</mark>

exports.handler = async (event) =&gt;
  pool.query(sql, [event.id]);</code></pre></div></div>

전역 변수라고 다 나쁜 것은 아닙니다. **요청마다 다른 값은 안에, 함께 써도 되는 연결은 밖에** 둡니다. 다만 Node.js에서는 이 풀이 worker thread마다 하나씩 생깁니다. DB가 받는 연결 수는 `max` × worker 수 × 실행 환경 수입니다. 이 예시는 모양만 보인 것이고 DB로 재지는 않았습니다.

언어에 따라 나뉘는 방식이 다릅니다.

- **Node.js**: worker thread 여러 개가 요청을 나눠 받고, 한 worker 안의 요청끼리 전역 변수를 함께 씁니다.
- **Java, .NET**: 여러 스레드가 같은 객체를 씁니다.
- **Python**: 동시에 온 요청은 서로 다른 프로세스가 맡아 전역 변수를 함께 쓰지 않습니다.
- **공통**: `/tmp`는 모두 함께 씁니다. 파일 이름에 요청 ID를 넣으세요.

같은 버그가 시험에서 어떻게 숨는지, 배포 전에 어떻게 확인하는지는 [요청 200개를 받는 Lambda 실행 환경의 수](/lambda-web-functions-200-requests/#globals)에 있습니다. 그 글은 Web Functions로 쟀지만, 요청의 값을 handler 안에 둔다는 원칙은 같습니다.

<h2 id="try">8. 내 함수로 계산하기</h2>

필요한 숫자는 네 개입니다. 호출 수, 실행 시간, 메모리, 그리고 **가장 바쁠 때가 평균의 몇 배인지**입니다.

[breakeven.py](/assets/data/lambda-managed-instances-break-even/scripts/breakeven.py)와 [my-function.sh](/assets/data/lambda-managed-instances-break-even/scripts/my-function.sh)를 같은 폴더에 받으세요. 계산기는 Python만 있으면 됩니다. `my-function.sh`에는 AWS CLI와 `jq`, GNU `date`가 필요하니 macOS라면 CloudShell에서 실행하세요.

**1단계. 지금 함수의 숫자를 CloudWatch에서 읽습니다.** 읽기만 합니다.

```bash
chmod +x my-function.sh
./my-function.sh re-24-standard 1
```

```text
평균 동시 실행      0.27개
가장 바쁜 한 시간   평균 6.35개
가장 몰린 순간      148.0개

python3 breakeven.py \
  --calls 3536972 --ms 199 \
  --memory 2048 --peak 23.7 --ebs-gb 42
```

이 글의 실험용 함수를 하루치로 읽은 결과라 거의 한가합니다. 자기 함수는 이름을 바꾸고 날짜를 빼세요. 그러면 14일 평균이 나옵니다. 마지막 명령을 그대로 붙여 넣으면 계산됩니다.

`--peak`는 **가장 바쁜 한 시간의 평균 ÷ 전체 평균**입니다. 그보다 짧게 몰리는 요청은 429가 날 수 있으니 6장처럼 넘기세요.

**2단계. 계산기에 넣습니다.** 한 달에 8,000만 번, 200 ms, 2 GB이고 바쁠 때 평균의 두 배가 되는 함수라면 이렇습니다.

```bash
python3 breakeven.py \
  --calls 80000000 --ms 200 \
  --memory 2048 --peak 2 --ebs-gb 42
```

```text
평균 동시 실행     6.09개
일반 Lambda        월 $442.67
  실행 시간 426.67 + 요청 16.00
Managed Instances  월 $305.37 (m8g.large 3대)
  인스턴스 241.64 + 관리비 36.23 + 디스크 11.49 + 요청 16.00
슬롯 사용률        12.7%  (자리 48개)
더 싼 쪽           Managed Instances, 월 $137.30 차이
손익분기           평균 동시 실행 4.13개부터 싸짐
  월 54,256,482회, 슬롯 사용률 8.6%, 3대
```

`--ebs-gb 42`는 인스턴스마다 붙는 디스크입니다. 직접 띄워 보니 2 GB와 40 GB 볼륨이 하나씩 붙었습니다.

**3단계. 내 환경에서 더 내는 돈을 넣습니다.** 빠뜨리기 쉬운 것이 네트워크입니다.

Managed Instances의 함수는 내 VPC를 거쳐 밖으로 나갑니다. 로그를 보내는 데에도 CloudWatch Logs로 가는 길이 필요합니다. NAT 게이트웨이나 VPC 엔드포인트(인터넷을 거치지 않고 AWS 서비스로 가는 통로)가 그 길입니다. 이미 있는 것을 쓰면 시간당 요금은 늘지 않습니다.

| 2단계에서 바꾼 것 | 옵션 | 손익분기 |
|---|---|---|
| 그대로 | | 4.13개 |
| VPC 엔드포인트 3종을 새로 만듦 | `--endpoints 3` | 4.94개 |
| 바쁠 때가 평균의 6배 | `--peak 6` | **없음** |
| 지금 함수가 512 MB | `--memory 512` | **없음** |
| 512 MB이고 몰리지 않음 | `--memory 512` `--peak 1` | 16.52개 |
| 512 MB이고 자리를 64개로 | `--memory 512` `--slots 64` | 16.52개 |

"없음"은 바빠져도 본전이 오지 않는다는 뜻입니다. 서버가 늘 때마다 드는 돈이 일반 Lambda에서 아끼는 돈보다 큽니다. 자리를 64개로 늘리면 풀리지만, 5장에서 본 것처럼 **기다리는 함수에만** 통합니다. 64개는 계산만 했고 재지 않았습니다.

왜 "없음"이 나오는지는 필요한 대수를 구하는 코드에 있습니다.

```python
    per_instance = a.env_per_instance * a.slots * a.max_util / 100
    return max(a.min_instances, math.ceil(round(concurrency * a.peak / per_instance, 9)))
```

`--peak 6`이면 서버 한 대가 맡는 **평균** 동시 실행은 `16 × 0.45 ÷ 6 = 1.2개`뿐입니다. 한 대를 한 달 띄우면 디스크까지 96.46달러이고, 일반 Lambda에서 동시 1.2개를 한 달 돌리면 84.10달러입니다. 한 대를 더할 때마다 손해이니 아무리 바빠져도 만나지 않습니다. `--peak 2`라면 한 대가 3.6개를 맡아 252.29달러어치를 대신합니다.

이 답은 두 가지 가정에 기댑니다.

- **가장 바쁠 때도 자리의 45%만 채웁니다.** 3장에서 서버가 4대로 늘었을 때 한 번 관찰한 값이고, AWS가 정한 목표는 아닙니다. 여러분의 함수로 시험한 뒤 `--max-util`로 바꾸세요. 몰린 직후처럼 30%로 낮추면 "없음"이 더 일찍 나옵니다.
- **가장 바쁠 때의 대수를 한 달 내내 띄웁니다.** 그래서 비싸게 잡힙니다. 하루 한 시간만 6배로 몰리고 나머지 시간에 3대로 돌아온다면 월 약 317달러로, "없음"이 나온 함수도 일반 Lambda(443달러)보다 쌉니다.

**"더 싼 쪽" 줄을 먼저 보세요.** 손익분기는 처음 싸지는 지점이고, 서버가 늘면 다시 비싸질 수 있습니다.

EC2 할인은 `--ec2-discount`로 넣습니다. **관리비 15%에는 할인이 적용되지 않습니다.**

다른 리전은 `--ec2-price`, `--fee-price`, `--gb-second`로 단가를 바꾸면 됩니다.

<div class="callout"><strong>확인 문제 3</strong>계산기가 "본전은 평균 4개"라고 했습니다. 실행 환경당 자리를 16개에서 64개로 늘리면 본전이 되는 동시 실행 수는 몇 개일까요?<details><summary>답 보기</summary>그대로 4개입니다. 서버 대수가 같으니 요금도 같습니다. 바뀌는 것은 표시되는 사용률(8.6% → 2.2%)뿐입니다. 자리를 늘려 이득을 보는 때는 <strong>자리가 모자라 서버를 더 띄워야 할 때</strong>입니다.</details></div>

<h2 id="choose">9. 고르는 순서와 다른 실행 방식</h2>

비용은 네 질문 중 첫 번째일 뿐입니다.

<figure class="diagram" id="fig-choose">
  <a href="/assets/lmi-choose.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/lmi-choose-mobile.svg" width="360" height="594">
    <img class="lmi-figure" src="/assets/lmi-choose.svg" width="960" height="548" loading="lazy" alt="질문 1: 평균 동시 실행이 손익분기를 넘나? (계산기로 확인) 아니라면 일반 Lambda. 질문 2: 대부분 기다리는 일인가? (DB, API, 파일 읽기) 아니라면 일반 Lambda 먼저. 질문 3: 요청이 섞여도 안전한 코드인가? (전역 변수, /tmp, 연결) 아니라면 코드부터 고치기. 질문 4: 몰릴 때 429를 처리하나? (다시 시도, 넘기기) 아니라면 넘기는 코드 추가. 넷 다 그렇다면 Managed Instances로 옮길 후보다.">
  </picture></a>
  <figcaption>순서는 제 판단입니다. 넷 다 "예"여도 같은 부하로 시험한 뒤 옮기세요. <a href="/assets/lmi-choose.svg">데스크톱 그림 확대</a> · <a href="/assets/lmi-choose-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

"첫 번째 후보"를 찾아 주는 기능도 있습니다. AWS Trusted Advisor는 Managed Instances로 옮기면 싸질 만한 함수를 [추천해 줍니다](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-trusted-advisor.html). 정해진 AWS Support 요금제가 필요합니다. 이 글에서는 써 보지 않았습니다.

Managed Instances는 "어디서 돌리나"의 선택입니다. "어떻게 실행하나"는 따로 고릅니다. AWS는 Lambda의 실행 방식을 세 가지로 나눕니다. Durable Functions는 Event Functions로 여러 단계를 잇는 기능이라 따로 적었습니다.

| 실행 방식 | 이런 일에 | 한 번에 최대 |
|---|---|---|
| Event Functions | 이벤트 하나를 받아 처리. 이 글의 함수 | 30분. Managed Instances에서는 비동기 호출과 대부분의 이벤트 소스가 90분 |
| Durable Functions | 중간에 멈췄다 이어 가는 여러 단계의 일 | 단계를 이어 최대 1년 |
| Web Functions | HTTP 요청을 받는 웹 앱. Node.js만 | 요청 하나에 15분 |
| MicroVMs | 사용자마다 따로 떼어 둔 작업 공간 | 멈춘 시간까지 8시간 |

시간은 모두 [Lambda 개발자 안내서의 비교표](https://docs.aws.amazon.com/lambda/latest/dg/welcome.html)와 [할당량 문서](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)로 확인했습니다. 이 방식들을 고르는 이야기는 [SVS207 세션](https://youtu.be/leHLskRle6o)이 자세합니다.

<div class="callout"><strong>확인 문제 4</strong>밤 9시에만 한 시간 몰리고 나머지 시간에는 거의 비어 있는 함수입니다. 바쁜 한 시간의 사용률은 50%입니다. 옮기면 쌀까요?<details><summary>답 보기</summary>하루 평균으로 보세요. 50%가 한 시간뿐이면 하루 평균은 약 2%라 본전(8.3%, 디스크 제외)에 못 미칩니다. 바쁜 시간에만 서버를 띄우고 나머지는 0으로 줄이는 방법이 있지만, 서버가 뜨는 몇 분은 일반 Lambda로 넘겨야 합니다.</details></div>

<h2 id="scope">10. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 잰 것 | 사용률, 응답 시간, 429 비율, 넘어간 비율, 전역 변수가 섞인 횟수, 서버가 늘어난 시각과 대수, 디스크 크기 |
| 공개 가격으로 계산한 것 | 모든 비용. 청구서가 아닙니다 |
| 추정한 것 | 8장의 "없음"과 317달러. 한 번 관찰한 45%와 두 가지 가정에 기댄 계산입니다 |
| 문서와 발표로만 확인한 것 | 4장의 Honeycomb 이야기와 숫자, 언어별 기본값과 전역 변수 동작(Node.js 제외), 9장의 표, 0까지 줄이기, 서버를 나눠 쓰기, 서버를 늘리는 구성 요소와 순서, 시간이 초과된 코드가 계속 도는 점 |
| 제 판단 | 9장의 네 질문, "45% 아래로 잡으라"는 권고, 같은 부하에서 대수가 달랐던 이유, 다시 시도가 소용없었던 이유 |
| 확인하지 못한 것 | 다른 인스턴스 종류와 언어, 하루 이상 돌렸을 때의 변화, 실제 DB를 붙인 결과, 가용 영역이 멈출 때, Savings Plans를 적용한 청구액 |

**작은 실험입니다.** 서버 3대, 함수 하나, 하루에 잰 결과입니다. 응답 시간은 같은 리전의 서버에서 SDK로 부른 클라이언트 쪽 시간입니다. 표에 적은 비용에는 인스턴스와 관리비, 요청, 실행 시간만 있고 디스크, 로그, 서버가 뜨고 꺼지는 시간은 빠져 있습니다.

**일반 Lambda의 CPU는 섞여 있었습니다.** Managed Instances와 같은 Graviton4에서 돈 요청은 2,048 MB 함수가 45%, 512 MB 함수가 32%였습니다. 계산 위주의 비교에는 이 차이도 들어 있습니다.

환경은 Node.js 24, arm64, AWS SDK for JavaScript 3.1197.0입니다. M9g(Graviton5)는 서울의 가격 API에 Managed Instances 관리비 항목이 없어 가격을 확인할 수 있는 M8g로 쟀습니다.

Managed Instances는 정식 출시된 기능입니다. [2025년 11월에 나왔고](https://aws.amazon.com/about-aws/whats-new/2025/11/aws-lambda-managed-instances/) [2026년 6월에 서울을 포함한 대부분의 상용 리전으로 넓어졌습니다](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-lambda-managed-instances-region-expansion/). Java 21, Python 3.13, Node.js 22, .NET 8 이상과 Rust를 [지원합니다](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-runtimes.html).

<div class="callout bad"><strong>따라 할 때: 지우는 장치를 먼저 만드세요</strong>서버는 아무도 부르지 않아도 요금이 나갑니다. 샘플의 <code>lab.sh</code>는 서버보다 먼저 <strong>정해진 시각에 스택을 지우는 예약</strong>을 만듭니다. 관리형 인스턴스는 EC2 조회에 그냥은 나오지 않습니다. 남았는지 볼 때는 <code>--include-managed-resources</code>를 붙이세요.</div>

만들다가 만난 함정이 하나 더 있습니다. CloudFormation은 배포할 때 실행용 버전(`$LATEST.PUBLISHED`)을 스스로 만듭니다. 템플릿에 `AWS::Lambda::Version`까지 넣었더니 버전 두 개가 각각 실행 환경 3개를 띄워 **서버가 6대**가 됐습니다. 배포한 뒤에는 대수부터 세어 보세요.

이 실험의 비용은 약 **1.6달러**로 추정합니다. 처음 잰 자동 확장이 제가 건 상한에 걸려 있어서, 상한을 풀고 한 번 더 쟀습니다. 서버가 뜨고 줄어든 시각과 디스크 크기는 [관찰 기록](/assets/data/lambda-managed-instances-break-even/measured/observations.txt)에, 추가 측정의 대수 변화는 [대수 기록](/assets/data/lambda-managed-instances-break-even/measured/fleet-uncapped.txt)에 있습니다. 만든 자원은 모두 지웠고 [남은 것이 없는지 조회로 확인했습니다](/assets/data/lambda-managed-instances-break-even/measured/teardown.txt).

<h2 id="refs">11. 참고 자료</h2>

- 사례: [re:Invent 2026 COM303, Honeycomb](https://youtu.be/LgdiV_LFQbM) · Lambda 실행 방식: [re:Invent 2026 SVS207](https://youtu.be/leHLskRle6o)
- Managed Instances: [소개](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances.html) · [확장](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-scaling.html) · [실행 환경](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-execution-environment.html) · [Node.js](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-nodejs-runtime.html) · [모범 사례](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-best-practices.html) · [Trusted Advisor의 후보 찾기](https://docs.aws.amazon.com/lambda/latest/dg/lambda-managed-instances-trusted-advisor.html)
- 가격: [Lambda](https://aws.amazon.com/lambda/pricing/) · [EC2 온디맨드](https://aws.amazon.com/ec2/pricing/on-demand/) · [EBS](https://aws.amazon.com/ebs/pricing/) · [NAT 게이트웨이](https://aws.amazon.com/vpc/pricing/) · [PrivateLink](https://aws.amazon.com/privatelink/pricing/)
- 이 글의 [스크립트와 원자료](/assets/data/lambda-managed-instances-break-even/README.md)
