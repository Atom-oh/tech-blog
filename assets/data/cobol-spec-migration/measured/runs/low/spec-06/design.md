# INTPOST 설계 명세서 (Design)

본 문서는 `docs/requirements.md`를 정확히 구현하기 위한 자료 구조, 계산 순서, 반올림/버림 규칙, 넘침(Overflow) 처리 및 리포트 편집(Edit Mask) 규격을 정의합니다.

---

## 1. 자료 구조 및 정밀도 설계

Java 구현에서는 `double`/`float` 부동소수점 오차를 피하기 위해 모든 금액/이율/적수 계산에 `java.math.BigDecimal` 또는 고정 스케일 정수(`long`)를 사용한다. 원본 COBOL의 각 필드 크기와 소수 자릿수(스케일)는 다음과 같다.

### 1.1 작업 변수(Working-Storage)
| 변수명 | 원본 PIC | 타입/스케일 | 비고 |
|---|---|---|---|
| `RATE-CNT` | `99` | `int` (0..12) | 최대 12건 저장 |
| `RE-TYPE[12]` | `XX` | `String[12]` | 예금 종류 |
| `RE-MIN[12]` | `9(9)` | `long[12]` | 최소 평잔(정수) |
| `RE-RATE[12]` | `9V9(4)` | `BigDecimal[12]` (scale 4) | 연이율 |
| `CUM-DAY[12]` | `9(3)` | `int[12]` | `{0,31,59,90,120,151,181,212,243,273,304,334}` |
| `WS-PREV-NO` | `9(8)` | `long` | 초기값 `0` |
| `WS-PREV-BRANCH` | `X(4)` | `String` | 초기값 `"\0\0\0\0"` (LOW-VALUES) |
| `WS-YEAR-DAYS` | `9(3)` | `int` | `365` 또는 `366` |
| `WS-START-DATE` | `9(8)` | `String` | 실행월 1일 (`YYYYMM01`) |
| `WS-START-DAY`, `WS-RUN-DAY`, `WS-TXN-DAY`, `WS-LAST-DAY`, `WS-OPEN-DAY` | `9(7) COMP-3` | `int` | 일자 번호 |
| `WS-DAYS` | `9(3)` | `int` | 일수 차이 |
| `WS-AGE` | `S9(7) COMP-3` | `int` | 계좌 경과 일수 |
| `WS-WD-CNT` | `9` | `int` (0..9) | 1자리 부호 없는 숫자(순환/절댓값 주의) |
| `WS-RATE` | `9V9(4)` | `BigDecimal` (scale 4) | **초기값 `0`, 계좌 간 미초기화!** |
| `WS-DAILY` | `9V9(8)` | `BigDecimal` (scale 8) | 일할 이율 |
| `WS-ACCUM` | `S9(12)V99 COMP-3` | `BigDecimal` (scale 2) | 적수 |
| `WS-AVG` | `S9(9)` | `BigDecimal` (scale 0) | 평균 잔액 |
| `WS-INT` | `S9(7)V99` | `BigDecimal` (scale 2) | 이자 |
| `WS-TAX` | `9(5)V9` | `BigDecimal` (scale 1) | 세금 |
| `WS-FEE` | `9(5)V99` | `BigDecimal` (scale 2) | 유지 수수료 (부호 없음) |
| `WS-EXC-FEE` | `9(3)V99` | `BigDecimal` (scale 2) | 초과출금 수수료 (부호 없음) |
| `WS-REJ-SEQ` | `9(4)` | `int` | 거부 순번 |
| `WS-FLAG` | `X` | `char` | `' '` 또는 `'*'` |

### 1.2 합계 변수
| 변수명 | 원본 PIC | 타입/스케일 |
|---|---|---|
| `BR-CNT`, `GT-CNT` | `9(3)`, `9(5)` | `int` |
| `BR-BAL`, `GT-BAL` | `S9(11)V99` | `BigDecimal` (scale 2) |
| `BR-INT`, `GT-INT` | `S9(9)V99` | `BigDecimal` (scale 2) |

---

## 2. 처리 흐름 및 계산 순서

