# INTPOST 상세 설계서 (Design)

본 문서는 `INTPOST`의 자료 구조, 레코드 레이아웃, 계산 순서, 반올림 및 넘침(Overflow/Truncation) 처리 규칙, 그리고 출력 편집 포맷을 정의한다.

---

## 1. 컴파일 환경 및 숫자 표현 규칙

원본은 GnuCOBOL 3.2에서 다음 옵션으로 컴파일된다:
```
cobc -x -std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic
```

### 1.1 EBCDIC Overpunch 부호 있는 숫자 (`PIC S9...`)
고정 길이 파일의 `PIC S9(m)V9(n)` 필드는 소수점 없이 `m+n`바이트 ASCII 숫자로 저장되며, **마지막 1바이트**에 부호와 숫자가 겹쳐 있다:

| 마지막 숫자 | 양수 (`+`) | 음수 (`-`) |
|---|---|---|
| 0 | `{` | `}` |
| 1 | `A` | `J` |
| 2 | `B` | `K` |
| 3 | `C` | `L` |
| 4 | `D` | `M` |
| 5 | `E` | `N` |
| 6 | `F` | `O` |
| 7 | `G` | `P` |
| 8 | `H` | `Q` |
| 9 | `I` | `R` |

- 읽기 시: 앞 `m+n-1`바이트는 `'0'..'9'`, 마지막 바이트가 `{`~`I`이면 양수(값 `0..9`), `}`~`R`이면 음수(값 `0..9`), `'0'..'9'`이면 양수로 해석한다.
- 쓰기 시: 절댓값을 `m+n`자리 0-채움 문자열로 만든 뒤, 마지막 자리에 대해 양수면 `{` / `A`..`I`, 음수면 `}` / `J`..`R`로 치환한다. `0`은 양수(`{`)로 출력한다.

### 1.2 부호 없는 숫자 (`PIC 9...`)
`m+n`바이트 0-채움 ASCII 숫자(`'0'..'9'`)로 읽고 쓴다.

---

## 2. 파일 레코드 레이아웃

### 2.1 `PARMIN` (20 bytes, 입력)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 8 | `PRM-RUN-DATE` | `9(8)` (`YYYY`: 0..3, `MM`: 4..5, `DD`: 6..7) |
| 8 | 1 | `PRM-FEE-SW` | `X` |
| 9 | 11 | `FILLER` | `X(11)` |

### 2.2 `RATEIN` (20 bytes, 입력)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 2 | `RT-TYPE` | `XX` |
| 2 | 9 | `RT-MIN` | `9(9)` |
| 11 | 5 | `RT-RATE` | `9V9(4)` |
| 16 | 4 | `FILLER` | `X(4)` |

### 2.3 `ACCTIN` / `ACCTOUT` (80 bytes, 입력/출력)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 8 | `AC-NO` | `9(8)` |
| 8 | 2 | `AC-TYPE` | `XX` |
| 10 | 4 | `AC-BRANCH` | `X(4)` |
| 14 | 6 | `AC-OPEN` | `YY`(14..15), `MM`(16..17), `DD`(18..19) (`99` 각 3개) |
| 20 | 11 | `AC-BAL` | `S9(9)V99` (EBCDIC overpunch) |
| 31 | 9 | `AC-LAST-INT` | `S9(7)V99` (EBCDIC overpunch) |
| 40 | 1 | `AC-STATUS` | `X` (`"H"`: 보류, `"C"`: 해지) |
| 41 | 7 | `AC-YTD-INT` | `S9(5)V99` (EBCDIC overpunch) |
| 48 | 20 | `AC-NAME` | `X(20)` |
| 68 | 12 | `FILLER` | `X(12)` |

### 2.4 `TXNIN` (40 bytes, 입력)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 8 | `TX-NO` | `9(8)` |
| 8 | 8 | `TX-DATE` | `9(8)` |
| 16 | 1 | `TX-CODE` | `X` |
| 17 | 9 | `TX-AMT` | `9(7)V99` |
| 26 | 14 | `TX-MEMO` | `X(14)` |

