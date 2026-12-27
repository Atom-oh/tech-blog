import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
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
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final String LOW_VALUES_4 = "\0\0\0\0";

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal FEE_CK_MIN_BAL = new BigDecimal("1000");
    private static final BigDecimal FEE_CK_AMT = new BigDecimal("7.50");
    private static final BigDecimal FEE_SV_EXC = new BigDecimal("2.50");
    private static final BigDecimal ONE = BigDecimal.ONE;

    // Input streams and buffers
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream newOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private final byte[] parmBuf = new byte[PARM_LEN];
    private final byte[] rateBuf = new byte[RATE_LEN];
    private final byte[] acctBuf = new byte[ACCT_LEN];
    private final byte[] txnBuf = new byte[TXN_LEN];

    // Switches
    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    // PARM fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Current account fields
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // Current transaction fields
    private int txNo;
    private int txDate;
    private char txCode;
    private boolean txAmtNumeric;
    private BigDecimal txAmt;

    // Work areas
    private int wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES_4;
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
    private BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
    private BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private String wsRejCode;
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java Intpost <dir>");
            System.exit(1);
        }
        Intpost app = new Intpost();
        int rc = app.run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmIn = Files.newInputStream(dir.resolve("PARMIN"));
        rateIn = Files.newInputStream(dir.resolve("RATEIN"));
        acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
        txnIn = Files.newInputStream(dir.resolve("TXNIN"));
        newOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("ACCTOUT")));
        rejOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("REJOUT")));
        rptOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("RPTOUT")));

        try {
            if (!init()) {
                return returnCode;
            }
            while (!acctEof) {
                if (!processAccount()) {
                    return returnCode;
                }
            }
            while (!txnEof) {
                processOrphan();
            }
            writeBranchTotal();
            writeReportTotal("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        } finally {
            closeQuietly(parmIn);
            closeQuietly(rateIn);
            closeQuietly(acctIn);
            closeQuietly(txnIn);
            closeQuietly(newOut);
            closeQuietly(rejOut);
            closeQuietly(rptOut);
        }
        return returnCode;
    }

    private boolean init() throws IOException {
        if (!readExact(parmIn, parmBuf)) {
            returnCode = 12;
            return false;
        }
        prmRunDate = parseUnsignedInt(parmBuf, 0, 8);
        prmYyyy = parseUnsignedInt(parmBuf, 0, 4);
        prmMm = parseUnsignedInt(parmBuf, 4, 2);
        prmDd = parseUnsignedInt(parmBuf, 6, 2);
        prmFeeSw = (char) (parmBuf[8] & 0xFF);

        while (!rateEof) {
            if (!readExact(rateIn, rateBuf)) {
                rateEof = true;
            } else if (rateCnt < 12) {
                reType[rateCnt] = decodeStr(rateBuf, 0, 2);
                reMin[rateCnt] = parseUnsignedLong(rateBuf, 2, 9);
                reRate[rateCnt] = parseUnsignedDecimal(rateBuf, 11, 5, 4);
                rateCnt++;
            }
        }

        DayResult runDr = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDr.dayNo;
        wsYearDays = (runDr.rem == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1).dayNo;

        readAcct();
        readTxn();
        return true;
    }

    private boolean processAccount() throws IOException {
        if (acNo <= wsPrevNo) {
            System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + formatZeroPad(acNo, 8));
            returnCode = 16;
            return false;
        }
        wsPrevNo = acNo;
        if (!acBranch.equals(wsPrevBranch)) {
            if (!wsPrevBranch.equals(LOW_VALUES_4)) {
                writeBranchTotal();
            }
            wsPrevBranch = acBranch;
        }

        wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsWdCnt = 0;
        wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
        wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsFlag = ' ';
        wsLastDay = wsStartDay;

        while (!txnEof && txNo < acNo) {
            processOrphan();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        }

        if (acStatus != 'C') {
            calcInterest();
            calcFees();
        }

        writeAccountAndReport();
        return true;
    }

    private void processOrphan() throws IOException {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() throws IOException {
        wsRejCode = "  ";
        if (!txAmtNumeric) {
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
        if (acStatus == 'C') {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }

        int ty = txDate / 10000;
        int tm = (txDate / 100) % 100;
        int td = txDate % 100;
        wsTxnDay = dayNumber(ty, tm, td).dayNo;
        int wsDays = unsignedPic9(wsTxnDay - wsLastDay, 3);
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D': {
                BigDecimal candidate = acBal.add(txAmt).setScale(2, RoundingMode.DOWN);
                if (fitsSigned(candidate, 9, 2)) {
                    acBal = candidate;
                } else {
                    wsRejCode = "E6";
                }
                break;
            }
            case 'W':
                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = unsignedPic9(wsWdCnt + 1, 1);
                break;
            case 'R':
                acBal = truncSigned(acBal.add(txAmt), 9, 2);
                wsWdCnt = unsignedPic9(wsWdCnt - 1, 1);
                break;
            case 'F':
                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                break;
            default:
                wsRejCode = "E3";
                break;
        }

        if (!wsRejCode.equals("  ")) {
            writeReject();
        }
        readTxn();
    }

    private void calcInterest() {
        int wsDays = unsignedPic9(wsRunDay - wsLastDay + 1, 3);
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = truncSigned(
                wsAccum.multiply(RATE_OVERDRAFT)
                       .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                7, 2
            );
        } else {
            wsDays = unsignedPic9(wsRunDay - wsStartDay + 1, 3);
            long wsAvg = truncSigned(
                wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP),
                9, 0
            ).longValueExact();

            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }
            applyLoyalty();

            BigDecimal wsDaily = truncUnsigned(
                wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN),
                1, 8
            );
            wsInt = truncSigned(
                wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                7, 2
            );
            wsTax = truncUnsigned(
                wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN),
                5, 1
            );
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            }
        }

        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = wsInt;
        BigDecimal newYtd = acYtdInt.add(wsInt).setScale(2, RoundingMode.DOWN);
        if (fitsSigned(newYtd, 5, 2)) {
            acYtdInt = newYtd;
        } else {
            wsFlag = '*';
        }
    }

    private void applyLoyalty() {
        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd).dayNo;
        int wsAge = wsRunDay - openDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = truncUnsigned(wsRate.add(RATE_LOYALTY), 1, 4);
        }
    }

    private void calcFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(FEE_CK_MIN_BAL) < 0) {
            wsFee = FEE_CK_AMT;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncUnsigned(acBal, 5, 2);
            }
            acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(FEE_SV_EXC),
                3, 2
            );
            acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccountAndReport() throws IOException {
        // Update modified fields in acctBuf and write ACCTOUT
        writeSignedDisplay(acctBuf, 20, 11, acBal, 2);
        writeSignedDisplay(acctBuf, 31, 9, acLastInt, 2);
        writeSignedDisplay(acctBuf, 41, 7, acYtdInt, 2);
        newOut.write(acctBuf, 0, ACCT_LEN);

        wsFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);

        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(formatZeroPad(acNo, 8));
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
        sb.append("                   "); // 19 spaces (91 truncated to 90 in RPT-REC)
        writeIso(rptOut, sb.toString(), RPT_LEN);

        brCnt = unsignedPic9(brCnt + 1, 3);
        gtCnt = unsignedPic9(gtCnt + 1, 5);
        brBal = truncSigned(brBal.add(acBal), 11, 2);
        gtBal = truncSigned(gtBal.add(acBal), 11, 2);
        brInt = truncSigned(brInt.add(wsInt), 9, 2);
        gtInt = truncSigned(gtInt.add(wsInt), 9, 2);

        readAcct();
    }

    private void writeBranchTotal() throws IOException {
        writeReportTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeReportTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intel) throws IOException {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(text);
        sb.append(' ');
        sb.append(branch);
        sb.append(' ');
        sb.append(formatRlCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(intel));
        sb.append("                                  "); // 34 spaces
        writeIso(rptOut, sb.toString(), RPT_LEN);
    }

    private void writeReject() throws IOException {
        wsRejSeq = unsignedPic9(wsRejSeq + 1, 4);
        byte[] out = new byte[REJ_LEN];
        Arrays.fill(out, (byte) ' ');
        String seqStr = formatZeroPad(wsRejSeq, 4);
        for (int i = 0; i < 4; i++) {
            out[i] = (byte) seqStr.charAt(i);
        }
        out[4] = (byte) wsRejCode.charAt(0);
        out[5] = (byte) wsRejCode.charAt(1);
        System.arraycopy(txnBuf, 0, out, 6, TXN_LEN);
        rejOut.write(out, 0, REJ_LEN);
    }

    private void readAcct() throws IOException {
        if (!readExact(acctIn, acctBuf)) {
            acctEof = true;
            return;
        }
        acNo = parseUnsignedInt(acctBuf, 0, 8);
        acType = decodeStr(acctBuf, 8, 2);
        acBranch = decodeStr(acctBuf, 10, 4);
        acOpenYy = parseUnsignedInt(acctBuf, 14, 2);
        acOpenMm = parseUnsignedInt(acctBuf, 16, 2);
        acOpenDd = parseUnsignedInt(acctBuf, 18, 2);
        acBal = parseSignedDecimal(acctBuf, 20, 11, 2);
        acLastInt = parseSignedDecimal(acctBuf, 31, 9, 2);
        acStatus = (char) (acctBuf[40] & 0xFF);
        acYtdInt = parseSignedDecimal(acctBuf, 41, 7, 2);
        acName = decodeStr(acctBuf, 48, 20);
    }

    private void readTxn() throws IOException {
        if (!readExact(txnIn, txnBuf)) {
            txnEof = true;
            return;
        }
        txNo = parseUnsignedInt(txnBuf, 0, 8);
        txDate = parseUnsignedInt(txnBuf, 8, 8);
        txCode = (char) (txnBuf[16] & 0xFF);
        txAmtNumeric = isAllDigits(txnBuf, 17, 9);
        if (txAmtNumeric) {
            txAmt = parseUnsignedDecimal(txnBuf, 17, 9, 2);
        } else {
            txAmt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        }
    }

    private static DayResult dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return new DayResult(dayNo, quot, rem);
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

    // ---- Formatting helpers matching COBOL PIC edit patterns ----

    // PIC Z,ZZZ,ZZ9.99-  (13 chars)
    private static String formatRdBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = formatAbsScaled(val, 7, 2); // 9 digits: 7 int + 2 frac
        String intPart = suppressZerosWithCommas(digits.substring(0, 7)); // width 9 ("X,XXX,XX9")
        String fracPart = digits.substring(7, 9);
        return intPart + "." + fracPart + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR  (11 chars)
    private static String formatRdInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = formatAbsScaled(val, 5, 2); // 7 digits: 5 int + 2 frac
        String intPart = suppressZerosWithCommas(digits.substring(0, 5)); // width 6 ("XX,XX9")
        String fracPart = digits.substring(5, 7);
        return intPart + "." + fracPart + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO  (7 chars)
    private static String formatRdTax(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "       ";
        }
        String digits = formatAbsScaled(val, 4, 1); // 5 digits: 4 int + 1 frac
        String intPart = suppressZerosWithCommas(digits.substring(0, 4)); // width 5 ("X,XX9")
        String fracPart = digits.substring(4, 5);
        return intPart + "." + fracPart;
    }

    // PIC ZZ9.99 BLANK WHEN ZERO  (6 chars)
    private static String formatRdFee(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "      ";
        }
        String digits = formatAbsScaled(val, 3, 2); // 5 digits: 3 int + 2 frac
        String intPart = suppressZerosPlain(digits.substring(0, 3)); // width 3 ("XX9")
        String fracPart = digits.substring(3, 5);
        return intPart + "." + fracPart;
    }

    // PIC 9.9(4)  (6 chars)
    private static String formatRdRate(BigDecimal val) {
        String digits = formatAbsScaled(val, 1, 4);
        return digits.charAt(0) + "." + digits.substring(1, 5);
    }

    // PIC ZZ,ZZ9  (6 chars)
    private static String formatRlCnt(int val) {
        String digits = formatZeroPad(Math.abs(val) % 100000, 5);
        return suppressZerosWithCommas(digits);
    }

    // PIC $$,$$$,$$$,$$9.99-  (18 chars)
    private static String formatRlBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = formatAbsScaled(val, 11, 2); // 13 digits
        String formatted = suppressZerosWithCommas(digits.substring(0, 11)); // width 14 ("XX,XXX,XXX,XX9")
        int firstNonSpace = 0;
        while (firstNonSpace < formatted.length() && formatted.charAt(firstNonSpace) == ' ') {
            firstNonSpace++;
        }
        char[] arr = formatted.toCharArray();
        int pos = (firstNonSpace > 0) ? (firstNonSpace - 1) : 0;
        arr[pos] = '$';
        return new String(arr) + "." + digits.substring(11, 13) + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99  (16 chars)
    private static String formatRlInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = formatAbsScaled(val, 10, 2); // 12 digits
        String formatted = suppressZerosWithCommas(digits.substring(0, 10)); // width 13 ("X,XXX,XXX,XX9")
        if (neg) {
            int firstNonSpace = 0;
            while (firstNonSpace < formatted.length() && formatted.charAt(firstNonSpace) == ' ') {
                firstNonSpace++;
            }
            char[] arr = formatted.toCharArray();
            int pos = (firstNonSpace > 0) ? (firstNonSpace - 1) : 0;
            arr[pos] = '-';
            formatted = new String(arr);
        }
        return formatted + "." + digits.substring(10, 12);
    }

    private static String formatAbsScaled(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN).movePointRight(scale);
        long mod = pow10(intDigits + scale);
        long v = scaled.toBigInteger().mod(java.math.BigInteger.valueOf(mod)).longValueExact();
        return formatZeroPadLong(v, intDigits + scale);
    }

    private static String suppressZerosPlain(String digits) {
        char[] arr = digits.toCharArray();
        for (int i = 0; i < arr.length - 1; i++) {
            if (arr[i] == '0') {
                arr[i] = ' ';
            } else {
                break;
            }
        }
        return new String(arr);
    }

    private static String suppressZerosWithCommas(String digits) {
        // Build with commas every 3 from the right
        int n = digits.length();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            if (i > 0 && (n - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(digits.charAt(i));
        }
        char[] arr = sb.toString().toCharArray();
        // Keep last digit even if '0'
        for (int i = 0; i < arr.length - 1; i++) {
            if (arr[i] == '0' || arr[i] == ',') {
                arr[i] = ' ';
            } else {
                break;
            }
        }
        return new String(arr);
    }

    private static String formatZeroPad(int val, int width) {
        return formatZeroPadLong(val, width);
    }

    private static String formatZeroPadLong(long val, int width) {
        String s = Long.toString(Math.abs(val));
        if (s.length() > width) {
            return s.substring(s.length() - width);
        }
        if (s.length() == width) {
            return s;
        }
        return "0".repeat(width - s.length()) + s;
    }

    // ---- Arithmetic truncation helpers ----

    private static boolean fitsSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal limit = BigDecimal.valueOf(pow10(intDigits + scale), scale);
        return scaled.abs().compareTo(limit) < 0;
    }

    private static BigDecimal truncSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        java.math.BigInteger mod = java.math.BigInteger.TEN.pow(intDigits + scale);
        java.math.BigInteger unscaled = scaled.unscaledValue().remainder(mod);
        return new BigDecimal(unscaled, scale);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int intDigits, int scale) {
        return truncSigned(val.abs(), intDigits, scale);
    }

    private static int unsignedPic9(int val, int digits) {
        int mod = (int) pow10(digits);
        return Math.abs(val) % mod;
    }

    private static long pow10(int n) {
        long r = 1;
        for (int i = 0; i < n; i++) {
            r *= 10;
        }
        return r;
    }

    // ---- Binary/EBCDIC-sign I/O helpers ----

    private static boolean readExact(InputStream in, byte[] buf) throws IOException {
        int off = 0;
        while (off < buf.length) {
            int n = in.read(buf, off, buf.length - off);
            if (n < 0) {
                return false;
            }
            off += n;
        }
        return true;
    }

    private static void writeIso(OutputStream out, String s, int len) throws IOException {
        byte[] bytes = s.getBytes(StandardCharsets.ISO_8859_1);
        if (bytes.length != len) {
            throw new IllegalStateException("Expected length " + len + " but got " + bytes.length + ": [" + s + "]");
        }
        out.write(bytes);
    }

    private static String decodeStr(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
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
            int d = (b >= '0' && b <= '9') ? (b - '0') : 0;
            val = val * 10 + d;
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long v = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(v, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        boolean neg = false;
        long val = 0;
        for (int i = 0; i < len; i++) {
            char c = (char) (buf[off + i] & 0xFF);
            int d;
            if (i == len - 1) {
                if (c == '{') {
                    d = 0;
                } else if (c >= 'A' && c <= 'I') {
                    d = c - 'A' + 1;
                } else if (c == '}') {
                    d = 0;
                    neg = true;
                } else if (c >= 'J' && c <= 'R') {
                    d = c - 'J' + 1;
                    neg = true;
                } else if (c >= '0' && c <= '9') {
                    d = c - '0';
                } else {
                    d = 0;
                }
            } else {
                d = (c >= '0' && c <= '9') ? (c - '0') : 0;
            }
            val = val * 10 + d;
        }
        if (neg) {
            val = -val;
        }
        return BigDecimal.valueOf(val, scale);
    }

    private static void writeSignedDisplay(byte[] buf, int off, int len, BigDecimal val, int scale) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN).movePointRight(scale);
        long mod = pow10(len);
        long v = scaled.toBigInteger().mod(java.math.BigInteger.valueOf(mod)).longValueExact();
        String digits = formatZeroPadLong(v, len);
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) digits.charAt(i);
        }
        int last = digits.charAt(len - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (last == 0) ? '}' : (char) ('J' + last - 1);
        } else {
            overpunch = (last == 0) ? '{' : (char) ('A' + last - 1);
        }
        buf[off + len - 1] = (byte) overpunch;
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
