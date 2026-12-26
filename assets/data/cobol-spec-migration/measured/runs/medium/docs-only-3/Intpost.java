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
    private static final int PARMIN_LEN = 20;
    private static final int RATEIN_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int MAX_RATES = 12;
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final byte[] LOW_VALUES = {0, 0, 0, 0};

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1, RoundingMode.UNNECESSARY);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4, RoundingMode.UNNECESSARY);
    private static final BigDecimal ONE_0 = BigDecimal.ONE;
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal MIN_CK_BAL = new BigDecimal("1000.00");
    private static final BigDecimal CK_LOW_FEE = new BigDecimal("7.50");
    private static final BigDecimal SV_EXC_UNIT = new BigDecimal("2.50");

    private static final BigInteger[] POW10 = new BigInteger[20];
    static {
        POW10[0] = BigInteger.ONE;
        for (int i = 1; i < POW10.length; i++) {
            POW10[i] = POW10[i - 1].multiply(BigInteger.TEN);
        }
    }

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

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private byte prmFeeSw;
    private int wsRunDay;
    private int wsYearDays;
    private BigDecimal wsYearDaysBD;
    private int wsStartDate;
    private int wsStartDay;

    // Rate table
    private final RateEntry[] rateTable = new RateEntry[MAX_RATES];
    private int rateCount;

    // Persistent working storage
    private long wsPrevNo;
    private byte[] wsPrevBranch = Arrays.copyOf(LOW_VALUES, 4);
    private BigDecimal wsRate = ZERO_4;
    private int wsRejSeq;

    // Totals
    private int brCnt;
    private int gtCnt;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Current account fields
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

    // Per-account working storage (wsRate intentionally NOT reset)
    private BigDecimal wsAccum;
    private int wsWdCnt;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private byte wsFlag;
    private int wsLastDay;

    // Current transaction fields
    private byte[] txnBuf;
    private long txNo;
    private int txDate;
    private int txYyyy;
    private int txMm;
    private int txDd;
    private byte txCode;

    // Output streams
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        try (OutputStream ao = new BufferedOutputStream(Files.newOutputStream(dir.resolve("ACCTOUT")));
             OutputStream ro = new BufferedOutputStream(Files.newOutputStream(dir.resolve("REJOUT")));
             OutputStream po = new BufferedOutputStream(Files.newOutputStream(dir.resolve("RPTOUT")));
             InputStream parmIn = new BufferedInputStream(Files.newInputStream(dir.resolve("PARMIN")));
             InputStream rateIn = new BufferedInputStream(Files.newInputStream(dir.resolve("RATEIN")));
             InputStream acctIn = new BufferedInputStream(Files.newInputStream(dir.resolve("ACCTIN")));
             InputStream txnIn = new BufferedInputStream(Files.newInputStream(dir.resolve("TXNIN")))) {
            this.acctOut = ao;
            this.rejOut = ro;
            this.rptOut = po;

            // 2. Read first PARMIN record
            byte[] parm = readRecord(parmIn, PARMIN_LEN);
            if (parm == null) {
                return 12;
            }
            prmYyyy = parseUnsignedInt(parm, 0, 4);
            prmMm = parseUnsignedInt(parm, 4, 2);
            prmDd = parseUnsignedInt(parm, 6, 2);
            prmRunDate = prmYyyy * 10000 + prmMm * 100 + prmDd;
            prmFeeSw = parm[8];

            // 3. Read RATEIN up to 12 entries
            byte[] rateBuf;
            while ((rateBuf = readRecord(rateIn, RATEIN_LEN)) != null) {
                if (rateCount < MAX_RATES) {
                    String type = new String(rateBuf, 0, 2, StandardCharsets.ISO_8859_1);
                    BigDecimal min = BigDecimal.valueOf(parseUnsignedLong(rateBuf, 2, 9));
                    BigDecimal rate = new BigDecimal(BigInteger.valueOf(parseUnsignedLong(rateBuf, 11, 5)), 4);
                    rateTable[rateCount++] = new RateEntry(type, min, rate);
                }
            }

            // 4. Date calculations
            wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            wsYearDaysBD = BigDecimal.valueOf(wsYearDays);
            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            // 5. Initialize working storage
            wsPrevNo = 0;
            wsPrevBranch = Arrays.copyOf(LOW_VALUES, 4);
            wsRate = ZERO_4;
            wsRejSeq = 0;
            brCnt = 0;
            gtCnt = 0;
            brBal = ZERO_2;
            gtBal = ZERO_2;
            brInt = ZERO_2;
            gtInt = ZERO_2;

            // 6. Read first ACCTIN and TXNIN records
            acctBuf = readRecord(acctIn, ACCT_LEN);
            txnBuf = readRecord(txnIn, TXN_LEN);
            if (txnBuf != null) {
                parseTxnHeader();
            }

            // 7. Main account loop
            while (acctBuf != null) {
                parseAcct();

                // 7.1 Strictly increasing account number check
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                // 7.2 Branch control break
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES)) {
                        writeBranchTotal();
                    }
                    System.arraycopy(acBranch, 0, wsPrevBranch, 0, 4);
                }

                // 7.3 Per-account init (wsRate intentionally preserved!)
                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = ZERO_1;
                wsFee = ZERO_2;
                wsExcFee = ZERO_2;
                wsFlag = (byte) ' ';
                wsLastDay = wsStartDay;

                // 7.4 Orphan transactions (txNo < acNo)
                while (txnBuf != null && txNo < acNo) {
                    rejectTxn("E1");
                    txnBuf = readRecord(txnIn, TXN_LEN);
                    if (txnBuf != null) {
                        parseTxnHeader();
                    }
                }

                // 7.5 Matching transactions (txNo == acNo)
                while (txnBuf != null && txNo == acNo) {
                    processTxn();
                    txnBuf = readRecord(txnIn, TXN_LEN);
                    if (txnBuf != null) {
                        parseTxnHeader();
                    }
                }

                // 7.6 January YTD interest reset (applies to C and H as well)
                if (prmMm == 1) {
                    acYtdInt = ZERO_2;
                }

                // 7.7 Interest and fees (skipped only for closed accounts 'C')
                if (acStatus != (byte) 'C') {
                    computeInterest();
                    applyFees();
                }

                // 7.8 Outputs and totals
                writeAcctOut();
                wsFee = truncateUnsigned(wsFee.add(wsExcFee), 5, 2, RoundingMode.DOWN);
                writeRptDetail();

                brCnt = (brCnt + 1) % 1000;
                gtCnt = (gtCnt + 1) % 100000;
                brBal = truncateSigned(brBal.add(acBal), 11, 2, RoundingMode.DOWN);
                gtBal = truncateSigned(gtBal.add(acBal), 11, 2, RoundingMode.DOWN);
                brInt = truncateSigned(brInt.add(wsInt), 9, 2, RoundingMode.DOWN);
                gtInt = truncateSigned(gtInt.add(wsInt), 9, 2, RoundingMode.DOWN);

                acctBuf = readRecord(acctIn, ACCT_LEN);
            }

            // 8. Trailing orphan transactions
            while (txnBuf != null) {
                rejectTxn("E1");
                txnBuf = readRecord(txnIn, TXN_LEN);
            }

            // 9. Unconditional final branch total
            writeBranchTotal();

            // 10. Grand total
            writeGrandTotal();

            return 0;
        }
    }

    private void parseAcct() {
        acNo = parseUnsignedLong(acctBuf, 0, 8);
        acType = new String(acctBuf, 8, 2, StandardCharsets.ISO_8859_1);
        System.arraycopy(acctBuf, 10, acBranch, 0, 4);
        acOpenYy = parseUnsignedInt(acctBuf, 14, 2);
        acOpenMm = parseUnsignedInt(acctBuf, 16, 2);
        acOpenDd = parseUnsignedInt(acctBuf, 18, 2);
        acBal = decodeOverpunch(acctBuf, 20, 11, 2);
        acLastInt = decodeOverpunch(acctBuf, 31, 9, 2);
        acStatus = acctBuf[40];
        acYtdInt = decodeOverpunch(acctBuf, 41, 7, 2);
    }

    private void parseTxnHeader() {
        txNo = parseUnsignedLong(txnBuf, 0, 8);
        txYyyy = parseUnsignedInt(txnBuf, 8, 4);
        txMm = parseUnsignedInt(txnBuf, 12, 2);
        txDd = parseUnsignedInt(txnBuf, 14, 2);
        txDate = txYyyy * 10000 + txMm * 100 + txDd;
        txCode = txnBuf[16];
    }

    private void processTxn() throws IOException {
        // E2: TX-AMT must be 9 ASCII digits
        if (!allAsciiDigits(txnBuf, 17, 9)) {
            rejectTxn("E2");
            return;
        }
        // E4: TX-DATE within [wsStartDate, prmRunDate]
        if (txDate < wsStartDate || txDate > prmRunDate) {
            rejectTxn("E4");
            return;
        }
        // E5: Closed account
        if (acStatus == (byte) 'C') {
            rejectTxn("E5");
            return;
        }

        // Advance accumulator BEFORE txCode and E6 checks
        int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
        int wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2, RoundingMode.DOWN);
        wsLastDay = wsTxnDay;

        BigDecimal txAmt = new BigDecimal(BigInteger.valueOf(parseUnsignedLong(txnBuf, 17, 9)), 2);

        switch (txCode) {
            case 'D' -> {
                BigDecimal sum = acBal.add(txAmt);
                if (fitsSigned(sum, 9, 2)) {
                    acBal = sum;
                } else {
                    rejectTxn("E6");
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
            default -> rejectTxn("E3");
        }
    }

    private void computeInterest() {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2, RoundingMode.DOWN);

        if (acStatus == (byte) 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            wsInt = truncateSigned(
                    wsAccum.multiply(RATE_OVERDRAFT).divide(wsYearDaysBD, 2, RoundingMode.DOWN),
                    7, 2, RoundingMode.DOWN);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal wsAvg = truncateSigned(
                    wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP),
                    9, 0, RoundingMode.HALF_UP);

            for (int i = 0; i < rateCount; i++) {
                RateEntry entry = rateTable[i];
                if (entry.type.equals(acType) && wsAvg.compareTo(entry.min) >= 0) {
                    wsRate = entry.rate;
                }
            }

            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
            int wsAge = wsRunDay - wsOpenDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = truncateUnsigned(wsRate.add(RATE_BONUS), 1, 4, RoundingMode.DOWN);
            }

            BigDecimal wsDaily = truncateUnsigned(wsRate.divide(wsYearDaysBD, 8, RoundingMode.DOWN), 1, 8, RoundingMode.DOWN);
            wsInt = truncateSigned(wsAccum.multiply(wsDaily), 7, 2, RoundingMode.HALF_UP);
            wsTax = truncateUnsigned(wsInt.multiply(TAX_RATE), 5, 1, RoundingMode.DOWN);
            if (wsTax.compareTo(ONE_0) < 0) {
                wsTax = ZERO_1;
            }
        }

        acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 9, 2, RoundingMode.DOWN);
        acLastInt = truncateSigned(wsInt, 7, 2, RoundingMode.DOWN);
        BigDecimal ytdSum = acYtdInt.add(wsInt);
        if (fitsSigned(ytdSum, 5, 2)) {
            acYtdInt = ytdSum;
        } else {
            wsFlag = (byte) '*';
        }
    }

    private void applyFees() {
        if ("CK".equals(acType) && prmFeeSw == (byte) 'Y' && acBal.compareTo(MIN_CK_BAL) < 0) {
            wsFee = CK_LOW_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncateUnsigned(acBal, 5, 2, RoundingMode.DOWN);
            }
            acBal = truncateSigned(acBal.subtract(wsFee), 9, 2, RoundingMode.DOWN);
        }

        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncateUnsigned(
                    SV_EXC_UNIT.multiply(BigDecimal.valueOf(wsWdCnt - 6)),
                    3, 2, RoundingMode.DOWN);
            acBal = truncateSigned(acBal.subtract(wsExcFee), 9, 2, RoundingMode.DOWN);
        }
    }

    private void rejectTxn(String code) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] out = new byte[REJ_LEN];
        Arrays.fill(out, (byte) ' ');
        writeZeroPadded(out, 0, 4, wsRejSeq);
        out[4] = (byte) code.charAt(0);
        out[5] = (byte) code.charAt(1);
        System.arraycopy(txnBuf, 0, out, 6, TXN_LEN);
        rejOut.write(out);
    }

    private void writeAcctOut() throws IOException {
        encodeOverpunch(acBal, acctBuf, 20, 9, 2);
        encodeOverpunch(acLastInt, acctBuf, 31, 7, 2);
        encodeOverpunch(acYtdInt, acctBuf, 41, 5, 2);
        acctOut.write(acctBuf);
    }

    private void writeRptDetail() throws IOException {
        byte[] out = new byte[RPT_LEN];
        Arrays.fill(out, (byte) ' ');
        writeZeroPadded(out, 0, 8, acNo);
        // out[8] = ' '
        System.arraycopy(acctBuf, 48, out, 9, 12); // AC-NAME(1..12)
        // out[21] = ' '
        writeAscii(out, 22, formatEdit("Z,ZZZ,ZZ9.99-", acBal, 7, 2, false));
        // out[35] = ' '
        writeAscii(out, 36, formatEdit("ZZ,ZZ9.99CR", wsInt, 5, 2, false));
        // out[47] = ' '
        writeAscii(out, 48, formatEdit("Z,ZZ9.9", wsTax, 4, 1, true));
        // out[55] = ' '
        writeAscii(out, 56, formatEdit("ZZ9.99", wsFee, 3, 2, true));
        // out[62] = ' '
        writeAscii(out, 63, formatFixedRate(wsRate));
        // out[69] = ' '
        out[70] = wsFlag;
        // out[71..89] = spaces (19 bytes)
        rptOut.write(out);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalRecord("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeGrandTotal() throws IOException {
        writeTotalRecord("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
    }

    private void writeTotalRecord(String label, byte[] branch, int cnt, BigDecimal bal, BigDecimal intel) throws IOException {
        byte[] out = new byte[RPT_LEN];
        Arrays.fill(out, (byte) ' ');
        writeAscii(out, 0, label);
        // out[8] = ' '
        System.arraycopy(branch, 0, out, 9, 4);
        // out[13] = ' '
        writeAscii(out, 14, formatEdit("ZZ,ZZ9", BigDecimal.valueOf(cnt), 5, 0, false));
        // out[20] = ' '
        writeAscii(out, 21, formatFloatEdit("$$,$$$,$$$,$$9.99-", '$', bal, 11, 2, false));
        // out[39] = ' '
        writeAscii(out, 40, formatFloatEdit("-,---,---,--9.99", '-', intel, 10, 2, true));
        // out[56..89] = spaces (34 bytes)
        rptOut.write(out);
    }

    private static String formatFixedRate(BigDecimal rate) {
        BigDecimal t = truncateUnsigned(rate, 1, 4, RoundingMode.DOWN);
        String digits = zeroPad(t.unscaledValue(), 5);
        return digits.charAt(0) + "." + digits.substring(1);
    }

    private static String formatEdit(String pattern, BigDecimal value, int intDigits, int scale, boolean blankWhenZero) {
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        BigInteger raw = scaled.unscaledValue();
        boolean neg = raw.signum() < 0;
        BigInteger mag = raw.abs().remainder(POW10[intDigits + scale]);
        if (mag.signum() == 0) {
            neg = false;
        }
        if (blankWhenZero && mag.signum() == 0) {
            return " ".repeat(pattern.length());
        }
        String digits = zeroPad(mag, intDigits + scale);
        char[] res = new char[pattern.length()];
        int di = 0;
        boolean nonzeroSeen = false;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == 'Z') {
                char d = digits.charAt(di++);
                if (nonzeroSeen || d != '0') {
                    nonzeroSeen = true;
                    res[i] = d;
                } else {
                    res[i] = ' ';
                }
            } else if (p == '9') {
                nonzeroSeen = true;
                res[i] = digits.charAt(di++);
            } else if (p == ',') {
                res[i] = nonzeroSeen ? ',' : ' ';
            } else if (p == '.') {
                res[i] = '.';
            } else if (p == '-') {
                res[i] = neg ? '-' : ' ';
            } else if (p == 'C' && i + 1 < pattern.length() && pattern.charAt(i + 1) == 'R') {
                res[i] = neg ? 'C' : ' ';
                res[i + 1] = neg ? 'R' : ' ';
                i++;
            } else {
                res[i] = p;
            }
        }
        return new String(res);
    }

    private static String formatFloatEdit(String pattern, char floatChar, BigDecimal value,
                                          int intDigits, int scale, boolean onlyWhenNeg) {
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        BigInteger raw = scaled.unscaledValue();
        boolean neg = raw.signum() < 0;
        BigInteger mag = raw.abs().remainder(POW10[intDigits + scale]);
        if (mag.signum() == 0) {
            neg = false;
        }
        String digits = zeroPad(mag, intDigits + scale);
        char[] res = new char[pattern.length()];
        int di = 0;
        boolean nonzeroSeen = false;
        int firstShownIdx = -1;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == floatChar && i < pattern.length() - 1) {
                char d = digits.charAt(di++);
                if (nonzeroSeen || d != '0') {
                    if (!nonzeroSeen) {
                        firstShownIdx = i;
                    }
                    nonzeroSeen = true;
                    res[i] = d;
                } else {
                    res[i] = ' ';
                }
            } else if (p == '9') {
                if (!nonzeroSeen) {
                    firstShownIdx = i;
                }
                nonzeroSeen = true;
                res[i] = digits.charAt(di++);
            } else if (p == ',') {
                res[i] = nonzeroSeen ? ',' : ' ';
            } else if (p == '.') {
                res[i] = '.';
            } else if (p == '-') {
                res[i] = neg ? '-' : ' ';
            } else {
                res[i] = p;
            }
        }
        if ((!onlyWhenNeg || neg) && firstShownIdx > 0) {
            res[firstShownIdx - 1] = floatChar;
        }
        return new String(res);
    }

    private static int dayNumber(int y, int m, int d) {
        int q = y / 4;
        int r = y % 4;
        int dayNo = y * 365 + q + CUM_DAY[m - 1] + d;
        if (r == 0 && m < 3) {
            dayNo -= 1;
        }
        return Math.abs(dayNo) % 10_000_000;
    }

    private static BigDecimal decodeOverpunch(byte[] buf, int offset, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        for (int i = 0; i < len - 1; i++) {
            sb.append((char) buf[offset + i]);
        }
        char last = (char) (buf[offset + len - 1] & 0xFF);
        boolean neg = false;
        int lastDigit;
        if (last >= '0' && last <= '9') {
            lastDigit = last - '0';
        } else {
            int posIdx = POS_OVERPUNCH.indexOf(last);
            if (posIdx >= 0) {
                lastDigit = posIdx;
            } else {
                int negIdx = NEG_OVERPUNCH.indexOf(last);
                if (negIdx >= 0) {
                    neg = true;
                    lastDigit = negIdx;
                } else {
                    lastDigit = 0;
                }
            }
        }
        sb.append((char) ('0' + lastDigit));
        BigInteger unscaled = new BigInteger(sb.toString());
        if (neg && unscaled.signum() != 0) {
            unscaled = unscaled.negate();
        }
        return new BigDecimal(unscaled, scale);
    }

    private static void encodeOverpunch(BigDecimal value, byte[] buf, int offset, int intDigits, int scale) {
        BigDecimal t = truncateSigned(value, intDigits, scale, RoundingMode.DOWN);
        BigInteger unscaled = t.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        String digits = zeroPad(unscaled.abs(), intDigits + scale);
        for (int i = 0; i < digits.length() - 1; i++) {
            buf[offset + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        char over = neg ? NEG_OVERPUNCH.charAt(lastDigit) : POS_OVERPUNCH.charAt(lastDigit);
        buf[offset + digits.length() - 1] = (byte) over;
    }

    private static BigDecimal truncateSigned(BigDecimal val, int intDigits, int scale, RoundingMode mode) {
        BigDecimal scaled = val.setScale(scale, mode);
        BigInteger unscaled = scaled.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger mod = unscaled.abs().remainder(POW10[intDigits + scale]);
        if (mod.signum() == 0) {
            neg = false;
        }
        return new BigDecimal(neg ? mod.negate() : mod, scale);
    }

    private static BigDecimal truncateUnsigned(BigDecimal val, int intDigits, int scale, RoundingMode mode) {
        BigDecimal scaled = val.setScale(scale, mode);
        BigInteger mod = scaled.unscaledValue().abs().remainder(POW10[intDigits + scale]);
        return new BigDecimal(mod, scale);
    }

    private static boolean fitsSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        return scaled.unscaledValue().abs().compareTo(POW10[intDigits + scale]) < 0;
    }

    private static boolean allAsciiDigits(byte[] buf, int offset, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[offset + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] buf, int offset, int len) {
        return (int) parseUnsignedLong(buf, offset, len);
    }

    private static long parseUnsignedLong(byte[] buf, int offset, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            val = val * 10 + ((buf[offset + i] & 0xFF) - '0');
        }
        return val;
    }

    private static String zeroPad(BigInteger val, int width) {
        String s = val.toString();
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static void writeZeroPadded(byte[] buf, int offset, int width, long value) {
        long v = Math.abs(value);
        for (int i = width - 1; i >= 0; i--) {
            buf[offset + i] = (byte) ('0' + (v % 10));
            v /= 10;
        }
    }

    private static void writeAscii(byte[] buf, int offset, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[offset + i] = (byte) s.charAt(i);
        }
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = in.readNBytes(len);
        if (buf.length < len) {
            return null;
        }
        return buf;
    }
}
