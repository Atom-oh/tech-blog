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

    private static final BigDecimal BD_ZERO = BigDecimal.ZERO;
    private static final BigDecimal BD_ONE = BigDecimal.ONE;
    private static final BigDecimal BD_OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal BD_TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal BD_LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal BD_LOW_BAL_LIMIT = new BigDecimal("1000");
    private static final BigDecimal BD_LOW_BAL_FEE = new BigDecimal("7.50");
    private static final BigDecimal BD_EXC_FEE_UNIT = new BigDecimal("2.50");

    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_AC_LAST_INT = new BigDecimal("9999999.99");
    private static final BigDecimal MAX_AC_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal MAX_WS_ACCUM = new BigDecimal("999999999999.99");
    private static final BigDecimal MAX_WS_INT = new BigDecimal("9999999.99");
    private static final BigDecimal MAX_WS_TAX = new BigDecimal("99999.9");
    private static final BigDecimal MAX_WS_FEE = new BigDecimal("99999.99");
    private static final BigDecimal MAX_WS_EXC_FEE = new BigDecimal("999.99");
    private static final BigDecimal MAX_WS_RATE = new BigDecimal("9.9999");
    private static final BigDecimal MAX_BR_BAL = new BigDecimal("99999999999.99");
    private static final BigDecimal MAX_BR_INT = new BigDecimal("999999999.99");

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private final byte[] parmRec = new byte[PARM_LEN];
    private final byte[] rateRec = new byte[RATE_LEN];
    private final byte[] acctRec = new byte[ACCT_LEN];
    private final byte[] txnRec = new byte[TXN_LEN];

    private int returnCode = 0;

    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    // PARM fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private char prmFeeSw;

    // RATE table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // ACCT fields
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

    // TXN fields
    private int txNo;
    private int txDate;
    private char txCode;
    private boolean txAmtNumeric;
    private BigDecimal txAmt;

    // Working storage
    private int wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum;
    private long wsAvg;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private String wsRejCode;
    private int wsRejSeq = 0;
    private char wsFlag;

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BD_ZERO;
    private BigDecimal brInt = BD_ZERO;
    private int gtCnt = 0;
    private BigDecimal gtBal = BD_ZERO;
    private BigDecimal gtInt = BD_ZERO;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java -cp out Intpost <dir>");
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
        acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
        rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
        rptOut = Files.newOutputStream(dir.resolve("RPTOUT"));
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
            writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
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

    private boolean init() throws IOException {
        if (!readExact(parmIn, parmRec)) {
            returnCode = 12;
            return false;
        }
        prmRunDate = parseUnsignedInt(parmRec, 0, 8);
        prmYyyy = parseUnsignedInt(parmRec, 0, 4);
        prmMm = parseUnsignedInt(parmRec, 4, 2);
        prmFeeSw = (char) (parmRec[8] & 0xFF);

        while (!rateEof) {
            loadRate();
        }

        int[] dayInfo = dayNumber(prmYyyy, prmMm, parseUnsignedInt(parmRec, 6, 2));
        wsRunDay = dayInfo[0];
        wsYearDays = (dayInfo[1] == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();
        return true;
    }

    private void loadRate() throws IOException {
        if (!readExact(rateIn, rateRec)) {
            rateEof = true;
            return;
        }
        if (rateCnt < 12) {
            reType[rateCnt] = getString(rateRec, 0, 2);
            reMin[rateCnt] = parseUnsignedLong(rateRec, 2, 9);
            reRate[rateCnt] = parseUnsignedDecimal(rateRec, 11, 5, 4);
            rateCnt++;
        }
    }

    private boolean processAccount() throws IOException {
        if (acNo <= wsPrevNo) {
            System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acNo));
            returnCode = 16;
            return false;
        }
        wsPrevNo = acNo;
        if (!acBranch.equals(wsPrevBranch)) {
            if (!wsPrevBranch.equals("\0\0\0\0")) {
                writeBranchTotal();
            }
            wsPrevBranch = acBranch;
        }

        wsAccum = BD_ZERO.setScale(2, RoundingMode.DOWN);
        wsWdCnt = 0;
        wsInt = BD_ZERO.setScale(2, RoundingMode.DOWN);
        wsTax = BD_ZERO.setScale(1, RoundingMode.DOWN);
        wsFee = BD_ZERO.setScale(2, RoundingMode.DOWN);
        wsExcFee = BD_ZERO.setScale(2, RoundingMode.DOWN);
        wsFlag = ' ';
        wsLastDay = wsStartDay;

        while (!txnEof && txNo < acNo) {
            processOrphan();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = BD_ZERO.setScale(2, RoundingMode.DOWN);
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
        int wsTxnDay = dayNumber(ty, tm, td)[0];
        int wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_AC_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next.setScale(2, RoundingMode.DOWN);
                }
            }
            case 'W' -> {
                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = truncSigned(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> {
                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
            }
            default -> wsRejCode = "E3";
        }

        if (!wsRejCode.equals("  ")) {
            writeReject();
        }
        readTxn();
    }

    private void calcInterest() {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            wsInt = truncSigned(
                wsAccum.multiply(BD_OVERDRAFT_RATE)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                7, 2);
            postInterest();
            return;
        }

        wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
        BigDecimal avgBd = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP);
        wsAvg = avgBd.longValue() % 1_000_000_000L;

        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }

        applyLoyalty();

        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        wsDaily = truncUnsigned(wsDaily, 1, 8);
        wsInt = truncSigned(wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP), 7, 2);
        wsTax = truncUnsigned(wsInt.multiply(BD_TAX_RATE).setScale(1, RoundingMode.DOWN), 5, 1);
        if (wsTax.compareTo(BD_ONE) < 0) {
            wsTax = BD_ZERO.setScale(1, RoundingMode.DOWN);
        }
        postInterest();
    }

    private void applyLoyalty() {
        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
        int wsAge = wsRunDay - wsOpenDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = truncUnsigned(wsRate.add(BD_LOYALTY_BONUS), 1, 4);
        }
    }

    private void postInterest() {
        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncSigned(wsInt, 7, 2);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_AC_YTD_INT) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
        }
    }

    private void calcFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(BD_LOW_BAL_LIMIT) < 0) {
            wsFee = BD_LOW_BAL_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncUnsigned(acBal.abs(), 5, 2);
            }
            acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_EXC_FEE_UNIT), 3, 2);
            acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccountAndReport() throws IOException {
        writeSignedDecimal(acctRec, 20, 11, 2, acBal);
        writeSignedDecimal(acctRec, 31, 9, 2, acLastInt);
        writeSignedDecimal(acctRec, 41, 7, 2, acYtdInt);
        acctOut.write(acctRec);

        wsFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);

        StringBuilder sb = new StringBuilder(91);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(acName, 0, 12);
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
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        writeRptLine(sb.substring(0, RPT_LEN));

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncSigned(brBal.add(acBal), 11, 2);
        gtBal = truncSigned(gtBal.add(acBal), 11, 2);
        brInt = truncSigned(brInt.add(wsInt), 9, 2);
        gtInt = truncSigned(gtInt.add(wsInt), 9, 2);

        readAcct();
    }

    private void writeBranchTotal() throws IOException {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BD_ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BD_ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl)
            throws IOException {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatCnt(cnt));
        sb.append(' ');
        sb.append(formatTotalBal(bal));
        sb.append(' ');
        sb.append(formatTotalInt(intl));
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        writeRptLine(sb.substring(0, RPT_LEN));
    }

    private void writeReject() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        byte[] seqBytes = String.format("%04d", wsRejSeq).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seqBytes, 0, rec, 0, 4);
        byte[] codeBytes = wsRejCode.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(codeBytes, 0, rec, 4, 2);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.write(rec);
    }

    private void writeRptLine(String line) throws IOException {
        byte[] bytes = line.getBytes(StandardCharsets.ISO_8859_1);
        if (bytes.length == RPT_LEN) {
            rptOut.write(bytes);
        } else {
            byte[] out = new byte[RPT_LEN];
            Arrays.fill(out, (byte) ' ');
            System.arraycopy(bytes, 0, out, 0, Math.min(bytes.length, RPT_LEN));
            rptOut.write(out);
        }
    }

    private void readAcct() throws IOException {
        if (!readExact(acctIn, acctRec)) {
            acctEof = true;
            return;
        }
        acNo = parseUnsignedInt(acctRec, 0, 8);
        acType = getString(acctRec, 8, 2);
        acBranch = getString(acctRec, 10, 4);
        acOpenYy = parseUnsignedInt(acctRec, 14, 2);
        acOpenMm = parseUnsignedInt(acctRec, 16, 2);
        acOpenDd = parseUnsignedInt(acctRec, 18, 2);
        acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        acLastInt = parseSignedDecimal(acctRec, 31, 9, 2);
        acStatus = (char) (acctRec[40] & 0xFF);
        acYtdInt = parseSignedDecimal(acctRec, 41, 7, 2);
        acName = getString(acctRec, 48, 20);
    }

    private void readTxn() throws IOException {
        if (!readExact(txnIn, txnRec)) {
            txnEof = true;
            return;
        }
        txNo = parseUnsignedInt(txnRec, 0, 8);
        txDate = parseUnsignedInt(txnRec, 8, 8);
        txCode = (char) (txnRec[16] & 0xFF);
        txAmtNumeric = isAllDigits(txnRec, 17, 9);
        if (txAmtNumeric) {
            txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);
        } else {
            txAmt = BD_ZERO;
        }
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

    private static BigDecimal truncSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal limit = BigDecimal.TEN.pow(intDigits + scale);
        BigDecimal unscaled = scaled.unscaledValue() != null
            ? new BigDecimal(scaled.unscaledValue()).remainder(limit)
            : BD_ZERO;
        return new BigDecimal(unscaled.toBigIntegerExact(), scale);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN);
        BigDecimal limit = BigDecimal.TEN.pow(intDigits + scale);
        BigDecimal unscaled = new BigDecimal(scaled.unscaledValue()).remainder(limit);
        return new BigDecimal(unscaled.toBigIntegerExact(), scale);
    }

    // PICTURE formatting helpers

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().movePointRight(2).longValue() % 1_000_000_000L;
        String digits = String.format("%09d", unscaled);
        String s = applyZeroSuppress(digits.substring(0, 7), "Z,ZZZ,ZZ9")
            + "." + digits.substring(7, 9)
            + (neg ? "-" : " ");
        return s;
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatIntCr(BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().movePointRight(2).longValue() % 10_000_000L;
        String digits = String.format("%07d", unscaled);
        String s = applyZeroSuppress(digits.substring(0, 5), "ZZ,ZZ9")
            + "." + digits.substring(5, 7)
            + (neg ? "CR" : "  ");
        return s;
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal val) {
        long unscaled = val.abs().movePointRight(1).longValue() % 100_000L;
        if (unscaled == 0) {
            return "       ";
        }
        String digits = String.format("%05d", unscaled);
        return applyZeroSuppress(digits.substring(0, 4), "Z,ZZ9") + "." + digits.substring(4, 5);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal val) {
        long unscaled = val.abs().movePointRight(2).longValue() % 100_000L;
        if (unscaled == 0) {
            return "      ";
        }
        String digits = String.format("%05d", unscaled);
        return applyZeroSuppress(digits.substring(0, 3), "ZZ9") + "." + digits.substring(3, 5);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal val) {
        long unscaled = val.abs().movePointRight(4).longValue() % 100_000L;
        String digits = String.format("%05d", unscaled);
        return digits.substring(0, 1) + "." + digits.substring(1, 5);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int val) {
        String digits = String.format("%05d", val % 100_000);
        return applyZeroSuppress(digits, "ZZ,ZZ9");
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().movePointRight(2).longValue() % 10_000_000_000_000L;
        String digits = String.format("%013d", unscaled);
        String intPart = applyFloating(digits.substring(0, 11), "$$,$$$,$$$,$$9", '$', true);
        return intPart + "." + digits.substring(11, 13) + (neg ? "-" : " ");
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().movePointRight(2).longValue() % 1_000_000_000_000L;
        String digits = String.format("%012d", unscaled);
        String intPart = applyFloating(digits.substring(0, 10), "-,---,---,--9", '-', neg);
        return intPart + "." + digits.substring(10, 12);
    }

    private static String applyZeroSuppress(String digits, String pattern) {
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean seen = false;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == ',') {
                out[i] = seen ? ',' : ' ';
            } else if (p == 'Z') {
                char d = digits.charAt(di++);
                if (d != '0' || seen) {
                    seen = true;
                    out[i] = d;
                } else {
                    out[i] = ' ';
                }
            } else if (p == '9') {
                out[i] = digits.charAt(di++);
                seen = true;
            }
        }
        return new String(out);
    }

    private static String applyFloating(String digits, String pattern, char sym, boolean showSym) {
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean seen = false;
        int lastSuppressedPos = -1;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == ',') {
                out[i] = seen ? ',' : ' ';
                if (!seen) {
                    lastSuppressedPos = i;
                }
            } else if (p == sym) {
                char d = digits.charAt(di++);
                if (d != '0' || seen) {
                    seen = true;
                    out[i] = d;
                } else {
                    out[i] = ' ';
                    lastSuppressedPos = i;
                }
            } else if (p == '9') {
                out[i] = digits.charAt(di++);
                seen = true;
            }
        }
        if (showSym && lastSuppressedPos >= 0) {
            out[lastSuppressedPos] = sym;
        }
        return new String(out);
    }

    // EBCDIC overpunch & byte helpers

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        boolean neg = false;
        long value = 0;
        for (int i = 0; i < len; i++) {
            char c = (char) (buf[off + i] & 0xFF);
            int d;
            if (i == len - 1) {
                int pi = POS_OVERPUNCH.indexOf(c);
                int ni = NEG_OVERPUNCH.indexOf(c);
                if (pi >= 0) {
                    d = pi;
                } else if (ni >= 0) {
                    d = ni;
                    neg = true;
                } else if (c >= '0' && c <= '9') {
                    d = c - '0';
                } else {
                    d = 0;
                }
            } else {
                d = (c >= '0' && c <= '9') ? (c - '0') : 0;
            }
            value = value * 10 + d;
        }
        if (neg) {
            value = -value;
        }
        return BigDecimal.valueOf(value, scale);
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN);
        long unscaled = scaled.movePointRight(scale).longValue();
        long mod = 1;
        for (int i = 0; i < len; i++) {
            mod *= 10;
        }
        unscaled = unscaled % mod;
        for (int i = len - 1; i >= 0; i--) {
            int d = (int) (unscaled % 10);
            unscaled /= 10;
            if (i == len - 1) {
                buf[off + i] = (byte) (neg ? NEG_OVERPUNCH.charAt(d) : POS_OVERPUNCH.charAt(d));
            } else {
                buf[off + i] = (byte) ('0' + d);
            }
        }
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long val = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(val, scale);
    }

    private static int parseUnsignedInt(byte[] buf, int off, int len) {
        return (int) parseUnsignedLong(buf, off, len);
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            char c = (char) (buf[off + i] & 0xFF);
            int d = (c >= '0' && c <= '9') ? (c - '0') : 0;
            val = val * 10 + d;
        }
        return val;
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

    private static String getString(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        return s + " ".repeat(len - s.length());
    }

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

    private static void closeQuietly(AutoCloseable c) {
        if (c != null) {
            try {
                c.close();
            } catch (Exception ignored) {
            }
        }
    }
}
