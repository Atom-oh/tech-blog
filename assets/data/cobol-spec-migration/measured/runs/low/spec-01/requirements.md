# INTPOST 요구사항 명세서 (`requirements.md`)

본 문서는 `original/INTPOST.cbl`의 동작을 원본 코드 없이도 **바이트 단위로 동일하게** 재현할 수 있도록 모든 업무 규칙과 경계 조건을 번호를 붙여 정리한 문서입니다. 원본의 특이 동작(버그·관습 포함)은 수정하지 않고 그대로 유지해야 합니다.

---

## 1. 실행 환경 및 입출력 개요

1. **R1-01 (실행 방식)**: 명령행 인자로 디렉터리 경로 하나를 받는다. 입력 파일과 출력 파일은 모두 해당 디렉터리 내에 있다.
2. **R1-02 (인코딩 및 레코드 형식)**: 모든 파일은 고정 길이 레코드이며 **줄바꿈 문자가 없다**. 문자 인코딩은 1바이트 ISO-8859-1이다.
3. **R1-03 (입력 파일)**: `PARMIN`(20바이트), `RATEIN`(20바이트), `ACCTIN`(80바이트), `TXNIN`(40바이트).
4. **R1-04 (출력 파일)**: `ACCTOUT`(80바이트), `REJOUT`(50바이트), `RPTOUT`(90바이트).
5. **R1-05 (종료 코드)**: 정상 종료 시 `0`, `PARMIN`이 비어 있으면 `12`, `ACCTIN` 계좌 번호가 오름차순이 아니거나 중복이면 `16`.
6. **R1-06 (화면 출력)**: `DISPLAY` 출력은 비교 대상이 아니다.

---

## 2. 초기화 및 매개변수/금리표 적재

1. **R2-01 (파일 열기)**: 입력 4개와 출력 3개 파일을 모두 연 뒤 `PARMIN`을 읽는다.
2. **R2-02 (빈 PARMIN)**: `PARMIN`에 레코드가 없으면 종료 코드를 `12`로 설정하고, 모든 파일을 닫은 뒤 즉시 종료한다. (이때 출력 파일은 모두 0바이트로 생성된다.)
3. **R2-03 (금리표 적재)**: `RATEIN`을 EOF까지 읽되, **최대 12건까지만** 순서대로 금리표(`RATE-TABLE`)에 저장한다. 13건 이후는 무시한다.
4. **R2-04 (실행일 및 연도 일수)**:
   - 실행일 `PRM-RUN-DATE`(`YYYYMMDD`)의 일련번호를 `WS-RUN-DAY`로 계산한다.
   - **윤년 판정(단순 4의 배수 규칙)**: `PRM-YYYY % 4 == 0`이면 `WS-YEAR-DAYS = 366`, 아니면 `365`. (100년/400년 예외를 적용하지 않는다.)
5. **R2-05 (기간 시작일)**: 실행일의 일(day)을 `1`로 바꾼 날짜(`YYYYMM01`)를 `WS-START-DATE`로 두고, 그 일련번호를 `WS-START-DAY`로 계산한다.
6. **R2-06 (선행 읽기)**: `ACCTIN`과 `TXNIN`에서 각각 첫 번째 레코드를 읽는다.

---

## 3. 날짜 일련번호 계산 (`7000-DAY-NUMBER`)

1. **R3-01 (누적 일수표)**: 1월~12월 시작 전 누적 일수는 평년 기준으로 `[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]`이다.
2. **R3-02 (계산식)**:
   - `QUOT = YYYY / 4` (정수 나눗셈 버림)
   - `REM = YYYY % 4`
   - `DAYNO = YYYY * 365 + QUOT + CUM_DAY[MM] + DD`
   - `REM == 0`이고 `MM < 3`이면 `DAYNO = DAYNO - 1`.
3. **R3-03 (개설일 세기 보정)**: `AC-OPEN-YY < 50`이면 `2000 + AC-OPEN-YY`, `AC-OPEN-YY >= 50`이면 `1900 + AC-OPEN-YY`로 4자리 연도를 만든다.

---

## 4. 계좌 처리 순서 및 지점 소계

1. **R4-01 (계좌 순서 검사)**: 각 계좌마다 `AC-NO <= WS-PREV-NO`이면(초기값 `WS-PREV-NO = 0`) 종료 코드를 `16`으로 설정하고, 모든 파일을 닫은 뒤 즉시 종료한다. (이 경우 마지막 지점 소계와 총계는 출력하지 않는다.)
   - 따라서 `AC-NO`가 `0`인 계좌는 첫 레코드여도 `16`으로 실패한다.
2. **R4-02 (지점 변경 소계)**: `AC-BRANCH != WS-PREV-BRANCH`이면:
   - `WS-PREV-BRANCH`가 초기값 `LOW-VALUES`(`0x00` 4바이트)가 **아닐 때만** 직전 지점의 소계 레코드를 `RPTOUT`에 출력하고 지점 누계를 0으로 초기화한다.
   - `WS-PREV-BRANCH`를 현재 `AC-BRANCH`로 갱신한다.
