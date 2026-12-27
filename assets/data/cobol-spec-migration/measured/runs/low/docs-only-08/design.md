# INTPOST 설계 명세서

본 문서는 `docs/requirements.md`를 정확히 구현하기 위한 자료 구조, 레코드 레이아웃, 계산 순서, 반올림/절사 및 넘침 처리 규칙을 정의한다. Java 21 표준 라이브러리(`java.math.BigDecimal`, `java.nio.file.*`, `java.nio.charset.StandardCharsets.ISO_8859_1`)만으로 구현할 수 있도록 기술한다.

---

## 1. 파일 레코드 레이아웃 (1-based 오프셋)

모든 파일은 `ISO_8859_1` 고정 길이 바이트 배열로 읽고 쓴다.

### 1.1 `PARMIN` (20바이트)
| 오프셋 | 길이 | COBOL 정의 | 설명 |
|---|---|---|---|
| 1–8 | 8 | `PIC 9(8)` | `PRM-RUN-DATE` (`YYYY` 1–4, `MM` 5–6, `DD` 7–8) |
| 9 | 1 | `PIC X` | `PRM-FEE-SW` |
| 10–20 | 11 | `PIC X(11)` | FILLER |

### 1.2 `RATEIN` (20바이트)
| 오프셋 | 길이 | COBOL 정의 | 설명 |
|---|---|---|---|
| 1–2 | 2 | `PIC XX` | `RT-TYPE` (`SV`, `CK`, `TD` 등) |
| 3–11 | 9 | `PIC 9(9)` | `RT-MIN` (정수 최소 평균잔액) |
| 12–16 | 5 | `PIC 9V9(4)` | `RT-RATE` (소수점 없는 5자리, 스케일 4) |
| 17–20 | 4 | `PIC X(4)` | FILLER |

### 1.3 `ACCTIN` / `ACCTOUT` (80바이트)
| 오프셋 | 길이 | COBOL 정의 | 설명 |
|---|---|---|---|
| 1–8 | 8 | `PIC 9(8)` | `AC-NO` |
| 9–10 | 2 | `PIC XX` | `AC-TYPE` |
| 11–14 | 4 | `PIC X(4)` | `AC-BRANCH` |
| 15–20 | 6 | `PIC 9(6)` | `AC-OPEN` (`YY` 15–16, `MM` 17–18, `DD` 19–20) |
| 21–31 | 11 | `PIC S9(9)V99` | `AC-BAL` (EBCDIC 부호 오버펀치, 스케일 2) |
| 32–40 | 9 | `PIC S9(7)V99` | `AC-LAST-INT` (EBCDIC 부호 오버펀치, 스케일 2) |
| 41 | 1 | `PIC X` | `AC-STATUS` (`"H"` 지급정지, `"C"` 해지, 그 외 정상) |
| 42–48 | 7 | `PIC S9(5)V99` | `AC-YTD-INT` (EBCDIC 부호 오버펀치, 스케일 2) |
| 49–68 | 20 | `PIC X(20)` | `AC-NAME` |
| 69–80 | 12 | `PIC X(12)` | FILLER (원본 그대로 보존) |

### 1.4 `TXNIN` (40바이트)
| 오프셋 | 길이 | COBOL 정의 | 설명 |
|---|---|---|---|
| 1–8 | 8 | `PIC 9(8)` | `TX-NO` |
| 9–16 | 8 | `PIC 9(8)` | `TX-DATE` (`YYYYMMDD`) |
| 17 | 1 | `PIC X` | `TX-CODE` (`D`, `W`, `R`, `F` 등) |
| 18–26 | 9 | `PIC 9(7)V99` | `TX-AMT` (스케일 2) |
| 27–40 | 14 | `PIC X(14)` | `TX-MEMO` |

### 1.5 `REJOUT` (50바이트)
| 오프셋 | 길이 | COBOL 정의 | 설명 |
|---|---|---|---|
| 1–4 | 4 | `PIC 9(4)` | `RJ-SEQ` (0-채움) |
| 5–6 | 2 | `PIC XX` | `RJ-CODE` (`E1`~`E6`) |
| 7–46 | 40 | `PIC X(40)` | `RJ-TXN` (원본 거래 40바이트) |
| 47–50 | 4 | `PIC X(4)` | 공백 |

