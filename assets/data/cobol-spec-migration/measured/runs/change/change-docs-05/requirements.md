# INTPOST 요구사항 명세서

이 문서는 `original/INTPOST.cbl`의 모든 업무 규칙, 입출력 형식, 경계 조건, 예외/오류 처리 및 특이 동작(원본의 의도된/잠재적 버그 포함)을 빠짐없이 번호를 붙여 정의합니다. 원본을 보지 않고도 동일하게 동작하는 프로그램을 구현하는 것이 목표입니다.

---

## 1. 프로그램 개요 및 실행 규약

- **R-01 (실행 인자 및 파일 경로)**: 단일 폴더 경로를 인자로 받아 해당 폴더에서 입력 파일을 읽고 같은 폴더에 출력 파일을 생성한다.
  - 입력 파일 (4개): `PARMIN`, `RATEIN`, `ACCTIN`, `TXNIN`
  - 출력 파일 (3개): `ACCTOUT`, `REJOUT`, `RPTOUT`
- **R-02 (문자 인코딩 및 레코드 형식)**: 모든 파일은 줄바꿈 문자가 없는 고정 길이 레코드 파일이며, 문자 인코딩은 1바이트 `ISO-8859-1`이다.
- **R-03 (종료 코드)**: 종료 코드는 원본의 `RETURN-CODE`와 일치해야 한다.
  - 정상 종료: `0`
  - `PARMIN`이 비어 있음(EOF): `12` (출력 파일은 열었다가 닫히며 빈 파일로 남음)
  - 계좌번호 순서 오류(`AC-NO <= WS-PREV-NO`): `16` (그 시점까지 출력된 레코드는 유지하고 파일을 닫은 뒤 종료)
- **R-04 (화면 출력)**: 표준 출력(`DISPLAY`)은 비교 대상이 아니다. (원본은 계좌 순서 오류 시 `"INTPOST: ACCOUNT OUT OF SEQUENCE " AC-NO`를 출력함.)

---

## 2. 부호 있는 숫자(EBCDIC Overpunch) 규칙

- **R-05 (EBCDIC 존드 십진수 인코딩/디코딩)**: `PIC S9...` 필드는 마지막 바이트(최하위 자릿수)에 부호가 겹쳐 저장된다.
  - 양수 (`+0` ~ `+9`): `{`, `A`, `B`, `C`, `D`, `E`, `F`, `G`, `H`, `I`
  - 음수 (`-0` ~ `-9`): `}`, `J`, `K`, `L`, `M`, `N`, `O`, `P`, `Q`, `R`
  - 앞선 자릿수는 ASCII 숫자 `'0'` ~ `'9'`이다.
  - 값 `0`을 출력할 때는 양수 부호 `{`로 기록된다 (예: `0` -> 마지막 문자 `{`).
  - 부호 없는 숫자(`PIC 9...`)는 모든 자릿수가 `'0'` ~ `'9'`이다.

---

## 3. 파일 레코드 레이아웃

- **R-06 (`PARMIN` - 20바이트)**:
  - `1..8`: `PRM-RUN-DATE` (`PIC 9(8)`) — 기준일 `YYYYMMDD` (`PRM-YYYY`: 1..4, `PRM-MM`: 5..6, `PRM-DD`: 7..8)
  - `9..9`: `PRM-FEE-SW` (`PIC X`) — 계좌유지 수수료 적용 스위치 (`"Y"`일 때만 적용)
  - `10..20`: `FILLER` (`PIC X(11)`)
- **R-07 (`RATEIN` - 20바이트)**:
  - `1..2`: `RT-TYPE` (`PIC XX`) — 계좌 유형 (예: `"SV"`, `"CK"`)
  - `3..11`: `RT-MIN` (`PIC 9(9)`) — 최소 평균잔액 기준(정수)
  - `12..16`: `RT-RATE` (`PIC 9V9(4)`) — 연 이율 (소수점 4자리, 암시적 소수점)
  - `17..20`: `FILLER` (`PIC X(4)`)
