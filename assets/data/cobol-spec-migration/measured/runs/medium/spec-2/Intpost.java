import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.BigInteger;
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

    private static final int MAX_RATES = 12;
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal RATE_018 = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_ADD = new BigDecimal("0.0015");
    private static final BigDecimal MIN_MAINT_BAL = new BigDecimal("1000.00");
    private static final BigDecimal MAINT_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_PER = new BigDecimal("2.50");
    private static final BigDecimal ZERO_2 = new BigDecimal("0.00");
    private static final BigDecimal ZERO_1 = new BigDecimal("0.0");
    private static final BigDecimal ZERO_4 = new BigDecimal("0.0000");

    private static final byte[] LOW_VALUES_4 = new byte[] {0, 0, 0, 0};

    private static class RateEntry {
        final String type;
        final BigDecimal min;
        final BigDecimal rate;

        RateEntry(String type, BigDecimal min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    private final Path dir;
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    private final RateEntry[] rateTable = new RateEntry[MAX_RATES];
    private int rateCnt = 0;

    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;

    private int wsPrevNo = 0;
    private byte[] wsPrevBranch = Arrays.copyOf(LOW_VALUES_4, 4);

    private BigDecimal wsAccum = ZERO_2;
    private int wsLastDay;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4; // Intentionally NOT reset per account
    private BigDecimal wsDaily = BigDecimal.ZERO;
    private BigDecimal wsAvg = BigDecimal.ZERO;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = ZERO_1;
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    private byte[] acctRec;
    private byte[] txnRec;
    private boolean acctEof = false;
    private boolean txnEof = false;

    private int acNo;
    private String acType;
    private byte[] acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;
    private boolean acBalDirty;
    private boolean acLastIntDirty;
    private boolean acYtdIntDirty;

    public Intpost(Path dir) {
        this.dir = dir;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost(Path.of(args[0])).run();
        System.exit(rc);
    }

    private int run() throws IOException {
        try {
            parmIn = new BufferedInputStream(Files.newInputStream(dir.resolve("PARMIN")));
            rateIn = new BufferedInputStream(Files.newInputStream(dir.resolve("RATEIN")));
            acctIn = new BufferedInputStream(Files.newInputStream(dir.resolve("ACCTIN")));
            txnIn = new BufferedInputStream(Files.newInputStream(dir.resolve("TXNIN")));
            acctOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("ACCTOUT")));
            rejOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("REJOUT")));
            rptOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("RPTOUT")));

            byte[] parmRec = readRecord(parmIn, PARM_LEN);
            if (parmRec == null) {
                return 12;
            }
            parseParm(parmRec);
            loadRates();

            wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            readNextAcct();
            readNextTxn();

            while (!acctEof) {
                if (acNo <= wsPrevNo) {
                    System.out.printf("INTPOST: ACCOUNT OUT OF SEQUENCE %08d%n", acNo);
                    return 16;
                }
                wsPrevNo = acNo;

                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES_4)) {
                        writeBranchTotal();
                    }
                    wsPrevBranch = Arrays.copyOf(acBranch, 4);
                }

                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = ZERO_1;
                wsFee = ZERO_2;
                wsExcFee = ZERO_2;
                wsFlag = ' ';
                wsLastDay = wsStartDay;

                while (!txnEof && parseUnsignedInt(txnRec, 0, 8) < acNo) {
                    writeReject("E1");
                    readNextTxn();
                }

                while (!txnEof && parseUnsignedInt(txnRec, 0, 8) == acNo) {
                    processTxn();
                    readNextTxn();
                }

                if (prmMm == 1) {
                    acYtdInt = ZERO_2;
                    acYtdIntDirty = true;
                }

                if (acStatus != 'C') {
                    processInterest();
                    processFees();
                }

                writeAccountAndDetail();
                readNextAcct();
            }

            while (!txnEof) {
                writeReject("E1");
                readNextTxn();
            }

            writeBranchTotal();
            writeTotalRecord("TOTAL   ", new byte[] {' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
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
        prmYyyy = parseUnsignedInt(rec, 0, 4);
        prmMm = parseUnsignedInt(rec, 4, 2);
        prmDd = parseUnsignedInt(rec, 6, 2);
        prmRunDate = prmYyyy * 10000 + prmMm * 100 + prmDd;
        prmFeeSw = (char) (rec[8] & 0xFF);
    }

    private void loadRates() throws IOException {
        while (true) {
            byte[] rec = readRecord(rateIn, RATE_LEN);
            if (rec == null) {
                break;
            }
            if (rateCnt < MAX_RATES) {
                String type = new String(rec, 0, 2, StandardCharsets.ISO_8859_1);
                BigDecimal min = parseUnsignedDecimal(rec, 2, 9, 0);
                BigDecimal rate = parseUnsignedDecimal(rec, 11, 5, 4);
                rateTable[rateCnt++] = new RateEntry(type, min, rate);
            }
        }
    }

    private void readNextAcct() throws IOException {
        acctRec = readRecord(acctIn, ACCT_LEN);
        if (acctRec == null) {
            acctEof = true;
            return;
        }
        acNo = parseUnsignedInt(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch = Arrays.copyOfRange(acctRec, 10, 14);
        acOpenYy = parseUnsignedInt(acctRec, 14, 2);
        acOpenMm = parseUnsignedInt(acctRec, 16, 2);
        acOpenDd = parseUnsignedInt(acctRec, 18, 2);
        acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        acLastInt = parseSignedDecimal(acctRec, 31, 9, 2);
        acStatus = (char) (acctRec[40] & 0xFF);
        acYtdInt = parseSignedDecimal(acctRec, 41, 7, 2);
        acName = new String(acctRec, 48, 20, StandardCharsets.ISO_8859_1);
        acBalDirty = false;
        acLastIntDirty = false;
        acYtdIntDirty = false;
    }

    private void readNextTxn() throws IOException {
        txnRec = readRecord(txnIn, TXN_LEN);
        if (txnRec == null) {
            txnEof = true;
        }
    }

    private void processTxn() throws IOException {
        String rejCode = null;
        if (!isUnsignedNumeric(txnRec, 17, 9)) {
            writeReject("E2");
            return;
        }
        int txDate = parseUnsignedInt(txnRec, 8, 8);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            writeReject("E4");
            return;
        }
        if (acStatus == 'C') {
            writeReject("E5");
            return;
        }

        int txYyyy = txDate / 10000;
        int txMm = (txDate / 100) % 100;
        int txDd = txDate % 100;
        int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
        int wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = storeSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2, false);
        wsLastDay = wsTxnDay;

        char txCode = (char) (txnRec[16] & 0xFF);
        BigDecimal txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);

        switch (txCode) {
            case 'D': {
                BigDecimal next = addOnSizeError(acBal, txAmt, 9, 2);
                if (next == null) {
                    rejCode = "E6";
                } else {
                    acBal = next;
                    acBalDirty = true;
                }
                break;
            }
            case 'W':
                acBal = storeSigned(acBal.subtract(txAmt), 9, 2, false);
                acBalDirty = true;
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = storeSigned(acBal.add(txAmt), 9, 2, false);
                acBalDirty = true;
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = storeSigned(acBal.subtract(txAmt), 9, 2, false);
                acBalDirty = true;
                break;
            default:
                rejCode = "E3";
                break;
        }

        if (rejCode != null) {
            writeReject(rejCode);
        }
    }

    private void processInterest() {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = storeSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2, false);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            BigDecimal num = wsAccum.multiply(RATE_018);
            BigDecimal quot = num.divide(BigDecimal.valueOf(wsYearDays), 36, RoundingMode.DOWN);
            wsInt = storeSigned(quot, 7, 2, false);
        } else {
            int monthDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal avgQuot = wsAccum.divide(BigDecimal.valueOf(monthDays), 36, RoundingMode.DOWN);
            wsAvg = storeSigned(avgQuot, 9, 0, true);

            for (int i = 0; i < rateCnt; i++) {
                RateEntry e = rateTable[i];
                if (e.type.equals(acType) && wsAvg.compareTo(e.min) >= 0) {
                    wsRate = e.rate;
                }
            }

            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
            int wsAge = wsRunDay - openDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = storeUnsigned(wsRate.add(LOYALTY_ADD), 1, 4, false);
            }

            BigDecimal dailyQuot = wsRate.divide(BigDecimal.valueOf(wsYearDays), 36, RoundingMode.DOWN);
            wsDaily = storeUnsigned(dailyQuot, 1, 8, false);
            wsInt = storeSigned(wsAccum.multiply(wsDaily), 7, 2, true);
            wsTax = storeUnsigned(wsInt.multiply(TAX_RATE), 5, 1, false);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = ZERO_1;
            }
        }

        acBal = storeSigned(acBal.add(wsInt).subtract(wsTax), 9, 2, false);
        acBalDirty = true;
        acLastInt = storeSigned(wsInt, 7, 2, false);
        acLastIntDirty = true;

        BigDecimal nextYtd = addOnSizeError(acYtdInt, wsInt, 5, 2);
        if (nextYtd == null) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
            acYtdIntDirty = true;
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(MIN_MAINT_BAL) < 0) {
            wsFee = MAINT_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = storeUnsigned(acBal, 5, 2, false);
            }
            acBal = storeSigned(acBal.subtract(wsFee), 9, 2, false);
            acBalDirty = true;
        }

        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = storeUnsigned(BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_PER), 3, 2, false);
            acBal = storeSigned(acBal.subtract(wsExcFee), 9, 2, false);
            acBalDirty = true;
        }
    }

    private void writeAccountAndDetail() throws IOException {
        if (acBalDirty) {
            encodeSignedDecimal(acctRec, 20, 11, acBal);
        }
        if (acLastIntDirty) {
            encodeSignedDecimal(acctRec, 31, 9, acLastInt);
        }
        if (acYtdIntDirty) {
            encodeSignedDecimal(acctRec, 41, 7, acYtdInt);
        }
        acctOut.write(acctRec, 0, ACCT_LEN);

        wsFee = storeUnsigned(wsFee.add(wsExcFee), 5, 2, false);

        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(acName, 0, 12);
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
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        rptOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1), 0, RPT_LEN);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = storeSigned(brBal.add(acBal), 11, 2, false);
        gtBal = storeSigned(gtBal.add(acBal), 11, 2, false);
        brInt = storeSigned(brInt.add(wsInt), 9, 2, false);
        gtInt = storeSigned(gtInt.add(wsInt), 9, 2, false);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalRecord("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotalRecord(String label, byte[] branchBytes, int cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');
        byte[] lblBytes = label.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(lblBytes, 0, rec, 0, 8);
        System.arraycopy(branchBytes, 0, rec, 9, 4);
        copyAscii(rec, 14, formatRlCnt(cnt));
        copyAscii(rec, 21, formatRlBal(bal));
        copyAscii(rec, 40, formatRlInt(intl));
        rptOut.write(rec, 0, RPT_LEN);
    }

    private void writeReject(String code) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        copyAscii(rec, 0, String.format("%04d", wsRejSeq));
        copyAscii(rec, 4, code);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.write(rec, 0, REJ_LEN);
    }

    private static int dayNumber(int year, int month, int day) {
        int quot = year / 4;
        int rem = year % 4;
        int dayno = year * 365 + quot + CUM_DAY[month - 1] + day;
        if (rem == 0 && month < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static BigDecimal storeSigned(BigDecimal val, int intDigits, int scale, boolean rounded) {
        RoundingMode mode = rounded ? RoundingMode.HALF_UP : RoundingMode.DOWN;
        BigDecimal scaled = val.setScale(scale, mode);
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger unscaled = scaled.unscaledValue().remainder(limit);
        return new BigDecimal(unscaled, scale);
    }

    private static BigDecimal storeUnsigned(BigDecimal val, int intDigits, int scale, boolean rounded) {
        return storeSigned(val.abs(), intDigits, scale, rounded);
    }

    private static BigDecimal addOnSizeError(BigDecimal cur, BigDecimal delta, int intDigits, int scale) {
        BigDecimal sum = cur.add(delta).setScale(scale, RoundingMode.DOWN);
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        if (sum.unscaledValue().abs().compareTo(limit) >= 0) {
            return null;
        }
        return sum;
    }

    private static String formatRdBal(BigDecimal val) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = storeUnsigned(val, 7, 2, false);
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.valueOf(100)).longValue();
        int fracPart = unscaled.remainder(BigInteger.valueOf(100)).intValue();
        String intStr = formatWithCommasZeroSuppressed(intPart, 7);
        return String.format("%s.%02d%c", intStr, fracPart, neg ? '-' : ' ');
    }

    private static String formatRdInt(BigDecimal val) {
        // ZZ,ZZ9.99CR (11 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = storeUnsigned(val, 5, 2, false);
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.valueOf(100)).longValue();
        int fracPart = unscaled.remainder(BigInteger.valueOf(100)).intValue();
        String intStr = formatWithCommasZeroSuppressed(intPart, 5);
        return String.format("%s.%02d%s", intStr, fracPart, neg ? "CR" : "  ");
    }

    private static String formatRdTax(BigDecimal val) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        BigDecimal abs = storeUnsigned(val, 4, 1, false);
        if (abs.signum() == 0) {
            return "       ";
        }
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.TEN).longValue();
        int fracPart = unscaled.remainder(BigInteger.TEN).intValue();
        String intStr = formatWithCommasZeroSuppressed(intPart, 4);
        return String.format("%s.%d", intStr, fracPart);
    }

    private static String formatRdFee(BigDecimal val) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        BigDecimal abs = storeUnsigned(val, 3, 2, false);
        if (abs.signum() == 0) {
            return "      ";
        }
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.valueOf(100)).longValue();
        int fracPart = unscaled.remainder(BigInteger.valueOf(100)).intValue();
        return String.format("%3d.%02d", intPart, fracPart);
    }

    private static String formatRdRate(BigDecimal val) {
        // 9.9(4) (6 chars)
        BigDecimal abs = storeUnsigned(val, 1, 4, false);
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.valueOf(10000)).longValue();
        int fracPart = unscaled.remainder(BigInteger.valueOf(10000)).intValue();
        return String.format("%d.%04d", intPart, fracPart);
    }

    private static String formatRlCnt(int cnt) {
        // ZZ,ZZ9 (6 chars)
        return formatWithCommasZeroSuppressed(cnt % 100000, 5);
    }

    private static String formatRlBal(BigDecimal val) {
        // $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = storeUnsigned(val, 11, 2, false);
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.valueOf(100)).longValue();
        int fracPart = unscaled.remainder(BigInteger.valueOf(100)).intValue();
        String core = "$" + formatPlainWithCommas(intPart);
        return String.format("%14s.%02d%c", core, fracPart, neg ? '-' : ' ');
    }

    private static String formatRlInt(BigDecimal val) {
        // -,---,---,--9.99 (16 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = storeUnsigned(val, 9, 2, false);
        BigInteger unscaled = abs.unscaledValue();
        long intPart = unscaled.divide(BigInteger.valueOf(100)).longValue();
        int fracPart = unscaled.remainder(BigInteger.valueOf(100)).intValue();
        String core = (neg ? "-" : "") + formatPlainWithCommas(intPart);
        return String.format("%13s.%02d", core, fracPart);
    }

    private static String formatPlainWithCommas(long value) {
        String digits = Long.toString(value);
        StringBuilder sb = new StringBuilder();
        int len = digits.length();
        for (int i = 0; i < len; i++) {
            if (i > 0 && (len - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(digits.charAt(i));
        }
        return sb.toString();
    }

    private static String formatWithCommasZeroSuppressed(long value, int maxDigits) {
        String digits = String.format("%0" + maxDigits + "d", value);
        StringBuilder sb = new StringBuilder();
        boolean started = false;
        for (int i = 0; i < maxDigits; i++) {
            char c = digits.charAt(i);
            if (i > 0 && (maxDigits - i) % 3 == 0) {
                sb.append(started ? ',' : ' ');
            }
            if (c != '0' || i == maxDigits - 1) {
                started = true;
            }
            sb.append(started ? c : ' ');
        }
        return sb.toString();
    }

    private static boolean isUnsignedNumeric(byte[] rec, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = rec[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] rec, int off, int len) {
        int val = 0;
        for (int i = 0; i < len; i++) {
            int b = rec[off + i] & 0xFF;
            val = val * 10 + (b - '0');
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] rec, int off, int len, int scale) {
        String s = new String(rec, off, len, StandardCharsets.ISO_8859_1);
        return new BigDecimal(new BigInteger(s), scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] rec, int off, int len, int scale) {
        StringBuilder digits = new StringBuilder(len);
        for (int i = 0; i < len - 1; i++) {
            digits.append((char) (rec[off + i] & 0xFF));
        }
        char last = (char) (rec[off + len - 1] & 0xFF);
        boolean neg = false;
        int posIdx = POS_OVERPUNCH.indexOf(last);
        if (posIdx >= 0) {
            digits.append((char) ('0' + posIdx));
        } else {
            int negIdx = NEG_OVERPUNCH.indexOf(last);
            if (negIdx >= 0) {
                digits.append((char) ('0' + negIdx));
                neg = true;
            } else {
                digits.append(last);
            }
        }
        BigInteger bi = new BigInteger(digits.toString());
        if (neg) {
            bi = bi.negate();
        }
        return new BigDecimal(bi, scale);
    }

    private static void encodeSignedDecimal(byte[] rec, int off, int len, BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigInteger abs = val.unscaledValue().abs();
        BigInteger limit = BigInteger.TEN.pow(len);
        abs = abs.remainder(limit);
        String s = abs.toString();
        int pad = len - s.length();
        for (int i = 0; i < pad; i++) {
            rec[off + i] = (byte) '0';
        }
        for (int i = 0; i < s.length() - 1; i++) {
            rec[off + pad + i] = (byte) s.charAt(i);
        }
        int lastDigit = s.charAt(s.length() - 1) - '0';
        char over = (neg && abs.signum() != 0)
            ? NEG_OVERPUNCH.charAt(lastDigit)
            : POS_OVERPUNCH.charAt(lastDigit);
        rec[off + len - 1] = (byte) over;
    }

    private static void copyAscii(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) s.charAt(i);
        }
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int total = 0;
        while (total < len) {
            int n = in.read(buf, total, len - total);
            if (n < 0) {
                return null;
            }
            total += n;
        }
        return buf;
    }

    private static void closeQuietly(InputStream in) {
        if (in != null) {
            try {
                in.close();
            } catch (IOException ignored) {
            }
        }
    }

    private static void closeQuietly(OutputStream out) {
        if (out != null) {
            try {
                out.close();
            } catch (IOException ignored) {
            }
        }
    }
}
