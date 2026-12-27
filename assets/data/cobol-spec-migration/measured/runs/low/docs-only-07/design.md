# INTPOST 설계 명세서 (`docs/design.md`)

이 문서는 `INTPOST`의 레코드 레이아웃, 자료형, 계산 순서, 반올림 및 넘침(절삭) 처리 규칙을 정의합니다.

---

## 1. 파일 레코드 레이아웃 (고정 길이, 줄바꿈 없음, ISO-8859-1)

### 1.1 `PARMIN` (20 bytes)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 8 | `PRM-RUN-DATE` | `9(8)` (YYYY: 0..4, MM: 4..6, DD: 6..8) |
| 8 | 1 | `PRM-FEE-SW` | `X` |
| 9 | 11 | `FILLER` | `X(11)` |

### 1.2 `RATEIN` (20 bytes)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 2 | `RT-TYPE` | `XX` |
| 2 | 9 | `RT-MIN` | `9(9)` |
| 11 | 5 | `RT-RATE` | `9V9(4)` |
| 16 | 4 | `FILLER` | `X(4)` |

### 1.3 `ACCTIN` / `ACCTOUT` (80 bytes)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 8 | `AC-NO` | `9(8)` |
| 8 | 2 | `AC-TYPE` | `XX` |
| 10 | 4 | `AC-BRANCH` | `X(4)` |
| 14 | 6 | `AC-OPEN` | `YY(2) MM(2) DD(2)` |
| 20 | 11 | `AC-BAL` | `S9(9)V99` (EBCDIC overpunch) |
| 31 | 9 | `AC-LAST-INT` | `S9(7)V99` (EBCDIC overpunch) |
| 40 | 1 | `AC-STATUS` | `X` (`H`=보류, `C`=해지) |
| 41 | 7 | `AC-YTD-INT` | `S9(5)V99` (EBCDIC overpunch) |
| 48 | 20 | `AC-NAME` | `X(20)` |
| 68 | 12 | `FILLER` | `X(12)` |

### 1.4 `TXNIN` (40 bytes)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 8 | `TX-NO` | `9(8)` |
| 8 | 8 | `TX-DATE` | `9(8)` |
| 16 | 1 | `TX-CODE` | `X` (`D`, `W`, `R`, `F`) |
| 17 | 9 | `TX-AMT` | `9(7)V99` |
| 26 | 14 | `TX-MEMO` | `X(14)` |

### 1.5 `REJOUT` (50 bytes)
| 오프셋 | 길이 | 필드 | 타입 |
|---|---|---|---|
| 0 | 4 | `RJ-SEQ` | `9(4)` (1부터 시작, 4자리 0 패딩) |
| 4 | 2 | `RJ-CODE` | `XX` (`E1`~`E6`) |
| 6 | 40 | `RJ-TXN` | `X(40)` (원본 `TXN-REC` 복사) |
| 46 | 4 | `FILLER` | `X(4)` (공백) |

### 1.6 `RPTOUT` (90 bytes)

**상세 행 (`RPT-DETAIL`)**
| 오프셋 | 길이 | 필드 | PIC 포맷 |
|---|---|---|---|
| 0 | 8 | `RD-NO` | `9(8)` |
| 8 | 1 | space | `X` |
| 9 | 12 | `RD-NAME` | `X(12)` (`AC-NAME` 앞 12바이트) |
| 21 | 1 | space | `X` |
| 22 | 12 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` (음수일 때 `-`, 0 이상이면 공백) |
| 34 | 1 | space | `X` |
| 35 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` (음수일 때 `CR`, 0 이상이면 공백 2칸) |
| 46 | 1 | space | `X` |
| 47 | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` |
| 54 | 1 | space | `X` |
| 55 | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` |
| 61 | 1 | space | `X` |
| 62 | 6 | `RD-RATE` | `9.9(4)` |
| 68 | 1 | space | `X` |
| 69 | 1 | `RD-FLAG` | `X` (`*` 또는 공백) |
| 70 | 20 | spaces | `X(20)` |

**소계 / 총계 행 (`RPT-TOTAL`)**
| 오프셋 | 길이 | 필드 | PIC 포맷 |
|---|---|---|---|
| 0 | 8 | `RL-TEXT` | `X(8)` (`"BRANCH  "` 또는 `"TOTAL   "`) |
| 8 | 1 | space | `X` |
| 9 | 4 | `RL-BRANCH` | `X(4)` (총계는 공백 4칸) |
| 13 | 1 | space | `X` |
| 14 | 6 | `RL-CNT` | `ZZ,ZZ9` |
| 20 | 1 | space | `X` |
| 21 | 19 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` (플로팅 `$`, 음수일 때 `-`) |
| 40 | 1 | space | `X` |
| 41 | 15 | `RL-INT` | `-,---,---,--9.99` (음수일 때 `-`, 0 이상이면 공백) |
| 56 | 34 | spaces | `X(34)` |

---

## 2. EBCDIC 부호 숫자(Overpunch) 인코딩

마지막 자리 숫자와 부호를 1바이트로 결합한다:
- 양수(`>= 0`): `0`→`{`, `1`→`A`, `2`→`B`, `3`→`C`, `4`→`D`, `5`→`E`, `6`→`F`, `7`→`G`, `8`→`H`, `9`→`I`
- 음수(`< 0`): `0`→`}`, `1`→`J`, `2`→`K`, `3`→`L`, `4`→`M`, `5`→`N`, `6`→`O`, `7`→`P`, `8`→`Q`, `9`→`R`
- 앞자리들은 일반 ASCII 숫자 `'0'`~`'9'`로 0 패딩한다.

---

## 3. 날짜 일련번호 알고리즘 (`7000-DAY-NUMBER`)

월별 누적 일수 테이블 `CUM-DAY` (1-indexed):
`[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]`

```
quot = yyyy / 4          (정수 나눗셈)
rem  = yyyy % 4
dayno = yyyy * 365 + quot + CUM-DAY[mm] + dd
if (rem == 0 && mm < 3):
    dayno = dayno - 1
