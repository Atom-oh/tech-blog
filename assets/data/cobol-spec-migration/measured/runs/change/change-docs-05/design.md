# INTPOST 설계 명세서

이 문서는 `original/INTPOST.cbl`의 자료 구조, 데이터 폭(자릿수/부호), 계산 순서, 반올림/절단 및 넘침 처리, 보고서 포맷팅 규칙을 정의합니다.

---

## 1. 컴파일러 동작 특성

원본은 GnuCOBOL 3.2에서 다음 옵션으로 컴파일된다:
```
cobc -x -std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic
```

- `-fsign=ebcdic`: `USAGE DISPLAY` 부호 있는 숫자(`PIC S9...`)의 마지막 바이트에 EBCDIC 부호 오버펀치 사용.
  - 양수 0~9: `{`, `A`~`I`
  - 음수 0~9: `}`, `J`~`R`
- `-fbinary-truncate`: `COMP` 이진 필드는 `PIC` 자릿수에 맞춰 절단한다.
- `-std=ibm`: IBM COBOL 호환 편집/산술 규칙을 따른다.

---

## 2. 핵심 자료 구조 및 정밀도

Java 구현에서는 모든 고정소수점 연산에 `BigDecimal` 또는 스케일된 `long`을 사용하되, COBOL 필드에 대입될 때마다 아래 자릿수와 부호로 정확히 절단/반올림해야 한다.

| 필드 | COBOL PIC | 부호 | 정수 자릿수 | 소수 자릿수 | 비고 |
|---|---|---|---|---|---|
| `PRM-RUN-DATE` | `9(8)` | 무 | 8 | 0 | `YYYYMMDD` |
| `RT-MIN` / `RE-MIN` | `9(9)` | 무 | 9 | 0 | |
| `RT-RATE` / `RE-RATE` | `9V9(4)` | 무 | 1 | 4 | 최대 12개 배열 |
| `AC-NO` | `9(8)` | 무 | 8 | 0 | |
| `AC-BAL` | `S9(9)V99` | 유 | 9 | 2 | EBCDIC overpunch |
| `AC-LAST-INT` | `S9(7)V99` | 유 | 7 | 2 | EBCDIC overpunch |
| `AC-YTD-INT` | `S9(5)V99` | 유 | 5 | 2 | EBCDIC overpunch |
| `TX-AMT` | `9(7)V99` | 무 | 7 | 2 | |
| `WS-ACCUM` | `S9(12)V99` | 유 | 12 | 2 | `COMP-3` |
| `WS-AVG` | `S9(9)` | 유 | 9 | 0 | |
| `WS-RATE` | `9V9(4)` | 무 | 1 | 4 | 계좌 간 유지됨! |
| `WS-DAILY` | `9V9(8)` | 무 | 1 | 8 | |
| `WS-INT` | `S9(7)V99` | 유 | 7 | 2 | |
| `WS-TAX` | `9(5)V9` | 무 | 5 | 1 | |
| `WS-FEE` | `9(5)V99` | 무 | 5 | 2 | |
| `WS-EXC-FEE` | `9(3)V99` | 무 | 3 | 2 | |
| `WS-WD-CNT` | `99` | 무 | 2 | 0 | 2자리 랩어라운드 주의 |
| `WS-REJ-SEQ` | `9(4)` | 무 | 4 | 0 | 1부터 증가 |
| `BR-CNT` / `GT-CNT` | `9(3)` / `9(5)` | 무 | 3 / 5 | 0 | |
| `BR-BAL` / `GT-BAL` | `S9(11)V99` | 유 | 11 | 2 | |
| `BR-INT` / `GT-INT` | `S9(9)V99` | 유 | 9 | 2 | |

---

## 3. 계산 순서, 반올림 및 절단 규칙

COBOL 산술은 `ROUNDED` 키워드가 있으면 반올림(`RoundingMode.HALF_UP`), 없으면 절단(`RoundingMode.DOWN`, 즉 0 방향 절사)이다.

1. **일수 번호 (`7000-DAY-NUMBER`)**:
   - `quot = yyyy / 4` (정수 나눗셈)
   - `rem = yyyy % 4`
   - `dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd`
   - `if (rem == 0 && mm < 3) dayNo -= 1;`

2. **적수 누적 (거래 처리 중 & 잔여 기간)**:
   - `days = targetDay - lastDay` (잔여 기간은 `+ 1`)
   - `wsAccum = truncate(wsAccum + acBal * days, scale=2, maxIntDigits=12)`

3. **마이너스 적수 이자 (`wsAccum < 0`)**:
   - `wsInt = truncate(wsAccum * 0.18 / yearDays, scale=2, maxIntDigits=7)` — `ROUNDED` 없음!

