# INTPOST 요구사항 명세 (Requirements)

본 문서는 월별 예금 이자 결산 배치 프로그램 `INTPOST`의 업무 규칙과 경계 조건을 빠짐없이 정리한다. 원본 COBOL 소스(`original/INTPOST.cbl`)를 보지 않고도 동일하게 동작하는 Java 21 프로그램을 구현할 수 있도록, 원본의 특이한 동작이나 잠재적 버그처럼 보이는 동작까지 수정 없이 그대로 명시한다.

---

## 1. 실행 환경 및 입출력 개요

- **R-01 (실행 방식)**: 명령행 인자로 디렉터리 경로 하나를 받아 해당 디렉터리에서 입력 파일을 읽고 같은 디렉터리에 출력 파일을 생성한다.
- **R-02 (인코딩 및 레코드 구조)**: 모든 입출력 파일은 고정 길이 순차 레코드이며 줄바꿈 문자가 없다. 문자 인코딩은 1바이트 `ISO-8859-1`이다.
- **R-03 (입력 파일 목록)**:
  - `PARMIN`: 20바이트 (실행 파라미터, 1건)
  - `RATEIN`: 20바이트 (금리표, 0건 이상)
  - `ACCTIN`: 80바이트 (계좌 마스터, 계좌번호 오름차순 정렬 가정)
  - `TXNIN`: 40바이트 (거래 내역, 계좌번호 오름차순 정렬 가정)
- **R-04 (출력 파일 목록)**:
  - `ACCTOUT`: 80바이트 (갱신된 계좌 마스터)
  - `REJOUT`: 50바이트 (거절된 거래 내역)
  - `RPTOUT`: 90바이트 (상세 내역 및 지점/전체 합계 보고서)
- **R-05 (종료 코드)**: 정상 종료 시 `0`, `PARMIN`이 비어 있으면 `12`, 계좌번호가 오름차순이 아니면 `16`을 반환한다.
- **R-06 (표준 출력)**: `DISPLAY` 출력은 비교 대상이 아니다.

---

## 2. 초기화 및 파라미터 처리

- **R-07 (파일 열기 및 `PARMIN` 확인)**:
  - 모든 입력·출력 파일을 연 뒤 `PARMIN` 첫 레코드를 읽는다.
  - `PARMIN`이 EOF(빈 파일)이면 `RETURN-CODE = 12`로 설정하고, 다른 처리나 합계 출력 없이 모든 파일을 닫고 즉시 종료한다.
- **R-08 (`RATEIN` 적재)**:
  - `RATEIN`을 끝까지 읽되, 최대 **12건**만 내부 금리 테이블에 저장한다.
  - 13번째 이후 레코드는 무시한다(파일 끝까지는 읽는다).
- **R-09 (실행일 및 당월 시작일 계산)**:
  - `PRM-RUN-DATE`(`YYYYMMDD`)를 내부 일수(Day Number, R-35 참조)로 변환하여 `WS-RUN-DAY`에 저장한다.
  - 실행 연도(`PRM-YYYY`)를 4로 나눈 나머지가 `0`이면(윤년 판정, 100/400년 예외 없음) `WS-YEAR-DAYS = 366`, 아니면 `365`로 설정한다.
  - 실행일의 일(`DD`)만 `1`로 바꾼 날짜를 `WS-START-DATE`로 두고, 그 일수를 `WS-START-DAY`에 저장한다.
- **R-10 (선행 읽기)**: `ACCTIN`과 `TXNIN`에서 각각 첫 레코드를 미리 읽어 둔다.

---

## 3. 계좌 순회 및 지점 합계 (Control Break)

- **R-11 (계좌번호 순서 검사)**:
  - 각 계좌 레코드의 `AC-NO`는 직전 계좌번호 `WS-PREV-NO`(초기값 `0`)보다 **엄격히 커야** 한다(`AC-NO > WS-PREV-NO`).
  - `AC-NO <= WS-PREV-NO`이면 `DISPLAY`로 메시지를 출력하고 `RETURN-CODE = 16`으로 설정한 뒤, 합계 행을 쓰지 않고 즉시 모든 파일을 닫고 종료한다.
  - 따라서 첫 계좌번호가 `00000000`이어도 오류(`16`)로 종료한다.