- **R-08 (`ACCTIN` / `ACCTOUT` - 80바이트)**:
  - `1..8`: `AC-NO` (`PIC 9(8)`) — 계좌번호
  - `9..10`: `AC-TYPE` (`PIC XX`) — 계좌 유형
  - `11..14`: `AC-BRANCH` (`PIC X(4)`) — 지점 코드
  - `15..20`: `AC-OPEN` (`YYMMDD`, 각 `PIC 99`) — 개설일 (2자리 연도)
  - `21..31`: `AC-BAL` (`PIC S9(9)V99`) — 잔액 (EBCDIC 부호, 11바이트)
  - `32..40`: `AC-LAST-INT` (`PIC S9(7)V99`) — 직전 이자 (EBCDIC 부호, 9바이트)
  - `41..41`: `AC-STATUS` (`PIC X`) — 상태 (`"H"`: 지급보류/Held, `"C"`: 해지/Closed, 그 외: 정상)
  - `42..48`: `AC-YTD-INT` (`PIC S9(5)V99`) — 연누적 이자 (EBCDIC 부호, 7바이트)
  - `49..68`: `AC-NAME` (`PIC X(20)`) — 예금주명
  - `69..80`: `FILLER` (`PIC X(12)`) — 원본 그대로 보존
- **R-09 (`TXNIN` - 40바이트)**:
  - `1..8`: `TX-NO` (`PIC 9(8)`) — 계좌번호
  - `9..16`: `TX-DATE` (`PIC 9(8)`) — 거래일 `YYYYMMDD`
  - `17..17`: `TX-CODE` (`PIC X`) — 거래 코드 (`"D"`, `"W"`, `"R"`, `"F"`, 기타)
  - `18..26`: `TX-AMT` (`PIC 9(7)V99`) — 거래 금액
  - `27..40`: `TX-MEMO` (`PIC X(14)`) — 적요
- **R-10 (`REJOUT` - 50바이트)**:
  - `1..4`: `RJ-SEQ` (`PIC 9(4)`) — 거부 일련번호 (`1`부터 증가, 4자리 초과 시 상위 자릿수 절단)
  - `5..6`: `RJ-CODE` (`PIC XX`) — 거부 코드 (`E1`~`E6`)
  - `7..46`: `RJ-TXN` (`PIC X(40)`) — 원본 거래 레코드 40바이트 그대로
  - `47..50`: `FILLER` (`PIC X(4)`) — 공백 4바이트
- **R-11 (`RPTOUT` - 90바이트)**:
  - 상세 행 (`RPT-DETAIL`)과 합계 행 (`RPT-TOTAL`) 두 종류가 있으며, 상세한 편집 형식은 `docs/design.md`의 보고서 레이아웃을 따른다.

---

## 4. 초기화 규칙

- **R-12 (파라미터 읽기)**: `PARMIN`의 첫 레코드만 읽는다. EOF이면 `RETURN-CODE = 12`로 즉시 종료한다.
- **R-13 (금리표 적재)**: `RATEIN`에서 최대 **12건**까지 읽는다. 12건을 초과하는 레코드는 무시된다.
- **R-14 (기준일 및 시작일 계산)**:
  - `WS-RUN-DAY`: `PRM-RUN-DATE`의 일수 번호(Day Number).
  - `WS-YEAR-DAYS`: 기준년도를 `4`로 나눈 나머지가 `0`이면 `366`, 아니면 `365`. (100년/400년 그레고리력 예외는 적용하지 않는다.)
  - `WS-START-DATE`: `PRM-RUN-DATE`의 일(DD)을 `01`로 바꾼 날짜.
  - `WS-START-DAY`: `WS-START-DATE`의 일수 번호.
- **R-15 (일수 번호 `7000-DAY-NUMBER` 계산)**:
  - 연도 `Y`를 4로 나눈 몫 `Q = floor(Y / 4)`, 나머지 `R = Y % 4`.
  - 월별 누적 일수 테이블 `CUM-DAY` (1~12월): `0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334`.
  - `DAYNO = Y * 365 + Q + CUM-DAY(MM) + DD`.
  - 만약 `R == 0`이고 `MM < 3`이면 `DAYNO = DAYNO - 1`.
  - 참고: 100년/400년 예외가 없으므로 1900년 등도 윤년으로 취급된다.

---

## 5. 계좌 처리 및 거래 매칭 규칙

- **R-16 (계좌 순서 검증)**: `AC-NO <= WS-PREV-NO`이면 `RETURN-CODE = 16`으로 즉시 종료한다. (`WS-PREV-NO` 초기값은 `0`이므로 계좌번호 `00000000`도 오류 처리된다.)
- **R-17 (지점 소계 출력)**: `AC-BRANCH`가 직전 계좌의 지점(`WS-PREV-BRANCH`)과 다를 때, 직전 지점이 `LOW-VALUES`(최초 계좌)가 아니면 `BRANCH` 소계 행을 `RPTOUT`에 출력하고 지점 누계를 0으로 초기화한다.
- **R-18 (계좌별 초기화)**:
  - `WS-ACCUM`, `WS-WD-CNT`, `WS-INT`, `WS-TAX`, `WS-FEE`, `WS-EXC-FEE`를 모두 `0`으로 초기화한다.
  - `WS-FLAG`를 공백(`' '`)으로 초기화한다.
  - `WS-LAST-DAY`를 `WS-START-DAY`로 초기화한다.
  - **중요 특이 동작 (R-18a)**: `WS-RATE`는 계좌 시작 시 `0`으로 **초기화되지 않는다!** 따라서 현재 계좌에 대해 금리표(`4100-FIND-RATE`)에서 매칭되는 항목이 없으면 **직전 계좌의 `WS-RATE` 값(우대금리 가산분 포함)이 그대로 남아 사용된다.**
