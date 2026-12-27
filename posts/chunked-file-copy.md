---
title: "큰 파일을 통째로 다시 올리지 않고 고치고 복사하는 방법"
date: 2026-12-26
updated: 2026-12-27
order: 33
description: "100GB 게임 파일에서 글자 하나를 고치면 100GB를 다시 올려야 할까요? 파일을 조각과 목록으로 나눠 S3와 DynamoDB에 두고, 다시 올리는 양, 1TiB 복사 시간, 늘어나는 요금과 지우기 사고까지 서울 리전에서 쟀습니다."
tags: aws, s3, dynamodb, storage, reinvent
---

# 큰 파일을 통째로 다시 올리지 않고 고치고 복사하는 방법

<p class="lead">100GB짜리 게임 파일에서 글자 하나를 고쳤습니다. 100GB를 다시 올려야 할까요? 옆 팀에 복사본을 주려면 100GB를 또 저장해야 할까요? 파일을 <strong>작은 조각들과 조각의 목록</strong>으로 나눠 두면 둘 다 아닙니다. 그렇게 동작하는 작은 저장소를 S3와 DynamoDB로 만들어 2026년 12월 26일 서울 리전에서 쟀습니다.</p>

<div class="callout"><strong>먼저 결론</strong>1GiB 파일 가운데에 1KiB를 끼우고 다시 올릴 때 보낸 양은 통째로 올리면 1GiB, 조각으로 나누면 <b>약 193KiB</b>였습니다. 1TiB 파일의 복사는 S3 객체 복사가 1분 2초, 목록을 가리키는 이름만 새로 적는 복사가 <b>0.02초</b>였습니다. 대신 처음 올릴 때와 읽을 때의 요청 요금과 시간이 늘고, 안 쓰는 조각을 지우는 일이 위험해집니다. 압축하거나 암호화한 파일은 고친 뒤 다시 올리는 양이 거의 줄지 않습니다. 내 파일에 맞는지는 <a href="#fit">8장</a>에서, 직접 해 보려면 <a href="#try">9장</a>에서 시작하세요.</div>

<nav class="toc" markdown="1">

**목차**