```

---

## 4. 정밀도, 반올림, 넘침/절삭 처리

모든 금액/금리 연산은 `BigDecimal`로 수행하며, 별도 명시가 없으면 **0 방향 절삭(`RoundingMode.DOWN`)**하고 정수부 자릿수를 초과하면 **상위 자릿수를 버린다(truncate)**.

| 변수 | COBOL PIC | 정수 자릿수 | 소수 자릿수 | 부호 |
|---|---|---|---|---|
| `WS-ACCUM` | `S9(12)V99` | 12 | 2 | 유 |
| `WS-AVG` | `S9(9)` | 9 | 0 | 유 |
| `WS-RATE` | `9V9(4)` | 1 | 4 | 무 |
| `WS-DAILY` | `9V9(8)` | 1 | 8 | 무 |
| `WS-INT` | `S9(7)V99` | 7 | 2 | 유 |
| `WS-TAX` | `9(5)V9` | 5 | 1 | 무 |
| `WS-FEE` | `9(5)V99` | 5 | 2 | 무 |
| `WS-EXC-FEE` | `9(3)V99` | 3 | 2 | 무 |
| `WS-WD-CNT` | `9` | 1 | 0 | 무 (mod 10) |
| `AC-BAL` | `S9(9)V99` | 9 | 2 | 유 |
| `AC-LAST-INT` | `S9(7)V99` | 7 | 2 | 유 |
| `AC-YTD-INT` | `S9(5)V99` | 5 | 2 | 유 |

- **반올림(`ROUNDED`) 적용 지점**:
  1. `WS-AVG = round(WS-ACCUM / WS-DAYS)` → `HALF_UP`, 소수 0자리.
  2. `WS-INT = round(WS-ACCUM * WS-DAILY)` (양수/0 적수 경로) → `HALF_UP`, 소수 2자리.
- **절삭(`DOWN`) 적용 지점**:
  - 그 외 모든 연산(`WS-INT` 음수 적수 경로, `WS-DAILY`, `WS-TAX`).
- **명시적 `ON SIZE ERROR` 처리**:
  1. 입금(`D`): `AC-BAL + TX-AMT`의 절댓값이 `999999999.99` 초과 시 `AC-BAL` 미변경, `E6` 거절.
  2. 이자 누적: `AC-YTD-INT + WS-INT`의 절댓값이 `99999.99` 초과 시 `AC-YTD-INT` 미변경, `WS-FLAG = "*"`.

---

## 5. 실행 흐름 요약

```
1. 파일 오픈 -> PARMIN 읽기 (EOF면 RC=12 종료)
2. RATEIN 최대 12건 적재
3. WS-RUN-DAY, WS-YEAR-DAYS, WS-START-DATE, WS-START-DAY 계산
4. ACCTIN, TXNIN 첫 레코드 읽기
5. while (!acctEof):
   a. AC-NO <= WS-PREV-NO -> RC=16 종료
   b. 지점 변경 시(이전 지점이 LOW-VALUES 아닐 때) BRANCH 합계 출력
   c. WS-ACCUM, WS-WD-CNT, WS-INT, WS-TAX, WS-FEE, WS-EXC-FEE, WS-FLAG 초기화
      (WS-RATE는 초기화하지 않음!)
   d. WS-LAST-DAY = WS-START-DAY
   e. TX-NO < AC-NO 거래를 E1으로 거절
   f. TX-NO == AC-NO 거래를 처리 (E2/E4/E5 -> 적수누적 -> D/W/R/F/E3 -> E6)
   g. PRM-MM == 1이면 AC-YTD-INT = 0
   h. AC-STATUS != 'C' 이면:
      - 4000-INTEREST (적수마무리 -> 'H'면 스킵 -> 음수적수/양수적수 -> 4000-POST)
      - 5000-FEES (CK 유지수수료, SV 초과출금수수료)
   i. ACCTOUT 쓰기, RPTOUT 상세 행 쓰기 (RD-FEE = WS-FEE + WS-EXC-FEE)
   j. BR/GT 합계 누적, 다음 ACCTIN 읽기
6. 남은 TXNIN을 모두 E1으로 거절
7. 마지막 BRANCH 합계 출력
8. TOTAL 합계 출력
9. 파일 닫기, RC=0 종료
```
