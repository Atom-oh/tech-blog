# INTPOST 설계 명세서

본 문서는 `original/INTPOST.cbl`과 바이트 단위로 동일하게 동작하는 프로그램을 구현하기 위한 자료 구조, 계산 순서, 반올림 및 넘침(overflow)/절사(truncation) 규칙을 정의합니다.

---

## 1. 레코드 구조

### 1.1 `PARMIN` (20바이트, 입력)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0 | 8 | `PRM-RUN-DATE` | `9(8)` (`YYYY`:0..4, `MM`:4..6, `DD`:6..8) |
| 8 | 1 | `PRM-FEE-SW` | `X` |
| 9 | 11 | `FILLER` | `X(11)` |

### 1.2 `RATEIN` (20바이트, 입력)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0 | 2 | `RT-TYPE` | `XX` |
| 2 | 9 | `RT-MIN` | `9(9)` |
| 11 | 5 | `RT-RATE` | `9V9(4)` |
| 16 | 4 | `FILLER` | `X(4)` |

### 1.3 `ACCTIN` / `ACCTOUT` (80바이트, 입출력)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0 | 8 | `AC-NO` | `9(8)` |
| 8 | 2 | `AC-TYPE` | `XX` |
| 10 | 4 | `AC-BRANCH` | `X(4)` |
| 14 | 6 | `AC-OPEN` | `YY`:14..16, `MM`:16..18, `DD`:18..20 |
| 20 | 11 | `AC-BAL` | `S9(9)V99` (EBCDIC sign) |
| 31 | 9 | `AC-LAST-INT` | `S9(7)V99` (EBCDIC sign) |
| 40 | 1 | `AC-STATUS` | `X` (`H`=보류, `C`=해지) |
| 41 | 7 | `AC-YTD-INT` | `S9(5)V99` (EBCDIC sign) |
| 48 | 20 | `AC-NAME` | `X(20)` |
| 68 | 12 | `FILLER` | `X(12)` |

### 1.4 `TXNIN` (40바이트, 입력)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0 | 8 | `TX-NO` | `9(8)` |
| 8 | 8 | `TX-DATE` | `9(8)` |
| 16 | 1 | `TX-CODE` | `X` |
| 17 | 9 | `TX-AMT` | `9(7)V99` |
| 26 | 14 | `TX-MEMO` | `X(14)` |

### 1.5 `REJOUT` (50바이트, 출력)
| 오프셋 | 길이 | 필드 | 형식 |
|---:|---:|---|---|
| 0 | 4 | `RJ-SEQ` | `9(4)` |
| 4 | 2 | `RJ-CODE` | `XX` |
| 6 | 40 | `RJ-TXN` | `X(40)` (원본 거래 40바이트 그대로) |
| 46 | 4 | `FILLER` | 공백 4바이트 |

### 1.6 `RPTOUT` (90바이트, 출력)

#### 상세 행 (`RPT-DETAIL`)
| 오프셋 | 길이 | 필드 | COBOL 편집 마스크 | 설명 |
|---:|---:|---|---|---|
| 0 | 8 | `RD-NO` | `9(8)` | 0 패딩 8자리 |
| 8 | 1 | `FILLER` | `X` | 공백 |
| 9 | 12 | `RD-NAME` | `X(12)` | `AC-NAME` 앞 12바이트 |
| 21 | 1 | `FILLER` | `X` | 공백 |
| 22 | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 음수면 끝 `-`, 아니면 끝 공백 |
| 35 | 1 | `FILLER` | `X` | 공백 |
| 36 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 음수면 끝 `CR`, 아니면 공백 2칸 |
| 47 | 1 | `FILLER` | `X` | 공백 |
| 48 | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` | 0이면 공백 7칸 |
| 55 | 1 | `FILLER` | `X` | 공백 |
| 56 | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` | 0이면 공백 6칸 |
| 62 | 1 | `FILLER` | `X` | 공백 |
| 63 | 6 | `RD-RATE` | `9.9(4)` | 예: `0.0350` |
| 69 | 1 | `FILLER` | `X` | 공백 |
| 70 | 1 | `RD-FLAG` | `X` | `*` 또는 공백 |
| 71 | 19? | → 20 | `X(20)` | 공백 20바이트 (총 90바이트: 0..71은 71바이트? 정확히 8+1+12+1+13+1+11+1+7+1+6+1+6+1+1+20 = 90) |

#### 합계 행 (`RPT-TOTAL`)
| 오프셋 | 길이 | 필드 | COBOL 편집 마스크 | 설명 |
|---:|---:|---|---|---|
| 0 | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| 8 | 1 | `FILLER` | `X` | 공백 |
| 9 | 4 | `RL-BRANCH` | `X(4)` | 지점코드 또는 공백 4칸(`TOTAL`) |
| 13 | 1 | `FILLER` | `X` | 공백 |
| 14 | 6 | `RL-CNT` | `ZZ,ZZ9` | 우측 정렬, 천단위 콤마 |
| 20 | 1 | `FILLER` | `X` | 공백 |
| 21 | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | 부동 `$`, 음수면 끝 `-`, 아니면 공백 |
| 39 | 1 | `FILLER` | `X` | 공백 |
| 40 | 16 | `RL-INT` | `-,---,---,--9.99` | 음수면 선두 `-`, 아니면 공백 |
| 56 | 34 | `FILLER` | `X(34)` | 공백 34바이트 |

