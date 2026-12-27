# INTPOST 요구사항 명세 (Business Rules & Edge Cases)

본 문서는 `INTPOST.cbl`의 모든 업무 규칙, 경계 조건, 예외 및 원본 특유 동작(버그·이상 동작 포함)을 빠짐없이 정리한다. 원본을 보지 않고도 동일하게 동작하는 프로그램을 구현할 수 있어야 한다.

> **핵심 원칙**: 원본의 동작이 직관적이거나 올바르지 않아 보여도 **절대 수정하지 않고 그대로 재현**한다.

---

## 1. 실행 환경 및 입출력 개요

- **R-01**: 입력 폴더 하나에서 4개 고정 길이 순차 파일을 읽고, 같은 폴더에 3개 고정 길이 순차 파일을 쓴다.
  - 입력: `PARMIN`(20바이트), `RATEIN`(20바이트), `ACCTIN`(80바이트), `TXNIN`(40바이트)
  - 출력: `ACCTOUT`(80바이트), `REJOUT`(50바이트), `RPTOUT`(90바이트)
- **R-02**: 모든 파일은 줄바꿈(LF/CRLF)이 없는 고정 길이 레코드이며 문자 인코딩은 1바이트 **ISO-8859-1**이다.
- **R-03**: GnuCOBOL 3.2 옵션 `-std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic` 기준으로 동작한다.
  - 부호 있는 숫자(`PIC S9...`)의 마지막 바이트는 **EBCDIC 존 오버펀치(overpunch)** 형식이다.
    - 양수(`+0`~`+9`): `{`, `A`, `B`, `C`, `D`, `E`, `F`, `G`, `H`, `I`
    - 음수(`-0`~`-9`): `}`, `J`, `K`, `L`, `M`, `N`, `O`, `P`, `Q`, `R`
- **R-04**: 정상 종료 시 종료 코드(`RETURN-CODE`)는 `0`이다. 오류 종료 코드는 `12`(PARMIN EOF) 또는 `16`(ACCTIN 순번 오류)이다.
- **R-05**: 화면 출력(`DISPLAY`)은 비교 대상이 아니다.

---

## 2. 초기화 및 기준일 계산

- **R-06**: 실행 시작 시 모든 입력/출력 파일을 연다(출력 파일은 빈 파일로 생성/덮어쓰기).
- **R-07**: `PARMIN`에서 첫 레코드를 읽는다. 파일이 비어 있으면(EOF) `RETURN-CODE = 12`로 설정하고 모든 파일을 닫은 뒤 즉시 종료한다. (`RPTOUT` 합계 행도 쓰지 않는다.)
- **R-08**: `RATEIN`에서 금리 테이블을 끝까지 읽되, **최대 12건까지만** 저장한다. 13번째 이후 레코드는 무시한다.
  - `RATE-CNT`는 실제로 저장된 건수(0~12)다.
- **R-09**: `PARMIN`의 `PRM-RUN-DATE`(`YYYYMMDD`)로 기준일 일련번호(`WS-RUN-DAY`)를 계산한다.
- **R-10**: 윤년 판정은 `PRM-YYYY % 4 == 0`으로만 수행한다(100년/400년 예외 없음).
  - `WS-YEAR-DAYS`: `PRM-YYYY % 4 == 0`이면 `366`, 아니면 `365`.
- **R-11**: 월초일(`WS-START-DATE`)은 `PRM-YYYY`, `PRM-MM`, `DD = 01`로 만들고, 같은 일련번호 함수로 `WS-START-DAY`를 계산한다.
- **R-12**: `ACCTIN`과 `TXNIN`에서 각각 첫 레코드를 선행 읽기(priming read)한다.

---

## 3. 계좌 마스터 처리 및 순번/지점 제어

- **R-13**: `ACCTIN`이 EOF에 도달할 때까지 계좌 단위로 반복 처리한다.
- **R-14**: 계좌번호 오름차순(엄격 증가) 검사:
  - 초기값 `WS-PREV-NO = 0`.
  - 현재 계좌 `AC-NO <= WS-PREV-NO`이면 `RETURN-CODE = 16`을 설정하고, 모든 파일을 닫은 뒤 즉시 종료한다. (이전까지 쓴 출력은 유지되며 `BRANCH`/`TOTAL` 합계 행은 쓰지 않는다.)
  - `AC-NO = 0`인 첫 계좌도 `0 <= 0`이므로 `RC=16` 오류가 된다.