- **R-12 (지점 변경 감지 및 지점 합계 출력)**:
  - `AC-BRANCH`가 직전 지점(`WS-PREV-BRANCH`, 초기값 `LOW-VALUES` 즉 `\0\0\0\0`)과 다를 때:
    - 직전 지점이 `LOW-VALUES`가 아니면(즉, 첫 계좌가 아니면) 직전 지점의 `BRANCH` 합계 레코드를 `RPTOUT`에 출력하고 지점 합계(`BR-CNT`, `BR-BAL`, `BR-INT`)를 `0`으로 초기화한다.
    - `WS-PREV-BRANCH`를 현재 `AC-BRANCH`로 갱신한다.
- **R-13 (계좌별 작업 변수 초기화)**:
  - 새 계좌 처리를 시작할 때 다음 변수를 초기화한다:
    - `WS-ACCUM = 0`, `WS-WD-CNT = 0`, `WS-INT = 0`, `WS-TAX = 0`, `WS-FEE = 0`, `WS-EXC-FEE = 0`
    - `WS-FLAG = ' '` (공백 1자)
    - `WS-LAST-DAY = WS-START-DAY`
  - **중요 (원본 특이 동작)**: `WS-RATE`는 계좌마다 초기화되지 **않는다**. 이전 계좌에서 계산된 `WS-RATE` 값이 다음 계좌로 그대로 유지된다.
    - 예: 이전 계좌의 `WS-RATE`가 `0.0340`이었고, 다음 계좌가 해지(`C`) 계좌, 보류(`H`) 계좌, 적수 음수(`WS-ACCUM < 0`) 계좌이거나, 금리 테이블에서 매칭되는 항목이 없는 경우에도 직전 `WS-RATE`가 그대로 보고서에 출력되거나(해지/보류/음수) 다음 계좌 이자 계산에 그대로 쓰인다(미매칭 시).
- **R-14 (1월 연누계 초기화)**:
  - 해당 계좌의 거래 처리(`3000-TXN`)가 끝난 **직후**, `PRM-MM == 1`이면 `AC-YTD-INT`를 `0`으로 초기화한다.
  - 이 초기화는 계좌 상태가 해지(`C`)여도 수행된다(`IF AC-CLOSED` 검사보다 먼저 실행됨).
- **R-15 (해지 계좌 처리)**:
  - `AC-STATUS == "C"`이면 이자 계산(`4000-INTEREST`)과 수수료 부과(`5000-FEES`)를 모두 건너뛰고 바로 `ACCTOUT` 및 `RPTOUT` 상세 레코드를 출력한다.
- **R-16 (종료 시 잔여 처리 및 합계 출력)**:
  - `ACCTIN`이 EOF에 도달한 후, 아직 처리되지 않은 `TXNIN` 레코드가 남아 있으면 모두 고아 거래(`E1`)로 거절 처리한다.
  - 마지막 지점의 `BRANCH` 합계 레코드를 출력한다.
    - **경계 조건**: `ACCTIN`이 빈 파일(계좌 0건)이어도 `BRANCH` 합계 행(`RL-BRANCH = LOW-VALUES`, 즉 4바이트 `\0\0\0\0`)과 `TOTAL` 합계 행을 출력한다.
  - 마지막으로 `TOTAL` 합계 레코드를 `RPTOUT`에 출력하고 파일을 닫아 `RETURN-CODE = 0`으로 종료한다.

---

## 4. 거래 매칭 및 검증

- **R-17 (고아 거래 `E1`)**:
  - 현재 계좌보다 작은 계좌번호(`TX-NO < AC-NO`)를 가진 거래나, 모든 계좌가 끝난 뒤 남은 거래는 오류 코드 `"E1"`으로 `REJOUT`에 기록하고 다음 거래를 읽는다.
