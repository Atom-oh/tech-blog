# INTPOST 설계 명세서

본 문서는 `original/INTPOST.cbl`의 자료 구조, 계산 순서, 반올림·버림·넘침 처리, 그리고 출력 레코드 포맷을 구현 가능한 수준으로 상세히 기술합니다.

---

## 1. 파일 레코드 레이아웃 (고정 길이, ISO-8859-1)

### 1.1 `PARMIN` (20 bytes)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 8 | `PRM-RUN-DATE` | `9(8)` | 실행 기준일 (`YYYYMMDD`) |
| 0 | 4 | `PRM-YYYY` | `9(4)` | 연도 |
| 4 | 2 | `PRM-MM` | `99` | 월 |
| 6 | 2 | `PRM-DD` | `99` | 일 |
| 8 | 1 | `PRM-FEE-SW` | `X` | 수수료 부과 스위치 (`Y`일 때 부과) |
| 9 | 11 | `FILLER` | `X(11)` | 미사용 |

### 1.2 `RATEIN` (20 bytes)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 2 | `RT-TYPE` | `XX` | 계좌 종류 (`CK`, `SV` 등) |
| 2 | 9 | `RT-MIN` | `9(9)` | 최소 평균잔액 (정수) |
| 11 | 5 | `RT-RATE` | `9V9(4)` | 연이율 (소수 4자리, 소수점 문자 없음) |
| 16 | 4 | `FILLER` | `X(4)` | 미사용 |

### 1.3 `ACCTIN` / `ACCTOUT` (80 bytes)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 8 | `AC-NO` | `9(8)` | 계좌번호 |
| 8 | 2 | `AC-TYPE` | `XX` | 계좌 종류 |
| 10 | 4 | `AC-BRANCH` | `X(4)` | 지점 코드 |
| 14 | 6 | `AC-OPEN` | `99`×3 | 개설일 (`YYMMDD`) |
| 20 | 11 | `AC-BAL` | `S9(9)V99` | 잔액 (EBCDIC 부호) |
| 31 | 9 | `AC-LAST-INT` | `S9(7)V99` | 직전 이자 (EBCDIC 부호) |
| 40 | 1 | `AC-STATUS` | `X` | 상태 (`H`: 지급정지, `C`: 해지) |
| 41 | 7 | `AC-YTD-INT` | `S9(5)V99` | 연중 이자 누계 (EBCDIC 부호) |
| 48 | 20 | `AC-NAME` | `X(20)` | 예금주명 |
| 68 | 12 | `FILLER` | `X(12)` | 미사용 (원본 그대로 보존) |

### 1.4 `TXNIN` (40 bytes)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 8 | `TX-NO` | `9(8)` | 계좌번호 |
| 8 | 8 | `TX-DATE` | `9(8)` | 거래일 (`YYYYMMDD`) |
| 16 | 1 | `TX-CODE` | `X` | 거래 코드 (`D`, `W`, `R`, `F`) |
| 17 | 9 | `TX-AMT` | `9(7)V99` | 거래금액 (부호 없음, 숫자 검증 대상) |
| 26 | 14 | `TX-MEMO` | `X(14)` | 적요 |

### 1.5 `REJOUT` (50 bytes)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 4 | `RJ-SEQ` | `9(4)` | 거절 일련번호 (1부터 시작, 0 패딩) |
| 4 | 2 | `RJ-CODE` | `XX` | 오류 코드 (`E1`~`E6`) |
| 6 | 40 | `RJ-TXN` | `X(40)` | 원본 거래 레코드 40바이트 |
| 46 | 4 | `FILLER` | `X(4)` | 공백 4바이트 |

### 1.6 `RPTOUT` (90 bytes)

