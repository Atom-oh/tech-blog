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
    private static final String POS_SIGN = "{ABCDEFGHI";
    private static final String NEG_SIGN = "}JKLMNOPQR";
    private static final byte[] LOW_VALUES = { 0, 0, 0, 0 };
    private static final byte[] SPACES_4 = { ' ', ' ', ' ', ' ' };

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal LOW_BAL_LIMIT = new BigDecimal("1000.00");
    private static final BigDecimal LOW_BAL_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ZERO_0 = BigDecimal.ZERO.setScale(0);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1);
    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4);

    private static final class RateEntry {
        final String type;
        final BigDecimal min;
        final BigDecimal rate;

        RateEntry(String type, BigDecimal min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    // Input/Output streams
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    // EOF flags & buffers
    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    private final byte[] parmBuf = new byte[PARM_LEN];
    private final byte[] rateBuf = new byte[RATE_LEN];
    private final byte[] acctBuf = new byte[ACCT_LEN];
    private final byte[] txnBuf = new byte[TXN_LEN];

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Rate table
    private int rateCnt = 0;
    private final RateEntry[] rateTable = new RateEntry[MAX_RATES];

    // Account fields (current record)
    private int acNo;
    private String acType;
    private byte[] acBranch = new byte[4];
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // Transaction fields (current record)
    private int txNo;
    private int txDate;
    private char txCode;
    private BigDecimal txAmt;

    // Working storage
    private int wsPrevNo = 0;
    private byte[] wsPrevBranch = LOW_VALUES.clone();
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsOpenDay;
    private int wsYearDays;
    private int wsDays;
    private int wsAge;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4; // intentionally NOT reset per account
    private BigDecimal wsDaily;
    private BigDecimal wsAccum;
    private BigDecimal wsAvg;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private String wsRejCode;
    private int wsRejSeq = 0;
    private char wsFlag;

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    private int returnCode = 0;

    public static void main(String[] args) {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost app = new Intpost();
        int rc;
        try {
            rc = app.run(Path.of(args[0]));
        } catch (IOException e) {
            e.printStackTrace(System.err);
            rc = 1;
        }
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        try {
            parmIn = Files.newInputStream(dir.resolve("PARMIN"));
            rateIn = Files.newInputStream(dir.resolve("RATEIN"));
            acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
            txnIn = Files.newInputStream(dir.resolve("TXNIN"));
            acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
            rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
            rptOut = Files.newOutputStream(dir.resolve("RPTOUT"));

            if (!readExact(parmIn, parmBuf, PARM_LEN)) {
                returnCode = 12;
                return returnCode;
            }
            prmYyyy = parseUnsignedInt(parmBuf, 0, 4);
            prmMm = parseUnsignedInt(parmBuf, 4, 2);
            prmDd = parseUnsignedInt(parmBuf, 6, 2);
            prmRunDate = parseUnsignedInt(parmBuf, 0, 8);
            prmFeeSw = (char) (parmBuf[8] & 0xFF);

            while (!rateEof) {
                if (!readExact(rateIn, rateBuf, RATE_LEN)) {
                    rateEof = true;
                } else if (rateCnt < MAX_RATES) {
                    String rType = bytesToString(rateBuf, 0, 2);
                    BigDecimal rMin = parseUnsignedDecimal(rateBuf, 2, 9, 0);
                    BigDecimal rRate = parseUnsignedDecimal(rateBuf, 11, 5, 4);
                    rateTable[rateCnt++] = new RateEntry(rType, rMin, rRate);
                }
            }

            wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            readNextAcct();
            readNextTxn();

            while (!acctEof) {
                if (acNo <= wsPrevNo) {
                    returnCode = 16;
                    return returnCode;
                }
                wsPrevNo = acNo;

                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES)) {
                        writeBranchTotal();
                    }
                    wsPrevBranch = acBranch.clone();
                }

                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = ZERO_1;
                wsFee = ZERO_2;
                wsExcFee = ZERO_2;
                wsFlag = ' ';
                wsLastDay = wsStartDay;

                while (!txnEof && txNo < acNo) {
                    wsRejCode = "E1";
                    rejectTxn();
                    readNextTxn();
                }
                while (!txnEof && txNo == acNo) {
                    processTxn();
                    readNextTxn();
                }

                if (prmMm == 1) {
                    acYtdInt = ZERO_2;
                }

                if (acStatus != 'C') {
                    computeInterest();
                    applyFees();
                }

                writeAcctOut();
                wsFee = truncateUnsigned(wsFee.add(wsExcFee), 5, 2, RoundingMode.DOWN);
                writeRptDetail();

                brCnt = (brCnt + 1) % 1000;
                gtCnt = (gtCnt + 1) % 100000;
                brBal = truncateSigned(brBal.add(acBal), 11, 2, RoundingMode.DOWN);
                gtBal = truncateSigned(gtBal.add(acBal), 11, 2, RoundingMode.DOWN);
                brInt = truncateSigned(brInt.add(wsInt), 9, 2, RoundingMode.DOWN);
                gtInt = truncateSigned(gtInt.add(wsInt), 9, 2, RoundingMode.DOWN);

                readNextAcct();
            }

            while (!txnEof) {
                wsRejCode = "E1";
                rejectTxn();
                readNextTxn();
            }

            writeBranchTotal();
            writeGrandTotal();
            return returnCode;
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

    private void processTxn() throws IOException {
        wsRejCode = "  ";
        if (!isAllAsciiDigits(txnBuf, 17, 9)) {
            wsRejCode = "E2";
            rejectTxn();
            return;
        }
        txAmt = parseUnsignedDecimal(txnBuf, 17, 9, 2);

        if (txDate < wsStartDate || txDate > prmRunDate) {
            wsRejCode = "E4";
            rejectTxn();
            return;
        }
        if (acStatus == 'C') {
            wsRejCode = "E5";
            rejectTxn();
            return;
        }

        int ty = txDate / 10000;
        int tm = (txDate / 100) % 100;
        int td = txDate % 100;
        wsTxnDay = dayNumber(ty, tm, td);
        wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncateSigned(
            wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))),
            12, 2, RoundingMode.DOWN);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D' -> {
                BigDecimal sum = acBal.add(txAmt);
                if (fitsSigned(sum, 9, 2)) {
                    acBal = sum.setScale(2, RoundingMode.DOWN);
                } else {
                    wsRejCode = "E6";
                }
            }
            case 'W' -> {
                acBal = truncateSigned(acBal.subtract(txAmt), 9, 2, RoundingMode.DOWN);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = truncateSigned(acBal.add(txAmt), 9, 2, RoundingMode.DOWN);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = truncateSigned(acBal.subtract(txAmt), 9, 2, RoundingMode.DOWN);
            default -> wsRejCode = "E3";
        }

        if (!"  ".equals(wsRejCode)) {
            rejectTxn();
        }
    }

    private void computeInterest() {
        wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncateSigned(
            wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))),
            12, 2, RoundingMode.DOWN);
        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            BigDecimal num = wsAccum.multiply(RATE_OVERDRAFT);
            BigDecimal val = num.divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncateSigned(val, 7, 2, RoundingMode.DOWN);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal q = wsAccum.divide(BigDecimal.valueOf(wsDays), 20, RoundingMode.DOWN);
            wsAvg = truncateSigned(q, 9, 0, RoundingMode.HALF_UP);

            for (int i = 0; i < rateCnt; i++) {
                RateEntry ent = rateTable[i];
                if (ent.type.equals(acType) && wsAvg.compareTo(ent.min) >= 0) {
                    wsRate = ent.rate;
                }
            }

            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
            wsAge = wsRunDay - wsOpenDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = truncateUnsigned(wsRate.add(RATE_LOYALTY), 1, 4, RoundingMode.DOWN);
            }

            wsDaily = truncateUnsigned(
                wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN),
                1, 8, RoundingMode.DOWN);
            wsInt = truncateSigned(wsAccum.multiply(wsDaily), 7, 2, RoundingMode.HALF_UP);
            wsTax = truncateUnsigned(wsInt.multiply(RATE_TAX), 5, 1, RoundingMode.DOWN);
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = ZERO_1;
            }
        }

        acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 9, 2, RoundingMode.DOWN);
        acLastInt = truncateSigned(wsInt, 7, 2, RoundingMode.DOWN);
        BigDecimal ytdSum = acYtdInt.add(wsInt);
        if (fitsSigned(ytdSum, 5, 2)) {
            acYtdInt = ytdSum.setScale(2, RoundingMode.DOWN);
        } else {
            wsFlag = '*';
        }
    }

    private void applyFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(LOW_BAL_LIMIT) < 0) {
            wsFee = LOW_BAL_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncateUnsigned(acBal, 5, 2, RoundingMode.DOWN);
            }
            acBal = truncateSigned(acBal.subtract(wsFee), 9, 2, RoundingMode.DOWN);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            BigDecimal exc = EXC_FEE_UNIT.multiply(BigDecimal.valueOf(wsWdCnt - 6));
            wsExcFee = truncateUnsigned(exc, 3, 2, RoundingMode.DOWN);
            acBal = truncateSigned(acBal.subtract(wsExcFee), 9, 2, RoundingMode.DOWN);
        }
    }

    private void readNextAcct() throws IOException {
        if (!readExact(acctIn, acctBuf, ACCT_LEN)) {
            acctEof = true;
            return;
        }
        acNo = parseUnsignedInt(acctBuf, 0, 8);
        acType = bytesToString(acctBuf, 8, 2);
        System.arraycopy(acctBuf, 10, acBranch, 0, 4);
        acOpenYy = parseUnsignedInt(acctBuf, 14, 2);
        acOpenMm = parseUnsignedInt(acctBuf, 16, 2);
        acOpenDd = parseUnsignedInt(acctBuf, 18, 2);
        acBal = parseSignedEbcdic(acctBuf, 20, 11, 2);
        acLastInt = parseSignedEbcdic(acctBuf, 31, 9, 2);
        acStatus = (char) (acctBuf[40] & 0xFF);
        acYtdInt = parseSignedEbcdic(acctBuf, 41, 7, 2);
        acName = bytesToString(acctBuf, 48, 20);
    }

    private void readNextTxn() throws IOException {
        if (!readExact(txnIn, txnBuf, TXN_LEN)) {
            txnEof = true;
            return;
        }
        txNo = parseUnsignedInt(txnBuf, 0, 8);
        txDate = parseUnsignedInt(txnBuf, 8, 8);
        txCode = (char) (txnBuf[16] & 0xFF);
    }

    private void rejectTxn() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] out = new byte[REJ_LEN];
        Arrays.fill(out, (byte) ' ');
        writeAscii(out, 0, String.format("%04d", wsRejSeq));
        writeAscii(out, 4, wsRejCode);
        System.arraycopy(txnBuf, 0, out, 6, TXN_LEN);
        rejOut.write(out);
    }

    private void writeAcctOut() throws IOException {
        byte[] out = acctBuf.clone();
        encodeSignedEbcdic(out, 20, 9, 2, acBal);
        encodeSignedEbcdic(out, 31, 7, 2, acLastInt);
        encodeSignedEbcdic(out, 41, 5, 2, acYtdInt);
        acctOut.write(out);
    }

    private void writeRptDetail() throws IOException {
        byte[] out = new byte[RPT_LEN];
        Arrays.fill(out, (byte) ' ');
        writeAscii(out, 0, String.format("%08d", acNo));
        // col 8 is space
        writeAscii(out, 9, acName.substring(0, 12));
        // col 21 is space
        writeAscii(out, 22, formatZDecimal(acBal, 7, 2, false, true, false)); // Z,ZZZ,ZZ9.99- (13)
        // col 35 is space
        writeAscii(out, 36, formatZDecimal(wsInt, 5, 2, false, false, true)); // ZZ,ZZ9.99CR (11)
        // col 47 is space
        writeAscii(out, 48, formatZDecimal(wsTax, 4, 1, true, false, false)); // Z,ZZ9.9 BWZ (7)
        // col 55 is space
        writeAscii(out, 56, formatZDecimal(wsFee, 3, 2, true, false, false)); // ZZ9.99 BWZ (6)
        // col 62 is space
        writeAscii(out, 63, formatFixedRate(wsRate)); // 9.9(4) (6)
        // col 69 is space
        out[70] = (byte) wsFlag;
        // cols 71..89 are spaces (19)
        rptOut.write(out);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalLine("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeGrandTotal() throws IOException {
        writeTotalLine("TOTAL   ", SPACES_4, gtCnt, gtBal, gtInt);
    }

    private void writeTotalLine(String label, byte[] branchBytes, int cnt,
                                BigDecimal bal, BigDecimal intel) throws IOException {
        byte[] out = new byte[RPT_LEN];
        Arrays.fill(out, (byte) ' ');
        writeAscii(out, 0, label); // 0..7
        // col 8 is space
        System.arraycopy(branchBytes, 0, out, 9, 4); // 9..12
        // col 13 is space
        writeAscii(out, 14, formatCount(cnt)); // 14..19 (ZZ,ZZ9 = 6)
        // col 20 is space
        writeAscii(out, 21, formatFloatingDollar(bal)); // 21..38 (18)
        // col 39 is space
        writeAscii(out, 40, formatFloatingMinus(intel)); // 40..55 (16)
        // cols 56..89 are spaces (34)
        rptOut.write(out);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int n = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            n -= 1;
        }
        return n % 10_000_000;
    }

    private static boolean readExact(InputStream in, byte[] buf, int len) throws IOException {
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                return false;
            }
            off += n;
        }
        return true;
    }

    private static boolean isAllAsciiDigits(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] buf, int off, int len) {
        int val = 0;
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b >= '0' && b <= '9') {
                val = val * 10 + (b - '0');
            } else {
                val = val * 10;
            }
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            sb.append((b >= '0' && b <= '9') ? (char) b : '0');
        }
        return new BigDecimal(new BigInteger(sb.toString()), scale);
    }

    private static BigDecimal parseSignedEbcdic(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        for (int i = 0; i < len - 1; i++) {
            int b = buf[off + i] & 0xFF;
            sb.append((b >= '0' && b <= '9') ? (char) b : '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int digit;
        int pIdx = POS_SIGN.indexOf(last);
        int nIdx = NEG_SIGN.indexOf(last);
        if (pIdx >= 0) {
            digit = pIdx;
        } else if (nIdx >= 0) {
            digit = nIdx;
            neg = true;
        } else if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else {
            digit = 0;
        }
        sb.append((char) ('0' + digit));
        BigInteger unscaled = new BigInteger(sb.toString());
        if (neg && unscaled.signum() != 0) {
            unscaled = unscaled.negate();
        }
        return new BigDecimal(unscaled, scale);
    }

    private static void encodeSignedEbcdic(byte[] buf, int off, int intDigits, int scale, BigDecimal val) {
        int totalDigits = intDigits + scale;
        BigInteger mod = BigInteger.TEN.pow(totalDigits);
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger unscaled = scaled.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger mag = unscaled.abs().mod(mod);
        if (mag.signum() == 0) {
            neg = false;
        }
        String s = mag.toString();
        int pad = totalDigits - s.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < s.length() - 1; i++) {
            buf[off + pad + i] = (byte) s.charAt(i);
        }
        int lastDigit = s.charAt(s.length() - 1) - '0';
        buf[off + totalDigits - 1] = (byte) (neg ? NEG_SIGN.charAt(lastDigit) : POS_SIGN.charAt(lastDigit));
    }

    private static BigDecimal truncateSigned(BigDecimal val, int intDigits, int scale, RoundingMode mode) {
        BigDecimal scaled = val.setScale(scale, mode);
        BigInteger unscaled = scaled.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger mag = unscaled.abs().mod(mod);
        if (mag.signum() == 0) {
            return new BigDecimal(BigInteger.ZERO, scale);
        }
        return new BigDecimal(neg ? mag.negate() : mag, scale);
    }

    private static BigDecimal truncateUnsigned(BigDecimal val, int intDigits, int scale, RoundingMode mode) {
        BigDecimal scaled = val.setScale(scale, mode);
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger mag = scaled.unscaledValue().abs().mod(mod);
        return new BigDecimal(mag, scale);
    }

    private static boolean fitsSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        return scaled.unscaledValue().abs().compareTo(limit) < 0;
    }

    private static String formatZDecimal(BigDecimal val, int intDigits, int scale,
                                         boolean blankWhenZero, boolean trailingMinus, boolean trailingCR) {
        int totalDigits = intDigits + scale;
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger unscaled = scaled.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger mag = unscaled.abs().mod(BigInteger.TEN.pow(totalDigits));
        if (mag.signum() == 0) {
            neg = false;
        }
        String suffix = trailingMinus ? (neg ? "-" : " ")
                      : trailingCR ? (neg ? "CR" : "  ")
                      : "";
        String numStr = formatWithCommas(mag, intDigits, scale);
        if (blankWhenZero && mag.signum() == 0) {
            return " ".repeat(numStr.length() + suffix.length());
        }
        return numStr + suffix;
    }

    private static String formatCount(int cnt) {
        BigInteger mag = BigInteger.valueOf(Math.abs(cnt) % 100_000);
        return formatWithCommas(mag, 5, 0);
    }

    private static String formatFixedRate(BigDecimal rate) {
        BigDecimal scaled = rate.setScale(4, RoundingMode.DOWN);
        BigInteger mag = scaled.unscaledValue().abs().mod(BigInteger.TEN.pow(5));
        String s = leftPadZero(mag.toString(), 5);
        return s.charAt(0) + "." + s.substring(1);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatFloatingDollar(BigDecimal val) {
        BigDecimal scaled = val.setScale(2, RoundingMode.DOWN);
        BigInteger unscaled = scaled.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger mag = unscaled.abs().mod(BigInteger.TEN.pow(13));
        if (mag.signum() == 0) {
            neg = false;
        }
        String raw = formatTrimmedWithCommas(mag, 2);
        String field = (raw.length() < 17) ? leftPadSpace("$" + raw, 17) : raw;
        return field + (neg ? "-" : " ");
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatFloatingMinus(BigDecimal val) {
        BigDecimal scaled = val.setScale(2, RoundingMode.DOWN);
        BigInteger unscaled = scaled.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger mag = unscaled.abs().mod(BigInteger.TEN.pow(11));
        if (mag.signum() == 0) {
            neg = false;
        }
        String raw = formatTrimmedWithCommas(mag, 2);
        return leftPadSpace(neg ? ("-" + raw) : raw, 16);
    }

    private static String formatWithCommas(BigInteger mag, int intDigits, int scale) {
        String s = leftPadZero(mag.toString(), intDigits + scale);
        String intPart = s.substring(0, intDigits);
        String fracPart = (scale > 0) ? s.substring(intDigits) : "";

        // Trim leading zeros keeping at least the last integer digit
        int firstNonZero = intDigits - 1;
        for (int i = 0; i < intDigits - 1; i++) {
            if (intPart.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }
        int totalCommas = (intDigits - 1) / 3;
        int fullWidth = intDigits + totalCommas + (scale > 0 ? 1 + scale : 0);
        String trimmedInt = insertCommas(intPart.substring(firstNonZero));
        String full = (scale > 0) ? (trimmedInt + "." + fracPart) : trimmedInt;
        return leftPadSpace(full, fullWidth);
    }

    private static String formatTrimmedWithCommas(BigInteger mag, int scale) {
        String s = leftPadZero(mag.toString(), 1 + scale);
        int intLen = s.length() - scale;
        String intPart = s.substring(0, intLen);
        String fracPart = (scale > 0) ? s.substring(intLen) : "";
        String withCommas = insertCommas(intPart);
        return (scale > 0) ? (withCommas + "." + fracPart) : withCommas;
    }

    private static String insertCommas(String digits) {
        int n = digits.length();
        StringBuilder sb = new StringBuilder(n + n / 3);
        for (int i = 0; i < n; i++) {
            if (i > 0 && (n - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(digits.charAt(i));
        }
        return sb.toString();
    }

    private static String leftPadZero(String s, int width) {
        return (s.length() >= width) ? s : "0".repeat(width - s.length()) + s;
    }

    private static String leftPadSpace(String s, int width) {
        return (s.length() >= width) ? s : " ".repeat(width - s.length()) + s;
    }

    private static String bytesToString(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static void writeAscii(byte[] dst, int off, String s) {
        byte[] src = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(src, 0, dst, off, src.length);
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
