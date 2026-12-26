# INTPOST 요구사항 명세서

본 문서는 `original/INTPOST.cbl`의 모든 업무 규칙, 입력/출력 조건, 경계 조건 및 오류/예외 동작(원본의 특이 동작 포함)을 번호를 붙여 정리한 명세서이다. 원본의 동작이 비직관적이거나 버그처럼 보이더라도 **동일한 바이트 출력을 재현**하기 위해 그대로 기술한다.

---

## 1. 입출력 파일 및 실행 규칙

- **REQ-01 (실행 환경 및 인자)**  
  프로그램은 명령행 인자로 받은 단일 폴더 경로에서 입력 파일 4개를 읽고, 같은 폴더에 출력 파일 3개를 생성한다.
  - 입력: `PARMIN`, `RATEIN`, `ACCTIN`, `TXNIN`
  - 출력: `ACCTOUT`, `REJOUT`, `RPTOUT`
- **REQ-02 (인코딩 및 레코드 형식)**  
  모든 파일은 1바이트 문자(ISO-8859-1) 고정 길이 레코드이며 줄바꿈 문자가 없다.
  - `PARMIN`: 20바이트
  - `RATEIN`: 20바이트
  - `ACCTIN` / `ACCTOUT`: 80바이트
  - `TXNIN`: 40바이트
  - `REJOUT`: 50바이트
  - `RPTOUT`: 90바이트
- **REQ-03 (부호 있는 숫자 표현)**  
  COBOL `PIC S9...` 필드는 `-fsign=ebcdic` 규칙에 따라 **마지막 1바이트**에 부호가 겹쳐 저장된다.
  - 양수/0: `{` (+0), `A` (+1), `B` (+2), `C` (+3), `D` (+4), `E` (+5), `F` (+6), `G` (+7), `H` (+8), `I` (+9)
  - 음수/0: `}` (-0), `J` (-1), `K` (-2), `L` (-3), `M` (-4), `N` (-5), `O` (-6), `P` (-7), `Q` (-8), `R` (-9)
- **REQ-04 (종료 코드)**  
  - 정상 종료: `0`
  - `PARMIN`이 비어 첫 읽기에서 EOF 발생: `12` (출력 파일을 닫고 즉시 종료)
  - 계좌번호(`AC-NO`)가 이전 계좌번호(`WS-PREV-NO`) 이하(오름차순 위반 또는 중복): `16` (출력 파일을 닫고 즉시 종료, 지점 합계 및 총계 미출력)

---

## 2. 초기화 및 금리 테이블 적재

- **REQ-05 (파라미터 읽기)**  
  `PARMIN`에서 첫 레코드 1건만 읽는다.
  - `PRM-RUN-DATE` (YYYYMMDD, 8자리)
  - `PRM-FEE-SW` (1자리 문자, `"Y"`일 때만 당좌예금 잔액 부족 수수료 부과)
- **REQ-06 (기준일 및 시작일 계산)**  
  - 기준일 `PRM-RUN-DATE`를 일련번호(`WS-RUN-DAY`)로 변환한다.
  - 연도 일수(`WS-YEAR-DAYS`): `PRM-YYYY mod 4 == 0`이면 `366`, 아니면 `365`. (100/400년 윤년 예외 미적용)
  - 월 시작일(`WS-START-DATE`): `PRM-RUN-DATE`의 일(DD)을 `01`로 바꾼 날짜.
  - 월 시작일 일련번호(`WS-START-DAY`): `WS-START-DATE`를 일련번호로 변환한 값.
- **REQ-07 (금리 테이블 적재)**  
  `RATEIN`을 EOF까지 읽되, **최대 12건까지만** 순서대로 테이블에 저장한다. 13건째 이후는 무시한다.

---

## 3. 계좌 처리 및 거래 매칭

- **REQ-08 (계좌 순차 검사)**  
  `WS-PREV-NO`의 초기값은 `0`이다. 각 계좌를 읽을 때 `AC-NO <= WS-PREV-NO`이면 `RETURN-CODE = 16`으로 즉시 종료한다.
- **REQ-09 (지점 소계 출력 시점)**  
  `WS-PREV-BRANCH`의 초기값은 `LOW-VALUES`(0x00 4바이트)이다. `AC-BRANCH != WS-PREV-BRANCH`일 때, `WS-PREV-BRANCH != LOW-VALUES`이면 직전 지점의 소계 레코드를 `RPTOUT`에 출력하고 지점 누계를 초기화한다. 이후 `WS-PREV-BRANCH`를 현재 `AC-BRANCH`로 갱신한다.