### 2.5 `REJOUT` (50 bytes, 출력)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 4 | `RJ-SEQ` | `9(4)` (0-채움) |
| 4 | 2 | `RJ-CODE` | `XX` (`"E1"`~`"E6"`) |
| 6 | 40 | `RJ-TXN` | `X(40)` (원본 `TXN-REC` 40바이트 그대로) |
| 46 | 4 | `FILLER` | 공백 4바이트 |

### 2.6 `RPTOUT` (90 bytes, 출력)
#### 상세 레코드 (`RPT-DETAIL`)
| 오프셋 | 길이 | 필드 | COBOL 편집 PIC |
|---|---|---|---|
| 0 | 8 | `RD-NO` | `9(8)` |
| 8 | 1 | space | `' '` |
| 9 | 12 | `RD-NAME` | `X(12)` (`AC-NAME`의 앞 12바이트) |
| 21 | 1 | space | `' '` |
| 22 | 12 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` |
| 34 | 1 | space | `' '` |
| 35 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` |
| 46 | 1 | space | `' '` |
| 47 | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` |
| 54 | 1 | space | `' '` |
| 55 | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` |
| 61 | 1 | space | `' '` |
| 62 | 6 | `RD-RATE` | `9.9(4)` |
| 68 | 1 | space | `' '` |
| 69 | 1 | `RD-FLAG` | `X` (`' '` 또는 `'*'`) |
| 70 | 20 | spaces | 공백 20바이트 |

#### 합계 레코드 (`RPT-TOTAL`)
| 오프셋 | 길이 | 필드 | COBOL 편집 PIC |
|---|---|---|---|
| 0 | 8 | `RL-TEXT` | `X(8)` (`"BRANCH  "` 또는 `"TOTAL   "`) |
| 8 | 1 | space | `' '` |
| 9 | 4 | `RL-BRANCH` | `X(4)` (전체 합계는 공백 4바이트) |
| 13 | 1 | space | `' '` |
| 14 | 6 | `RL-CNT` | `ZZ,ZZ9` |
| 20 | 1 | space | `' '` |
| 21 | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` |
| 39 | 1 | space | `' '` |
| 40 | 16 | `RL-INT` | `-,---,---,--9.99` |
| 56 | 34 | spaces | 공백 34바이트 |

---

## 3. 편집 포맷 규칙

- **`Z,ZZZ,ZZ9.99-`** (12바이트):
  - 쉼표 포함, 선행 0은 공백 처리(단 소수점 앞 1자리는 최소 출력).
  - 음수면 끝에 `-`, 0 이상이면 끝에 `' '`.
- **`ZZ,ZZ9.99CR`** (11바이트):
  - 쉼표 포함, 선행 0은 공백 처리.
  - 음수면 끝에 `CR`, 0 이상이면 끝에 `"  "`(공백 2개).
- **`Z,ZZ9.9`** (7바이트, `BLANK WHEN ZERO`):
  - 값이 `0`이면 전체 7바이트 공백.
- **`ZZ9.99`** (6바이트, `BLANK WHEN ZERO`):
  - 값이 `0`이면 전체 6바이트 공백.
- **`9.9(4)`** (6바이트):
  - 예: `0.0340`.
- **`ZZ,ZZ9`** (6바이트):
  - 쉼표 포함, 선행 0은 공백 처리.
- **`$$,$$$,$$$,$$9.99-`** (18바이트):
  - floating `$` 기호가 첫 유효 숫자 바로 왼쪽에 붙는다.
  - 음수면 끝에 `-`, 0 이상이면 끝에 `' '`.
- **`-,---,---,--9.99`** (16바이트):
  - floating `-` 기호: 음수면 첫 유효 숫자 바로 왼쪽에 `-`가 붙고, 0 이상이면 부호 없음(공백).

---

## 4. 내부 자료 구조 (Java `BigDecimal` 스케일 매핑)

COBOL의 고정 소수점 연산과 동일하게 동작하려면 `double`/`float`를 쓰지 말고 `BigDecimal`을 사용한다.

| COBOL 변수 | PIC | 정수부 자릿수 | 소수부 자릿수 | 비고 |
|---|---|---|---|---|
| `AC-BAL` | `S9(9)V99` | 9 | 2 | |
| `AC-LAST-INT` | `S9(7)V99` | 7 | 2 | |
| `AC-YTD-INT` | `S9(5)V99` | 5 | 2 | |
| `TX-AMT` | `9(7)V99` | 7 | 2 | |
| `WS-ACCUM` | `S9(12)V99` | 12 | 2 | |
| `WS-AVG` | `S9(9)` | 9 | 0 | |
| `WS-RATE` | `9V9(4)` | 1 | 4 | **계좌 간 유지** |
| `WS-DAILY` | `9V9(8)` | 1 | 8 | 절삭 |
| `WS-INT` | `S9(7)V99` | 7 | 2 | |
| `WS-TAX` | `9(5)V9` | 5 | 1 | 절삭 |
| `WS-FEE` | `9(5)V99` | 5 | 2 | |
| `WS-EXC-FEE` | `9(3)V99` | 3 | 2 | |
| `WS-WD-CNT` | `99` | 2 | 0 | 2자리 절삭(wrap) |
| `BR-BAL`, `GT-BAL` | `S9(11)V99` | 11 | 2 | |
| `BR-INT`, `GT-INT` | `S9(9)V99` | 9 | 2 | |

---

## 5. 계산 순서, 반올림 및 넘침(Overflow) 처리

### 5.1 반올림 모드
- `ROUNDED`가 지정된 문장: `RoundingMode.HALF_UP` (절댓값 기준 0.5 이상이면 올림; COBOL의 기본 반올림과 동일).
- `ROUNDED`가 없는 문장: `RoundingMode.DOWN` (0 방향으로 절삭).

### 5.2 나눗셈 정밀도
- `WS-DAILY = WS-RATE / WS-YEAR-DAYS`:
  - `WS-RATE.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN)`
- `WS-AVG = WS-ACCUM / WS-DAYS` (`ROUNDED`):
  - `WS-ACCUM.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP)`
- 음수 적수 이자 `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (no `ROUNDED`):
  - `WS-ACCUM.multiply(new BigDecimal("0.18")).divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN)`