4. **평균 잔액 (`wsAccum >= 0`)**:
   - `days = runDay - startDay + 1`
   - `wsAvg = roundHalfUp(wsAccum / days, scale=0, maxIntDigits=9)` — `ROUNDED` 있음.

5. **일 이율**:
   - `wsDaily = truncate(wsRate / yearDays, scale=8, maxIntDigits=1)` — `ROUNDED` 없음!

6. **이자**:
   - `wsInt = roundHalfUp(wsAccum * wsDaily, scale=2, maxIntDigits=7)` — `ROUNDED` 있음.

7. **세금**:
   - `wsTax = truncate(wsInt * 0.154, scale=1, maxIntDigits=5)` — `ROUNDED` 없음!
   - `if (wsTax < 1) wsTax = 0;`

8. **넘침(`ON SIZE ERROR`) 처리**:
   - `ADD TX-AMT TO AC-BAL ON SIZE ERROR MOVE "E6" TO WS-REJ-CODE`:
     - 결과가 `[-999999999.99, +999999999.99]`를 벗어나면 `AC-BAL`을 변경하지 않고 거부 코드 `E6` 기록.
   - `ADD WS-INT TO AC-YTD-INT ON SIZE ERROR MOVE "*" TO WS-FLAG`:
     - 결과가 `[-99999.99, +99999.99]`를 벗어나면 `AC-YTD-INT`를 변경하지 않고 `WS-FLAG = "*"` 설정.
   - 그 외 산술 연산은 `ON SIZE ERROR`가 없으므로 해당 필드의 정수 자릿수를 초과하는 상위 자릿수는 절단(modulo `10^intDigits`)된다.

---

## 4. 보고서(`RPTOUT`, 90바이트) 편집 레이아웃

### 4.1 상세 행 (`RPT-DETAIL`)

| 시작..끝 (1-based) | 길이 | 필드 | COBOL PIC | 편집 규칙 |
|---|---|---|---|---|
| `1..8` | 8 | `RD-NO` | `9(8)` | 0으로 왼쪽 패딩 |
| `9` | 1 | 공백 | `X` | `' '` |
| `10..21` | 12 | `RD-NAME` | `X(12)` | `AC-NAME` 앞 12바이트 |
| `22` | 1 | 공백 | `X` | `' '` |
| `23..34` | 12 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 천 단위 쉼표, 선행 0 억제, 양수/0은 끝 공백, 음수는 끝 `-` |
| `35` | 1 | 공백 | `X` | `' '` |
| `36..46` | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 천 단위 쉼표, 선행 0 억제, 양수/0은 끝 `"  "`, 음수는 끝 `"CR"` |
| `47` | 1 | 공백 | `X` | `' '` |
| `48..54` | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` | 0이면 공백 7칸, 아니면 천 단위 쉼표 및 선행 0 억제 |
| `55` | 1 | 공백 | `X` | `' '` |
| `56..61` | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` | 0이면 공백 6칸, 아니면 선행 0 억제 |
| `62` | 1 | 공백 | `X` | `' '` |
| `63..68` | 6 | `RD-RATE` | `9.9(4)` | 소수점 4자리 고정 |
| `69` | 1 | 공백 | `X` | `' '` |
| `70` | 1 | `RD-FLAG` | `X` | `' '` 또는 `'*'` |
| `71..90` | 20 | `FILLER` | `X(20)` | 공백 20칸 |

### 4.2 합계 행 (`RPT-TOTAL`)

| 시작..끝 (1-based) | 길이 | 필드 | COBOL PIC | 편집 규칙 |
|---|---|---|---|---|
| `1..8` | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| `9` | 1 | 공백 | `X` | `' '` |
| `10..13` | 4 | `RL-BRANCH` | `X(4)` | 지점코드 또는 `"    "` (TOTAL 행) |
| `14` | 1 | 공백 | `X` | `' '` |
| `15..20` | 6 | `RL-CNT` | `ZZ,ZZ9` | 천 단위 쉼표, 선행 0 억제 |
| `21` | 1 | 공백 | `X` | `' '` |
| `22..39` | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | 부동 `$` 기호, 천 단위 쉼표, 양수/0은 끝 공백, 음수는 끝 `-` |
| `40` | 1 | 공백 | `X` | `' '` |
| `41..56` | 16 | `RL-INT` | `-,---,---,--9.99` | 부동 `-` 기호(양수/0은 없음), 천 단위 쉼표 |
| `57..90` | 34 | `FILLER` | `X(34)` | 공백 34칸 |