```
1. 파일 오픈 (PARMIN, RATEIN, ACCTIN, TXNIN, ACCTOUT, REJOUT, RPTOUT)
2. PARMIN 1건 읽기 -> EOF면 RETURN-CODE = 12, 닫기 후 종료
3. RATEIN EOF까지 읽기 -> 최대 12건 저장
4. WS-RUN-DAY, WS-YEAR-DAYS, WS-START-DATE, WS-START-DAY 계산
5. ACCTIN 1건, TXNIN 1건 선읽기(Priming read)
6. WHILE not ACCT_EOF:
   a. AC-NO <= WS-PREV-NO -> RETURN-CODE = 16, 닫기 후 즉시 종료
   b. WS-PREV-NO = AC-NO
   c. AC-BRANCH != WS-PREV-BRANCH:
        if WS-PREV-BRANCH != LOW-VALUES -> BRANCH 합계 출력 및 BR_* 초기화
        WS-PREV-BRANCH = AC-BRANCH
   d. WS-ACCUM=0, WS-WD-CNT=0, WS-INT=0, WS-TAX=0, WS-FEE=0, WS-EXC-FEE=0, WS-FLAG=' '
      WS-LAST-DAY = WS-START-DAY  (주의: WS-RATE는 초기화하지 않음)
   e. WHILE not TXN_EOF and TX-NO < AC-NO -> 거부(E1), 다음 거래 읽기
   f. WHILE not TXN_EOF and TX-NO == AC-NO -> 거래 처리, 다음 거래 읽기
   g. if PRM-MM == 1 -> AC-YTD-INT = 0
   h. if AC-STATUS != 'C':
        이자 계산(4000-INTEREST)
        수수료 계산(5000-FEES)
   i. ACCTOUT 쓰기
   j. WS-FEE = WS-FEE + WS-EXC-FEE
   k. RPTOUT 상세(RPT-DETAIL) 쓰기
   l. BR_*, GT_* 합계 누적
   m. 다음 계좌 읽기
7. WHILE not TXN_EOF -> 거부(E1), 다음 거래 읽기
8. BRANCH 합계 출력
9. TOTAL 합계 출력
10. 파일 닫기, RETURN-CODE = 0 종료
```

---

## 3. 반올림, 버림 및 넘침(Overflow) 처리

GnuCOBOL(`-std=ibm -fno-arithmetic-osvs`)의 `COMPUTE` 문은 `ROUNDED` 지정 여부에 따라 동작한다.