1. [글자 하나에 100GB](#why)
2. [조각의 이름은 내용에서](#name)
3. [자르는 자리: 위치와 내용](#cut)
4. [결과: 다시 보낸 양](#sent)
5. [결과: 이름만 적는 복사](#copy)
6. [둘이 동시에 올릴 때](#race)
7. [대가: 요금, 읽기, 지우기](#price)
8. [효과가 사라지는 파일](#fit)
9. [직접 해 보기](#try)
10. [측정 범위와 비용](#scope)
11. [참고 자료](#refs)

</nav>

<h2 id="why">1. 글자 하나에 100GB</h2>

먼저 이 글에 나오는 말입니다.

- **S3**: 파일을 통째로 저장하고 HTTP 요청으로 주고받는 저장소. 저장한 파일 하나를 **객체**, 객체를 담는 단위를 **버킷**이라고 부릅니다
- **DynamoDB**: 짧은 기록을 이름으로 찾는 표
- **PUT, GET**: 올리기 요청 한 번, 받기 요청 한 번. 요청마다 요금이 붙습니다
- **KiB, MiB, GiB, TiB**: 1,024배씩 커지는 크기. 1GiB는 약 10억 7천만 바이트이고, 영어 글자 하나가 1바이트입니다. KB, GB, TB는 1,000배씩 커지는 비슷한 크기입니다
- **중앙값**: 여러 번 잰 값을 크기 순서로 세웠을 때 가운데 값

S3에 `game.pak`이라는 객체를 올려 뒀다고 합시다. 파일 안의 글자 하나를 고치고 같은 이름으로 다시 올리면, S3는 객체를 **통째로** 새것으로 바꿉니다. 고친 것은 1바이트지만 보내는 것은 전부입니다. 복사도 같습니다. 사본을 만들면 저장하는 양이 두 배가 됩니다.

Fortnite를 만드는 Epic Games는 수 GB짜리 파일을 조금씩 고치는 일을 다룹니다. re:Invent 2026의 [IND383 발표](https://youtu.be/cKSP28YcyFo)에서 이들은 파일을 조각내는 저장 시스템 [Lore](https://github.com/EpicGames/lore)를 소개하며 복사에 대해 이렇게 말했습니다.

> The request is 80 bytes whether you're copying a kilobyte or a terabyte.
>
> 1KB를 복사하든 1TB를 복사하든 요청은 80바이트입니다.

이 글은 Lore를 재현한 것이 **아닙니다.** 같은 원리를 Python 파일 두 개로 작게 만들어, 정말 그런지와 대신 무엇을 내야 하는지를 잰 기록입니다. "80바이트"도 Epic의 수치이고, 우리 샘플의 값은 [5장](#copy)에 따로 적었습니다.

<h2 id="name">2. 조각의 이름은 내용에서</h2>

파일을 조각으로 나눠 조각마다 객체 하나로 저장합니다. 이때 객체의 이름을 "3번째 조각"처럼 순서로 짓지 않고 **조각의 내용으로 계산한 해시값**으로 짓습니다. 여기서는 SHA-256을 쓰고, 이 값을 **지문**이라고 부르겠습니다. 이름이 내용에서 나오는 저장 방식을 내용 주소 지정(content addressing)이라고 합니다.

```text
조각의 내용(약 64KiB)  →  SHA-256  →  S3의 이름
"...hero.mesh..."                      c/9b02d7…
```

(이름은 예시입니다.)

지문을 이름으로 쓰면 세 가지가 따라옵니다.

- **같은 내용은 이름도 같습니다.** 파일이 달라도 똑같은 조각은 한 번만 저장하면 됩니다.
- **조각은 바뀌지 않습니다.** 내용이 바뀌면 이름도 바뀌므로 새 조각이 됩니다. 덮어쓰는 일이 없습니다.
- **망가진 조각을 알아챕니다.** 받은 내용으로 지문을 다시 계산해 이름과 견주면 됩니다.

원래 파일로 되돌리려면 조각의 순서를 알아야 합니다. 그래서 조각의 이름과 길이를 차례로 적은 **목록**을 하나 만듭니다. 파일을 고친 뒤에는 새 목록을 옛 목록과 견줘, **옛 목록에 없는 조각만** 올립니다.

<h2 id="cut">3. 자르는 자리: 위치와 내용</h2>

이제 어디서 자를지가 문제입니다. 가장 쉬운 방법은 64KiB마다 자르는 것입니다. 그런데 맨 앞에 한 글자를 끼우면 어떻게 될까요?

<figure class="diagram" id="fig-cut">
  <a href="/assets/chunk-copy-cut.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/chunk-copy-cut-mobile.svg" width="360" height="416">
    <img class="chunk-copy-figure" src="/assets/chunk-copy-cut.svg" width="960" height="446" loading="lazy" alt="A부터 L까지 열두 글자의 파일 맨 앞에 느낌표를 끼운다. 세 글자마다 자르면 자르는 자리는 그대로인데 글자가 한 칸씩 밀려, ABC가 !AB로, DEF가 CDE로 바뀌고 모든 조각이 새 조각이 된다. 예로 정한 D, F, J 뒤에서 자르면 자르는 자리가 글자를 따라가므로 !ABCD만 새 조각이고 EF, GHIJ, KL은 그대로다.">
  </picture></a>
  <figcaption>세 글자마다 자르면 자리는 그대로이고 글자가 밀립니다. 내용을 보고 자르면 자리가 글자를 따라갑니다. <a href="/assets/chunk-copy-cut.svg">데스크톱 그림 확대</a> · <a href="/assets/chunk-copy-cut-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

64KiB마다 자르면 자르는 자리가 파일 앞에서 센 거리로 정해집니다. 앞에 1바이트를 끼우면 뒤의 모든 조각이 1바이트씩 밀리고 해시도 모두 바뀝니다. 그래서 거리 대신 내용으로 자리를 정합니다. 파일을 한 바이트씩 읽으며 **최근 32바이트로 계산한 값이 아주 작아지는 자리**에서 자릅니다. 그 자리는 앞에 무엇이 끼어들든 같은 내용을 따라다닙니다. 이것을 내용 기준 분할(content-defined chunking)이라고 합니다.

40KB짜리 파일 앞에 `!` 하나를 끼우고 조각 이름의 앞 네 글자를 찍어 봤습니다. `*`가 새 조각입니다.

```text
고정 크기(4KiB)
  전: 2b31 404e f5b3 7d80 c9f3 e75c c408 f409 751e 2b97
  후: 2c0a* a1f8* 84e5* 5ade* 2f82* 6e92* 052e* be71* c02f* 3515*
내용 기준(평균 4KiB 안팎)
  전: 13b4 3cfe bf67 9b9a cafa 4653 4781 58f4 33ad
  후: e6f2* 3cfe bf67 9b9a cafa 4653 4781 58f4 33ad
```

핵심 코드는 짧습니다. `GEAR`는 바이트 값마다 정해 둔 난수표입니다.

```python
h = (h << 1) + GEAR[b]       # 32비트만 남긴다. 32바이트 전의 값은 밀려나 사라진다
if h < limit:                # limit를 낮추면 드물게 잘려 조각이 커진다
    cut_here()
```

너무 작거나 큰 조각이 나오지 않게 최소와 최대 크기도 둡니다. 샘플은 [FastCDC](https://www.usenix.org/conference/atc16/technical-sessions/presentation/xia)라는 논문의 방식을 따랐고, 기본 크기는 [Lore가 고른 값](https://github.com/EpicGames/lore/blob/4c50dc46080e2e94748ec82ec15986218d2a230f/docs/developing/decisions/00010-fragment-max-size.md)처럼 기대 64KiB, 최대 256KiB입니다. 1GiB는 실제로 14,296조각, 평균 73KiB가 됐습니다.

### 크기를 고르게 만드는 두 기준값

`limit`가 하나뿐이면 조각의 크기가 들쭉날쭉합니다. 그래서 [chunks.py](/assets/data/chunked-file-copy/scripts/chunks.py)는 기준값을 둘 두고, 조각이 기대 크기를 지났는지에 따라 바꿔 씁니다.

```python
n, low, high = len(data), avg // 4, avg * 4
loose = (1 << 32) // avg * 4                # 기대 크기를 지나면 쉽게 자르고
strict = (1 << 32) // avg // 4              # 지나기 전에는 어렵게 자른다
```

해시는 32비트 값이고 고르게 퍼진다고 보면, 한 바이트를 지날 때 잘릴 확률은 기준값을 2의 32제곱으로 나눈 값입니다. 기대 크기 64KiB라면 이렇게 됩니다.

| 조각의 길이 | 하는 일 | 한 바이트마다 잘릴 확률 |
|---|---|---|
| 16KiB까지 | 자르지 않음 | 0 |
| 16~64KiB | 어려운 기준(`strict`) | 256Ki분의 1 |
| 64~256KiB | 쉬운 기준(`loose`) | 16Ki분의 1 |
| 256KiB | 무조건 자름 | 1 |

이 표로 평균을 계산하면 16 + 43.77 + 13.26 = **73.0KiB**입니다. 둘째 줄에서 잘리지 않고 셋째 줄까지 가는 조각이 83%라서 평균이 64KiB보다 큽니다. 실제 평균은 73.3KiB였습니다. 256KiB까지 잘리지 않을 확률은 약 20만분의 1이고, 실제로도 최대 크기에 걸린 조각은 하나도 없었습니다. 다만 이것은 무작위 바이트의 이야기입니다. 같은 바이트가 길게 이어지면 해시도 같은 값에 머뭅니다. 바이트 값 256가지로 3MiB씩 만들어 이 코드로 잘라 보니 모두 최대 크기인 256KiB로만 잘렸습니다(글을 고치며 더한 확인).

한 바이트씩 도는 반복문은 Python에서 느립니다. 샘플은 같은 값을 배열 덧셈 다섯 번으로 구합니다. 옆 칸과 더하면 2바이트, 그 결과를 두 칸 옆과 더하면 4바이트의 해시가 되는 식으로 두 배씩 늘려 32바이트에 닿습니다.

```python
h = GEAR[block]
for s in (1, 2, 4, 8, 16):
    h[s:] += h[:-s] << np.uint32(s)
```

파일은 4MiB씩 나눠 여러 스레드가 훑습니다. 이때 앞 구간의 마지막 31바이트를 겹쳐 읽습니다. 겹치지 않으면 구간의 첫머리에서 해시가 달라져, 파일을 어떻게 나눠 읽었느냐에 따라 자르는 자리가 바뀝니다.

<div class="callout"><strong>확인 문제 1</strong>파일 길이는 그대로 두고 가운데 1KiB를 다른 내용으로 <b>덮어썼습니다.</b> 고정 크기로 자른 파일에서는 새 조각이 몇 개일까요?
<details><summary>답 보기</summary>1개나 2개입니다. 뒤의 내용이 밀리지 않으므로 고친 자리가 걸친 조각만 바뀝니다. 길이가 변하지 않는 파일(디스크 이미지, 일부 데이터베이스 파일)이라면 단순한 고정 크기로도 충분합니다.</details></div>

<h2 id="sent">4. 결과: 다시 보낸 양</h2>

무작위 바이트로 만든 1GiB 파일을 올린 뒤, 1KiB를 끼우거나 덮어쓰고 다시 올렸습니다.

<figure class="diagram" id="fig-sent">
  <a href="/assets/chunk-copy-sent.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/chunk-copy-sent-mobile.svg" width="360" height="464">
    <img class="chunk-copy-figure" src="/assets/chunk-copy-sent.svg" width="960" height="448" loading="lazy" alt="1GiB 파일에 1KiB를 끼운 뒤 S3로 보낸 양. 맨 앞에 끼웠을 때 통째로 1.0GiB, 고정 크기 1.0GiB, 내용 기준 180KiB. 가운데에 끼웠을 때 통째로 1.0GiB, 고정 크기 591MiB, 내용 기준 193KiB. 맨 끝에 끼웠을 때 통째로 1.0GiB, 고정 크기 1KiB, 내용 기준 112KiB.">
  </picture></a>
  <figcaption>가운데는 전체의 40~60% 사이 아무 자리입니다. <a href="/assets/chunk-copy-sent.svg">데스크톱 그림 확대</a> · <a href="/assets/chunk-copy-sent-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 고친 곳 | 통째로 | 고정 크기 | 내용 기준 |
|---|---|---|---|
| 맨 앞에 끼움 | 1.0GiB<br>131번 | 1.0GiB<br>16,396번 | 180KiB<br>3번 |
| 가운데에 끼움 | 1.0GiB<br>131번 | 591MiB<br>9,466번 | 193KiB<br>3번 |
| 맨 끝에 붙임 | 1.0GiB<br>131번 | 1KiB<br>3번 | 112KiB<br>3번 |
| 맨 앞 덮어씀 | 1.0GiB<br>130번 | 128KiB<br>3번 | 179KiB<br>3번 |
| 가운데 덮어씀 | 1.0GiB<br>130번 | 128KiB<br>3번 | 156KiB<br>3번 |
| 맨 끝 덮어씀 | 1.0GiB<br>130번 | 128KiB<br>3번 | 111KiB<br>3번 |

칸마다 위는 S3로 보낸 양, 아래는 S3 PUT 요청 수의 중앙값입니다(서로 다른 파일로 3회). 통째로 올리기는 8MiB씩 나눠 보냈습니다. 되돌려받은 파일 69개는 모두 해시가 원본과 같았습니다.

끼운 자리와 상관없이 내용 기준은 데이터 조각이 거의 늘 **1개**만 새로 생겼습니다. 끼우기와 덮어쓰기, 앞과 가운데와 끝, 조각 크기 다섯 가지를 600번 계산해도 599번이 1개, 한 번이 2개였습니다(맨 앞과 맨 끝은 자리가 하나뿐이라, 자리를 바꿔 본 것은 가운데 20곳입니다). 자르는 자리를 찾으려면 파일을 처음부터 끝까지 읽어야 합니다. **보내는 양은 줄어도 읽는 양은 줄지 않습니다.**

### 다시 올릴 때 일어나는 일

[store.py](/assets/data/chunked-file-copy/scripts/store.py)의 `push`는 이 순서로 움직입니다.

1. DynamoDB에 "올리는 중"이라고 적습니다. [7장](#price)의 청소를 막는 표시입니다.
2. 이름이 가리키는 옛 목록을 받아, 이미 있는 조각의 해시를 모읍니다.
3. 새 파일을 자르고, 모은 해시에 없는 조각만 S3에 올립니다. 목록은 조각을 다 올린 뒤에 올립니다.
4. DynamoDB의 이름을 새 목록으로 바꾸고, 같은 트랜잭션(모두 되거나 모두 안 되는 묶음)에서 1의 표시를 지웁니다.

표에서 내용 기준의 PUT이 3번인 까닭이 여기에 있습니다. 목록도 길면 파일처럼 토막 내어 올리므로(아래 "조각보다 무거운 목록") **새 조각 1개, 그 조각이 적힌 목록 토막 1개, 토막들의 이름을 적은 맨 위 목록 1개**입니다. 옛 목록을 받느라 GET도 7~8번 보냅니다. [9장](#try)의 100MiB 파일은 PUT이 2번입니다. 목록이 약 50KB로 기대 크기 64KiB보다 작아서 토막 내지 않고 하나로 끝나기 때문입니다.

옛 목록과 견주는 방식이라 **S3에 "이 조각이 있나요?"라고 묻지 않습니다.** 조각 14,296개를 하나씩 물으면 그 요청만으로 시간이 걸립니다. 대신 약점이 있습니다. 옛 목록에 없는 조각은 다른 파일이 이미 올려 뒀어도 다시 보냅니다. 닮은 파일이 있다면 `--like`로 그 이름을 알려 주면 됩니다. 이때는 자기 옛 목록 대신 그 이름의 목록과 견줍니다.

### 예상과 달랐던 것: 빠른 서버에서는 시간이 그대로

보낸 양이 수천분의 일이 됐으니 시간도 확 줄 거라 봤습니다. 아니었습니다. 가운데에 끼운 파일을 다시 올리는 데 통째로는 1.7초, 내용 기준도 1.7초였습니다. 이 서버는 S3와 아주 빠른 길로 이어져 있어 1GiB를 보내는 일이 순식간이고, 조각 쪽은 파일 전체에서 자를 자리를 찾고 지문을 계산하는 데 그만큼 쓴 것으로 보입니다(단계별로 재지는 않았습니다). 자리를 찾을 필요가 없는 고정 크기로 덮어쓴 파일을 올릴 때는 0.93초였습니다. 모두 파일을 메모리에 읽어 둔 상태에서 잰 시간입니다.

차이는 **느린 회선**에서 납니다. 100Mbps 회선이라면 1GiB를 보내는 데만 약 86초, 193KiB는 0.02초입니다(대역폭으로 나눈 계산값). 집이나 사무실에서 올리는 사람에게 의미가 있고, AWS 안에서 옮기는 일이라면 시간 말고 저장량을 보고 고르세요.

### 조각보다 무거운 목록

고친 조각은 하나인데 PUT은 여러 번입니다. 목록도 새로 올려야 하기 때문입니다. 조각마다 36바이트(해시 32 + 길이 4)를 적으면 1GiB의 목록은 503KiB입니다. **고친 조각보다 일곱 배쯤 무겁습니다.**

그래서 목록도 파일처럼 다시 잘랐습니다. 그러면 목록에서도 바뀐 토막만 올리면 됩니다. [Lore의 설계 문서](https://github.com/EpicGames/lore/blob/4c50dc46080e2e94748ec82ec15986218d2a230f/docs/explanation/system-design.md)도 같은 방법을 씁니다. 가운데에 끼운 경우 새 조각까지 합쳐 보낼 양은 목록을 통째로 올리면 587KiB, 잘라 올리면 151KiB였습니다(20회 계산의 중앙값).

### S3만으로 줄이는 방법

조각 없이도 업로드는 줄일 수 있습니다. 큰 객체를 여러 부분으로 나눠 올리는 S3의 멀티파트 업로드는 [기존 객체의 일부를 S3 안에서 복사해](https://docs.aws.amazon.com/AmazonS3/latest/userguide/CopyingObjectsMPUapi.html) 새 객체의 한 부분으로 쓸 수 있습니다. 앞부분 복사, 고친 부분만 업로드, 뒷부분 복사로 이으니 보낸 양은 5MiB였습니다(마지막이 아닌 부분은 5MiB가 최소). 시간은 10.3초로 통째로 올릴 때보다 오히려 길었습니다. 앞뒤를 각각 한 덩어리로 복사해서인데, [5장](#copy)에서 보듯 S3 복사는 잘게 나눠 동시에 보내야 빠릅니다. 서버에 프로그램을 더 두지 않아도 되지만 **고친 자리를 미리 알아야 하고**, 옛 버전을 남기려면 1GiB를 더 저장해야 합니다.

<h2 id="copy">5. 결과: 이름만 적는 복사</h2>

조각과 목록은 한번 만들면 바뀌지 않습니다. 바뀌는 것은 "`game.pak`이 지금 어느 목록인가" 하나뿐입니다. 그것만 DynamoDB에 둡니다.

<figure class="diagram" id="fig-names">
  <a href="/assets/chunk-copy-names.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/chunk-copy-names-mobile.svg" width="360" height="526">
    <img class="chunk-copy-figure" src="/assets/chunk-copy-names.svg" width="960" height="426" loading="lazy" alt="DynamoDB에는 이름이, S3에는 목록과 조각이 있다. 우리 팀의 game.pak이라는 이름은 목록을 가리키고, 목록은 조각들을 가리킨다. 복사하면 옆 팀의 game.pak이라는 이름이 하나 더 생겨 같은 목록을 가리킨다. 목록과 조각은 그대로다.">
  </picture></a>
  <figcaption>이름만 바뀌고, 목록과 조각은 한번 쓰면 바뀌지 않습니다. <a href="/assets/chunk-copy-names.svg">데스크톱 그림 확대</a> · <a href="/assets/chunk-copy-names-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

옆 팀에 줄 복사본은 **같은 목록을 가리키는 이름을 하나 더 적는 것**으로 끝납니다. 나중에 옆 팀이 자기 파일을 고치면 그때 달라진 조각만 새로 생깁니다. 우리 팀의 파일은 그대로입니다.

<figure class="diagram" id="fig-time">
  <a href="/assets/chunk-copy-time.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/chunk-copy-time-mobile.svg" width="360" height="384">
    <img class="chunk-copy-figure" src="/assets/chunk-copy-time.svg" width="960" height="460" loading="lazy" alt="S3 객체 복사와 이름만 적는 복사의 중앙값. 1MiB: S3 63밀리초, 이름만 24밀리초. 1GiB: S3 1.2초, 이름만 23밀리초. 10GiB: S3 2.0초, 이름만 22밀리초. 100GiB: S3 7.2초, 이름만 20밀리초. 1TiB: S3 1분 2초, 이름만 20밀리초.">
  </picture></a>
  <figcaption>크기마다 10회(100GiB는 5회, 1TiB는 3회)의 중앙값입니다. S3 쪽은 한 번에 복사하기와 나눠 복사하기 중 빠른 값입니다. <a href="/assets/chunk-copy-time.svg">데스크톱 그림 확대</a> · <a href="/assets/chunk-copy-time-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 크기 | S3, 나눠서 | S3, 한 번에 | 이름만 |
|---|---|---|---|
| 1MiB | 0.22초 | 0.06초 | **0.02초** |
| 1GiB | 1.2초 | 14.9초 | **0.02초** |
| 4GiB | 1.5초 | 55.6초 | **0.03초** |
| 10GiB | 2.0초 | 불가(5GB 초과) | **0.02초** |
| 100GiB | 7.2초 | 불가(5GB 초과) | **0.02초** |
| 1TiB | 1분 2초 | 불가(5GB 초과) | **0.02초** |

1TiB도 1MiB도 이름만 적는 데 걸린 시간은 거의 같았습니다. 파일 크기를 전혀 보지 않기 때문입니다. 샘플은 원본의 이름을 읽고(100바이트), 원본이 그대로인지 확인하면서 새 이름을 적습니다(732바이트, 둘 다 HTTP 헤더를 뺀 본문 크기). DynamoDB 요청 두 번이고 S3에는 아무것도 보내지 않습니다. 발표의 80바이트보다 큰 것은 표와 항목의 이름을 글자(JSON)로 보내는 DynamoDB API를 그대로 썼기 때문으로 보입니다. 80바이트가 무엇까지 센 값인지는 발표에 나오지 않습니다.

**S3 복사가 느리다는 뜻은 아닙니다.** 1TiB를 128MiB씩 요청 8,194번으로 나누고 256개씩 동시에 보내자 1분 2초에 끝났습니다. 짐작한 것보다 훨씬 빨랐습니다. 다만 설정을 많이 탑니다. 5GB까지 쓸 수 있는 `CopyObject` 한 번으로는 4GiB에 55.6초가 걸렸고, 같은 4GiB를 64MiB씩 나눠 복사하면 1.5초였습니다. AWS CLI의 기본 설정(`aws s3 cp`)은 10GiB에 25.4초로, 동시에 256개를 보낸 설정(2.0초)의 13배였습니다.

S3 쪽 설정은 10GiB를 두 번씩 복사해 보고 가장 빠른 것으로 골랐습니다.

| 동시 요청 | 파트 16MiB | 파트 64MiB | 파트 256MiB |
|---|---|---|---|
| 64개 | 4.4초, 3.1초 | 2.6초, 2.6초 | 3.6초, 3.5초 |
| 128개 | 2.2초, 1.7초 | 1.6초, 1.7초 | 3.2초, 3.5초 |
| 256개 | 2.5초, 1.4초 | **1.2초, 1.3초** | 27.5초, 3.9초 |

파트가 크면 요청 하나가 오래 걸리고, 작으면 요청 수가 늘어납니다. 27.5초처럼 한 번씩 크게 튀는 값도 있으니 한 번만 재고 고르지 마세요. 본 측정에서 10GiB는 열 번에 1.3~2.2초였습니다. AWS CLI는 같은 10GiB를 8MiB씩 나눠 요청 1,283번을 보냈고, 동시에 보내는 요청의 [기본값은 10개](https://docs.aws.amazon.com/cli/latest/topic/s3-config.html)입니다. 느린 까닭은 여기에 있다고 봅니다.

### 이름만 적는 복사의 코드

```python
ref = self.need(name)
self.write(("ConditionCheck", {"Key": {"name": {"S": name}}, "ConditionExpression": "root = :root",
                               "ExpressionAttributeValues": {":root": {"B": ref["root"]}}}),
           ("Put", {"Item": self.item(new, ref), "ConditionExpression": "attribute_not_exists(#n)",
                    "ExpressionAttributeNames": {"#n": "name"}}))
```

`write`는 DynamoDB의 [트랜잭션](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)이라 두 줄이 모두 되거나 모두 안 됩니다. 첫 줄은 원본이 방금 읽은 목록을 아직 가리키는지 봅니다. 이 확인이 없으면, 읽은 뒤 누가 원본을 지우고 청소까지 마쳤을 때 **조각이 없는 목록을 가리키는 복사본**이 생길 수 있습니다. 둘째 줄은 이미 있는 이름을 덮어쓰지 않게 합니다.

적는 항목은 새 이름, 맨 위 목록의 해시(`root`), 목록의 단계 수(`depth`), 크기, 파일 전체의 해시, 자르는 방법과 기대 크기뿐입니다. 파일이 커져도 항목의 크기는 거의 같아서 요청도 729~738바이트를 벗어나지 않았습니다.

시간보다 큰 차이는 저장량입니다. 객체를 복사하면 1TiB가 더 생겨 매달 약 26달러가 붙고, 이름만 적으면 조각이 갈라질 때까지 늘지 않습니다.

큰 파일은 1GiB를 이어 붙여 만들었습니다. S3 객체 쪽은 정말 1TiB짜리 객체이고, 조각 쪽은 같은 조각이 되풀이되는 1TiB의 목록입니다. 실제로 저장한 조각은 1GiB분입니다. 이름만 적은 복사본은 1GiB 이상의 크기마다 아무 곳 다섯 군데를 읽어 원본과 같은 것을 확인했습니다. S3 복사본은 크기만 확인하고 지웠습니다.

<div class="callout"><strong>확인 문제 2</strong>우리 팀이 원본을 지우면 옆 팀의 복사본은 어떻게 될까요?
<details><summary>답 보기</summary>이름만 지웠다면 멀쩡합니다. 옆 팀의 이름이 여전히 목록을 가리킵니다. 하지만 "원본의 조각"까지 지우면 옆 팀의 파일이 깨집니다. 7장에서 실제로 깨뜨려 봅니다.</details></div>

<h2 id="race">6. 둘이 동시에 올릴 때</h2>

두 사람이 같은 조각을 동시에 올릴 수 있습니다. 내용이 같으니 덮어써도 탈은 없지만, 버전 관리를 켠 버킷이라면 똑같은 조각이 겹겹이 쌓입니다. S3의 [조건부 쓰기](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)를 쓰면 "이 이름이 없을 때만" 저장합니다.

```python
s3.put_object(Bucket=bucket, Key="c/" + digest.hex(), Body=body,
              IfNoneMatch="*",                                    # 이미 있으면 거절(오류 번호 412)
              ChecksumSHA256=base64.b64encode(digest).decode())   # 이름과 내용이 다르면 거절
```

버전을 켠 버킷에 같은 64KiB 조각을 2명, 10명, 50명이 동시에 올리기를 10번씩 했습니다. 조건이 없으면 사람 수만큼 버전이 쌓였고, 조건이 있으면 **30번 모두 하나만** 저장됐습니다. 나머지는 모두 412를 받았습니다.

주의할 점이 있습니다. 이 조건은 **두 번 저장하는 것을 막을 뿐, 두 번 보내는 것은 막지 않습니다.** 거절된 요청도 샘플은 본문을 함께 보내고, [412도 요금이 붙는 응답](https://docs.aws.amazon.com/AmazonS3/latest/userguide/ErrorCodeBilling.html)입니다. 보내는 양을 줄인 것은 옛 목록과의 비교입니다.

이름은 다릅니다. 두 사람이 `game.pak`을 서로 다른 파일로 바꾸면 한 사람의 작업이 사라질 수 있습니다. 그래서 DynamoDB에는 "올리기를 시작할 때 본 목록을 아직 가리킬 때만" 바꾸라고 조건을 겁니다. 10명이 한꺼번에 바꾸기를 10번 했더니 매번 **한 명만** 성공했고, 나머지는 거절돼 다시 읽고 판단할 수 있었습니다. 발표에서 Epic이 조건부 쓰기를 쓴다고 말한 곳도 이 이름 쪽입니다. 조각 쪽의 조건부 쓰기는 이 샘플의 선택입니다.

시험하다가 버그도 하나 찾았습니다. 트랜잭션이 쓰고 있는 항목에 다른 쓰기가 닿으면 DynamoDB는 조건이 틀렸다는 오류가 아니라 `TransactionConflictException`을 냅니다. "졌다"가 아니라 "지금 붐빈다"는 뜻이니 다시 시도해야 합니다. 처음 코드는 이것을 재시도하지 않아 멈췄습니다. 지금은 둘을 나눕니다.

| 돌아온 오류 | 뜻 | 하는 일 |
|---|---|---|
| `ConditionalCheckFailed`(항목 하나만 쓸 때는 `ConditionalCheckFailedException`) | 조건이 맞지 않음. 남이 먼저 바꿨거나, 청소 중이거나, 이미 있는 이름 | 다시 시도하지 않고 사용자에게 알림 |
| `TransactionConflict`(항목 하나만 쓸 때는 `TransactionConflictException`) | 같은 항목을 동시에 쓰는 중 | 0.05초부터 두 배씩 늘리고 무작위 시간을 더해 여섯 번까지 다시 |

**이 조건은 올리기가 겹쳤을 때만 막습니다.** 어제 받아 고친 파일을 오늘 올리면, 그사이 동료가 올린 수정이 있어도 그대로 덮어씁니다. 이것까지 막으려면 파일을 받을 때의 목록 이름을 기억해 뒀다가 올릴 때 견줘야 합니다. 샘플에는 없습니다.

<h2 id="price">7. 대가: 요금, 읽기, 지우기</h2>

### 조각 크기의 맞바꿈

조각을 작게 자르면 고칠 때 덜 보냅니다. 대신 조각 수만큼 요청이 늘어납니다.

<figure class="diagram" id="fig-size">
  <a href="/assets/chunk-copy-size.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/chunk-copy-size-mobile.svg" width="360" height="630">
    <img class="chunk-copy-figure" src="/assets/chunk-copy-size.svg" width="960" height="380" loading="lazy" alt="1GiB 파일 기준. 1KiB 고친 뒤 보낼 양: 64KiB 151KiB, 256KiB 421KiB, 1MiB 1.67MiB, 4MiB 4.76MiB. 처음 올릴 때 PUT 요금: 64KiB 6.4센트, 256KiB 1.6센트, 1MiB 0.40센트, 4MiB 0.10센트. 전체를 되찾는 시간: 64KiB 25.0초, 256KiB 7.6초, 1MiB 3.2초, 4MiB 2.1초.">
  </picture></a>
  <figcaption>고친 뒤 보낼 양은 20회 계산, 되찾는 시간은 10회 측정의 중앙값, 요금은 계산값입니다. <a href="/assets/chunk-copy-size.svg">데스크톱 그림 확대</a> · <a href="/assets/chunk-copy-size-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 조각 | 조각 수 | 첫 PUT 요금 | 1TiB라면 | 되찾기 |
|---|---|---|---|---|
| 16KiB | 57,336개 | 25.9센트 | 264.7달러 | 재지 않음 |
| 64KiB | 14,296개 | 6.4센트 | 65.9달러 | 25.0초 |
| 256KiB | 3,544개 | 1.6센트 | 16.3달러 | 7.6초 |
| 1MiB | 879개 | 0.40센트 | 4.06달러 | 3.2초 |
| 4MiB | 222개 | 0.10센트 | 1.03달러 | 2.1초 |

1GiB 파일 기준입니다. 조각은 기대 크기, 첫 PUT 요금은 처음 올릴 때의 요청 요금, 1TiB 칸은 계산값입니다. 서울의 PUT 요금은 1,000번에 0.0045달러입니다. 64KiB 조각이면 **1GiB를 처음 올리는 요청 요금이 그 1GiB를 약 2.6달 저장하는 요금과 같습니다.** 1TiB를 처음 넣으면 약 66달러입니다.

반대로 자주 조금씩 고치면서 **옛 버전을 남긴다면** 역전됩니다. 통째로 저장하면 한 벌마다 매달 2.5센트가 붙지만 조각으로는 고친 만큼만 늘어납니다. 세 벌쯤을 한 달 두면 처음 낸 요청 요금을 넘습니다(계산). 옛 버전을 바로 지우는 파일이라면 요금으로는 이득이 거의 없습니다.

읽을 때는 조각을 모아야 합니다. 조각마다 GET 요금이 붙어, 64KiB 조각으로 된 1TiB를 한 번 읽으면 약 5.1달러입니다. 객체 하나를 8MiB씩 읽으면 약 0.05달러입니다(계산). 시간도 더 걸립니다. 같은 1GiB를 객체 하나에서 8MiB씩 나눠 64개씩 동시에 읽으면 2.1초, 64KiB 조각을 역시 64개씩 동시에 모으면 25.0초였습니다. 처음 올릴 때도 64KiB 조각은 28.6초, 통째로는 1.8초였습니다. 샘플은 CPU 하나로 요청을 초당 500~600개 만드는 데 그쳤으므로, 빠른 언어나 여러 프로세스로 만들면 차이는 줄어들 것입니다(추정). 조각을 1MiB로 키우기만 해도 3.2초로 줄었습니다. Epic은 앞에 캐시 서버를 두고 읽기의 95% 이상을 거기서 처리한다고 말했습니다.

하나 더 있습니다. 128KB보다 작은 객체는 S3 Standard-IA 같은 저렴한 보관 등급에서 [128KB로 계산되거나 옮겨지지 않습니다](https://aws.amazon.com/blogs/storage/reducing-petabyte-scale-s3-storage-costs-with-evidence-based-lifecycle-rules/). 오래 보관할 데이터라면 조각을 크게 자르세요.

### 아직 쓰는 조각을 지우는 사고

파일을 고치거나 지우면 아무도 쓰지 않는 조각이 남습니다. 치워야 하지만 함부로 지우면 안 됩니다. 두 가지 사고를 일부러 냈습니다.

**사고 1: 원본의 조각을 지웠더니 복사본이 깨졌습니다.** 원본을 지우면서 그 조각도 함께 지우자, 복사본을 되찾을 때 `NoSuchKey`가 나왔습니다. 조각은 특정 파일의 것이 아닙니다. 그래서 샘플의 `rm`은 이름만 지우고, 청소(`gc`)는 **모든 이름에서 목록을 따라가 닿지 않는 조각만** 지웁니다.

**사고 2: 올리는 중에 청소했더니 새 파일이 깨졌습니다.** 이쪽이 더 고약합니다. 청소는 규칙대로 했기 때문입니다.

<figure class="diagram" id="fig-gc">
  <a href="/assets/chunk-copy-gc.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/chunk-copy-gc-mobile.svg" width="360" height="506">
    <img class="chunk-copy-figure" src="/assets/chunk-copy-gc.svg" width="960" height="374" loading="lazy" alt="막지 않으면: 올리는 쪽이 조각을 먼저 저장한다. 그때 청소가 이름이 없는 조각을 찾아 지운다. 올리는 쪽이 이름을 적는다. 이름은 있는데 조각이 없는 깨진 파일이 된다. 막으면: 올리는 쪽이 올리는 중이라는 표시를 남긴다. 청소는 표시를 보고 시작하지 않는다. 이름을 적으면서 표시를 지운다. 파일이 온전하다.">
  </picture></a>
  <figcaption>막지 않았을 때와 표시를 두었을 때를 같은 순서로 실행한 실제 결과입니다. <a href="/assets/chunk-copy-gc.svg">데스크톱 그림 확대</a> · <a href="/assets/chunk-copy-gc-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

올리는 쪽은 조각을 먼저 저장하고 이름을 마지막에 적습니다. 순서를 바꾸면 조각이 없는데 이름만 있는 순간이 생기므로 이 순서는 맞습니다. 그런데 그 사이의 조각은 청소가 보기에 "아무 이름에서도 닿지 않는 조각"입니다. 올린 쪽은 성공했다는 답을 받고, 파일은 깨져 있었습니다.

샘플은 단순하게 막았습니다. 항목 하나(`#gate`)에 올리는 작업의 목록 `pushers`와 청소 표시 `gc`를 함께 두고, 서로의 표시가 없을 때만 자기 표시를 적습니다(주석은 글에서 달았습니다).

```python
self.gate("ADD pushers :me", "attribute_not_exists(gc)", **{":me": me})     # 올리기
self.gate("SET gc = :t", "attribute_not_exists(gc) AND attribute_not_exists(pushers)", …)     # 청소
```

두 조건이 같은 항목에 걸려 있어 동시에 와도 한쪽만 통과합니다. 올리는 사람이 여럿이면 `pushers`에 함께 적히므로 올리기끼리는 막지 않습니다. 올리는 중이면 청소가 시작하지 않고, 청소 중에는 올리기와 이름 지우기가 거절됩니다. 같은 순서를 다시 해 보니 청소가 거절됐고 파일은 온전했습니다. 복사는 청소 중에도 됩니다. 원본의 이름이 살아 있는지 확인하면서 적기 때문입니다.

조각이 상한 경우도 시험했습니다. 저장된 조각 하나를 다른 내용으로 덮어쓰자 되찾기가 "조각의 내용이 이름과 다름"이라며 멈췄습니다. 받은 내용의 해시를 이름과 견주기 때문입니다. 이름과 다른 내용을 새로 올리려 하면 S3가 `BadDigest`로 거절했습니다. 6장의 `ChecksumSHA256`이 하는 일입니다.

이 방법은 작은 팀에 맞습니다. 올리기가 끊이지 않는 서비스라면 청소할 틈이 없으니, 지울 조각을 미리 표시해 두고 한참 뒤에 다시 확인해 지우는 식의 설계가 더 필요합니다. 올리다가 프로그램이 죽으면 표시가 남아 청소가 멈춥니다. 깨지는 것보다 안전한 쪽이고, 확인한 뒤 `unlock`으로 풉니다.

<h2 id="fit">8. 효과가 사라지는 파일</h2>

조각이 쓸모 있으려면 **고치지 않은 부분의 바이트가 그대로** 있어야 합니다. 그렇지 않은 파일이 많습니다. 고친 뒤 다시 올리는 양의 이야기입니다. 이름만 적는 복사는 내용을 보지 않으므로 이런 파일에서도 그대로 빠르고 저장량도 늘지 않습니다.

| 파일 | 바꾼 것 | 새로 올릴 비율 |
|---|---|---|
| 압축하지 않은 로그 256MiB | 1KiB 끼움 | **0.04%** |
| 같은 로그를 gzip한 뒤 조각내기 | 1KiB 끼움(앞에서 10% 자리) | **90%** |
| 같은 로그를 암호화한 뒤 조각내기 | 1KiB 끼움 | **100%** |
| 리눅스 커널 6.12.122 → 6.12.123, `tar.xz` | 파일 86,682개 중 672개 | **100%** |
| 같은 커널, 압축을 푼 `tar` | 파일 86,682개 중 672개 | **65%** |

비율은 그 줄의 파일 크기를 기준으로 셌습니다. gzip의 90%는 압축하기 전 크기가 아니라 압축한 파일(약 62MiB)의 90%입니다.

- **압축**은 앞의 내용을 참고해 뒤를 줄이므로, 한 곳을 고치면 그 뒤가 모두 달라집니다. 순서를 바꾸면 됩니다. **먼저 조각내고 조각마다 압축하면** 새 조각은 다시 1개였습니다.
- **암호화**는 같은 내용도 매번 다르게 만드는 것이 목적입니다. 올리기 전에 직접 암호화하면 효과가 없습니다. S3가 저장할 때 해 주는 서버 측 암호화는 보내는 바이트를 바꾸지 않으므로 괜찮습니다. 이 실험의 버킷도 기본 암호화가 켜져 있습니다.
- **커널 tar**가 뜻밖이었습니다. 압축도 풀었고 파일은 0.8%만 달랐습니다. 하지만 tar는 파일마다 앞에 수정 시각을 적고, 두 판에 함께 있는 92,507개 항목의 시각이 모두 바뀌었습니다. 작은 변화가 **곳곳에 흩어지면** 조각마다 하나씩 걸립니다.

흩어진 정도에 따라 얼마나 달라지는지도 계산했습니다. 1GiB에 1KiB씩 여러 곳을 덮어썼을 때 새로 올릴 비율입니다(5회 중앙값).

| 고친 곳 | 고친 양 | 64KiB 조각 | 1MiB 조각 |
|---|---|---|---|
| 1곳 | 1KiB | 0.01% | 0.1% |
| 100곳 | 100KiB | 0.8% | 12% |
| 1,000곳 | 1MiB | 7.6% | 69% |
| 10,000곳 | 10MiB | 54% | 100% |

그래서 내 파일로 먼저 재 보는 편이 낫습니다. 어제 파일과 오늘 파일만 있으면 됩니다. AWS 계정은 필요 없습니다. [9장](#try)의 첫 명령 묶음에서 `pip install`까지만 먼저 실행하세요. 명령의 `tar`는 이름일 뿐이고 아무 파일이나 됩니다. 두 파일을 메모리에 모두 올리므로 합친 크기보다 메모리가 훨씬 넉넉해야 합니다. 큰 파일이라면 두 파일에서 **고친 곳이 들어 있는 구간**을 잘라서 재 보세요. 고친 곳이 빠지면 효과가 실제보다 좋게 나옵니다. 이때 나온 비율은 자른 구간의 값이라 파일 전체의 비율과는 다릅니다.

```bash
python3 measure_diff.py tar 어제.pak 오늘.pak
```

출력의 `chunk_bytes`를 `size`로 나눈 값이 새로 올릴 비율입니다. 세 줄은 기대 크기 16KiB, 64KiB, 256KiB의 결과입니다.

<div class="callout"><strong>확인 문제 3</strong>매일 밤 데이터베이스를 덤프해 gzip으로 압축하고 S3에 올립니다. 이 파일을 조각 저장소에 넣으면 저장량이 줄까요?
<details><summary>답 보기</summary>거의 줄지 않습니다. 앞쪽의 한 줄만 달라져도 그 뒤의 압축 결과가 모두 바뀝니다. 압축하지 않은 덤프를 조각내고 조각마다 압축해야 합니다. 그래도 덤프의 줄 순서가 날마다 바뀐다면 효과가 작습니다.</details></div>

<h2 id="try">9. 직접 해 보기</h2>

AWS CLI와 Python 3.9 이상, S3 버킷과 DynamoDB 표를 만들 권한이 필요합니다. 버킷은 공개 접근을 모두 막아 만듭니다. 이 절의 비용은 약 2센트입니다.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/Atom-oh/tech-blog
cd tech-blog
git sparse-checkout set assets/data/chunked-file-copy
cd assets/data/chunked-file-copy/scripts
python3 -m venv ~/chunk-copy && . ~/chunk-copy/bin/activate
pip install boto3 numpy
python3 show_cuts.py                      # 3장의 예시. AWS 없이 실행된다

export AWS_DEFAULT_REGION=ap-northeast-2
./lab.sh up && . ./lab.env
```

100MiB 파일을 올리고, 가운데에 한 줄을 끼워 다시 올립니다.

```bash
head -c 100M /dev/urandom > v1.pak
(head -c 50M v1.pak; echo hello; tail -c +52428801 v1.pak) > v2.pak
python3 store.py push v1.pak team-a/game.pak
python3 store.py push v2.pak team-a/game.pak
```

```text
team-a/game.pak: 파일 100.0 MiB, 보낸 양 100.0 MiB, S3 PUT 1,408번(이미 있던 조각 0), GET 0번
team-a/game.pak: 파일 100.0 MiB, 보낸 양 120.1 KiB, S3 PUT 2번(이미 있던 조각 0), GET 1번
```

`--method fixed`를 붙이고 이름을 `fixed/game.pak`으로 바꿔 같은 일을 하면 두 번째에 50.1MiB를 보냅니다. 무작위 파일이라 조각 수는 실행마다 조금씩, 해시는 완전히 다르게 나옵니다. 화면에는 걸린 시간도 한 줄씩 나옵니다.

이제 복사하고, 원본을 지우고, 청소한 뒤에도 복사본이 온전한지 봅니다.

```bash
python3 store.py copy team-a/game.pak team-b/game.pak
python3 store.py rm team-a/game.pak
python3 store.py gc --dry-run             # 지울 양만 보기
python3 store.py gc
python3 store.py pull team-b/game.pak out.pak
cmp v2.pak out.pak && echo 같음
```

```text
team-b/game.pak: 100.0 MiB 복사, S3 요청 0번, DynamoDB 읽기 1번과 쓰기 1번
이름을 지움: team-a/game.pak
…
out.pak: 100.0 MiB, S3 GET 1,408번, sha256 85d6543b2d83bbe9… 원본과 같음
같음
```

끝나면 지웁니다. 버킷과 표가 정말 없어졌는지 다시 물어봅니다.

```bash
./lab.sh down
```

시험용 샘플입니다. 파일을 메모리에 모두 올리므로 큰 파일에는 큰 메모리가 필요합니다. 여러 고객이 함께 쓰는 서비스라면 **조각을 나눠 쓰는 것과 보여 주는 것을 분리**해야 합니다. 해시만 알면 남의 조각을 꺼낼 수 있거나, "이미 있음"이라는 답으로 남의 파일이 있는지 알 수 있기 때문입니다. 발표에서 Epic은 이용자마다 가진 조각의 기록을 따로 두고, 없는 조각은 "금지"가 아니라 "없음"으로 답한다고 했습니다. 샘플에는 이 기능이 없습니다.

<h2 id="scope">10. 측정 범위와 비용</h2>

- **직접 측정**: 2026년 12월 26일, 서울 리전. 시간은 사설 서브넷의 `c8gn.2xlarge` 서버에서 조건을 섞어 번갈아 쟀습니다. 올리기 69번, 복사 136번, 읽기 60번, 동시 올리기 60회, 이름 경쟁 10회
- **계산만 한 것**: 조각 크기의 평균과 최대에 걸릴 확률, 조각 크기별로 다시 보낼 양(조건마다 20회), 흩어진 수정, 압축과 암호화, 커널 비교. S3에 보내지 않고 조각의 이름만 견줬습니다. 요금은 계산한 조각과 목록의 수에 서울 가격을 곱한 값이고 청구서로 확인하지 않았습니다
- **인용**: Epic의 80바이트, 95%, 이용자 분리는 발표 내용입니다. Lore의 조각 크기와 목록 나누기는 공개 저장소의 문서(커밋 `4c50dc4`)에서 확인했습니다
- **버전**: Python 3.9.25, boto3 1.42.97, NumPy 2.0.2, Amazon Linux 2023(arm64)
- **확인하지 못한 것**: Lore와의 성능 비교, 실제 게임 파일, 서로 다른 조각으로 채운 1TiB의 읽기와 청소, 다른 리전
- **비용**: 실험 전체는 약 3달러로 추정합니다. 이 서버와 S3 PUT 요청이 대부분입니다

[측정 전에 적은 계획과 달라진 점](/assets/data/chunked-file-copy/plan.md), 스크립트와 원자료는 [데이터 폴더](/assets/data/chunked-file-copy/)에 있습니다. 실험 자원은 모두 지우고 [남은 것이 없음을 확인했습니다](/assets/data/chunked-file-copy/measured/teardown.txt).

<h2 id="refs">11. 참고 자료</h2>

- [re:Invent 2026 IND383: An Epic Tale, Hyperscale Storage & Compute for the Fortnite Ecosystem](https://youtu.be/cKSP28YcyFo)
- [Lore 저장소(MIT)](https://github.com/EpicGames/lore)와 [시스템 설계 문서](https://github.com/EpicGames/lore/blob/4c50dc46080e2e94748ec82ec15986218d2a230f/docs/explanation/system-design.md)
- [FastCDC 논문(USENIX ATC 2016)](https://www.usenix.org/conference/atc16/technical-sessions/presentation/xia)
- [S3 조건부 쓰기](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)와 [출시 공지(2024년 8월)](https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-conditional-writes/)
- [S3 멀티파트 복사](https://docs.aws.amazon.com/AmazonS3/latest/userguide/CopyingObjectsMPUapi.html)
- [S3 오류 응답의 요금](https://docs.aws.amazon.com/AmazonS3/latest/userguide/ErrorCodeBilling.html)
- [DynamoDB 트랜잭션](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)
