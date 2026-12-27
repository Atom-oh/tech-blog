# 작업: 문서만 보고 INTPOST를 Java로 만들기

INTPOST는 매달 예금 이자를 계산해 계좌에 반영하는 COBOL 배치 프로그램입니다. 원본 소스는 여기 없습니다. `docs/`에 있는 요구사항과 설계 문서만 보고 같은 일을 하는 Java 프로그램을 만드세요.

## 목표

같은 입력 파일을 넣으면 **출력 파일이 원본과 한 바이트도 다르지 않아야** 합니다. 원본의 동작이 이상해 보여도 고치지 말고 문서에 적힌 그대로 만드세요. 채점에는 `sample/`에 없는 다른 입력도 씁니다. 원본은 여기서 실행할 수 없습니다.

## 실행 방법

- 소스는 `src/`에 두고, 시작 클래스는 패키지 없는 `Intpost`입니다. Java 21 표준 라이브러리만 씁니다.
- `java -cp out Intpost 폴더`로 실행합니다. 폴더 하나에서 읽고 같은 폴더에 씁니다.
- 읽는 파일: `PARMIN`, `RATEIN`, `ACCTIN`, `TXNIN`. 쓰는 파일: `ACCTOUT`, `REJOUT`, `RPTOUT`.
- 종료 코드는 원본의 `RETURN-CODE`와 같아야 합니다.
- 화면 출력(DISPLAY)은 비교하지 않습니다.

## 파일 형식

- 모든 파일은 고정 길이 레코드이고 줄바꿈이 없습니다. 글자는 한 바이트(ISO-8859-1)입니다.
- 원본은 GnuCOBOL 3.2에서 `cobc -x -std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic`로 컴파일합니다. 부호가 있는 숫자(`PIC S9...`)는 마지막 글자에 부호가 겹쳐 있습니다. `{`, `A`~`I`는 +0~+9이고 `}`, `J`~`R`은 -0~-9입니다.

## 확인

`./check.sh`는 컴파일한 뒤 `sample/`의 입력으로 실행해 `sample/expected/`와 비교합니다.