- **R-19 (고아 거래 처리 `2500-ORPHAN`)**:
  - 현재 계좌 처리 전 `TX-NO < AC-NO`인 모든 거래는 거부 코드 `E1`으로 `REJOUT`에 기록한다.
  - 모든 계좌 처리가 끝난 뒤 남은 모든 거래(`TXN-EOF` 전까지)도 거부 코드 `E1`으로 `REJOUT`에 기록한다.
- **R-20 (거래 검증 및 우선순위)**: `TX-NO == AC-NO`인 거래에 대해 아래 순서로 검증한다. 먼저 걸리는 거부 코드 하나만 기록하고 다음 거래로 넘어간다.
  1. `TX-AMT`가 숫자가 아님(`NOT NUMERIC`, 9바이트가 모두 `'0'..'9'`가 아님): 거부 코드 `E2`
  2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`: 거부 코드 `E4`
  3. 계좌 상태가 해지(`AC-CLOSED`, `AC-STATUS == "C"`): 거부 코드 `E5`
  4. (아래 거래 반영 단계에서) 입금(`D`) 시 `AC-BAL` 넘침(`ON SIZE ERROR`): 거부 코드 `E6`
  5. (아래 거래 반영 단계에서) 알 수 없는 `TX-CODE`: 거부 코드 `E3`
- **R-21 (거래 적수 계산 및 잔액 반영)**:
  - 위 1~3번 검증을 통과한 거래는 `TX-CODE` 유효성 검사 전에 먼저 적수를 누적한다:
    - `WS-TXN-DAY = DAYNO(TX-DATE)`
    - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
    - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
    - `WS-LAST-DAY = WS-TXN-DAY`
  - `TX-CODE`별 처리:
    - `"D"` (입금): `AC-BAL += TX-AMT`. 넘침 발생 시 `AC-BAL`은 변경하지 않고(COBOL `ON SIZE ERROR` 동작) 거부 코드 `E6` 기록.
    - `"W"` (출금): `AC-BAL -= TX-AMT`, `WS-WD-CNT += 1` (2자리 `PIC 99`이므로 `99 + 1`은 `0`으로 랩어라운드됨).
    - `"R"` (취소/반환): `AC-BAL += TX-AMT`, `WS-WD-CNT -= 1` (2자리 `PIC 99`이므로 `0 - 1`은 절댓값/부호 절단 규칙에 따라 `1`이 됨 — GnuCOBOL unsigned `PIC 99` 동작 확인 필요).
    - `"F"` (수수료): `AC-BAL -= TX-AMT`.
    - 그 외: 거부 코드 `E3` 기록 (단, 위에서 누적된 `WS-ACCUM`과 `WS-LAST-DAY`는 되돌리지 않는다!).
- **R-22 (1월 연누적 이자 초기화)**:
  - `PRM-MM == 1`이면 `AC-YTD-INT`를 `0`으로 초기화한다. (해지 계좌 여부와 무관하게 수행됨.)
- **R-23 (해지 계좌 스킵)**:
  - `AC-STATUS == "C"`이면 이자 및 수수료 계산(`4000-INTEREST`, `5000-FEES`)을 건너뛰고 바로 출력(`2000-WRITE`)으로 이동한다.

---

## 6. 이자 및 세금 계산 규칙

- **R-24 (잔여 기간 적수 누적)**:
  - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
- **R-25 (지급보류 계좌)**:
  - `AC-STATUS == "H"`이면 이자/세금/수수료는 모두 `0`은 아니더라도 `4000-INTEREST`를 즉시 종료하고 `5000-FEES`는 그대로 실행한다. (`WS-INT`, `WS-TAX`는 `0`, `AC-LAST-INT`와 `AC-YTD-INT`는 변경되지 않음.)
- **R-26 (마이너스 적수 / 당좌차월 이자)**:
  - `WS-ACCUM < 0`이면:
    - `WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS` (반올림 없음, 소수점 둘째 자리 미만 절단)
    - `WS-TAX`는 `0` 유지.
    - 금리 조회 및 우대금리 가산은 건너뛰고 바로 반영(`4000-POST`)으로 이동한다.
- **R-27 (정상 적수 이자)**:
  - `WS-ACCUM >= 0`이면:
    - `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
    - `WS-AVG = ROUND(WS-ACCUM / WS-DAYS)` (정수 반올림, `PIC S9(9)`)
    - 금리 조회 (`4100-FIND-RATE`): 금리표 `1..RATE-CNT` 순서대로 순회하며 `RE-TYPE == AC-TYPE`이고 `WS-AVG >= RE-MIN`이면 `WS-RATE = RE-RATE`로 덮어쓴다. (마지막으로 만족하는 항목이 최종 적용됨. 만족하는 항목이 없으면 이전 계좌의 `WS-RATE` 유지!)
    - 우대금리 (`4200-LOYALTY`):
      - 2자리 연도 `AC-OPEN-YY`의 세기(century) 변환: `< 50`이면 `2000 + AC-OPEN-YY`, `>= 50`이면 `1900 + AC-OPEN-YY`.
      - `WS-AGE = WS-RUN-DAY - DAYNO(개설일)`.
      - `AC-TYPE == "SV"`이고 `WS-AGE > 1095`이면 `WS-RATE += 0.0015`.
    - 일 이율 계산: `WS-DAILY = WS-RATE / WS-YEAR-DAYS` (`PIC 9V9(8)`, 소수점 8자리 미만 절단).
    - 이자 계산: `WS-INT = ROUND(WS-ACCUM * WS-DAILY)` (`PIC S9(7)V99`, 소수점 2자리 반올림).
    - 세금 계산: `WS-TAX = WS-INT * 0.154` (`PIC 9(5)V9`, 소수점 1자리 미만 절단).
    - 최소 세금 절사: `WS-TAX < 1`이면 `WS-TAX = 0`.
