import java.io.IOException;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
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
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final byte[] LOW_BRANCH = {0, 0, 0, 0};

    private static final long POW10_5 = 100_000L;
    private static final long POW10_6 = 1_000_000L;
    private static final long POW10_7 = 10_000_000L;
    private static final long POW10_9 = 1_000_000_000L;
    private static final long POW10_11 = 100_000_000_000L;
    private static final long POW10_12 = 1_000_000_000_000L;
    private static final BigInteger BI_POW10_14 = BigInteger.TEN.pow(14);
    private static final BigInteger BI_POW10_11 = BigInteger.TEN.pow(11);
    private static final BigInteger BI_POW10_9 = BigInteger.TEN.pow(9);
    private static final BigInteger BI_POW10_8 = BigInteger.TEN.pow(8);
    private static final BigInteger BI_18 = BigInteger.valueOf(18);
    private static final BigInteger BI_100 = BigInteger.valueOf(100);

    private static final char[] POS_SIGN = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_SIGN = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    // Rate table
    private int rateCnt = 0;
    private final byte[][] reType = new byte[12][2];
    private final long[] reMin = new long[12];
    private final int[] reRate = new int[12]; // scale 4

    // Files
    private byte[] parmData;
    private int parmPos = 0;
    private byte[] rateData;
    private int ratePos = 0;
    private byte[] acctData;
    private int acctPos = 0;
    private byte[] txnData;
    private int txnPos = 0;

    private final ByteBuf newOut = new ByteBuf();
    private final ByteBuf rejOut = new ByteBuf();
    private final ByteBuf rptOut = new ByteBuf();

    // Current records
    private final byte[] parmRec = new byte[PARM_LEN];
    private final byte[] rateRec = new byte[RATE_LEN];
    private final byte[] acctRec = new byte[ACCT_LEN];
    private final byte[] txnRec = new byte[TXN_LEN];

    // Switches
    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    // Parsed parm fields
    private int prmRunDate;
    private int prmMm;
    private byte prmFeeSw;

    // Working storage
    private long wsPrevNo = 0;
    private final byte[] wsPrevBranch = {0, 0, 0, 0};
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private int wsRate = 0; // scale 4; intentionally NOT reset per account
    private BigInteger wsAccum = BigInteger.ZERO; // scale 2 (cents), PIC S9(12)V99
    private long wsIntCents = 0; // PIC S9(7)V99
    private long wsTaxTenths = 0; // PIC 9(5)V9
    private long wsFeeCents = 0; // PIC 9(5)V99
    private long wsExcFeeCents = 0; // PIC 9(3)V99
    private int wsRejSeq = 0; // PIC 9(4)
    private byte wsFlag = ' ';

    // Totals
    private int brCnt = 0; // PIC 9(3)
    private long brBalCents = 0; // PIC S9(11)V99
    private long brIntCents = 0; // PIC S9(9)V99
    private int gtCnt = 0; // PIC 9(5)
    private long gtBalCents = 0; // PIC S9(11)V99
    private long gtIntCents = 0; // PIC S9(9)V99

    // Day-number result
    private int dwDayno;
    private int dwRem;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (!readRecord(parmData, parmPos, parmRec, PARM_LEN)) {
            writeOutputs(dir);
            return 12;
        }
        parmPos += PARM_LEN;

        prmRunDate = (int) parseUnsigned(parmRec, 0, 8);
        int prmYyyy = (int) parseUnsigned(parmRec, 0, 4);
        prmMm = (int) parseUnsigned(parmRec, 4, 2);
        int prmDd = (int) parseUnsigned(parmRec, 6, 2);
        prmFeeSw = parmRec[8];

        while (!rateEof) {
            loadRate();
        }

        dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = dwDayno;
        wsYearDays = (dwRem == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        dayNumber(prmYyyy, prmMm, 1);
        wsStartDay = dwDayno;

        readAcct();
        readTxn();

        while (!acctEof) {
            int rc = processAccount();
            if (rc != 0) {
                writeOutputs(dir);
                return rc;
            }
        }

        while (!txnEof) {
            rejectOrphan();
        }

        writeBranchTotal();
        writeTotal("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBalCents, gtIntCents);
        writeOutputs(dir);
        return 0;
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private void loadRate() {
        if (!readRecord(rateData, ratePos, rateRec, RATE_LEN)) {
            rateEof = true;
            return;
        }
        ratePos += RATE_LEN;
        if (rateCnt < 12) {
            reType[rateCnt][0] = rateRec[0];
            reType[rateCnt][1] = rateRec[1];
            reMin[rateCnt] = parseUnsigned(rateRec, 2, 9);
            reRate[rateCnt] = (int) parseUnsigned(rateRec, 11, 5);
            rateCnt++;
        }
    }

    private int processAccount() {
        long acNo = parseUnsigned(acctRec, 0, 8);
        if (acNo <= wsPrevNo) {
            return 16;
        }
        wsPrevNo = acNo;

        if (!bytesEqual(acctRec, 10, wsPrevBranch, 0, 4)) {
            if (!Arrays.equals(wsPrevBranch, LOW_BRANCH)) {
                writeBranchTotal();
            }
            System.arraycopy(acctRec, 10, wsPrevBranch, 0, 4);
        }

        wsAccum = BigInteger.ZERO;
        wsWdCnt = 0;
        wsIntCents = 0;
        wsTaxTenths = 0;
        wsFeeCents = 0;
        wsExcFeeCents = 0;
        wsFlag = ' ';
        wsLastDay = wsStartDay;

        while (!txnEof && parseUnsigned(txnRec, 0, 8) < acNo) {
            rejectOrphan();
        }
        while (!txnEof && parseUnsigned(txnRec, 0, 8) == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            writeSigned(acctRec, 41, 7, 0);
        }

        byte status = acctRec[40];
        if (status != 'C') {
            processInterest(status);
            processFees();
        }

        // 2000-WRITE
        newOut.write(acctRec, 0, ACCT_LEN);

        long acBalCents = parseSigned(acctRec, 20, 11);
        wsFeeCents = (wsFeeCents + wsExcFeeCents) % POW10_7;
        writeDetail(acNo, acctRec, 48, acBalCents, wsIntCents, wsTaxTenths, wsFeeCents, wsRate, wsFlag);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBalCents = truncSigned13(brBalCents + acBalCents);
        gtBalCents = truncSigned13(gtBalCents + acBalCents);
        brIntCents = truncSigned(brIntCents + wsIntCents, POW10_11);
        gtIntCents = truncSigned(gtIntCents + wsIntCents, POW10_11);

        readAcct();
        return 0;
    }

    private void rejectOrphan() {
        writeReject('E', '1');
        readTxn();
    }

    private void processTxn() {
        if (!isAllDigits(txnRec, 17, 9)) {
            writeReject('E', '2');
            readTxn();
            return;
        }
        int txDate = (int) parseUnsigned(txnRec, 8, 8);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            writeReject('E', '4');
            readTxn();
            return;
        }
        if (acctRec[40] == 'C') {
            writeReject('E', '5');
            readTxn();
            return;
        }

        int txYyyy = (int) parseUnsigned(txnRec, 8, 4);
        int txMm = (int) parseUnsigned(txnRec, 12, 2);
        int txDd = (int) parseUnsigned(txnRec, 14, 2);
        dayNumber(txYyyy, txMm, txDd);
        int wsTxnDay = dwDayno;
        int wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        long acBalCents = parseSigned(acctRec, 20, 11);
        wsAccum = wsAccum.add(BigInteger.valueOf(acBalCents).multiply(BigInteger.valueOf(wsDays)))
                .remainder(BI_POW10_14);
        wsLastDay = wsTxnDay;

        long txAmtCents = parseUnsigned(txnRec, 17, 9);
        byte txCode = txnRec[16];
        byte rej1 = ' ';
        byte rej2 = ' ';

        switch (txCode) {
            case 'D': {
                long newBal = acBalCents + txAmtCents;
                if (Math.abs(newBal) >= POW10_11) {
                    rej1 = 'E';
                    rej2 = '6';
                } else {
                    writeSigned(acctRec, 20, 11, newBal);
                }
                break;
            }
            case 'W': {
                long newBal = truncSigned(acBalCents - txAmtCents, POW10_11);
                writeSigned(acctRec, 20, 11, newBal);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            }
            case 'R': {
                long newBal = truncSigned(acBalCents + txAmtCents, POW10_11);
                writeSigned(acctRec, 20, 11, newBal);
                // PIC 9 unsigned: 0 - 1 => |-1| % 10 = 1
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            }
            case 'F': {
                long newBal = truncSigned(acBalCents - txAmtCents, POW10_11);
                writeSigned(acctRec, 20, 11, newBal);
                break;
            }
            default:
                rej1 = 'E';
                rej2 = '3';
                break;
        }

        if (rej1 != ' ') {
            writeReject(rej1, rej2);
        }
        readTxn();
    }

    private void processInterest(byte status) {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        long acBalCents = parseSigned(acctRec, 20, 11);
        wsAccum = wsAccum.add(BigInteger.valueOf(acBalCents).multiply(BigInteger.valueOf(wsDays)))
                .remainder(BI_POW10_14);

        if (status == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            // COMPUTE WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS (truncated toward zero to scale 2)
            BigInteger num = wsAccum.multiply(BI_18);
            BigInteger den = BI_100.multiply(BigInteger.valueOf(wsYearDays));
            wsIntCents = num.divide(den).remainder(BI_POW10_9).longValue();
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            // COMPUTE WS-AVG ROUNDED = WS-ACCUM / WS-DAYS (scale 2 -> scale 0, HALF_UP)
            long wsAvg = new BigDecimal(wsAccum, 2)
                    .divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP)
                    .remainder(BigDecimal.valueOf(POW10_9))
                    .longValue();

            // 4100-FIND-RATE
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i][0] == acctRec[8] && reType[i][1] == acctRec[9] && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }

            // 4200-LOYALTY
            int openYy = (int) parseUnsigned(acctRec, 14, 2);
            int openMm = (int) parseUnsigned(acctRec, 16, 2);
            int openDd = (int) parseUnsigned(acctRec, 18, 2);
            int openYyyy = (openYy < 50) ? (2000 + openYy) : (1900 + openYy);
            dayNumber(openYyyy, openMm, openDd);
            int wsAge = wsRunDay - dwDayno;
            if (acctRec[8] == 'S' && acctRec[9] == 'V' && wsAge > 1095) {
                wsRate = (wsRate + 15) % 100000;
            }

            // COMPUTE WS-DAILY = WS-RATE / WS-YEAR-DAYS (PIC 9V9(8), truncated)
            long wsDailyScaled8 = ((long) wsRate * 10_000L) / wsYearDays;

            // COMPUTE WS-INT ROUNDED = WS-ACCUM * WS-DAILY (scale 2 * scale 8 = scale 10 -> scale 2, HALF_UP)
            BigInteger prod = wsAccum.multiply(BigInteger.valueOf(wsDailyScaled8));
            wsIntCents = new BigDecimal(prod, 8)
                    .setScale(0, RoundingMode.HALF_UP)
                    .toBigInteger()
                    .remainder(BI_POW10_9)
                    .longValue();

            // COMPUTE WS-TAX = WS-INT * 0.154 (PIC 9(5)V9, truncated toward zero)
            wsTaxTenths = (Math.abs(wsIntCents) * 154L / 10_000L) % POW10_6;
            if (wsTaxTenths < 10) {
                wsTaxTenths = 0;
            }
        }

        // 4000-POST
        long newBal = truncSigned(acBalCents + wsIntCents - wsTaxTenths * 10L, POW10_11);
        writeSigned(acctRec, 20, 11, newBal);
        writeSigned(acctRec, 31, 9, truncSigned(wsIntCents, POW10_9));

        long acYtdCents = parseSigned(acctRec, 41, 7);
        long newYtd = acYtdCents + wsIntCents;
        if (Math.abs(newYtd) >= POW10_7) {
            wsFlag = '*';
        } else {
            writeSigned(acctRec, 41, 7, newYtd);
        }
    }

    private void processFees() {
        long acBalCents = parseSigned(acctRec, 20, 11);
        if (acctRec[8] == 'C' && acctRec[9] == 'K' && prmFeeSw == 'Y' && acBalCents < 100_000L) {
            wsFeeCents = 750L;
            if (acBalCents < wsFeeCents) {
                // WS-FEE is unsigned PIC 9(5)V99
                wsFeeCents = Math.abs(acBalCents) % POW10_7;
            }
            acBalCents = truncSigned(acBalCents - wsFeeCents, POW10_11);
            writeSigned(acctRec, 20, 11, acBalCents);
        }
        if (acctRec[8] == 'S' && acctRec[9] == 'V' && wsWdCnt > 6) {
            wsExcFeeCents = ((wsWdCnt - 6) * 250L) % POW10_5;
            acBalCents = truncSigned(acBalCents - wsExcFeeCents, POW10_11);
            writeSigned(acctRec, 20, 11, acBalCents);
        }
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBalCents, brIntCents);
        brCnt = 0;
        brBalCents = 0;
        brIntCents = 0;
    }

    private void writeDetail(long acNo, byte[] nameSrc, int nameOff,
                             long balCents, long intCents, long taxTenths,
                             long feeCents, int rate4, byte flag) {
        byte[] line = new byte[RPT_LEN];
        Arrays.fill(line, (byte) ' ');
        int p = 0;
        p = putUnsigned(line, p, acNo, 8);
        p++; // space
        System.arraycopy(nameSrc, nameOff, line, p, 12);
        p += 12;
        p++; // space
        p = putEdited(line, p, "Z,ZZZ,ZZ9.99-", balCents, false);
        p++; // space
        p = putEdited(line, p, "ZZ,ZZ9.99CR", intCents, false);
        p++; // space
        p = putEdited(line, p, "Z,ZZ9.9", taxTenths, true);
        p++; // space
        p = putEdited(line, p, "ZZ9.99", feeCents, true);
        p++; // space
        p = putRate(line, p, rate4);
        p++; // space
        line[p] = flag;
        rptOut.write(line, 0, RPT_LEN);
    }

    private void writeTotal(String text8, byte[] branch4, int cnt, long balCents, long intCents) {
        byte[] line = new byte[RPT_LEN];
        Arrays.fill(line, (byte) ' ');
        int p = 0;
        for (int i = 0; i < 8; i++) {
            line[p++] = (byte) text8.charAt(i);
        }
        p++; // space
        System.arraycopy(branch4, 0, line, p, 4);
        p += 4;
        p++; // space
        p = putEdited(line, p, "ZZ,ZZ9", cnt, false);
        p++; // space
        p = putFloatEdited(line, p, "$$,$$$,$$$,$$9.99-", '$', balCents, true);
        p++; // space
        p = putFloatEdited(line, p, "-,---,---,--9.99", '-', intCents, false);
        rptOut.write(line, 0, RPT_LEN);
    }

    private void writeReject(byte c1, byte c2) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        putUnsigned(rec, 0, wsRejSeq, 4);
        rec[4] = c1;
        rec[5] = c2;
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.write(rec, 0, REJ_LEN);
    }

    private void writeReject(char c1, char c2) {
        writeReject((byte) c1, (byte) c2);
    }

    private void dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        dwRem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm] + dd;
        if (dwRem == 0 && mm < 3) {
            dayno--;
        }
        dwDayno = dayno;
    }

    private void readAcct() {
        if (!readRecord(acctData, acctPos, acctRec, ACCT_LEN)) {
            acctEof = true;
            return;
        }
        acctPos += ACCT_LEN;
    }

    private void readTxn() {
        if (!readRecord(txnData, txnPos, txnRec, TXN_LEN)) {
            txnEof = true;
            return;
        }
        txnPos += TXN_LEN;
    }

    private static boolean readRecord(byte[] src, int pos, byte[] dst, int len) {
        if (pos + len > src.length) {
            return false;
        }
        System.arraycopy(src, pos, dst, 0, len);
        return true;
    }

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            byte b = buf[off + i];
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static boolean bytesEqual(byte[] a, int aOff, byte[] b, int bOff, int len) {
        for (int i = 0; i < len; i++) {
            if (a[aOff + i] != b[bOff + i]) {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsigned(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            val = val * 10 + (buf[off + i] - '0');
        }
        return val;
    }

    private static long parseSigned(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len - 1; i++) {
            val = val * 10 + (buf[off + i] - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        int digit = 0;
        boolean neg = false;
        if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else if (last == '{') {
            digit = 0;
        } else if (last >= 'A' && last <= 'I') {
            digit = last - 'A' + 1;
        } else if (last == '}') {
            digit = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            digit = last - 'J' + 1;
            neg = true;
        }
        val = val * 10 + digit;
        return neg ? -val : val;
    }

    private static void writeSigned(byte[] buf, int off, int len, long val) {
        boolean neg = val < 0;
        long abs = Math.abs(val);
        int lastDigit = (int) (abs % 10);
        abs /= 10;
        buf[off + len - 1] = (byte) (neg ? NEG_SIGN[lastDigit] : POS_SIGN[lastDigit]);
        for (int i = len - 2; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (abs % 10));
            abs /= 10;
        }
    }

    private static long truncSigned(long val, long mod) {
        return val % mod;
    }

    private static long truncSigned13(long val) {
        return BigInteger.valueOf(val).remainder(BigInteger.TEN.pow(13)).longValue();
    }

    private static int putUnsigned(byte[] buf, int off, long val, int len) {
        long v = Math.abs(val);
        for (int i = len - 1; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (v % 10));
            v /= 10;
        }
        return off + len;
    }

    private static int putRate(byte[] buf, int off, int rate4) {
        int v = Math.abs(rate4) % 100000;
        buf[off + 5] = (byte) ('0' + (v % 10)); v /= 10;
        buf[off + 4] = (byte) ('0' + (v % 10)); v /= 10;
        buf[off + 3] = (byte) ('0' + (v % 10)); v /= 10;
        buf[off + 2] = (byte) ('0' + (v % 10)); v /= 10;
        buf[off + 1] = '.';
        buf[off] = (byte) ('0' + (v % 10));
        return off + 6;
    }

    private static int putEdited(byte[] buf, int off, String pic, long val, boolean blankWhenZero) {
        boolean neg = val < 0;
        int n = pic.length();
        int digitSlots = 0;
        for (int i = 0; i < n; i++) {
            char c = pic.charAt(i);
            if (c == 'Z' || c == '9') {
                digitSlots++;
            }
        }
        long mod = 1;
        for (int i = 0; i < digitSlots; i++) {
            mod *= 10;
        }
        long abs = Math.abs(val) % mod;
        if (blankWhenZero && abs == 0) {
            for (int i = 0; i < n; i++) {
                buf[off + i] = ' ';
            }
            return off + n;
        }

        int[] digits = new int[digitSlots];
        long v = abs;
        for (int i = digitSlots - 1; i >= 0; i--) {
            digits[i] = (int) (v % 10);
            v /= 10;
        }

        int dIdx = 0;
        boolean significant = false;
        for (int i = 0; i < n; i++) {
            char c = pic.charAt(i);
            if (c == 'Z') {
                int d = digits[dIdx++];
                if (d != 0 || significant) {
                    significant = true;
                    buf[off + i] = (byte) ('0' + d);
                } else {
                    buf[off + i] = ' ';
                }
            } else if (c == '9') {
                int d = digits[dIdx++];
                significant = true;
                buf[off + i] = (byte) ('0' + d);
            } else if (c == ',') {
                buf[off + i] = significant ? (byte) ',' : (byte) ' ';
            } else if (c == '.') {
                buf[off + i] = '.';
            } else if (c == '-') {
                buf[off + i] = neg ? (byte) '-' : (byte) ' ';
            } else if (c == 'C' && i + 1 < n && pic.charAt(i + 1) == 'R') {
                buf[off + i] = neg ? (byte) 'C' : (byte) ' ';
                buf[off + i + 1] = neg ? (byte) 'R' : (byte) ' ';
                i++;
            } else {
                buf[off + i] = (byte) c;
            }
        }
        return off + n;
    }

    private static int putFloatEdited(byte[] buf, int off, String pic, char floatChar,
                                      long val, boolean trailingMinus) {
        boolean neg = val < 0;
        int n = pic.length();
        // Count floating chars and '9's before '.'
        int dotPos = pic.indexOf('.');
        int floatCount = 0;
        int intDigits = 0;
        int fracDigits = 0;
        for (int i = 0; i < dotPos; i++) {
            char c = pic.charAt(i);
            if (c == floatChar) {
                floatCount++;
            } else if (c == '9') {
                intDigits++;
            }
        }
        // In COBOL, (floatCount - 1) of the floating chars hold digits
        int totalIntDigits = (floatCount - 1) + intDigits;
        for (int i = dotPos + 1; i < n; i++) {
            if (pic.charAt(i) == '9') {
                fracDigits++;
            }
        }
        int totalDigits = totalIntDigits + fracDigits;
        long mod = 1;
        for (int i = 0; i < totalDigits; i++) {
            mod *= 10;
        }
        long abs = Math.abs(val) % mod;

        int[] digits = new int[totalDigits];
        long v = abs;
        for (int i = totalDigits - 1; i >= 0; i--) {
            digits[i] = (int) (v % 10);
            v /= 10;
        }

        // Fill fractional part and trailing sign
        int dFrac = totalIntDigits;
        buf[off + dotPos] = '.';
        for (int i = dotPos + 1; i < n; i++) {
            char c = pic.charAt(i);
            if (c == '9') {
                buf[off + i] = (byte) ('0' + digits[dFrac++]);
            } else if (c == '-') {
                buf[off + i] = (trailingMinus && neg) ? (byte) '-' : (byte) ' ';
            }
        }

        // Find first significant integer digit
        int firstSig = totalIntDigits - 1; // at least the last digit (9)
        for (int i = 0; i < totalIntDigits; i++) {
            if (digits[i] != 0) {
                firstSig = i;
                break;
            }
        }

        // Fill integer part right to left
        int dPos = totalIntDigits - 1;
        boolean placedFloat = false;
        byte signByte = (floatChar == '$') ? (byte) '$' : (neg ? (byte) '-' : (byte) ' ');
        for (int i = dotPos - 1; i >= 0; i--) {
            char c = pic.charAt(i);
            if (c == '9') {
                buf[off + i] = (byte) ('0' + digits[dPos--]);
            } else if (c == floatChar) {
                if (!placedFloat) {
                    if (dPos >= firstSig) {
                        buf[off + i] = (byte) ('0' + digits[dPos--]);
                    } else {
                        buf[off + i] = signByte;
                        placedFloat = true;
                    }
                } else {
                    buf[off + i] = ' ';
                }
            } else if (c == ',') {
                if (!placedFloat) {
                    if (dPos >= firstSig) {
                        buf[off + i] = ',';
                    } else {
                        buf[off + i] = signByte;
                        placedFloat = true;
                    }
                } else {
                    buf[off + i] = ' ';
                }
            }
        }
        return off + n;
    }

    private static final class ByteBuf {
        private byte[] data = new byte[1024];
        private int len = 0;

        void write(byte[] src, int off, int count) {
            if (len + count > data.length) {
                data = Arrays.copyOf(data, Math.max(data.length * 2, len + count));
            }
            System.arraycopy(src, off, data, len, count);
            len += count;
        }

        byte[] toByteArray() {
            return Arrays.copyOf(data, len);
        }
    }
}
