# INTPOST 요구사항 명세 (`docs/requirements.md`)

본 문서는 `original/INTPOST.cbl`(월간 예금 이자 결산 배치 프로그램)의 모든 업무 규칙, 입출력 계약, 예외 처리, 경계 조건 및 원본 특유의 동작(버그·특이사항 포함)을 번호로 정리한 명세서입니다. 원본을 보지 않고 이 문서와 `docs/design.md`만으로 바이트 단위로 동일하게 동작하는 프로그램을 구현할 수 있어야 합니다.

---

## 1. 실행 및 파일 입출력 규칙

- **REQ-01 (실행 인자 및 경로)**: 프로그램은 명령행 인자 1개(작업 폴더 경로)를 받아 해당 폴더에서 입력 파일을 읽고 같은 폴더에 출력 파일을 쓴다.
  - 입력 파일: `PARMIN`, `RATEIN`, `ACCTIN`, `TXNIN`
  - 출력 파일: `ACCTOUT`, `REJOUT`, `RPTOUT`
- **REQ-02 (인코딩 및 레코드 형식)**: 모든 파일은 줄바꿈(LF/CRLF) 없는 고정 길이 레코드 파일이며, 문자 인코딩은 `ISO-8859-1`(1바이트=1문자)이다.
  - `PARMIN`: 20바이트
  - `RATEIN`: 20바이트
  - `ACCTIN`, `ACCTOUT`: 80바이트
  - `TXNIN`: 40바이트
  - `REJOUT`: 50바이트
  - `RPTOUT`: 90바이트
- **REQ-03 (부호 있는 숫자 표현)**: `PIC S9...` 필드는 EBCDIC 오버펀치(`-fsign=ebcdic`)를 사용한다. 마지막 바이트가 숫자+부호를 동시에 나타낸다.
  - 양수/0 (`+0` ~ `+9`): `{`, `A`, `B`, `C`, `D`, `E`, `F`, `G`, `H`, `I`
  - 음수 (`-0` ~ `-9`): `}`, `J`, `K`, `L`, `M`, `N`, `O`, `P`, `Q`, `R`
- **REQ-04 (종료 코드)**:
  - 정상 종료: `0`
  - `PARMIN`이 비어 있음(첫 읽기 EOF): `12`. 이 경우 모든 파일을 닫고 즉시 종료하며 출력 파일은 비어 있다.
  - 계좌번호 순서 오류(`AC-NO <= WS-PREV-NO`): `16`. 화면에 오류 메시지를 출력한 뒤 모든 파일을 닫고 즉시 종료한다(그때까지 기록된 출력은 유지된다).

---

## 2. 초기화 및 금리 테이블

- **REQ-05 (실행일 및 기간 시작일)**:
  - `PARMIN`에서 `PRM-RUN-DATE`(`YYYYMMDD`)와 `PRM-FEE-SW`(1바이트)를 읽는다.
  - 실행일의 일수 번호 `WS-RUN-DAY`를 계산한다.
  - `DW-REM`(연도 mod 4)이 `0`이면 `WS-YEAR-DAYS = 366`, 아니면 `365`.
  - 당월 시작일 `WS-START-DATE`는 실행일의 `DD`를 `01`로 바꾼 날짜(`YYYYMM01`)이며, 그 일수 번호 `WS-START-DAY`를 계산한다.
- **REQ-06 (윤년 계산 특이사항)**: 연도 윤년 판정은 `DW-YYYY mod 4 == 0`만 사용한다. 100년/400년 예외 규칙은 적용하지 않는다.
- **REQ-07 (금리 테이블 적재)**: `RATEIN`을 끝까지 읽되, 최대 **12건**까지만 테이블에 저장한다(`RATE-CNT < 12`). 13번째 레코드부터는 무시한다.

---

## 3. 계좌 처리 및 거래 매칭

- **REQ-08 (계좌 순차 검사)**: `ACCTIN`은 계좌번호(`AC-NO`) 오름차순(중복 불가)으로 정렬되어 있어야 한다. 이전 계좌번호(`WS-PREV-NO`, 초기값 `0`)에 대해 `AC-NO <= WS-PREV-NO`이면 `RETURN-CODE = 16`으로 즉시 종료한다.
- **REQ-09 (지점 소계 출력)**: `AC-BRANCH`가 이전 지점(`WS-PREV-BRANCH`, 초기값 `LOW-VALUES` 즉 `0x00` 4바이트)과 다르면:
  - 이전 지점이 `LOW-VALUES`가 아닐 때만 이전 지점의 소계 레코드(`BRANCH`)를 `RPTOUT`에 쓰고 지점 집계 변수를 `0`으로 초기화한다.
  - `WS-PREV-BRANCH`를 현재 `AC-BRANCH`로 갱신한다.
