# INTPOST 상세 설계 명세서

본 문서는 `docs/requirements.md`의 규칙을 바이트 단위로 동일하게 구현하기 위한 자료 구조, 계산 순서, 반올림·절삭 규칙, 넘침(overflow) 처리, 보고서 편집 포맷을 정의합니다.

---

## 1. 숫자 표현 및 COBOL 연산 모델

### 1.1 고정 소수점(Fixed-Point) 자료형
모든 금액·이율·적수·누계는 `java.math.BigDecimal` 또는 `long`(스케일 정수)로 정밀하게 다룹니다. `double`/`float`는 부동소수점 오차가 발생하므로 사용하지 않습니다.

| 변수명 | COBOL 형식 | 부호 | 정수 자리 | 소수 자리 | 범위(크기) | 용도 |
|---|---|---|---|---|---|---|
| `AC-BAL` | `S9(9)V99` | 유 | 9 | 2 | ±999,999,999.99 | 계좌 잔액 |
| `AC-LAST-INT` | `S9(7)V99` | 유 | 7 | 2 | ±9,999,999.99 | 직전 결산 이자 |
| `AC-YTD-INT` | `S9(5)V99` | 유 | 5 | 2 | ±99,999.99 | 연누계 이자 |
| `TX-AMT` | `9(7)V99` | 무 | 7 | 2 | 0 ~ 9,999,999.99 | 거래 금액 |
| `RT-MIN` | `9(9)` | 무 | 9 | 0 | 0 ~ 999,999,999 | 이율 적용 최소 잔액 |
| `RT-RATE`, `WS-RATE` | `9V9(4)` | 무 | 1 | 4 | 0 ~ 9.9999 | 연이율 (초기 1회만 0) |
| `WS-DAILY` | `9V9(8)` | 무 | 1 | 8 | 0 ~ 9.99999999 | 일일 이율 |
| `WS-ACCUM` | `S9(12)V99` | 유 | 12 | 2 | ±999,999,999,999.99 | 월간 적수 |
| `WS-AVG` | `S9(9)` | 유 | 9 | 0 | ±999,999,999 | 평균 잔액 |
| `WS-INT` | `S9(7)V99` | 유 | 7 | 2 | ±9,999,999.99 | 당월 이자 |
| `WS-TAX` | `9(5)V9` | 무 | 5 | 1 | 0 ~ 99,999.9 | 당월 세금 |
| `WS-FEE` | `9(5)V99` | 무 | 5 | 2 | 0 ~ 99,999.99 | 저잔고 수수료 (출력 시 합산) |
| `WS-EXC-FEE` | `9(3)V99` | 무 | 3 | 2 | 0 ~ 999.99 | 초과 출금 수수료 |
| `WS-DAYS` | `9(3)` | 무 | 3 | 0 | 0 ~ 999 | 일수 차이 |
| `WS-WD-CNT` | `9` | 무 | 1 | 0 | 0 ~ 9 | 출금 횟수(순환) |
| `WS-AGE` | `S9(7)` | 유 | 7 | 0 | ±9,999,999 | 개설 후 경과 일수 |
| `WS-YEAR-DAYS` | `9(3)` | 무 | 3 | 0 | 365 또는 366 | 연도 일수 |
| `WS-REJ-SEQ` | `9(4)` | 무 | 4 | 0 | 0 ~ 9999 | 거부 일련번호 |
| `BR-CNT` | `9(3)` | 무 | 3 | 0 | 0 ~ 999 | 지점 계좌 수 |
| `GT-CNT` | `9(5)` | 무 | 5 | 0 | 0 ~ 99999 | 전체 계좌 수 |
| `BR-BAL`, `GT-BAL` | `S9(11)V99` | 유 | 11 | 2 | ±99,999,999,999.99 | 지점/전체 잔액 합 |
| `BR-INT`, `GT-INT` | `S9(9)V99` | 유 | 9 | 2 | ±9,999,999.99 | 지점/전체 이자 합 |

### 1.2 넘침(Overflow) 및 부호 저장 규칙
컴파일 옵션은 `-std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic`입니다.

