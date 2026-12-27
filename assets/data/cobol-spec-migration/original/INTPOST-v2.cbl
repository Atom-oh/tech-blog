       IDENTIFICATION DIVISION.
       PROGRAM-ID. INTPOST.
      *****************************************************************
      * MONTHLY DEPOSIT INTEREST POSTING                              *
      * MATCHES SORTED TRANSACTIONS TO THE ACCOUNT MASTER, POSTS      *
      * INTEREST, TAX AND FEES, AND WRITES THE NEW MASTER.            *
      *   88-03  FIRST VERSION                                        *
      *   94-11  EXCESS WITHDRAWAL FEE, MORE THAN 5 PER MONTH         *
      *   98-07  CENTURY WINDOW FOR OPEN DATE                         *
      *   03-02  LOYALTY RATE FOR SAVINGS                             *
      *****************************************************************
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT PARM-FILE   ASSIGN TO "PARMIN"
               ORGANIZATION IS SEQUENTIAL.
           SELECT RATE-FILE   ASSIGN TO "RATEIN"
               ORGANIZATION IS SEQUENTIAL.
           SELECT ACCT-FILE   ASSIGN TO "ACCTIN"
               ORGANIZATION IS SEQUENTIAL.
           SELECT TXN-FILE    ASSIGN TO "TXNIN"
               ORGANIZATION IS SEQUENTIAL.
           SELECT NEW-FILE    ASSIGN TO "ACCTOUT"
               ORGANIZATION IS SEQUENTIAL.
           SELECT REJ-FILE    ASSIGN TO "REJOUT"
               ORGANIZATION IS SEQUENTIAL.
           SELECT RPT-FILE    ASSIGN TO "RPTOUT"
               ORGANIZATION IS SEQUENTIAL.
       DATA DIVISION.
       FILE SECTION.
       FD  PARM-FILE RECORD CONTAINS 20 CHARACTERS.
       01  PARM-REC.
           05  PRM-RUN-DATE        PIC 9(8).
           05  PRM-RUN-DATE-R REDEFINES PRM-RUN-DATE.
               10  PRM-YYYY        PIC 9(4).
               10  PRM-MM          PIC 99.
               10  PRM-DD          PIC 99.
           05  PRM-FEE-SW          PIC X.
           05  FILLER              PIC X(11).
       FD  RATE-FILE RECORD CONTAINS 20 CHARACTERS.
       01  RATE-REC.
           05  RT-TYPE             PIC XX.
           05  RT-MIN              PIC 9(9).
           05  RT-RATE             PIC 9V9(4).
           05  FILLER              PIC X(4).
       FD  ACCT-FILE RECORD CONTAINS 80 CHARACTERS.
       01  ACCT-REC.
           05  AC-NO               PIC 9(8).
           05  AC-TYPE             PIC XX.
           05  AC-BRANCH           PIC X(4).
           05  AC-OPEN.
               10  AC-OPEN-YY      PIC 99.
               10  AC-OPEN-MM      PIC 99.
               10  AC-OPEN-DD      PIC 99.
           05  AC-BAL              PIC S9(9)V99.
           05  AC-LAST-INT         PIC S9(7)V99.
           05  AC-STATUS           PIC X.
               88  AC-HELD                   VALUE "H".
               88  AC-CLOSED                 VALUE "C".
           05  AC-YTD-INT          PIC S9(5)V99.
           05  AC-NAME             PIC X(20).
           05  FILLER              PIC X(12).
       FD  TXN-FILE RECORD CONTAINS 40 CHARACTERS.
       01  TXN-REC.
           05  TX-NO               PIC 9(8).
           05  TX-DATE             PIC 9(8).
           05  TX-CODE             PIC X.
           05  TX-AMT              PIC 9(7)V99.
           05  TX-MEMO             PIC X(14).
       FD  NEW-FILE RECORD CONTAINS 80 CHARACTERS.
       01  NEW-REC                 PIC X(80).
       FD  REJ-FILE RECORD CONTAINS 50 CHARACTERS.
       01  REJ-REC.
           05  RJ-SEQ              PIC 9(4).
           05  RJ-CODE             PIC XX.
           05  RJ-TXN              PIC X(40).
           05  FILLER              PIC X(4).
       FD  RPT-FILE RECORD CONTAINS 90 CHARACTERS.
       01  RPT-REC                 PIC X(90).
       WORKING-STORAGE SECTION.
       01  SWITCHES.
           05  ACCT-SW             PIC X       VALUE "N".
               88  ACCT-EOF                    VALUE "Y".
           05  TXN-SW              PIC X       VALUE "N".
               88  TXN-EOF                     VALUE "Y".
           05  RATE-SW             PIC X       VALUE "N".
               88  RATE-EOF                    VALUE "Y".
       01  RATE-TABLE.
           05  RATE-CNT            PIC 99      VALUE ZERO.
           05  RATE-ENT OCCURS 12 TIMES.
               10  RE-TYPE         PIC XX.
               10  RE-MIN          PIC 9(9).
               10  RE-RATE         PIC 9V9(4).
       01  CUM-DAYS-X.
           05  FILLER              PIC X(18)
                                   VALUE "000031059090120151".
           05  FILLER              PIC X(18)
                                   VALUE "181212243273304334".
       01  CUM-DAYS REDEFINES CUM-DAYS-X.
           05  CUM-DAY OCCURS 12 TIMES PIC 9(3).
       01  DATE-WORK.
           05  DW-DATE             PIC 9(8).
           05  DW-DATE-R REDEFINES DW-DATE.
               10  DW-YYYY         PIC 9(4).
               10  DW-MM           PIC 99.
               10  DW-DD           PIC 99.
           05  DW-DAYNO            PIC 9(7)    COMP-3.
           05  DW-QUOT             PIC 9(4)    COMP.
           05  DW-REM              PIC 9(4)    COMP.
       01  WORK-AREAS.
           05  WS-SUB              PIC 99      COMP.
           05  WS-PREV-NO          PIC 9(8)    VALUE ZERO.
           05  WS-PREV-BRANCH      PIC X(4)    VALUE LOW-VALUES.
           05  WS-START-DATE       PIC 9(8).
           05  WS-START-DAY        PIC 9(7)    COMP-3.
           05  WS-RUN-DAY          PIC 9(7)    COMP-3.
           05  WS-TXN-DAY          PIC 9(7)    COMP-3.
           05  WS-LAST-DAY         PIC 9(7)    COMP-3.
           05  WS-OPEN-DAY         PIC 9(7)    COMP-3.
           05  WS-YEAR-DAYS        PIC 9(3).
           05  WS-DAYS             PIC 9(3).
           05  WS-AGE              PIC S9(7)   COMP-3.
           05  WS-WD-CNT           PIC 99.
           05  WS-RATE             PIC 9V9(4)  VALUE ZERO.
           05  WS-DAILY            PIC 9V9(8).
           05  WS-ACCUM            PIC S9(12)V99 COMP-3.
           05  WS-AVG              PIC S9(9).
           05  WS-INT              PIC S9(7)V99.
           05  WS-TAX              PIC 9(5)V9.
           05  WS-FEE              PIC 9(5)V99.
           05  WS-EXC-FEE          PIC 9(3)V99.
           05  WS-REJ-CODE         PIC XX.
           05  WS-REJ-SEQ          PIC 9(4)    VALUE ZERO.
           05  WS-FLAG             PIC X.
       01  TOTALS.
           05  BR-CNT              PIC 9(3)    VALUE ZERO.
           05  BR-BAL              PIC S9(11)V99 VALUE ZERO.
           05  BR-INT              PIC S9(9)V99  VALUE ZERO.
           05  GT-CNT              PIC 9(5)    VALUE ZERO.
           05  GT-BAL              PIC S9(11)V99 VALUE ZERO.
           05  GT-INT              PIC S9(9)V99  VALUE ZERO.
       01  RPT-DETAIL.
           05  RD-NO               PIC 9(8).
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-NAME             PIC X(12).
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-BAL              PIC Z,ZZZ,ZZ9.99-.
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-INT              PIC ZZ,ZZ9.99CR.
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-TAX              PIC Z,ZZ9.9 BLANK WHEN ZERO.
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-FEE              PIC ZZ9.99 BLANK WHEN ZERO.
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-RATE             PIC 9.9(4).
           05  FILLER              PIC X       VALUE SPACE.
           05  RD-FLAG             PIC X.
           05  FILLER              PIC X(20)   VALUE SPACES.
       01  RPT-TOTAL.
           05  RL-TEXT             PIC X(8).
           05  FILLER              PIC X       VALUE SPACE.
           05  RL-BRANCH           PIC X(4).
           05  FILLER              PIC X       VALUE SPACE.
           05  RL-CNT              PIC ZZ,ZZ9.
           05  FILLER              PIC X       VALUE SPACE.
           05  RL-BAL              PIC $$,$$$,$$$,$$9.99-.
           05  FILLER              PIC X       VALUE SPACE.
           05  RL-INT              PIC -,---,---,--9.99.
           05  FILLER              PIC X(34)   VALUE SPACES.
       PROCEDURE DIVISION.
       0000-MAIN.
           PERFORM 1000-INIT THRU 1000-EXIT.
           PERFORM 2000-ACCOUNT THRU 2000-EXIT UNTIL ACCT-EOF.
           PERFORM 2500-ORPHAN UNTIL TXN-EOF.
           PERFORM 6000-BRANCH-TOTAL.
           MOVE "TOTAL"  TO RL-TEXT.
           MOVE SPACES   TO RL-BRANCH.
           MOVE GT-CNT   TO RL-CNT.
           MOVE GT-BAL   TO RL-BAL.
           MOVE GT-INT   TO RL-INT.
           WRITE RPT-REC FROM RPT-TOTAL.
           GO TO 9000-CLOSE.

       1000-INIT.
           OPEN INPUT  PARM-FILE RATE-FILE ACCT-FILE TXN-FILE
                OUTPUT NEW-FILE REJ-FILE RPT-FILE.
           READ PARM-FILE AT END
               MOVE 12 TO RETURN-CODE
               GO TO 9000-CLOSE.
           PERFORM 1100-LOAD-RATE UNTIL RATE-EOF.
           MOVE PRM-RUN-DATE TO DW-DATE.
           PERFORM 7000-DAY-NUMBER.
           MOVE DW-DAYNO TO WS-RUN-DAY.
           IF DW-REM = ZERO
               MOVE 366 TO WS-YEAR-DAYS
           ELSE
               MOVE 365 TO WS-YEAR-DAYS.
           MOVE 1 TO DW-DD.
           MOVE DW-DATE TO WS-START-DATE.
           PERFORM 7000-DAY-NUMBER.
           MOVE DW-DAYNO TO WS-START-DAY.
           PERFORM 8100-READ-ACCT.
           PERFORM 8200-READ-TXN.
       1000-EXIT.
           EXIT.

       1100-LOAD-RATE.
           READ RATE-FILE AT END SET RATE-EOF TO TRUE.
           IF NOT RATE-EOF AND RATE-CNT < 12
               ADD 1 TO RATE-CNT
               MOVE RT-TYPE TO RE-TYPE (RATE-CNT)
               MOVE RT-MIN  TO RE-MIN (RATE-CNT)
               MOVE RT-RATE TO RE-RATE (RATE-CNT).

       2000-ACCOUNT.
           IF AC-NO NOT > WS-PREV-NO
               DISPLAY "INTPOST: ACCOUNT OUT OF SEQUENCE " AC-NO
               MOVE 16 TO RETURN-CODE
               GO TO 9000-CLOSE.
           MOVE AC-NO TO WS-PREV-NO.
           IF AC-BRANCH NOT = WS-PREV-BRANCH
               IF WS-PREV-BRANCH NOT = LOW-VALUES
                   PERFORM 6000-BRANCH-TOTAL
               END-IF
               MOVE AC-BRANCH TO WS-PREV-BRANCH.
           MOVE ZERO  TO WS-ACCUM WS-WD-CNT WS-INT WS-TAX
                         WS-FEE WS-EXC-FEE.
           MOVE SPACE TO WS-FLAG.
           MOVE WS-START-DAY TO WS-LAST-DAY.
           PERFORM 2500-ORPHAN UNTIL TXN-EOF OR TX-NO NOT < AC-NO.
           PERFORM 3000-TXN THRU 3000-EXIT
               UNTIL TXN-EOF OR TX-NO NOT = AC-NO.
           IF PRM-MM = 1
               MOVE ZERO TO AC-YTD-INT.
           IF AC-CLOSED
               GO TO 2000-WRITE.
           PERFORM 4000-INTEREST THRU 4000-EXIT.
           PERFORM 5000-FEES.
       2000-WRITE.
           WRITE NEW-REC FROM ACCT-REC.
           MOVE AC-NO    TO RD-NO.
           MOVE AC-NAME  TO RD-NAME.
           MOVE AC-BAL   TO RD-BAL.
           MOVE WS-INT   TO RD-INT.
           MOVE WS-TAX   TO RD-TAX.
           ADD WS-EXC-FEE TO WS-FEE.
           MOVE WS-FEE   TO RD-FEE.
           MOVE WS-RATE  TO RD-RATE.
           MOVE WS-FLAG  TO RD-FLAG.
           WRITE RPT-REC FROM RPT-DETAIL.
           ADD 1 TO BR-CNT GT-CNT.
           ADD AC-BAL TO BR-BAL GT-BAL.
           ADD WS-INT TO BR-INT GT-INT.
           PERFORM 8100-READ-ACCT.
       2000-EXIT.
           EXIT.

       2500-ORPHAN.
           MOVE "E1" TO WS-REJ-CODE.
           PERFORM 8300-REJECT.
           PERFORM 8200-READ-TXN.

       3000-TXN.
           MOVE SPACES TO WS-REJ-CODE.
           IF TX-AMT NOT NUMERIC
               MOVE "E2" TO WS-REJ-CODE
               GO TO 3000-REJECT.
           IF TX-DATE < WS-START-DATE OR TX-DATE > PRM-RUN-DATE
               MOVE "E4" TO WS-REJ-CODE
               GO TO 3000-REJECT.
           IF AC-CLOSED
               MOVE "E5" TO WS-REJ-CODE
               GO TO 3000-REJECT.
           MOVE TX-DATE TO DW-DATE.
           PERFORM 7000-DAY-NUMBER.
           MOVE DW-DAYNO TO WS-TXN-DAY.
           COMPUTE WS-DAYS = WS-TXN-DAY - WS-LAST-DAY.
           COMPUTE WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS.
           MOVE WS-TXN-DAY TO WS-LAST-DAY.
           EVALUATE TX-CODE
               WHEN "D"
                   ADD TX-AMT TO AC-BAL
                       ON SIZE ERROR MOVE "E6" TO WS-REJ-CODE
                   END-ADD
               WHEN "W"
                   SUBTRACT TX-AMT FROM AC-BAL
                   ADD 1 TO WS-WD-CNT
               WHEN "R"
                   ADD TX-AMT TO AC-BAL
                   SUBTRACT 1 FROM WS-WD-CNT
               WHEN "F"
                   SUBTRACT TX-AMT FROM AC-BAL
               WHEN OTHER
                   MOVE "E3" TO WS-REJ-CODE
           END-EVALUATE.
           IF WS-REJ-CODE = SPACES
               GO TO 3000-NEXT.
       3000-REJECT.
           PERFORM 8300-REJECT.
       3000-NEXT.
           PERFORM 8200-READ-TXN.
       3000-EXIT.
           EXIT.

       4000-INTEREST.
           COMPUTE WS-DAYS = WS-RUN-DAY - WS-LAST-DAY + 1.
           COMPUTE WS-ACCUM = WS-ACCUM + AC-BAL * WS-DAYS.
           IF AC-HELD
               GO TO 4000-EXIT.
           IF WS-ACCUM < ZERO
               COMPUTE WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS
               GO TO 4000-POST.
           COMPUTE WS-DAYS = WS-RUN-DAY - WS-START-DAY + 1.
           COMPUTE WS-AVG ROUNDED = WS-ACCUM / WS-DAYS.
           PERFORM 4100-FIND-RATE VARYING WS-SUB FROM 1 BY 1
               UNTIL WS-SUB > RATE-CNT.
           PERFORM 4200-LOYALTY.
           COMPUTE WS-DAILY = WS-RATE / WS-YEAR-DAYS.
           COMPUTE WS-INT ROUNDED = WS-ACCUM * WS-DAILY.
           COMPUTE WS-TAX = WS-INT * 0.154.
           IF WS-TAX < 1
               MOVE ZERO TO WS-TAX.
       4000-POST.
           COMPUTE AC-BAL = AC-BAL + WS-INT - WS-TAX.
           MOVE WS-INT TO AC-LAST-INT.
           ADD WS-INT TO AC-YTD-INT
               ON SIZE ERROR MOVE "*" TO WS-FLAG.
       4000-EXIT.
           EXIT.

       4100-FIND-RATE.
           IF RE-TYPE (WS-SUB) = AC-TYPE
              AND WS-AVG NOT < RE-MIN (WS-SUB)
               MOVE RE-RATE (WS-SUB) TO WS-RATE.

       4200-LOYALTY.
           IF AC-OPEN-YY < 50
               COMPUTE DW-YYYY = 2000 + AC-OPEN-YY
           ELSE
               COMPUTE DW-YYYY = 1900 + AC-OPEN-YY.
           MOVE AC-OPEN-MM TO DW-MM.
           MOVE AC-OPEN-DD TO DW-DD.
           PERFORM 7000-DAY-NUMBER.
           MOVE DW-DAYNO TO WS-OPEN-DAY.
           COMPUTE WS-AGE = WS-RUN-DAY - WS-OPEN-DAY.
           IF AC-TYPE = "SV" AND WS-AGE > 1095
               ADD 0.0015 TO WS-RATE.

       5000-FEES.
           IF AC-TYPE = "CK" AND PRM-FEE-SW = "Y"
              AND AC-BAL < 1000
               MOVE 7.50 TO WS-FEE
               IF AC-BAL < WS-FEE
                   MOVE AC-BAL TO WS-FEE
               END-IF
               SUBTRACT WS-FEE FROM AC-BAL.
           IF AC-TYPE = "SV" AND WS-WD-CNT > 8
               COMPUTE WS-EXC-FEE = (WS-WD-CNT - 8) * 3.00
               SUBTRACT WS-EXC-FEE FROM AC-BAL.

       6000-BRANCH-TOTAL.
           MOVE "BRANCH"       TO RL-TEXT.
           MOVE WS-PREV-BRANCH TO RL-BRANCH.
           MOVE BR-CNT         TO RL-CNT.
           MOVE BR-BAL         TO RL-BAL.
           MOVE BR-INT         TO RL-INT.
           WRITE RPT-REC FROM RPT-TOTAL.
           MOVE ZERO TO BR-CNT BR-BAL BR-INT.

       7000-DAY-NUMBER.
           DIVIDE DW-YYYY BY 4 GIVING DW-QUOT REMAINDER DW-REM.
           COMPUTE DW-DAYNO = DW-YYYY * 365 + DW-QUOT
                            + CUM-DAY (DW-MM) + DW-DD.
           IF DW-REM = ZERO AND DW-MM < 3
               SUBTRACT 1 FROM DW-DAYNO.

       8100-READ-ACCT.
           READ ACCT-FILE AT END SET ACCT-EOF TO TRUE.
       8200-READ-TXN.
           READ TXN-FILE AT END SET TXN-EOF TO TRUE.
       8300-REJECT.
           ADD 1 TO WS-REJ-SEQ.
           MOVE SPACES      TO REJ-REC.
           MOVE WS-REJ-SEQ  TO RJ-SEQ.
           MOVE WS-REJ-CODE TO RJ-CODE.
           MOVE TXN-REC     TO RJ-TXN.
           WRITE REJ-REC.

       9000-CLOSE.
           CLOSE PARM-FILE RATE-FILE ACCT-FILE TXN-FILE
                 NEW-FILE REJ-FILE RPT-FILE.
           STOP RUN.
