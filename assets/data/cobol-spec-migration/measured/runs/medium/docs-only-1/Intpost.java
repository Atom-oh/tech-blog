import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.MathContext;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final byte[] LOW_VALUES = {0, 0, 0, 0};
    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal LOW_BAL_LIMIT = new BigDecimal("1000.00");
    private static final BigDecimal BASE_CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_WD_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ONE_POINT_ZERO = new BigDecimal("1.0");
    private static final BigDecimal ZERO_2 = new BigDecimal("0.00");
    private static final BigDecimal ZERO_1 = new BigDecimal("0.0");
    private static final BigDecimal ZERO_4 = new BigDecimal("0.0000");

    private static final BigInteger LIMIT_1 = BigInteger.TEN.pow(1);
    private static final BigInteger LIMIT_3 = BigInteger.TEN.pow(3);
    private static final BigInteger LIMIT_4 = BigInteger.TEN.pow(4);
    private static final BigInteger LIMIT_5 = BigInteger.TEN.pow(5);
    private static final BigInteger LIMIT_6 = BigInteger.TEN.pow(6);
    private static final BigInteger LIMIT_7 = BigInteger.TEN.pow(7);
    private static final BigInteger LIMIT_9 = BigInteger.TEN.pow(9);
    private static final BigInteger LIMIT_11 = BigInteger.TEN.pow(11);
    private static final BigInteger LIMIT_13 = BigInteger.TEN.pow(13);
    private static final BigInteger LIMIT_14 = BigInteger.TEN.pow(14);

    static final class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    static final class Account {
        byte[] raw = new byte[80];
        long no;
        String type;
        byte[] branch = new byte[4];
        int openYy;
        int openMm;
        int openDd;
        BigDecimal bal;     // S9(9)V99
        BigDecimal lastInt; // S9(7)V99
        byte status;
        BigDecimal ytdInt;  // S9(5)V99
        byte[] name = new byte[20];
    }

    static final class Txn {
        byte[] raw = new byte[40];
        long no;
        int date;
        byte code;
        byte[] amtBytes = new byte[9];
        BigDecimal amt;     // 9(7)V99
    }

    // Files
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    // Rate table
    private final RateEntry[] rateTable = new RateEntry[12];
    private int rateCnt = 0;

    // Run parameters
    private int runDate;
    private int runY;
    private int runM;
    private int runD;
    private byte feeSw;
    private int runDay;
    private int yearDays;
    private int startDate;
    private int startDay;

    // Program-level working storage (initialized once)
    private long prevNo = 0;
    private byte[] prevBranch = {0, 0, 0, 0};
    private BigDecimal wsRate = ZERO_4; // NOT reset per account!
    private int rejSeq = 0;
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Account-level working storage (reset per account)
    private BigDecimal wsAccum;
    private int wsWdCnt;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private byte wsFlag;
    private int wsLastDay;

    // Current records & EOF
    private Account curAcct;
    private boolean acctEof = false;
    private Txn curTxn;
    private boolean txnEof = false;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        openFiles(dir);
        try {
            if (!init()) {
                return 12;
            }
            while (!acctEof) {
                if (curAcct.no <= prevNo) {
                    return 16;
                }
                prevNo = curAcct.no;

                if (!Arrays.equals(curAcct.branch, prevBranch)) {
                    if (!Arrays.equals(prevBranch, LOW_VALUES)) {
                        writeBranchTotal();
                    }
                    prevBranch = Arrays.copyOf(curAcct.branch, 4);
                }

                // Reset per-account working storage (keep wsRate!)
                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = ZERO_1;
                wsFee = ZERO_2;
                wsExcFee = ZERO_2;
                wsFlag = ' ';
                wsLastDay = startDay;

                // Orphan transactions before this account
                while (!txnEof && curTxn.no < curAcct.no) {
                    reject("E1");
                    readNextTxn();
                }

                // Transactions matching this account
                while (!txnEof && curTxn.no == curAcct.no) {
                    processTxn();
                    readNextTxn();
                }

                // January YTD reset (applies to C and H as well)
                if (runM == 1) {
                    curAcct.ytdInt = ZERO_2;
                }

                if (curAcct.status != 'C') {
                    calcInterest();
                    calcFees();
                }

                writeAccountAndDetail();
                readNextAcct();
            }

            // Remaining orphan transactions
            while (!txnEof) {
                reject("E1");
                readNextTxn();
            }

            // Final branch total (always emitted, even if prevBranch is LOW-VALUES)
            writeBranchTotal();
            writeGrandTotal();
            return 0;
        } finally {
            closeAll();
        }
    }

    private void openFiles(Path dir) throws IOException {
        parmIn = new BufferedInputStream(new FileInputStream(dir.resolve("PARMIN").toFile()));
        rateIn = new BufferedInputStream(new FileInputStream(dir.resolve("RATEIN").toFile()));
        acctIn = new BufferedInputStream(new FileInputStream(dir.resolve("ACCTIN").toFile()));
        txnIn = new BufferedInputStream(new FileInputStream(dir.resolve("TXNIN").toFile()));
        acctOut = new BufferedOutputStream(new FileOutputStream(dir.resolve("ACCTOUT").toFile()));
        rejOut = new BufferedOutputStream(new FileOutputStream(dir.resolve("REJOUT").toFile()));
        rptOut = new BufferedOutputStream(new FileOutputStream(dir.resolve("RPTOUT").toFile()));
    }

    private void closeAll() {
        closeQuiet(parmIn);
        closeQuiet(rateIn);
        closeQuiet(acctIn);
        closeQuiet(txnIn);
        closeQuiet(acctOut);
        closeQuiet(rejOut);
        closeQuiet(rptOut);
    }

    private void closeQuiet(java.io.Closeable c) {
        if (c != null) {
            try {
                c.close();
            } catch (IOException ignored) {
            }
        }
    }

    private byte[] readRecord(InputStream in, int len) throws IOException {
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

    private boolean init() throws IOException {
        byte[] parm = readRecord(parmIn, 20);
        if (parm == null) {
            return false;
        }
        runDate = (int) parseUnsignedLong(parm, 0, 8);
        runY = runDate / 10000;
        runM = (runDate / 100) % 100;
        runD = runDate % 100;
        feeSw = parm[8];

        byte[] rbuf;
        while ((rbuf = readRecord(rateIn, 20)) != null) {
            if (rateCnt < 12) {
                RateEntry e = new RateEntry();
                e.type = new String(rbuf, 0, 2, StandardCharsets.ISO_8859_1);
                e.min = parseUnsignedLong(rbuf, 2, 9);
                long rScaled = parseUnsignedLong(rbuf, 11, 5);
                e.rate = BigDecimal.valueOf(rScaled, 4);
                rateTable[rateCnt++] = e;
            }
        }

        runDay = dayNumber(runY, runM, runD);
        yearDays = (runY % 4 == 0) ? 366 : 365;
        startDate = runY * 10000 + runM * 100 + 1;
        startDay = dayNumber(runY, runM, 1);

        readNextAcct();
        readNextTxn();
        return true;
    }

    private void readNextAcct() throws IOException {
        byte[] buf = readRecord(acctIn, 80);
        if (buf == null) {
            acctEof = true;
            curAcct = null;
            return;
        }
        Account a = new Account();
        a.raw = buf;
        a.no = parseUnsignedLong(buf, 0, 8);
        a.type = new String(buf, 8, 2, StandardCharsets.ISO_8859_1);
        System.arraycopy(buf, 10, a.branch, 0, 4);
        a.openYy = (int) parseUnsignedLong(buf, 14, 2);
        a.openMm = (int) parseUnsignedLong(buf, 16, 2);
        a.openDd = (int) parseUnsignedLong(buf, 18, 2);
        a.bal = parseSigned(buf, 20, 11, 2);
        a.lastInt = parseSigned(buf, 31, 9, 2);
        a.status = buf[40];
        a.ytdInt = parseSigned(buf, 41, 7, 2);
        System.arraycopy(buf, 48, a.name, 0, 20);
        curAcct = a;
    }

    private void readNextTxn() throws IOException {
        byte[] buf = readRecord(txnIn, 40);
        if (buf == null) {
            txnEof = true;
            curTxn = null;
            return;
        }
        Txn t = new Txn();
        t.raw = buf;
        t.no = parseUnsignedLong(buf, 0, 8);
        t.date = (int) parseUnsignedLong(buf, 8, 8);
        t.code = buf[16];
        System.arraycopy(buf, 17, t.amtBytes, 0, 9);
        if (allDigits(t.amtBytes)) {
            t.amt = BigDecimal.valueOf(parseUnsignedLong(t.amtBytes, 0, 9), 2);
        }
        curTxn = t;
    }

    private void processTxn() throws IOException {
        if (!allDigits(curTxn.amtBytes)) {
            reject("E2");
            return;
        }
        if (curTxn.date < startDate || curTxn.date > runDate) {
            reject("E4");
            return;
        }
        if (curAcct.status == 'C') {
            reject("E5");
            return;
        }

        int ty = curTxn.date / 10000;
        int tm = (curTxn.date / 100) % 100;
        int td = curTxn.date % 100;
        int txnDay = dayNumber(ty, tm, td);
        int wsDays = (int) fitUnsignedInt(txnDay - wsLastDay, 1000);
        wsAccum = fitSigned(wsAccum.add(curAcct.bal.multiply(BigDecimal.valueOf(wsDays))), LIMIT_14, 2);
        wsLastDay = txnDay;

        String rejCode = "";
        switch (curTxn.code) {
            case 'D' -> {
                BigDecimal newBal = curAcct.bal.add(curTxn.amt);
                if (newBal.unscaledValue().abs().compareTo(LIMIT_11) >= 0) {
                    rejCode = "E6";
                } else {
                    curAcct.bal = newBal;
                }
            }
            case 'W' -> {
                curAcct.bal = fitSigned(curAcct.bal.subtract(curTxn.amt), LIMIT_11, 2);
                wsWdCnt = (int) fitUnsignedInt(wsWdCnt + 1, 10);
            }
            case 'R' -> {
                curAcct.bal = fitSigned(curAcct.bal.add(curTxn.amt), LIMIT_11, 2);
                wsWdCnt = (int) fitUnsignedInt(wsWdCnt - 1, 10);
            }
            case 'F' -> {
                curAcct.bal = fitSigned(curAcct.bal.subtract(curTxn.amt), LIMIT_11, 2);
            }
            default -> rejCode = "E3";
        }
        if (!rejCode.isEmpty()) {
            reject(rejCode);
        }
    }

    private void calcInterest() {
        int wsDays = (int) fitUnsignedInt(runDay - wsLastDay + 1, 1000);
        wsAccum = fitSigned(wsAccum.add(curAcct.bal.multiply(BigDecimal.valueOf(wsDays))), LIMIT_14, 2);
        if (curAcct.status == 'H') {
            return;
        }

        if (wsAccum.signum() < 0) {
            BigDecimal num = wsAccum.multiply(RATE_OVERDRAFT);
            wsInt = fitSigned(num.divide(BigDecimal.valueOf(yearDays), 2, RoundingMode.DOWN), LIMIT_9, 2);
        } else {
            wsDays = (int) fitUnsignedInt(runDay - startDay + 1, 1000);
            BigDecimal wsAvg = fitSigned(
                    wsAccum.divide(BigDecimal.valueOf(wsDays), MathContext.DECIMAL128)
                            .setScale(0, RoundingMode.HALF_UP),
                    LIMIT_9, 0);
            long avgLong = wsAvg.longValueExact();
            for (int i = 0; i < rateCnt; i++) {
                RateEntry e = rateTable[i];
                if (e.type.equals(curAcct.type) && avgLong >= e.min) {
                    wsRate = e.rate;
                }
            }
            int openY = (curAcct.openYy < 50) ? (2000 + curAcct.openYy) : (1900 + curAcct.openYy);
            int openDay = dayNumber(openY, curAcct.openMm, curAcct.openDd);
            int wsAge = runDay - openDay;
            if ("SV".equals(curAcct.type) && wsAge > 1095) {
                wsRate = fitUnsigned(wsRate.add(RATE_BONUS), LIMIT_5, 4);
            }
            BigDecimal wsDaily = fitUnsigned(
                    wsRate.divide(BigDecimal.valueOf(yearDays), 8, RoundingMode.DOWN),
                    LIMIT_9, 8);
            wsInt = fitSigned(
                    wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                    LIMIT_9, 2);
            wsTax = fitUnsigned(
                    wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN),
                    LIMIT_6, 1);
            if (wsTax.compareTo(ONE_POINT_ZERO) < 0) {
                wsTax = ZERO_1;
            }
        }

        // 4000-POST
        curAcct.bal = fitSigned(curAcct.bal.add(wsInt).subtract(wsTax), LIMIT_11, 2);
        curAcct.lastInt = fitSigned(wsInt, LIMIT_9, 2);
        BigDecimal newYtd = curAcct.ytdInt.add(wsInt);
        if (newYtd.unscaledValue().abs().compareTo(LIMIT_7) >= 0) {
            wsFlag = '*';
        } else {
            curAcct.ytdInt = newYtd;
        }
    }

    private void calcFees() {
        if ("CK".equals(curAcct.type) && feeSw == 'Y' && curAcct.bal.compareTo(LOW_BAL_LIMIT) < 0) {
            wsFee = BASE_CK_FEE;
            if (curAcct.bal.compareTo(wsFee) < 0) {
                wsFee = fitUnsigned(curAcct.bal, LIMIT_7, 2);
            }
            curAcct.bal = fitSigned(curAcct.bal.subtract(wsFee), LIMIT_11, 2);
        }
        if ("SV".equals(curAcct.type) && wsWdCnt > 6) {
            wsExcFee = fitUnsigned(BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_WD_FEE_UNIT), LIMIT_5, 2);
            curAcct.bal = fitSigned(curAcct.bal.subtract(wsExcFee), LIMIT_11, 2);
        }
    }

    private void reject(String code) throws IOException {
        rejSeq = (int) fitUnsignedInt(rejSeq + 1, 10000);
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        writeUnsignedAscii(rec, 0, 4, rejSeq);
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(curTxn.raw, 0, rec, 6, 40);
        rejOut.write(rec);
    }

    private void writeAccountAndDetail() throws IOException {
        // Update ACCTOUT record (preserving FILLER 68..79 and all other untouched bytes)
        byte[] outRec = Arrays.copyOf(curAcct.raw, 80);
        writeSignedOverpunch(outRec, 20, 11, curAcct.bal);
        writeSignedOverpunch(outRec, 31, 9, curAcct.lastInt);
        writeSignedOverpunch(outRec, 41, 7, curAcct.ytdInt);
        acctOut.write(outRec);

        // Combine fees before writing detail
        wsFee = fitUnsigned(wsFee.add(wsExcFee), LIMIT_7, 2);

        // RPT-DETAIL (90 bytes; 91st space truncated)
        byte[] rpt = new byte[90];
        Arrays.fill(rpt, (byte) ' ');
        writeUnsignedAscii(rpt, 0, 8, curAcct.no);
        System.arraycopy(curAcct.name, 0, rpt, 9, 12);
        writeBytes(rpt, 22, formatCobolEdited(curAcct.bal, "Z,ZZZ,ZZ9.99-", 7, 2, false));
        writeBytes(rpt, 36, formatCobolEdited(wsInt, "ZZ,ZZ9.99CR", 5, 2, false));
        writeBytes(rpt, 48, formatCobolEdited(wsTax, "Z,ZZ9.9", 4, 1, true));
        writeBytes(rpt, 56, formatCobolEdited(wsFee, "ZZ9.99", 3, 2, true));
        writeBytes(rpt, 63, formatRate(wsRate));
        rpt[70] = wsFlag;
        rptOut.write(rpt);

        // Accumulate totals
        brCnt = (int) fitUnsignedInt(brCnt + 1, 1000);
        gtCnt = (int) fitUnsignedInt(gtCnt + 1, 100000);
        brBal = fitSigned(brBal.add(curAcct.bal), LIMIT_13, 2);
        gtBal = fitSigned(gtBal.add(curAcct.bal), LIMIT_13, 2);
        brInt = fitSigned(brInt.add(wsInt), LIMIT_11, 2);
        gtInt = fitSigned(gtInt.add(wsInt), LIMIT_11, 2);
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

    private void writeTotalLine(String label, byte[] branch, int cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        byte[] rpt = new byte[90];
        Arrays.fill(rpt, (byte) ' ');
        writeBytes(rpt, 0, label);
        System.arraycopy(branch, 0, rpt, 9, 4);
        writeBytes(rpt, 14, formatCount(cnt));
        writeBytes(rpt, 21, formatFloating(bal, "$$,$$$,$$$,$$9.99-", 10, 2, '$'));
        writeBytes(rpt, 40, formatFloating(intl, "-,---,---,--9.99", 9, 2, '-'));
        rptOut.write(rpt);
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

    private static boolean allDigits(byte[] bs) {
        for (byte b : bs) {
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long v = 0;
        for (int i = 0; i < len; i++) {
            v = v * 10 + (buf[off + i] - '0');
        }
        return v;
    }

    private static BigDecimal parseSigned(byte[] buf, int off, int len, int scale) {
        long v = 0;
        for (int i = 0; i < len - 1; i++) {
            v = v * 10 + (buf[off + i] - '0');
        }
        byte last = buf[off + len - 1];
        int digit;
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
        } else {
            throw new IllegalArgumentException("Invalid overpunch byte: " + (last & 0xFF));
        }
        v = v * 10 + digit;
        if (neg) {
            v = -v;
        }
        return BigDecimal.valueOf(v, scale);
    }

    private static void writeUnsignedAscii(byte[] buf, int off, int len, long value) {
        long v = Math.abs(value);
        for (int i = len - 1; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (v % 10));
            v /= 10;
        }
    }

    private static void writeSignedOverpunch(byte[] buf, int off, int len, BigDecimal value) {
        BigInteger unscaled = value.unscaledValue();
        boolean neg = unscaled.signum() < 0;
        BigInteger abs = unscaled.abs();
        int lastDigit = abs.mod(BigInteger.TEN).intValue();
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH.charAt(lastDigit) : POS_OVERPUNCH.charAt(lastDigit));
        abs = abs.divide(BigInteger.TEN);
        for (int i = len - 2; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + abs.mod(BigInteger.TEN).intValue());
            abs = abs.divide(BigInteger.TEN);
        }
    }

    private static long fitUnsignedInt(long v, long limit) {
        return Math.abs(v) % limit;
    }

    private static BigDecimal fitUnsigned(BigDecimal v, BigInteger limit, int scale) {
        BigDecimal scaled = v.setScale(scale, RoundingMode.DOWN);
        BigInteger abs = scaled.unscaledValue().abs().mod(limit);
        return new BigDecimal(abs, scale);
    }

    private static BigDecimal fitSigned(BigDecimal v, BigInteger limit, int scale) {
        BigDecimal scaled = v.setScale(scale, RoundingMode.DOWN);
        BigInteger u = scaled.unscaledValue();
        boolean neg = u.signum() < 0;
        BigInteger abs = u.abs().mod(limit);
        if (neg && abs.signum() != 0) {
            abs = abs.negate();
        }
        return new BigDecimal(abs, scale);
    }

    private static void writeBytes(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) s.charAt(i);
        }
    }

    private static String formatRate(BigDecimal rate) {
        BigInteger abs = rate.setScale(4, RoundingMode.DOWN).unscaledValue().abs().mod(LIMIT_5);
        String digits = String.format("%05d", abs);
        return digits.charAt(0) + "." + digits.substring(1);
    }

    private static String formatCount(int cnt) {
        String digits = String.format("%05d", Math.abs(cnt) % 100000);
        char[] out = new char[6];
        String pic = "ZZ,ZZ9";
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pic.length(); i++) {
            char p = pic.charAt(i);
            if (p == ',') {
                out[i] = started ? ',' : ' ';
            } else if (p == 'Z') {
                char d = digits.charAt(di++);
                if (started || d != '0') {
                    started = true;
                    out[i] = d;
                } else {
                    out[i] = ' ';
                }
            } else { // '9'
                started = true;
                out[i] = digits.charAt(di++);
            }
        }
        return new String(out);
    }

    private static String formatCobolEdited(BigDecimal value, String pic, int intDigits, int scale, boolean blankWhenZero) {
        boolean neg = value.signum() < 0;
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger truncAbs = scaled.unscaledValue().abs().mod(limit);

        if (blankWhenZero && truncAbs.signum() == 0) {
            return " ".repeat(pic.length());
        }

        String digits = truncAbs.toString();
        if (digits.length() < intDigits + scale) {
            digits = "0".repeat(intDigits + scale - digits.length()) + digits;
        }

        StringBuilder sb = new StringBuilder(pic.length());
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pic.length(); i++) {
            char p = pic.charAt(i);
            switch (p) {
                case 'Z' -> {
                    char d = digits.charAt(di++);
                    if (started || d != '0') {
                        started = true;
                        sb.append(d);
                    } else {
                        sb.append(' ');
                    }
                }
                case '9' -> {
                    started = true;
                    sb.append(digits.charAt(di++));
                }
                case ',' -> sb.append(started ? ',' : ' ');
                case '.' -> {
                    started = true;
                    sb.append('.');
                }
                case '-' -> sb.append(neg ? '-' : ' ');
                case 'C' -> {
                    sb.append(neg ? "CR" : "  ");
                    i++; // skip 'R'
                }
                default -> sb.append(p);
            }
        }
        return sb.toString();
    }

    /**
     * COBOL floating insertion editing for:
     *   - "$$,$$$,$$$,$$9.99-" (floatChar = '$', 10 digit positions + 1 reserved leading '$')
     *   - "-,---,---,--9.99"   (floatChar = '-', 9 digit positions + 1 reserved leading '-')
     */
    private static String formatFloating(BigDecimal value, String pic, int intDigits, int scale, char floatChar) {
        boolean neg = value.signum() < 0;
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger truncAbs = scaled.unscaledValue().abs().mod(limit);

        String digits = truncAbs.toString();
        if (digits.length() < intDigits + scale) {
            digits = "0".repeat(intDigits + scale - digits.length()) + digits;
        }

        char[] out = new char[pic.length()];
        int di = 0;
        boolean started = false;
        boolean seenFirstFloat = false;
        boolean showFloat = (floatChar == '$') || neg;

        for (int i = 0; i < pic.length(); i++) {
            char p = pic.charAt(i);
            if (p == floatChar) {
                if (!seenFirstFloat) {
                    // Leftmost insertion character is reserved for the symbol, never a digit.
                    seenFirstFloat = true;
                    out[i] = ' ';
                    continue;
                }
                char d = digits.charAt(di++);
                if (!started) {
                    if (d != '0') {
                        started = true;
                        out[i] = d;
                        if (showFloat) {
                            out[i - 1] = floatChar;
                        }
                    } else {
                        out[i] = ' ';
                    }
                } else {
                    out[i] = d;
                }
            } else if (p == ',') {
                out[i] = started ? ',' : ' ';
            } else if (p == '9') {
                if (!started) {
                    started = true;
                    if (showFloat) {
                        out[i - 1] = floatChar;
                    }
                }
                out[i] = digits.charAt(di++);
            } else if (p == '.') {
                started = true;
                out[i] = '.';
            } else if (p == '-') {
                out[i] = neg ? '-' : ' ';
            } else {
                out[i] = p;
            }
        }
        return new String(out);
    }
}
