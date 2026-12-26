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
    private static final int TXN_LEN  = 40;
    private static final int REJ_LEN  = 50;
    private static final int RPT_LEN  = 90;

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CHECKING_MIN_BAL = new BigDecimal("1000.00");
    private static final BigDecimal CHECKING_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXCESS_WD_FEE = new BigDecimal("2.50");

    private static final BigDecimal MAX_BAL = new BigDecimal("1000000000.00");
    private static final BigDecimal MAX_YTD = new BigDecimal("100000.00");

    private static final byte[] LOW_VALUES_4 = new byte[]{0, 0, 0, 0};

    // Files
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream newOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private int returnCode = 0;

    // Record buffers
    private byte[] parmRec = new byte[PARM_LEN];
    private byte[] rateRec = new byte[RATE_LEN];
    private byte[] acctRec = new byte[ACCT_LEN];
    private byte[] txnRec  = new byte[TXN_LEN];

    // Switches
    private boolean acctEof = false;
    private boolean txnEof  = false;
    private boolean rateEof = false;

    // PARM fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private byte prmFeeSw;

    // RATE-TABLE
    private int rateCnt = 0;
    private final byte[][] reType = new byte[12][2];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // DATE-WORK
    private int dwYyyy;
    private int dwMm;
    private int dwDd;
    private int dwDayno;
    private int dwQuot;
    private int dwRem;

    // WORK-AREAS
    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = new byte[]{0, 0, 0, 0};
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsOpenDay;
    private int wsYearDays;
    private int wsDays;
    private int wsAge;
    private int wsWdCnt = 0;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
    private BigDecimal wsDaily = BigDecimal.ZERO.setScale(8, RoundingMode.DOWN);
    private BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private long wsAvg = 0;
    private BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
    private BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private byte wsFlag = ' ';

    // TOTALS
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    public static void main(String[] args) {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost app = new Intpost();
        int rc = app.run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) {
        try {
            parmIn = Files.newInputStream(dir.resolve("PARMIN"));
            rateIn = Files.newInputStream(dir.resolve("RATEIN"));
            acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
            txnIn  = Files.newInputStream(dir.resolve("TXNIN"));
            newOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
            rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
            rptOut = Files.newOutputStream(dir.resolve("RPTOUT"));

            if (!init()) {
                return returnCode;
            }
            while (!acctEof) {
                if (!processAccount()) {
                    return returnCode;
                }
            }
            while (!txnEof) {
                orphan();
            }
            writeBranchTotal();
            writeReportTotal(
                "TOTAL   ".getBytes(StandardCharsets.ISO_8859_1),
                "    ".getBytes(StandardCharsets.ISO_8859_1),
                gtCnt, gtBal, gtInt
            );
            return returnCode;
        } catch (IOException e) {
            throw new RuntimeException(e);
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
        if (!readRecord(parmIn, parmRec)) {
            returnCode = 12;
            return false;
        }
        prmRunDate = parseUnsignedInt(parmRec, 0, 8);
        prmYyyy    = parseUnsignedInt(parmRec, 0, 4);
        prmMm      = parseUnsignedInt(parmRec, 4, 2);
        prmDd      = parseUnsignedInt(parmRec, 6, 2);
        prmFeeSw   = parmRec[8];

        while (!rateEof) {
            loadRate();
        }

        setDwDate(prmRunDate);
        dayNumber();
        wsRunDay = dwDayno;
        wsYearDays = (dwRem == 0) ? 366 : 365;

        dwDd = 1;
        wsStartDate = dwYyyy * 10000 + dwMm * 100 + dwDd;
        dayNumber();
        wsStartDay = dwDayno;

        readAcct();
        readTxn();
        return true;
    }

    private void loadRate() throws IOException {
        if (!readRecord(rateIn, rateRec)) {
            rateEof = true;
            return;
        }
        if (rateCnt < 12) {
            reType[rateCnt][0] = rateRec[0];
            reType[rateCnt][1] = rateRec[1];
            reMin[rateCnt] = parseUnsignedLong(rateRec, 2, 9);
            reRate[rateCnt] = parseUnsignedDecimal(rateRec, 11, 5, 4);
            rateCnt++;
        }
    }

    private boolean processAccount() throws IOException {
        long acNo = parseUnsignedLong(acctRec, 0, 8);
        if (acNo <= wsPrevNo) {
            returnCode = 16;
            return false;
        }
        wsPrevNo = acNo;

        byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
        if (!Arrays.equals(acBranch, wsPrevBranch)) {
            if (!Arrays.equals(wsPrevBranch, LOW_VALUES_4)) {
                writeBranchTotal();
            }
            wsPrevBranch = acBranch;
        }

        wsAccum  = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsWdCnt  = 0;
        wsInt    = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsTax    = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
        wsFee    = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        wsFlag   = ' ';
        wsLastDay = wsStartDay;
        // Note: wsRate is intentionally NOT reset between accounts (matches COBOL original).

        while (!txnEof && parseUnsignedLong(txnRec, 0, 8) < acNo) {
            orphan();
        }
        while (!txnEof && parseUnsignedLong(txnRec, 0, 8) == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            writeSignedDecimal(acctRec, 41, 7, 2, BigDecimal.ZERO);
        }

        byte acStatus = acctRec[40];
        if (acStatus != 'C') {
            processInterest(acStatus);
            processFees();
        }

        // 2000-WRITE
        newOut.write(acctRec, 0, ACCT_LEN);

        BigDecimal acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        wsFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);

        writeReportDetail(
            acNo,
            Arrays.copyOfRange(acctRec, 48, 60),
            acBal,
            wsInt,
            wsTax,
            wsFee,
            wsRate,
            wsFlag
        );

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncSigned(brBal.add(acBal), 11, 2);
        gtBal = truncSigned(gtBal.add(acBal), 11, 2);
        brInt = truncSigned(brInt.add(wsInt), 9, 2);
        gtInt = truncSigned(gtInt.add(wsInt), 9, 2);

        readAcct();
        return true;
    }

    private void orphan() throws IOException {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() throws IOException {
        wsRejCode = "  ";
        if (!isNumericUnsigned(txnRec, 17, 9)) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        int txDate = parseUnsignedInt(txnRec, 8, 8);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if (acctRec[40] == 'C') {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }

        setDwDate(txDate);
        dayNumber();
        wsTxnDay = dwDayno;
        wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;

        BigDecimal acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = wsTxnDay;

        byte txCode = txnRec[16];
        BigDecimal txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);

        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) >= 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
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
        writeSignedDecimal(acctRec, 20, 11, 2, acBal);

        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void processInterest(byte acStatus) {
        wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        BigDecimal acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            wsInt = truncSigned(
                wsAccum.multiply(RATE_OVERDRAFT).divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                7, 2
            );
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal avgBd = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP);
            wsAvg = avgBd.toBigInteger().remainder(BigInteger.TEN.pow(9)).longValue();

            byte t0 = acctRec[8];
            byte t1 = acctRec[9];
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i][0] == t0 && reType[i][1] == t1 && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }

            // 4200-LOYALTY
            int openYy = parseUnsignedInt(acctRec, 14, 2);
            dwYyyy = (openYy < 50) ? 2000 + openYy : 1900 + openYy;
            dwMm = parseUnsignedInt(acctRec, 16, 2);
            dwDd = parseUnsignedInt(acctRec, 18, 2);
            dayNumber();
            wsOpenDay = dwDayno;
            wsAge = wsRunDay - wsOpenDay;
            if (t0 == 'S' && t1 == 'V' && wsAge > 1095) {
                wsRate = truncUnsigned(wsRate.add(LOYALTY_BONUS), 1, 4);
            }

            wsDaily = truncUnsigned(
                wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN),
                1, 8
            );
            wsInt = truncSigned(
                wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                7, 2
            );
            wsTax = truncUnsigned(
                wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN),
                5, 1
            );
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            }
        }

        // 4000-POST
        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
        writeSignedDecimal(acctRec, 20, 11, 2, acBal);
        writeSignedDecimal(acctRec, 31, 9, 2, wsInt);

        BigDecimal ytd = parseSignedDecimal(acctRec, 41, 7, 2);
        BigDecimal nextYtd = ytd.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) >= 0) {
            wsFlag = '*';
        } else {
            writeSignedDecimal(acctRec, 41, 7, 2, nextYtd);
        }
    }

    private void processFees() {
        byte t0 = acctRec[8];
        byte t1 = acctRec[9];
        BigDecimal acBal = parseSignedDecimal(acctRec, 20, 11, 2);

        if (t0 == 'C' && t1 == 'K' && prmFeeSw == 'Y' && acBal.compareTo(CHECKING_MIN_BAL) < 0) {
            wsFee = CHECKING_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncUnsigned(acBal, 5, 2);
            }
            acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
        }

        if (t0 == 'S' && t1 == 'V' && wsWdCnt > 6) {
            wsExcFee = truncUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(EXCESS_WD_FEE),
                3, 2
            );
            acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
        }

        writeSignedDecimal(acctRec, 20, 11, 2, acBal);
    }

    private void writeBranchTotal() throws IOException {
        writeReportTotal(
            "BRANCH  ".getBytes(StandardCharsets.ISO_8859_1),
            wsPrevBranch,
            brCnt, brBal, brInt
        );
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeReportDetail(long no, byte[] name12, BigDecimal bal, BigDecimal interest,
                                   BigDecimal tax, BigDecimal fee, BigDecimal rate, byte flag) throws IOException {
        byte[] out = new byte[RPT_LEN];
        Arrays.fill(out, (byte) ' ');
        int pos = 0;
        // RD-NO: PIC 9(8)
        writeAscii(out, pos, formatZeroPadded(no, 8));
        pos += 9;
        // RD-NAME: PIC X(12)
        System.arraycopy(name12, 0, out, pos, 12);
        pos += 13;
        // RD-BAL: PIC Z,ZZZ,ZZ9.99-
        writeAscii(out, pos, formatPic("Z,ZZZ,ZZ9.99-", bal, 2, false));
        pos += 14;
        // RD-INT: PIC ZZ,ZZ9.99CR
        writeAscii(out, pos, formatPic("ZZ,ZZ9.99CR", interest, 2, false));
        pos += 12;
        // RD-TAX: PIC Z,ZZ9.9 BLANK WHEN ZERO
        writeAscii(out, pos, formatPic("Z,ZZ9.9", tax, 1, true));
        pos += 8;
        // RD-FEE: PIC ZZ9.99 BLANK WHEN ZERO
        writeAscii(out, pos, formatPic("ZZ9.99", fee, 2, true));
        pos += 7;
        // RD-RATE: PIC 9.9(4)
        writeAscii(out, pos, formatPic("9.9999", rate, 4, false));
        pos += 7;
        // RD-FLAG: PIC X
        out[pos] = flag;
        // remaining 19 bytes are spaces (RPT-DETAIL is 91 bytes, RPT-REC is 90)
        rptOut.write(out, 0, RPT_LEN);
    }

    private void writeReportTotal(byte[] text8, byte[] branch4, int cnt,
                                  BigDecimal bal, BigDecimal interest) throws IOException {
        byte[] out = new byte[RPT_LEN];
        Arrays.fill(out, (byte) ' ');
        int pos = 0;
        // RL-TEXT: PIC X(8)
        System.arraycopy(text8, 0, out, pos, 8);
        pos += 9;
        // RL-BRANCH: PIC X(4)
        System.arraycopy(branch4, 0, out, pos, 4);
        pos += 5;
        // RL-CNT: PIC ZZ,ZZ9
        writeAscii(out, pos, formatPic("ZZ,ZZ9", BigDecimal.valueOf(cnt), 0, false));
        pos += 7;
        // RL-BAL: PIC $$,$$$,$$$,$$9.99-
        writeAscii(out, pos, formatPic("$$,$$$,$$$,$$9.99-", bal, 2, false));
        pos += 19;
        // RL-INT: PIC -,---,---,--9.99
        writeAscii(out, pos, formatPic("-,---,---,--9.99", interest, 2, false));
        rptOut.write(out, 0, RPT_LEN);
    }

    private void writeReject() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rej = new byte[REJ_LEN];
        Arrays.fill(rej, (byte) ' ');
        writeAscii(rej, 0, formatZeroPadded(wsRejSeq, 4));
        rej[4] = (byte) wsRejCode.charAt(0);
        rej[5] = (byte) wsRejCode.charAt(1);
        System.arraycopy(txnRec, 0, rej, 6, TXN_LEN);
        rejOut.write(rej, 0, REJ_LEN);
    }

    private void setDwDate(int yyyymmdd) {
        dwYyyy = yyyymmdd / 10000;
        dwMm   = (yyyymmdd / 100) % 100;
        dwDd   = yyyymmdd % 100;
    }

    private void dayNumber() {
        dwQuot = (dwYyyy / 4) % 10000;
        dwRem  = (dwYyyy % 4) % 10000;
        dwDayno = (dwYyyy * 365 + dwQuot + CUM_DAY[dwMm - 1] + dwDd) % 10000000;
        if (dwRem == 0 && dwMm < 3) {
            dwDayno = Math.abs(dwDayno - 1) % 10000000;
        }
    }

    private void readAcct() throws IOException {
        if (!readRecord(acctIn, acctRec)) {
            acctEof = true;
        }
    }

    private void readTxn() throws IOException {
        if (!readRecord(txnIn, txnRec)) {
            txnEof = true;
        }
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

    private static boolean isNumericUnsigned(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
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
        long v = 0;
        for (int i = off; i < off + len; i++) {
            v = v * 10 + (buf[i] - '0');
        }
        return v;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long v = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(v, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        boolean neg = false;
        BigInteger val = BigInteger.ZERO;
        BigInteger ten = BigInteger.TEN;
        for (int i = 0; i < len - 1; i++) {
            int d = (buf[off + i] & 0xFF) - '0';
            val = val.multiply(ten).add(BigInteger.valueOf(d));
        }
        int last = buf[off + len - 1] & 0xFF;
        int lastDigit;
        if (last >= '0' && last <= '9') {
            lastDigit = last - '0';
        } else if (last == '{') {
            lastDigit = 0;
        } else if (last >= 'A' && last <= 'I') {
            lastDigit = last - 'A' + 1;
        } else if (last == '}') {
            lastDigit = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            lastDigit = last - 'J' + 1;
            neg = true;
        } else {
            lastDigit = last & 0x0F;
        }
        val = val.multiply(ten).add(BigInteger.valueOf(lastDigit));
        if (neg) {
            val = val.negate();
        }
        return new BigDecimal(val, scale);
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, int scale, BigDecimal value) {
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        BigInteger mod = BigInteger.TEN.pow(len);
        BigInteger unscaled = scaled.unscaledValue().remainder(mod);
        boolean neg = unscaled.signum() < 0;
        String digits = unscaled.abs().toString();
        int pad = len - digits.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < digits.length() - 1; i++) {
            buf[off + pad + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static BigDecimal truncSigned(BigDecimal value, int intDigits, int scale) {
        BigDecimal s = value.setScale(scale, RoundingMode.DOWN);
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        return new BigDecimal(s.unscaledValue().remainder(mod), scale);
    }

    private static BigDecimal truncUnsigned(BigDecimal value, int intDigits, int scale) {
        BigDecimal s = value.setScale(scale, RoundingMode.DOWN);
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        return new BigDecimal(s.unscaledValue().remainder(mod).abs(), scale);
    }

    private static String formatZeroPadded(long v, int width) {
        String s = Long.toString(Math.abs(v));
        if (s.length() > width) {
            s = s.substring(s.length() - width);
        }
        StringBuilder sb = new StringBuilder(width);
        for (int i = s.length(); i < width; i++) {
            sb.append('0');
        }
        sb.append(s);
        return sb.toString();
    }

    private static String formatPic(String pic, BigDecimal value, int scale, boolean blankWhenZero) {
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        boolean zero = scaled.signum() == 0;
        if (blankWhenZero && zero) {
            return " ".repeat(pic.length());
        }

        // Count digit slots before/after decimal point and detect floating symbol
        int dotIdx = pic.indexOf('.');
        String intPic = dotIdx >= 0 ? pic.substring(0, dotIdx) : pic;
        int suffixStart = pic.length();
        if (pic.endsWith("CR")) {
            suffixStart = pic.length() - 2;
        } else if (pic.endsWith("-")) {
            suffixStart = pic.length() - 1;
        }
        String fracPic = dotIdx >= 0 ? pic.substring(dotIdx + 1, suffixStart) : "";
        String suffix = pic.substring(suffixStart);
        if (dotIdx < 0) {
            intPic = pic.substring(0, suffixStart);
        }

        char floatSym = 0;
        int floatCount = 0;
        int intDigits = 0;
        for (int i = 0; i < intPic.length(); i++) {
            char c = intPic.charAt(i);
            if (c == '$' || c == '-') {
                floatSym = c;
                floatCount++;
                if (floatCount > 1) {
                    intDigits++;
                }
            } else if (c == 'Z' || c == '9') {
                intDigits++;
            }
        }
        // When there's a floating symbol, leftmost position is reserved for the symbol,
        // and the remaining (floatCount - 1) positions + '9'/'Z' positions hold digits.
        int fracDigits = fracPic.length();

        BigInteger unscaled = scaled.unscaledValue().abs();
        BigInteger totalMod = BigInteger.TEN.pow(intDigits + fracDigits);
        String digits = unscaled.remainder(totalMod).toString();
        int totalDigits = intDigits + fracDigits;
        if (digits.length() < totalDigits) {
            digits = "0".repeat(totalDigits - digits.length()) + digits;
        }
        String intStr = digits.substring(0, intDigits);
        String fracStr = digits.substring(intDigits);

        // Find first non-zero digit in intStr
        int firstNonZero = -1;
        for (int i = 0; i < intStr.length(); i++) {
            if (intStr.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }

        // Build integer part
        StringBuilder out = new StringBuilder(pic.length());
        int dIdx = 0;
        // For floating symbol: find which intPic index gets the symbol
        // Note: if floatSym == '-' and !neg, emit space instead of '-'.
        boolean emitFloatSym = (floatSym == '$') || (floatSym == '-' && neg);
        boolean symPlaced = false;
        boolean suppress = true;

        int firstDigitPos = -1;
        if (floatSym != 0) {
            // Find the position in intPic that corresponds to firstNonZero (or the '9' if all zero)
            int targetDigitIdx = firstNonZero >= 0 ? firstNonZero : intDigits - 1;
            int seen = 0;
            boolean skippedFirstFloat = false;
            for (int i = 0; i < intPic.length(); i++) {
                char c = intPic.charAt(i);
                if (c == floatSym && !skippedFirstFloat) {
                    skippedFirstFloat = true;
                    continue;
                }
                if (c == floatSym || c == 'Z' || c == '9') {
                    if (seen == targetDigitIdx) {
                        firstDigitPos = i;
                        break;
                    }
                    seen++;
                }
            }
        }

        boolean skippedFirstFloat = false;
        for (int i = 0; i < intPic.length(); i++) {
            char c = intPic.charAt(i);
            if (floatSym != 0) {
                if (c == floatSym && !skippedFirstFloat) {
                    skippedFirstFloat = true;
                    // Symbol goes right before firstDigitPos
                    if (i + 1 == firstDigitPos || (firstDigitPos > i && intPic.charAt(i + 1) == ',' && i + 2 == firstDigitPos)) {
                        out.append(emitFloatSym ? floatSym : ' ');
                        symPlaced = true;
                    } else {
                        out.append(' ');
                    }
                    continue;
                }
                if (c == ',') {
                    if (symPlaced) {
                        out.append(',');
                    } else if (i + 1 == firstDigitPos) {
                        out.append(emitFloatSym ? floatSym : ' ');
                        symPlaced = true;
                    } else {
                        out.append(' ');
                    }
                    continue;
                }
                if (c == floatSym || c == 'Z' || c == '9') {
                    char ch = intStr.charAt(dIdx++);
                    if (i < firstDigitPos) {
                        if (!symPlaced && i + 1 == firstDigitPos) {
                            out.append(emitFloatSym ? floatSym : ' ');
                            symPlaced = true;
                        } else {
                            out.append(' ');
                        }
                    } else {
                        out.append(ch);
                        symPlaced = true;
                    }
                }
            } else {
                if (c == 'Z') {
                    char ch = intStr.charAt(dIdx++);
                    if (suppress && ch == '0') {
                        out.append(' ');
                    } else {
                        suppress = false;
                        out.append(ch);
                    }
                } else if (c == '9') {
                    suppress = false;
                    out.append(intStr.charAt(dIdx++));
                } else if (c == ',') {
                    out.append(suppress ? ' ' : ',');
                }
            }
        }

        if (dotIdx >= 0) {
            out.append('.');
            out.append(fracStr);
        }

        if ("-".equals(suffix)) {
            out.append(neg ? '-' : ' ');
        } else if ("CR".equals(suffix)) {
            out.append(neg ? "CR" : "  ");
        }
        return out.toString();
    }

    private static void writeAscii(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) s.charAt(i);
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