#### 상세 라인 (`RPT-DETAIL`)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 8 | `RD-NO` | `9(8)` | 계좌번호 (0 패딩) |
| 8 | 1 | - | `X` | 공백 |
| 9 | 12 | `RD-NAME` | `X(12)` | `AC-NAME`의 앞 12바이트 |
| 21 | 1 | - | `X` | 공백 |
| 22 | 13 | `RD-BAL` | `Z,ZZZ,ZZ9.99-` | 잔액 (음수면 끝에 `-`, 아니면 공백) |
| 35 | 1 | - | `X` | 공백 |
| 36 | 11 | `RD-INT` | `ZZ,ZZ9.99CR` | 이자 (음수면 끝에 `CR`, 아니면 공백 2칸) |
| 47 | 1 | - | `X` | 공백 |
| 48 | 7 | `RD-TAX` | `Z,ZZ9.9` | 세금 (0이면 공백 7칸) |
| 55 | 1 | - | `X` | 공백 |
| 56 | 6 | `RD-FEE` | `ZZ9.99` | `WS-FEE + WS-EXC-FEE` (0이면 공백 6칸) |
| 62 | 1 | - | `X` | 공백 |
| 63 | 6 | `RD-RATE` | `9.9(4)` | `WS-RATE` |
| 69 | 1 | - | `X` | 공백 |
| 70 | 1 | `RD-FLAG` | `X` | `'*'` 또는 공백 |
| 71 | 19 | `FILLER` | `X(19)` | 공백 (COBOL `X(20)` 정의이나 총합 90바이트에 맞춰 71..89가 공백) |

#### 합계 라인 (`RPT-TOTAL`)
| Offset | Length | Name | COBOL PIC | 설명 |
|---|---|---|---|---|
| 0 | 8 | `RL-TEXT` | `X(8)` | `"BRANCH  "` 또는 `"TOTAL   "` |
| 8 | 1 | - | `X` | 공백 |
| 9 | 4 | `RL-BRANCH` | `X(4)` | 지점코드 (`TOTAL`일 때는 공백 4칸) |
| 13 | 1 | - | `X` | 공백 |
| 14 | 6 | `RL-CNT` | `ZZ,ZZ9` | 건수 |
| 20 | 1 | - | `X` | 공백 |
| 21 | 18 | `RL-BAL` | `$$,$$$,$$$,$$9.99-` | 잔액 합계 (첫 유효숫자 또는 `0` 바로 왼쪽에 `$`, 음수면 끝에 `-`) |
| 39 | 1 | - | `X` | 공백 |
| 40 | 16 | `RL-INT` | `-,---,---,--9.99` | 이자 합계 (음수면 첫 유효숫자/`0` 왼쪽에 `-`, 쉼표는 필요할 때만) |
| 56 | 34 | `FILLER` | `X(34)` | 공백 |

---

## 2. 숫자 타입 및 정밀도 (BigDecimal 기준)

Java에서는 `BigDecimal`로 스케일과 정밀도를 엄격히 맞춘다.

| 변수명 | COBOL 정의 | 정수 자리 | 소수 자리 | 비고 |
|---|---|---|---|---|
| `AC-BAL` | `S9(9)V99` | 9 | 2 | 최대 ±999,999,999.99 |
| `AC-LAST-INT` | `S9(7)V99` | 7 | 2 | 최대 ±9,999,999.99 |
| `AC-YTD-INT` | `S9(5)V99` | 5 | 2 | 최대 ±99,999.99 |
| `TX-AMT` | `9(7)V99` | 7 | 2 | 부호 없음 |
| `WS-ACCUM` | `S9(12)V99` | 12 | 2 | 일수 적수 |
| `WS-AVG` | `S9(9)` | 9 | 0 | 평균 잔액 |
| `WS-RATE` | `9V9(4)` | 1 | 4 | **계좌 간 유지됨** |
| `WS-DAILY` | `9V9(8)` | 1 | 8 | 일일 이자율 |
| `WS-INT` | `S9(7)V99` | 7 | 2 | 산출 이자 |
| `WS-TAX` | `9(5)V9` | 5 | 1 | 세금 |
| `WS-FEE` | `9(5)V99` | 5 | 2 | 계좌유지 수수료 |
| `WS-EXC-FEE` | `9(3)V99` | 3 | 2 | 초과출금 수수료 |
| `WS-WD-CNT` | `9` | 1 | 0 | `0`~`9` 부호 없는 1자리 |
| `BR-CNT` / `GT-CNT` | `9(3)` / `9(5)` | 3 / 5 | 0 | 건수 |
| `BR-BAL` / `GT-BAL` | `S9(11)V99` | 11 | 2 | 잔액 합계 |
| `BR-INT` / `GT-INT` | `S9(9)V99` | 9 | 2 | 이자 합계 |

