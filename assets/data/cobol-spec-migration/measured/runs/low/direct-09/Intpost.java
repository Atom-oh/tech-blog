import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final long[] reRate = new long[12]; // scaled 1e4 (PIC 9V9(4))

    // Parm fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Input buffers / indices
    private byte[] acctData;
    private int acctPos = 0;
    private boolean acctEof = false;
    private byte[] acctRec = new byte[80];

    private byte[] txnData;
    private int txnPos = 0;
    private boolean txnEof = false;
    private byte[] txnRec = new byte[40];

    // Current account fields
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;     // scaled 1e2 (PIC S9(9)V99)
    private long acLastInt; // scaled 1e2 (PIC S9(7)V99)
    private char acStatus;
    private long acYtdInt;  // scaled 1e2 (PIC S9(5)V99)
    private String acName;

    // Current txn fields
    private int txNo;
    private int txDate;
    private char txCode;
    private long txAmt;     // scaled 1e2 (PIC 9(7)V99)

    // Work areas
    private int wsPrevNo = 0;
    private String wsPrevBranch = null; // LOW-VALUES sentinel
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt = 0;       // PIC 9 (0..9)
    private long wsRate = 0;       // scaled 1e4 (PIC 9V9(4)) — NOT reset per account!
    private long wsAccum = 0;      // scaled 1e2 (PIC S9(12)V99)
    private long wsInt = 0;        // scaled 1e2 (PIC S9(7)V99)
    private long wsTax = 0;        // scaled 1e1 (PIC 9(5)V9)
    private long wsFee = 0;        // scaled 1e2 (PIC 9(5)V99)
    private long wsExcFee = 0;     // scaled 1e2 (PIC 9(3)V99)
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private long brBal = 0; // scaled 1e2 (PIC S9(11)V99)
    private long brInt = 0; // scaled 1e2 (PIC S9(9)V99)
    private int gtCnt = 0;
    private long gtBal = 0; // scaled 1e2 (PIC S9(11)V99)
    private long gtInt = 0; // scaled 1e2 (PIC S9(9)V99)

    // Outputs
    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java -cp out Intpost <dir>");
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            writeOutputs(dir);
            return 12;
        }

        // Parse PARMIN
        prmRunDate = parseUnsignedInt(parmData, 0, 8);
        prmYyyy = parseUnsignedInt(parmData, 0, 4);
        prmMm = parseUnsignedInt(parmData, 4, 2);
        prmDd = parseUnsignedInt(parmData, 6, 2);
        prmFeeSw = (char) (parmData[8] & 0xFF);

        // 1100-LOAD-RATE
        int ratePos = 0;
        while (ratePos + 20 <= rateData.length && rateCnt < 12) {
            reType[rateCnt] = new String(rateData, ratePos, 2, StandardCharsets.ISO_8859_1);
            reMin[rateCnt] = parseUnsignedLong(rateData, ratePos + 2, 9);
            reRate[rateCnt] = parseUnsignedLong(rateData, ratePos + 11, 5);
            rateCnt++;
            ratePos += 20;
        }

        int[] runDayRes = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayRes[0];
        wsYearDays = (runDayRes[1] == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acNo));
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (wsPrevBranch != null) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }
            wsAccum = 0;
            wsWdCnt = 0;
            wsInt = 0;
            wsTax = 0;
            wsFee = 0;
            wsExcFee = 0;
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                reject("E1");
                readTxn();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
                readTxn();
            }
            if (prmMm == 1) {
                acYtdInt = 0;
            }
            if (acStatus != 'C') {
                processInterest();
                processFees();
            }
            writeAccountAndDetail();
            brCnt = (brCnt + 1) % 1000;
            gtCnt = (gtCnt + 1) % 100000;
            brBal = clampSigned(brBal + acBal, 13);
            gtBal = clampSigned(gtBal + acBal, 13);
            brInt = clampSigned(brInt + wsInt, 11);
            gtInt = clampSigned(gtInt + wsInt, 11);
            readAcct();
        }

        while (!txnEof) {
            reject("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotal("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return 0;
    }

    private void processTxn() {
        String rejCode = "  ";
        if (!isNumeric(txnRec, 17, 9)) {
            reject("E2");
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            reject("E4");
            return;
        }
        if (acStatus == 'C') {
            reject("E5");
            return;
        }
        int y = txDate / 10000;
        int m = (txDate / 100) % 100;
        int d = txDate % 100;
        int txDay = dayNumber(y, m, d)[0];
        int wsDays = (txDay - wsLastDay) % 1000;
        if (wsDays < 0) wsDays = -wsDays;
        wsAccum = clampSigned(wsAccum + acBal * wsDays, 14);
        wsLastDay = txDay;

        switch (txCode) {
            case 'D' -> {
                long next = acBal + txAmt;
                if (next > 99999999999L || next < -99999999999L) {
                    rejCode = "E6";
                } else {
                    acBal = next;
                }
            }
            case 'W' -> {
                acBal = clampSigned(acBal - txAmt, 11);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = clampSigned(acBal + txAmt, 11);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = clampSigned(acBal - txAmt, 11);
            default -> rejCode = "E3";
        }
        if (!rejCode.equals("  ")) {
            reject(rejCode);
        }
    }

    private void processInterest() {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = clampSigned(wsAccum + acBal * wsDays, 14);
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum < 0) {
            // WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS (truncated toward zero)
            BigDecimal num = BigDecimal.valueOf(wsAccum).multiply(new BigDecimal("0.18"));
            wsInt = num.divide(BigDecimal.valueOf(wsYearDays), 0, RoundingMode.DOWN).longValue();
            wsInt = clampSigned(wsInt, 9);
            postInterest();
            return;
        }
        int totalDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
        // WS-AVG ROUNDED = WS-ACCUM / WS-DAYS (wsAccum is scaled 1e2, wsAvg is whole units PIC S9(9))
        BigDecimal avg = BigDecimal.valueOf(wsAccum, 2)
                .divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP);
        long wsAvg = clampSigned(avg.longValue(), 9);

        // 4100-FIND-RATE
        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }

        // 4200-LOYALTY
        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
        int wsAge = wsRunDay - openDay;
        if (acType.equals("SV") && wsAge > 1095) {
            wsRate = (wsRate + 15) % 100000;
        }

        // WS-DAILY = WS-RATE / WS-YEAR-DAYS (PIC 9V9(8), truncated)
        BigDecimal rateDec = BigDecimal.valueOf(wsRate, 4);
        BigDecimal dailyDec = rateDec.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        // WS-INT ROUNDED = WS-ACCUM * WS-DAILY (scaled 1e2, HALF_UP)
        BigDecimal intDec = BigDecimal.valueOf(wsAccum, 2).multiply(dailyDec)
                .setScale(2, RoundingMode.HALF_UP);
        wsInt = clampSigned(intDec.unscaledValue().longValue(), 9);

        // WS-TAX = WS-INT * 0.154 (PIC 9(5)V9, truncated)
        BigDecimal taxDec = BigDecimal.valueOf(wsInt, 2).multiply(new BigDecimal("0.154"))
                .setScale(1, RoundingMode.DOWN);
        wsTax = Math.abs(taxDec.unscaledValue().longValue()) % 1000000;
        if (wsTax < 10) { // < 1.0
            wsTax = 0;
        }

        postInterest();
    }

    private void postInterest() {
        // AC-BAL = AC-BAL + WS-INT - WS-TAX (wsTax is scaled 1e1, so *10 for 1e2)
        acBal = clampSigned(acBal + wsInt - wsTax * 10, 11);
        acLastInt = clampSigned(wsInt, 9);
        long nextYtd = acYtdInt + wsInt;
        if (nextYtd > 9999999L || nextYtd < -9999999L) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void processFees() {
        if (acType.equals("CK") && prmFeeSw == 'Y' && acBal < 100000L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                wsFee = Math.abs(acBal) % 10000000L;
            }
            acBal = clampSigned(acBal - wsFee, 11);
        }
        if (acType.equals("SV") && wsWdCnt > 6) {
            wsExcFee = (wsWdCnt - 6) * 250L;
            acBal = clampSigned(acBal - wsExcFee, 11);
        }
    }

    private void writeAccountAndDetail() {
        // Update acctRec fields in place
        writeSignedEbcdic(acctRec, 20, 11, acBal);
        writeSignedEbcdic(acctRec, 31, 9, acLastInt);
        writeSignedEbcdic(acctRec, 41, 7, acYtdInt);
        acctOut.write(acctRec, 0, 80);

        // ADD WS-EXC-FEE TO WS-FEE
        wsFee = (wsFee + wsExcFee) % 10000000L;

        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(padRight(acName, 12));
        sb.append(' ');
        sb.append(formatBal(acBal));
        sb.append(' ');
        sb.append(formatIntCr(wsInt));
        sb.append(' ');
        sb.append(formatTax(wsTax));
        sb.append(' ');
        sb.append(formatFee(wsFee));
        sb.append(' ');
        sb.append(formatRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        sb.append(" ".repeat(20));
        byte[] rec = sb.toString().getBytes(StandardCharsets.ISO_8859_1);
        rptOut.write(rec, 0, 90);
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH  ", padRight(wsPrevBranch, 4), brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotal(String text, String branch, int cnt, long bal, long intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatCnt(cnt));
        sb.append(' ');
        sb.append(formatTotalBal(bal));
        sb.append(' ');
        sb.append(formatTotalInt(intr));
        sb.append(" ".repeat(34));
        byte[] rec = sb.toString().getBytes(StandardCharsets.ISO_8859_1);
        rptOut.write(rec, 0, 90);
    }

    private void reject(String code) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seqBytes = String.format("%04d", wsRejSeq).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seqBytes, 0, rec, 0, 4);
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.write(rec, 0, 50);
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            return;
        }
        System.arraycopy(acctData, acctPos, acctRec, 0, 80);
        acctPos += 80;
        acNo = parseUnsignedInt(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch = new String(acctRec, 10, 4, StandardCharsets.ISO_8859_1);
        acOpenYy = parseUnsignedInt(acctRec, 14, 2);
        acOpenMm = parseUnsignedInt(acctRec, 16, 2);
        acOpenDd = parseUnsignedInt(acctRec, 18, 2);
        acBal = parseSignedEbcdic(acctRec, 20, 11);
        acLastInt = parseSignedEbcdic(acctRec, 31, 9);
        acStatus = (char) (acctRec[40] & 0xFF);
        acYtdInt = parseSignedEbcdic(acctRec, 41, 7);
        acName = new String(acctRec, 48, 20, StandardCharsets.ISO_8859_1);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnData, txnPos, txnRec, 0, 40);
        txnPos += 40;
        txNo = parseUnsignedInt(txnRec, 0, 8);
        txDate = parseUnsignedInt(txnRec, 8, 8);
        txCode = (char) (txnRec[16] & 0xFF);
        txAmt = isNumeric(txnRec, 17, 9) ? parseUnsignedLong(txnRec, 17, 9) : 0;
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
    }

    private static long clampSigned(long val, int digits) {
        long mod = 1;
        for (int i = 0; i < digits; i++) mod *= 10;
        return val % mod;
    }

    private static boolean isNumeric(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') return false;
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] buf, int off, int len) {
        return (int) parseUnsignedLong(buf, off, len);
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            val = val * 10 + (b - '0');
        }
        return val;
    }

    private static long parseSignedEbcdic(byte[] buf, int off, int len) {
        long val = 0;
        boolean neg = false;
        for (int i = 0; i < len; i++) {
            char c = (char) (buf[off + i] & 0xFF);
            if (i == len - 1) {
                if (c == '{') {
                    val = val * 10;
                } else if (c >= 'A' && c <= 'I') {
                    val = val * 10 + (c - 'A' + 1);
                } else if (c == '}') {
                    val = val * 10;
                    neg = true;
                } else if (c >= 'J' && c <= 'R') {
                    val = val * 10 + (c - 'J' + 1);
                    neg = true;
                } else {
                    val = val * 10 + (c - '0');
                }
            } else {
                val = val * 10 + (c - '0');
            }
        }
        return neg ? -val : val;
    }

    private static void writeSignedEbcdic(byte[] buf, int off, int len, long val) {
        boolean neg = val < 0;
        long abs = Math.abs(val);
        for (int i = len - 1; i >= 0; i--) {
            int d = (int) (abs % 10);
            abs /= 10;
            if (i == len - 1) {
                if (neg) {
                    buf[off + i] = (byte) (d == 0 ? '}' : ('J' + d - 1));
                } else {
                    buf[off + i] = (byte) (d == 0 ? '{' : ('A' + d - 1));
                }
            } else {
                buf[off + i] = (byte) ('0' + d);
            }
        }
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) return s.substring(0, len);
        return s + " ".repeat(len - s.length());
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(long scaled2) {
        boolean neg = scaled2 < 0;
        long abs = Math.abs(scaled2);
        long whole = abs / 100;
        long frac = abs % 100;
        String s = String.format("%,9d.%02d%c", whole, frac, neg ? '-' : ' ');
        return s;
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatIntCr(long scaled2) {
        boolean neg = scaled2 < 0;
        long abs = Math.abs(scaled2);
        long whole = abs / 100;
        long frac = abs % 100;
        return String.format("%,6d.%02d%s", whole, frac, neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(long scaled1) {
        if (scaled1 == 0) return "       ";
        long abs = Math.abs(scaled1);
        long whole = abs / 10;
        long frac = abs % 10;
        return String.format("%,5d.%1d", whole, frac);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(long scaled2) {
        if (scaled2 == 0) return "      ";
        long abs = Math.abs(scaled2);
        long whole = abs / 100;
        long frac = abs % 100;
        return String.format("%3d.%02d", whole, frac);
    }

    // 9.9(4) (6 chars)
    private static String formatRate(long scaled4) {
        long abs = Math.abs(scaled4);
        long whole = abs / 10000;
        long frac = abs % 10000;
        return String.format("%1d.%04d", whole, frac);
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        return String.format("%,6d", cnt);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(long scaled2) {
        boolean neg = scaled2 < 0;
        long abs = Math.abs(scaled2);
        long whole = abs / 100;
        long frac = abs % 100;
        String num = String.format("%,d.%02d", whole, frac);
        String withDollar = "$" + num;
        return String.format("%17s%c", withDollar, neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(long scaled2) {
        boolean neg = scaled2 < 0;
        long abs = Math.abs(scaled2);
        long whole = abs / 100;
        long frac = abs % 100;
        String num = String.format("%,d.%02d", whole, frac);
        if (neg) num = "-" + num;
        return String.format("%16s", num);
    }
}
