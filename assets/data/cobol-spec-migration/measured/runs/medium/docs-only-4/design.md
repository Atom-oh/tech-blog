# INTPOST 설계 명세 (`docs/design.md`)

본 문서는 `docs/requirements.md`를 바이트 단위로 동일하게 구현하기 위한 자료 구조, 계산 순서, 반올림·절삭·넘침 처리, 편집 포맷 규칙을 정의합니다.

---

## 1. 컴파일·실행 기준

- 원본 기준: GnuCOBOL 3.2, `-std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic`.
- Java 기준: Java 21 표준 라이브러리만 사용, `src/` 하위, 패키지 없는 시작 클래스 `Intpost`.
- 실행: `java -cp out Intpost <디렉터리>`.
- 모든 파일 입출력은 `StandardCharsets.ISO_8859_1`로 처리한다.

---

## 2. 고정 길이 레코드 레이아웃 (바이트 오프셋, `[시작, 끝)`)

### 2.1 `PARMIN` (20바이트)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0..8 | 8 | `PRM-RUN-DATE` | `9(8)` (`YYYYMMDD`: 0..4 연, 4..6 월, 6..8 일) |
| 8..9 | 1 | `PRM-FEE-SW` | `X` |
| 9..20 | 11 | `FILLER` | `X(11)` |

### 2.2 `RATEIN` (20바이트)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0..2 | 2 | `RT-TYPE` | `XX` |
| 2..11 | 9 | `RT-MIN` | `9(9)` (정수) |
| 11..16 | 5 | `RT-RATE` | `9V9(4)` (scale=4) |
| 16..20 | 4 | `FILLER` | `X(4)` |

### 2.3 `ACCTIN` / `ACCTOUT` (80바이트)
| 오프셋 | 길이 | 필드 | 형식 | 갱신 여부 |
|---:|---:|---|---|---|
| 0..8 | 8 | `AC-NO` | `9(8)` | 원본 유지 |
| 8..10 | 2 | `AC-TYPE` | `XX` | 원본 유지 |
| 10..14 | 4 | `AC-BRANCH` | `X(4)` | 원본 유지 |
| 14..16 | 2 | `AC-OPEN-YY` | `99` | 원본 유지 |
| 16..18 | 2 | `AC-OPEN-MM` | `99` | 원본 유지 |
| 18..20 | 2 | `AC-OPEN-DD` | `99` | 원본 유지 |
| 20..31 | 11 | `AC-BAL` | `S9(9)V99` (EBCDIC overpunch) | **갱신** |
| 31..40 | 9 | `AC-LAST-INT` | `S9(7)V99` (EBCDIC overpunch) | **갱신** |
| 40..41 | 1 | `AC-STATUS` | `X` (`H`/`C`) | 원본 유지 |
| 41..48 | 7 | `AC-YTD-INT` | `S9(5)V99` (EBCDIC overpunch) | **갱신** |
| 48..68 | 20 | `AC-NAME` | `X(20)` | 원본 유지 |
| 68..80 | 12 | `FILLER` | `X(12)` | 원본 유지 |

### 2.4 `TXNIN` (40바이트)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0..8 | 8 | `TX-NO` | `9(8)` |
| 8..16 | 8 | `TX-DATE` | `9(8)` |
| 16..17 | 1 | `TX-CODE` | `X` |
| 17..26 | 9 | `TX-AMT` | `9(7)V99` (scale=2, 숫자 여부 검사 대상) |
| 26..40 | 14 | `TX-MEMO` | `X(14)` |

### 2.5 `REJOUT` (50바이트)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0..4 | 4 | `RJ-SEQ` | `9(4)` (0채움) |
| 4..6 | 2 | `RJ-CODE` | `XX` (`E1`~`E6`) |
| 6..46 | 40 | `RJ-TXN` | 원본 `TXN-REC` 40바이트 |
| 46..50 | 4 | `FILLER` | 공백 4바이트 |

### 2.6 `RPTOUT` — 명세 레코드 (90바이트)
| 오프셋 | 길이 | 필드 | 편집 형식 |
|---:|---:|---|---|
| 0..8 | 8 | `RD-NO` | `9(8)` |
| 8..9 | 1 | 공백 | `' '` |
| 9..21 | 12 | `RD-NAME` | `AC-NAME[0..12)` |
| 21..22 | 1 | 공백 | `' '` |
| 22..35 | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` |
| 35..36 | 1 | 공백 | `' '` |
| 36..47 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` |
| 47..48 | 1 | 공백 | `' '` |
| 48..55 | 7 | `RD-TAX` | `Z,ZZ9.9` (`BLANK WHEN ZERO`) |
| 55..56 | 1 | 공백 | `' '` |
| 56..62 | 6 | `RD-FEE` | `ZZ9.99` (`BLANK WHEN ZERO`) |
| 62..63 | 1 | 공백 | `' '` |
| 63..69 | 6 | `RD-RATE` | `9.9999` |
| 69..70 | 1 | 공백 | `' '` |
| 70..71 | 1 | `RD-FLAG` | `'*'` 또는 `' '` |
| 71..90 | 19 | 공백 | 공백 19바이트 (`FILLER X(20)`을 90바이트로 절삭) |