- **R-15**: 지점 변경 감지:
  - 초기값 `WS-PREV-BRANCH = LOW-VALUES`(4바이트 `0x00`).
  - `AC-BRANCH != WS-PREV-BRANCH`일 때, `WS-PREV-BRANCH`가 `LOW-VALUES`가 아니면 **지점 합계 행(`BRANCH`)**을 출력하고 지점 합계(`BR-CNT`, `BR-BAL`, `BR-INT`)를 0으로 초기화한다.
  - 그 후 `WS-PREV-BRANCH = AC-BRANCH`로 갱신한다.
- **R-16**: **계좌별 작업 변수 초기화 (중요 버그/특이사항)**:
  - 계좌 시작 시 `0`으로 초기화하는 변수: `WS-ACCUM`, `WS-WD-CNT`, `WS-INT`, `WS-TAX`, `WS-FEE`, `WS-EXC-FEE`.
  - 공백(`' '`)으로 초기화하는 변수: `WS-FLAG`.
  - `WS-LAST-DAY = WS-START-DAY`.
  - **주의**: `WS-RATE`는 계좌마다 초기화되지 않는다! 최초 값만 `0`이며, 이후 계좌에서 금리 테이블에 매칭되는 항목이 없으면 **직전 계좌의 `WS-RATE` 값이 그대로 남아 재사용된다**. (단, `AC-HELD`나 `WS-ACCUM < 0`, `AC-CLOSED`인 경우에도 `WS-RATE`는 갱신되지 않고 보고서에 그대로 출력된다.)

---

## 4. 거래(TXNIN) 매칭 및 고아 거래

- **R-17**: 현재 계좌 `AC-NO`보다 작은 계좌번호(`TX-NO < AC-NO`)를 가진 모든 거래는 **고아 거래(orphan)**로 분류하여 오류 코드 `E1`으로 `REJOUT`에 기록하고 다음 거래를 읽는다.
- **R-18**: `TX-NO == AC-NO`인 동안 각 거래를 순차적으로 처리한다.
- **R-19**: 거래 유효성 검사 순서(먼저 걸리는 하나만 `REJOUT`에 기록하고 다음 거래로 이동):
  1. `TX-AMT`가 유효한 숫자(`NUMERIC`, 9자리 숫자)가 아니면 `E2` 거부.
  2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`이면 `E4` 거부. (단, 문자열/정수 대소 비교)
  3. 계좌 상태가 해지(`AC-STATUS == "C"`)이면 `E5` 거부.
- **R-20**: 유효성 검사를 통과한 거래는 잔액 반영 **전에** 적수(일일 잔액 누적)를 먼저 계산한다.
  - `WS-TXN-DAY = dayNumber(TX-DATE)`
  - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
  - `WS-LAST-DAY = WS-TXN-DAY`
- **R-21**: 거래 코드(`TX-CODE`)별 처리:
  - `"D"` (입금): `AC-BAL = AC-BAL + TX-AMT`. `AC-BAL`의 자릿수(`S9(9)V99`)를 초과(SIZE ERROR)하면 잔액은 변경하지 않고 `E6`으로 거부 기록한다.
  - `"W"` (출금): `AC-BAL = AC-BAL - TX-AMT`, `WS-WD-CNT = WS-WD-CNT + 1`. (SIZE ERROR 처리 없음)
  - `"R"` (출금 취소/역분개): `AC-BAL = AC-BAL + TX-AMT`, `WS-WD-CNT = WS-WD-CNT - 1`.
    - **주의**: `WS-WD-CNT`는 부호 없는 1자리(`PIC 9`)이므로 `0`에서 1을 빼면 언더플로(mod 10)가 발생해 `9`가 된다! 또한 `9`에서 1을 더하면 `0`이 된다.
  - `"F"` (수수료 차감): `AC-BAL = AC-BAL - TX-AMT`.
  - 그 외 모든 코드: `E3`으로 거부 기록한다. (주의: 적수 `WS-ACCUM`과 `WS-LAST-DAY`는 **이미 갱신된 상태**로 남는다.)
- **R-22**: 모든 계좌를 처리한 뒤에도 `TXNIN`에 남은 거래가 있으면 모두 고아 거래(`E1`)로 `REJOUT`에 기록한다.

---

## 5. 연초 초기화 및 해지 계좌 처리

- **R-23**: 거래 처리가 끝난 뒤, `PRM-MM == 1`(1월)이면 `AC-YTD-INT = 0`으로 초기화한다.
- **R-24**: `AC-STATUS == "C"`(해지 계좌)이면 이자 계산(`4000-INTEREST`)과 수수료 계산(`5000-FEES`)을 모두 건너뛰고 즉시 출력 단계로 간다. (단, 1월이면 `AC-YTD-INT`는 이미 0으로 초기화되었다.)

---

## 6. 이자 및 세금 계산 (`4000-INTEREST`)

- **R-25**: 말일(실행일 `WS-RUN-DAY`)까지의 잔여 일수 적수를 더한다.
  - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
- **R-26**: `AC-STATUS == "H"`(보류/지급정지 계좌)이면 이자/세금 계산 및 반영을 모두 건너뛴다. 단, 이후 수수료 계산(`5000-FEES`)은 **정상 수행된다**.
- **R-27**: 마이너스 적수(`WS-ACCUM < 0`, 당좌대월 등):
  - `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (반올림 없이 **0 방향 버림(truncate)**, 소수 2자리)
  - 세금(`WS-TAX`)은 `0`으로 유지한다.
  - 금리(`WS-RATE`)는 갱신하지 않는다(이전 계좌 값 유지).
  - 이후 R-33(원장 반영)으로 건너뛴다.
