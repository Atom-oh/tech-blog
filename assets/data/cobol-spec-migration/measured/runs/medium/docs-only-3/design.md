# INTPOST 설계 명세서

본 문서는 [requirements.md](file:///work/docs/requirements.md)의 업무 규칙을 바이트 단위로 동일하게 구현하기 위한 파일 레이아웃, 부호 인코딩, 보고서 편집 규칙, 자료 구조, 계산 순서, 반올림 및 넘침(overflow) 처리 방식을 정의합니다.

---

## 1. 파일 레코드 레이아웃

모든 위치는 1부터 시작하는 바이트 기준(`ISO-8859-1`, 줄바꿈 없음)입니다.

### 1.1 `PARMIN` (입력, 20바이트)

| 위치 | 길이 | 필드명 | COBOL 형식 | 설명 |
|---:|---:|---|---|---|
| 1..8 | 8 | `PRM-RUN-DATE` | `9(8)` | 실행일 (`YYYY`: 1..4, `MM`: 5..6, `DD`: 7..8) |
| 9 | 1 | `PRM-FEE-SW` | `X` | 저잔액 수수료 부과 스위치 (`"Y"`일 때 부과) |
| 10..20 | 11 | `FILLER` | `X(11)` | 미사용 |

### 1.2 `RATEIN` (입력, 20바이트)

| 위치 | 길이 | 필드명 | COBOL 형식 | 설명 |
|---:|---:|---|---|---|
| 1..2 | 2 | `RT-TYPE` | `XX` | 계좌 유형 (`"SV"`, `"CK"`, `"TD"` 등) |
| 3..11 | 9 | `RT-MIN` | `9(9)` | 최소 평잔 (정수) |
| 12..16 | 5 | `RT-RATE` | `9V9(4)` | 연이율 (소수 4자리, 예: `00340` → `0.0340`) |
| 17..20 | 4 | `FILLER` | `X(4)` | 미사용 |

### 1.3 `ACCTIN` / `ACCTOUT` (입출력, 80바이트)

| 위치 | 길이 | 필드명 | COBOL 형식 | 설명 |
|---:|---:|---|---|---|
| 1..8 | 8 | `AC-NO` | `9(8)` | 계좌번호 |
| 9..10 | 2 | `AC-TYPE` | `XX` | 계좌 유형 |
| 11..14 | 4 | `AC-BRANCH` | `X(4)` | 지점 코드 |
| 15..20 | 6 | `AC-OPEN` | `99`, `99`, `99` | 개설일 (`YY`: 15..16, `MM`: 17..18, `DD`: 19..20) |
| 21..31 | 11 | `AC-BAL` | `S9(9)V99` | 잔액 (EBCDIC overpunch, 31번 바이트) |
| 32..40 | 9 | `AC-LAST-INT` | `S9(7)V99` | 최종 이자 (EBCDIC overpunch, 40번 바이트) |
| 41 | 1 | `AC-STATUS` | `X` | 상태 (`"H"`: 지급정지, `"C"`: 해지, 그 외 정상) |
| 42..48 | 7 | `AC-YTD-INT` | `S9(5)V99` | 연누적 이자 (EBCDIC overpunch, 48번 바이트) |
| 49..68 | 20 | `AC-NAME` | `X(20)` | 예금주명 |
| 69..80 | 12 | `FILLER` | `X(12)` | 미사용 (원본 바이트 그대로 보존) |

`ACCTOUT`은 입력 80바이트 버퍼를 복사한 뒤 `AC-BAL`(21..31), `AC-LAST-INT`(32..40), `AC-YTD-INT`(42..48) 영역만 덮어써서 기록합니다.

### 1.4 `TXNIN` (입력, 40바이트)

| 위치 | 길이 | 필드명 | COBOL 형식 | 설명 |
|---:|---:|---|---|---|
| 1..8 | 8 | `TX-NO` | `9(8)` | 계좌번호 |
| 9..16 | 8 | `TX-DATE` | `9(8)` | 거래일 (`YYYYMMDD`) |
| 17 | 1 | `TX-CODE` | `X` | 거래 코드 (`"D"`, `"W"`, `"R"`, `"F"`) |
| 18..26 | 9 | `TX-AMT` | `9(7)V99` | 거래 금액 (숫자 검증 대상) |
| 27..40 | 14 | `TX-MEMO` | `X(14)` | 적요 |

### 1.5 `REJOUT` (출력, 50바이트)

| 위치 | 길이 | 필드명 | COBOL 형식 | 설명 |
|---:|---:|---|---|---|
| 1..4 | 4 | `RJ-SEQ` | `9(4)` | 거절 일련번호 (`0` 채움, 10000으로 나눈 나머지) |
| 5..6 | 2 | `RJ-CODE` | `XX` | 거절 코드 (`E1`~`E6`) |
| 7..46 | 40 | `RJ-TXN` | `X(40)` | 거절된 `TXNIN` 원본 40바이트 그대로 |
| 47..50 | 4 | `FILLER` | `X(4)` | 공백 4바이트 |

### 1.6 `RPTOUT` (출력, 90바이트)

#### 상세 레코드 (`RPT-DETAIL`)
원본 구조체 길이는 91바이트(마지막 `FILLER` 20바이트)이나 `RPT-REC PIC X(90)`에 옮길 때 90바이트로 잘려 마지막 공백은 19바이트입니다.

| 위치 | 길이 | 필드명 | COBOL 형식 | 편집 규칙 |
|---:|---:|---|---|---|
| 1..8 | 8 | `RD-NO` | `9(8)` | 앞 `0` 채움 8자리 |
| 9 | 1 | `FILLER` | `X` | `' '` |
| 10..21 | 12 | `RD-NAME` | `X(12)` | `AC-NAME`의 1..12바이트 |
| 22 | 1 | `FILLER` | `X` | `' '` |
| 23..35 | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 정수 최대 7자리(초과 시 상위 자리 버림), 콤마/선행0 억제, 양수/0 끝 `' '`, 음수 끝 `'-'` |
| 36 | 1 | `FILLER` | `X` | `' '` |
| 37..47 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 정수 최대 5자리(초과 시 상위 자리 버림), 콤마/선행0 억제, 양수/0 끝 `'  '`, 음수 끝 `'CR'` |
| 48 | 1 | `FILLER` | `X` | `' '` |
| 49..55 | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` | 값이 `0`이면 공백 7개. 아니면 정수 최대 4자리(초과 시 상위 버림), 소수 1자리 |
| 56 | 1 | `FILLER` | `X` | `' '` |
| 57..62 | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` | 값이 `0`이면 공백 6개. 아니면 정수 최대 3자리(초과 시 상위 버림), 소수 2자리 |
| 63 | 1 | `FILLER` | `X` | `' '` |
| 64..69 | 6 | `RD-RATE` | `9.9(4)` | 항상 정수 1자리 + `.` + 소수 4자리 (예: `0.0340`) |
| 70 | 1 | `FILLER` | `X` | `' '` |
| 71 | 1 | `RD-FLAG` | `X` | `'*'` 또는 `' '` |
| 72..90 | 19 | `FILLER` | `X(19)` | 공백 19바이트 |

#### 합계 레코드 (`RPT-TOTAL`)

| 위치 | 길이 | 필드명 | COBOL 형식 | 편집 규칙 |
|---:|---:|---|---|---|
| 1..8 | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| 9 | 1 | `FILLER` | `X` | `' '` |
| 10..13 | 4 | `RL-BRANCH` | `X(4)` | 지점 합계 시 `WS-PREV-BRANCH` 원본 4바이트, 전체 합계 시 공백 4개 |
| 14 | 1 | `FILLER` | `X` | `' '` |
| 15..20 | 6 | `RL-CNT` | `ZZ,ZZ9` | 콤마/선행0 억제, `0`일 때 `"     0"` |
| 21 | 1 | `FILLER` | `X` | `' '` |
| 22..39 | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | 부동 `$`(정수 11자리 미만이면 첫 숫자 직전 `$`, 11자리 모두 차면 `$` 생략), 양수/0 끝 `' '`, 음수 끝 `'-'` |
| 40 | 1 | `FILLER` | `X` | `' '` |
| 41..56 | 16 | `RL-INT` | `-,---,---,--9.99` | 부동 `-`(음수일 때 첫 숫자 직전 `'-'`, 양수/0이면 공백), 정수 9자리까지 항상 `'-'` 수용 가능 |
| 57..90 | 34 | `FILLER` | `X(34)` | 공백 34바이트 |

---

## 2. EBCDIC Overpunch 숫자 인코딩/디코딩

### 2.1 디코딩 (`PIC S9(n)V9(s)`)
- 앞 `length - 1` 바이트는 ASCII 숫자(`'0'`~`'9'`).
- 마지막 바이트 매핑:
  - `'0'`~`'9'`: 양수, 해당 자릿수
  - `'{'`: 양수 `0`, `'A'`~`'I'`: 양수 `1`~`9`
  - `'}'`: 음수 `0`, `'J'`~`'R'`: 음수 `1`~`9`
- 전체 값을 `BigDecimal` (scale `s`) 또는 정수의 스케일 값(`long` / `BigInteger`, scale `s`)으로 변환합니다.

### 2.2 인코딩 (`PIC S9(n)V9(s)`)
- 먼저 값에 **부호 있는 상위 자리 버림**을 적용합니다: `scale`이 `s`인 정수 표현에서 `abs(unscaled) % 10^(n+s)`.
- 값이 `0`이면 부호는 양수(`+`)로 봅니다.
- 앞 `n + s - 1`자리는 `0`으로 왼쪽 채움한 ASCII 숫자.
- 마지막 1자리(`d = 0..9`):
  - 양수/0: `"{ABCDEFGHI".charAt(d)`
  - 음수: `"}JKLMNOPQR".charAt(d)`

---

## 3. COBOL 숫자 편집(`PIC`) 포맷 규칙

모든 편집 필드는 먼저 **COBOL `MOVE` 시의 상위 자리 버림**을 적용합니다.

1. **기본 절차**:
   - 대상 `PIC`의 총 숫자 자리수(콤마, 소수점, 부호, `$`를 제외한 `Z`, `9`, 부동 `$`, 부동 `-`의 개수)를 `D`라 하고, 소수 자리수를 `S`라 합니다.
   - `abs(value)`를 소수 `S`자리 스케일로 맞춘 뒤 `10^D`로 나눈 나머지(상위 자리 버림)를 구해 `D`자리 문자열로 0 채움합니다.
   - 부호 판별: 값이 `0`보다 작고, 버림 후 절댓값이 `0`이 아니면 음수로 처리합니다. (버림 결과 `0`이면 양수/0과 동일하게 처리합니다.)
2. **`BLANK WHEN ZERO`**: 버림 후 값이 `0`이면 전체 필드 길이만큼 `' '`로 채웁니다.
3. **고정/억제 문자 처리**:
   - **`Z` (억제)**: 첫 번째 0이 아닌 숫자(또는 `9` 위치) 이전의 `Z`는 `' '`로 바꾸고, 그 사이에 있는 `,`도 `' '`로 바꿉니다.
   - **`$$,$$$,$$$,$$9.99-` (부동 `$`)**:
     - 정수 11자리 문자열에서 선행 `'0'` 위치를 공백으로 바꾸되, 10번째(`$$9`의 앞)까지의 `'0'`만 억제하며 11번째(`9`)는 항상 숫자입니다.
     - 첫 번째 표시되는 숫자 바로 앞의 억제된 위치(콤마 위치가 아닌 가장 오른쪽 억제 자리; 실제 구현에서는 패턴 스캔)에 `'$'`를 넣습니다.
     - 단, 11자리 정수가 모두 비제로(예: `12345678901`)이면 `'$'`가 들어갈 빈 자리가 없으므로 `'$'`를 출력하지 않습니다. (실제 `BR-BAL`/`GT-BAL` 패턴 `$$,$$$,$$$,$$9.99-`의 `$`+`9` 자리수는 `2+3+3+3 = 11`개입니다.)
     - 끝 문자: 음수이면 `'-'`, 아니면 `' '`.
   - **`-,---,---,--9.99` (부동 `-`)**:
     - 패턴의 `-`+`9` 자리수는 `1+3+3+3 = 10`개이고 `BR-INT`/`GT-INT`는 9자리이므로, 음수일 때 가장 왼쪽 표시 숫자 직전에 `'-'`가 항상 들어갑니다.
     - 양수/0이면 해당 앞자리는 모두 `' '`입니다.
   - **`Z,ZZZ,ZZ9.99-`**: 끝 문자 음수 `'-'`, 아니면 `' '`.
   - **`ZZ,ZZ9.99CR`**: 끝 2문자 음수 `'CR'`, 아니면 `'  '`.

---

## 4. 내부 자료 구조 및 정밀도

Java 구현 시 모든 금액·이율·적수 계산은 **`BigDecimal`** (부동소수점 `double`/`float` 금지)과 아래의 명시적 자리수 버림/반올림 헬퍼 함수를 사용합니다.

| 변수명 | COBOL 형식 | scale | 최대 절댓값 (넘침 시 동작) |
|---|---|---:|---|
| `rateTable` | `OCCURS 12` | - | 최대 12건 저장 |
| `wsRunDay`, `wsStartDay`, `wsTxnDay`, `wsLastDay`, `wsOpenDay` | `9(7) COMP-3` | 0 | `9,999,999` (mod `10^7`) |
| `wsYearDays` | `9(3)` | 0 | `365` 또는 `366` |
| `wsDays` | `9(3)` | 0 | `abs(val) % 1000` (부호 없음!) |
| `wsAge` | `S9(7) COMP-3` | 0 | `±9,999,999` |
| `wsWdCnt` | `9` | 0 | `abs(val) % 10` (부호 없음!) |
| `wsRate` | `9V9(4)` | 4 | `abs(val) % 10.0000` (**계좌 간 유지!**) |
| `wsDaily` | `9V9(8)` | 8 | `abs(val) % 10` (0 방향 버림) |
| `wsAccum` | `S9(12)V99 COMP-3` | 2 | `±999,999,999,999.99` (상위 버림) |
| `wsAvg` | `S9(9)` | 0 | `±999,999,999` (상위 버림) |
| `wsInt` | `S9(7)V99` | 2 | `±9,999,999.99` (상위 버림) |
| `wsTax` | `9(5)V9` | 1 | `99,999.9` (부호 없음, 상위 버림) |
| `wsFee` | `9(5)V99` | 2 | `99,999.99` (부호 없음, 상위 버림) |
| `wsExcFee` | `9(3)V99` | 2 | `999.99` (부호 없음, 상위 버림) |
| `acBal` | `S9(9)V99` | 2 | `±999,999,999.99` (입금만 `ON SIZE ERROR`) |
| `acLastInt` | `S9(7)V99` | 2 | `±9,999,999.99` |
| `acYtdInt` | `S9(5)V99` | 2 | `±99,999.99` (`ON SIZE ERROR` 시 `'*'`) |
| `brCnt` | `9(3)` | 0 | `val % 1000` |
| `gtCnt` | `9(5)` | 0 | `val % 100000` |
| `brBal`, `gtBal` | `S9(11)V99` | 2 | `±99,999,999,999.99` |
| `brInt`, `gtInt` | `S9(9)V99` | 2 | `±999,999,999.99` |
| `wsRejSeq` | `9(4)` | 0 | `val % 10000` |

### 반올림 및 버림 헬퍼 함수 정의
- **나눗셈 중간 정밀도**: GnuCOBOL의 `-fno-arithmetic-osvs`는 충분한 고정/가변 정밀도로 나눗셈을 수행한 뒤 대상 필드에 대입할 때 버림/반올림합니다. Java에서는 `divide(divisor, 20, RoundingMode.DOWN)`(또는 `MathContext.DECIMAL128`)을 사용한 뒤 최종 `setScale`을 적용합니다.
  - 단, `wsAvg = wsAccum / wsDays`: `RoundingMode.HALF_UP`으로 scale `0` (COBOL `ROUNDED` = 사사오입, `0.5 → 1`, `-0.5 → -1`).
  - `wsInt` (마이너스 적수): `wsAccum.multiply(new BigDecimal("0.18")).divide(yearDays, 2, RoundingMode.DOWN)` (버림, `ROUNDED` 없음).
  - `wsDaily`: `wsRate.divide(yearDays, 8, RoundingMode.DOWN)` (소수 8자리 버림).
  - `wsInt` (정상 적수): `wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP)` (소수 2자리 사사오입).
  - `wsTax`: `wsInt.multiply(new BigDecimal("0.154")).setScale(1, RoundingMode.DOWN)` (소수 1자리 버림).
- **버림(truncation) 헬퍼**:
  - `truncateSigned(val, intDigits, scale, mode)`: `val.setScale(scale, mode)` 후 unscaled 절댓값을 `10^(intDigits + scale)`로 나눈 나머지에 원래 부호를 복원합니다.
  - `truncateUnsigned(val, intDigits, scale, mode)`: `val.setScale(scale, mode)` 후 `abs(unscaled) % 10^(intDigits + scale)`을 양수로 반환합니다.
  - `fitsSigned(val, intDigits, scale)`: `val.setScale(scale, RoundingMode.DOWN).unscaledValue().abs().compareTo(10^(intDigits+scale)) < 0`.

---

## 5. 전체 처리 흐름 (의사코드)

```text
1. 출력 파일 3개 열기 (ACCTOUT, REJOUT, RPTOUT)
2. PARMIN 첫 레코드 읽기
   - EOF이면 모든 파일 닫고 exit(12)
3. RATEIN EOF까지 읽기: 최대 12건까지 rateTable에 추가
4. wsRunDay = dayNumber(prmYyyy, prmMm, prmDd)
   wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365
   wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1
   wsStartDay = dayNumber(prmYyyy, prmMm, 1)
5. wsPrevNo = 0, wsPrevBranch = {0,0,0,0}, wsRate = 0.0000, wsRejSeq = 0
   brCnt = 0, brBal = 0, brInt = 0, gtCnt = 0, gtBal = 0, gtInt = 0
6. ACCTIN 첫 레코드 읽기, TXNIN 첫 레코드 읽기

7. WHILE not acctEof:
   7.1 IF acNo <= wsPrevNo:
         모든 파일 닫고 exit(16)
       wsPrevNo = acNo
   7.2 IF acBranch != wsPrevBranch:
         IF wsPrevBranch != {0,0,0,0}:
           writeBranchTotal()
         wsPrevBranch = acBranch
   7.3 계좌 작업 변수 초기화 (wsRate 제외!):
       wsAccum = 0, wsWdCnt = 0, wsInt = 0, wsTax = 0, wsFee = 0, wsExcFee = 0
       wsFlag = ' ', wsLastDay = wsStartDay
   7.4 WHILE not txnEof AND txNo < acNo:
         rejectTxn("E1"); readNextTxn()
   7.5 WHILE not txnEof AND txNo == acNo:
         processTxn()
         readNextTxn()
   7.6 IF prmMm == 1:
         acYtdInt = 0
   7.7 IF acStatus != 'C':
         computeInterest()
         applyFees()
   7.8 writeAcctOut()
       wsFee = truncateUnsigned(wsFee + wsExcFee, 5, 2)
       writeRptDetail()
       brCnt = (brCnt + 1) % 1000; gtCnt = (gtCnt + 1) % 100000
       brBal = truncateSigned(brBal + acBal, 11, 2)
       gtBal = truncateSigned(gtBal + acBal, 11, 2)
       brInt = truncateSigned(brInt + wsInt, 9, 2)
       gtInt = truncateSigned(gtInt + wsInt, 9, 2)
       readNextAcct()

8. WHILE not txnEof:
     rejectTxn("E1"); readNextTxn()

9. writeBranchTotal()
10. writeGrandTotal()
11. 모든 파일 닫고 exit(0)
```

### `processTxn()`
```text
IF txAmtBytes not all in '0'..'9':
    rejectTxn("E2"); return
IF txDate < wsStartDate OR txDate > prmRunDate:
    rejectTxn("E4"); return
IF acStatus == 'C':
    rejectTxn("E5"); return

wsTxnDay = dayNumber(txDate)
wsDays = abs(wsTxnDay - wsLastDay) % 1000
wsAccum = truncateSigned(wsAccum + acBal * wsDays, 12, 2)
wsLastDay = wsTxnDay

SWITCH txCode:
  'D':
    sum = acBal + txAmt
    IF fitsSigned(sum, 9, 2): acBal = sum
    ELSE: rejectTxn("E6")
  'W':
    acBal = truncateSigned(acBal - txAmt, 9, 2)
    wsWdCnt = (wsWdCnt + 1) % 10
  'R':
    acBal = truncateSigned(acBal + txAmt, 9, 2)
    wsWdCnt = abs(wsWdCnt - 1) % 10
  'F':
    acBal = truncateSigned(acBal - txAmt, 9, 2)
  OTHER:
    rejectTxn("E3")
```

### `computeInterest()`
```text
wsDays = abs(wsRunDay - wsLastDay + 1) % 1000
wsAccum = truncateSigned(wsAccum + acBal * wsDays, 12, 2)
IF acStatus == 'H':
    return

IF wsAccum < 0:
    wsInt = truncateSigned(wsAccum * 0.18 / wsYearDays, 7, 2, DOWN)
ELSE:
    wsDays = abs(wsRunDay - wsStartDay + 1) % 1000
    wsAvg = truncateSigned(wsAccum / wsDays, 9, 0, HALF_UP)
    FOR i = 0 TO rateCount - 1:
        IF rateTable[i].type == acType AND wsAvg >= rateTable[i].min:
            wsRate = rateTable[i].rate
    openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy)
    wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd)
    wsAge = wsRunDay - wsOpenDay
    IF acType == "SV" AND wsAge > 1095:
        wsRate = truncateUnsigned(wsRate + 0.0015, 1, 4, DOWN)
    wsDaily = truncateUnsigned(wsRate / wsYearDays, 1, 8, DOWN)
    wsInt = truncateSigned(wsAccum * wsDaily, 7, 2, HALF_UP)
    wsTax = truncateUnsigned(wsInt * 0.154, 5, 1, DOWN)
    IF wsTax < 1.0:
        wsTax = 0.0

acBal = truncateSigned(acBal + wsInt - wsTax, 9, 2, DOWN)
acLastInt = truncateSigned(wsInt, 7, 2, DOWN)
ytdSum = acYtdInt + wsInt
IF fitsSigned(ytdSum, 5, 2):
    acYtdInt = ytdSum
ELSE:
    wsFlag = '*'
```

### `applyFees()`
```text
IF acType == "CK" AND prmFeeSw == 'Y' AND acBal < 1000.00:
    wsFee = 7.50
    IF acBal < wsFee:
        wsFee = truncateUnsigned(acBal, 5, 2, DOWN)  // 음수면 양수 절댓값!
    acBal = truncateSigned(acBal - wsFee, 9, 2, DOWN)

IF acType == "SV" AND wsWdCnt > 6:
    wsExcFee = truncateUnsigned((wsWdCnt - 6) * 2.50, 3, 2, DOWN)
    acBal = truncateSigned(acBal - wsExcFee, 9, 2, DOWN)
```

---

## 6. 반드시 재현해야 할 원본 특이사항 요약

| 번호 | 특이사항 | 근거 요구사항 |
|---:|---|---|
| 1 | `WS-RATE`가 계좌마다 초기화되지 않아 이전 계좌 값이 잔존함 | REQ-11 |
| 2 | 윤년 판정이 `year % 4 == 0`만 사용 (100/400 예외 무시) | REQ-07, REQ-08 |
| 3 | `WS-DAYS`가 부호 없어 거래일이 역순이어도 절댓값으로 적수 가산 | REQ-13 |
| 4 | `E6`, `E3` 거절 거래도 `WS-ACCUM`, `WS-LAST-DAY`가 이미 갱신됨 | REQ-13 |
| 5 | `WS-WD-CNT`가 부호 없는 1자리(`PIC 9`): `9+1→0`, `0-1→1` | REQ-13, REQ-25 |
| 6 | `PRM-MM == 1`의 `AC-YTD-INT` 초기화가 해지(`C`)/지급정지(`H`) 계좌에도 실행 | REQ-15 |
| 7 | 지급정지(`H`) 계좌는 이자는 건너뛰지만 수수료는 부과됨 | REQ-18 |
| 8 | 마이너스 적수 이자는 `ROUNDED` 없이 버림, 세금 없음, `WS-RATE` 미갱신 | REQ-19 |
| 9 | 이율표 검색은 처음이 아닌 **마지막** 일치 항목을 채택 | REQ-20 |
| 10 | `WS-DAILY` 소수 8자리 버림, `WS-TAX` 소수 1자리 버림(`< 1.0`이면 `0.0`) | REQ-22 |
| 11 | `CK` 저잔액 수수료에서 `AC-BAL < 0`이면 부호 없는 `WS-FEE`로 인해 적자가 2배가 됨 | REQ-24 |
| 12 | `SV` 초과 출금 수수료는 주석(5회 초과)과 달리 `WS-WD-CNT > 6`(7회부터) 부과 | REQ-25 |
| 13 | `ACCTIN`이 비어 있으면 `RL-BRANCH`가 NUL 4바이트인 `BRANCH` 소계 행을 출력 | REQ-10 |
| 14 | `AC-NO == 00000000`은 `0 <= 0`으로 종료 코드 `16` | REQ-09 |
| 15 | 보고서 편집 필드(`RD-BAL`, `RD-INT`, `RD-TAX`, `RD-FEE`)가 원본보다 작아 상위 자리 버림 | REQ-28 |