### 2.7 `RPTOUT` — 합계 레코드 (90바이트)
| 오프셋 | 길이 | 필드 | 편집 형식 |
|---:|---:|---|---|
| 0..8 | 8 | `RL-TEXT` | `"BRANCH  "` 또는 `"TOTAL   "` |
| 8..9 | 1 | 공백 | `' '` |
| 9..13 | 4 | `RL-BRANCH` | 지점 코드 또는 `"    "` |
| 13..14 | 1 | 공백 | `' '` |
| 14..20 | 6 | `RL-CNT` | `ZZ,ZZ9` |
| 20..21 | 1 | 공백 | `' '` |
| 21..39 | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` |
| 39..40 | 1 | 공백 | `' '` |
| 40..56 | 16 | `RL-INT` | `-,---,---,--9.99` |
| 56..90 | 34 | 공백 | 공백 34바이트 |

---

## 3. 자료 구조 및 정밀도 설계

Java에서는 부동소수점(`double`) 오차를 피하기 위해 **모든 금액·이율·적수·누적치를 `BigDecimal` 또는 고정 스케일 정수(`long`)**로 관리한다.

| COBOL 변수 | PIC | 권장 Java 타입 | 스케일/범위 | 비고 |
|---|---|---|---|---|
| `RATE-ENT` | `OCCURS 12` | 배열/리스트(최대 12) | - | `type: String`, `min: long`, `rate: int`(×10^4) |
| `AC-BAL` | `S9(9)V99` | `long` (센트 단위) | `±999_999_999_99` | `truncSigned(v, 11)` |
| `AC-LAST-INT` | `S9(7)V99` | `long` (센트 단위) | `±9_999_999_99` | `truncSigned(v, 9)` |
| `AC-YTD-INT` | `S9(5)V99` | `long` (센트 단위) | `±99_999_99` | `ON SIZE ERROR` 검사 |
| `TX-AMT` | `9(7)V99` | `long` (센트 단위) | `0..9_999_999_99` | 9바이트 ASCII 숫자 검증 |
| `WS-ACCUM` | `S9(12)V99` | `long` 또는 `BigDecimal` | `±999_999_999_999_99` | `truncSigned(v, 14)` |
| `WS-AVG` | `S9(9)` | `long` | `±999_999_999` | `round0` (HALF_UP) |
| `WS-RATE` | `9V9(4)` | `int` (×10^4) | `0..99_999` | **계좌 간 유지!** |
| `WS-DAILY` | `9V9(8)` | `long` (×10^8) | `0..999_999_999` | `trunc8` (DOWN) |
| `WS-INT` | `S9(7)V99` | `long` (센트 단위) | `±9_999_999_99` | 대월: DOWN, 일반: HALF_UP |
| `WS-TAX` | `9(5)V9` | `long` (×10 단위) | `0..999_999` | `trunc1` (DOWN), `< 10`이면 `0` |
| `WS-FEE` | `9(5)V99` | `long` (센트 단위) | `0..9_999_999` | unsigned 절댓값 절삭 |
| `WS-EXC-FEE` | `9(3)V99` | `long` (센트 단위) | `0..99_999` | unsigned 절삭 |
| `WS-DAYS` | `9(3)` | `int` | `0..999` | `abs(v) % 1000` |
| `WS-WD-CNT` | `9` | `int` | `0..9` | `abs(v) % 10` |
| `WS-REJ-SEQ` | `9(4)` | `int` | `0..9999` | `(v + 1) % 10000` |
| `BR-CNT` / `GT-CNT` | `9(3)` / `9(5)` | `int` | `0..999` / `0..99999` | unsigned 절삭 |
| `BR-BAL` / `GT-BAL` | `S9(11)V99` | `BigDecimal` 또는 `long` | `±99_999_999_999_99` | `truncSigned(v, 13)` |
| `BR-INT` / `GT-INT` | `S9(9)V99` | `long` (센트 단위) | `±999_999_999_99` | `truncSigned(v, 11)` |
| `WS-PREV-BRANCH` | `X(4)` | `byte[4]` | 초기 `{0,0,0,0}` | `LOW-VALUES` 비교 |

---

## 4. 공통 연산·반올림·넘침 처리 규칙

### 4.1 반올림 및 절삭 (`BigDecimal`)
- **COBOL `ROUNDED`** (`-std=ibm`): `RoundingMode.HALF_UP` (0에서 먼 방향으로 반올림, 즉 half-away-from-zero).
- **COBOL 일반 대입** (`ROUNDED` 없음): `RoundingMode.DOWN` (0 방향으로 소수 자리 절삭).
- 나눗셈의 중간 정밀도: `-fno-arithmetic-osvs`이므로 충분한 정밀도(예: `MathContext.DECIMAL128` 또는 스케일 20 이상)를 사용한 뒤 대상 필드 대입 시 `HALF_UP` 또는 `DOWN`으로 맞춘다.

### 4.2 자리수 넘침(Overflow) 처리
- **일반 `ADD` / `SUBTRACT` / `COMPUTE` (`ON SIZE ERROR` 없음)**:
  - 부호 있는 필드(`S9(n)`): `sign * (abs(value) % 10^n)` (상위 자릿수 절삭, 부호 유지).
  - 부호 없는 필드(`9(n)`): `abs(value) % 10^n` (부호를 버리고 상위 자릿수 절삭).
- **`ON SIZE ERROR`가 있는 연산**:
  - `TX-CODE == "D"` (`AC-BAL + TX-AMT`): `abs(newVal) >= 10^11`이면 `AC-BAL`을 변경하지 않고 `E6` 거부.
  - `ADD WS-INT TO AC-YTD-INT`: `abs(newVal) >= 10^7`이면 `AC-YTD-INT`를 변경하지 않고 `WS-FLAG = '*'`.

### 4.3 주요 계산식 (정확한 스케일)
1. **일수 번호 (`dayNumber(year, month, day)`)**:
   - `cum = {0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334}` (1-indexed).
   - `quot = year / 4`, `rem = year % 4`.
   - `dayno = year * 365 + quot + cum[month] + day - (rem == 0 && month < 3 ? 1 : 0)`.
2. **당월 마이너스 적수 이자 (`WS-ACCUM < 0`)**:
   - `WS-INT_cents = truncDown((accum_cents * 18) / (100 * yearDays))`
   - 즉 `BigDecimal.valueOf(accumCents).multiply(new BigDecimal("0.18")).divide(BigDecimal.valueOf(yearDays), 0, RoundingMode.DOWN)`.
3. **평균잔액 (`WS-AVG`, `WS-ACCUM >= 0`)**:
   - `WS-AVG_int = roundHalfUp(accumCents / (100 * days))`.
4. **일 이율 (`WS-DAILY`)**:
   - `WS-DAILY_e8 = truncDown((rate_e4 * 10000) / yearDays)`.
5. **일반 이자 (`WS-INT`)**:
   - `WS-INT_cents = roundHalfUp((accumCents * daily_e8) / 100_000_000)`.
6. **원천징수 세금 (`WS-TAX`)**:
   - `WS-TAX_e1 = truncDown((intCents * 154) / 10_000)`. (단위: 0.1원/달러)
   - `if (tax_e1 < 10) tax_e1 = 0;` (`WS-TAX < 1.0`).
   - `AC-BAL` 반영 시 `WS-TAX_cents = tax_e1 * 10`.
   - `AC-BAL_cents = truncSigned(balCents + intCents - taxCents, 11)`.

---

## 5. EBCDIC Overpunch 변환 규칙

```text
양수 테이블 (+0..+9): "{ABCDEFGHI"
음수 테이블 (-0..-9): "}JKLMNOPQR"
```

- **디코딩 (`decodeSigned`)**:
  - 앞 `n-1`바이트는 ASCII 숫자(`'0'..'9'`).
  - 마지막 바이트 `c`:
    - `c`가 `{` 또는 `A`..`I`이면 부호 `+`, 마지막 자릿수 `0..9`.
    - `c`가 `}` 또는 `J`..`R`이면 부호 `-`, 마지막 자릿수 `0..9`.
    - `c`가 `'0'..'9'`이면 부호 `+`, 마지막 자릿수 `c - '0'`.
- **인코딩 (`encodeSigned(long value, int width)`)**:
  - `neg = value < 0`, `abs = Math.abs(value) % 10^width`.
  - 앞 `width-1`자리는 `'0'`으로 채운 십진수 문자열.
  - 마지막 자릿수 `d = (int)(abs % 10)`를 `neg ? NEG_CHARS[d] : POS_CHARS[d]`로 변환.

---

## 6. 편집 포맷(Edited Picture) 알고리즘

모든 숫자 편집은 먼저 대상 `PIC`의 정수 자리수(절삭 후)와 소수 자리수로 숫자를 분리한 뒤 적용한다.

- **`Z,ZZZ,ZZ9.99-` (`RD-BAL`, 13바이트)**:
  - 정수부 7자리(상위 절삭), 소수부 2자리.
  - 선행 `0`과 그 뒤의 콤마는 공백으로 치환하되 일의 자리는 항상 출력(`0` → `"        0.00 "`).
  - 음수면 끝에 `'-'`, `>= 0`이면 `' '`.
- **`ZZ,ZZ9.99CR` (`RD-INT`, 11바이트)**:
  - 정수부 5자리(상위 절삭), 소수부 2자리.
  - 음수면 끝에 `"CR"`, `>= 0`이면 `"  "`.
- **`Z,ZZ9.9` (`RD-TAX`, 7바이트, `BLANK WHEN ZERO`)**:
  - 값이 `0`이면 `"       "` (공백 7바이트).
  - 정수부 4자리, 소수부 1자리.
- **`ZZ9.99` (`RD-FEE`, 6바이트, `BLANK WHEN ZERO`)**:
  - 값이 `0`이면 `"      "` (공백 6바이트).
  - 정수부 3자리, 소수부 2자리.
- **`9.9999` (`RD-RATE`, 6바이트)**:
  - 정수부 1자리(상위 절삭), `.`, 소수부 4자리(0채움).
- **`ZZ,ZZ9` (`RL-CNT`, 6바이트)**:
  - 정수부 5자리, 콤마 포함, 선행 0 억제(`0` → `"     0"`).
- **`$$,$$$,$$$,$$9.99-` (`RL-BAL`, 18바이트)**:
  - 정수부 11자리(상위 절삭), 소수부 2자리, 끝자리 `'-'` 또는 `' '`.
  - 가장 왼쪽의 유효 숫자(또는 `0`의 일의 자리) 바로 왼쪽에 `'$'` 하나를 배치하고, 그 왼쪽은 모두 공백.
- **`-,---,---,--9.99` (`RL-INT`, 16바이트)**:
  - 정수부 9자리(부호 위치 포함 10슬롯, 콤마 3개), 소수부 2자리.
  - 음수면 가장 왼쪽의 유효 숫자(또는 `0`의 일의 자리) 바로 왼쪽에 `'-'` 하나를 배치하고, 그 왼쪽은 모두 공백. `>= 0`이면 부호 위치는 공백.

---

## 7. 전체 처리 흐름

```mermaid
flowchart TD
    A["시작: 파일 7개 열기"] --> B{"PARMIN 읽기 성공?"}
    B -- No --> Z12["파일 닫기, RC=12"]
    B -- Yes --> C["RATEIN 최대 12건 적재"]
    C --> D["WS-RUN-DAY, WS-YEAR-DAYS, WS-START-DATE, WS-START-DAY 계산"]
    D --> E["첫 ACCTIN, 첫 TXNIN 읽기"]
    E --> F{"ACCT-EOF?"}
    F -- No --> G{"AC-NO <= WS-PREV-NO?"}
    G -- Yes --> Z16["파일 닫기, RC=16"]
    G -- No --> H["지점 변경 시 BRANCH 소계 출력"]
    H --> I["작업 변수 초기화 (WS-RATE 유지!)"]
    I --> J["TX-NO < AC-NO 동안 E1 거부"]
    J --> K["TX-NO == AC-NO 동안 거래 처리"]
    K --> L["PRM-MM==1이면 AC-YTD-INT=0"]
    L --> M{"AC-CLOSED?"}
    M -- Yes --> P["ACCTOUT, RPTOUT 명세 출력 및 합계 누적"]
    M -- No --> N["4000-INTEREST (적수합산, H제외, 대월/일반, 반영)"]
    N --> O["5000-FEES (CK 유지수수료, SV 6회 초과 수수료)"]
    O --> P
    P --> Q["다음 ACCTIN 읽기"]
    Q --> F
    F -- Yes --> R["남은 TXNIN 모두 E1 거부"]
    R --> S["BRANCH 소계 출력 (빈 ACCTIN이어도 1건 출력)"]
    S --> T["TOTAL 합계 출력"]
    T --> Z0["파일 닫기, RC=0"]
```
