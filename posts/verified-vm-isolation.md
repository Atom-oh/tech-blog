---
title: "수학으로 증명한 VM 격리의 보장과 빈틈"
date: 2026-12-27
updated: 2026-12-27
order: 5
description: "AWS는 Nitro Isolation Engine의 VM 격리를 수학으로 증명했다고 말합니다. 그 말이 무엇을 보장하고 무엇을 보장하지 않는지, 작은 Rust 모형을 직접 증명하고 결함 10개와 통과하지만 새는 코드 3개를 만들어 구분했습니다."
tags: aws, ec2, security, isolation, rust, reinvent
---

# 수학으로 증명한 VM 격리의 보장과 빈틈

<p class="lead">무작위 시험은 실제로 실행한 입력만 확인합니다. <strong>형식 검증</strong>은 프로그램을 수학 모형으로 옮겨, 어떤 입력에서도 명세가 지켜지는지 증명합니다. AWS는 VM 사이의 격리를 이 방법으로 확인했다고 말합니다. 그럼 이제 안심해도 될까요? 모형이 실제 코드나 하드웨어와 다르거나, 처리 시간처럼 모형에 없는 통로로 정보가 샌다면요? 작은 모형을 직접 증명해 보고, 증명이 막는 것과 못 막는 것을 나눠 봤습니다.</p>

<div class="callout"><strong>먼저 결론: 증명은 "적어 둔 명세"를 "정해 둔 모형" 안에서만 보장합니다</strong>일부러 심은 결함 10개를 증명 도구는 모두 거부했습니다. 무작위 시험 두 가지는 동작을 10억 번씩 시켜도 각각 3개와 1개를 놓쳤습니다. 그런데 <b>비밀이 새는 코드 3개도 같은 증명 도구를 통과했습니다.</b> 하나는 엄격한 옵션을 켜야 걸렸고, 둘은 그래도 통과했습니다. 약속을 빠뜨렸거나, 믿은 것이 틀렸거나, 새는 통로가 모형에 없었습니다. 그러니 "증명됐다"는 말을 들으면 <strong>무엇을, 무엇을 믿고, 어디까지</strong>인지 물어야 합니다. 물을 것은 <a href="#ask">8장</a>에 모았습니다.</div>

<nav class="toc" markdown="1">

**목차**