3. **R4-03 (계좌별 작업 변수 초기화)**: 계좌 처리 시작 시 `WS-ACCUM`, `WS-WD-CNT`, `WS-INT`, `WS-TAX`, `WS-FEE`, `WS-EXC-FEE`는 `0`, `WS-FLAG`는 공백(`' '`), `WS-LAST-DAY`는 `WS-START-DAY`로 초기화한다.
4. **R4-04 (`WS-RATE` 미초기화 유지)**: **`WS-RATE`는 계좌마다 초기화하지 않는다.** 프로그램 시작 시에만 `0`이며, 이후 금리 조회에서 일치하는 항목이 없거나, 해지(`C`)/보류(`H`)/적수 음수 계좌로 인해 금리 조회를 건너뛰어도 **직전 계좌의 `WS-RATE` 값이 그대로 유지**되어 보고서(`RD-RATE`)와 이자 계산에 사용된다.
5. **R4-05 (연초 누계 이자 초기화)**: `PRM-MM == 1`이면 `AC-YTD-INT`를 `0`으로 초기화한다. (해지/보류 계좌에도 적용된다.)
6. **R4-06 (고아 거래 처리 - 계좌보다 작은 번호)**: 현재 계좌 처리 전에 `TX-NO < AC-NO`인 거래는 모두 거절 코드 `E1`으로 `REJOUT`에 기록한다.
7. **R4-07 (EOF 이후 잔여 거래)**: 모든 계좌 처리가 끝난 뒤 남은 거래(`TX-EOF`가 될 때까지)는 모두 거절 코드 `E1`으로 `REJOUT`에 기록한다.
8. **R4-08 (마지막 지점 소계 및 총계)**: `ACCTIN` 처리와 잔여 거래 처리 후:
   - `6000-BRANCH-TOTAL`을 호출해 마지막 지점 소계를 출력한다. (`ACCTIN`이 비어 있었으면 `WS-PREV-BRANCH`는 `0x00` 4바이트, 건수/잔액/이자 모두 `0`으로 출력된다.)
   - `RL-TEXT = "TOTAL   "`, `RL-BRANCH = "    "`, `GT-CNT`, `GT-BAL`, `GT-INT`로 총계 레코드를 `RPTOUT`에 출력한다.

---

## 5. 거래 매칭 및 거절 규칙 (`3000-TXN`)

현재 계좌와 `TX-NO == AC-NO`인 동안 순서대로 다음을 수행한다.

1. **R5-01 (`E2` 금액 비숫자)**: `TX-AMT`(9바이트)가 유효한 숫자(ASCII `'0'..'9'`)가 아니면 거절 코드 `E2`로 기록하고 다음 거래로 넘어간다.
2. **R5-02 (`E4` 거래일 범위 초과)**: `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`이면 거절 코드 `E4`로 기록하고 다음 거래로 넘어간다.
3. **R5-03 (`E5` 해지 계좌 거래)**: `AC-STATUS == 'C'`이면 거절 코드 `E5`로 기록하고 다음 거래로 넘어간다.
4. **R5-04 (적수 누적)**: 위 검사를 통과한 거래는 거래 코드 유효성 검사 **전에** 적수를 누적한다:
   - `WS-TXN-DAY = DAYNO(TX-DATE)`
   - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
   - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
   - `WS-LAST-DAY = WS-TXN-DAY`
5. **R5-05 (거래 코드별 처리)**:
   - `'D'`(입금): `AC-BAL = AC-BAL + TX-AMT`. `PIC S9(9)V99` 범위를 넘으면 `AC-BAL`을 변경하지 않고 거절 코드 `E6`로 기록한다.
   - `'W'`(출금): `AC-BAL = AC-BAL - TX-AMT`, `WS-WD-CNT = WS-WD-CNT + 1`.
   - `'R'`(출금 취소/반전): `AC-BAL = AC-BAL + TX-AMT`, `WS-WD-CNT = WS-WD-CNT - 1`.
   - `'F'`(수수료 차감): `AC-BAL = AC-BAL - TX-AMT`.
   - 그 외 문자: 거절 코드 `E3`로 기록한다. (단, R5-04의 적수 누적과 `WS-LAST-DAY` 갱신은 이미 수행된 상태이다.)
6. **R5-06 (거절 레코드 번호)**: `WS-REJ-SEQ`는 프로그램 전체에서 `1`부터 1씩 증가한다(`PIC 9(4)`).
7. **R5-07 (`WS-WD-CNT` 1자리 랩어라운드)**: `WS-WD-CNT`는 `PIC 9`(0~9)이므로 `9 + 1`은 `0`, `0 - 1`은 `9`로 순환한다.