- 양수/0 적수 이자 `WS-INT = WS-ACCUM * WS-DAILY` (`ROUNDED`):
  - `WS-ACCUM.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP)`
- 세금 `WS-TAX = WS-INT * 0.154` (no `ROUNDED`):
  - `wsInt.multiply(new BigDecimal("0.154")).setScale(1, RoundingMode.DOWN)`
  - 이후 `wsTax.compareTo(BigDecimal.ONE) < 0`이면 `wsTax = BigDecimal.ZERO.setScale(1)`.

### 5.3 크기 초과(`SIZE ERROR`) 및 절삭
- **`ON SIZE ERROR`가 있는 연산** (초과 시 원래 값 유지 + 에러/플래그 설정):
  1. 입금(`"D"`): `AC-BAL + TX-AMT`의 절댓값이 `1000000000.00`(`10^9`) 이상이면 `AC-BAL`을 변경하지 않고 `"E6"`으로 거절.
  2. 연누계(`AC-YTD-INT`): `AC-YTD-INT + WS-INT`의 절댓값이 `100000.00`(`10^5`) 이상이면 `AC-YTD-INT`를 변경하지 않고 `WS-FLAG = '*'`.
- **`ON SIZE ERROR`가 없는 연산** (COBOL의 하위 자릿수 절삭 적용):
  - 모든 `S9(m)V9(n)` / `9(m)V9(n)` 대입 시 `value.remainder(10^m)`(스케일 `n` 유지)로 상위 자릿수를 버린다.
  - 특히 `WS-WD-CNT`(`PIC 99`)는 `2`자리로 절삭된다(`abs(x) % 100`).