- **R-28**: 양수 또는 0 적수(`WS-ACCUM >= 0`):
  - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
  - 평균 잔액 `WS-AVG = roundHalfUp(WS-ACCUM / WS-DAYS)` (정수, `PIC S9(9)`, COBOL `ROUNDED`는 절댓값 기준 사사오입 `HALF_UP`).
- **R-29**: 금리 조회(`4100-FIND-RATE`):
  - `RATE-TABLE`의 `1..RATE-CNT`를 **순서대로 전부** 검사한다.
  - `RE-TYPE[i] == AC-TYPE` 이고 `WS-AVG >= RE-MIN[i]`이면 `WS-RATE = RE-RATE[i]`로 덮어쓴다.
  - 멈추지 않고 끝까지 돌기 때문에 조건을 만족하는 **가장 마지막** 항목의 금리가 선택된다.
  - 하나도 만족하는 항목이 없으면 `WS-RATE`는 **직전 값 그대로 유지**된다(R-16 참조).
- **R-30**: 우대 금리(`4200-LOYALTY`):
  - 개설 연도(`AC-OPEN-YY`, 2자리)에 세기 윈도우를 적용한다:
    - `AC-OPEN-YY < 50`이면 `2000 + AC-OPEN-YY`
    - 그 외(`>= 50`)이면 `1900 + AC-OPEN-YY`
  - `WS-OPEN-DAY = dayNumber(YYYY, AC-OPEN-MM, AC-OPEN-DD)`
  - `WS-AGE = WS-RUN-DAY - WS-OPEN-DAY`
  - `AC-TYPE == "SV"` 이고 `WS-AGE > 1095`이면 `WS-RATE = WS-RATE + 0.0015`.
  - **주의**: 우대 금리도 `WS-RATE`에 직접 더해지므로, 다음 계좌가 금리 테이블에 매칭되지 않으면 우대 금리가 가산된 `WS-RATE`가 그대로 다음 계좌로 이어진다!