- **REQ-10 (계좌별 초기화 항목 및 미초기화 주의)**  
  새 계좌 시작 시 다음 항목만 초기화한다.
  - `WS-ACCUM = 0`, `WS-WD-CNT = 0`, `WS-INT = 0`, `WS-TAX = 0`, `WS-FEE = 0`, `WS-EXC-FEE = 0`
  - `WS-FLAG = " "` (공백 1자)
  - `WS-LAST-DAY = WS-START-DAY`
  - **중요 (원본 특이 동작)**: `WS-RATE`는 **계좌마다 초기화하지 않는다.** 프로그램 시작 시 `0`이며, 이후 금리가 매칭된 경우에만 갱신되고 그렇지 않으면 직전 계좌의 값이 그대로 유지된다.
- **REQ-11 (고아 거래 처리 - `E1`)**  
  거래 파일에서 `TX-NO < AC-NO`인 거래는 모두 오류 코드 `"E1"`으로 거절(`REJOUT` 기록)하고 다음 거래를 읽는다. 모든 계좌 처리가 끝난 뒤 남은 거래(`TX-NO > 마지막 AC-NO`)도 모두 `"E1"`으로 거절한다.
- **REQ-12 (1월 연누적 이자 초기화)**  
  해당 계좌의 거래 처리를 마친 뒤 `PRM-MM == 1`이면 `AC-YTD-INT`를 `0`으로 초기화한다. (해지 계좌도 포함)
- **REQ-13 (해지 계좌 `AC-STATUS = "C"`)**  
  해지 계좌도 거래 매칭 및 거래 검증(`E2`, `E4`, `E5`)은 수행한다. 이후 1월이면 `AC-YTD-INT`를 0으로 초기화한 뒤 **이자 계산과 수수료 부과를 건너뛰고** 바로 출력 단계로 이동한다. (`ACCTOUT`, `RPTOUT` 출력 및 지점/전체 합계에는 포함된다.)
  - 이때 `RD-RATE`에는 직전 계좌에서 남은 `WS-RATE`가 그대로 출력된다.

---

## 4. 거래 처리 및 거절 코드 규칙

각 계좌와 `TX-NO == AC-NO`인 거래를 순서대로 처리한다.

- **REQ-14 (거래 검증 순서)**  
  아래 순서대로 검사하며, 걸리면 즉시 `REJOUT`에 기록하고 다음 거래로 넘어간다(잔액 및 적수 미변경).
  1. `TX-AMT`가 유효한 숫자가 아니면 오류 코드 `"E2"`.
  2. `TX-DATE < WS-START-DATE` 또는 `TX-DATE > PRM-RUN-DATE`이면 오류 코드 `"E4"`.
  3. 계좌 상태가 해지(`AC-STATUS == "C"`)이면 오류 코드 `"E5"`.
- **REQ-15 (적수 누적 시점)**  
  REQ-14를 통과한 거래는 `TX-CODE`를 평가하기 **전에** 먼저 적수를 누적한다.
  - `WS-TXN-DAY = dayNumber(TX-DATE)`
  - `WS-DAYS = WS-TXN-DAY - WS-LAST-DAY`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
  - `WS-LAST-DAY = WS-TXN-DAY`
  - 따라서 아래 `"E3"` 또는 `"E6"` 거절이 발생해도 적수와 `WS-LAST-DAY`는 이미 갱신된 상태가 유지된다.
- **REQ-16 (거래 코드별 처리)**  
  - `"D"` (입금): `AC-BAL += TX-AMT`. 만약 `PIC S9(9)V99` 범위를 넘치면(`ON SIZE ERROR`) 잔액을 변경하지 않고 `"E6"`으로 거절한다.
  - `"W"` (출금): `AC-BAL -= TX-AMT`, `WS-WD-CNT += 1`.
  - `"R"` (취소/반환): `AC-BAL += TX-AMT`, `WS-WD-CNT -= 1`. (부호 없는 1자리 `PIC 9`이므로 `0 - 1`은 음수가 아니라 절댓값/모듈로 동작에 주의)
  - `"F"` (수수료 출금): `AC-BAL -= TX-AMT`. (`WS-WD-CNT` 변경 없음)
  - 그 외 코드: `"E3"`으로 거절한다.
- **REQ-17 (거절 레코드 형식)**  
  `REJOUT`에 50바이트 고정 길이 레코드를 쓴다.
  - 1~4: `RJ-SEQ` (1부터 증가하는 4자리 0-채움 일련번호)
  - 5~6: `RJ-CODE` (`"E1"`~`"E6"`)
  - 7~46: `RJ-TXN` (원본 거래 레코드 40바이트 그대로)
  - 47~50: 공백 4바이트

---

## 5. 이자 및 세금 계산

- **REQ-18 (기말 적수 누적)**  
  해지 계좌가 아닌 경우 먼저 기말까지 적수를 누적한다. (기준일 당일 포함)
  - `WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1`
  - `WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS`
- **REQ-19 (지급정지 계좌 `AC-STATUS = "H"`)**  
  REQ-18로 적수만 누적한 뒤, 이자 계산·세금 계산·`AC-BAL`/`AC-LAST-INT`/`AC-YTD-INT` 갱신을 모두 건너뛴다. 단, **수수료 계산(`5000-FEES`)은 수행한다.**