### 1.6 `RPTOUT` (90바이트)
**상세 행 (`RPT-DETAIL`)**:
| 오프셋 | 길이 | COBOL EDIT | 설명 |
|---|---|---|---|
| 1–8 | 8 | `9(8)` | `RD-NO` (0-채움) |
| 9 | 1 | 공백 | |
| 10–21 | 12 | `X(12)` | `RD-NAME` (`AC-NAME` 앞 12바이트) |
| 22 | 1 | 공백 | |
| 23–35 | 13 | `Z,ZZZ,ZZ9.99-` | `RD-BAL` (음수일 때만 끝 `-`, 양수/0은 끝 공백) |
| 36 | 1 | 공백 | |
| 37–47 | 11 | `ZZ,ZZ9.99CR` | `RD-INT` (음수일 때만 끝 `CR`, 양수/0은 끝 공백 2칸) |
| 48 | 1 | 공백 | |
| 49–55 | 7 | `Z,ZZ9.9 BLANK WHEN ZERO` | `RD-TAX` (0이면 공백 7칸) |
| 56 | 1 | 공백 | |
| 57–62 | 6 | `ZZ9.99 BLANK WHEN ZERO` | `RD-FEE` (0이면 공백 6칸) |
| 63 | 1 | 공백 | |
| 64–69 | 6 | `9.9(4)` | `RD-RATE` |
| 70 | 1 | 공백 | |
| 71 | 1 | `X` | `RD-FLAG` (`"*"` 또는 공백) |
| 72–90 | 19 | 공백 | `RPT-DETAIL` 정의는 91바이트이나 `RPT-REC`가 90바이트이므로 90바이트로 절단 |

**합계 행 (`RPT-TOTAL`)**:
| 오프셋 | 길이 | COBOL EDIT | 설명 |
|---|---|---|---|
| 1–8 | 8 | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| 9 | 1 | 공백 | |
| 10–13 | 4 | `X(4)` | `RL-BRANCH` (총계는 공백 4칸) |
| 14 | 1 | 공백 | |
| 15–20 | 6 | `ZZ,ZZ9` | `RL-CNT` |
| 21 | 1 | 공백 | |
| 22–39 | 18 | `$$,$$$,$$$,$$9.99-` | `RL-BAL` (유동 `$` 기호, 음수일 때만 끝 `-`) |
| 40 | 1 | 공백 | |
| 41–56 | 16 | `-,---,---,--9.99` | `RL-INT` (양수/0일 때 선두 공백, 음수일 때 선두 `-`) |
| 57–90 | 34 | 공백 | (`FILLER X(34)`) |

---

## 2. 자료 구조 및 정밀도

모든 금액·적수·이율은 부동소수점(`double`) 대신 `BigDecimal`(또는 스케일 고정 `long`)로 계산해야 반올림/절사가 정확히 일치한다.

| 변수명 | COBOL PIC | 정수/소수 자릿수 | 초기값 |
|---|---|---|---|
| `rateTable` | `OCCURS 12` | 최대 12행 (`type`, `min`, `rate`) | 빈 테이블 |
| `wsRate` | `9V9(4)` | 정수 1, 소수 4 | `0.0000` (계좌 간 유지) |
| `wsDaily` | `9V9(8)` | 정수 1, 소수 8 | - |
| `wsAccum` | `S9(12)V99` | 정수 12, 소수 2 | 계좌마다 `0.00` |
| `wsAvg` | `S9(9)` | 정수 9, 소수 0 | - |
| `wsInt` | `S9(7)V99` | 정수 7, 소수 2 | 계좌마다 `0.00` |
| `wsTax` | `9(5)V9` | 정수 5, 소수 1 | 계좌마다 `0.0` |
| `wsFee` | `9(5)V99` | 정수 5, 소수 2 | 계좌마다 `0.00` |
| `wsExcFee` | `9(3)V99` | 정수 3, 소수 2 | 계좌마다 `0.00` |
| `wsWdCnt` | `9` | 부호 없는 1자리 정수 | 계좌마다 `0` |
| `brCnt` / `gtCnt` | `9(3)` / `9(5)` | 정수 | `0` |
| `brBal` / `gtBal` | `S9(11)V99` | 정수 11, 소수 2 | `0.00` |
| `brInt` / `gtInt` | `S9(9)V99` | 정수 9, 소수 2 | `0.00` |

