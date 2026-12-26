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
    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal FEE_LOW_BAL = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXC_WD = new BigDecimal("2.50");
    private static final BigDecimal MIN_BAL_NO_FEE = new BigDecimal("1000");

    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_AC_YTD = new BigDecimal("99999.99");

    private static final BigDecimal TEN_POW_9 = BigDecimal.TEN.pow(9);
    private static final BigDecimal TEN_POW_12 = BigDecimal.TEN.pow(12);
    private static final BigDecimal TEN_POW_7 = BigDecimal.TEN.pow(7);
    private static final BigDecimal TEN_POW_5 = BigDecimal.TEN.pow(5);
    private static final BigDecimal TEN_POW_3 = BigDecimal.TEN.pow(3);
    private static final BigDecimal TEN_POW_11 = BigDecimal.TEN.pow(11);

    private static final String LOW_VALUES_4 = "\u0000\u0000\u0000\u0000";

    private static class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    // Files
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream newOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    // File buffers / EOF switches
    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    private final byte[] parmBuf = new byte[20];
    private final byte[] rateBuf = new byte[20];
    private final byte[] acctBuf = new byte[80];
    private final byte[] txnBuf = new byte[40];

    // PARM fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private char prmFeeSw;

    // RATE table
    private int rateCnt = 0;
    private final RateEntry[] rateTable = new RateEntry[12];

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
    private boolean acBalDirty;
    private boolean acLastIntDirty;
    private boolean acYtdIntDirty;

    // TXN fields
    private int txNo;
    private int txDate;
    private char txCode;
    private BigDecimal txAmt;
    private boolean txAmtNumeric;

    // DATE-WORK
    private int dwYyyy;
    private int dwMm;
    private int dwDd;
    private int dwDayno;
    private int dwQuot;
    private int dwRem;

    // WORK-AREAS
    private int wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES_4;
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsDays;
    private int wsWdCnt;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4);
    private BigDecimal wsAccum = BigDecimal.ZERO.setScale(2);
    private long wsAvg;
    private BigDecimal wsInt = BigDecimal.ZERO.setScale(2);
    private BigDecimal wsTax = BigDecimal.ZERO.setScale(1);
    private BigDecimal wsFee = BigDecimal.ZERO.setScale(2);
    private BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2);
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // TOTALS
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2);

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java -cp out Intpost <dir>");
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmIn = Files.newInputStream(dir.resolve("PARMIN"));
        rateIn = Files.newInputStream(dir.resolve("RATEIN"));
        acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
        txnIn = Files.newInputStream(dir.resolve("TXNIN"));
        newOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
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
            closeQuietly(newOut);
            closeQuietly(rejOut);
            closeQuietly(rptOut);
        }
    }

    private boolean init() throws IOException {
        if (!readRecord(parmIn, parmBuf)) {
            returnCode = 12;
            return false;
        }
        prmRunDate = parseUnsignedInt(parmBuf, 0, 8);
        prmYyyy = parseUnsignedInt(parmBuf, 0, 4);
        prmMm = parseUnsignedInt(parmBuf, 4, 2);
        prmFeeSw = (char) (parmBuf[8] & 0xFF);

        while (!rateEof) {
            loadRate();
        }

        dwYyyy = prmYyyy;
        dwMm = prmMm;
        dwDd = parseUnsignedInt(parmBuf, 6, 2);
        computeDayNumber();
        wsRunDay = dwDayno;
        wsYearDays = (dwRem == 0) ? 366 : 365;

        dwDd = 1;
        wsStartDate = dwYyyy * 10000 + dwMm * 100 + dwDd;
        computeDayNumber();
        wsStartDay = dwDayno;

        readAcct();
        readTxn();
        return true;
    }

    private void loadRate() throws IOException {
        if (!readRecord(rateIn, rateBuf)) {
            rateEof = true;
            return;
        }
        if (rateCnt < 12) {
            RateEntry e = new RateEntry();
            e.type = isoString(rateBuf, 0, 2);
            e.min = parseUnsignedLong(rateBuf, 2, 9);
            e.rate = parseUnsignedDecimal(rateBuf, 11, 5, 4);
            rateTable[rateCnt] = e;
            rateCnt++;
        }
    }

    private boolean processAccount() throws IOException {
        if (acNo <= wsPrevNo) {
            System.out.printf("INTPOST: ACCOUNT OUT OF SEQUENCE %08d%n", acNo);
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

        wsAccum = BigDecimal.ZERO.setScale(2);
        wsWdCnt = 0;
        wsInt = BigDecimal.ZERO.setScale(2);
        wsTax = BigDecimal.ZERO.setScale(1);
        wsFee = BigDecimal.ZERO.setScale(2);
        wsExcFee = BigDecimal.ZERO.setScale(2);
        wsFlag = ' ';
        wsLastDay = wsStartDay;
        acBalDirty = false;
        acLastIntDirty = false;
        acYtdIntDirty = false;

        while (!txnEof && txNo < acNo) {
            processOrphan();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = BigDecimal.ZERO.setScale(2);
            acYtdIntDirty = true;
        }

        if (acStatus != 'C') {
            calcInterest();
            calcFees();
        }

        writeAccountAndReport();
        readAcct();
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

        dwYyyy = txDate / 10000;
        dwMm = (txDate / 100) % 100;
        dwDd = txDate % 100;
        computeDayNumber();
        int wsTxnDay = dwDayno;

        wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), TEN_POW_12, 2);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D': {
                BigDecimal next = acBal.add(txAmt).setScale(2, RoundingMode.DOWN);
                if (next.abs().compareTo(MAX_AC_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
                    acBalDirty = true;
                }
                break;
            }
            case 'W':
                acBal = truncSigned(acBal.subtract(txAmt), TEN_POW_9, 2);
                acBalDirty = true;
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = truncSigned(acBal.add(txAmt), TEN_POW_9, 2);
                acBalDirty = true;
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = truncSigned(acBal.subtract(txAmt), TEN_POW_9, 2);
                acBalDirty = true;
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
        wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), TEN_POW_12, 2);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = truncSigned(
                wsAccum.multiply(RATE_OVERDRAFT).divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                TEN_POW_7, 2);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            wsAvg = truncSigned(
                wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP),
                TEN_POW_9, 0).longValueExact();
            findRate();
            applyLoyalty();
            BigDecimal wsDaily = truncUnsigned(
                wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN),
                BigDecimal.TEN, 8);
            wsInt = truncSigned(
                wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                TEN_POW_7, 2);
            wsTax = truncUnsigned(
                wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN),
                TEN_POW_5, 1);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1);
            }
        }

        // 4000-POST
        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), TEN_POW_9, 2);
        acBalDirty = true;
        acLastInt = truncSigned(wsInt, TEN_POW_7, 2);
        acLastIntDirty = true;
        BigDecimal nextYtd = acYtdInt.add(wsInt).setScale(2, RoundingMode.DOWN);
        if (nextYtd.abs().compareTo(MAX_AC_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
            acYtdIntDirty = true;
        }
    }

    private void findRate() {
        for (int i = 0; i < rateCnt; i++) {
            RateEntry e = rateTable[i];
            if (e.type.equals(acType) && wsAvg >= e.min) {
                wsRate = e.rate;
            }
        }
    }

    private void applyLoyalty() {
        dwYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        dwMm = acOpenMm;
        dwDd = acOpenDd;
        computeDayNumber();
        int wsAge = wsRunDay - dwDayno;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = truncUnsigned(wsRate.add(RATE_LOYALTY), BigDecimal.TEN, 4);
        }
    }

    private void calcFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(MIN_BAL_NO_FEE) < 0) {
            wsFee = FEE_LOW_BAL;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncUnsigned(acBal, TEN_POW_5, 2);
            }
            acBal = truncSigned(acBal.subtract(wsFee), TEN_POW_9, 2);
            acBalDirty = true;
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(FEE_EXC_WD),
                TEN_POW_3, 2);
            acBal = truncSigned(acBal.subtract(wsExcFee), TEN_POW_9, 2);
            acBalDirty = true;
        }
    }

    private void writeAccountAndReport() throws IOException {
        // Update modified fields in acctBuf and preserve all other bytes verbatim
        if (acBalDirty) {
            writeEbcdicSigned(acctBuf, 20, 11, 2, acBal);
        }
        if (acLastIntDirty) {
            writeEbcdicSigned(acctBuf, 31, 9, 2, acLastInt);
        }
        if (acYtdIntDirty) {
            writeEbcdicSigned(acctBuf, 41, 7, 2, acYtdInt);
        }
        newOut.write(acctBuf);

        // Build RPT-DETAIL (91 chars in COBOL, truncated to 90 on write to RPT-REC)
        wsFee = truncUnsigned(wsFee.add(wsExcFee), TEN_POW_5, 2);
        StringBuilder sb = new StringBuilder(91);
        sb.append(formatUnsignedZero(acNo, 8));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
        sb.append(' ');
        sb.append(formatZBal(acBal));
        sb.append(' ');
        sb.append(formatZIntCr(wsInt));
        sb.append(' ');
        sb.append(formatZTax(wsTax));
        sb.append(' ');
        sb.append(formatZFee(wsFee));
        sb.append(' ');
        sb.append(formatRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.write(sb.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncSigned(brBal.add(acBal), TEN_POW_11, 2);
        gtBal = truncSigned(gtBal.add(acBal), TEN_POW_11, 2);
        brInt = truncSigned(brInt.add(wsInt), TEN_POW_9, 2);
        gtInt = truncSigned(gtInt.add(wsInt), TEN_POW_9, 2);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2);
        brInt = BigDecimal.ZERO.setScale(2);
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatZCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(intl));
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.write(sb.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeReject() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rej = new byte[50];
        Arrays.fill(rej, (byte) ' ');
        String seq = formatUnsignedZero(wsRejSeq, 4);
        for (int i = 0; i < 4; i++) {
            rej[i] = (byte) seq.charAt(i);
        }
        rej[4] = (byte) wsRejCode.charAt(0);
        rej[5] = (byte) wsRejCode.charAt(1);
        System.arraycopy(txnBuf, 0, rej, 6, 40);
        rejOut.write(rej);
    }

    private void computeDayNumber() {
        dwQuot = dwYyyy / 4;
        dwRem = dwYyyy % 4;
        dwDayno = (dwYyyy * 365 + dwQuot + CUM_DAY[dwMm] + dwDd) % 10000000;
        if (dwRem == 0 && dwMm < 3) {
            dwDayno = Math.abs(dwDayno - 1) % 10000000;
        }
    }

    private void readAcct() throws IOException {
        if (!readRecord(acctIn, acctBuf)) {
            acctEof = true;
            return;
        }
        acNo = parseUnsignedInt(acctBuf, 0, 8);
        acType = isoString(acctBuf, 8, 2);
        acBranch = isoString(acctBuf, 10, 4);
        acOpenYy = parseUnsignedInt(acctBuf, 14, 2);
        acOpenMm = parseUnsignedInt(acctBuf, 16, 2);
        acOpenDd = parseUnsignedInt(acctBuf, 18, 2);
        acBal = parseEbcdicSigned(acctBuf, 20, 11, 2);
        acLastInt = parseEbcdicSigned(acctBuf, 31, 9, 2);
        acStatus = (char) (acctBuf[40] & 0xFF);
        acYtdInt = parseEbcdicSigned(acctBuf, 41, 7, 2);
        acName = isoString(acctBuf, 48, 20);
    }

    private void readTxn() throws IOException {
        if (!readRecord(txnIn, txnBuf)) {
            txnEof = true;
            return;
        }
        txNo = parseUnsignedInt(txnBuf, 0, 8);
        txDate = parseUnsignedInt(txnBuf, 8, 8);
        txCode = (char) (txnBuf[16] & 0xFF);
        txAmtNumeric = isAllDigits(txnBuf, 17, 9);
        txAmt = txAmtNumeric ? parseUnsignedDecimal(txnBuf, 17, 9, 2) : BigDecimal.ZERO.setScale(2);
    }

    private static boolean readRecord(InputStream in, byte[] buf) throws IOException {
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

    // --- Parsing helpers ---

    private static String isoString(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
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

    private static int parseUnsignedInt(byte[] buf, int off, int len) {
        int val = 0;
        for (int i = off; i < off + len; i++) {
            int d = (buf[i] & 0xFF) & 0x0F;
            val = val * 10 + d;
        }
        return val;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len; i++) {
            int d = (buf[i] & 0xFF) & 0x0F;
            val = val * 10 + d;
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long unscaled = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static BigDecimal parseEbcdicSigned(byte[] buf, int off, int len, int scale) {
        long unscaled = 0;
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            int d = (buf[off + i] & 0xFF) & 0x0F;
            unscaled = unscaled * 10 + d;
        }
        int last = buf[off + len - 1] & 0xFF;
        int d;
        if (last >= '0' && last <= '9') {
            d = last - '0';
        } else if (last == '{') {
            d = 0;
        } else if (last >= 'A' && last <= 'I') {
            d = last - 'A' + 1;
        } else if (last == '}') {
            d = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            d = last - 'J' + 1;
            neg = true;
        } else {
            d = last & 0x0F;
        }
        unscaled = unscaled * 10 + d;
        if (neg && unscaled != 0) {
            unscaled = -unscaled;
        }
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static void writeEbcdicSigned(byte[] buf, int off, int len, int scale, BigDecimal val) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        BigDecimal abs = scaled.abs();
        long unscaled = abs.movePointRight(scale).longValueExact();
        long mod = 1L;
        for (int i = 0; i < len; i++) {
            mod *= 10L;
        }
        unscaled %= mod;
        if (unscaled == 0) {
            neg = false;
        }
        for (int i = len - 1; i >= 0; i--) {
            int digit = (int) (unscaled % 10);
            unscaled /= 10;
            if (i == len - 1) {
                if (neg) {
                    buf[off + i] = (byte) (digit == 0 ? '}' : ('J' + digit - 1));
                } else {
                    buf[off + i] = (byte) (digit == 0 ? '{' : ('A' + digit - 1));
                }
            } else {
                buf[off + i] = (byte) ('0' + digit);
            }
        }
    }

    // --- Arithmetic truncation helpers ---

    private static BigDecimal truncSigned(BigDecimal val, BigDecimal intMod, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        BigDecimal abs = scaled.abs();
        BigDecimal mod = intMod;
        BigDecimal rem = abs.remainder(mod);
        if (rem.signum() == 0) {
            return BigDecimal.ZERO.setScale(scale);
        }
        return (neg ? rem.negate() : rem).setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, BigDecimal intMod, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        return scaled.remainder(intMod).setScale(scale, RoundingMode.DOWN);
    }

    // --- Report formatting helpers ---

    private static String formatUnsignedZero(long val, int width) {
        String s = Long.toString(Math.abs(val));
        if (s.length() > width) {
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

    private static String formatZCnt(int cnt) {
        return formatZeroSuppressed(BigDecimal.valueOf(cnt), 5, 0, "ZZ,ZZ9");
    }

    private static String formatZBal(BigDecimal val) {
        // Z,ZZZ,ZZ9.99-
        boolean neg = val.signum() < 0;
        String num = formatZeroSuppressed(val, 7, 2, "Z,ZZZ,ZZ9.99");
        return num + (neg ? '-' : ' ');
    }

    private static String formatZIntCr(BigDecimal val) {
        // ZZ,ZZ9.99CR
        boolean neg = val.signum() < 0;
        String num = formatZeroSuppressed(val, 5, 2, "ZZ,ZZ9.99");
        return num + (neg ? "CR" : "  ");
    }

    private static String formatZTax(BigDecimal val) {
        // Z,ZZ9.9 BLANK WHEN ZERO
        BigDecimal v = truncUnsigned(val, BigDecimal.TEN.pow(4), 1);
        if (v.signum() == 0) {
            return "       ";
        }
        return formatZeroSuppressed(v, 4, 1, "Z,ZZ9.9");
    }

    private static String formatZFee(BigDecimal val) {
        // ZZ9.99 BLANK WHEN ZERO
        BigDecimal v = truncUnsigned(val, BigDecimal.TEN.pow(3), 2);
        if (v.signum() == 0) {
            return "      ";
        }
        return formatZeroSuppressed(v, 3, 2, "ZZ9.99");
    }

    private static String formatRate(BigDecimal val) {
        // 9.9(4)
        BigDecimal v = truncUnsigned(val, BigDecimal.TEN, 4);
        return v.toPlainString();
    }

    private static String formatRlBal(BigDecimal val) {
        // $$,$$$,$$$,$$9.99- (10 floating $ => 9 digit slots + 1 '9' = 10 int digits)
        boolean neg = val.signum() < 0;
        BigDecimal v = truncUnsigned(val, BigDecimal.TEN.pow(10), 2);
        String digits = digitsString(v, 10, 2);
        String raw = formatFloatingPrefix(digits, 10, 2, "$$,$$$,$$$,$$9.99", '$');
        return raw + (neg ? '-' : ' ');
    }

    private static String formatRlInt(BigDecimal val) {
        // -,---,---,--9.99 (9 floating - => 8 digit slots + 1 '9' = 9 int digits)
        boolean neg = val.signum() < 0;
        BigDecimal v = truncUnsigned(val, BigDecimal.TEN.pow(9), 2);
        String digits = digitsString(v, 9, 2);
        return formatFloatingPrefix(digits, 9, 2, "-,---,---,--9.99", neg ? '-' : ' ');
    }

    private static String formatZeroSuppressed(BigDecimal val, int intDigits, int scale, String pattern) {
        BigDecimal v = truncUnsigned(val, BigDecimal.TEN.pow(intDigits), scale);
        String digits = digitsString(v, intDigits, scale);
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == 'Z') {
                char d = digits.charAt(di++);
                if (d != '0' || started) {
                    started = true;
                    out[i] = d;
                } else {
                    out[i] = ' ';
                }
            } else if (p == '9') {
                started = true;
                out[i] = digits.charAt(di++);
            } else if (p == ',') {
                out[i] = started ? ',' : ' ';
            } else {
                out[i] = p;
            }
        }
        return new String(out);
    }

    private static String formatFloatingPrefix(String digits, int intDigits, int scale, String pattern, char prefix) {
        // pattern has leading prefix slot(s), e.g. "$,$$$,$$$,$$9.99" has length 17?
        // Actually callers pass exact full length pattern excluding trailing sign:
        // RL-BAL: "$$,$$$,$$$,$$9.99" (17 chars)
        // RL-INT: "-,---,---,--9.99" (16 chars)
        // We compute it directly from the significant integer string.
        String intPart = digits.substring(0, intDigits);
        String fracPart = digits.substring(intDigits);
        int firstNonZero = 0;
        while (firstNonZero < intDigits - 1 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        String sig = intPart.substring(firstNonZero);
        StringBuilder withCommas = new StringBuilder();
        for (int i = 0; i < sig.length(); i++) {
            if (i > 0 && (sig.length() - i) % 3 == 0) {
                withCommas.append(',');
            }
            withCommas.append(sig.charAt(i));
        }
        String core = (prefix == ' ' ? "" : String.valueOf(prefix)) + withCommas + "." + fracPart;
        int totalWidth = pattern.length();
        if (core.length() >= totalWidth) {
            return core.substring(core.length() - totalWidth);
        }
        return " ".repeat(totalWidth - core.length()) + core;
    }

    private static String digitsString(BigDecimal absVal, int intDigits, int scale) {
        BigDecimal scaled = absVal.setScale(scale, RoundingMode.DOWN);
        String plain = scaled.movePointRight(scale).toBigInteger().toString();
        int total = intDigits + scale;
        if (plain.length() > total) {
            return plain.substring(plain.length() - total);
        }
        return "0".repeat(total - plain.length()) + plain;
    }
}
