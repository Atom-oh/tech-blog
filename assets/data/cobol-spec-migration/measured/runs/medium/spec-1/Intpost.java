import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.MathContext;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final byte[] LOW_VALUES = {0, 0, 0, 0};
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal RATE_018 = new BigDecimal("0.18");
    private static final BigDecimal RATE_0154 = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal MIN_BAL_FEE = new BigDecimal("7.50");
    private static final BigDecimal LOW_BAL_LIMIT = new BigDecimal("1000.00");
    private static final BigDecimal EXC_WD_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal ZERO_2 = new BigDecimal("0.00");
    private static final BigDecimal ZERO_1 = new BigDecimal("0.0");
    private static final BigDecimal ZERO_4 = new BigDecimal("0.0000");

    private static final BigDecimal LIMIT_AC_BAL = new BigDecimal("1000000000");   // 9 int digits
    private static final BigDecimal LIMIT_YTD_INT = new BigDecimal("100000");      // 5 int digits

    private static final class RateEntry {
        final String type;
        final long min;
        final BigDecimal rate;

        RateEntry(String type, long min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    private final RateEntry[] rateTable = new RateEntry[12];
    private int rateCnt = 0;

    private int runDate;
    private int runYyyy;
    private int runMm;
    private int runDd;
    private byte feeSw;
    private int startDate;
    private int startDay;
    private int runDay;
    private int yearDays;

    // Persistent across accounts (initialized once)
    private long prevNo = 0;
    private byte[] prevBranch = Arrays.copyOf(LOW_VALUES, 4);
    private BigDecimal wsRate = ZERO_4;
    private int wsRejSeq = 0;

    private long brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private long gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Per-account work areas
    private BigDecimal wsAccum = ZERO_2;
    private int wsWdCnt = 0;
    private int wsLastDay = 0;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = ZERO_1;
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private byte wsFlag = ' ';

    // Current records
    private byte[] acctBuf;
    private long acNo;
    private String acType;
    private byte[] acBranch = new byte[4];
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private byte acStatus;
    private BigDecimal acYtdInt;
    private boolean acctEof = false;

    private byte[] txnBuf;
    private long txNo;
    private int txDate;
    private byte txCode;
    private boolean txAmtNumeric;
    private BigDecimal txAmt;
    private boolean txnEof = false;

    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(12);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmIn = Files.newInputStream(dir.resolve("PARMIN"));
        rateIn = Files.newInputStream(dir.resolve("RATEIN"));
        acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
        txnIn = Files.newInputStream(dir.resolve("TXNIN"));
        acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
        rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
        rptOut = Files.newOutputStream(dir.resolve("RPTOUT"));

        int rc = 0;
        try {
            byte[] parm = readRecord(parmIn, PARM_LEN);
            if (parm == null) {
                return 12;
            }
            parseParm(parm);

            byte[] rateRec;
            while ((rateRec = readRecord(rateIn, RATE_LEN)) != null) {
                if (rateCnt < 12) {
                    String rType = new String(rateRec, 0, 2, StandardCharsets.ISO_8859_1);
                    long rMin = parseUnsignedLong(rateRec, 2, 9);
                    BigDecimal rRate = parseUnsignedDecimal(rateRec, 11, 5, 4);
                    rateTable[rateCnt++] = new RateEntry(rType, rMin, rRate);
                }
            }

            runDay = dayNumber(runYyyy, runMm, runDd);
            yearDays = (runYyyy % 4 == 0) ? 366 : 365;
            startDate = runYyyy * 10000 + runMm * 100 + 1;
            startDay = dayNumber(runYyyy, runMm, 1);

            readNextAcct();
            readNextTxn();

            while (!acctEof) {
                if (acNo <= prevNo) {
                    rc = 16;
                    return rc;
                }
                prevNo = acNo;

                if (!Arrays.equals(acBranch, prevBranch)) {
                    if (!Arrays.equals(prevBranch, LOW_VALUES)) {
                        writeBranchTotal();
                    }
                    prevBranch = Arrays.copyOf(acBranch, 4);
                }

                // Reset per-account fields (wsRate intentionally NOT reset)
                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = ZERO_1;
                wsFee = ZERO_2;
                wsExcFee = ZERO_2;
                wsFlag = ' ';
                wsLastDay = startDay;

                while (!txnEof && txNo < acNo) {
                    writeReject("E1");
                    readNextTxn();
                }

                while (!txnEof && txNo == acNo) {
                    processTxn();
                    readNextTxn();
                }

                if (runMm == 1) {
                    acYtdInt = ZERO_2;
                }

                if (acStatus != 'C') {
                    calcInterest();
                    calcFees();
                }

                writeAccountAndReport();
                readNextAcct();
            }

            while (!txnEof) {
                writeReject("E1");
                readNextTxn();
            }

            writeBranchTotal();
            writeGrandTotal();
            return 0;
        } finally {
            closeQuietly(parmIn);
            closeQuietly(rateIn);
            closeQuietly(acctIn);
            closeQuietly(txnIn);
            closeQuietly(acctOut);
            closeQuietly(rejOut);
            closeQuietly(rptOut);
        }
    }

    private void parseParm(byte[] rec) {
        runDate = (int) parseUnsignedLong(rec, 0, 8);
        runYyyy = (int) parseUnsignedLong(rec, 0, 4);
        runMm = (int) parseUnsignedLong(rec, 4, 2);
        runDd = (int) parseUnsignedLong(rec, 6, 2);
        feeSw = rec[8];
    }

    private void readNextAcct() throws IOException {
        byte[] rec = readRecord(acctIn, ACCT_LEN);
        if (rec == null) {
            acctEof = true;
            return;
        }
        acctBuf = rec;
        acNo = parseUnsignedLong(rec, 0, 8);
        acType = new String(rec, 8, 2, StandardCharsets.ISO_8859_1);
        System.arraycopy(rec, 10, acBranch, 0, 4);
        acOpenYy = (int) parseUnsignedLong(rec, 14, 2);
        acOpenMm = (int) parseUnsignedLong(rec, 16, 2);
        acOpenDd = (int) parseUnsignedLong(rec, 18, 2);
        acBal = parseSignedDecimal(rec, 20, 11, 2);
        acLastInt = parseSignedDecimal(rec, 31, 9, 2);
        acStatus = rec[40];
        acYtdInt = parseSignedDecimal(rec, 41, 7, 2);
    }

    private void readNextTxn() throws IOException {
        byte[] rec = readRecord(txnIn, TXN_LEN);
        if (rec == null) {
            txnEof = true;
            return;
        }
        txnBuf = rec;
        txNo = parseUnsignedLong(rec, 0, 8);
        txDate = (int) parseUnsignedLong(rec, 8, 8);
        txCode = rec[16];
        txAmtNumeric = isAllDigits(rec, 17, 9);
        txAmt = txAmtNumeric ? parseUnsignedDecimal(rec, 17, 9, 2) : ZERO_2;
    }

    private void processTxn() throws IOException {
        String rejCode = "";
        if (!txAmtNumeric) {
            writeReject("E2");
            return;
        }
        if (txDate < startDate || txDate > runDate) {
            writeReject("E4");
            return;
        }
        if (acStatus == 'C') {
            writeReject("E5");
            return;
        }

        int txY = txDate / 10000;
        int txM = (txDate / 100) % 100;
        int txD = txDate % 100;
        int txnDay = dayNumber(txY, txM, txD);
        int wsDays = fitUnsignedInt(txnDay - wsLastDay, 3);
        wsAccum = fitSignedDecimal(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = txnDay;

        switch (txCode) {
            case 'D' -> {
                BigDecimal newBal = acBal.add(txAmt);
                if (newBal.abs().compareTo(LIMIT_AC_BAL) >= 0) {
                    rejCode = "E6";
                } else {
                    acBal = newBal;
                }
            }
            case 'W' -> {
                acBal = fitSignedDecimal(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = fitUnsignedInt(wsWdCnt + 1, 1);
            }
            case 'R' -> {
                acBal = fitSignedDecimal(acBal.add(txAmt), 9, 2);
                wsWdCnt = fitUnsignedInt(wsWdCnt - 1, 1);
            }
            case 'F' -> {
                acBal = fitSignedDecimal(acBal.subtract(txAmt), 9, 2);
            }
            default -> rejCode = "E3";
        }

        if (!rejCode.isEmpty()) {
            writeReject(rejCode);
        }
    }

    private void calcInterest() {
        int wsDays = fitUnsignedInt(runDay - wsLastDay + 1, 3);
        wsAccum = fitSignedDecimal(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        if (acStatus == 'H') {
            return;
        }

        BigDecimal bdYearDays = BigDecimal.valueOf(yearDays);
        if (wsAccum.signum() < 0) {
            BigDecimal rawInt = wsAccum.multiply(RATE_018).divide(bdYearDays, 2, RoundingMode.DOWN);
            wsInt = fitSignedDecimal(rawInt, 7, 2);
        } else {
            wsDays = fitUnsignedInt(runDay - startDay + 1, 3);
            BigDecimal rawAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), MathContext.DECIMAL128)
                    .setScale(0, RoundingMode.HALF_UP);
            long wsAvg = fitSignedDecimal(rawAvg, 9, 0).longValueExact();

            for (int i = 0; i < rateCnt; i++) {
                RateEntry e = rateTable[i];
                if (e.type.equals(acType) && wsAvg >= e.min) {
                    wsRate = e.rate;
                }
            }

            int openYyyy = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
            int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
            int wsAge = runDay - openDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = fitUnsignedDecimal(wsRate.add(LOYALTY_BONUS), 1, 4);
            }

            BigDecimal wsDaily = fitUnsignedDecimal(
                    wsRate.divide(bdYearDays, 8, RoundingMode.DOWN), 1, 8);
            wsInt = fitSignedDecimal(
                    wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP), 7, 2);
            wsTax = fitUnsignedDecimal(
                    wsInt.multiply(RATE_0154).setScale(1, RoundingMode.DOWN), 5, 1);
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = ZERO_1;
            }
        }

        // 4000-POST
        acBal = fitSignedDecimal(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = fitSignedDecimal(wsInt, 7, 2);
        BigDecimal newYtd = acYtdInt.add(wsInt);
        if (newYtd.abs().compareTo(LIMIT_YTD_INT) >= 0) {
            wsFlag = '*';
        } else {
            acYtdInt = newYtd;
        }
    }

    private void calcFees() {
        if ("CK".equals(acType) && feeSw == 'Y' && acBal.compareTo(LOW_BAL_LIMIT) < 0) {
            wsFee = MIN_BAL_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = fitUnsignedDecimal(acBal, 5, 2);
            }
            acBal = fitSignedDecimal(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = fitUnsignedDecimal(
                    EXC_WD_UNIT.multiply(BigDecimal.valueOf(wsWdCnt - 6)), 3, 2);
            acBal = fitSignedDecimal(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccountAndReport() throws IOException {
        encodeSignedDecimal(acctBuf, 20, 11, acBal, 2);
        encodeSignedDecimal(acctBuf, 31, 9, acLastInt, 2);
        encodeSignedDecimal(acctBuf, 41, 7, acYtdInt, 2);
        acctOut.write(acctBuf);

        wsFee = fitUnsignedDecimal(wsFee.add(wsExcFee), 5, 2);

        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');
        writeUnsignedLong(rpt, 0, 8, acNo);
        System.arraycopy(acctBuf, 48, rpt, 9, 12);
        writeBytes(rpt, 22, formatPicBalDetail(acBal));       // 13
        writeBytes(rpt, 36, formatPicIntDetail(wsInt));       // 11
        writeBytes(rpt, 48, formatPicTaxDetail(wsTax));       // 7
        writeBytes(rpt, 56, formatPicFeeDetail(wsFee));       // 6
        writeBytes(rpt, 63, formatPicRate(wsRate));           // 6
        rpt[70] = wsFlag;
        rptOut.write(rpt);

        brCnt = fitUnsignedLong(brCnt + 1, 3);
        gtCnt = fitUnsignedLong(gtCnt + 1, 5);
        brBal = fitSignedDecimal(brBal.add(acBal), 11, 2);
        gtBal = fitSignedDecimal(gtBal.add(acBal), 11, 2);
        brInt = fitSignedDecimal(brInt.add(wsInt), 9, 2);
        gtInt = fitSignedDecimal(gtInt.add(wsInt), 9, 2);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalLine("BRANCH  ", prevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeGrandTotal() throws IOException {
        writeTotalLine("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
    }

    private void writeTotalLine(String text, byte[] branch, long cnt, BigDecimal bal, BigDecimal intr)
            throws IOException {
        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');
        writeBytes(rpt, 0, text);
        System.arraycopy(branch, 0, rpt, 9, 4);
        writeBytes(rpt, 14, formatPicCntTotal(cnt));          // 6
        writeBytes(rpt, 21, formatPicBalTotal(bal));          // 18
        writeBytes(rpt, 40, formatPicIntTotal(intr));         // 16
        rptOut.write(rpt);
    }

    private void writeReject(String code) throws IOException {
        wsRejSeq = fitUnsignedInt(wsRejSeq + 1, 4);
        byte[] rej = new byte[REJ_LEN];
        Arrays.fill(rej, (byte) ' ');
        writeUnsignedLong(rej, 0, 4, wsRejSeq);
        rej[4] = (byte) code.charAt(0);
        rej[5] = (byte) code.charAt(1);
        System.arraycopy(txnBuf, 0, rej, 6, TXN_LEN);
        rejOut.write(rej);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int d = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            d -= 1;
        }
        return d;
    }

    private static int fitUnsignedInt(int value, int digits) {
        int mod = (int) pow10(digits);
        return Math.abs(value) % mod;
    }

    private static long fitUnsignedLong(long value, int digits) {
        long mod = pow10(digits);
        return Math.abs(value) % mod;
    }

    private static BigDecimal fitUnsignedDecimal(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger unscaled = scaled.unscaledValue().abs().mod(mod);
        return new BigDecimal(unscaled, scale);
    }

    private static BigDecimal fitSignedDecimal(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger raw = scaled.unscaledValue();
        BigInteger mag = raw.abs().mod(mod);
        if (raw.signum() < 0 && mag.signum() != 0) {
            mag = mag.negate();
        }
        return new BigDecimal(mag, scale);
    }

    private static long pow10(int n) {
        long r = 1;
        for (int i = 0; i < n; i++) {
            r *= 10;
        }
        return r;
    }

    // Picture editing helpers
    private static String formatPicBalDetail(BigDecimal val) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        String digits = rightDigits(val, 7, 2);
        String body = editPattern(digits, "Z,ZZZ,ZZ9.99", (char) 0, false);
        char sign = val.signum() < 0 ? '-' : ' ';
        return body + sign;
    }

    private static String formatPicIntDetail(BigDecimal val) {
        // ZZ,ZZ9.99CR (11 chars)
        String digits = rightDigits(val, 5, 2);
        String body = editPattern(digits, "ZZ,ZZ9.99", (char) 0, false);
        return body + (val.signum() < 0 ? "CR" : "  ");
    }

    private static String formatPicTaxDetail(BigDecimal val) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (val.signum() == 0) {
            return "       ";
        }
        String digits = rightDigits(val, 4, 1);
        return editPattern(digits, "Z,ZZ9.9", (char) 0, false);
    }

    private static String formatPicFeeDetail(BigDecimal val) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (val.signum() == 0) {
            return "      ";
        }
        String digits = rightDigits(val, 3, 2);
        return editPattern(digits, "ZZ9.99", (char) 0, false);
    }

    private static String formatPicRate(BigDecimal val) {
        // 9.9(4) (6 chars)
        String digits = rightDigits(val, 1, 4);
        return digits.charAt(0) + "." + digits.substring(1);
    }

    private static String formatPicCntTotal(long val) {
        // ZZ,ZZ9 (6 chars)
        String digits = rightDigits(BigDecimal.valueOf(val), 5, 0);
        return editPattern(digits, "ZZ,ZZ9", (char) 0, false);
    }

    private static String formatPicBalTotal(BigDecimal val) {
        // $$,$$$,$$$,$$9.99- (18 chars; 10 $ + 1 9 = 11 slots)
        String digits = rightDigits(val, 11, 2);
        String body = editPattern(digits, "$$,$$$,$$$,$$9.99", '$', true);
        char sign = val.signum() < 0 ? '-' : ' ';
        return body + sign;
    }

    private static String formatPicIntTotal(BigDecimal val) {
        // -,---,---,--9.99 (16 chars; 9 - + 1 9 = 10 slots, leftmost holds - for 9-digit max)
        String digits = rightDigits(val, 10, 2);
        boolean neg = val.signum() < 0;
        return editPattern(digits, "-,---,---,--9.99", '-', neg);
    }

    private static String rightDigits(BigDecimal val, int intDigits, int scale) {
        int total = intDigits + scale;
        BigInteger mod = BigInteger.TEN.pow(total);
        BigInteger unscaled = val.setScale(scale, RoundingMode.DOWN).unscaledValue().abs().mod(mod);
        String s = unscaled.toString();
        if (s.length() < total) {
            return "0".repeat(total - s.length()) + s;
        }
        return s;
    }

    private static String editPattern(String digits, String pattern, char floatChar, boolean emitFloat) {
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean started = false;
        int lastFloatPos = -1;

        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == '9') {
                started = true;
                out[i] = digits.charAt(di++);
            } else if (p == 'Z' || (floatChar != 0 && p == floatChar)) {
                char d = digits.charAt(di++);
                if (started || d != '0') {
                    started = true;
                    out[i] = d;
                } else {
                    out[i] = ' ';
                    if (floatChar != 0 && p == floatChar) {
                        lastFloatPos = i;
                    }
                }
            } else if (p == ',') {
                out[i] = started ? ',' : ' ';
                if (!started && floatChar != 0) {
                    lastFloatPos = i;
                }
            } else {
                out[i] = p;
            }
        }

        if (emitFloat && floatChar != 0 && lastFloatPos >= 0) {
            out[lastFloatPos] = floatChar;
        }
        return new String(out);
    }

    // Binary / display I/O helpers
    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                return null;
            }
            off += n;
        }
        return buf;
    }

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long unscaled = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        long val = 0;
        for (int i = off; i < off + len - 1; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int d;
        if (last >= '0' && last <= '9') {
            d = last - '0';
        } else {
            int pi = POS_OVERPUNCH.indexOf(last);
            if (pi >= 0) {
                d = pi;
            } else {
                int ni = NEG_OVERPUNCH.indexOf(last);
                if (ni >= 0) {
                    d = ni;
                    neg = true;
                } else {
                    d = 0;
                }
            }
        }
        val = val * 10 + d;
        if (neg && val != 0) {
            val = -val;
        }
        return BigDecimal.valueOf(val, scale);
    }

    private static void encodeSignedDecimal(byte[] buf, int off, int len, BigDecimal val, int scale) {
        BigInteger mod = BigInteger.TEN.pow(len);
        BigInteger raw = val.setScale(scale, RoundingMode.DOWN).unscaledValue();
        boolean neg = raw.signum() < 0;
        BigInteger mag = raw.abs().mod(mod);
        if (mag.signum() == 0) {
            neg = false;
        }
        String s = mag.toString();
        if (s.length() < len) {
            s = "0".repeat(len - s.length()) + s;
        }
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
        int lastDigit = s.charAt(len - 1) - '0';
        char over = neg ? NEG_OVERPUNCH.charAt(lastDigit) : POS_OVERPUNCH.charAt(lastDigit);
        buf[off + len - 1] = (byte) over;
    }

    private static void writeUnsignedLong(byte[] buf, int off, int len, long val) {
        long mod = pow10(len);
        long v = Math.abs(val) % mod;
        for (int i = len - 1; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (v % 10));
            v /= 10;
        }
    }

    private static void writeBytes(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    private static void closeQuietly(AutoCloseable c) {
        if (c != null) {
            try {
                c.close();
            } catch (Exception ignored) {
            }
        }
    }
}
