import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {

    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN  = 40;
    private static final int REJ_LEN  = 50;
    private static final int RPT_LEN  = 90;

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal BD_100 = BigDecimal.valueOf(100);
    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_2_50 = new BigDecimal("2.50");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_1000 = new BigDecimal("1000");
    private static final BigDecimal BD_1 = BigDecimal.ONE;

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Working storage
    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = new byte[]{0, 0, 0, 0}; // LOW-VALUES
    private int prmYYYY;
    private int prmMM;
    private int prmDD;
    private long prmRunDate;
    private char prmFeeSw;
    private long wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;

    private int wsWdCnt = 0;             // PIC 9
    private BigDecimal wsRate = new BigDecimal("0.0000"); // PIC 9V9(4), intentionally NOT reset per account
    private BigDecimal wsAccum = BigDecimal.ZERO;         // PIC S9(12)V99
    private BigDecimal wsInt = BigDecimal.ZERO;           // PIC S9(7)V99
    private BigDecimal wsTax = BigDecimal.ZERO;           // PIC 9(5)V9
    private BigDecimal wsFee = BigDecimal.ZERO;           // PIC 9(5)V99
    private BigDecimal wsExcFee = BigDecimal.ZERO;        // PIC 9(3)V99
    private int wsRejSeq = 0;            // PIC 9(4)
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;               // PIC 9(3)
    private BigDecimal brBal = BigDecimal.ZERO; // PIC S9(11)V99
    private BigDecimal brInt = BigDecimal.ZERO; // PIC S9(9)V99
    private int gtCnt = 0;               // PIC 9(5)
    private BigDecimal gtBal = BigDecimal.ZERO; // PIC S9(11)V99
    private BigDecimal gtInt = BigDecimal.ZERO; // PIC S9(9)V99

    // Current account fields
    private byte[] acctRec;
    private long acNo;
    private String acType;
    private byte[] acBranch;
    private int acOpenYY;
    private int acOpenMM;
    private int acOpenDD;
    private BigDecimal acBal;      // PIC S9(9)V99
    private BigDecimal acLastInt;  // PIC S9(7)V99
    private char acStatus;
    private BigDecimal acYtdInt;   // PIC S9(5)V99
    private byte[] acName;

    // Input buffers & cursors
    private byte[] acctData;
    private int acctPos = 0;
    private boolean acctEof = false;

    private byte[] txnData;
    private int txnPos = 0;
    private boolean txnEof = false;
    private byte[] txnRec;
    private long txNo;

    // Output buffers
    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java Intpost <dir>");
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        // Open/read inputs
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < PARM_LEN) {
            writeOutputs(dir);
            return 12;
        }

        // Parse PARM-REC
        prmRunDate = parseUnsignedLong(parmData, 0, 8);
        prmYYYY = (int) parseUnsignedLong(parmData, 0, 4);
        prmMM = (int) parseUnsignedLong(parmData, 4, 2);
        prmDD = (int) parseUnsignedLong(parmData, 6, 2);
        prmFeeSw = (char) (parmData[8] & 0xFF);

        // Load RATE-FILE (max 12 entries)
        int ratePos = 0;
        while (ratePos + RATE_LEN <= rateData.length) {
            if (rateCnt < 12) {
                reType[rateCnt] = new String(rateData, ratePos, 2, StandardCharsets.ISO_8859_1);
                reMin[rateCnt] = parseUnsignedLong(rateData, ratePos + 2, 9);
                long rateScaled = parseUnsignedLong(rateData, ratePos + 11, 5);
                reRate[rateCnt] = BigDecimal.valueOf(rateScaled, 4);
                rateCnt++;
            }
            ratePos += RATE_LEN;
        }

        // Compute run day and start day
        int[] runDayInfo = dayNumber(prmYYYY, prmMM, prmDD);
        wsRunDay = runDayInfo[0];
        wsYearDays = (runDayInfo[1] == 0) ? 366 : 365;
        wsStartDate = (long) prmYYYY * 10000L + (long) prmMM * 100L + 1L;
        wsStartDay = dayNumber(prmYYYY, prmMM, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acNo));
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;
            if (!Arrays.equals(acBranch, wsPrevBranch)) {
                if (!isLowValues(wsPrevBranch)) {
                    writeBranchTotal();
                }
                wsPrevBranch = Arrays.copyOf(acBranch, 4);
            }

            // Note: WS-RATE is intentionally NOT reset here (matches COBOL).
            wsAccum = BigDecimal.ZERO.setScale(2);
            wsWdCnt = 0;
            wsInt = BigDecimal.ZERO.setScale(2);
            wsTax = BigDecimal.ZERO.setScale(1);
            wsFee = BigDecimal.ZERO.setScale(2);
            wsExcFee = BigDecimal.ZERO.setScale(2);
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                processOrphan();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
            }

            if (prmMM == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2);
            }

            if (acStatus != 'C') {
                processInterest();
                processFees();
            }

            writeAccountAndDetail();
            readAcct();
        }

        while (!txnEof) {
            processOrphan();
        }

        writeBranchTotal();
        writeTotalLine("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return 0;
    }

    private void processOrphan() {
        writeReject("E1");
        readTxn();
    }

    private void processTxn() {
        String rejCode = "  ";
        if (!isAllDigits(txnRec, 17, 9)) {
            writeReject("E2");
            readTxn();
            return;
        }
        long txDate = parseUnsignedLong(txnRec, 8, 8);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            writeReject("E4");
            readTxn();
            return;
        }
        if (acStatus == 'C') {
            writeReject("E5");
            readTxn();
            return;
        }

        int txYYYY = (int) (txDate / 10000);
        int txMM = (int) ((txDate / 100) % 100);
        int txDD = (int) (txDate % 100);
        int txDay = dayNumber(txYYYY, txMM, txDD)[0];
        int wsDays = truncateUnsigned(txDay - wsLastDay, 3);
        wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = txDay;

        char txCode = (char) (txnRec[16] & 0xFF);
        long txAmtScaled = parseUnsignedLong(txnRec, 17, 9);
        BigDecimal txAmt = BigDecimal.valueOf(txAmtScaled, 2);

        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (fitsSigned(next, 9, 2)) {
                    acBal = next.setScale(2, RoundingMode.DOWN);
                } else {
                    rejCode = "E6";
                }
            }
            case 'W' -> {
                acBal = truncateSigned(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = truncateUnsigned(wsWdCnt + 1, 1);
            }
            case 'R' -> {
                acBal = truncateSigned(acBal.add(txAmt), 9, 2);
                wsWdCnt = truncateUnsigned(wsWdCnt - 1, 1);
            }
            case 'F' -> {
                acBal = truncateSigned(acBal.subtract(txAmt), 9, 2);
            }
            default -> rejCode = "E3";
        }

        if (!rejCode.equals("  ")) {
            writeReject(rejCode);
        }
        readTxn();
    }

    private void processInterest() {
        int wsDays = truncateUnsigned(wsRunDay - wsLastDay + 1, 3);
        wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            BigDecimal rawInt = wsAccum.multiply(BD_0_18)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncateSigned(rawInt, 7, 2);
            postInterest();
            return;
        }

        int periodDays = truncateUnsigned(wsRunDay - wsStartDay + 1, 3);
        BigDecimal wsAvg = truncateSigned(
                wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP),
                9, 0);
        long avgVal = wsAvg.longValue();

        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && avgVal >= reMin[i]) {
                wsRate = reRate[i];
            }
        }

        applyLoyalty();

        // WS-DAILY PIC 9V9(8) (truncated, NOT rounded)
        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        wsDaily = truncateUnsigned(wsDaily, 1, 8);

        // WS-INT ROUNDED PIC S9(7)V99
        wsInt = truncateSigned(
                wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                7, 2);

        // WS-TAX PIC 9(5)V9 (truncated, NOT rounded)
        wsTax = truncateUnsigned(
                wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN),
                5, 1);
        if (wsTax.compareTo(BD_1) < 0) {
            wsTax = BigDecimal.ZERO.setScale(1);
        }

        postInterest();
    }

    private void postInterest() {
        acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncateSigned(wsInt, 7, 2);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (fitsSigned(nextYtd, 5, 2)) {
            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
        } else {
            wsFlag = '*';
        }
    }

    private void applyLoyalty() {
        int openYYYY = (acOpenYY < 50) ? (2000 + acOpenYY) : (1900 + acOpenYY);
        int openDay = dayNumber(openYYYY, acOpenMM, acOpenDD)[0];
        int age = wsRunDay - openDay;
        if ("SV".equals(acType) && age > 1095) {
            wsRate = truncateUnsigned(wsRate.add(BD_0_0015), 1, 4);
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(BD_1000) < 0) {
            wsFee = BD_7_50;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncateUnsigned(acBal, 5, 2);
            }
            acBal = truncateSigned(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncateUnsigned(
                    BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50),
                    3, 2);
            acBal = truncateSigned(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccountAndDetail() {
        // Update ACCT-REC numeric fields
        writeSigned(acctRec, 20, 11, acBal, 2);
        writeSigned(acctRec, 31, 9, acLastInt, 2);
        writeSigned(acctRec, 41, 7, acYtdInt, 2);
        acctOut.writeBytes(acctRec);

        wsFee = truncateUnsigned(wsFee.add(wsExcFee), 5, 2);

        // Build RPT-DETAIL (91 chars in COBOL, truncated to 90 on write)
        byte[] line = new byte[RPT_LEN];
        Arrays.fill(line, (byte) ' ');
        writeAscii(line, 0, String.format("%08d", acNo));
        System.arraycopy(acName, 0, line, 9, 12);
        writeAscii(line, 22, formatBal(acBal));       // Z,ZZZ,ZZ9.99- (13)
        writeAscii(line, 36, formatInt(wsInt));       // ZZ,ZZ9.99CR   (11)
        writeAscii(line, 48, formatTax(wsTax));       // Z,ZZ9.9 BWZ   (7)
        writeAscii(line, 56, formatFee(wsFee));       // ZZ9.99 BWZ    (6)
        writeAscii(line, 63, formatRate(wsRate));     // 9.9(4)        (6)
        line[70] = (byte) wsFlag;
        rptOut.writeBytes(line);

        brCnt = truncateUnsigned(brCnt + 1, 3);
        gtCnt = truncateUnsigned(gtCnt + 1, 5);
        brBal = truncateSigned(brBal.add(acBal), 11, 2);
        gtBal = truncateSigned(gtBal.add(acBal), 11, 2);
        brInt = truncateSigned(brInt.add(wsInt), 9, 2);
        gtInt = truncateSigned(gtInt.add(wsInt), 9, 2);
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH  ",
                new String(wsPrevBranch, StandardCharsets.ISO_8859_1),
                brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2);
        brInt = BigDecimal.ZERO.setScale(2);
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intel) {
        byte[] line = new byte[RPT_LEN];
        Arrays.fill(line, (byte) ' ');
        writeAscii(line, 0, padRight(text, 8));
        byte[] brBytes = branch.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(brBytes, 0, line, 9, Math.min(4, brBytes.length));
        writeAscii(line, 14, formatCnt(cnt));         // ZZ,ZZ9             (6)
        writeAscii(line, 21, formatTotalBal(bal));    // $$,$$$,$$$,$$9.99- (18)
        writeAscii(line, 40, formatTotalInt(intel));  // -,---,---,--9.99   (16)
        rptOut.writeBytes(line);
    }

    private void writeReject(String code) {
        wsRejSeq = truncateUnsigned(wsRejSeq + 1, 4);
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        writeAscii(rec, 0, String.format("%04d", wsRejSeq));
        writeAscii(rec, 4, code);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.writeBytes(rec);
    }

    private void readAcct() {
        if (acctPos + ACCT_LEN > acctData.length) {
            acctEof = true;
            return;
        }
        acctRec = Arrays.copyOfRange(acctData, acctPos, acctPos + ACCT_LEN);
        acctPos += ACCT_LEN;
        acNo = parseUnsignedLong(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch = Arrays.copyOfRange(acctRec, 10, 14);
        acOpenYY = (int) parseUnsignedLong(acctRec, 14, 2);
        acOpenMM = (int) parseUnsignedLong(acctRec, 16, 2);
        acOpenDD = (int) parseUnsignedLong(acctRec, 18, 2);
        acBal = parseSigned(acctRec, 20, 11, 2);
        acLastInt = parseSigned(acctRec, 31, 9, 2);
        acStatus = (char) (acctRec[40] & 0xFF);
        acYtdInt = parseSigned(acctRec, 41, 7, 2);
        acName = Arrays.copyOfRange(acctRec, 48, 68);
    }

    private void readTxn() {
        if (txnPos + TXN_LEN > txnData.length) {
            txnEof = true;
            return;
        }
        txnRec = Arrays.copyOfRange(txnData, txnPos, txnPos + TXN_LEN);
        txnPos += TXN_LEN;
        txNo = parseUnsignedLong(txnRec, 0, 8);
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    // 7000-DAY-NUMBER
    private int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
    }

    // --- Numeric & EBCDIC sign helpers ---

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            val = val * 10 + ((buf[off + i] & 0xFF) - '0');
        }
        return val;
    }

    private static BigDecimal parseSigned(byte[] buf, int off, int len, int scale) {
        long val = 0;
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            val = val * 10 + ((buf[off + i] & 0xFF) - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        int digit;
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
        if (neg) val = -val;
        return BigDecimal.valueOf(val, scale);
    }

    private static void writeSigned(byte[] buf, int off, int len, BigDecimal value, int scale) {
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        long absUnscaled = scaled.abs().unscaledValue().longValue();
        long mod = pow10(len);
        absUnscaled %= mod;
        if (absUnscaled == 0) neg = false;

        int lastDigit = (int) (absUnscaled % 10);
        long rest = absUnscaled / 10;
        for (int i = len - 2; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (rest % 10));
            rest /= 10;
        }
        char overpunch;
        if (!neg) {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        }
        buf[off + len - 1] = (byte) overpunch;
    }

    private static boolean fitsSigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal s = v.setScale(scale, RoundingMode.DOWN).abs();
        long max = pow10(intDigits + scale) - 1;
        return s.unscaledValue().compareTo(java.math.BigInteger.valueOf(max)) <= 0;
    }

    private static BigDecimal truncateSigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal s = v.setScale(scale, RoundingMode.DOWN);
        boolean neg = s.signum() < 0;
        java.math.BigInteger abs = s.abs().unscaledValue();
        java.math.BigInteger mod = java.math.BigInteger.TEN.pow(intDigits + scale);
        abs = abs.remainder(mod);
        if (abs.signum() == 0) return BigDecimal.ZERO.setScale(scale);
        return new BigDecimal(neg ? abs.negate() : abs, scale);
    }

    private static BigDecimal truncateUnsigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal s = v.setScale(scale, RoundingMode.DOWN).abs();
        java.math.BigInteger mod = java.math.BigInteger.TEN.pow(intDigits + scale);
        return new BigDecimal(s.unscaledValue().remainder(mod), scale);
    }

    private static int truncateUnsigned(int v, int digits) {
        int mod = (int) pow10(digits);
        return Math.abs(v) % mod;
    }

    private static long pow10(int n) {
        long r = 1;
        for (int i = 0; i < n; i++) r *= 10;
        return r;
    }

    private static boolean isLowValues(byte[] b) {
        for (byte x : b) {
            if (x != 0) return false;
        }
        return true;
    }

    private static void writeAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) return s.substring(0, len);
        return s + " ".repeat(len - s.length());
    }

    // --- Report PIC editing helpers ---

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal v) {
        BigDecimal s = truncateSigned(v, 7, 2);
        boolean neg = s.signum() < 0;
        long abs = s.abs().unscaledValue().longValue();
        String digits = String.format("%09d", abs);
        String intPart = digits.substring(0, 7);
        String decPart = digits.substring(7);
        String formattedInt = formatWithCommasZeroSuppress(intPart, 1);
        return formattedInt + "." + decPart + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal v) {
        BigDecimal s = truncateSigned(v, 5, 2);
        boolean neg = s.signum() < 0;
        long abs = s.abs().unscaledValue().longValue();
        String digits = String.format("%07d", abs);
        String intPart = digits.substring(0, 5);
        String decPart = digits.substring(5);
        String formattedInt = formatWithCommasZeroSuppress(intPart, 1);
        return formattedInt + "." + decPart + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal v) {
        BigDecimal s = truncateUnsigned(v, 4, 1);
        long abs = s.unscaledValue().longValue();
        if (abs == 0) return "       ";
        String digits = String.format("%05d", abs);
        String intPart = digits.substring(0, 4);
        String decPart = digits.substring(4);
        return formatWithCommasZeroSuppress(intPart, 1) + "." + decPart;
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal v) {
        BigDecimal s = truncateUnsigned(v, 3, 2);
        long abs = s.unscaledValue().longValue();
        if (abs == 0) return "      ";
        String digits = String.format("%05d", abs);
        String intPart = digits.substring(0, 3);
        String decPart = digits.substring(3);
        return formatWithCommasZeroSuppress(intPart, 1) + "." + decPart;
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal v) {
        BigDecimal s = truncateUnsigned(v, 1, 4);
        String digits = String.format("%05d", s.unscaledValue().longValue());
        return digits.charAt(0) + "." + digits.substring(1);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int v) {
        int val = truncateUnsigned(v, 5);
        String digits = String.format("%05d", val);
        return formatWithCommasZeroSuppress(digits, 1);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal v) {
        BigDecimal s = truncateSigned(v, 11, 2);
        boolean neg = s.signum() < 0;
        long abs = s.abs().unscaledValue().longValue();
        String digits = String.format("%013d", abs);
        String intPart = digits.substring(0, 11);
        String decPart = digits.substring(11);
        String formattedInt = formatFloatingPrefix(intPart, '$', true);
        return formattedInt + "." + decPart + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal v) {
        BigDecimal s = truncateSigned(v, 9, 2);
        boolean neg = s.signum() < 0;
        long abs = s.abs().unscaledValue().longValue();
        String digits = String.format("%012d", abs);
        String intPart = digits.substring(0, 10);
        String decPart = digits.substring(10);
        String formattedInt = formatFloatingPrefix(intPart, '-', neg);
        return formattedInt + "." + decPart;
    }

    private static String formatWithCommasZeroSuppress(String digits, int keepLast) {
        int len = digits.length();
        // Build with commas right-to-left
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < len; i++) {
            int rem = len - i;
            if (i > 0 && rem % 3 == 0) {
                sb.append(',');
            }
            sb.append(digits.charAt(i));
        }
        char[] out = sb.toString().toCharArray();
        // Suppress leading zeros and commas up to keepLast digit positions
        int digitCount = 0;
        int maxSuppress = len - keepLast;
        for (int i = 0; i < out.length; i++) {
            if (out[i] == ',') {
                out[i] = ' ';
            } else if (out[i] == '0' && digitCount < maxSuppress) {
                out[i] = ' ';
                digitCount++;
            } else {
                break;
            }
        }
        return new String(out);
    }

    // Floating prefix for PIC like $$,$$$,$$$,$$9 or -,---,---,--9.
    // Input `digits` has length equal to total float/digit positions (11 for bal, 10 for int).
    // Output has length = digits.length + commas.
    private static String formatFloatingPrefix(String digits, char prefixChar, boolean showPrefix) {
        int len = digits.length();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < len; i++) {
            int rem = len - i;
            if (i > 0 && rem % 3 == 0) {
                sb.append(',');
            }
            sb.append(digits.charAt(i));
        }
        char[] out = sb.toString().toCharArray();
        // Find position of first non-zero digit (stopping before the last digit so '0' stays).
        int lastDigitIdx = out.length - 1;
        int firstSig = lastDigitIdx;
        for (int i = 0; i < out.length; i++) {
            if (out[i] != ',' && out[i] != '0') {
                firstSig = i;
                break;
            }
        }
        // Clear everything before firstSig
        for (int i = 0; i < firstSig; i++) {
            out[i] = ' ';
        }
        if (showPrefix) {
            out[firstSig > 0 ? firstSig - 1 : 0] = prefixChar;
        }
        return new String(out);
    }
}
