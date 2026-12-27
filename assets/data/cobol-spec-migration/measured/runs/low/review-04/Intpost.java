import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final char[] POS_EBCDIC = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_EBCDIC = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final long MAX_AC_BAL = 99_999_999_999L;     // S9(9)V99
    private static final long MAX_AC_YTD_INT = 9_999_999L;      // S9(5)V99
    private static final long MAX_WS_INT = 999_999_999L;        // S9(7)V99
    private static final long MAX_WS_TAX = 999_999L;            // 9(5)V9
    private static final long MAX_WS_FEE = 9_999_999L;          // 9(5)V99
    private static final long MAX_WS_EXC_FEE = 99_999L;         // 9(3)V99
    private static final long MAX_BR_BAL = 9_999_999_999_999L;  // S9(11)V99
    private static final long MAX_BR_INT = 99_999_999_999L;     // S9(9)V99

    private static final BigDecimal BD_018 = new BigDecimal("0.18");
    private static final BigDecimal BD_0154 = new BigDecimal("0.154");
    private static final BigDecimal BD_100 = new BigDecimal("100");
    private static final BigDecimal BD_10000 = new BigDecimal("10000");

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
        System.exit(rc);
    }

    private byte[] parmData;
    private byte[] rateData;
    private byte[] acctData;
    private byte[] txnData;

    private int acctPos = 0;
    private int txnPos = 0;
    private boolean acctEof = false;
    private boolean txnEof = false;

    private byte[] acctRec = new byte[80];
    private byte[] txnRec = new byte[40];

    private final java.io.ByteArrayOutputStream newOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final int[] reRate = new int[12]; // scaled by 10000 (9V9(4))

    // Parm
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Work areas
    private int wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;
    private int wsLastDay;
    private int wsWdCnt;
    private int wsRate = 0; // scaled by 10000 (9V9(4)) - intentionally NOT reset per account
    private long wsAccum;   // cents (S9(12)V99)
    private long wsAvg;     // integer (S9(9))
    private long wsInt;     // cents (S9(7)V99)
    private long wsTax;     // tenths (9(5)V9)
    private long wsFee;     // cents (9(5)V99)
    private long wsExcFee;  // cents (9(3)V99)
    private String wsFlag;
    private int wsRejSeq = 0;

    // Totals
    private int brCnt = 0;
    private long brBal = 0;
    private long brInt = 0;
    private int gtCnt = 0;
    private long gtBal = 0;
    private long gtInt = 0;

    // Current account fields
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;     // cents (S9(9)V99)
    private long acLastInt; // cents (S9(7)V99)
    private char acStatus;
    private long acYtdInt;  // cents (S9(5)V99)
    private String acName;

    // Current txn fields
    private int txNo;
    private int txDate;
    private char txCode;
    private long txAmt;     // cents (9(7)V99)
    private boolean txAmtNumeric;

    private int run(Path dir) throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            writeOutputs(dir);
            return 12;
        }

        String parmStr = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = parseUnsignedInt(parmStr, 0, 8);
        prmYyyy = parseUnsignedInt(parmStr, 0, 4);
        prmMm = parseUnsignedInt(parmStr, 4, 2);
        prmDd = parseUnsignedInt(parmStr, 6, 2);
        prmFeeSw = parmStr.charAt(8);

        // 1100-LOAD-RATE
        int ratePos = 0;
        while (ratePos + 20 <= rateData.length) {
            if (rateCnt < 12) {
                String rs = new String(rateData, ratePos, 20, StandardCharsets.ISO_8859_1);
                reType[rateCnt] = rs.substring(0, 2);
                reMin[rateCnt] = parseUnsignedLong(rs, 2, 9);
                reRate[rateCnt] = parseUnsignedInt(rs, 11, 5);
                rateCnt++;
            }
            ratePos += 20;
        }

        wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!"\0\0\0\0".equals(wsPrevBranch)) {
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
            wsFlag = " ";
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
                calcInterest();
                calcFees();
            }

            // 2000-WRITE
            writeAcctRec();
            long totalFee = (wsFee + wsExcFee) % (MAX_WS_FEE + 1);
            wsFee = totalFee;
            writeDetailReport();

            brCnt = (brCnt + 1) % 1000;
            brBal = truncSigned(brBal + acBal, MAX_BR_BAL);
            brInt = truncSigned(brInt + wsInt, MAX_BR_INT);
            gtCnt = (gtCnt + 1) % 100_000;
            gtBal = truncSigned(gtBal + acBal, MAX_BR_BAL);
            gtInt = truncSigned(gtInt + wsInt, MAX_BR_INT);

            readAcct();
        }

        while (!txnEof) {
            reject("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);

        writeOutputs(dir);
        return 0;
    }

    private void processTxn() {
        String rejCode = "  ";
        if (!txAmtNumeric) {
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
        int ty = txDate / 10000;
        int tm = (txDate / 100) % 100;
        int td = txDate % 100;
        int wsTxnDay = dayNumber(ty, tm, td);
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum + acBal * wsDays;
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D':
                long newBal = acBal + txAmt;
                if (Math.abs(newBal) > MAX_AC_BAL) {
                    rejCode = "E6";
                } else {
                    acBal = newBal;
                }
                break;
            case 'W':
                acBal = truncSigned(acBal - txAmt, MAX_AC_BAL);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = truncSigned(acBal + txAmt, MAX_AC_BAL);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = truncSigned(acBal - txAmt, MAX_AC_BAL);
                break;
            default:
                rejCode = "E3";
                break;
        }
        if (!"  ".equals(rejCode)) {
            reject(rejCode);
        }
    }

    private void calcInterest() {
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum + acBal * wsDays;
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum < 0) {
            BigDecimal accum = BigDecimal.valueOf(wsAccum);
            BigDecimal intVal = accum.multiply(BD_018)
                    .divide(BigDecimal.valueOf(wsYearDays), 0, RoundingMode.DOWN);
            wsInt = truncSigned(intVal.longValue(), MAX_WS_INT);
            postInterest();
            return;
        }
        wsDays = wsRunDay - wsStartDay + 1;
        BigDecimal avgBd = BigDecimal.valueOf(wsAccum)
                .divide(BD_100)
                .divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP);
        wsAvg = avgBd.longValue();

        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }
        // 4200-LOYALTY
        int openYear = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int openDay = dayNumber(openYear, acOpenMm, acOpenDd);
        int age = wsRunDay - openDay;
        if ("SV".equals(acType) && age > 1095) {
            wsRate = (wsRate + 15) % 100_000; // +0.0015
        }

        // WS-DAILY = WS-RATE / WS-YEAR-DAYS (truncated to 8 decimal places)
        BigDecimal daily = BigDecimal.valueOf(wsRate)
                .divide(BD_10000)
                .divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        // WS-INT ROUNDED = WS-ACCUM * WS-DAILY (half away from zero to cents)
        BigDecimal intBd = BigDecimal.valueOf(wsAccum)
                .multiply(daily)
                .setScale(0, RoundingMode.HALF_UP);
        wsInt = truncSigned(intBd.longValue(), MAX_WS_INT);

        // WS-TAX = WS-INT * 0.154 (truncated to 1 decimal place, stored in tenths)
        BigDecimal taxBd = BigDecimal.valueOf(wsInt)
                .divide(BD_100)
                .multiply(BD_0154)
                .multiply(BigDecimal.TEN)
                .setScale(0, RoundingMode.DOWN);
        wsTax = Math.abs(taxBd.longValue()) % (MAX_WS_TAX + 1);
        if (wsTax < 10) {
            wsTax = 0;
        }
        postInterest();
    }

    private void postInterest() {
        long taxCents = wsTax * 10L;
        acBal = truncSigned(acBal + wsInt - taxCents, MAX_AC_BAL);
        acLastInt = wsInt;
        long newYtd = acYtdInt + wsInt;
        if (Math.abs(newYtd) > MAX_AC_YTD_INT) {
            wsFlag = "*";
        } else {
            acYtdInt = newYtd;
        }
    }

    private void calcFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal < 100_000L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                wsFee = Math.abs(acBal) % (MAX_WS_FEE + 1);
            }
            acBal = truncSigned(acBal - wsFee, MAX_AC_BAL);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = ((wsWdCnt - 6) * 250L) % (MAX_WS_EXC_FEE + 1);
            acBal = truncSigned(acBal - wsExcFee, MAX_AC_BAL);
        }
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            return;
        }
        System.arraycopy(acctData, acctPos, acctRec, 0, 80);
        acctPos += 80;
        String s = new String(acctRec, StandardCharsets.ISO_8859_1);
        acNo = parseUnsignedInt(s, 0, 8);
        acType = s.substring(8, 10);
        acBranch = s.substring(10, 14);
        acOpenYy = parseUnsignedInt(s, 14, 2);
        acOpenMm = parseUnsignedInt(s, 16, 2);
        acOpenDd = parseUnsignedInt(s, 18, 2);
        acBal = parseSignedLong(s, 20, 11);
        acLastInt = parseSignedLong(s, 31, 9);
        acStatus = s.charAt(40);
        acYtdInt = parseSignedLong(s, 41, 7);
        acName = s.substring(48, 68);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnData, txnPos, txnRec, 0, 40);
        txnPos += 40;
        String s = new String(txnRec, StandardCharsets.ISO_8859_1);
        txNo = parseUnsignedInt(s, 0, 8);
        txDate = parseUnsignedInt(s, 8, 8);
        txCode = s.charAt(16);
        String amtStr = s.substring(17, 26);
        txAmtNumeric = isAllDigits(amtStr);
        txAmt = txAmtNumeric ? Long.parseLong(amtStr) : 0L;
    }

    private void writeAcctRec() {
        byte[] out = Arrays.copyOf(acctRec, 80);
        String balStr = formatSigned(acBal, 11);
        String lastIntStr = formatSigned(acLastInt, 9);
        String ytdStr = formatSigned(acYtdInt, 7);
        writeAscii(out, 20, balStr);
        writeAscii(out, 31, lastIntStr);
        writeAscii(out, 41, ytdStr);
        newOut.write(out, 0, 80);
    }

    private void reject(String code) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] out = new byte[50];
        Arrays.fill(out, (byte) ' ');
        writeAscii(out, 0, String.format("%04d", wsRejSeq));
        writeAscii(out, 4, code);
        System.arraycopy(txnRec, 0, out, 6, 40);
        rejOut.write(out, 0, 50);
    }

    private void writeDetailReport() {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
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
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotalLine(String text, String branch, int cnt, long bal, long intVal) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%-8s", text));
        sb.append(' ');
        sb.append(branch);
        sb.append(' ');
        sb.append(formatRlCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(intVal));
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static long truncSigned(long val, long maxAbs) {
        long mod = maxAbs + 1;
        long r = val % mod;
        return r;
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

    private static int parseUnsignedInt(String s, int offset, int len) {
        return Integer.parseInt(s.substring(offset, offset + len));
    }

    private static long parseUnsignedLong(String s, int offset, int len) {
        return Long.parseLong(s.substring(offset, offset + len));
    }

    private static long parseSignedLong(String s, int offset, int len) {
        long val = 0;
        for (int i = 0; i < len - 1; i++) {
            val = val * 10 + (s.charAt(offset + i) - '0');
        }
        char last = s.charAt(offset + len - 1);
        if (last >= '0' && last <= '9') {
            return val * 10 + (last - '0');
        }
        if (last == '{') return val * 10;
        if (last >= 'A' && last <= 'I') return val * 10 + (last - 'A' + 1);
        if (last == '}') return -(val * 10);
        if (last >= 'J' && last <= 'R') return -(val * 10 + (last - 'J' + 1));
        return val * 10;
    }

    private static String formatSigned(long val, int len) {
        boolean neg = val < 0;
        long abs = Math.abs(val);
        String digits = String.format("%0" + len + "d", abs);
        int lastDigit = digits.charAt(len - 1) - '0';
        char overpunch = neg ? NEG_EBCDIC[lastDigit] : POS_EBCDIC[lastDigit];
        return digits.substring(0, len - 1) + overpunch;
    }

    private static void writeAscii(byte[] dst, int offset, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[offset + i] = (byte) s.charAt(i);
        }
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatRdBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 1_000_000_000L; // 9 digits
        String num = String.format("%,d.%02d", abs / 100, abs % 100);
        return String.format("%12s%c", num, neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000L; // 7 digits
        String num = String.format("%,d.%02d", abs / 100, abs % 100);
        return String.format("%9s%s", num, neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatRdTax(long tenths) {
        if (tenths == 0) {
            return "       ";
        }
        long abs = Math.abs(tenths) % 100_000L; // 5 digits
        String num = String.format("%,d.%d", abs / 10, abs % 10);
        return String.format("%7s", num);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatRdFee(long cents) {
        if (cents == 0) {
            return "      ";
        }
        long abs = Math.abs(cents) % 100_000L; // 5 digits
        String num = String.format("%d.%02d", abs / 100, abs % 100);
        return String.format("%6s", num);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRdRate(int rate) {
        int abs = Math.abs(rate) % 100_000;
        return String.format("%d.%04d", abs / 10000, abs % 10000);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        return String.format("%,6d", cnt);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000_000_000L; // 13 digits
        String num = String.format("$%,d.%02d", abs / 100, abs % 100);
        return String.format("%17s%c", num, neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatRlInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 100_000_000_000L; // 11 digits
        String num = String.format("%,d.%02d", abs / 100, abs % 100);
        if (neg) {
            num = "-" + num;
        }
        return String.format("%16s", num);
    }
}