- **REQ-20 (음수 적수 / 당좌차월 이자)**  
  `WS-ACCUM < 0`이면:
  - `WS-INT = trunc(WS-ACCUM * 0.18 / WS-YEAR-DAYS, 2자리)` (0 방향 절사, 반올림 없음)
  - `WS-TAX = 0`
  - 금리 조회와 장기거래 우대금리 적용을 건너뛴다. (`WS-RATE`는 직전 계좌 값 유지)
- **REQ-21 (양수/0 적수 이자)**  
  `WS-ACCUM >= 0`이면:
  1. `WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1`
  2. `WS-AVG = round_half_away_from_zero(WS-ACCUM / WS-DAYS, 정수)`
  3. **금리 조회**: 금리 테이블을 인덱스 1부터 `RATE-CNT`까지 순서대로 훑어, `RE-TYPE == AC-TYPE`이고 `WS-AVG >= RE-MIN`인 행을 만날 때마다 `WS-RATE = RE-RATE`로 덮어쓴다. (**파일 내 마지막 매칭 행이 최종 적용됨.** 일치 행이 없으면 직전 계좌의 `WS-RATE` 유지.)
  4. **장기거래 우대금리**: 개설연도(`AC-OPEN-YY`)에 2자리 세기 윈도우를 적용한다.
     - `AC-OPEN-YY < 50`이면 `2000 + AC-OPEN-YY`
     - `AC-OPEN-YY >= 50`이면 `1900 + AC-OPEN-YY`
     - `WS-AGE = WS-RUN-DAY - dayNumber(openDate)`
     - `AC-TYPE == "SV"`이고 `WS-AGE > 1095`이면 `WS-RATE += 0.0015`.
  5. **일 이율**: `WS-DAILY = trunc(WS-RATE / WS-YEAR-DAYS, 8자리)` (0 방향 절사, 반올림 없음)
  6. **이자**: `WS-INT = round_half_away_from_zero(WS-ACCUM * WS-DAILY, 2자리)`
  7. **세금**: `WS-TAX = trunc(WS-INT * 0.154, 1자리)` (0 방향 절사, 반올림 없음)
  8. **최소 세금 면제**: `WS-TAX < 1`이면 `WS-TAX = 0`.
- **REQ-22 (이자 반영 및 연누적 넘침 플래그)**  
  - `AC-BAL = AC-BAL + WS-INT - WS-TAX`
  - `AC-LAST-INT = WS-INT`
  - `AC-YTD-INT += WS-INT`. 만약 `PIC S9(5)V99` 범위를 넘치면(`ON SIZE ERROR`) `AC-YTD-INT`는 변경하지 않고 `WS-FLAG = "*"`로 설정한다.

---

## 6. 수수료 계산

- **REQ-23 (당좌예금 잔액 부족 수수료)**  
  `AC-TYPE == "CK"`, `PRM-FEE-SW == "Y"`, `AC-BAL < 1000`을 모두 만족하면:
  - `WS-FEE = 7.50`
  - 단, `AC-BAL < WS-FEE`이면 `WS-FEE = AC-BAL` (부호 없는 `PIC 9(5)V99` 저장)
  - `AC-BAL -= WS-FEE`
- **REQ-24 (저축예금 초과 출금 수수료)**  
  원본 주석에는 "월 5회 초과"로 적혀 있으나 실제 코드는 **6회 초과**이다.
  - `AC-TYPE == "SV"`이고 `WS-WD-CNT > 6`이면:
    - `WS-EXC-FEE = (WS-WD-CNT - 6) * 2.50`
    - `AC-BAL -= WS-EXC-FEE`
- **REQ-25 (보고서 수수료 합산)**  
  명세서 출력 시 `WS-FEE = WS-FEE + WS-EXC-FEE`를 계산해 `RD-FEE`에 출력한다.

---

## 7. 출력 및 합계

- **REQ-26 (계좌 마스터 및 상세 명세 출력)**  
  모든 계좌(해지·정지 포함)에 대해 `ACCTOUT`(80바이트)과 `RPTOUT` 상세행(90바이트)을 출력한다.
- **REQ-27 (지점 및 전체 합계)**  
  - 계좌 1건마다 `BR-CNT`/`GT-CNT`에 `+1`, `BR-BAL`/`GT-BAL`에 `+AC-BAL`, `BR-INT`/`GT-INT`에 `+WS-INT`를 더한다.
  - 계좌 루프 종료 후 남은 고아 거래를 모두 처리한 뒤, **무조건** `BRANCH` 소계 1줄을 출력하고 이어서 `TOTAL` 총계 1줄을 출력한다. (입력 계좌가 0건이어도 두 줄 모두 출력된다.)