- **R-28 (이자/세금 반영 `4000-POST`)**:
  - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
  - `AC-LAST-INT = WS-INT`
  - `AC-YTD-INT += WS-INT`. 넘침(`ON SIZE ERROR`, 즉 결과가 `[-99999.99, +99999.99]` 범위를 벗어남) 발생 시 `AC-YTD-INT`는 변경하지 않고 `WS-FLAG = "*"`로 설정한다.

---

## 7. 수수료 계산 규칙

- **R-29 (계좌유지 수수료)**:
  - `AC-TYPE == "CK"`이고 `PRM-FEE-SW == "Y"`이고 `AC-BAL < 1000`이면:
    - 기본 수수료 `WS-FEE = 7.50`.
    - 만약 `AC-BAL < WS-FEE`이면 `WS-FEE = AC-BAL`. (단, `AC-BAL`이 음수일 때 `WS-FEE`가 `PIC 9(5)V99` 부호 없는 필드이므로 절댓값이 저장될 수 있음 — 구현 시 주의.)
    - `AC-BAL -= WS-FEE`.
- **R-30 (초과 출금 수수료)**:
  - `AC-TYPE == "SV"`이고 `WS-WD-CNT > 8`이면:
    - `WS-EXC-FEE = (WS-WD-CNT - 8) * 3.00`
    - `AC-BAL -= WS-EXC-FEE`.
  - 보고서 출력 시 `RD-FEE`에는 `WS-FEE + WS-EXC-FEE`가 기록된다.

---

## 8. 출력 및 합계 규칙

- **R-31 (계좌별 출력 `2000-WRITE`)**:
  - `ACCTOUT`에 갱신된 `ACCT-REC` (80바이트)를 쓴다.
  - `RPTOUT`에 `RPT-DETAIL` (90바이트)를 쓴다.
  - 지점 소계(`BR-*`) 및 총계(`GT-*`)에 계수 `+1`, 잔액 `+AC-BAL`, 이자 `+WS-INT`를 각각 누적한다.
- **R-32 (종료 전 마무리)**:
  - 모든 계좌 처리 후 남은 고아 거래를 `E1`으로 거부 처리한다.
  - 마지막 지점의 `BRANCH` 소계 행을 `RPTOUT`에 출력한다. (단, 계좌가 0건이어도 `WS-PREV-BRANCH = LOW-VALUES`인 상태로 `BRANCH` 행이 출력된다.)
  - `TOTAL` 총계 행을 `RPTOUT`에 출력한다.
  - 모든 파일을 닫고 `RETURN-CODE = 0`으로 종료한다.