---

## 6. 이자 및 세금 계산 (`4000-INTEREST`)

1. **R6-01 (해지 계좌 건너뜀)**: `AC-STATUS == 'C'`이면 이자 계산(`4000-INTEREST`)과 수수료 부과(`5000-FEES`)를 모두 건너뛰고 출력 단계로 간다.
2. **R6-02 (잔여 구간 적수 누적)**:
   - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
   - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
3. **R6-03 (보류 계좌)**: `AC-STATUS == 'H'`이면 적수 누적까지만 하고 이자/세금 계산 및 반영은 건너뛴다. 단, **`5000-FEES`는 그대로 실행한다.**
4. **R6-04 (적수 음수 - 당월 마이너스 이자)**: `WS-ACCUM < 0`이면:
   - `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (반올림 없이 `PIC S9(7)V99`로 절사)
   - `WS-TAX`는 `0` 유지, 금리표 조회와 우대금리 계산을 건너뛴다.
   - 바로 반영 단계(`4000-POST`)로 간다.
5. **R6-05 (평균 잔액)**: `WS-ACCUM >= 0`이면:
   - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
   - `WS-AVG = ROUNDED(WS-ACCUM / WS-DAYS)` (소수점 첫째 자리 반올림, `PIC S9(9)`)
6. **R6-06 (금리표 조회)**: `RATE-TABLE`을 1번부터 `RATE-CNT`번까지 순회하며, `RE-TYPE == AC-TYPE`이고 `WS-AVG >= RE-MIN`이면 `WS-RATE = RE-RATE`로 대입한다. (여러 개가 일치하면 **마지막 일치 항목**이 적용된다.)
7. **R6-07 (우대금리 - `4200-LOYALTY`)**:
   - `WS-OPEN-DAY = DAYNO(보정된 개설일)`
   - `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`
   - `AC-TYPE == "SV"`이고 `WS-AGE > 1095`이면 `WS-RATE = WS-RATE + 0.0015`.
8. **R6-08 (이자 및 세금)**:
   - `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (소수점 이하 8자리 절사, `PIC 9V9(8)`)
   - `WS-INT = ROUNDED(WS-ACCUM * WS-DAILY)` (소수점 셋째 자리 반올림, `PIC S9(7)V99`)
   - `WS-TAX = WS-INT * 0.154` (반올림 없이 소수점 둘째 자리 절사, `PIC 9(5)V9`)
   - `WS-TAX < 1`이면 `WS-TAX = 0`.
9. **R6-09 (계좌 반영 - `4000-POST`)**:
   - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
   - `AC-LAST-INT = WS-INT`
   - `AC-YTD-INT = AC-YTD-INT + WS-INT`. `PIC S9(5)V99` 범위를 넘으면 `AC-YTD-INT`를 변경하지 않고 `WS-FLAG = '*'`로 설정한다.

---

## 7. 수수료 부과 (`5000-FEES`)

1. **R7-01 (당좌 계좌 유지 수수료)**: `AC-TYPE == "CK"`이고 `PRM-FEE-SW == 'Y'`이고 `AC-BAL < 1000`이면:
   - `WS-FEE = 7.50`
   - `AC-BAL < WS-FEE`이면 `WS-FEE = AC-BAL` (단, `AC-BAL`이 음수일 때는 `WS-FEE`가 unsigned `PIC 9(5)V99`이므로 절댓값이 대입됨에 유의)
   - `AC-BAL = AC-BAL - WS-FEE`
2. **R7-02 (저축 계좌 초과 출금 수수료)**: `AC-TYPE == "SV"`이고 `WS-WD-CNT > 6`이면:
   - `WS-EXC-FEE = (WS-WD-CNT - 6) * 2.50`
   - `AC-BAL = AC-BAL - WS-EXC-FEE`
   - *(주의: 주석에는 "5회 초과"라고 적혀 있으나 실제 코드는 **`WS-WD-CNT > 6`**이다.)*

---

## 8. 출력 및 누계 갱신 (`2000-WRITE`)

1. **R8-01 (`ACCTOUT`)**: 갱신된 `ACCT-REC` 80바이트를 그대로 출력한다.
2. **R8-02 (`RPTOUT` 상세 레코드)**:
   - `WS-FEE = WS-FEE + WS-EXC-FEE` 후 `RD-FEE`에 출력한다.
   - `RD-NAME`은 `AC-NAME`의 앞 12바이트만 출력한다.
   - 모든 편집 포맷은 `design.md`의 `RPT-DETAIL` 정의를 따른다.
3. **R8-03 (지점 및 전체 누계)**:
   - `BR-CNT += 1`, `GT-CNT += 1`
   - `BR-BAL += AC-BAL`, `GT-BAL += AC-BAL`
   - `BR-INT += WS-INT`, `GT-INT += WS-INT`