1. **`ON SIZE ERROR`가 없는 대입/연산**:
   - 대상 필드의 총 자릿수를 `totalDigits = intDigits + scale`이라 할 때, 정수 스케일 값 `v`에 대해:
   - 부호 있는 필드(`S9...`): `limit = 10^totalDigits`. `sign = v < 0 ? -1 : 1`. `stored = sign * (abs(v) % limit)`.
   - 부호 없는 필드(`9...`): `limit = 10^totalDigits`. `stored = abs(v) % limit` (**음수가 대입되면 부호가 제거되어 절댓값이 저장됨**).
   - 예시:
     - `WS-WD-CNT` (`9`): `9 + 1 -> 0`, `0 - 1 -> 1`
     - `WS-DAYS` (`9(3)`): `-5 -> 5`
     - `WS-FEE` (`9(5)V99`): `AC-BAL = -10.00`일 때 `WS-FEE = 10.00`
2. **`ON SIZE ERROR`가 있는 연산** (본 프로그램에서 2곳):
   - 입금(`"D"`): `ADD TX-AMT TO AC-BAL` → `|newBal| >= 10^11` cents(즉 `> 999,999,999.99`)이면 `AC-BAL`을 변경하지 않고 `WS-REJ-CODE = "E6"`.
   - 연누계 이자(`4000-POST`): `ADD WS-INT TO AC-YTD-INT` → `|newYtd| >= 10^7` cents(즉 `> 99,999.99`)이면 `AC-YTD-INT`를 변경하지 않고 `WS-FLAG = "*"`.

### 1.3 EBCDIC Overpunch 변환표
- 인코딩(`int -> byte`, 마지막 자릿수 `d = 0..9`):
  - 양수/0: `"{ABCDEFGHI".charAt(d)`
  - 음수(`v < 0`): `"}JKLMNOPQR".charAt(d)`
- 디코딩(`byte -> (digit, isNeg)`):
  - `'0'..'9'` → `(b - '0', false)`
  - `'{'` → `(0, false)`, `'A'..'I'` → `(b - 'A' + 1, false)`
  - `'}'` → `(0, true)`, `'J'..'R'` → `(b - 'J' + 1, true)`

---

## 2. 반올림 및 절삭 규칙