- **R-18 (거래 검증 순서)**:
  - `TX-NO == AC-NO`인 거래를 순서대로 처리한다. 검증은 아래 순서로 수행하며, 실패 시 즉시 `REJOUT`에 기록하고 해당 거래의 잔액/적수 반영을 하지 않은 채 다음 거래로 넘어간다:
    1. `TX-AMT`가 유효한 숫자(모든 바이트가 `'0'..'9'`)가 아니면 오류 코드 `"E2"`로 거절.
    2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`이면 오류 코드 `"E4"`로 거절.
    3. `AC-STATUS == "C"`(해지 계좌)이면 오류 코드 `"E5"`로 거절.
- **R-19 (적수 누적 시점)**:
  - R-18의 검증을 모두 통과하면, `TX-CODE`를 평가하기 **전에** 먼저 적수를 누적한다:
    - `WS-TXN-DAY = dayNumber(TX-DATE)`
    - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
    - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
    - `WS-LAST-DAY = WS-TXN-DAY`
  - **중요 (원본 특이 동작)**: `TX-CODE`가 유효하지 않아 `"E3"`으로 거절되는 경우에도, 이미 위의 `WS-ACCUM`과 `WS-LAST-DAY` 갱신은 반영된 상태가 된다.
- **R-20 (거래 코드별 처리)**:
  - `"D"` (입금): `AC-BAL = AC-BAL + TX-AMT`. 만약 `AC-BAL`(`PIC S9(9)V99`)의 크기 초과(Size Error, 절댓값이 `10^9` 이상)가 발생하면 `AC-BAL` 값은 변경하지 않고 오류 코드 `"E6"`으로 거절한다.
  - `"W"` (출금): `AC-BAL = AC-BAL - TX-AMT`, `WS-WD-CNT = WS-WD-CNT + 1` (`SIZE ERROR` 검사 없음).
  - `"R"` (취소/환입): `AC-BAL = AC-BAL + TX-AMT`, `WS-WD-CNT = WS-WD-CNT - 1` (`SIZE ERROR` 검사 없음).
  - `"F"` (수수료 출금): `AC-BAL = AC-BAL - TX-AMT` (`SIZE ERROR` 검사 없음).
  - 그 외의 문자: 오류 코드 `"E3"`으로 거절.
- **R-21 (출금 횟수 `WS-WD-CNT` 경계 조건)**:
  - `WS-WD-CNT`는 `PIC 99`(부호 없는 2자리 정수, `0..99`)이다.
  - `99`에서 `1`을 더하면 `0`으로 래핑(하위 2자리 유지)된다.
  - `0`에서 `1`을 빼면 절댓값 `1`이 저장되거나(COBOL 부호 없는 `SUBTRACT 1 FROM 0` -> `1`) 언더플로가 발생한다.
- **R-22 (거절 레코드 번호)**:
  - `WS-REJ-SEQ`는 프로그램 전체에서 `1`부터 순차 증가하며 `REJOUT`에 기록된다(`0001`, `0002`, ...).

---

## 5. 이자 계산 및 세금

- **R-23 (잔여 기간 적수 누적)**:
  - 거래가 끝난 뒤, 해지(`C`) 계좌가 아니면 다음을 수행한다:
    - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
    - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
- **R-24 (보류 계좌 `H`)**:
  - `AC-STATUS == "H"`이면 이자/세금 계산 및 반영을 모두 건너뛴다(`WS-INT = 0`, `WS-TAX = 0`).
  - 단, 수수료 처리(`5000-FEES`)는 보류 계좌에도 **정상적으로 실행**된다.
- **R-25 (음수 적수 — 당좌대월 이자)**:
  - `WS-ACCUM < 0`이면:
    - `WS-INT = trunc2(WS-ACCUM * 0.18 / WS-YEAR-DAYS)` (반올림 없음, `0` 방향 절삭, 소수 2자리)
    - 금리 조회, 우대금리 가산, 세금 계산(`WS-TAX = 0` 유지)을 모두 건너뛰고 R-29(이자 반영)로 바로 이동한다.
- **R-26 (평균 잔액 및 금리 조회)**:
  - `WS-ACCUM >= 0`이면:
    - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
    - `WS-AVG = roundHalfAwayFromZero(WS-ACCUM / WS-DAYS)` (정수 반올림, `PIC S9(9)`)
    - 금리 테이블을 인덱스 `1`부터 `RATE-CNT`까지 순서대로 순회한다.
    - `RE-TYPE == AC-TYPE` 이고 `WS-AVG >= RE-MIN`이면 `WS-RATE = RE-RATE`로 덮어쓴다.
    - **경계 조건**: 테이블이 정렬되어 있지 않으면 조건을 만족하는 **마지막 항목**이 선택된다.
    - 조건을 만족하는 항목이 하나도 없으면 `WS-RATE`는 직전 계좌의 값을 그대로 유지한다(R-13 참조).
- **R-27 (저축예금 우대금리 — Century Window)**:
  - 개설연도 2자리(`AC-OPEN-YY`)를 4자리로 변환한다:
    - `AC-OPEN-YY < 50` → `2000 + AC-OPEN-YY`
    - `AC-OPEN-YY >= 50` → `1900 + AC-OPEN-YY`
  - `WS-OPEN-DAY = dayNumber(YYYY, AC-OPEN-MM, AC-OPEN-DD)`
  - `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`
  - `AC-TYPE == "SV"` 이고 `WS-AGE > 1095`이면 `WS-RATE = WS-RATE + 0.0015`를 가산한다.
- **R-28 (이자 및 세금 계산)**:
  - 일일 금리: `WS-DAILY = trunc8(WS-RATE / WS-YEAR-DAYS)` (소수 8자리 `PIC 9V9(8)`, 절삭).
  - 이자: `WS-INT = round2(WS-ACCUM * WS-DAILY)` (소수 2자리 `PIC S9(7)V99`, `ROUNDED`).
  - 세금: `WS-TAX = trunc1(WS-INT * 0.154)` (소수 1자리 `PIC 9(5)V9`, 절삭).
  - 소액 세금 면제: `WS-TAX < 1`이면 `WS-TAX = 0`.
- **R-29 (이자 반영 및 연누계 넘침 표시)**:
  - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
  - `AC-LAST-INT = WS-INT`
  - `AC-YTD-INT = AC-YTD-INT + WS-INT`. 만약 `AC-YTD-INT`(`PIC S9(5)V99`)의 크기 초과(절댓값이 `10^5` 이상)가 발생하면 `AC-YTD-INT` 값은 변경하지 않고 `WS-FLAG = '*'`로 설정한다.

---

## 6. 수수료 부과

- **R-30 (당좌예금 최저잔액 수수료)**:
  - `AC-TYPE == "CK"` 이고 `PRM-FEE-SW == "Y"` 이고 `AC-BAL < 1000`이면:
    - 기본 수수료 `WS-FEE = 7.50`.
    - 단, `AC-BAL < WS-FEE`이면 `WS-FEE = AC-BAL` (원본 주의: `AC-BAL`이 음수일 수도 있음. `PIC 9(5)V99`이므로 부호 없는 절댓값이 `WS-FEE`에 들어가게 된다).
    - `AC-BAL = AC-BAL - WS-FEE`.
- **R-31 (저축예금 초과 출금 수수료)**:
  - `AC-TYPE == "SV"` 이고 `WS-WD-CNT > 8`이면:
    - `WS-EXC-FEE = (WS-WD-CNT - 8) * 3.00`.
    - `AC-BAL = AC-BAL - WS-EXC-FEE`.
  - 참고: 주석에는 "MORE THAN 5 PER MONTH"라고 적혀 있으나 실제 코드는 `WS-WD-CNT > 8`(9회 이상부터 부과)이다.
- **R-32 (보고서용 수수료 합산)**:
  - `ACCTOUT` 기록 후 보고서 출력 전에 `WS-FEE = WS-FEE + WS-EXC-FEE`를 수행하여 `RD-FEE`에 출력한다.

---

## 7. 출력 및 합계 누적

- **R-33 (`ACCTOUT` 출력)**:
  - 갱신된 `AC-BAL`, `AC-LAST-INT`, `AC-YTD-INT`를 포함해 원래 80바이트 `ACCT-REC` 레이아웃 그대로 기록한다.
- **R-34 (`RPTOUT` 상세 출력 및 합계 누적)**:
  - `RD-NO` = `AC-NO`, `RD-NAME` = `AC-NAME`의 앞 12바이트, `RD-BAL` = `AC-BAL`, `RD-INT` = `WS-INT`, `RD-TAX` = `WS-TAX`, `RD-FEE` = `WS-FEE + WS-EXC-FEE`, `RD-RATE` = `WS-RATE`, `RD-FLAG` = `WS-FLAG`.
  - 지점 합계 및 전체 합계에 각각 `+1`, `+AC-BAL`, `+WS-INT`를 누적한다.
- **R-35 (날짜→일수 변환 규칙)**:
  - 월별 누적 일수 테이블 `CUM-DAY` = `[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]`.
  - `QUOT = YYYY / 4` (정수 몫), `REM = YYYY % 4`.
  - `DAYNO = YYYY * 365 + QUOT + CUM-DAY[MM] + DD`.
  - `REM == 0` 이고 `MM < 3`이면 `DAYNO = DAYNO - 1`.
  - (100년/400년 윤년 예외 규칙은 없다.)
