# INTPOST 요구사항 명세서

본 문서는 `original/INTPOST.cbl`의 업무 규칙과 경계 조건을 빠짐없이 정리한 문서입니다. 원본의 동작이 직관적이지 않거나 주석과 다르더라도 **원본의 실제 동작**을 그대로 명세합니다.

---

## 1. 실행 환경 및 입출력 파일 규칙

- **REQ-01 (실행 방식)**: 프로그램은 디렉터리 경로 1개를 인자로 받아 해당 디렉터리에서 입력 파일을 읽고, 같은 디렉터리에 출력 파일을 작성한다.
- **REQ-02 (인코딩 및 레코드 형식)**: 모든 파일은 줄바꿈 문자가 없는 고정 길이 순차 레코드이며, 문자 인코딩은 1바이트 `ISO-8859-1`이다.
- **REQ-03 (입출력 파일 목록 및 레코드 길이)**:
  - 입력 파일:
    - `PARMIN`: 20바이트 (실행 파라미터)
    - `RATEIN`: 20바이트 (금리 테이블)
    - `ACCTIN`: 80바이트 (계좌 마스터, 계좌번호 오름차순 가정)
    - `TXNIN`: 40바이트 (거래 내역, 계좌번호 오름차순 가정)
  - 출력 파일:
    - `ACCTOUT`: 80바이트 (갱신된 계좌 마스터)
    - `REJOUT`: 50바이트 (거절된 거래 내역)
    - `RPTOUT`: 90바이트 (처리 결과 보고서)
- **REQ-04 (부호 있는 숫자 인코딩)**: `PIC S9...` 필드는 GnuCOBOL `-fsign=ebcdic` 규약을 따르며, 마지막 자리 숫자 바이트에 부호가 겹쳐 저장된다.
  - 양수: `+0`=`{`, `+1`=`A`, `+2`=`B`, `+3`=`C`, `+4`=`D`, `+5`=`E`, `+6`=`F`, `+7`=`G`, `+8`=`H`, `+9`=`I`
  - 음수: `-0`=`}`, `-1`=`J`, `-2`=`K`, `-3`=`L`, `-4`=`M`, `-5`=`N`, `-6`=`O`, `-7`=`P`, `-8`=`Q`, `-9`=`R`
- **REQ-05 (종료 코드)**:
  - 정상 종료: `0`
  - `PARMIN`이 비어 있음(첫 레코드 EOF): `12` (단, 7개 파일을 모두 연 뒤 즉시 닫고 종료하므로 빈 `ACCTOUT`, `REJOUT`, `RPTOUT` 파일이 생성된다.)
  - 계좌번호 순서 오류(`AC-NO <= WS-PREV-NO`, 초기 `WS-PREV-NO = 0`): `16` (지점 합계 및 총계를 쓰지 않고 즉시 모든 파일을 닫고 종료한다.)

---

## 2. 초기화 및 금리 테이블 적재

- **REQ-06 (파라미터 읽기)**: `PARMIN`에서 첫 레코드 1건만 읽는다. 레코드가 없으면 `REQ-05`에 따라 종료 코드 `12`로 종료한다.
- **REQ-07 (금리 테이블 적재)**: `RATEIN`을 EOF까지 읽되, 최대 **12건**까지만 메모리에 저장한다. 13번째 이후 레코드는 읽기만 하고 무시한다.
- **REQ-08 (기준일 및 일수 계산)**:
  - `WS-RUN-DAY` = `DAY-NUMBER(PRM-RUN-DATE)`
  - `WS-YEAR-DAYS` = 윤년(`PRM-YYYY % 4 == 0`)이면 `366`, 아니면 `365`. (100년/400년 예외 규칙은 적용하지 않는다.)
  - `WS-START-DATE` = `PRM-RUN-DATE`에서 일(`DD`)만 `01`로 바꾼 날짜.
  - `WS-START-DAY` = `DAY-NUMBER(WS-START-DATE)`
- **REQ-09 (날짜→일번호 변환 규칙)**:
  - `quot = year / 4` (정수 나눗셈), `rem = year % 4`
  - `dayno = year * 365 + quot + CUM_DAY[month] + day`
  - `CUM_DAY`(1~12월): `[0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]`
  - 만약 `rem == 0`이고 `month < 3`이면 `dayno`에서 `1`을 뺀다.

---

## 3. 계좌 처리 흐름

- **REQ-10 (계좌 순서 검증)**: 각 계좌에 대해 `AC-NO <= WS-PREV-NO`이면 즉시 종료 코드 `16`으로 종료한다. 첫 계좌의 `WS-PREV-NO`는 `0`이므로 `AC-NO == 0`도 오류이다.
- **REQ-11 (지점 합계 출력 - 브레이크)**:
  - `AC-BRANCH != WS-PREV-BRANCH`일 때, 첫 계좌가 아니라면(`WS-PREV-BRANCH != LOW-VALUES` 즉 `\x00\x00\x00\x00`이 아님) 이전 지점의 `BRANCH` 합계 라인을 `RPTOUT`에 출력하고 지점 합계를 `0`으로 초기화한다.
  - `WS-PREV-BRANCH`를 현재 `AC-BRANCH`로 갱신한다.
