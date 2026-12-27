import java.io.IOException;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal THOUSAND = new BigDecimal("1000");
    private static final BigDecimal BASE_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");

    private static final long MAX_BR_CNT = 1000L;
    private static final long MAX_GT_CNT = 100000L;
    private static final BigDecimal MAX_BR_BAL = new BigDecimal("100000000000");
    private static final BigDecimal MAX_BR_INT = new BigDecimal("1000000000");

    // Input records
    private byte[] parmData;
    private byte[] rateData;
    private byte[] acctData;
    private byte[] txnData;

    private int ratePos = 0;
    private int acctPos = 0;
    private int txnPos = 0;

    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    // Output streams
    private OutputStream newOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    // PARM-REC
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private String prmFeeSw = " ";

    // RATE-TABLE
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Current ACCT-REC
    private String acRaw;
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private String acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // Current TXN-REC
    private String txRaw;
    private int txNo;
    private int txDate;
    private String txCode;
    private String txAmtStr;
    private BigDecimal txAmt;

    // Work areas
    private int wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
    private BigDecimal wsAccum;
    private long wsAvg;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private String wsFlag = " ";

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java Intpost <dir>");
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmData = readAllOrEmpty(dir.resolve("PARMIN"));
        rateData = readAllOrEmpty(dir.resolve("RATEIN"));
        acctData = readAllOrEmpty(dir.resolve("ACCTIN"));
        txnData = readAllOrEmpty(dir.resolve("TXNIN"));

        newOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
        rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
        rptOut = Files.newOutputStream(dir.resolve("RPTOUT"));

        try {
            if (parmData.length < 20) {
                return 12;
            }
            String parmRec = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
            prmRunDate = parseUnsignedInt(parmRec.substring(0, 8));
            prmYyyy = parseUnsignedInt(parmRec.substring(0, 4));
            prmMm = parseUnsignedInt(parmRec.substring(4, 6));
            prmDd = parseUnsignedInt(parmRec.substring(6, 8));
            prmFeeSw = parmRec.substring(8, 9);

            while (!rateEof) {
                loadRate();
            }

            DayResult runRes = dayNumber(prmYyyy, prmMm, prmDd);
            wsRunDay = runRes.dayNo;
            wsYearDays = (runRes.rem == 0) ? 366 : 365;

            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1).dayNo;

            readAcct();
            readTxn();

            while (!acctEof) {
                int rc = processAccount();
                if (rc != 0) {
                    return rc;
                }
            }

            while (!txnEof) {
                orphanTxn();
            }

            writeBranchTotal();
            writeReport(formatTotal("TOTAL", "    ", gtCnt, gtBal, gtInt));
            return 0;
        } finally {
            newOut.close();
            rejOut.close();
            rptOut.close();
        }
    }

    private byte[] readAllOrEmpty(Path p) throws IOException {
        if (!Files.exists(p)) {
            return new byte[0];
        }
        return Files.readAllBytes(p);
    }

    private void loadRate() {
        if (ratePos + 20 > rateData.length) {
            rateEof = true;
            return;
        }
        String rec = new String(rateData, ratePos, 20, StandardCharsets.ISO_8859_1);
        ratePos += 20;
        if (rateCnt < 12) {
            reType[rateCnt] = rec.substring(0, 2);
            reMin[rateCnt] = parseUnsignedLong(rec.substring(2, 11));
            reRate[rateCnt] = parseUnsignedDecimal(rec.substring(11, 16), 4);
            rateCnt++;
        }
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            return;
        }
        acRaw = new String(acctData, acctPos, 80, StandardCharsets.ISO_8859_1);
        acctPos += 80;
        acNo = parseUnsignedInt(acRaw.substring(0, 8));
        acType = acRaw.substring(8, 10);
        acBranch = acRaw.substring(10, 14);
        acOpenYy = parseUnsignedInt(acRaw.substring(14, 16));
        acOpenMm = parseUnsignedInt(acRaw.substring(16, 18));
        acOpenDd = parseUnsignedInt(acRaw.substring(18, 20));
        acBal = parseSignedDecimal(acRaw.substring(20, 31), 2);
        acLastInt = parseSignedDecimal(acRaw.substring(31, 40), 2);
        acStatus = acRaw.substring(40, 41);
        acYtdInt = parseSignedDecimal(acRaw.substring(41, 48), 2);
        acName = acRaw.substring(48, 68);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        txRaw = new String(txnData, txnPos, 40, StandardCharsets.ISO_8859_1);
        txnPos += 40;
        txNo = parseUnsignedInt(txRaw.substring(0, 8));
        txDate = parseUnsignedInt(txRaw.substring(8, 16));
        txCode = txRaw.substring(16, 17);
        txAmtStr = txRaw.substring(17, 26);
        if (isAllDigits(txAmtStr)) {
            txAmt = parseUnsignedDecimal(txAmtStr, 2);
        } else {
            txAmt = ZERO.setScale(2, RoundingMode.DOWN);
        }
    }

    private int processAccount() throws IOException {
        if (acNo <= wsPrevNo) {
            return 16;
        }
        wsPrevNo = acNo;
        if (!acBranch.equals(wsPrevBranch)) {
            if (!wsPrevBranch.equals("\0\0\0\0")) {
                writeBranchTotal();
            }
            wsPrevBranch = acBranch;
        }
        wsAccum = ZERO.setScale(2, RoundingMode.DOWN);
        wsWdCnt = 0;
        wsInt = ZERO.setScale(2, RoundingMode.DOWN);
        wsTax = ZERO.setScale(1, RoundingMode.DOWN);
        wsFee = ZERO.setScale(2, RoundingMode.DOWN);
        wsExcFee = ZERO.setScale(2, RoundingMode.DOWN);
        wsFlag = " ";
        wsLastDay = wsStartDay;

        while (!txnEof && txNo < acNo) {
            orphanTxn();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = ZERO.setScale(2, RoundingMode.DOWN);
        }
        if (!"C".equals(acStatus)) {
            processInterest();
            processFees();
        }

        // Write ACCTOUT
        String newAcct = buildAcctRec();
        newOut.write(newAcct.getBytes(StandardCharsets.ISO_8859_1));

        // Write RPT-DETAIL
        wsFee = wsFee.add(wsExcFee).setScale(2, RoundingMode.DOWN);
        writeReport(formatDetail());

        brCnt = (int) ((brCnt + 1) % MAX_BR_CNT);
        gtCnt = (int) ((gtCnt + 1) % MAX_GT_CNT);
        brBal = truncateToPrecision(brBal.add(acBal), 11, 2);
        gtBal = truncateToPrecision(gtBal.add(acBal), 11, 2);
        brInt = truncateToPrecision(brInt.add(wsInt), 9, 2);
        gtInt = truncateToPrecision(gtInt.add(wsInt), 9, 2);

        readAcct();
        return 0;
    }

    private void orphanTxn() throws IOException {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() throws IOException {
        wsRejCode = "  ";
        if (!isAllDigits(txAmtStr)) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if ("C".equals(acStatus)) {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }

        int y = txDate / 10000;
        int m = (txDate / 100) % 100;
        int d = txDate % 100;
        wsTxnDay = dayNumber(y, m, d).dayNo;
        int wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncateToPrecision(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case "D":
                BigDecimal nextBal = acBal.add(txAmt);
                if (nextBal.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = nextBal.setScale(2, RoundingMode.DOWN);
                }
                break;
            case "W":
                acBal = truncateToPrecision(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case "R":
                acBal = truncateToPrecision(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case "F":
                acBal = truncateToPrecision(acBal.subtract(txAmt), 9, 2);
                break;
            default:
                wsRejCode = "E3";
                break;
        }

        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void processInterest() {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncateToPrecision(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

        if ("H".equals(acStatus)) {
            return;
        }
        if (wsAccum.compareTo(ZERO) < 0) {
            wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                           .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncateToPrecision(wsInt, 7, 2);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue();
            findRate();
            applyLoyalty();
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncateToPrecision(wsInt, 7, 2);
            wsTax = wsInt.multiply(TAX_RATE).abs().setScale(1, RoundingMode.DOWN);
            wsTax = truncateToPrecision(wsTax, 5, 1);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = ZERO.setScale(1, RoundingMode.DOWN);
            }
        }

        acBal = truncateToPrecision(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncateToPrecision(wsInt, 7, 2);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
            wsFlag = "*";
        } else {
            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
        }
    }

    private void findRate() {
        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }
    }

    private void applyLoyalty() {
        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd).dayNo;
        int wsAge = wsRunDay - openDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = truncateToPrecision(wsRate.add(LOYALTY_BONUS), 1, 4).abs();
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(THOUSAND) < 0) {
            wsFee = BASE_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncateToPrecision(acBal.abs(), 5, 2);
            }
            acBal = truncateToPrecision(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_UNIT).setScale(2, RoundingMode.DOWN);
            acBal = truncateToPrecision(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeBranchTotal() throws IOException {
        writeReport(formatTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt));
        brCnt = 0;
        brBal = ZERO.setScale(2, RoundingMode.DOWN);
        brInt = ZERO.setScale(2, RoundingMode.DOWN);
    }

    private DayResult dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return new DayResult(dayNo, quot, rem);
    }

    private void writeReject() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        StringBuilder sb = new StringBuilder(50);
        sb.append(formatUnsignedInt(wsRejSeq, 4));
        sb.append(padRight(wsRejCode, 2));
        sb.append(padRight(txRaw, 40));
        sb.append("    ");
        rejOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeReport(String line) throws IOException {
        rptOut.write(line.getBytes(StandardCharsets.ISO_8859_1));
    }

    private String buildAcctRec() {
        StringBuilder sb = new StringBuilder(80);
        sb.append(acRaw, 0, 20);
        sb.append(formatSignedDecimal(acBal, 9, 2));
        sb.append(formatSignedDecimal(acLastInt, 7, 2));
        sb.append(acStatus);
        sb.append(formatSignedDecimal(acYtdInt, 5, 2));
        sb.append(acRaw, 48, 80);
        return sb.toString();
    }

    private String formatDetail() {
        StringBuilder sb = new StringBuilder(90);
        sb.append(formatUnsignedInt(acNo, 8));
        sb.append(' ');
        sb.append(padRight(acName.substring(0, 12), 12));
        sb.append(' ');
        sb.append(formatRdBal(acBal));
        sb.append(' ');
        sb.append(formatRdInt(wsInt));
        sb.append(' ');
        sb.append(formatRdTax(wsTax));
        sb.append(' ');
        sb.append(formatRdFee(wsFee));
        sb.append(' ');
        sb.append(formatRdRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        sb.append("                   "); // 19 spaces (truncated to 90)
        return sb.toString();
    }

    private String formatTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatRlCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(intr));
        sb.append("                                  "); // 34 spaces (truncated to 90)
        return padRight(sb.toString(), 90);
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private String formatRdBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = formatEditedNumber(val.abs(), 7, 2, true, false);
        return num + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private String formatRdInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = formatEditedNumber(val.abs(), 5, 2, true, false);
        return num + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private String formatRdTax(BigDecimal val) {
        if (val.compareTo(ZERO) == 0) {
            return "       ";
        }
        return formatEditedNumber(val.abs(), 4, 1, true, false);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private String formatRdFee(BigDecimal val) {
        if (val.compareTo(ZERO) == 0) {
            return "      ";
        }
        return formatEditedNumber(val.abs(), 3, 2, false, false);
    }

    // PIC 9.9(4) (6 chars)
    private String formatRdRate(BigDecimal val) {
        BigDecimal v = val.abs().setScale(4, RoundingMode.DOWN);
        String digits = v.unscaledValue().toString();
        while (digits.length() < 5) {
            digits = "0" + digits;
        }
        if (digits.length() > 5) {
            digits = digits.substring(digits.length() - 5);
        }
        return digits.charAt(0) + "." + digits.substring(1);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private String formatRlCnt(int cnt) {
        String s = formatUnsignedInt(cnt, 5);
        StringBuilder sb = new StringBuilder(6);
        boolean started = false;
        for (int i = 0; i < 5; i++) {
            char c = s.charAt(i);
            if (i == 2) {
                sb.append(started ? ',' : ' ');
            }
            if (c != '0' || i == 4 || started) {
                started = true;
                sb.append(c);
            } else {
                sb.append(' ');
            }
        }
        return sb.toString();
    }

    // PIC $$,$$$,$$$,$$9.99- (19 chars)
    private String formatRlBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = abs.unscaledValue().toString();
        while (digits.length() < 13) {
            digits = "0" + digits;
        }
        if (digits.length() > 13) {
            digits = digits.substring(digits.length() - 13);
        }
        String intPart = digits.substring(0, 11);
        String decPart = digits.substring(11, 13);

        // Build pattern $$,$$$,$$$,$$9 -> 14 chars
        StringBuilder p = new StringBuilder(14);
        int firstNonZero = 10;
        for (int i = 0; i < 10; i++) {
            if (intPart.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }
        // Raw formatted with commas: XX,XXX,XXX,XXX
        String withCommas = intPart.substring(0, 2) + ","
                          + intPart.substring(2, 5) + ","
                          + intPart.substring(5, 8) + ","
                          + intPart.substring(8, 11);
        // Map digit index firstNonZero to position in withCommas
        int digitCount = 0;
        int dollarPos = -1;
        for (int i = 0; i < withCommas.length(); i++) {
            if (withCommas.charAt(i) != ',') {
                if (digitCount == firstNonZero) {
                    dollarPos = i - 1;
                    break;
                }
                digitCount++;
            }
        }
        for (int i = 0; i < withCommas.length(); i++) {
            if (i < dollarPos) {
                p.append(' ');
            } else if (i == dollarPos) {
                p.append('$');
            } else {
                p.append(withCommas.charAt(i));
            }
        }
        return p.toString() + "." + decPart + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (15 chars)
    private String formatRlInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = abs.unscaledValue().toString();
        while (digits.length() < 11) {
            digits = "0" + digits;
        }
        if (digits.length() > 11) {
            digits = digits.substring(digits.length() - 11);
        }
        String intPart = digits.substring(0, 9);
        String decPart = digits.substring(9, 11);
        String withCommas = intPart.substring(0, 1) + ","
                          + intPart.substring(1, 4) + ","
                          + intPart.substring(4, 7) + ","
                          + intPart.substring(7, 9) + "0"; // unused
        // Actually PIC -,---,---,--9.99 has 1 + 3 + 3 + 3 = 10 integer positions? Let's count carefully:
        // -,---,---,--9.99 -> char positions:
        // 0: -
        // 1: ,
        // 2,3,4: ---
        // 5: ,
        // 6,7,8: ---
        // 9: ,
        // 10,11,12: --9
        // 13: .
        // 14,15: 99
        // Total = 16 chars? Let's count:
        // -,---,---,--9.99 = 1+1+3+1+3+1+3+1+2 = 16 chars!
        // With spaces: RL-TEXT(8) + 1 + RL-BRANCH(4) + 1 + RL-CNT(6) + 1 + RL-BAL(19) + 1 + RL-INT(15) + 34 = 90
        // Note: In COBOL, the leading '-' is a floating sign covering 10 digits: 9 digit positions + sign.
        // Wait: 8+1+4+1+6+1+19+1+16+34 = 91? No, check original/INTPOST.cbl:
        // 05 RL-INT PIC -,---,---,--9.99. -> 10 digits (1+3+3+3) or 9 digits (floating sign)?
        // Let's check actual sample/expected/RPTOUT line:
        // 'BRANCH   0101      3        $32,771.03             86.69                                  '
        // len = 90.
        withCommas = "  " + intPart.substring(0, 3) + ","
                   + intPart.substring(3, 6) + ","
                   + intPart.substring(6, 9);
        int firstNonZero = 8;
        for (int i = 0; i < 8; i++) {
            if (intPart.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }
        int digitCount = 0;
        int signPos = -1;
        for (int i = 0; i < withCommas.length(); i++) {
            char c = withCommas.charAt(i);
            if (c != ',' && c != ' ') {
                if (digitCount == firstNonZero) {
                    signPos = i - 1;
                    break;
                }
                digitCount++;
            }
        }
        StringBuilder p = new StringBuilder(12);
        for (int i = 0; i < withCommas.length(); i++) {
            if (i < signPos) {
                p.append(' ');
            } else if (i == signPos) {
                p.append(neg ? '-' : ' ');
            } else {
                p.append(withCommas.charAt(i));
            }
        }
        return p.toString() + "." + decPart;
    }

    private String formatEditedNumber(BigDecimal absVal, int intDigits, int fracDigits, boolean commas, boolean unused) {
        BigDecimal v = absVal.setScale(fracDigits, RoundingMode.DOWN);
        String digits = v.unscaledValue().toString();
        int total = intDigits + fracDigits;
        while (digits.length() < total) {
            digits = "0" + digits;
        }
        if (digits.length() > total) {
            digits = digits.substring(digits.length() - total);
        }
        String intPart = digits.substring(0, intDigits);
        String fracPart = digits.substring(intDigits);

        StringBuilder sb = new StringBuilder();
        boolean started = false;
        for (int i = 0; i < intDigits; i++) {
            char c = intPart.charAt(i);
            if (c != '0' || i == intDigits - 1 || started) {
                started = true;
                sb.append(c);
            } else {
                sb.append(' ');
            }
            if (commas) {
                int rem = intDigits - 1 - i;
                if (rem > 0 && rem % 3 == 0) {
                    sb.append(started ? ',' : ' ');
                }
            }
        }
        if (fracDigits > 0) {
            sb.append('.').append(fracPart);
        }
        return sb.toString();
    }

    private static BigDecimal truncateToPrecision(BigDecimal val, int intDigits, int fracDigits) {
        BigDecimal scaled = val.setScale(fracDigits, RoundingMode.DOWN);
        BigDecimal mod = BigDecimal.TEN.pow(intDigits + fracDigits);
        BigDecimal unscaled = scaled.unscaledValue().signum() < 0
            ? new BigDecimal(scaled.unscaledValue().abs().remainder(mod.toBigInteger())).negate()
            : new BigDecimal(scaled.unscaledValue().remainder(mod.toBigInteger()));
        return new BigDecimal(unscaled.toBigInteger(), fracDigits);
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsignedInt(String s) {
        return Integer.parseInt(s.trim());
    }

    private static long parseUnsignedLong(String s) {
        return Long.parseLong(s.trim());
    }

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        long val = Long.parseLong(s);
        return BigDecimal.valueOf(val, scale);
    }

    private static BigDecimal parseSignedDecimal(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        char digit = last;
        if (last >= '0' && last <= '9') {
            digit = last;
        } else {
            for (int i = 0; i < 10; i++) {
                if (last == POS_OVERPUNCH[i]) {
                    digit = (char) ('0' + i);
                    break;
                }
                if (last == NEG_OVERPUNCH[i]) {
                    digit = (char) ('0' + i);
                    neg = true;
                    break;
                }
            }
        }
        String digits = s.substring(0, len - 1) + digit;
        BigDecimal val = new BigDecimal(new java.math.BigInteger(digits), scale);
        return neg ? val.negate() : val;
    }

    private static String formatSignedDecimal(BigDecimal val, int intDigits, int fracDigits) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(fracDigits, RoundingMode.DOWN);
        int total = intDigits + fracDigits;
        String digits = abs.unscaledValue().toString();
        while (digits.length() < total) {
            digits = "0" + digits;
        }
        if (digits.length() > total) {
            digits = digits.substring(digits.length() - total);
        }
        int lastDigit = digits.charAt(total - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        return digits.substring(0, total - 1) + over;
    }

    private static String formatUnsignedInt(int val, int width) {
        String s = Integer.toString(Math.abs(val));
        while (s.length() < width) {
            s = "0" + s;
        }
        if (s.length() > width) {
            s = s.substring(s.length() - width);
        }
        return s;
    }

    private static String padRight(String s, int width) {
        if (s.length() >= width) {
            return s.substring(0, width);
        }
        return s + " ".repeat(width - s.length());
    }

    private static final class DayResult {
        final int dayNo;
        final int quot;
        final int rem;

        DayResult(int dayNo, int quot, int rem) {
            this.dayNo = dayNo;
            this.quot = quot;
            this.rem = rem;
        }
    }
}
