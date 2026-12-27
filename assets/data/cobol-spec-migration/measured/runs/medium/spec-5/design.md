# INTPOST 설계 명세서

본 문서는 [requirements.md](file:///work/docs/requirements.md)를 충족하고 `original/INTPOST.cbl`(GnuCOBOL 3.2, `-std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic`)과 바이트 단위로 동일한 출력을 생성하기 위한 자료 구조, 고정소수점 연산 및 절삭/반올림, 오버플로우 처리, 레코드 포맷팅 설계를 정의한다.

---

## 1. 파일 및 레코드 바이트 레이아웃

모든 인덱스는 0-based `[start, end)` 바이트 구간(ISO-8859-1)이다.

### 1.1 `PARMIN` (20바이트, 입력)
| 오프셋 | 길이 | 필드명 | COBOL PIC | 설명 |
|---|---|---|---|---|
| `[0, 4)` | 4 | `PRM-YYYY` | `9(4)` | 실행 연도 |
| `[4, 6)` | 2 | `PRM-MM` | `99` | 실행 월 |
| `[6, 8)` | 2 | `PRM-DD` | `99` | 실행 일 |
| `[8, 9)` | 1 | `PRM-FEE-SW` | `X` | `'Y'`이면 당좌 최저잔액 수수료 부과 |
| `[9, 20)` | 11 | `FILLER` | `X(11)` | 미사용 |

### 1.2 `RATEIN` (20바이트, 입력)
| 오프셋 | 길이 | 필드명 | COBOL PIC | 설명 |
|---|---|---|---|---|
| `[0, 2)` | 2 | `RT-TYPE` | `XX` | 계좌 유형 (`SV`, `CK`, `TD` 등) |
| `[2, 11)` | 9 | `RT-MIN` | `9(9)` | 최소 월 평잔(정수, 소수점 없음) |
| `[11, 16)` | 5 | `RT-RATE` | `9V9(4)` | 연 이율(스케일 4, 예: `00150` → `0.0150`) |
| `[16, 20)` | 4 | `FILLER` | `X(4)` | 미사용 |

### 1.3 `ACCTIN` / `ACCTOUT` (80바이트, 입력/출력)
| 오프셋 | 길이 | 필드명 | COBOL PIC | 설명 |
|---|---|---|---|---|
| `[0, 8)` | 8 | `AC-NO` | `9(8)` | 계좌번호 |
| `[8, 10)` | 2 | `AC-TYPE` | `XX` | 계좌 유형 |
| `[10, 14)` | 4 | `AC-BRANCH` | `X(4)` | 지점 코드 |
| `[14, 16)` | 2 | `AC-OPEN-YY` | `99` | 개설 연도(2자리) |
| `[16, 18)` | 2 | `AC-OPEN-MM` | `99` | 개설 월 |
| `[18, 20)` | 2 | `AC-OPEN-DD` | `99` | 개설 일 |
| `[20, 31)` | 11 | `AC-BAL` | `S9(9)V99` | 잔액 (EBCDIC 오버펀치, 스케일 2) |
| `[31, 40)` | 9 | `AC-LAST-INT` | `S9(7)V99` | 최근 이자 (EBCDIC 오버펀치, 스케일 2) |
| `[40, 41)` | 1 | `AC-STATUS` | `X` | `'H'` 지급정지, `'C'` 해지, 기타 정상 |
| `[41, 48)` | 7 | `AC-YTD-INT` | `S9(5)V99` | 연 누적 이자 (EBCDIC 오버펀치, 스케일 2) |
| `[48, 68)` | 20 | `AC-NAME` | `X(20)` | 예금주명 (출력 시 원본 유지) |
| `[68, 80)` | 12 | `FILLER` | `X(12)` | 출력 시 원본 바이트 그대로 유지 |

### 1.4 `TXNIN` (40바이트, 입력)
| 오프셋 | 길이 | 필드명 | COBOL PIC | 설명 |
|---|---|---|---|---|
| `[0, 8)` | 8 | `TX-NO` | `9(8)` | 계좌번호 |
| `[8, 16)` | 8 | `TX-DATE` | `9(8)` | 거래일자 `YYYYMMDD` |
| `[16, 17)` | 1 | `TX-CODE` | `X` | `'D'`, `'W'`, `'R'`, `'F'` |
| `[17, 26)` | 9 | `TX-AMT` | `9(7)V99` | 거래금액 (스케일 2, 숫자 검증 대상) |
| `[26, 40)` | 14 | `TX-MEMO` | `X(14)` | 적요 |

### 1.5 `REJOUT` (50바이트, 출력)
| 오프셋 | 길이 | 필드명 | COBOL PIC | 설명 |
|---|---|---|---|---|
| `[0, 4)` | 4 | `RJ-SEQ` | `9(4)` | 리젝트 일련번호 (0-padded, 1부터 시작) |
| `[4, 6)` | 2 | `RJ-CODE` | `XX` | `E1` ~ `E6` |
| `[6, 46)` | 40 | `RJ-TXN` | `X(40)` | 원본 `TXNIN` 레코드 40바이트 그대로 |
| `[46, 50)` | 4 | `FILLER` | `X(4)` | 공백 4바이트 |

### 1.6 `RPTOUT` — 상세 레코드 `RPT-DETAIL` (90바이트, 출력)
> **주의**: COBOL 정의상 `RPT-DETAIL`의 총 길이는 91바이트(마지막 `FILLER X(20)`)이나, `RPT-REC`는 90바이트이므로 마지막 1바이트(인덱스 90)가 절삭된다.

| 오프셋 | 길이 | 필드명 | COBOL PIC | 편집 규칙 |
|---|---|---|---|---|
| `[0, 8)` | 8 | `RD-NO` | `9(8)` | 0-padded 8자리 |
| `[8, 9)` | 1 | 공백 | `X` | `' '` |
| `[9, 21)` | 12 | `RD-NAME` | `X(12)` | `AC-NAME`의 앞 12바이트 |
| `[21, 22)` | 1 | 공백 | `X` | `' '` |
| `[22, 35)` | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 정수 7자리(초과 시 상위 절삭), 소수 2자리, 음수 시 끝 `'-'`, 0/양수 시 끝 `' '` |
| `[35, 36)` | 1 | 공백 | `X` | `' '` |
| `[36, 47)` | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 정수 5자리(초과 시 상위 절삭), 소수 2자리, 음수 시 끝 `'CR'`, 0/양수 시 끝 `'  '` |
| `[47, 48)` | 1 | 공백 | `X` | `' '` |
| `[48, 55)` | 7 | `RD-TAX` | `Z,ZZ9.9 BLANK WHEN ZERO` | 값이 0이면 공백 7바이트; 아니면 정수 4자리(상위 절삭)·소수 1자리 |
| `[55, 56)` | 1 | 공백 | `X` | `' '` |
| `[56, 62)` | 6 | `RD-FEE` | `ZZ9.99 BLANK WHEN ZERO` | 합산 수수료(`WS-FEE + WS-EXC-FEE`). 값이 0이면 공백 6바이트; 아니면 정수 3자리(상위 절삭)·소수 2자리 |
| `[62, 63)` | 1 | 공백 | `X` | `' '` |
| `[63, 69)` | 6 | `RD-RATE` | `9.9(4)` | 항상 정수 1자리 + `'.'` + 소수 4자리 |
| `[69, 70)` | 1 | 공백 | `X` | `' '` |
| `[70, 71)` | 1 | `RD-FLAG` | `X` | `'*'` 또는 `' '` |
| `[71, 90)` | 19 | `FILLER` | `X(20)`의 앞 19바이트 | 공백 19바이트 |

### 1.7 `RPTOUT` — 합계 레코드 `RPT-TOTAL` (90바이트, 출력)
| 오프셋 | 길이 | 필드명 | COBOL PIC | 편집 규칙 |
|---|---|---|---|---|
| `[0, 8)` | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| `[8, 9)` | 1 | 공백 | `X` | `' '` |
| `[9, 13)` | 4 | `RL-BRANCH` | `X(4)` | 지점 코드 (또는 `TOTAL`일 때 공백 4바이트) |
| `[13, 14)` | 1 | 공백 | `X` | `' '` |
| `[14, 20)` | 6 | `RL-CNT` | `ZZ,ZZ9` | 정수 5자리, 0 억제 |
| `[20, 21)` | 1 | 공백 | `X` | `' '` |
| `[21, 39)` | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | **부동 `$`**: 첫 유효 숫자(0이면 `'0'`) 바로 왼쪽에 `'$'` 배치, 정수 11자리(상위 절삭), 소수 2자리, 음수 시 끝 `'-'`, 0/양수 시 끝 `' '` |
| `[39, 40)` | 1 | 공백 | `X` | `' '` |
| `[40, 56)` | 16 | `RL-INT` | `-,---,---,--9.99` | **부동 `'-'`**: 음수일 때만 첫 유효 숫자 바로 왼쪽에 `'-'` 배치, 0/양수일 때는 부호 없음(공백), 정수 10자리(9자리 값 기준, 부호 포함 폭 16바이트), 소수 2자리 |
| `[56, 90)` | 34 | `FILLER` | `X(34)` | 공백 34바이트 |

---

## 2. 내부 자료 구조 (정수/고정소수점 스케일 표현)

부동소수점(`double`)을 사용하면 오차가 발생하므로, 모든 금액·이율은 **`long` 스케일 정수** 또는 **`BigDecimal`**로 표현한다.

### 2.1 작업 변수 명세
| COBOL 변수 | PIC | Java 권장 타입 | 스케일 | 절삭/범위 규칙 |
|---|---|---|---|---|
| `AC-BAL` | `S9(9)V99` | `long` (단위: cent) | 2 | ±99,999,999,999 (`mod 10^11`) |
| `AC-LAST-INT` | `S9(7)V99` | `long` (단위: cent) | 2 | ±999,999,999 (`mod 10^9`) |
| `AC-YTD-INT` | `S9(5)V99` | `long` (단위: cent) | 2 | ±9,999,999 (`ON SIZE ERROR` 검사) |
| `TX-AMT` | `9(7)V99` | `long` (단위: cent) | 2 | 0 ~ 999,999,999 |
| `RT-MIN` | `9(9)` | `long` (단위: 원/달러) | 0 | 0 ~ 999,999,999 |
| `RT-RATE` / `WS-RATE` | `9V9(4)` | `long` (단위: 10^-4) | 4 | 0 ~ 99,999 (`mod 10^5`) |
| `WS-DAYS` | `9(3)` | `int` | 0 | `abs(x) % 1000` (부호 없음) |
| `WS-WD-CNT` | `9` | `int` | 0 | `abs(x) % 10` (부호 없음) |
| `WS-ACCUM` | `S9(12)V99` | `BigDecimal` 또는 `long` | 2 | `±(10^14 - 1)` (`mod 10^14`) |
| `WS-AVG` | `S9(9)` | `long` | 0 | `±(10^9 - 1)` (`mod 10^9`) |
| `WS-DAILY` | `9V9(8)` | `long` (단위: 10^-8) | 8 | `0 ~ 999,999,999` (`mod 10^9`) |
| `WS-INT` | `S9(7)V99` | `long` (단위: cent) | 2 | `±(10^9 - 1)` (`mod 10^9`) |
| `WS-TAX` | `9(5)V9` | `long` (단위: 10^-1) | 1 | `0 ~ 999,999` (`mod 10^6`) |
| `WS-FEE` | `9(5)V99` | `long` (단위: cent) | 2 | `0 ~ 9,999,999` (`mod 10^7`) |
| `WS-EXC-FEE` | `9(3)V99` | `long` (단위: cent) | 2 | `0 ~ 99,999` (`mod 10^5`) |
| `WS-REJ-SEQ` | `9(4)` | `int` | 0 | `0 ~ 9,999` (`mod 10^4`) |
| `BR-CNT` | `9(3)` | `int` | 0 | `0 ~ 999` (`mod 10^3`) |
| `BR-BAL` / `GT-BAL` | `S9(11)V99` | `long` (단위: cent) | 2 | `±(10^13 - 1)` (`mod 10^13`) |
| `BR-INT` / `GT-INT` | `S9(9)V99` | `long` (단위: cent) | 2 | `±(10^11 - 1)` (`mod 10^11`) |
| `GT-CNT` | `9(5)` | `int` | 0 | `0 ~ 99,999` (`mod 10^5`) |

> **중요**: `WS-RATE`는 프로그램 전역 상태로 단 한 번 `0`으로 초기화하고, 계좌 루프 내부에서 초기화하지 않는다.

---

## 3. 연산 순서 및 반올림 / 절삭 / 넘침 처리

### 3.1 넘침 절삭 보조 함수
- `truncSigned(val, totalDigits)`: `long limit = pow10(totalDigits); return val % limit;` (자바 `%`는 피제수 부호를 유지하므로 상위 자리가 정확히 탈락한다).
- `truncUnsigned(val, totalDigits)`: `return Math.abs(val) % pow10(totalDigits);`
- `fitsSigned(val, totalDigits)`: `return Math.abs(val) < pow10(totalDigits);` (단, `AC-BAL`의 경우 `|cents| < 10^11`, `AC-YTD-INT`의 경우 `|cents| < 10^7`).

### 3.2 날짜 변환 함수 `dayNumber(int yyyy, int mm, int dd)`
```text
CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334}
quot = yyyy / 4
rem  = yyyy % 4
dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd
if (rem == 0 && mm < 3) dayNo -= 1
return dayNo
```

### 3.3 정밀 계산 순서 (GnuCOBOL `-fno-arithmetic-osvs` 준수)
모든 중간 나눗셈·곱셈은 `BigDecimal`(나눗셈의 경우 절삭 대상 자리보다 충분히 큰 스케일, 예: `scale = 30`, `RoundingMode.DOWN`)을 사용하여 중간 반올림 오차가 발생하지 않도록 한다.

1. **거래 구간 적수 누적** (각 거래 R-041 통과 직후, `TX-CODE` 검사 전):
   - `wsDays = truncUnsigned(wsTxnDay - wsLastDay, 3)`
   - `wsAccum = truncSigned(wsAccum + acBal * wsDays, 14)` (cent 단위)
   - `wsLastDay = wsTxnDay`
2. **입금(`'D'`) 넘침 검사**:
   - `next = acBal + txAmt`
   - `fitsSigned(next, 11)`가 거짓이면 `acBal` 유지, 리젝트 코드 `"E6"`.
   - 참이면 `acBal = next`.
3. **출금(`'W'`), 취소(`'R'`), 수수료(`'F'`)**:
   - `'W'`: `acBal = truncSigned(acBal - txAmt, 11)`, `wsWdCnt = truncUnsigned(wsWdCnt + 1, 1)`
   - `'R'`: `acBal = truncSigned(acBal + txAmt, 11)`, `wsWdCnt = truncUnsigned(wsWdCnt - 1, 1)`
   - `'F'`: `acBal = truncSigned(acBal - txAmt, 11)`
4. **마지막 구간 적수 마감**:
   - `wsDays = truncUnsigned(wsRunDay - wsLastDay + 1, 3)`
   - `wsAccum = truncSigned(wsAccum + acBal * wsDays, 14)`
   - `acStatus == 'H'`이면 이자 계산 종료.
5. **오버드래프트 (`wsAccum < 0`)**:
   - `wsInt` = `BigDecimal(wsAccum, 2) * 0.18 / wsYearDays` → **`RoundingMode.DOWN`** 으로 스케일 2 절삭 → `truncSigned(..., 9)`.
   - 단계 10으로 직행 (`wsTax = 0`, `wsRate` 불변).
6. **월 평잔 (`wsAccum >= 0`)**:
   - `wsDays = wsRunDay - wsStartDay + 1`
   - `wsAvg` = `BigDecimal(wsAccum, 2) / wsDays` → **`RoundingMode.HALF_UP`** 으로 스케일 0 반올림 → `truncSigned(..., 9)`.
7. **금리 조회 + 장기 보유 우대금리**:
   - `for (int i = 0; i < rateCnt; i++)`: `rateType[i].equals(acType) && wsAvg >= rateMin[i]`이면 `wsRate = rateVal[i]`.
   - `openYear = (openYy < 50) ? (2000 + openYy) : (1900 + openYy)`
   - `wsAge = wsRunDay - dayNumber(openYear, openMm, openDd)`
   - `if (acType.equals("SV") && wsAge > 1095)`: `wsRate = truncUnsigned(wsRate + 15, 5)` (`0.0015` = 스케일 4 기준 `15`).
8. **일 이율 및 이자**:
   - `wsDaily` = `BigDecimal(wsRate, 4) / wsYearDays` → **`RoundingMode.DOWN`** 으로 스케일 8 절삭 → `truncUnsigned(..., 9)`.
   - `wsInt` = `BigDecimal(wsAccum, 2) * BigDecimal(wsDaily, 8)` → **`RoundingMode.HALF_UP`** 으로 스케일 2 반올림 → `truncSigned(..., 9)`.
9. **세금**:
   - `wsTax` = `BigDecimal(wsInt, 2) * 0.154` → **`RoundingMode.DOWN`** 으로 스케일 1 절삭 → `truncUnsigned(..., 6)`.
   - `if (wsTax < 10)` (즉 `< 1.0`) → `wsTax = 0`.
10. **이자·세금 반영**:
    - `wsTax`는 스케일 1이므로 cent 단위 환산 시 `wsTax * 10`.
    - `acBal = truncSigned(acBal + wsInt - wsTax * 10, 11)`
    - `acLastInt = wsInt` (이미 9자리 절삭됨)
    - `nextYtd = acYtdInt + wsInt`
    - `fitsSigned(nextYtd, 7)`이면 `acYtdInt = nextYtd`, 아니면 `acYtdInt` 유지 및 `wsFlag = '*'`.
11. **수수료**:
    - `if (acType.equals("CK") && feeSw == 'Y' && acBal < 100000L)`:
      - `wsFee = 750L` (`7.50`)
      - `if (acBal < wsFee)`: `wsFee = truncUnsigned(acBal, 7)` (음수 잔액 시 절댓값이 됨!)
      - `acBal = truncSigned(acBal - wsFee, 11)`
    - `if (acType.equals("SV") && wsWdCnt > 6)`:
      - `wsExcFee = truncUnsigned((wsWdCnt - 6L) * 250L, 5)` (`2.50` = `250`)
      - `acBal = truncSigned(acBal - wsExcFee, 11)`
12. **출력 직전 합산 수수료 및 누계**:
    - `wsFee = truncUnsigned(wsFee + wsExcFee, 7)` (보고서 `RD-FEE`용)
    - `brCnt = truncUnsigned(brCnt + 1, 3)`
    - `gtCnt = truncUnsigned(gtCnt + 1, 5)`
    - `brBal = truncSigned(brBal + acBal, 13)`
    - `gtBal = truncSigned(gtBal + acBal, 13)`
    - `brInt = truncSigned(brInt + wsInt, 11)`
    - `gtInt = truncSigned(gtInt + wsInt, 11)`

---

## 4. COBOL 숫자 편집(`PIC`) 포맷팅 알고리즘

모든 편집 필드는 오른쪽(소수점 이하)부터 왼쪽으로 숫자 문자를 채우며, 남는 상위 숫자는 무시(절삭)한다. 쉼표(`,`)는 유효 숫자가 있을 때만 출력하고, 선행 0 억제 구간(`Z`, `$`, `-`)에서는 공백으로 채운다.

- **`Z,ZZZ,ZZ9.99-`** (`RD-BAL`, 13바이트):
  - 절댓값의 하위 7자리 정수 + 2자리 소수를 `#,###,##0.00` 패턴으로 포맷 후 12바이트 폭 우측 정렬(앞 공백).
  - 13번째 바이트: `val < 0 ? '-' : ' '`.
- **`ZZ,ZZ9.99CR`** (`RD-INT`, 11바이트):
  - 절댓값의 하위 5자리 정수 + 2자리 소수를 `##,##0.00` 패턴으로 포맷 후 9바이트 폭 우측 정렬(앞 공백).
  - 10~11번째 바이트: `val < 0 ? "CR" : "  "`.
- **`Z,ZZ9.9 BLANK WHEN ZERO`** (`RD-TAX`, 7바이트):
  - `val == 0` → `"       "` (공백 7개).
  - 아니면 절댓값 하위 4자리 정수 + 1자리 소수를 `#,##0.0` 패턴으로 7바이트 우측 정렬.
- **`ZZ9.99 BLANK WHEN ZERO`** (`RD-FEE`, 6바이트):
  - `val == 0` → `"      "` (공백 6개).
  - 아니면 절댓값 하위 3자리 정수 + 2자리 소수를 `##0.00` 패턴으로 6바이트 우측 정렬.
- **`9.9(4)`** (`RD-RATE`, 6바이트):
  - `val % 100000`을 1자리 정수 + `'.'` + 4자리 소수(0-padded)로 출력.
- **`ZZ,ZZ9`** (`RL-CNT`, 6바이트):
  - `val % 100000`을 `##,##0` 패턴으로 6바이트 우측 정렬.
- **`$$,$$$,$$$,$$9.99-`** (`RL-BAL`, 18바이트):
  - `abs = Math.abs(val) % 10000000000000L` (11자리 정수 + 2자리 소수).
  - 기본 문자열 `"$" + format("#,###,###,##0.00", abs)`을 만든 뒤 17바이트 폭 우측 정렬(앞 공백).
  - 18번째 바이트: `val < 0 ? '-' : ' '`.
  - 예: `0` → `"           $0.00 "`, `32771.03` → `"      $32,771.03 "`(정확히 18바이트).
- **`-,---,---,--9.99`** (`RL-INT`, 16바이트):
  - `abs = Math.abs(val) % 100000000000L` (9자리 정수 + 2자리 소수 = `10^11` cents; 10자리째는 부호/공백).
  - `s = (val < 0 ? "-" : "") + format("#,###,###,##0.00", abs)`을 만든 뒤 16바이트 폭 우측 정렬(앞 공백).
  - 예: `86.69` → `"           86.69"`, `-86.69` → `"          -86.69"`.
- **EBCDIC 오버펀치 인코딩/디코딩**:
  - 디코딩: 마지막 바이트가 `{`~`I`이면 `0`~`9`(양수), `}`~`R`이면 `0`~`9`(음수), `'0'`~`'9'`이면 양수로 해석.
  - 인코딩: 절댓값의 `totalDigits`자리 0-padded 문자열을 만든 뒤 마지막 문자 `'0'`..`'9'`를 양수(0 포함)는 `{ABCDEFGHI`, 음수는 `}JKLMNOPQR`로 치환한다.

---

## 5. 메인 제어 흐름 요약

```text
1. args[0] 디렉터리의 7개 파일(PARMIN, RATEIN, ACCTIN, TXNIN, ACCTOUT, REJOUT, RPTOUT) 오픈
2. PARMIN 첫 20바이트 읽기 -> EOF면 파일 닫고 exit(12)
3. RATEIN EOF까지 읽기 -> 앞 12건만 금리 테이블에 적재
4. wsRunDay, wsYearDays(365/366), wsStartDate, wsStartDay 계산
5. ACCTIN 첫 레코드, TXNIN 첫 레코드 읽기
6. while (!acctEof):
     - acNo <= wsPrevNo 이면 파일 닫고 exit(16)
     - wsPrevNo = acNo
     - 지점 변경 시 (wsPrevBranch != "\0\0\0\0") BRANCH 합계 출력 후 BR_* 초기화
     - wsPrevBranch = acBranch
     - wsAccum=0, wsWdCnt=0, wsInt=0, wsTax=0, wsFee=0, wsExcFee=0, wsFlag=' ', wsLastDay=wsStartDay
       (※ wsRate는 초기화하지 않음)
     - while (!txnEof && txNo < acNo): E1 리젝트 + 다음 TXN
     - while (!txnEof && txNo == acNo): 3000-TXN 수행 + 다음 TXN
     - if (prmMm == 1) acYtdInt = 0
     - if (acStatus != 'C'):
         - 4000-INTEREST 수행 (acStatus == 'H'면 마지막 구간 적수 누적 후 즉시 반환)
         - 5000-FEES 수행
     - ACCTOUT 출력 (미변경 바이트 보존)
     - wsFee += wsExcFee 후 RPTOUT 상세 레코드 출력 (앞 90바이트)
     - BR_*, GT_* 누적
     - ACCTIN 다음 레코드 읽기
7. while (!txnEof): E1 리젝트 + 다음 TXN
8. BRANCH 합계 출력 (ACCTIN이 비어 있어도 출력)
9. TOTAL 합계 출력
10. 파일 닫고 exit(0)
```