- **REQ-10 (계좌별 작업 변수 초기화 특이사항)**: 새 계좌 시작 시 `WS-ACCUM`, `WS-WD-CNT`, `WS-INT`, `WS-TAX`, `WS-FEE`, `WS-EXC-FEE`는 `0`으로, `WS-FLAG`는 공백(`' '`)으로, `WS-LAST-DAY`는 `WS-START-DAY`로 초기화한다.
  - **중요**: `WS-RATE`는 **초기화하지 않는다**. 따라서 현재 계좌가 금리 테이블에 매칭되지 않거나 폐쇄/당좌월할/마이너스 이자 경로를 타면 **이전 계좌의 `WS-RATE`(우대금리 가산분 포함)**를 그대로 유지한다.
- **REQ-11 (고아 거래 `E1`)**: 현재 계좌보다 계좌번호가 작은 거래(`TX-NO < AC-NO`)와 모든 계좌 처리 후 남은 거래(`TXN-EOF` 전까지)는 거부 코드 `E1`로 `REJOUT`에 기록한다.
- **REQ-12 (거래 매칭 및 검증 순서)**: `TX-NO == AC-NO`인 거래마다 아래 순서로 검사한다.
  1. `TX-AMT`가 숫자가 아니면(`NOT NUMERIC`) → 거부 `E2` (적수/잔액 미변경)
  2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE` → 거부 `E4` (적수/잔액 미변경)
  3. `AC-STATUS == "C"`(폐쇄 계좌) → 거부 `E5` (적수/잔액 미변경)
  4. 위 3가지를 통과하면 먼저 `WS-TXN-DAY`를 계산하고, `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`, `WS-ACCUM += AC-BAL * WS-DAYS`, `WS-LAST-DAY = WS-TXN-DAY`를 수행한다.
  5. 그 다음 `TX-CODE`에 따라 처리한다:
     - `"D"`(입금): `AC-BAL += TX-AMT`. 넘침(SIZE ERROR) 발생 시 `AC-BAL`을 변경하지 않고 거부 `E6`.
     - `"W"`(출금): `AC-BAL -= TX-AMT`, `WS-WD-CNT += 1`.
     - `"R"`(반환/취소): `AC-BAL += TX-AMT`, `WS-WD-CNT -= 1`.
     - `"F"`(수수료): `AC-BAL -= TX-AMT`.
     - 그 외: 거부 `E3`.
  - **경계 조건**: `E3`, `E6`으로 거부되는 경우에도 4단계에서 갱신된 `WS-ACCUM`과 `WS-LAST-DAY`는 되돌리지 않는다.
- **REQ-13 (출금 횟수 `WS-WD-CNT` 특이사항)**: `WS-WD-CNT`는 부호 없는 2자리(`PIC 99`)이다. `99 + 1`은 `0`으로 넘쳐 순환하며, `0 - 1`은 부호가 사라져 `1`이 된다.
- **REQ-14 (연초 누적 이자 초기화)**: 해당 계좌의 거래를 모두 처리한 뒤, `PRM-MM == 1`이면 `AC-YTD-INT = 0`으로 초기화한다. (폐쇄/보류 계좌 여부와 무관하게 수행)
- **REQ-15 (폐쇄 계좌 `AC-CLOSED`)**: `AC-STATUS == "C"`이면 이자 계산 및 수수료 부과를 건너뛰고 바로 `ACCTOUT`, `RPTOUT`, 지점/전체 합계 반영 단계로 이동한다. (단, REQ-12의 `E5` 거부와 REQ-14의 연초 초기화는 이미 수행됨)

---

## 4. 이자, 세금 및 수수료 계산

- **REQ-16 (잔여 일수 적수 반영)**: `4000-INTEREST` 시작 시 `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`, `WS-ACCUM += AC-BAL * WS-DAYS`를 수행한다.
- **REQ-17 (보류 계좌 `AC-HELD`)**: `AC-STATUS == "H"`이면 이자 계산, 세금 계산, 잔액/최근이자/누적이자 반영을 건너뛴다. 단, **수수료 계산(`5000-FEES`)은 수행한다**.
- **REQ-18 (마이너스 적수 이자)**: `WS-ACCUM < 0`이면:
  - `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (반올림 없이 `S9(7)V99`로 절사)
  - 금리 조회, 우대금리, 세금 계산을 건너뛰고 바로 이자 반영(`4000-POST`)으로 이동한다. (`WS-TAX`는 `0` 유지)
