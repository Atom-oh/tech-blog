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

    private static final long MAX_BAL = 99999999999L;       // S9(9)V99
    private static final long MAX_LAST_INT = 999999999L;    // S9(7)V99
    private static final long MAX_YTD_INT = 9999999L;       // S9(5)V99
    private static final long MAX_FEE = 9999999L;           // 9(5)V99
    private static final long MAX_EXC_FEE = 99999L;         // 9(3)V99
    private static final long MAX_TAX = 999999L;            // 9(5)V9
    private static final long MAX_BR_BAL = 9999999999999L;  // S9(11)V99
    private static final long MAX_BR_INT = 99999999999L;    // S9(9)V99

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final int[] reRate = new int[12]; // scale 4 (9V9(4))

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Work areas
    private int prevNo = 0;
    private String prevBranch = "\0\0\0\0";
    private int startDate;
    private int startDay;
    private int runDay;
    private int yearDays;
    private int lastDay;
    private int wdCnt;
    private int wsRate = 0; // NOT reset between accounts (matches COBOL)
    private BigDecimal wsAccum = BigDecimal.ZERO; // cents (S9(12)V99)
    private long wsInt;     // cents (S9(7)V99)
    private long wsTax;     // tenths (9(5)V9)
    private long wsFee;     // cents (9(5)V99)
    private long wsExcFee;  // cents (9(3)V99)
    private char wsFlag;
    private int rejSeq = 0;

    // Totals
    private int brCnt = 0;
    private long brBal = 0;
    private long brInt = 0;
    private int gtCnt = 0;
    private long gtBal = 0;
    private long gtInt = 0;

    // Output buffers
    private final StringBuilder acctOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    // Current account record
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;
    private long acLastInt;
    private char acStatus;
    private long acYtdInt;
    private String acName;
    private String acFiller;

    // Current transaction record
    private String txRaw;
    private int txNo;
    private int txDate;
    private char txCode;
    private String txAmtStr;
    private long txAmt;

    // Input cursors
    private byte[] acctData;
    private int acctPos = 0;
    private boolean acctEof = false;
    private byte[] txnData;
    private int txnPos = 0;
    private boolean txnEof = false;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: Intpost <dir>");
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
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

        String parmRec = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmRec.substring(0, 8));
        prmYyyy = Integer.parseInt(parmRec.substring(0, 4));
        prmMm = Integer.parseInt(parmRec.substring(4, 6));
        prmDd = Integer.parseInt(parmRec.substring(6, 8));
        prmFeeSw = parmRec.charAt(8);

        int ratePos = 0;
        while (ratePos + 20 <= rateData.length) {
            if (rateCnt < 12) {
                String r = new String(rateData, ratePos, 20, StandardCharsets.ISO_8859_1);
                reType[rateCnt] = r.substring(0, 2);
                reMin[rateCnt] = Long.parseLong(r.substring(2, 11));
                reRate[rateCnt] = Integer.parseInt(r.substring(11, 16));
                rateCnt++;
            }
            ratePos += 20;
        }

        int[] runDayInfo = dayNumber(prmYyyy, prmMm, prmDd);
        runDay = runDayInfo[0];
        yearDays = (runDayInfo[1] == 0) ? 366 : 365;
        startDate = prmYyyy * 10000 + prmMm * 100 + 1;
        startDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= prevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + formatZero(acNo, 8));
                writeOutputs(dir);
                return 16;
            }
            prevNo = acNo;
            if (!acBranch.equals(prevBranch)) {
                if (!prevBranch.equals("\0\0\0\0")) {
                    writeBranchTotal();
                }
                prevBranch = acBranch;
            }

            wsAccum = BigDecimal.ZERO;
            wdCnt = 0;
            wsInt = 0;
            wsTax = 0;
            wsFee = 0;
            wsExcFee = 0;
            wsFlag = ' ';
            lastDay = startDay;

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

            writeAcct();
            long totalFee = (wsFee + wsExcFee) % (MAX_FEE + 1);
            wsFee = totalFee;
            writeDetail();

            brCnt = (brCnt + 1) % 1000;
            gtCnt = (gtCnt + 1) % 100000;
            brBal = truncSigned(brBal + acBal, MAX_BR_BAL);
            gtBal = truncSigned(gtBal + acBal, MAX_BR_BAL);
            brInt = truncSigned(brInt + wsInt, MAX_BR_INT);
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
        if (!isNumeric(txAmtStr)) {
            reject("E2");
            return;
        }
        if (txDate < startDate || txDate > prmRunDate) {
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
        int txnDay = dayNumber(ty, tm, td)[0];
        int days = txnDay - lastDay;
        wsAccum = wsAccum.add(BigDecimal.valueOf(acBal).multiply(BigDecimal.valueOf(days)));
        lastDay = txnDay;

        switch (txCode) {
            case 'D':
                if (Math.abs(acBal + txAmt) > MAX_BAL) {
                    rejCode = "E6";
                } else {
                    acBal += txAmt;
                }
                break;
            case 'W':
                acBal = truncSigned(acBal - txAmt, MAX_BAL);
                wdCnt = (wdCnt + 1) % 10;
                break;
            case 'R':
                acBal = truncSigned(acBal + txAmt, MAX_BAL);
                wdCnt = Math.abs(wdCnt - 1) % 10;
                break;
            case 'F':
                acBal = truncSigned(acBal - txAmt, MAX_BAL);
                break;
            default:
                rejCode = "E3";
                break;
        }
        if (!rejCode.equals("  ")) {
            reject(rejCode);
        }
    }

    private void calcInterest() {
        int days = runDay - lastDay + 1;
        wsAccum = wsAccum.add(BigDecimal.valueOf(acBal).multiply(BigDecimal.valueOf(days)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum
                .multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(yearDays), 0, RoundingMode.DOWN)
                .longValue();
            wsInt = truncSigned(wsInt, MAX_LAST_INT);
            postInterest();
            return;
        }
        int totalDays = runDay - startDay + 1;
        // wsAccum is in cents (scale 2). Convert to dollars by dividing by 100 * totalDays.
        long avg = wsAccum
            .divide(BigDecimal.valueOf(totalDays * 100L), 0, RoundingMode.HALF_UP)
            .longValue();
        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && avg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }
        int openYyyy = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
        int age = runDay - openDay;
        if (acType.equals("SV") && age > 1095) {
            wsRate = (wsRate + 15) % 100000;
        }
        // WS-DAILY PIC 9V9(8) = WS-RATE / WS-YEAR-DAYS (truncated)
        BigDecimal rateDec = BigDecimal.valueOf(wsRate, 4);
        BigDecimal daily = rateDec.divide(BigDecimal.valueOf(yearDays), 8, RoundingMode.DOWN);
        // WS-INT PIC S9(7)V99 ROUNDED = WS-ACCUM * WS-DAILY
        wsInt = wsAccum.multiply(daily).setScale(0, RoundingMode.HALF_UP).longValue();
        wsInt = truncSigned(wsInt, MAX_LAST_INT);
        // WS-TAX PIC 9(5)V9 = WS-INT * 0.154 (truncated)
        // wsInt is in cents (scale 2). wsTax is in tenths (scale 1), so divide by 10.
        wsTax = BigDecimal.valueOf(Math.abs(wsInt))
            .multiply(RATE_TAX)
            .divide(BigDecimal.TEN, 0, RoundingMode.DOWN)
            .longValue() % (MAX_TAX + 1);
        if (wsTax < 10) {
            wsTax = 0;
        }
        postInterest();
    }

    private void postInterest() {
        acBal = truncSigned(acBal + wsInt - wsTax * 10L, MAX_BAL);
        acLastInt = wsInt;
        if (Math.abs(acYtdInt + wsInt) > MAX_YTD_INT) {
            wsFlag = '*';
        } else {
            acYtdInt += wsInt;
        }
    }

    private void calcFees() {
        if (acType.equals("CK") && prmFeeSw == 'Y' && acBal < 100000L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                wsFee = Math.abs(acBal) % (MAX_FEE + 1);
            }
            acBal = truncSigned(acBal - wsFee, MAX_BAL);
        }
        if (acType.equals("SV") && wdCnt > 6) {
            wsExcFee = ((wdCnt - 6L) * 250L) % (MAX_EXC_FEE + 1);
            acBal = truncSigned(acBal - wsExcFee, MAX_BAL);
        }
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            return;
        }
        String r = new String(acctData, acctPos, 80, StandardCharsets.ISO_8859_1);
        acctPos += 80;
        acNo = Integer.parseInt(r.substring(0, 8));
        acType = r.substring(8, 10);
        acBranch = r.substring(10, 14);
        acOpenYy = Integer.parseInt(r.substring(14, 16));
        acOpenMm = Integer.parseInt(r.substring(16, 18));
        acOpenDd = Integer.parseInt(r.substring(18, 20));
        acBal = parseEbcdicSigned(r.substring(20, 31));
        acLastInt = parseEbcdicSigned(r.substring(31, 40));
        acStatus = r.charAt(40);
        acYtdInt = parseEbcdicSigned(r.substring(41, 48));
        acName = r.substring(48, 68);
        acFiller = r.substring(68, 80);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        txRaw = new String(txnData, txnPos, 40, StandardCharsets.ISO_8859_1);
        txnPos += 40;
        txNo = Integer.parseInt(txRaw.substring(0, 8));
        txDate = Integer.parseInt(txRaw.substring(8, 16));
        txCode = txRaw.charAt(16);
        txAmtStr = txRaw.substring(17, 26);
        txAmt = isNumeric(txAmtStr) ? Long.parseLong(txAmtStr) : 0L;
    }

    private void writeAcct() {
        acctOut.append(formatZero(acNo, 8));
        acctOut.append(acType);
        acctOut.append(acBranch);
        acctOut.append(formatZero(acOpenYy, 2));
        acctOut.append(formatZero(acOpenMm, 2));
        acctOut.append(formatZero(acOpenDd, 2));
        acctOut.append(formatEbcdicSigned(acBal, 11));
        acctOut.append(formatEbcdicSigned(acLastInt, 9));
        acctOut.append(acStatus);
        acctOut.append(formatEbcdicSigned(acYtdInt, 7));
        acctOut.append(acName);
        acctOut.append(acFiller);
    }

    private void reject(String code) {
        rejSeq = (rejSeq + 1) % 10000;
        rejOut.append(formatZero(rejSeq, 4));
        rejOut.append(code);
        rejOut.append(txRaw);
        rejOut.append("    ");
    }

    private void writeDetail() {
        StringBuilder sb = new StringBuilder(90);
        sb.append(formatZero(acNo, 8));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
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
        sb.append("                   ");
        rptOut.append(sb);
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH", prevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotalLine(String text, String branch, int cnt, long bal, long intr) {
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
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.append(sb);
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return new int[] { dayNo, rem };
    }

    private static boolean isNumeric(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static long truncSigned(long val, long maxAbs) {
        long mod = maxAbs + 1;
        long r = val % mod;
        return r;
    }

    private static long parseEbcdicSigned(String s) {
        int len = s.length();
        long val = 0;
        for (int i = 0; i < len - 1; i++) {
            val = val * 10 + (s.charAt(i) - '0');
        }
        char last = s.charAt(len - 1);
        int digit;
        boolean neg = false;
        if (last == '{') {
            digit = 0;
        } else if (last >= 'A' && last <= 'I') {
            digit = last - 'A' + 1;
        } else if (last == '}') {
            digit = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            digit = last - 'J' + 1;
            neg = true;
        } else {
            digit = last - '0';
        }
        val = val * 10 + digit;
        return neg ? -val : val;
    }

    private static String formatEbcdicSigned(long val, int width) {
        boolean neg = val < 0;
        long abs = Math.abs(val);
        char[] buf = new char[width];
        for (int i = width - 1; i >= 0; i--) {
            int d = (int) (abs % 10);
            abs /= 10;
            if (i == width - 1) {
                if (neg) {
                    buf[i] = (d == 0) ? '}' : (char) ('J' + d - 1);
                } else {
                    buf[i] = (d == 0) ? '{' : (char) ('A' + d - 1);
                }
            } else {
                buf[i] = (char) ('0' + d);
            }
        }
        return new String(buf);
    }

    private static String formatZero(long val, int width) {
        String s = Long.toString(Math.abs(val));
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static String padRight(String s, int width) {
        if (s.length() >= width) {
            return s.substring(0, width);
        }
        return s + " ".repeat(width - s.length());
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String digits = formatZero(abs, 9);
        char[] out = new char[13];
        Arrays.fill(out, ' ');
        out[0] = digits.charAt(0);
        out[1] = ',';
        out[2] = digits.charAt(1);
        out[3] = digits.charAt(2);
        out[4] = digits.charAt(3);
        out[5] = ',';
        out[6] = digits.charAt(4);
        out[7] = digits.charAt(5);
        out[8] = digits.charAt(6);
        out[9] = '.';
        out[10] = digits.charAt(7);
        out[11] = digits.charAt(8);
        out[12] = neg ? '-' : ' ';
        suppressLeadingZeros(out, 8);
        return new String(out);
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatIntCr(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String digits = formatZero(abs, 7);
        char[] out = new char[11];
        Arrays.fill(out, ' ');
        out[0] = digits.charAt(0);
        out[1] = digits.charAt(1);
        out[2] = ',';
        out[3] = digits.charAt(2);
        out[4] = digits.charAt(3);
        out[5] = digits.charAt(4);
        out[6] = '.';
        out[7] = digits.charAt(5);
        out[8] = digits.charAt(6);
        out[9] = neg ? 'C' : ' ';
        out[10] = neg ? 'R' : ' ';
        suppressLeadingZeros(out, 5);
        return new String(out);
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(long tenths) {
        if (tenths == 0) {
            return "       ";
        }
        String digits = formatZero(tenths, 5);
        char[] out = new char[7];
        out[0] = digits.charAt(0);
        out[1] = ',';
        out[2] = digits.charAt(1);
        out[3] = digits.charAt(2);
        out[4] = digits.charAt(3);
        out[5] = '.';
        out[6] = digits.charAt(4);
        suppressLeadingZeros(out, 4);
        return new String(out);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(long cents) {
        if (cents == 0) {
            return "      ";
        }
        String digits = formatZero(cents, 5);
        char[] out = new char[6];
        out[0] = digits.charAt(0);
        out[1] = digits.charAt(1);
        out[2] = digits.charAt(2);
        out[3] = '.';
        out[4] = digits.charAt(3);
        out[5] = digits.charAt(4);
        suppressLeadingZeros(out, 2);
        return new String(out);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(int rate) {
        String digits = formatZero(rate, 5);
        return digits.charAt(0) + "." + digits.substring(1);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        String digits = formatZero(cnt, 5);
        char[] out = new char[6];
        out[0] = digits.charAt(0);
        out[1] = digits.charAt(1);
        out[2] = ',';
        out[3] = digits.charAt(2);
        out[4] = digits.charAt(3);
        out[5] = digits.charAt(4);
        suppressLeadingZeros(out, 5);
        return new String(out);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String digits = formatZero(abs, 13);
        char[] out = new char[18];
        out[0] = digits.charAt(0);
        out[1] = digits.charAt(1);
        out[2] = ',';
        out[3] = digits.charAt(2);
        out[4] = digits.charAt(3);
        out[5] = digits.charAt(4);
        out[6] = ',';
        out[7] = digits.charAt(5);
        out[8] = digits.charAt(6);
        out[9] = digits.charAt(7);
        out[10] = ',';
        out[11] = digits.charAt(8);
        out[12] = digits.charAt(9);
        out[13] = digits.charAt(10);
        out[14] = '.';
        out[15] = digits.charAt(11);
        out[16] = digits.charAt(12);
        out[17] = neg ? '-' : ' ';
        int firstSig = -1;
        for (int i = 0; i <= 13; i++) {
            if (out[i] >= '1' && out[i] <= '9') {
                firstSig = i;
                break;
            }
        }
        int dollarPos = (firstSig == -1) ? 12 : firstSig - 1;
        for (int i = 0; i < dollarPos; i++) {
            out[i] = ' ';
        }
        out[dollarPos] = '$';
        return new String(out);
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String digits = formatZero(abs, 12);
        char[] out = new char[16];
        out[0] = digits.charAt(0);
        out[1] = ',';
        out[2] = digits.charAt(1);
        out[3] = digits.charAt(2);
        out[4] = digits.charAt(3);
        out[5] = ',';
        out[6] = digits.charAt(4);
        out[7] = digits.charAt(5);
        out[8] = digits.charAt(6);
        out[9] = ',';
        out[10] = digits.charAt(7);
        out[11] = digits.charAt(8);
        out[12] = digits.charAt(9);
        out[13] = '.';
        out[14] = digits.charAt(10);
        out[15] = digits.charAt(11);
        int firstSig = -1;
        for (int i = 0; i <= 12; i++) {
            if (out[i] >= '1' && out[i] <= '9') {
                firstSig = i;
                break;
            }
        }
        int signPos = (firstSig == -1) ? 11 : firstSig - 1;
        for (int i = 0; i < signPos; i++) {
            out[i] = ' ';
        }
        out[signPos] = neg ? '-' : ' ';
        return new String(out);
    }

    private static void suppressLeadingZeros(char[] buf, int lastSuppressIdx) {
        for (int i = 0; i < lastSuppressIdx; i++) {
            char c = buf[i];
            if (c == '0' || c == ',') {
                buf[i] = ' ';
            } else {
                break;
            }
        }
    }
}