- **R-31**: 이자 계산:
  - 일일 금리 `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (소수 8자리, **절삭(truncate)**, `PIC 9V9(8)`).
  - `WS-INT = roundHalfUp(WS-ACCUM * WS-DAILY)` (소수 2자리, `PIC S9(7)V99`).
- **R-32**: 세금 계산:
  - `WS-TAX = WS-INT * 0.154` (소수 1자리, **절삭(truncate)**, `PIC 9(5)V9`).
  - `WS-TAX < 1`이면 `WS-TAX = 0`.
- **R-33**: 이자 및 세금 반영(`4000-POST`):
  - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
  - `AC-LAST-INT = WS-INT`
  - `AC-YTD-INT = AC-YTD-INT + WS-INT`. `AC-YTD-INT`의 자릿수(`S9(5)V99`, 최대 `±99999.99`)를 초과(SIZE ERROR)하면 `AC-YTD-INT` 값은 변경하지 않고 `WS-FLAG = "*"`로 설정한다.

---

## 7. 수수료 계산 (`5000-FEES`)

- **R-34**: 월 유지 수수료:
  - 조건: `AC-TYPE == "CK"` 이고 `PRM-FEE-SW == "Y"` 이고 `AC-BAL < 1000`. (이자/세금 반영 후 잔액 기준)
  - `WS-FEE = 7.50`.
  - 단, `AC-BAL < WS-FEE`이면 `WS-FEE = AC-BAL` (음수 잔액인 경우 `WS-FEE`도 음수 부호가 떨어져 `PIC 9(5)V99`에 절댓값으로 저장될 수 있음 — GnuCOBOL은 부호 없는 필드 이동 시 절댓값 취함).
  - `AC-BAL = AC-BAL - WS-FEE`.
- **R-35**: 초과 출금 수수료:
  - 조건: `AC-TYPE == "SV"` 이고 `WS-WD-CNT > 6`. (주석에는 "MORE THAN 5 PER MONTH"라고 되어 있으나 실제 코드는 `> 6` 즉 7회 이상부터 부과)
  - `WS-EXC-FEE = (WS-WD-CNT - 6) * 2.50` (`PIC 9(3)V99`).
  - `AC-BAL = AC-BAL - WS-EXC-FEE`.

---

## 8. 출력 및 합계 처리

- **R-36**: 계좌 처리 완료 후:
  - `ACCTOUT`에 갱신된 80바이트 `ACCT-REC`를 쓴다.
  - `WS-FEE = WS-FEE + WS-EXC-FEE` (보고서 표시용 합산).
  - `RPTOUT`에 90바이트 `RPT-DETAIL` 레코드를 쓴다.
  - 지점 합계 및 전체 합계에 각각 `1`(건수), `AC-BAL`(잔액), `WS-INT`(이자)를 누적한다.
    - **주의**: `AC-BAL`은 이자·세금·수수료가 모두 반영된 최종 잔액이다.
- **R-37**: `ACCTIN`과 남은 고아 `TXNIN` 처리가 모두 끝나면:
  - 마지막 지점의 `BRANCH` 합계 행을 `RPTOUT`에 쓴다.
    - **주의**: `ACCTIN`이 빈 파일(0건)이어도 `WS-PREV-BRANCH = LOW-VALUES(0x00000000)`인 상태로 `BRANCH` 합계 행을 1회 출력한다.
  - `TOTAL` 합계 행(`RL-BRANCH`는 공백 4자리)을 `RPTOUT`에 쓴다.
  - 모든 파일을 닫고 `RETURN-CODE`(0)로 종료한다.

---

## 9. 거부(REJOUT) 코드 정리

| 코드 | 발생 조건 | 비고 |
|---|---|---|
| `E1` | 고아 거래 (`TX-NO < AC-NO`, 또는 모든 계좌 종료 후 남은 거래) | |
| `E2` | `TX-AMT`가 숫자 9자리가 아님 | |
| `E3` | `TX-CODE`가 `D`, `W`, `R`, `F` 중 하나가 아님 | 적수는 이미 갱신됨 |
| `E4` | `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE` | |
| `E5` | 해지 계좌(`AC-STATUS == "C"`)에 대한 거래 | |
| `E6` | 입금(`D`) 시 `AC-BAL` overflow (`S9(9)V99` 초과) | 잔액 미변경, 적수는 이미 갱신됨 |