- **REQ-19 (평균 잔액 및 금리 조회)**: `WS-ACCUM >= 0`이면:
  - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
  - `WS-AVG = ROUND(WS-ACCUM / WS-DAYS)` (정수 반올림)
  - 금리 테이블을 1번부터 `RATE-CNT`번까지 순차 탐색하며, `RE-TYPE == AC-TYPE`이고 `WS-AVG >= RE-MIN`이면 `WS-RATE = RE-RATE`로 덮어쓴다. (조건을 만족하는 **마지막 항목**이 선택됨)
- **REQ-20 (장기 거래 우대금리)**:
  - 개설연도 2자리(`AC-OPEN-YY`)에 세기 윈도우 적용: `AC-OPEN-YY < 50`이면 `2000 + YY`, 아니면 `1900 + YY`.
  - 개설일 일수 번호 `WS-OPEN-DAY`를 계산하고 `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`.
  - `AC-TYPE == "SV"`이고 `WS-AGE > 1095`이면 `WS-RATE += 0.0015`.
- **REQ-21 (정상 이자 및 세금)**:
  - `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (`9V9(8)`로 절사)
  - `WS-INT = ROUND(WS-ACCUM * WS-DAILY)` (`S9(7)V99`로 반올림)
  - `WS-TAX = WS-INT * 0.154` (`9(5)V9`로 절사, 반올림 안 함)
  - `WS-TAX < 1`이면 `WS-TAX = 0`.
- **REQ-22 (이자 반영 및 `AC-YTD-INT` 넘침)**:
  - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
  - `AC-LAST-INT = WS-INT`
  - `AC-YTD-INT += WS-INT`. 넘침(SIZE ERROR) 발생 시 `AC-YTD-INT`는 변경하지 않고 `WS-FLAG = "*"`로 설정한다.
- **REQ-23 (계좌 유지 수수료)**:
  - `AC-TYPE == "CK"`이고 `PRM-FEE-SW == "Y"`이고 `AC-BAL < 1000`이면 `WS-FEE = 7.50`.
  - `AC-BAL < WS-FEE`이면 `WS-FEE = |AC-BAL|` (`WS-FEE`가 부호 없는 `PIC 9(5)V99`이므로 절댓값 취함).
  - `AC-BAL -= WS-FEE`.
- **REQ-24 (초과 출금 수수료)**:
  - 주석에는 "월 5회 초과"로 적혀 있으나 실제 코드는 `WS-WD-CNT > 8`이다.
  - `AC-TYPE == "SV"`이고 `WS-WD-CNT > 8`이면 `WS-EXC-FEE = (WS-WD-CNT - 8) * 3.00`, `AC-BAL -= WS-EXC-FEE`.

---

## 5. 출력 및 합계 규칙

- **REQ-25 (계좌 마스터 출력)**: 처리 후 `ACCT-REC`(80바이트)를 `ACCTOUT`에 그대로 기록한다.
- **REQ-26 (보고서 상세 행)**: `WS-FEE += WS-EXC-FEE`를 수행한 뒤 `RPT-DETAIL`(90바이트)을 `RPTOUT`에 기록한다. (`RD-TAX`, `RD-FEE`는 `0`일 때 공백 처리)
- **REQ-27 (지점 합계 및 총계)**:
  - 매 계좌 처리 후 `BR-CNT`/`GT-CNT += 1`, `BR-BAL`/`GT-BAL += AC-BAL`, `BR-INT`/`GT-INT += WS-INT`.
  - 모든 계좌 처리 및 잔여 고아 거래(`E1`) 처리가 끝나면 `BRANCH` 소계 행을 무조건 1회 출력한다. (입력 계좌가 0건이면 `WS-PREV-BRANCH`는 `0x00` 4바이트)
  - 이어서 `TOTAL` 행을 출력하고 모든 파일을 닫은 뒤 종료 코드 `0`으로 끝낸다.
