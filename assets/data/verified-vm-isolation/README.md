# 페이지 격리 모형의 증명과 무작위 시험: 스크립트와 원자료

[본문](/verified-vm-isolation/)의 숫자와 출력을 만든 코드와 기록입니다. 2026년 12월 27일(한국 시각)에 arm64 리눅스에서 돌렸습니다. AWS 자원을 쓰지 않습니다.

**이 모형은 Nitro Isolation Engine이 아닙니다.** 결과를 엔진이나 Nitro의 안전성에 대한 증거로 쓰지 마세요.

## 직접 돌려 보기

Docker가 필요합니다. 이미지는 약 1GB입니다. Verus 0.2026.12.20의 리눅스 파일은 glibc 2.39 이상이 필요해서, 오래된 배포판에서도 돌도록 Ubuntu 24.04 컨테이너에 담았습니다. x86-64용 설치 경로도 넣었지만 실행해 보지는 않았습니다.

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/Atom-oh/tech-blog
cd tech-blog && git sparse-checkout set assets/data/verified-vm-isolation
cd assets/data/verified-vm-isolation/scripts
docker build -t page-proof .
docker run --rm -it page-proof
```

컨테이너 안에서:

```bash
verus --no-cheating src/main.rs                       # 정상 코드 증명
patch -p1 < variants/09-bug.patch                     # 결함 심기. 되돌리기는 patch -R -p1 < ...
verus src/main.rs                                     # 거부된다
verus --no-verify --compile src/main.rs -C opt-level=3 -o /tmp/bug9
/tmp/bug9 uniform 1 20000000                          # 무작위 시험은 통과한다
/tmp/bug9 witness 9                                   # 정해 둔 순서로는 드러난다
```

모두 다시 하려면(동작 2억 번짜리 시험은 CPU 5개로 10분 안팎):

```bash
JOBS=4 ./verify-all.sh /tmp/v                         # 코드 24벌의 증명과 실행 파일. 1분 안팎
python3 check_annotations.py /tmp/v                   # 결함 패치가 약속을 약하게 만들지 않았는지
./leaks.sh /tmp/v                                     # 재현 순서, 통과했는데 새는 경우
./timing.sh /tmp/v 25                                 # 시간으로 비밀 1비트 맞히기
JOBS=4 ./fuzz-all.sh /tmp/v 200000000 5 01-bug 02-bug 03-bug 04-bug 05-bug 06-bug 07-bug 08-bug 09-bug 10-bug base
/tmp/v/bin/B-wrong-trust uniform32 1 20000000         # 32칸 페이지 시험. 시드는 1~5
/tmp/v/bin/09-bug long 1 50000000                     # uniform에서 한 판의 길이만 5,000번으로 늘린 시험(edge는 없음). 07-bug와 base도 돌렸다. 시드는 1~5
```

끝나면 `docker rmi page-proof`로 지웁니다.

## 파일

| 파일 | 내용 |
|---|---|
| `plan.md` | 결함, 횟수, 예상을 실행 전에 고정한 계획. 바꾼 점은 끝에 있음 |
| `scripts/src/spec.rs` | 약속 |
| `scripts/src/pages.rs` | 모형. 증명과 시험이 같은 파일을 쓴다 |
| `scripts/src/main.rs` | 기준 모형, 무작위 시험, 재현 순서, 새는 경우. 증명 대상이 아님 |
| `scripts/variants/NN-bug.patch`, `NN-fixed.patch` | 결함과, 같은 약속을 가진 고친 짝 |
| `scripts/variants/g*.patch` | 결함이 아닌 변경. `-reproved`는 힌트를 고친 것 |
| `scripts/variants/A-*, B-*, C-*, E-*.patch` | 증명을 통과하지만 새거나(A, B, C) 곧 멈추는(E) 코드 |
| `scripts/render.py`, `summarize.py` | 그림과 요약 |
| `measured/verify.tsv`, `verus-log/` | 증명 결과와 Verus의 출력. 열은 이름, 기본 옵션, `--no-cheating`, 요약. 로그의 `.strict`는 `--no-cheating` |
| `measured/fuzz.tsv`, `fuzz-fixed.tsv` | 무작위 시험(시드마다 2억 번). 고친 짝은 시드 1개 |
| `measured/fuzz-32words.tsv`, `fuzz-long.tsv` | 계획에 없던 추가 시험 |
| `measured/leaks.txt`, `timing.txt`, `timing-first.txt` | 새는 경우와 시간. `first`는 처음에 잰 시드 5개 |
| `measured/article-commands.txt` | 본문의 명령을 차례대로 뽑아 새 컨테이너에서 실행한 기록. 끝에 확인 문제 2와 3의 명령이 있다. `git clone` 단계는 글이 공개된 뒤에야 할 수 있어 같은 파일을 복사해 실행했다 |
| `measured/annotations.txt` | 약속 비교 결과. `A-spec-gap`은 일부러 약속을 뺀 것 |