---

## 2. 숫자 표현 및 반올림/절사 규칙

모든 금액·이자·금리·적수는 부동소수점(`double`)이 아닌 **고정소수점(`BigDecimal` 또는 scaled `long`)**으로 계산합니다.

| 변수 | COBOL PIC | 스케일 | 범위(절댓값) | 연산 방식 |
|---|---|---:|---|---|
| `AC-BAL` | `S9(9)V99` | 2 | `999,999,999.99` | `DOWN` 절사, 입금 시 `ON SIZE ERROR` 검사 |
| `AC-LAST-INT` | `S9(7)V99` | 2 | `9,999,999.99` | `DOWN` 절사 |
| `AC-YTD-INT` | `S9(5)V99` | 2 | `99,999.99` | `ON SIZE ERROR` 시 값 유지 + `WS-FLAG="*"` |
| `WS-ACCUM` | `S9(12)V99` | 2 | `999,999,999,999.99` | `DOWN` 절사 |
| `WS-AVG` | `S9(9)` | 0 | `999,999,999` | `HALF_UP` 반올림 (`WS-ACCUM / WS-DAYS`) |
| `WS-RATE` | `9V9(4)` | 4 | `9.9999` | 부호 없음, 계좌 간 유지 |
| `WS-DAILY` | `9V9(8)` | 8 | `9.99999999` | `DOWN` 절사 (`WS-RATE / WS-YEAR-DAYS`) |
| `WS-INT` | `S9(7)V99` | 2 | `9,999,999.99` | 적수<0이면 `DOWN`, 적수>=0이면 `HALF_UP` |
| `WS-TAX` | `9(5)V9` | 1 | `99,999.9` | `DOWN` 절사, `< 1`이면 `0` |
| `WS-FEE` | `9(5)V99` | 2 | `99,999.99` | 부호 없음 (`abs()` 처리) |
| `WS-EXC-FEE` | `9(3)V99` | 2 | `999.99` | 부호 없음 |
| `WS-WD-CNT` | `99` | 0 | `0..99` | 부호 없음 (`abs(val) % 100`) |

---

## 3. 계산 순서 (계좌 1건당)

1. `AC-NO <= WS-PREV-NO` 검사 (실패 시 `RETURN-CODE = 16` 종료).
2. `WS-PREV-NO = AC-NO`.
3. 지점 변경 시(`AC-BRANCH != WS-PREV-BRANCH` && `WS-PREV-BRANCH != 0x00000000`) `BRANCH` 합계 출력 후 지점 누계 초기화. `WS-PREV-BRANCH = AC-BRANCH`.
4. `WS-ACCUM, WS-WD-CNT, WS-INT, WS-TAX, WS-FEE, WS-EXC-FEE = 0`, `WS-FLAG = ' '`, `WS-LAST-DAY = WS-START-DAY`. (**`WS-RATE` 미초기화**)
5. `TX-NO < AC-NO`인 거래 모두 `E1` 거부.
6. `TX-NO == AC-NO`인 거래 순차 처리:
   - `E2`/`E4`/`E5` 검사 → 적수 및 `WS-LAST-DAY` 갱신 → `D`/`W`/`R`/`F`/기타(`E3`) 처리 (`D`의 `E6` 검사).
7. `PRM-MM == 1`이면 `AC-YTD-INT = 0`.
8. `AC-STATUS == 'C'`이면 11번으로 점프.
9. 이자 계산(`4000-INTEREST`):
   - 잔여 일수(`WS-RUN-DAY - WS-LAST-DAY + 1`) 적수 합산.
   - `AC-STATUS == 'H'`이면 10번으로.
   - `WS-ACCUM < 0`: `WS-INT = trunc2(WS-ACCUM * 0.18 / WS-YEAR-DAYS)` → `4000-POST`.
   - `WS-ACCUM >= 0`: `WS-AVG` → `4100-FIND-RATE` → `4200-LOYALTY` → `WS-DAILY = trunc8(WS-RATE / WS-YEAR-DAYS)` → `WS-INT = round2(WS-ACCUM * WS-DAILY)` → `WS-TAX = trunc1(WS-INT * 0.154)` → `WS-TAX < 1`이면 `0` → `4000-POST`.
   - `4000-POST`: `AC-BAL = trunc2(AC-BAL + WS-INT - WS-TAX)`, `AC-LAST-INT = WS-INT`, `AC-YTD-INT += WS-INT` (넘침 시 유지 + `WS-FLAG='*'`).
10. 수수료 계산(`5000-FEES`): `CK` 유지수수료 → `SV` 초과출금수수료.
11. `ACCTOUT` 쓰기 → `WS-FEE += WS-EXC-FEE` → `RPTOUT` 상세 행 쓰기 → `BR-*`, `GT-*` 누계 갱신.