---

## 3. 반올림·버림·넘침 처리 규칙

1. **버림(`RoundingMode.DOWN`, 0 방향 절삭)**:
   - `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (소수 2자리)
   - `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (소수 8자리)
   - `WS-TAX = WS-INT * 0.154` (소수 1자리)
2. **반올림(`RoundingMode.HALF_UP`, 0에서 멀어지는 방향)**:
   - `WS-AVG = WS-ACCUM / WS-DAYS` (정수, 소수 0자리)
   - `WS-INT = WS-ACCUM * WS-DAILY` (소수 2자리)
3. **넘침(Overflow) 처리**:
   - **`ON SIZE ERROR`가 있는 연산**:
     - `ADD TX-AMT TO AC-BAL`: 결과의 절댓값이 `999,999,999.99`를 초과하면 `AC-BAL`을 변경하지 않고 `E6` 거절 기록.
     - `ADD WS-INT TO AC-YTD-INT`: 결과의 절댓값이 `99,999.99`를 초과하면 `AC-YTD-INT`를 변경하지 않고 `WS-FLAG = "*"`.
   - **`ON SIZE ERROR`가 없는 연산**:
     - COBOL 기본 동작에 따라 상위 자릿수가 절단(모듈로 `10^정수자릿수`)된다.
     - 특히 `WS-WD-CNT`(`PIC 9`)는 `9 + 1 -> 0`, `0 - 1 -> 1`(부호 없는 필드 절댓값)로 동작한다.
   - **부호 없는 필드에 음수 대입**:
     - `WS-FEE = AC-BAL`에서 `AC-BAL < 0`이면 `|AC-BAL|`이 `WS-FEE`에 저장된다.

---

## 4. 전체 처리 순서 요약

```text
1. 7개 파일 열기 (PARMIN, RATEIN, ACCTIN, TXNIN, ACCTOUT, REJOUT, RPTOUT)
2. PARMIN 읽기 (EOF면 RETURN-CODE=12, 파일 닫고 종료)
3. RATEIN 최대 12건 적재 (나머지는 EOF까지 소비)
4. 기준일(WS-RUN-DAY), 연일수(WS-YEAR-DAYS), 월초일(WS-START-DATE, WS-START-DAY) 계산
5. 첫 계좌, 첫 거래 읽기
6. ACCT-EOF가 될 때까지 반복:
   a. AC-NO <= WS-PREV-NO -> RETURN-CODE=16, 파일 닫고 종료
   b. WS-PREV-NO = AC-NO
   c. 지점 변경 시 (첫 계좌 제외) BRANCH 합계 출력 후 지점 합계 초기화
   d. WS-ACCUM, WS-WD-CNT, WS-INT, WS-TAX, WS-FEE, WS-EXC-FEE, WS-FLAG 초기화
      (주의: WS-RATE는 초기화하지 않음)
   e. WS-LAST-DAY = WS-START-DAY
   f. TX-NO < AC-NO인 거래 모두 E1 거절
   g. TX-NO == AC-NO인 거래 모두 검증/적수누적/잔액반영 (실패 시 E2/E3/E4/E5/E6 거절)
   h. PRM-MM == 1이면 AC-YTD-INT = 0
   i. AC-CLOSED('C')가 아니면:
      - 이자 계산 및 반영 (4000-INTEREST)
      - 수수료 부과 (5000-FEES)
   j. ACCTOUT 기록, WS-FEE += WS-EXC-FEE 후 RPTOUT 상세 라인 기록, 지점/전체 합계 누적
   k. 다음 계좌 읽기
7. 남은 거래 모두 E1 거절
8. 마지막 BRANCH 합계 출력 (계좌가 0건이어도 LOW-VALUES 지점명으로 출력)
9. TOTAL 합계 출력
10. 파일 닫고 RETURN-CODE=0으로 종료
```