- **REQ-12 (계좌별 작업 변수 초기화)**:
  - `WS-ACCUM = 0`, `WS-WD-CNT = 0`, `WS-INT = 0`, `WS-TAX = 0`, `WS-FEE = 0`, `WS-EXC-FEE = 0`, `WS-FLAG = ' '`
  - `WS-LAST-DAY = WS-START-DAY`
  - **중요(원본 특이 동작)**: `WS-RATE`는 계좌마다 초기화하지 **않는다**. 프로그램 시작 시 한 번만 `0`으로 초기화되며, 이후에는 금리 매칭이나 우대금리 가산 시에만 덮어쓰거나 더해진다.
- **REQ-13 (고아 거래 처리)**: 현재 계좌 처리 전에 `TX-NO < AC-NO`인 모든 거래를 `E1` 오류 코드로 거절(`REJOUT` 기록)한다. 모든 계좌 처리가 끝난 뒤에도 `TXN`에 남은 거래는 모두 `E1`로 거절한다.
- **REQ-14 (연초 이자 누계 초기화)**: `PRM-MM == 1`이면 `AC-YTD-INT = 0`으로 초기화한다. 이 처리는 해지(`AC-STATUS == 'C'`) 계좌에도 동일하게 수행된다.
- **REQ-15 (해지 계좌 처리)**: `AC-STATUS == 'C'`이면 이자 계산(`4000-INTEREST`) 및 수수료 부과(`5000-FEES`)를 모두 건너뛰고 바로 `ACCTOUT` 및 `RPTOUT`에 기록한다.
- **REQ-16 (계좌 출력 및 합계 누적)**:
  - `ACCTOUT`에 갱신된 80바이트 계좌 레코드를 쓴다(수정하지 않은 필드와 `FILLER`는 원본 바이트 그대로 유지).
  - 보고서 상세 라인을 쓸 때 `WS-FEE = WS-FEE + WS-EXC-FEE`를 수행한 뒤 `RD-FEE`에 출력한다.
  - 지점 합계 및 총계에 `CNT += 1`, `BAL += AC-BAL`, `INT += WS-INT`를 누적한다.
- **REQ-17 (최종 합계 출력)**:
  - 모든 계좌와 남은 고아 거래 처리가 끝나면 마지막 `BRANCH` 합계 라인을 출력한다. (계좌가 0건인 경우에도 지점명 `\x00\x00\x00\x00`, 건수 `0`, 잔액 `0`, 이자 `0`으로 `BRANCH` 라인을 출력한다.)
  - 이어서 `TOTAL` 합계 라인(지점명 공백 4자리)을 출력하고 종료 코드 `0`으로 종료한다.

---

## 4. 거래 처리 규칙