| 연산 | 반올림 모드 | 정밀도(scale) | 비고 |
|---|---|---|---|
| `WS-AVG ROUNDED = WS-ACCUM / WS-DAYS` | `HALF_UP` (사사오입) | `0` | 0.5 → 1, -0.5 → -1 |
| `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (당좌대월) | `DOWN` (0 방향 절삭) | `2` | `ROUNDED` 없음 |
| `WS-DAILY = WS-RATE / WS-YEAR-DAYS` | `DOWN` (0 방향 절삭) | `8` | `ROUNDED` 없음 |
| `WS-INT ROUNDED = WS-ACCUM * WS-DAILY` | `HALF_UP` (사사오입) | `2` | 정확 곱셈 후 반올림 |
| `WS-TAX = WS-INT * 0.154` | `DOWN` (0 방향 절삭) | `1` | `ROUNDED` 없음; `< 1.0`이면 `0.0` |

> **중요**: 나눗셈이 포함된 식(`WS-ACCUM * 0.18 / WS-YEAR-DAYS`, `WS-ACCUM / WS-DAYS`, `WS-RATE / WS-YEAR-DAYS`)은 `BigDecimal.divide` 시 충분한 중간 정밀도(예: `MathContext.DECIMAL128` 또는 최소 소수 20자리)를 사용한 뒤 최종 `setScale(scale, mode)`를 적용해야 GnuCOBOL의 `-fno-arithmetic-osvs` 동작과 일치합니다. 단, `WS-ACCUM * 0.18 / WS-YEAR-DAYS`는 `(WS-ACCUM.multiply(0.18)).divide(yearDays, 2, RoundingMode.DOWN)`로 계산하면 항상 정확합니다(0 방향 절삭이므로 중간 반올림 오차 없음).

---

## 3. 자료 구조

### 3.1 이율표 (`RateEntry[12]`)
- `type`: `String` (2바이트)
- `min`: `long` (`RT-MIN`, 정수)
- `rate`: `BigDecimal` (`scale = 4`)
- `rateCnt`: `int` (최대 12)

### 3.2 계좌 레코드 (`Account`)
- `raw`: `byte[80]` (원본 바이트 배열 — `FILLER` 등 미변경 필드 보존용)
- `no`: `long` (`AC-NO`)
- `type`: `String` (2바이트)
- `branch`: `byte[4]` (4바이트 원본 비교 — `LOW-VALUES` `0x00000000`과의 비교 정확도 보장)
- `openYy`, `openMm`, `openDd`: `int`
- `bal`: `BigDecimal` (`scale = 2`, `S9(9)V99`)
- `lastInt`: `BigDecimal` (`scale = 2`, `S9(7)V99`)
- `status`: `byte` (`'H'`, `'C'`, 기타)
- `ytdInt`: `BigDecimal` (`scale = 2`, `S9(5)V99`)
- `name`: `byte[20]`

### 3.3 거래 레코드 (`Txn`)
- `raw`: `byte[40]` (`REJOUT` 출력 시 그대로 복사)
- `no`: `long` (`TX-NO`)
- `date`: `int` (`YYYYMMDD`)
- `code`: `byte` (`'D'`, `'W'`, `'R'`, `'F'`, 기타)
- `amtBytes`: `byte[9]` (숫자 여부 검사: 모든 바이트가 `0x30..0x39`)
- `amt`: `BigDecimal` (`scale = 2`, 유효할 때만 파싱)

### 3.4 전역 작업 변수 (초기화 시점 구분)
- **프로그램 시작 시 1회 초기화**:
  - `prevNo = 0`
  - `prevBranch = {0, 0, 0, 0}` (`LOW-VALUES`)
  - `rate = 0.0000` (**계좌마다 초기화하지 않음!**)
  - `rejSeq = 0`
  - `brCnt = 0`, `brBal = 0.00`, `brInt = 0.00`
  - `gtCnt = 0`, `gtBal = 0.00`, `gtInt = 0.00`
- **계좌 시작 시마다 초기화**:
  - `accum = 0.00`, `wdCnt = 0`, `interest = 0.00`, `tax = 0.0`, `fee = 0.00`, `excFee = 0.00`
  - `flag = ' '`
  - `lastDay = startDay`

---

## 4. 전체 처리 흐름 (Step-by-Step)

```
1. 1000-INIT
   - 입력 4파일, 출력 3파일 오픈
   - PARMIN 20바이트 읽기. EOF면 RETURN-CODE=12, 파일 닫고 종료.
   - RATEIN을 EOF까지 반복 읽기. rateCnt < 12일 때만 rateTable에 추가.
   - runDay = dayNumber(runY, runM, runD)
   - yearDays = (runY % 4 == 0) ? 366 : 365
   - startDate = runY * 10000 + runM * 100 + 1
   - startDay = dayNumber(runY, runM, 1)
   - 첫 ACCTIN, 첫 TXNIN 읽기 (EOF 플래그 관리)

2. 2000-ACCOUNT (ACCTIN이 EOF가 아닌 동안 반복)
   a. if (ac.no <= prevNo) -> RETURN-CODE=16, 파일 닫고 즉시 종료.
   b. prevNo = ac.no
   c. if (!Arrays.equals(ac.branch, prevBranch)):
        if (!Arrays.equals(prevBranch, LOW_VALUES)):
            6000-BRANCH-TOTAL (BRANCH 행 출력, brCnt/brBal/brInt 리셋)
        prevBranch = ac.branch
   d. 계좌별 작업 변수 초기화 (단, wsRate는 유지!)
   e. 고아 거래 처리: while (!txnEof && tx.no < ac.no): reject("E1"); readNextTxn()
   f. 당해 계좌 거래 처리: while (!txnEof && tx.no == ac.no): 3000-TXN; readNextTxn()
   g. if (runM == 1): ac.ytdInt = 0.00
   h. if (ac.status != 'C'):
        4000-INTEREST
        5000-FEES
   i. 2000-WRITE:
        - ac 필드를 raw[80]에 역직렬화하여 ACCTOUT에 80바이트 쓰기
        - wsFee = fitUnsigned(wsFee + wsExcFee, 7)
        - RPTOUT에 RPT-DETAIL 90바이트 쓰기
        - brCnt = fitUnsigned(brCnt + 1, 3), gtCnt = fitUnsigned(gtCnt + 1, 5)
        - brBal = fitSigned(brBal + ac.bal, 13), gtBal = fitSigned(gtBal + ac.bal, 13)
        - brInt = fitSigned(brInt + wsInt, 11), gtInt = fitSigned(gtInt + wsInt, 11)
        - readNextAcct()