| 계산식 | 원본 지정 | Java `RoundingMode` | 결과 스케일 |
|---|---|---|---|
| `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (마이너스 적수) | 없음 (버림) | `RoundingMode.DOWN` | `2` (`S9(7)V99`) |
| `WS-AVG = WS-ACCUM / WS-DAYS` | `ROUNDED` | `RoundingMode.HALF_UP` | `0` (`S9(9)`) |
| `WS-DAILY = WS-RATE / WS-YEAR-DAYS` | 없음 (버림) | `RoundingMode.DOWN` | `8` (`9V9(8)`) |
| `WS-INT = WS-ACCUM * WS-DAILY` | `ROUNDED` | `RoundingMode.HALF_UP` | `2` (`S9(7)V99`) |
| `WS-TAX = WS-INT * 0.154` | 없음 (버림) | `RoundingMode.DOWN` | `1` (`9(5)V9`) |
| `WS-EXC-FEE = (WS-WD-CNT - 6) * 2.50` | 없음 | 정확 계산 | `2` (`9(3)V99`) |

### 넘침(`ON SIZE ERROR`) 및 절단 규칙
1. **입금(`TX-CODE == "D"`)**:
   - `nextBal = AC-BAL.add(TX-AMT)`.
   - `nextBal.abs().compareTo(new BigDecimal("1000000000.00")) >= 0`이면 `AC-BAL`을 갱신하지 않고 `E6` 거부.
2. **연누계 이자(`AC-YTD-INT`)**:
   - `nextYtd = AC-YTD-INT.add(WS-INT)`.
   - `nextYtd.abs().compareTo(new BigDecimal("100000.00")) >= 0`이면 `AC-YTD-INT`를 갱신하지 않고 `WS-FLAG = '*'`.
3. **출금 횟수(`WS-WD-CNT`, `PIC 9`)**:
   - `W`: `WS-WD-CNT = (WS-WD-CNT + 1) % 10`.
   - `R`: `WS-WD-CNT = Math.abs(WS-WD-CNT - 1) % 10`.
4. **부호 없는 수수료(`WS-FEE`, `PIC 9(5)V99`)**:
   - `AC-BAL < WS-FEE`일 때 `WS-FEE = AC-BAL.abs().setScale(2, RoundingMode.DOWN)`.

---

## 4. EBCDIC Overpunch 입출력 인코딩

- **디코딩**: 마지막 바이트가:
  - `'{'` -> `'0'`, 양수 / `'A'..'I'` -> `'1'..'9'`, 양수
  - `'}'` -> `'0'`, 음수 / `'J'..'R'` -> `'1'..'9'`, 음수
  - 앞의 바이트들과 합쳐 정수로 해석한 뒤 소수점 스케일을 적용한다.
- **인코딩**: 절댓값을 지정 자릿수로 0-패딩한 뒤 마지막 문자 `d` (`0..9`)를 변환한다.
  - 값이 `>= 0`이면: `"{ABCDEFGHI".charAt(d)`
  - 값이 `< 0`이면: `"}JKLMNOPQR".charAt(d)`

---

## 5. `RPTOUT` (90바이트) 편집 마스크 규격

### 5.1 상세 레코드 (`RPT-DETAIL`)
| 오프셋(0-based) | 길이 | 필드 | PIC 마스크 | 설명 |
|---|---|---|---|---|
| 0 | 8 | `RD-NO` | `9(8)` | 0-패딩 계좌번호 |
| 8 | 1 | `FILLER` | `X` | 공백 |
| 9 | 12 | `RD-NAME` | `X(12)` | `AC-NAME`의 앞 12바이트 |
| 21 | 1 | `FILLER` | `X` | 공백 |
| 22 | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 공백 억제, 천단위 콤마, 음수면 끝에 `-`, 0 이상이면 공백 |
| 35 | 1 | `FILLER` | `X` | 공백 |
| 36 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 공백 억제, 천단위 콤마, 음수면 끝에 `CR`, 0 이상이면 공백 2칸 |
| 47 | 1 | `FILLER` | `X` | 공백 |
| 48 | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` | 0이면 전체 7칸 공백 |
| 55 | 1 | `FILLER` | `X` | 공백 |
| 56 | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` | 0이면 전체 6칸 공백 |
| 62 | 1 | `FILLER` | `X` | 공백 |
| 63 | 6 | `RD-RATE` | `9.9(4)` | 소수 4자리 고정 |
| 69 | 1 | `FILLER` | `X` | 공백 |
| 70 | 1 | `RD-FLAG` | `X` | `' '` 또는 `'*'` |
| 71 | 19 | `FILLER` | `X(20)` | 공백 패딩 (총 90바이트) |

> 참고: 원본의 `RPT-DETAIL` 정의 길이 합은 91바이트이나, `FD RPT-FILE RECORD CONTAINS 90 CHARACTERS`이므로 90바이트까지 기록된다.

### 5.2 합계 레코드 (`RPT-TOTAL`)
| 오프셋(0-based) | 길이 | 필드 | PIC 마스크 | 설명 |
|---|---|---|---|---|
| 0 | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| 8 | 1 | `FILLER` | `X` | 공백 |
| 9 | 4 | `RL-BRANCH` | `X(4)` | 지점 코드 또는 공백 4칸 |
| 13 | 1 | `FILLER` | `X` | 공백 |
| 14 | 6 | `RL-CNT` | `ZZ,ZZ9` | 공백 억제, 천단위 콤마 |
| 20 | 1 | `FILLER` | `X` | 공백 |
| 21 | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | 선행 `$` 플로팅, 천단위 콤마, 음수면 끝에 `-` |
| 39 | 1 | `FILLER` | `X` | 공백 |
| 40 | 16 | `RL-INT` | `-,---,---,--9.99` | 음수면 선행 `-` 플로팅, 천단위 콤마 |
| 56 | 34 | `FILLER` | `X(34)` | 공백 34칸 (총 90바이트) |