- **REQ-18 (거래 매칭)**: 현재 계좌 `AC-NO`와 `TX-NO`가 같은 거래를 순서대로 모두 처리한다.
- **REQ-19 (거래 검증 순서 및 오류 코드)**: 아래 순서로 검증하며, 실패 시 첫 번째 오류 코드로 `REJOUT`에 기록하고 해당 거래 처리를 중단한다(일수 적수도 갱신하지 않음).
  1. `TX-AMT`가 유효한 숫자(9바이트 모두 ASCII `'0'~'9'`)가 아니면 → `E2`
  2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`이면 → `E4`
  3. `AC-STATUS == 'C'` (해지 계좌)이면 → `E5`
- **REQ-20 (일수 적수 누적)**: `REQ-19`를 통과한 거래는 `TX-CODE` 유효성과 무관하게 먼저 적수를 갱신한다.
  - `WS-TXN-DAY = DAY-NUMBER(TX-DATE)`
  - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
  - `WS-LAST-DAY = WS-TXN-DAY`
- **REQ-21 (거래 코드별 처리)**:
  - `'D'` (입금): `AC-BAL = AC-BAL + TX-AMT`. 만약 `AC-BAL`(`PIC S9(9)V99`) 범위를 넘으면 `AC-BAL`은 변경하지 않고 `E6`으로 거절 기록한다.
  - `'W'` (출금): `AC-BAL = AC-BAL - TX-AMT`, `WS-WD-CNT = (WS-WD-CNT + 1) mod 10` (`WS-WD-CNT`는 1자리 부호 없는 숫자 `PIC 9`이므로 `9`에서 `1`을 더하면 `0`으로 순환).
  - `'R'` (출금 취소): `AC-BAL = AC-BAL + TX-AMT`, `WS-WD-CNT = |WS-WD-CNT - 1|` (`WS-WD-CNT`가 `0`일 때 `1`을 빼면 부호 없는 `PIC 9`에 저장되어 `1`이 됨).
  - `'F'` (수수료 출금): `AC-BAL = AC-BAL - TX-AMT`.
  - 그 외 코드: `E3`으로 거절 기록한다. (단, `REQ-20`의 적수와 `WS-LAST-DAY` 갱신은 이미 반영된 상태이다.)
- **REQ-22 (거절 레코드 형식)**: `REJOUT`(50바이트)에 다음 순서로 기록한다.
  - `RJ-SEQ` (4바이트): `WS-REJ-SEQ` 1 증가 후 0으로 채운 4자리 숫자
  - `RJ-CODE` (2바이트): 오류 코드 (`E1`~`E6`)
  - `RJ-TXN` (40바이트): 원본 `TXN-REC` 40바이트 그대로
  - `FILLER` (4바이트): 공백 4바이트

---

## 5. 이자 및 세금 계산 규칙

- **REQ-23 (월말 잔여 일수 적수 누적)**: 거래 처리가 끝난 뒤, 기준일까지 남은 일수를 적수에 더한다.
  - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
- **REQ-24 (지급정지 계좌)**: `AC-STATUS == 'H'`이면 적수 누적(`REQ-23`)만 하고 이자/세금 계산 및 반영을 모두 건너뛴다. (`WS-INT = 0`, `WS-TAX = 0`, `AC-BAL`/`AC-LAST-INT`/`AC-YTD-INT` 변경 없음)
- **REQ-25 (음수 적수 / 당좌대월 이자)**: `WS-ACCUM < 0`이면:
  - `WS-INT = TRUNC_2(WS-ACCUM * 0.18 / WS-YEAR-DAYS)` (소수점 둘째 자리 **버림**)
  - 세금은 계산하지 않고(`WS-TAX = 0`), 금리 조회 및 우대금리도 수행하지 않는다. (`WS-RATE`는 직전 값 유지)
  - 즉시 `REQ-28`(이자 반영)으로 이동한다.
- **REQ-26 (양수/0 적수 이자 및 세금)**: `WS-ACCUM >= 0`이면:
  - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
  - `WS-AVG = ROUND_0(WS-ACCUM / WS-DAYS)` (정수 **반올림**, 0에서 멀어지는 방향 `HALF_UP`)
  - 금리 조회: 금리 테이블을 인덱스 `1`부터 `RATE-CNT`까지 순서대로 탐색하여 `RE-TYPE == AC-TYPE`이고 `WS-AVG >= RE-MIN`인 항목이 있으면 `WS-RATE = RE-RATE`로 갱신한다. **일치하는 항목이 여러 개면 마지막 항목이 적용된다.** 일치하는 항목이 없으면 `WS-RATE`는 직전 계좌에서 남아 있던 값을 그대로 유지한다.
  - 장기거래 우대금리 (`4200-LOYALTY`):
    - 개설연도 세기 보정: `AC-OPEN-YY < 50`이면 `2000 + AC-OPEN-YY`, 아니면 `1900 + AC-OPEN-YY`.
    - `WS-OPEN-DAY = DAY-NUMBER(개설일)`
    - `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`
    - `AC-TYPE == "SV"`이고 `WS-AGE > 1095`이면 `WS-RATE = WS-RATE + 0.0015`.
  - 일일 이자율: `WS-DAILY = TRUNC_8(WS-RATE / WS-YEAR-DAYS)` (소수점 여덟째 자리 **버림**)
  - 이자: `WS-INT = ROUND_2(WS-ACCUM * WS-DAILY)` (소수점 둘째 자리 **반올림**, `HALF_UP`)
  - 세금: `WS-TAX = TRUNC_1(WS-INT * 0.154)` (소수점 첫째 자리 **버림**)
  - 세금 최소 기준: `WS-TAX < 1`이면 `WS-TAX = 0`.
- **REQ-27 (이자 및 세금 반영)**:
  - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
  - `AC-LAST-INT = WS-INT`
  - `AC-YTD-INT = AC-YTD-INT + WS-INT`. 단, `AC-YTD-INT`(`PIC S9(5)V99`) 범위를 넘으면 `AC-YTD-INT`는 변경하지 않고 `WS-FLAG = '*'`로 설정한다.

---

## 6. 수수료 부과 규칙

- **REQ-28 (당좌예금 계좌유지 수수료)**:
  - 조건: `AC-TYPE == "CK"`이고 `PRM-FEE-SW == 'Y'`이고 `AC-BAL < 1000`
  - `WS-FEE = 7.50`
  - 만약 `AC-BAL < WS-FEE`이면 `WS-FEE = |AC-BAL|` (`WS-FEE`는 부호 없는 `PIC 9(5)V99`이므로 음수 잔액이 대입되면 절댓값이 저장됨)
  - `AC-BAL = AC-BAL - WS-FEE`
- **REQ-29 (저축예금 초과출금 수수료)**:
  - 주석에는 "월 5회 초과"로 적혀 있으나 실제 코드는 **6회 초과**(`WS-WD-CNT > 6`)이다.
  - 조건: `AC-TYPE == "SV"`이고 `WS-WD-CNT > 6`
  - `WS-EXC-FEE = (WS-WD-CNT - 6) * 2.50`
  - `AC-BAL = AC-BAL - WS-EXC-FEE`