3. 잔여 고아 거래 처리
   - while (!txnEof): reject("E1"); readNextTxn()

4. 마감 합계 출력
   - 6000-BRANCH-TOTAL (prevBranch가 LOW_VALUES여도 무조건 출력!)
   - RL-TEXT="TOTAL   ", RL-BRANCH="    ", gtCnt, gtBal, gtInt로 RPT-TOTAL 90바이트 쓰기

5. 파일 모두 닫고 RETURN-CODE=0으로 종료.
```

---

## 5. 세부 프로시저 순서

### 5.1 `3000-TXN`
1. `rejCode = ""`
2. `tx.amtBytes`가 전부 `'0'..'9'`가 아니면 `reject("E2")`, 반환.
3. `tx.date < startDate || tx.date > runDate`이면 `reject("E4")`, 반환.
4. `ac.status == 'C'`이면 `reject("E5")`, 반환.
5. `txnDay = dayNumber(tx.date)`
6. `wsDays = fitUnsigned(txnDay - lastDay, 3)`
7. `accum = fitSigned(accum + ac.bal * wsDays, 14)`
8. `lastDay = txnDay`
9. `tx.code` 분기:
   - `'D'`: `newBal = ac.bal + tx.amt`. `|newBal| >= 10^9`이면 `rejCode = "E6"`, 아니면 `ac.bal = newBal`.
   - `'W'`: `ac.bal = fitSigned(ac.bal - tx.amt, 11)`, `wdCnt = fitUnsigned(wdCnt + 1, 1)`.
   - `'R'`: `ac.bal = fitSigned(ac.bal + tx.amt, 11)`, `wdCnt = fitUnsigned(wdCnt - 1, 1)`.
   - `'F'`: `ac.bal = fitSigned(ac.bal - tx.amt, 11)`.
   - 그 외: `rejCode = "E3"`.
10. `if (!rejCode.isEmpty()) reject(rejCode)`.

### 5.2 `4000-INTEREST`
1. `wsDays = fitUnsigned(runDay - lastDay + 1, 3)`
2. `accum = fitSigned(accum + ac.bal * wsDays, 14)`
3. `if (ac.status == 'H') return`
4. `if (accum < 0)`:
   - `wsInt = fitSigned(trunc_2(accum * 0.18 / yearDays), 9)`
   - `4000-POST`로 이동
5. `else`:
   - `wsDays = fitUnsigned(runDay - startDay + 1, 3)`
   - `wsAvg = fitSigned(round_half_up_0(accum / wsDays), 9)`
   - `for i = 0 .. rateCnt - 1`: `if (rateTable[i].type == ac.type && wsAvg >= rateTable[i].min) wsRate = rateTable[i].rate`
   - `openY = (ac.openYy < 50) ? 2000 + ac.openYy : 1900 + ac.openYy`
   - `openDay = dayNumber(openY, ac.openMm, ac.openDd)`
   - `wsAge = runDay - openDay`
   - `if (ac.type == "SV" && wsAge > 1095) wsRate = fitUnsigned(wsRate + 0.0015, 5)`
   - `wsDaily = fitUnsigned(trunc_8(wsRate / yearDays), 9)`
   - `wsInt = fitSigned(round_half_up_2(accum * wsDaily), 9)`
   - `wsTax = fitUnsigned(trunc_1(wsInt * 0.154), 6)`
   - `if (wsTax < 1.0) wsTax = 0.0`
6. `4000-POST`:
   - `ac.bal = fitSigned(ac.bal + wsInt - wsTax, 11)`
   - `ac.lastInt = fitSigned(wsInt, 9)`
   - `newYtd = ac.ytdInt + wsInt`
   - `if (|newYtd| >= 10^5)` → `wsFlag = '*'`, 아니면 `ac.ytdInt = newYtd`.

### 5.3 `5000-FEES`
1. `if (ac.type == "CK" && feeSw == 'Y' && ac.bal < 1000.00)`:
   - `wsFee = 7.50`
   - `if (ac.bal < wsFee) wsFee = fitUnsigned(ac.bal, 7)` (음수 잔액이면 절댓값이 대입됨!)
   - `ac.bal = fitSigned(ac.bal - wsFee, 11)`
2. `if (ac.type == "SV" && wdCnt > 6)`:
   - `wsExcFee = fitUnsigned((wdCnt - 6) * 2.50, 5)`
   - `ac.bal = fitSigned(ac.bal - wsExcFee, 11)`

### 5.4 `7000-DAY-NUMBER`
```java
static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
static int dayNumber(int yyyy, int mm, int dd) {
    int q = yyyy / 4;
    int r = yyyy % 4;
    int d = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
    if (r == 0 && mm < 3) d -= 1;
    return d;
}
```

---

## 6. `RPTOUT` 정확한 바이트 포맷 (90바이트)

### 6.1 `RPT-DETAIL` (상세 행)
`WORKING-STORAGE` 정의는 91바이트이며, `RPT-REC`(90바이트)로 복사 시 **마지막 공백 1바이트가 절단**됩니다.

| 위치(0-based) | 길이 | 필드명 | COBOL PICTURE | 편집 규칙 |
|---|---|---|---|---|
| `0..7` | 8 | `RD-NO` | `9(8)` | 앞자리 0 채움 |
| `8` | 1 | `FILLER` | `X` | `' '` |
| `9..20` | 12 | `RD-NAME` | `X(12)` | `AC-NAME`의 앞 12바이트 그대로 |
| `21` | 1 | `FILLER` | `X` | `' '` |
| `22..34` | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 0은 `"        0.00 "`, 음수는 끝 `'-'`, 양수/0은 끝 `' '`. 상위 2자리 절단 가능(`AC-BAL` 9자리 vs 7자리) |
| `35` | 1 | `FILLER` | `X` | `' '` |
| `36..46` | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 0은 `"    0.00   "`, 음수는 끝 `"CR"`, 양수/0은 끝 `"  "`. 상위 2자리 절단 가능(`WS-INT` 7자리 vs 5자리) |
| `47` | 1 | `FILLER` | `X` | `' '` |
| `48..54` | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` | 0이면 공백 7개, 아니면 소수 1자리 편집. 상위 1자리 절단 가능 |
| `55` | 1 | `FILLER` | `X` | `' '` |
| `56..61` | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` | 0이면 공백 6개, 아니면 소수 2자리 편집. 상위 2자리 절단 가능 |
| `62` | 1 | `FILLER` | `X` | `' '` |
| `63..68` | 6 | `RD-RATE` | `9.9(4)` | 항상 `d.dddd` 형식 |
| `69` | 1 | `FILLER` | `X` | `' '` |
| `70` | 1 | `RD-FLAG` | `X` | `'*'` 또는 `' '` |
| `71..89` | 19 | `FILLER` | `X(20)` 절단 | 공백 19개 |

### 6.2 `RPT-TOTAL` (합계 행)
정확히 90바이트입니다.

| 위치(0-based) | 길이 | 필드명 | COBOL PICTURE | 편집 규칙 |
|---|---|---|---|---|
| `0..7` | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| `8` | 1 | `FILLER` | `X` | `' '` |
| `9..12` | 4 | `RL-BRANCH` | `X(4)` | `prevBranch` 4바이트 원본(`LOW-VALUES` 가능) 또는 `"    "`(`TOTAL`) |
| `13` | 1 | `FILLER` | `X` | `' '` |
| `14..19` | 6 | `RL-CNT` | `ZZ,ZZ9` | 우측 정렬, 천 단위 콤마, 0은 `"     0"` |
| `20` | 1 | `FILLER` | `X` | `' '` |
| `21..38` | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | 이동 `$`(첫 숫자 바로 앞), 음수면 끝 `'-'`, 양수/0이면 끝 `' '` |
| `39` | 1 | `FILLER` | `X` | `' '` |
| `40..55` | 16 | `RL-INT` | `-,---,---,--9.99` | 이동 `-`(음수일 때만 첫 숫자 바로 앞, 양수/0이면 공백) |
| `56..89` | 34 | `FILLER` | `X(34)` | 공백 34개 |