---

## 3. 일련번호 변환 알고리즘 (`7000-DAY-NUMBER`)

누적일수 테이블 `CUM_DAY` (1~12월):
`{0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334}`

```text
quot = yyyy / 4      (정수 나눗셈)
rem  = yyyy % 4
dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd
if rem == 0 and mm < 3:
    dayno = dayno - 1
```

---

## 4. 반올림, 절사, 넘침 처리

| 연산 | COBOL 문장 | Java `RoundingMode` 및 스케일 |
|---|---|---|
| 음수 적수 이자 | `COMPUTE WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` | `setScale(2, RoundingMode.DOWN)` (0 방향 절사) |
| 평균 잔액 | `COMPUTE WS-AVG ROUNDED = WS-ACCUM / WS-DAYS` | `divide(..., 0, RoundingMode.HALF_UP)` (COBOL `ROUNDED` = 0에서 멀어지는 반올림) |
| 일 이율 | `COMPUTE WS-DAILY = WS-RATE / WS-YEAR-DAYS` | `divide(..., 8, RoundingMode.DOWN)` |
| 정상 이자 | `COMPUTE WS-INT ROUNDED = WS-ACCUM * WS-DAILY` | `setScale(2, RoundingMode.HALF_UP)` |
| 세금 | `COMPUTE WS-TAX = WS-INT * 0.154` | `setScale(1, RoundingMode.DOWN)` |
| 입금(`D`) 넘침 | `ADD TX-AMT TO AC-BAL ON SIZE ERROR MOVE "E6"` | 결과가 `±999999999.99` 초과 시 `AC-BAL` 유지, `E6` 거절 |
| 연누적 이자 넘침 | `ADD WS-INT TO AC-YTD-INT ON SIZE ERROR MOVE "*"` | 결과가 `±99999.99` 초과 시 `AC-YTD-INT` 유지, `WS-FLAG = "*"` |
| 출금 횟수(`WS-WD-CNT`) | `PIC 9` 가감 | `ADD 1`: `(cnt + 1) % 10`, `SUBTRACT 1`: `Math.abs(cnt - 1) % 10` |
| EBCDIC 부호 저장 | `PIC S9...` | 마지막 자리 숫자를 `0..9`→`{,A..I`(양수/0), `},J..R`(음수)로 변환 |

---

## 5. 메인 처리 흐름 요약

1. `PARMIN` 읽기 (EOF면 종료 코드 `12`).
2. `RATEIN` 최대 12건 적재.
3. `WS-RUN-DAY`, `WS-YEAR-DAYS`, `WS-START-DATE`, `WS-START-DAY` 계산.
4. `ACCTIN`, `TXNIN` 첫 레코드 선읽기.
5. `ACCTIN` EOF까지 반복:
   - `AC-NO <= WS-PREV-NO`이면 종료 코드 `16`.
   - 지점 변경 시(`WS-PREV-BRANCH != LOW-VALUES`) `BRANCH` 소계 출력.
   - 계좌별 작업 변수 초기화(`WS-RATE` 제외).
   - `TX-NO < AC-NO` 고아 거래 `E1` 거절.
   - `TX-NO == AC-NO` 거래 검증(`E2`→`E4`→`E5`), 적수 누적, 코드별 처리(`D`/`W`/`R`/`F`/`E3`).
   - `PRM-MM == 1`이면 `AC-YTD-INT = 0`.
   - 해지 계좌(`C`)가 아니면 이자 계산(`4000-INTEREST`) 및 수수료 계산(`5000-FEES`).
   - `ACCTOUT`, `RPTOUT` 출력 및 지점/전체 합계 누적.
   - 다음 계좌 읽기.
6. 남은 거래(`TXNIN` EOF까지) 모두 `E1` 거절.
7. `BRANCH` 소계 출력.
8. `TOTAL` 총계 출력.
9. 파일 닫기 및 종료 코드 `0` 반환.