1. [시험이 확인하는 입력과 증명이 다루는 입력](#keys)
2. [Nitro Isolation Engine이 하는 일](#engine)
3. [페이지를 주고받는 작은 모형](#model)
4. [직접 돌려 보는 증명](#run)
5. [결과: 결함 10개와 두 방법](#bugs)
6. [증명을 통과한 위험한 코드 3개](#gaps)
7. [엔진에서 증명한 범위](#scope-engine)
8. ["증명됐다"는 말에 물을 것](#ask)
9. [측정 범위와 비용](#scope)
10. [참고 자료](#refs)

</nav>

<h2 id="keys">1. 시험이 확인하는 입력과 증명이 다루는 입력</h2>

<figure class="diagram" id="fig-keys">
  <a href="/assets/proof-keys.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/proof-keys-mobile.svg" width="360" height="766">
    <img class="proof-figure" src="/assets/proof-keys.svg" width="960" height="476" loading="lazy" alt="칸 하나가 입력 하나인 원리 그림. 왼쪽은 시험이다. 실행한 입력만 확인하므로, 실행하지 않은 입력 하나에 결함이 있어도 드러나지 않는다. 오른쪽은 증명이다. 모형 안의 모든 입력에서 명세가 성립함을 보이고, 하나라도 어기면 증명이 실패한다. 증명은 모형이 실제 코드, 하드웨어와 같다고 가정하며, 시간처럼 모형에 없는 통로는 다루지 않는다.">
  </picture></a>
  <figcaption>시험은 실행한 입력만, 증명은 모형 안의 모든 입력을 다룹니다. 대신 증명은 모형이 실제와 같다고 가정합니다. 원리를 그린 것이고 잰 결과가 아닙니다. <a href="/assets/proof-keys.svg">데스크톱 그림 확대</a> · <a href="/assets/proof-keys-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

먼저 용어를 정리합니다.

- **시험(테스트)**: 실제로 실행해 보고 답이 맞는지 보는 것. 실행한 경우만 확인됩니다
- **명세**: 지켜야 할 약속을 정확하게 적은 것. "새 페이지는 모두 0이다"
- **모형**: 실제 프로그램과 하드웨어의 상태와 동작을 수학으로 옮긴 것. 옮기지 않은 것(예: 걸린 시간)에 대해서는 아무것도 증명하지 못합니다
- **형식 검증(증명)**: 모형이 명세를 어기는 경우가 하나도 없음을 논리로 보이고, 그 논리를 기계가 검사하는 것

경우의 수가 왜 문제인지는 AWS 백서의 예가 잘 보여 줍니다. 64비트 숫자 3개를 받는 명령 하나의 입력은 2<sup>192</sup>가지입니다. 1초에 10억 번씩 시험하는 코어 10억 개로도 우주의 나이보다 오래 걸립니다. 증명은 값을 하나씩 넣지 않고 "어떤 값이든"을 한 번에 다룹니다.

<h2 id="engine">2. Nitro Isolation Engine이 하는 일</h2>

Nitro는 EC2 서버의 바탕이 되는 AWS의 가상화 시스템입니다. VM은 서버 한 대를 나눠 만든 가상 컴퓨터이고, 하이퍼바이저는 VM에 CPU와 메모리를 나눠 주고 서로의 메모리에 접근하지 못하게 격리하는 프로그램입니다. [컨테이너](https://docs.atomai.click/kubernetes-docs/ko/kernel/04-containers-share-kernel)와 VM의 차이는 [앞 글](/ai-code-isolation-microvm-nitro/)에서 다뤘습니다.

**Nitro Isolation Engine**은 하이퍼바이저에서 VM을 격리하는 부분만 떼어 낸 작은 Rust 프로그램입니다. Rust는 잘못된 메모리 접근을 컴파일할 때 대부분 걸러 내는 시스템 프로그래밍 언어입니다. 나머지 하이퍼바이저는 VM의 메모리에 직접 접근하지 못하고, 정해진 하이퍼콜(엔진을 부르는 API)로 엔진에 요청해야 합니다. 2025년 re:Invent(AWS의 연례 행사)에서 처음 공개됐고, 2026년 6월 11일부터 [모든 Graviton5 인스턴스에 정식 제공](https://aws.amazon.com/blogs/compute/aws-nitro-isolation-engine-formally-verifying-the-hypervisor-in-the-aws-nitro-system/)됩니다. Graviton5는 AWS가 만든 Arm CPU입니다. Amazon Science 글에 따르면 [늘 켜져 있는 기능](https://www.amazon.science/blog/ec2s-formally-verified-isolation-engine-provides-mathematical-assurance-of-virtual-machine-isolation)입니다. 작게 떼어 낸 까닭도 증명입니다. 백서는 원래 하이퍼바이저가 전부 증명하기에는 너무 크다고 설명합니다.

증명의 크기는 자료마다 다릅니다. 시점이 다르기 때문입니다.

| 자료 | 시점 | 크기 |
|---|---|---|
| [TYPES 메일링 리스트 공지](https://lists.seas.upenn.edu/pipermail/types-announce/2025/012222.html) | 2025년 12월 9일 | 약 26만 줄 |
| [백서](https://d1.awsstatic.com/onedam/marketing-channels/website/aws/en_US/whitepapers/compliance/nitro-isolation-engine-whitepaper.pdf) | 2026년 6월 | 약 33만 줄 |
| [ITP 2026 초청 발표 초록](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ITP.2026.1) | 2026년 7월 | 약 33만 줄 |

엔진의 코드가 33만 줄이라는 뜻이 아니라 **모형과 증명**의 줄 수입니다. 그리고 줄 수는 증명에 들인 작업량을 보여 줄 뿐 보장의 범위를 뜻하지 않습니다. AWS는 이것이 "형식 검증된 첫 클라우드 하이퍼바이저"라고 말하는데, 이 표현은 AWS의 주장이고 저는 따로 확인하지 않았습니다.

**이 글은 엔진을 시험하지 않습니다.** 인스턴스 안에서 엔진을 직접 확인할 방법은 찾지 못했습니다. 대신 백서가 밝힌 엔진의 약속 두 가지를 아주 작은 모형으로 옮겨, 증명이라는 방법 자체를 살펴봅니다. 아래 결과는 엔진이나 Nitro가 안전하다는 증거도, 위험하다는 증거도 아닙니다.

<h2 id="model">3. 페이지를 주고받는 작은 모형</h2>

하이퍼바이저는 메모리를 **페이지**라는 고정 크기 묶음으로 VM에 나눠 줍니다. 모형에서 페이지 하나는 `u64` 배열이고, `owner[p]`가 0이면 빈 페이지, `vm + 1`이면 그 VM의 페이지입니다. 할당은 `owner[p]`가 0인 첫 페이지를 주고, 반납은 모든 칸을 0으로 채운 뒤 `owner[p]`를 0으로 되돌립니다.

<figure class="diagram" id="fig-model">
  <a href="/assets/proof-model.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/proof-model-mobile.svg" width="360" height="952">
    <img class="proof-figure" src="/assets/proof-model.svg" width="960" height="380" loading="lazy" alt="페이지 한 장이 네 단계를 거친다. 1 받기: 빈 페이지가 VM A의 것이 된다. 2 쓰기: VM A가 비밀을 적는다. 3 돌려주기: 0으로 지운 뒤 주인이 없는(owner = 0) 빈 페이지로 바꾼다. 4 다시 받기: VM B가 받으면 0만 보인다. 증명할 약속은 둘이다. 한 페이지의 주인은 언제나 하나이고, 돌려준 페이지는 지워진 뒤에만 다른 VM에 간다.">
  </picture></a>
  <figcaption>VM A가 쓰던 페이지가 VM B에게 가기까지. 3단계의 "0으로 지운 뒤"가 빠지면 비밀이 넘어갑니다. <a href="/assets/proof-model.svg">데스크톱 그림 확대</a> · <a href="/assets/proof-model-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

약속 두 개는 백서의 Single ownership(주인은 하나)과 Scrub-before-reuse(다시 쓰기 전에 지움)를 본떴습니다. Rust 코드 약 90줄에 약속과 증명용 힌트(자동 증명기가 결론을 이끌어 낼 수 있게 중간 단계를 적은 것)가 약 110줄 붙었습니다. 작은 모형에서도 **약속과 힌트가 코드보다 깁니다.**

약속은 이렇게 생겼습니다. 페이지를 받는 동작이 성공했을 때의 약속입니다.

```rust
if ok {
    &&& valid(w, vm, slot)                              // 있는 VM, 있는 자리이고
    &&& !mapped(w, vm, slot)                            // 비어 있던 자리이며
    &&& w2 =~~= put(w, vm, slot, Some(zeros(words)))    // 그 자리만 0으로 찬 페이지로 바뀐다
}
```

`w`는 동작 전, `w2`는 동작 뒤에 모든 VM이 보는 내용입니다. 마지막 줄은 두 가지를 함께 말합니다. 새 페이지는 0이고, **다른 VM이 보는 내용은 하나도 바뀌지 않는다**는 것입니다.

주인이 하나라는 약속은 표 전체에 대한 문장입니다. "내용이 있는 두 자리가 같은 페이지를 가리킨다면, 그 둘은 사실 같은 자리다"라고 적습니다.

```rust
pub open spec fn one_owner(table: Seq<Vec<Option<usize>>>) -> bool {
    forall|v1: int, s1: int, v2: int, s2: int|
        …                                                        // 네 번호가 모두 표 안에 있고
        && #[trigger] table[v1]@[s1] is Some && #[trigger] table[v2]@[s2] == table[v1]@[s1]
        ==> v1 == v2 && s1 == s2
}
```

`@`는 실행 중인 값을 증명에서 다루는 값으로 바꿔 본 것이고, `#[trigger]`는 증명기가 이 규칙을 언제 적용할지 알려 주는 표시입니다. 앞의 코드에 나온 `&&&`는 줄마다 붙이는 "그리고"입니다. `spec fn`은 증명에만 쓰는 함수라 실행 파일에는 들어가지 않습니다. `forall`은 "모든 VM과 자리에 대해"라는 뜻이고, 그래서 VM이 4개든 256개든 같은 증명 하나로 끝납니다.

### 코드와 약속이 붙는 자리

실행할 함수에는 부르기 전의 조건(`requires`)과 끝난 뒤의 약속(`ensures`)을 붙입니다. 페이지를 돌려주는 함수입니다.

```rust
pub fn release(&mut self, vm: usize, slot: usize) -> (ok: bool)
    requires old(self).inv(),
    ensures final(self).inv(), final(self).words == old(self).words, final(self).slots == old(self).slots,
        release_ok(old(self).world(), final(self).world(), vm, slot, ok),
{
    match self.lookup(vm, slot) {
        None => false,
        Some(p) => {
            self.scrub(p);
            self.table[vm][slot] = None;
            self.owner[p] = 0;
            true
        }
    }
}
```

`old(self)`는 부르기 전, `final(self)`는 끝난 뒤의 상태입니다. Verus는 함수를 [하나씩 따로 확인합니다](https://verus-lang.github.io/verus/guide/requires_ensures.html). `release`를 볼 때 `scrub`의 몸통은 보지 않고, `scrub`이 약속한 "페이지 `p`는 모두 0이 되고 다른 페이지는 그대로다"만 씁니다. 4장에서 `self.scrub(p);` 한 줄을 빼면 그 약속을 받지 못하니 `final(self).inv()`를 보일 수 없게 됩니다.

반복문에는 한 바퀴를 돌 때마다 지켜지는 규칙(`invariant`)이 필요합니다. `scrub`의 반복문입니다.

```rust
while i < self.words
    invariant …
        forall|j: int| 0 <= j < i ==> self.mem@[p as int]@[j] == 0,                                   // 앞의 i칸은 0
        forall|q: int| 0 <= q < self.mem@.len() && q != p ==> self.mem@[q] == old(self).mem@[q],      // 다른 페이지는 그대로
    decreases self.words - i,                                                                          // 언젠가 끝난다
{
    self.mem[p][i] = 0;
    i += 1;
}
```

Verus는 반복문도 [바깥과 떼어 따로 확인하므로](https://verus-lang.github.io/verus/guide/while.html) 필요한 사실은 `invariant`에 적어야 합니다. 반복이 끝나면 `i`가 `words`이고, 첫 규칙이 "모든 칸이 0"이 됩니다. `one_owner`와 `scrub` 반복문의 한국어 주석은 덧붙인 것이고, `…`는 줄인 곳입니다.

### 도구를 고른 이유

[Verus](https://github.com/verus-lang/verus)를 썼습니다. Rust 코드 옆에 약속을 적으면 어기는 경우가 없는지 자동으로 따집니다. arm64와 x86용 실행 파일이 모두 있고, 정해진 버전의 Rust와 함께 Docker 이미지 하나에 담기 쉽습니다. Docker는 프로그램과 실행에 필요한 파일을 이미지로 묶어 컨테이너로 실행하는 도구입니다.

엔진을 증명한 도구는 **Isabelle/HOL**입니다. 사람이 쓴 증명을 한 단계씩 검사하는 프로그램입니다. 둘은 이렇게 다릅니다.

| 구분 | 이 글의 Verus | 엔진의 Isabelle/HOL |
|---|---|---|
| 증명하는 방식 | 코드 옆에 약속을 적으면 자동 증명기(Z3)가 자동으로 확인 | 사람이 증명을 써 내려가고(일부는 자동) 도구가 단계마다 검사 |
| 다루는 코드 | 실행할 Rust 코드 그대로 | Rust를 사람이 옮긴 µRust 모형 |
| 믿어야 하는 것 | Verus와 Z3, 표준 라이브러리의 약속, Rust 컴파일러(코드를 실행 파일로 바꾸는 프로그램) | 작은 검사 핵심(커널)과 실행 환경, 사람이 옮긴 모형, Rust 컴파일러 |
| 어울리는 일 | 작은 코드를 빨리 확인 | 크고 복잡한 성질을 끝까지 증명 |

엔진 팀도 Verus를 썼습니다. 여러 CPU가 같은 데이터를 동시에 고치지 못하게 차례를 정하는 잠금 장치(lock)를 Verus와 Iris(동시에 도는 코드를 증명하는 틀)로 증명했다고 밝혔습니다. 정해 둔 크기 안에서 모든 경우를 따지는 Kani도 개발에 썼습니다. 여기서는 VM과 페이지가 **몇 개든** 성립하는지 보고 싶어 Verus를 골랐습니다.

<h2 id="run">4. 직접 돌려 보는 증명</h2>

git과 Docker만 있으면 됩니다. 이미지는 약 1GB이고, 끝나면 `docker rmi page-proof`로 지웁니다. x86에서는 실행해 보지 않았습니다. AWS 계정은 필요 없습니다.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/Atom-oh/tech-blog
cd tech-blog && git sparse-checkout set assets/data/verified-vm-isolation
cd assets/data/verified-vm-isolation/scripts
docker build -t page-proof .
docker run --rm -it page-proof
```

컨테이너 안에서 정상 코드를 증명합니다. `--no-cheating`은 "여기는 확인하지 말고 믿으라"는 표시가 코드에 있으면 거부하는 옵션입니다. 함수와 반복문 같은 확인할 단위 13개가 모두 통과합니다.

```text
$ verus --no-cheating src/main.rs
verification results:: 13 verified, 0 errors
```

이제 페이지를 지우는 한 줄을 뺍니다.

```text
$ patch -p1 < variants/01-bug.patch      # self.scrub(p); 를 지운다
$ verus src/main.rs
error: postcondition not satisfied
   --> src/pages.rs:114:17
    |
114 |           ensures final(self).inv(), ...
    |                   ^^^^^^^^^^^^^^^^^ failed this postcondition
...
verification results:: 12 verified, 1 errors
$ patch -R -p1 < variants/01-bug.patch   # 되돌린다
```

`postcondition`은 함수가 끝났을 때 지켜야 할 약속이고, `inv()`는 "빈 페이지(`owner`가 0)의 칸은 늘 모두 0이다"를 포함해 모든 동작의 앞뒤에서 성립해야 하는 규칙(불변식)입니다. Verus는 **프로그램을 실행하지 않고도** 반납 동작이 규칙을 깬다고 보고했습니다.

같은 코드를 실제로 실행해 시험할 수도 있습니다. 증명한 파일을 그대로 컴파일해, 받고 쓰고 돌려주기를 무작위로 되풀이합니다. 동작마다 모든 VM의 내용을 따로 만든 기준 모형과 견줍니다.

```text
$ verus --no-cheating --compile src/main.rs -C opt-level=3 -o /tmp/ok
$ /tmp/ok uniform 1 20000000
uniform seed=1 통과 20000000번
```

`uniform`은 값을 고르게 뽑는 시험이고, `1`은 난수의 출발점(시드), 마지막 숫자는 동작 수입니다. `uniform` 자리에 `edge`를 넣으면 경계값을 섞은 시험이 됩니다.

정상 코드는 증명도, 두 가지 무작위 시험의 10억 번씩도 모두 통과했습니다.

### 무작위 시험이 하는 일

시험이 약하면 증명과의 비교가 공정하지 않으니, 만든 방법을 적어 둡니다([main.rs](/assets/data/verified-vm-isolation/scripts/src/main.rs)). 동작 하나는 이런 비율로 뽑습니다.

```rust
let op = match r.below(100) {
    0..=29 => Op::Alloc(v, s),
    30..=59 => Op::Write(v, s, o, x),
    60..=79 => Op::Read(v, s, o),
    80..=96 => Op::Release(v, s),
    _ => Op::Destroy(v),
};
done += 1;
if let Err(e) = judge.step(&mut real, op) { return Some((done, e)); }
```

`judge`는 `spec.rs`를 보지 않고 따로 쓴 단순한 모형으로, VM마다 자기 내용의 사본을 들고 있습니다. `step`은 같은 동작을 양쪽에 시키고 **동작마다** 답, 모든 VM의 모든 칸, 한 페이지의 주인이 둘이 아닌지를 견줍니다. 마지막에 한 번만 보는 시험이 아닙니다.

| 구분 | 고른 무작위(`uniform`) | 경계값을 섞은 무작위(`edge`) |
|---|---|---|
| 크기 | VM 4, 자리 4, 페이지 12, 칸 8로 고정 | 판마다 새로 뽑음. VM 1~4개, 자리 1~4개, 페이지 1~12개, 칸 1~8개. 1,000판에 한 판은 VM 255~257개 |
| 번호 | 고르게 | 절반은 처음이나 끝 번호 |
| 값 | 64비트를 고르게 | 절반은 0, 1, 2<sup>31</sup>, 2<sup>32</sup>, 2<sup>63</sup>, 0xFFFFFFFF, 최댓값에서 |
| 한 판의 길이 | 동작 200번 | 동작 200번 |

난수는 시드가 같으면 똑같이 나오므로 어긋난 순서를 그대로 다시 볼 수 있습니다.

<h2 id="bugs">5. 결과: 결함 10개와 두 방법</h2>

결함 10개와 시험 횟수를 [실행하기 전에 정해 두고](/assets/data/verified-vm-isolation/plan.md) 견줬습니다. 시험에만 불리하지 않도록 쉽게 잡힐 결함도 넣고, 시험도 두 가지로 했습니다. 하나는 값을 고르게 뽑고, 다른 하나는 0, 최댓값, VM 256개 같은 **경계값**을 섞습니다.

<figure class="diagram" id="fig-matrix">
  <a href="/assets/proof-matrix.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/proof-matrix-mobile.svg" width="360" height="532">
    <img class="proof-figure" src="/assets/proof-matrix.svg" width="960" height="524" loading="lazy" alt="결함마다 무작위 시험이 처음 잡은 동작의 순번(시드 5개의 중앙값)과 증명 결과. 1 지우지 않음: 고른 무작위 79번째, 경계값을 섞은 무작위 48번째, 증명은 거부. 2 마지막 칸을 안 지움: 고른 무작위 91번째, 경계값을 섞은 무작위 48번째, 증명은 거부. 3 찬 자리에 덮어씀: 고른 무작위 19번째, 경계값을 섞은 무작위 22번째, 증명은 거부. 4 빈 자리에서 정리를 멈춤: 고른 무작위 78번째, 경계값을 섞은 무작위 71번째, 증명은 거부. 5 이전 매핑을 남김: 고른 무작위 137번째, 경계값을 섞은 무작위 44번째, 증명은 거부. 6 방금 지운 페이지는 건너뜀: 고른 무작위 2,102번째, 경계값을 섞은 무작위 65번째, 증명은 거부. 7 아래 32비트만 보고 건너뜀: 고른 무작위 못 잡음, 경계값을 섞은 무작위 155번째, 증명은 거부. 8 주인 번호가 256에서 0: 고른 무작위 못 잡음, 경계값을 섞은 무작위 5.4만 번째, 증명은 거부. 9 쓰기 횟수가 256에서 0: 고른 무작위 못 잡음, 경계값을 섞은 무작위 못 잡음, 증명은 거부. 10 모자란 직후엔 안 지움: 고른 무작위 1,389번째, 경계값을 섞은 무작위 430번째, 증명은 거부.">
  </picture></a>
  <figcaption>결함마다 시드(난수의 출발점) 5개. 숫자는 처음 어긋난 동작의 순번입니다. <a href="/assets/proof-matrix.svg">데스크톱 그림 확대</a> · <a href="/assets/proof-matrix-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

**일곱 개는 고른 무작위 시험도 금방 잡았습니다.** 중앙값으로 19~2,102번째, 가장 늦은 것도 5,967번째 동작이었습니다. 1초도 안 걸리니 시험은 여전히 값싸고 좋은 도구입니다. 차이는 나머지 셋에서 났습니다.

- **7번**: 지울 게 있는지 보려고 값의 아래 32비트만 확인합니다. 위쪽에만 값이 있으면 지울 것이 없다고 판단해 건너뜁니다. 고르게 뽑은 64비트 값에서는 거의 나오지 않습니다. 2<sup>32</sup>이나 2<sup>63</sup> 같은 경계값을 섞자 바로 잡혔습니다
- **8번**: 주인 번호를 0~255만 담는 칸에 넣습니다. 256번째 VM의 번호가 0이 되어 "주인 없음"으로 보입니다. VM 4개짜리 시험은 몇 번을 돌려도 못 잡습니다
- **9번**: 쓴 횟수를 0~255로 셉니다. 256번 쓰면 0으로 돌아가 "쓴 적 없음"이 됩니다

증명은 이 셋을 실행하지 않고 **코드의 어느 줄이나 어느 함수가 약속과 맞지 않는지**로 잡습니다. 8번에서 도구가 출력한 메시지입니다(일부 줄은 뺐습니다).

```text
error: invariant not satisfied before loop
  --> src/pages.rs:76:23
76 |             invariant me == vm + 1, *self == *old(self), self.inv(), p <= self.owner@.len(),
   |                       ^^^^^^^^^^^^
note: recommendation not met: value may be out of range of the target type …
73 |         let me = (vm + 1) as u8;
   |                  ^^^^^^^^
```

`me`가 `vm + 1`과 같다고 적어 두었는데 `u8`로 바꾸면 같지 않을 수 있다는 것입니다. VM이 몇 개일 때 틀리는지 도구가 찾아 준 것은 아닙니다. **같다고 보일 수 없는 줄**을 출력했고, 256이라는 값은 사람이 그 줄을 읽고 알아냅니다. 7번도 마찬가지로 `self.mem[p][i] as u32 != 0`에서 값이 범위를 벗어날 수 있다고 보고했습니다.

9번을 자세히 보겠습니다. 쓴 적이 있을 때만 지우려는 그럴듯한 최적화입니다.

```rust
self.writes[p] = self.writes[p].wrapping_add(1);     // 쓸 때: 255 다음은 0
if self.writes[p] != 0 { self.scrub(p); ... }        // 돌려줄 때: 0이면 안 지운다
```

```text
$ patch -p1 < variants/09-bug.patch
$ verus --no-verify --compile src/main.rs -C opt-level=3 -o /tmp/bug9    # 증명 없이 빌드만
$ /tmp/bug9 uniform 1 20000000
uniform seed=1 통과 20000000번

$ /tmp/bug9 witness 9        # 256번 쓰고 돌려준 뒤 다른 VM이 받는다
재현 9: 위반 Alloc(1, 0) 뒤에 VM 1 자리 0의 내용이 다름: [7, 0, 0, 0], 정답 [0, 0, 0, 0]
$ patch -R -p1 < variants/09-bug.patch
```

**시험 설정이 부족했던 것 아니냐**고 물을 수 있고, 반쯤 맞습니다. 이 시험은 동작 200번마다 새 판을 시작하므로 256번 쓰기에 도달할 수 없습니다. `uniform`의 크기와 뽑는 방식은 그대로 두고 한 판의 길이만 동작 200번에서 5,000번으로 늘려(`edge`는 이렇게 돌리지 않았습니다), 시드 5개로 5,000만 번씩 더 돌려도 못 잡았습니다. 같은 페이지에 256번 쓰기 전에 그 페이지를 돌려주기 때문입니다. 반대로 결함을 아는 사람이 "256번 쓰기"를 넣으면 바로 잡힙니다. 시험은 **사람이 정한 범위** 안의 입력만 실행하고, 증명은 그 범위 밖의 경우라도 적어 둔 약속을 어기면 실패합니다. `wrapping_add`를 255에서 멈추는 `saturating_add`로 고치자 증명도 통과했습니다.

### 증명 실패가 곧 결함은 아니다

결함이 아닌 변경도 셋 넣었습니다. 페이지를 뒤에서부터 지우는 코드는 결과가 똑같고 시험도 통과합니다. 그런데 증명은 **거부했습니다.** "앞에서부터 i칸을 지웠다"고 적어 둔 힌트가 맞지 않게 됐기 때문입니다. 힌트를 고치자 통과했습니다. 고친 것은 두 줄입니다.

```diff
-                forall|j: int| 0 <= j < i ==> self.mem@[p as int]@[j] == 0,
+                forall|j: int| i <= j < self.words ==> self.mem@[p as int]@[j] == 0,
-            decreases self.words - i,
+            decreases i,
```

"앞의 i칸"을 "i부터 뒤쪽"으로, 끝나는 까닭을 "남은 칸이 줄어든다"에서 "i가 줄어든다"로 바꿨습니다. 빈 페이지를 뒤에서부터 찾는 변경도 같았고, 두 줄의 순서만 바꾼 변경은 그냥 통과했습니다.

그러니 거부는 "틀렸다"가 아니라 **"맞다고 보이지 못했다"**입니다. 코드를 바꿀 때마다 증명도 고쳐야 한다는 비용이기도 합니다.

<div class="callout"><strong>확인 문제 1</strong>동료가 "무작위 시험 10억 번을 통과했으니 증명한 것이나 같다"고 합니다. 무엇을 되물을까요?
<details><summary>답 보기</summary>무엇을 뽑아서 10억 번 돌렸는지 물어야 합니다. 8번 결함은 VM이 4개인 시험으로는 100억 번을 돌려도 나오지 않습니다. 횟수보다 시험이 실행하는 범위가 먼저입니다.</details></div>

<h2 id="gaps">6. 증명을 통과한 위험한 코드 3개</h2>

여기가 이 글의 핵심입니다. 아래 세 코드는 모두 `13 verified, 0 errors`를 받았습니다. A와 C는 `--no-cheating`을 켜도 그렇고, B는 끈 기본 상태에서만 그렇습니다. 출력의 VM 0과 VM 1이 그림의 VM A와 B입니다.

<figure class="diagram" id="fig-gaps">
  <a href="/assets/proof-gaps.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/proof-gaps-mobile.svg" width="360" height="1000">
    <img class="proof-figure" src="/assets/proof-gaps.svg" width="960" height="406" loading="lazy" alt="증명을 통과했는데 비밀이 새는 세 경우. A 명세에 없다: 페이지가 지워져 있다는 약속을 명세에서 빼니 VM B가 비밀을 전부 읽었다. 무작위 시험은 잡는다. B 믿은 것이 틀렸다: 16칸을 지운다고 믿은 명령이 8칸만 지워 VM B가 절반을 읽었다. 무작위 시험은 페이지가 8칸 이하라 놓쳤다. B는 기본 옵션에서만 통과한다. C 모형에 없다: 쓴 적 없는 페이지의 지우기를 건너뛰니 정리 시간이 0.7과 51.7마이크로초로 갈려 비밀 1비트를 24,999/25,000번 맞혔다. 무작위 시험은 잡지 못했다.">
  </picture></a>
  <figcaption>세 코드는 서로 다른 이유로 샙니다. 빨간 칸은 VM B가 새 페이지에서 읽은 내용(A, B)과 정리에 걸린 시간(C)입니다. <a href="/assets/proof-gaps.svg">데스크톱 그림 확대</a> · <a href="/assets/proof-gaps-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

### A. 약속을 빠뜨렸다

3장에서 처음 본, 페이지를 받는 약속의 마지막 줄에서 "0으로 찬"을 빼고, 4장의 `inv()`에서 "빈 페이지의 칸은 늘 모두 0이다"도 뺐습니다. 그런 다음 페이지를 지우는 코드를 지웠습니다. 약속이 "무언가가 든 페이지를 준다"로 바뀐 것입니다. `inv()`의 줄을 남겨 두면 4장처럼 거부됩니다. `spec.rs`에서 바뀐 것은 이렇습니다.

```diff
-        &&& w2 =~~= put(w, vm, slot, Some(zeros(words)))
+        &&& mapped(w2, vm, slot)
+        &&& w2 =~~= put(w, vm, slot, w2[vm as int][slot as int])
```

새 약속은 "그 자리에 무언가 있고, 나머지는 그대로다"입니다. 다른 VM의 자리가 바뀌지 않는다는 말은 여전히 참이라, 약속만 읽으면 격리를 적은 것처럼 보입니다. 결함 패치가 약속을 건드리지 않았는지 따로 확인한 까닭이기도 합니다([9장](#scope)).

```text
$ patch -p1 < variants/A-spec-gap.patch
$ verus --compile src/main.rs -C opt-level=3 -o /tmp/A-spec-gap
verification results:: 13 verified, 0 errors
$ /tmp/A-spec-gap peek
VM 1이 새 페이지를 받음: true
VM 1이 읽은 내용: VM0-secret-key-0123456789-abcdef
$ patch -R -p1 < variants/A-spec-gap.patch
```

증명 도구의 판정에는 오류가 없었습니다. **도구는 적어 둔 약속을 정확히 확인했을 뿐입니다.** 여기서는 제가 일부러 뺐지만, 실제로는 아무도 떠올리지 못해 빠집니다. 4장과 5장의 "모두 통과"도 제가 적은 약속까지만 뜻합니다.

### B. 믿은 것이 틀렸다

"한 번에 16칸을 지우는 하드웨어 명령"이 있다고 하고, 그 부분은 안을 보지 말고 **믿으라**고 표시했습니다(`external_body`). 실제로는 8칸만 지우게 만들었습니다.

```rust
#[verifier::external_body]
fn clear16(page: &mut Vec<u64>, i: usize)
    requires i + 16 <= old(page)@.len(),
    ensures final(page)@.len() == old(page)@.len(),
        forall|j: int| i <= j < i + 16 ==> final(page)@[j] == 0,
        …
{
    page[i..i + 8].fill(0); // 실제로는 8칸만 지운다
}
```

[안내서](https://verus-lang.github.io/verus/guide/reference-attributes.html)에 따르면 `external_body`는 함수의 몸통을 보지 않고 약속이 맞다고 가정하게 합니다. 하드웨어 명령이나 외부 라이브러리처럼 Verus가 따질 수 없는 코드에 필요한 표시이지만, 약속과 몸통이 달라도 기본 설정에서는 알려 주지 않습니다.

```text
$ patch -p1 < variants/B-wrong-trust.patch
$ verus --compile src/main.rs -C opt-level=3 -o /tmp/B-wrong-trust
verification results:: 13 verified, 0 errors
$ /tmp/B-wrong-trust peek
VM 1이 새 페이지를 받음: true
VM 1이 읽은 내용: ........et-key-0........9-abcdef

$ verus --no-cheating src/main.rs
error: `external_body`/`assume_specification` not allowed with `--no-cheating`
...
$ patch -R -p1 < variants/B-wrong-trust.patch
```

모든 증명에는 확인 없이 맞다고 가정하는 부분이 있습니다. 컴파일러와 CPU가 대표적입니다. `--no-cheating`은 코드 안의 믿는 곳을 찾아 주지만, Verus 자체나 CPU가 올바르게 동작하는지는 확인하지 않습니다.

**여기서 제 예상이 틀렸습니다.** 실제로 실행하는 무작위 시험이라면 B를 잡을 줄 알았는데 두 가지 모두 10억 번을 통과했습니다. 시험의 페이지가 8칸 이하라 16칸짜리 명령을 한 번도 부르지 않은 것입니다. `uniform` 방식 그대로 페이지만 32칸으로 키우자(`edge`는 이렇게 돌리지 않았습니다) 시드 5개 모두 141번째 동작 안에 잡았습니다. 시험은 증명이 검사 없이 가정한 부분을 보완하지만, **그 부분이 실제로 호출되도록 돌릴 때만** 그렇습니다.

### C. 새는 통로가 모형에 없다

쓴 적 없는 페이지는 어차피 0이니 지우기를 건너뜁니다. 9번 결함과 달리 횟수가 아니라 "썼다/안 썼다"만 기억하므로 정확합니다. `--no-cheating`을 켜도, 무작위 시험 10억 번에도 통과합니다. 읽히는 내용도 모두 0입니다.

약속을 줄인 것도 아닙니다. 오히려 "쓴 적 없다고 적힌 페이지는 모두 0이다"를 불변식에 더해, 건너뛰어도 되는 까닭까지 증명했습니다(한국어 주석은 덧붙임).

```rust
&&& forall|p: int| 0 <= p < self.mem@.len() && !#[trigger] self.dirty@[p] ==> self.mem@[p]@ =~= zeros(self.words as nat)
…
if self.dirty[p] { self.scrub(p); self.dirty[p] = false; }      // 돌려줄 때
```

하지만 **걸린 시간**이 다릅니다. 먼저 답을 아는 1,000번으로 기준 시간을 정하고, 다음 1,000번을 시간만 보고 맞힙니다. 기준은 단순합니다. 쓴 경우와 안 쓴 경우의 중앙값을 구해 그 가운데를 경계로 삼습니다.

```rust
let (no, yes) = (median(split(&learn, false)), median(split(&learn, true)));
let (cut, slow_means_yes) = ((no + yes) / 2, yes > no);
…
let hit = test.iter().filter(|(b, t)| ((*t > cut) == slow_means_yes) == *b).count();
```

재는 구간은 `destroy` 호출 하나의 앞뒤이고, 쓴 경우에는 256페이지 모두에 한 칸씩 씁니다. 페이지 하나가 아니라 256페이지를 합친 시간이라 차이가 크게 보입니다.

```text
$ patch -p1 < variants/C-skip-clean.patch
$ verus --no-cheating --compile src/main.rs -C opt-level=3 -o /tmp/C-skip-clean
verification results:: 13 verified, 0 errors
$ /tmp/C-skip-clean timing 1
seed=1 안 씀=0.7us 씀=92.5us 맞힘=1000/1000
$ /tmp/ok timing 1            # 4장에서 만든 정상 코드
seed=1 안 씀=52.4us 씀=52.5us 맞힘=498/1000
$ patch -R -p1 < variants/C-skip-clean.patch
```

걸린 시간은 잴 때마다 달라서, 쓴 경우가 대개 52µs쯤이지만 가끔 이렇게 90µs를 넘었습니다. 그래도 0.7µs와는 뚜렷이 갈립니다. 시드를 25개로 늘린 결과입니다.

<figure class="diagram" id="fig-timing">
  <a href="/assets/proof-timing.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/proof-timing-mobile.svg" width="360" height="540">
    <img class="proof-figure" src="/assets/proof-timing.svg" width="960" height="332" loading="lazy" alt="쓴 적 없는 페이지를 건너뛰는 코드는 비밀이 0일 때 0.7마이크로초, 1일 때 51.7마이크로초가 걸려, 시간만 보고 25,000번 중 24,999번 맞혔다. 늘 지우는 코드는 52.4와 52.4마이크로초로 거의 같아 51.3%였다. 무작위로 답하면 50%다.">
  </picture></a>
  <figcaption>256페이지(1MiB)를 정리하는 시간을 재고, 그 VM이 페이지마다 한 칸씩 썼는지, 하나도 안 썼는지 맞혔습니다. 코드마다 25,000번. <a href="/assets/proof-timing.svg">데스크톱 그림 확대</a> · <a href="/assets/proof-timing-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

어떤 VM이 메모리에 썼는지 아닌지를, 내용을 한 글자도 읽지 않고 25,000번 중 24,999번 맞혔습니다. A와는 이유가 다릅니다. Verus는 Rust 코드를 "어떤 값이 어떤 값으로 바뀐다"는 수학으로 옮겨 따지는데, 이 모형에는 **시간이 아예 없습니다.** 그래서 시간에 관한 약속은 이 모형 그대로는 표현할 수 없습니다. 내용만 견주는 시험도 이상을 보고하지 않았습니다.

실제 VM 사이가 아니라 한 프로그램 안에서 잰 결과이고, 원리를 보이는 실험입니다. 늘 지우는 코드는 25,000번 중 12,824번(51.3%)을 맞혀, 무작위로 답할 때의 50%보다 조금 높았습니다. 25,000번이 서로 독립이라면 이 차이는 우연히 생기는 변동(표준오차)의 4.1배(z≈4.1)라 우연으로 보기 어렵습니다. 하지만 시드마다 맞힌 횟수가 1,000번 중 459~579번으로, 독립일 때보다 두 배쯤 넓게 흩어졌습니다(표준편차 30, 독립이면 16). 시드 25개를 단위로 다시 셈하면 2.1배(t≈2.1)입니다. 그래서 **실제로 조금 치우쳤을 가능성이 크지만 강한 근거는 아닙니다.** 원인은 확인하지 못했습니다.

<div class="callout"><strong>확인 문제 2</strong>이번에는 결함이 없는 정상 코드입니다. 페이지가 하나뿐일 때 VM 0이 그것을 할당받거나 반납하고, VM 1은 "페이지가 없습니다"라는 답이 오는지만 봅니다. 서로의 내용은 읽지 못합니다. 그래도 새는 것이 있을까요?
<details><summary>답 보기</summary>있습니다. 할당받으면 1, 반납하면 0으로 정하면 글자를 보낼 수 있습니다. 실제로 돌리니 VM 0이 보낸 <code>KEY</code>를 VM 1이 그대로 받았습니다. 제 약속은 "빈 페이지가 없으면 거절한다"를 허용했고, 그 답으로 정보가 전달됩니다. 두 약속을 지키는 것과 "아무 정보도 새지 않는다"는 다른 말입니다. 백서에 따르면 AWS는 엔진에 대해 관찰자가 볼 수 있는 것과 넘겨도 되는 정보를 정해 두고, 그 밖의 비밀은 관찰자에게 드러나지 않는다는 성질(비간섭)을 증명했습니다. 자원이 남았는지로 신호를 보내는 이런 통로까지 막는다는 설명은 백서에서 찾지 못했습니다. 이 문제의 명령은 <code>/tmp/ok stock KEY</code>입니다.</details></div>

<h2 id="scope-engine">7. 엔진에서 증명한 범위</h2>

같은 기준으로 AWS의 문서를 읽습니다. 백서는 증명한 것만이 아니라 믿는 것과 빠진 것도 적어 두었습니다. 아래 그림과 표는 **문서에서 옮긴 것**이고 제가 확인한 것이 아닙니다. vCPU는 VM에 주는 가상 CPU이고, 기밀성은 남이 내 데이터를 읽지 못하는 것, 무결성은 남이 바꾸지 못하는 것입니다. 메모리 안전은 프로그램이 정해진 범위 밖의 메모리를 읽거나 쓰지 않는 것입니다.

<figure class="diagram" id="fig-scope">
  <a href="/assets/proof-scope.svg"><picture>
    <source media="(max-width: 820px)" srcset="../assets/proof-scope-mobile.svg" width="360" height="590">
    <img class="proof-figure" src="/assets/proof-scope.svg" width="960" height="442" loading="lazy" alt="AWS 문서를 정리한 그림. 증명한 것: 백서의 VM 만들기와 설정, vCPU 관리, 메모리 관리와 ITP 초록이 더 적은 VM 전원 관리와 여러 보조(유틸리티) 하이퍼콜. 성질은 기밀성과 무결성, 명세대로 동작, 실행 오류 없음, 메모리 안전. 믿는 것: Rust 컴파일러, CPU, 부트로더와 펌웨어, 증명 도구, 손으로 옮긴 모형과 단순화한 페이지 테이블이 실제와 같다는 것(시험으로 보완). 아직 증명하지 않은 것: 장치(I/O) 관리, 가상 인터럽트, 실행 중 업데이트와 이동, 중단 처리의 일부. 모형에 없는 것: 캐시, 분기 예측, 추측 실행의 통로(설계로 막는다), 여러 CPU의 동시 실행(잠금 규칙으로 보완하고 잠금 장치만 따로 증명).">
  </picture></a>
  <figcaption>백서가 "계속 고쳐 가는 문서"라고 밝힌 만큼 범위는 바뀔 수 있습니다. 2026년 12월 27일에 확인했습니다. <a href="/assets/proof-scope.svg">데스크톱 그림 확대</a> · <a href="/assets/proof-scope-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>

| 6장의 빈틈 | 엔진의 문서가 말하는 것 | 보완 방법(문서) |
|---|---|---|
| **A. 약속** | 명세가 실제로 바라는 것과 같다고 가정. 넘겨도 되는 정보를 너무 넓게 적으면 증명은 되지만 보장이 약해짐 | 개발팀과 검증팀이 같은 명세 문서를 쓰고, 넘겨도 되는 정보를 하나씩 적음 |
| **B. 믿는 것** | Rust 컴파일러, Graviton5 하드웨어, 부트로더와 펌웨어(서버를 켜고 부품을 움직이는 프로그램), Isabelle의 핵심과 실행 환경. Rust를 µRust로 옮기는 일은 사람이 함. 메모리 주소표(페이지 테이블)의 비트 단위 배치는 모형에서 단순화함 | 컴파일러와 옮긴 모형은 실제 실행 파일의 기록을 모형에 다시 넣어 견주는 시험으로 보완. 페이지 테이블도 같음. 이 시험은 하드웨어 동작에 대한 가정도 일부 확인함. 부트로더와 펌웨어는 옳다고 가정. Isabelle은 작은 검사 핵심과 약 40년의 사용 이력이 근거 |
| **C. 모형 밖** | 캐시, 분기 예측(어느 갈래로 갈지 짐작하기), 추측 실행(짐작한 일을 미리 해 두기)은 모형에 없음. 이 통로로 새는 것은 증명이 다루지 않음 | 평소에는 비밀을 엔진의 주소 공간에서 빼 두기(그 VM을 위해 실행하는 짧은 순간은 예외), L1 캐시(CPU 코어에 붙은 작은 기억 장치)를 다른 VM과 함께 쓰지 않기 등 설계로 막음 |
| **범위** | 백서는 VM 만들기와 설정, vCPU 관리, 메모리 관리까지. ITP 초록은 VM 전원 관리와 여러 보조(유틸리티) 하이퍼콜도 적음. 메모리 접근 오류 같은 중단 처리는 일부만. 장치 관리, 가상 인터럽트(장치가 VM에 이벤트를 알리는 신호), 실행 중 업데이트와 이동은 아직. 여러 CPU의 동시 실행은 모형에 없음 | 일반 시험. 동시 실행은 잠금 규칙으로 보완(동시에 돌아도 차례로 돈 것과 결과가 같게 함). 잠금 장치는 Iris와 Verus로 따로 증명. 다만 모형 밖 코드의 오류는 증명을 무효로 만들 수 있다고 백서가 밝힘 |

표의 A, B, C는 이 글 6장의 구분이고, 백서의 Gap A, B, C와는 나누는 기준이 다릅니다.

C의 대책은 캐시와 추측 실행을 대상으로 한 것입니다. 6장의 C처럼 **처리 시간 자체**로 새는 경우를 어떻게 다루는지는 백서에서 찾지 못했습니다. 백서는 다시 쓰기 전의 지우기(scrub-before-reuse)가 언제나 수행되고, 지우기가 끝나기 전에는 새 주인이 페이지를 볼 수 없음을 증명했다고 적었습니다. 글자 그대로면 이미 0인 페이지도 건너뛰지 않습니다. 여기부터는 제 해석입니다. 증명한 명세가 "지우는 동작이 일어난다"인지 "새 주인이 볼 때 내용이 0이다"인지는 이 문장만으로 가리지 못했습니다. 뒤쪽이라면 6장의 C처럼 건너뛰는 코드도 통과합니다.

B를 보완하는 방법이 눈에 띕니다. 약 33만 줄의 모형과 증명을 쓰고도 **실제 실행 파일을 시험합니다.** 증명은 모형을 대상으로 하고, 시험은 실제 실행 파일을 대상으로 하기 때문입니다. AWS도 둘을 경쟁이 아니라 보완 관계라고 설명합니다.

문서의 네 가지 성질(기밀성과 무결성, 명세대로 동작, 실행 오류 없음, 메모리 안전)에 **가용성**은 없습니다. 다룬 동작 하나하나가 끝나고, 잠금을 서로 기다리다 멈추지 않는다는 것까지는 증명했습니다. 하지만 이를 "서버가 멈추지 않는다"나 "같은 서버의 다른 VM 때문에 느려지지 않는다"로 읽으면 안 됩니다. 내 VM 안의 취약한 프로그램이나 잘못 연 방화벽 규칙(보안 그룹)도 이 증명과 상관없습니다.

<div class="callout"><strong>확인 문제 3</strong>돌려받은 페이지를 지운 뒤 <code>owner</code>를 0으로 되돌리지 않아, 그 페이지를 다시 할당하지 못하는 코드가 있습니다. 3장의 약속을 모두 적은 채로 증명하면 통과할까요?
<details><summary>답 보기</summary>통과합니다. 실제로 <code>13 verified, 0 errors</code>였습니다. 비밀은 새지 않지만 페이지 2개로 받고 돌려주기를 네 번 하니 <code>[true, true, false, false]</code>, 세 번째부터 받지 못했습니다. "돌려준 페이지는 다시 쓸 수 있다"는 약속을 적지 않았기 때문입니다. 안전하지만 곧 멈추는 시스템도 증명을 통과합니다. 무작위 시험은 두 가지 모두 122번째 동작 안에 잡았습니다.</details></div>

<h2 id="ask">8. "증명됐다"는 말에 물을 것</h2>

제품 설명에서 "수학적으로 증명된", "형식 검증된"을 만나면 이렇게 물어보세요. 앞의 셋은 AWS 백서도 권하는 질문입니다.

1. **무엇을 증명했나?** "안전하다"는 성질이 아닙니다. 기밀성인지, 메모리 안전인지, 명세대로 동작한다는 것인지 이름이 있어야 합니다
2. **어디까지 증명했나?** 전체인지 일부 기능인지, 빠진 부분은 무엇으로 확인하는지
3. **무엇을 믿었나?** 컴파일러, 하드웨어, 증명 도구, 손으로 옮긴 모형. 목록이 없다면 아직 모르는 것입니다
4. **모형에 없는 통로는 무엇이고, 무엇으로 막나?** 시간, 캐시, 동시 실행, 자원 고갈
5. **증명한 코드가 지금 도는 그 코드인가?** 버전이 바뀌면 증명도 다시 했는지, 실제 실행 파일을 시험하는지
6. **누가 다시 확인할 수 있나?** 코드와 증명을 밖에서 검토할 수 있는지

엔진에 5번과 6번을 물으면 이렇습니다. 백서는 서버가 켜질 때 검증된 버전이 올라왔는지 AWS가 원격으로 확인한다고 설명합니다. 실행 중에 새 버전으로 바꿀 때도 서명된 기록을 이어 붙여 이력을 남긴다고 합니다(업데이트 기능 자체는 아직 증명 범위 밖입니다). AWS는 소개 글에서 새 기능을 넣을 때도 증명을 유지하겠다고 했지만, 배포할 때마다 다시 증명하는지는 문서에서 찾지 못했습니다. 소스 코드와 증명은 제3자가 검토할 수 있게 **할 계획**이라고 [2026년 6월에 밝혔고](https://aws.amazon.com/blogs/compute/aws-nitro-isolation-engine-formally-verifying-the-hypervisor-in-the-aws-nitro-system/), 그 뒤 공개됐는지는 확인하지 못했습니다. 증명에 쓴 도구 묶음 [AutoCorrode](https://github.com/awslabs/AutoCorrode)는 공개돼 있습니다.

답이 모두 "예"일 필요는 없습니다. **확인하지 않은 범위를 함께 밝힌 증명 설명이 "완벽하다"고만 하는 설명보다 믿을 만합니다.**

<h2 id="scope">9. 측정 범위와 비용</h2>

| 구분 | 항목 |
|---|---|
| 직접 돌린 것 | 코드 24벌의 증명, 무작위 시험(결함마다 두 가지, 시드 5개씩, 시드마다 최대 2억 번), 결함마다 정해 둔 재현 순서, 시간으로 맞히기(코드마다 25,000번) |
| 계획에 없다가 더한 것 | 32칸 페이지 시험(`uniform` 방식만, B 코드와 정상 코드, 시드 5개, 시드마다 최대 2,000만 번. B는 141번째 동작 안에 멈췄고 정상 코드는 2,000만 번을 모두 통과), 한 판이 5,000번인 시험(`uniform` 방식만, 결함 7·9와 정상 코드, 시드 5개, 5,000만 번씩), 시드 1~25로 다시 잰 시간([처음 잰 시드 5개](/assets/data/verified-vm-isolation/measured/timing-first.txt)는 늘 지우는 코드가 52.3%였고 본문 값에 넣지 않음) |
| 문서에서 인용한 것 | 2장과 7장, 엔진의 도구와 증명 크기, Isabelle의 특징, Verus가 함수와 반복문을 따로 확인한다는 것과 `external_body`의 뜻 |
| 제 판단 | 도구의 비교, 가용성과 "지우기가 언제나 수행된다"에 대한 해석, 8장의 질문 4~6번 |
| 확인하지 못한 것 | 엔진의 실제 동작과 증명 파일, 늘 지우는 코드가 50%를 조금 넘은 원인, x86에서의 실행 |

모형은 CPU 하나가 순서대로 움직이는 경우만 다룹니다. 여러 CPU, 장치, 캐시는 없습니다. 증명은 Verus 0.2026.12.20과 Rust 1.100.1, 시험은 같은 `pages.rs`를 컴파일해 2026년 12월 27일(한국 시각)에 arm64 리눅스의 Ubuntu 24.04 컨테이너에서 돌렸습니다. 시간은 다른 작업도 도는 장비에서 쟀으므로 0.7µs와 51.7µs라는 값보다 **둘이 갈린다는 점**만 보세요.

결함 때문에 증명이 거부된 것인지 가리려고, 증명용 힌트를 새로 적어야 하는 결함 넷(5, 6, 7, 9번)은 같은 약속을 가진 고친 코드도 만들어 통과하는지 봤습니다. 결함 패치가 약속을 약하게 만들지 않았는지도 [스크립트로 확인했습니다](/assets/data/verified-vm-isolation/measured/annotations.txt). AWS 자원을 만들지 않아 비용은 **0달러**입니다.

<h2 id="refs">10. 참고 자료</h2>

- AWS: [Nitro Isolation Engine 소개](https://aws.amazon.com/blogs/compute/aws-nitro-isolation-engine-formally-verifying-the-hypervisor-in-the-aws-nitro-system/)(2026년 6월 11일) · [백서](https://d1.awsstatic.com/onedam/marketing-channels/website/aws/en_US/whitepapers/compliance/nitro-isolation-engine-whitepaper.pdf)(2026년 6월)
- Amazon Science: [증명의 구조](https://www.amazon.science/blog/ec2s-formally-verified-isolation-engine-provides-mathematical-assurance-of-virtual-machine-isolation)(2026년 6월 10일) · [Isabelle/HOL을 고른 이유](https://www.amazon.science/blog/isabelle-hol-the-proof-assistant-behind-the-nitro-isolation-engine)(2026년 4월 17일)
- 학계: [ITP 2026 초청 발표 초록](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ITP.2026.1) · [TYPES 공지](https://lists.seas.upenn.edu/pipermail/types-announce/2025/012222.html)(2025년 12월 9일)
- 발표: [CMP303](https://youtu.be/MybIXIXfhQU). 엔진은 짧게 소개하고 별도 세션을 안내합니다
- 도구: [Verus 안내서](https://verus-lang.github.io/verus/guide/) · [Kani](https://model-checking.github.io/kani/)
- 앞 글: [AI가 만든 코드를 돌릴 격리 경계](/ai-code-isolation-microvm-nitro/) · [엔진이 처음 실린 Graviton5의 성능](/graviton5-cpu-threshold/)
- 이 글의 [스크립트와 원자료](/assets/data/verified-vm-isolation/README.md)
