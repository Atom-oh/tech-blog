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

    private static final String POS_SIGNS = "{ABCDEFGHI";
    private static final String NEG_SIGNS = "}JKLMNOPQR";

    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final long MAX_AC_BAL = 999_999_999_99L;     // S9(9)V99
    private static final long MAX_AC_LAST_INT = 9_999_999_99L;  // S9(7)V99
    private static final long MAX_AC_YTD_INT = 99_999_99L;      // S9(5)V99
    private static final long MAX_WS_ACCUM = 999_999_999_999_99L; // S9(12)V99
    private static final long MAX_WS_AVG = 999_999_999L;        // S9(9)
    private static final long MAX_WS_INT = 9_999_999_99L;       // S9(7)V99
    private static final long MAX_WS_TAX = 999_999L;            // 9(5)V9
    private static final long MAX_WS_FEE = 9_999_999L;          // 9(5)V99
    private static final long MAX_WS_EXC_FEE = 99_999L;         // 9(3)V99
    private static final long MAX_WS_RATE = 99_999L;            // 9V9(4)
    private static final long MAX_WS_DAILY = 999_999_999L;      // 9V9(8)
    private static final long MAX_BR_BAL = 99_999_999_999_99L;  // S9(11)V99
    private static final long MAX_BR_INT = 999_999_999_99L;     // S9(9)V99

    private static final long TEN_11 = 100_000_000_000L;
    private static final long TEN_9 = 1_000_000_000L;
    private static final long TEN_7 = 10_000_000L;
    private static final long TEN_6 = 1_000_000L;
    private static final long TEN_5 = 100_000L;
    private static final long TEN_14 = 100_000_000_000_000L;
    private static final long TEN_13 = 10_000_000_000_000L;

    private static final class RateEntry {
        final String type;
        final long min;
        final long rate; // scaled 1e4

        RateEntry(String type, long min, long rate) {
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

    private final byte[] parmRec = new byte[PARM_LEN];
    private final byte[] rateRec = new byte[RATE_LEN];
    private final byte[] acctRec = new byte[ACCT_LEN];
    private final byte[] txnRec = new byte[TXN_LEN];

    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private int prmRunDate;
    private char prmFeeSw;

    private final RateEntry[] rateTable = new RateEntry[12];
    private int rateCnt = 0;

    private long wsPrevNo = 0;
    private final byte[] wsPrevBranch = new byte[4]; // LOW-VALUES (0x00)
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;
    private int wsLastDay;

    private long wsAccum;      // S9(12)V99 (cents)
    private int wsWdCnt;       // 9
    private long wsRate = 0;   // 9V9(4) — intentionally NOT reset per account
    private long wsInt;        // S9(7)V99 (cents)
    private long wsTax;        // 9(5)V9 (tenths)
    private long wsFee;        // 9(5)V99 (cents)
    private long wsExcFee;     // 9(3)V99 (cents)
    private int wsRejSeq = 0;  // 9(4)
    private byte wsFlag = ' ';

    // Current account fields
    private long acNo;
    private String acType;
    private byte[] acBranch = new byte[4];
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;        // S9(9)V99 (cents)
    private long acLastInt;    // S9(7)V99 (cents)
    private byte acStatus;
    private long acYtdInt;     // S9(5)V99 (cents)

    // Current transaction fields
    private long txNo;
    private int txDate;
    private byte txCode;

    // Totals
    private int brCnt = 0;     // 9(3)
    private long brBal = 0;    // S9(11)V99 (cents)
    private long brInt = 0;    // S9(9)V99 (cents)
    private int gtCnt = 0;     // 9(5)
    private long gtBal = 0;    // S9(11)V99 (cents)
    private long gtInt = 0;    // S9(9)V99 (cents)

    private int returnCode = 0;

    public Intpost(Path dir) {
        this.dir = dir;
    }

    public static void main(String[] args) {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost app = new Intpost(Path.of(args[0]));
        int rc = app.run();
        System.exit(rc);
    }

    private int run() {
        try {
            openFiles();
            if (!readExact(parmIn, parmRec)) {
                returnCode = 12;
                return returnCode;
            }
            parseParm();
            loadRates();

            wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            readAcct();
            readTxn();

            while (!acctEof) {
                if (acNo <= wsPrevNo) {
                    returnCode = 16;
                    return returnCode;
                }
                processAccount();
            }

            while (!txnEof) {
                processOrphan();
            }

            writeBranchTotal();
            writeTotalLine("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
            return returnCode;
        } catch (IOException e) {
            throw new RuntimeException(e);
        } finally {
            closeFiles();
        }
    }

    private void openFiles() throws IOException {
        parmIn = Files.newInputStream(dir.resolve("PARMIN"));
        rateIn = Files.newInputStream(dir.resolve("RATEIN"));
        acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
        txnIn = Files.newInputStream(dir.resolve("TXNIN"));
        acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
        rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
        rptOut = Files.newOutputStream(dir.resolve("RPTOUT"));
    }

    private void closeFiles() {
        closeQuietly(parmIn);
        closeQuietly(rateIn);
        closeQuietly(acctIn);
        closeQuietly(txnIn);
        closeQuietly(acctOut);
        closeQuietly(rejOut);
        closeQuietly(rptOut);
    }

    private static void closeQuietly(AutoCloseable c) {
        if (c != null) {
            try {
                c.close();
            } catch (Exception ignored) {
            }
        }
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

    private void parseParm() {
        prmRunDate = (int) parseUnsigned(parmRec, 0, 8);
        prmYyyy = (int) parseUnsigned(parmRec, 0, 4);
        prmMm = (int) parseUnsigned(parmRec, 4, 2);
        prmDd = (int) parseUnsigned(parmRec, 6, 2);
        prmFeeSw = (char) (parmRec[8] & 0xFF);
    }

    private void loadRates() throws IOException {
        while (!rateEof) {
            if (!readExact(rateIn, rateRec)) {
                rateEof = true;
            } else if (rateCnt < 12) {
                String type = new String(rateRec, 0, 2, StandardCharsets.ISO_8859_1);
                long min = parseUnsigned(rateRec, 2, 9);
                long rate = parseUnsigned(rateRec, 11, 5);
                rateTable[rateCnt++] = new RateEntry(type, min, rate);
            }
        }
    }

    private void readAcct() throws IOException {
        if (!readExact(acctIn, acctRec)) {
            acctEof = true;
            return;
        }
        acNo = parseUnsigned(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        System.arraycopy(acctRec, 10, acBranch, 0, 4);
        acOpenYy = (int) parseUnsigned(acctRec, 14, 2);
        acOpenMm = (int) parseUnsigned(acctRec, 16, 2);
        acOpenDd = (int) parseUnsigned(acctRec, 18, 2);
        acBal = decodeSigned(acctRec, 20, 11);
        acLastInt = decodeSigned(acctRec, 31, 9);
        acStatus = acctRec[40];
        acYtdInt = decodeSigned(acctRec, 41, 7);
    }

    private void readTxn() throws IOException {
        if (!readExact(txnIn, txnRec)) {
            txnEof = true;
            return;
        }
        txNo = parseUnsigned(txnRec, 0, 8);
        txDate = (int) parseUnsigned(txnRec, 8, 8);
        txCode = txnRec[16];
    }

    private void processAccount() throws IOException {
        wsPrevNo = acNo;
        if (!Arrays.equals(acBranch, wsPrevBranch)) {
            if (!isLowValues(wsPrevBranch)) {
                writeBranchTotal();
            }
            System.arraycopy(acBranch, 0, wsPrevBranch, 0, 4);
        }

        wsAccum = 0;
        wsWdCnt = 0;
        wsInt = 0;
        wsTax = 0;
        wsFee = 0;
        wsExcFee = 0;
        wsFlag = ' ';
        wsLastDay = wsStartDay;
        // wsRate intentionally NOT reset

        while (!txnEof && txNo < acNo) {
            processOrphan();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = 0;
        }

        if (acStatus != 'C') {
            processInterest();
            processFees();
        }

        // Write updated ACCTOUT preserving all other bytes
        encodeSigned(acBal, acctRec, 20, 11);
        encodeSigned(acLastInt, acctRec, 31, 9);
        encodeSigned(acYtdInt, acctRec, 41, 7);
        acctOut.write(acctRec);

        // Add WS-EXC-FEE to WS-FEE (PIC 9(5)V99) before report
        wsFee = truncUnsigned(wsFee + wsExcFee, TEN_7);
        writeDetailLine();

        brCnt = (int) truncUnsigned(brCnt + 1L, 1_000L);
        gtCnt = (int) truncUnsigned(gtCnt + 1L, 100_000L);
        brBal = truncSigned(brBal + acBal, TEN_13);
        gtBal = truncSigned(gtBal + acBal, TEN_13);
        brInt = truncSigned(brInt + wsInt, TEN_11);
        gtInt = truncSigned(gtInt + wsInt, TEN_11);

        readAcct();
    }

    private void processOrphan() throws IOException {
        writeReject("E1");
        readTxn();
    }

    private void processTxn() throws IOException {
        String rejCode = null;
        if (!isAllDigits(txnRec, 17, 9)) {
            rejCode = "E2";
        } else if (txDate < wsStartDate || txDate > prmRunDate) {
            rejCode = "E4";
        } else if (acStatus == 'C') {
            rejCode = "E5";
        } else {
            long txAmt = parseUnsigned(txnRec, 17, 9);
            int ty = (int) parseUnsigned(txnRec, 8, 4);
            int tm = (int) parseUnsigned(txnRec, 12, 2);
            int td = (int) parseUnsigned(txnRec, 14, 2);
            int txnDay = dayNumber(ty, tm, td);
            int wsDays = (int) truncUnsigned(txnDay - wsLastDay, 1_000L);
            wsAccum = truncSignedBig(
                BigDecimal.valueOf(wsAccum)
                    .add(BigDecimal.valueOf(acBal).multiply(BigDecimal.valueOf(wsDays))),
                TEN_14
            );
            wsLastDay = txnDay;

            switch (txCode) {
                case 'D' -> {
                    long sum = acBal + txAmt;
                    if (Math.abs(sum) > MAX_AC_BAL) {
                        rejCode = "E6";
                    } else {
                        acBal = sum;
                    }
                }
                case 'W' -> {
                    acBal = truncSigned(acBal - txAmt, TEN_11);
                    wsWdCnt = (int) truncUnsigned(wsWdCnt + 1L, 10L);
                }
                case 'R' -> {
                    acBal = truncSigned(acBal + txAmt, TEN_11);
                    wsWdCnt = (int) truncUnsigned(wsWdCnt - 1L, 10L);
                }
                case 'F' -> {
                    acBal = truncSigned(acBal - txAmt, TEN_11);
                }
                default -> rejCode = "E3";
            }
        }

        if (rejCode != null) {
            writeReject(rejCode);
        }
        readTxn();
    }

    private void processInterest() {
        int wsDays = (int) truncUnsigned(wsRunDay - wsLastDay + 1L, 1_000L);
        wsAccum = truncSignedBig(
            BigDecimal.valueOf(wsAccum)
                .add(BigDecimal.valueOf(acBal).multiply(BigDecimal.valueOf(wsDays))),
            TEN_14
        );

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum < 0) {
            // COMPUTE WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS (truncated toward zero)
            BigDecimal val = BigDecimal.valueOf(wsAccum)
                .multiply(BigDecimal.valueOf(18))
                .divide(BigDecimal.valueOf(wsYearDays * 100L), 0, RoundingMode.DOWN);
            wsInt = truncSignedBig(val, TEN_9);
        } else {
            wsDays = (int) truncUnsigned(wsRunDay - wsStartDay + 1L, 1_000L);
            // WS-AVG ROUNDED = WS-ACCUM / WS-DAYS (in whole units, WS-ACCUM is cents)
            BigDecimal avgBd = BigDecimal.valueOf(wsAccum)
                .divide(BigDecimal.valueOf(wsDays * 100L), 0, RoundingMode.HALF_UP);
            long wsAvg = truncSignedBig(avgBd, TEN_9);

            findRate(wsAvg);
            applyLoyalty();

            // WS-DAILY = WS-RATE / WS-YEAR-DAYS (PIC 9V9(8), truncated toward zero)
            long wsDaily = BigDecimal.valueOf(wsRate)
                .multiply(BigDecimal.valueOf(10_000L))
                .divide(BigDecimal.valueOf(wsYearDays), 0, RoundingMode.DOWN)
                .longValue();
            wsDaily = truncUnsigned(wsDaily, TEN_9);

            // WS-INT ROUNDED = WS-ACCUM * WS-DAILY (cents * e8 / e8 = cents)
            BigDecimal intBd = BigDecimal.valueOf(wsAccum)
                .multiply(BigDecimal.valueOf(wsDaily))
                .divide(BigDecimal.valueOf(100_000_000L), 0, RoundingMode.HALF_UP);
            wsInt = truncSignedBig(intBd, TEN_9);

            // WS-TAX = WS-INT * 0.154 (PIC 9(5)V9, truncated toward zero)
            // intCents * 0.154 -> tenths: intCents * 154 / 10000
            BigDecimal taxBd = BigDecimal.valueOf(wsInt)
                .multiply(BigDecimal.valueOf(154))
                .divide(BigDecimal.valueOf(10_000L), 0, RoundingMode.DOWN);
            wsTax = truncUnsignedBig(taxBd, TEN_6);
            if (wsTax < 10) {
                wsTax = 0;
            }
        }

        // 4000-POST
        acBal = truncSigned(acBal + wsInt - wsTax * 10L, TEN_11);
        acLastInt = truncSigned(wsInt, TEN_9);
        long newYtd = acYtdInt + wsInt;
        if (Math.abs(newYtd) > MAX_AC_YTD_INT) {
            wsFlag = '*';
        } else {
            acYtdInt = newYtd;
        }
    }

    private void findRate(long wsAvg) {
        for (int i = 0; i < rateCnt; i++) {
            RateEntry e = rateTable[i];
            if (e.type.equals(acType) && wsAvg >= e.min) {
                wsRate = e.rate;
            }
        }
    }

    private void applyLoyalty() {
        int openYear = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int openDay = dayNumber(openYear, acOpenMm, acOpenDd);
        int age = wsRunDay - openDay;
        if ("SV".equals(acType) && age > 1095) {
            wsRate = truncUnsigned(wsRate + 15L, TEN_5);
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal < 100_000L) {
            wsFee = 750L; // 7.50
            if (acBal < wsFee) {
                wsFee = truncUnsigned(acBal, TEN_7);
            }
            acBal = truncSigned(acBal - wsFee, TEN_11);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncUnsigned((wsWdCnt - 6L) * 250L, TEN_5);
            acBal = truncSigned(acBal - wsExcFee, TEN_11);
        }
    }

    private void writeReject(String code) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10_000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        writeDigits(wsRejSeq, rec, 0, 4);
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.write(rec);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalLine("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeDetailLine() throws IOException {
        // RPT-DETAIL is 91 bytes in source, written into 90-byte RPT-REC (truncated at 90)
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        // RD-NO (0..8)
        System.arraycopy(acctRec, 0, rec, 0, 8);
        // RD-NAME (9..21)
        System.arraycopy(acctRec, 48, rec, 9, 12);
        // RD-BAL (22..35): Z,ZZZ,ZZ9.99-
        copyString(formatBalDetail(acBal), rec, 22);
        // RD-INT (36..47): ZZ,ZZ9.99CR
        copyString(formatIntDetail(wsInt), rec, 36);
        // RD-TAX (48..55): Z,ZZ9.9 BLANK WHEN ZERO
        copyString(formatTaxDetail(wsTax), rec, 48);
        // RD-FEE (56..62): ZZ9.99 BLANK WHEN ZERO
        copyString(formatFeeDetail(wsFee), rec, 56);
        // RD-RATE (63..69): 9.9999
        copyString(formatRate(wsRate), rec, 63);
        // RD-FLAG (70..71)
        rec[70] = wsFlag;

        rptOut.write(rec);
    }

    private void writeTotalLine(String text, byte[] branch, int cnt, long bal, long intr)
            throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        // RL-TEXT (0..8)
        copyString(text, rec, 0);
        // RL-BRANCH (9..13)
        System.arraycopy(branch, 0, rec, 9, 4);
        // RL-CNT (14..20): ZZ,ZZ9
        copyString(formatCount(cnt), rec, 14);
        // RL-BAL (21..39): $$,$$$,$$$,$$9.99-
        copyString(formatTotalBal(bal), rec, 21);
        // RL-INT (40..56): -,---,---,--9.99
        copyString(formatTotalInt(intr), rec, 40);

        rptOut.write(rec);
    }

    private static int dayNumber(int year, int month, int day) {
        int quot = year / 4;
        int rem = year % 4;
        int dayno = year * 365 + quot + CUM_DAY[month] + day;
        if (rem == 0 && month < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static boolean isLowValues(byte[] b) {
        for (byte x : b) {
            if (x != 0) {
                return false;
            }
        }
        return true;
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

    private static long parseUnsigned(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len; i++) {
            int d = (buf[i] & 0xFF) - '0';
            val = val * 10 + d;
        }
        return val;
    }

    private static long decodeSigned(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len - 1; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        int posIdx = POS_SIGNS.indexOf(last);
        if (posIdx >= 0) {
            return val * 10 + posIdx;
        }
        int negIdx = NEG_SIGNS.indexOf(last);
        if (negIdx >= 0) {
            return -(val * 10 + negIdx);
        }
        return val * 10 + (last - '0');
    }

    private static void encodeSigned(long value, byte[] buf, int off, int len) {
        boolean neg = value < 0;
        long abs = Math.abs(value);
        long mod = pow10(len);
        abs %= mod;
        int lastDigit = (int) (abs % 10);
        long prefix = abs / 10;
        for (int i = len - 2; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (prefix % 10));
            prefix /= 10;
        }
        char signChar = neg ? NEG_SIGNS.charAt(lastDigit) : POS_SIGNS.charAt(lastDigit);
        buf[off + len - 1] = (byte) signChar;
    }

    private static void writeDigits(long value, byte[] buf, int off, int len) {
        long v = Math.abs(value) % pow10(len);
        for (int i = len - 1; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (v % 10));
            v /= 10;
        }
    }

    private static long truncSigned(long val, long mod) {
        if (val < 0) {
            return -((-val) % mod);
        }
        return val % mod;
    }

    private static long truncUnsigned(long val, long mod) {
        long abs = (val == Long.MIN_VALUE) ? 0 : Math.abs(val);
        return abs % mod;
    }

    private static long truncSignedBig(BigDecimal val, long mod) {
        BigDecimal rem = val.abs().remainder(BigDecimal.valueOf(mod));
        long mag = rem.longValue();
        return val.signum() < 0 ? -mag : mag;
    }

    private static long truncUnsignedBig(BigDecimal val, long mod) {
        return val.abs().remainder(BigDecimal.valueOf(mod)).longValue();
    }

    private static long pow10(int n) {
        long p = 1;
        for (int i = 0; i < n; i++) {
            p *= 10;
        }
        return p;
    }

    private static void copyString(String s, byte[] dst, int off) {
        for (int i = 0; i < s.length() && off + i < dst.length; i++) {
            dst[off + i] = (byte) s.charAt(i);
        }
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBalDetail(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 1_000_000_000L; // 7 int + 2 frac
        String intPart = formatGroupedZeroSuppressed(abs / 100, 7);
        String fracPart = twoDigits(abs % 100);
        return intPart + "." + fracPart + (neg ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatIntDetail(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000L; // 5 int + 2 frac
        String intPart = formatGroupedZeroSuppressed(abs / 100, 5);
        String fracPart = twoDigits(abs % 100);
        return intPart + "." + fracPart + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTaxDetail(long tenths) {
        long abs = Math.abs(tenths) % 100_000L; // 4 int + 1 frac
        if (abs == 0) {
            return "       ";
        }
        String intPart = formatGroupedZeroSuppressed(abs / 10, 4);
        long frac = abs % 10;
        return intPart + "." + frac;
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFeeDetail(long cents) {
        long abs = Math.abs(cents) % 100_000L; // 3 int + 2 frac
        if (abs == 0) {
            return "      ";
        }
        String intPart = formatGroupedZeroSuppressed(abs / 100, 3);
        String fracPart = twoDigits(abs % 100);
        return intPart + "." + fracPart;
    }

    // 9.9999 (6 chars)
    private static String formatRate(long rateE4) {
        long abs = Math.abs(rateE4) % 100_000L;
        long intD = abs / 10_000;
        long frac = abs % 10_000;
        return intD + "." + String.format("%04d", frac);
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatCount(int cnt) {
        long abs = Math.abs(cnt) % 100_000L;
        return formatGroupedZeroSuppressed(abs, 5);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000_000_000L; // 11 int + 2 frac
        String intPart = formatGroupedFloating(abs / 100, 11, '$');
        String fracPart = twoDigits(abs % 100);
        return intPart + "." + fracPart + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (16 chars: 10 symbol/digit slots + 3 commas + ".99")
    private static String formatTotalInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 100_000_000_000L; // 9 int + 2 frac
        char sym = neg ? '-' : ' ';
        String intPart = formatGroupedFloating(abs / 100, 10, sym);
        String fracPart = twoDigits(abs % 100);
        return intPart + "." + fracPart;
    }

    private static String twoDigits(long v) {
        return ((v < 10) ? "0" : "") + v;
    }

    private static String formatGroupedZeroSuppressed(long value, int intDigits) {
        String raw = String.format("%0" + intDigits + "d", value);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < intDigits; i++) {
            if (i > 0 && (intDigits - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(raw.charAt(i));
        }
        // Replace leading zeros and commas before first nonzero digit (keep last digit)
        int len = sb.length();
        for (int i = 0; i < len - 1; i++) {
            char c = sb.charAt(i);
            if (c == '0' || c == ',') {
                sb.setCharAt(i, ' ');
            } else {
                break;
            }
        }
        return sb.toString();
    }

    private static String formatGroupedFloating(long value, int intDigits, char floatChar) {
        // Pattern has `intDigits` digit slots plus commas; `floatChar` replaces the rightmost
        // suppressed position immediately before the first visible digit (including '0' for value 0).
        String raw = String.format("%0" + intDigits + "d", value);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < intDigits; i++) {
            if (i > 0 && (intDigits - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(raw.charAt(i));
        }
        int len = sb.length();
        int firstNonSpace = len - 1;
        for (int i = 0; i < len - 1; i++) {
            char c = sb.charAt(i);
            if (c == '0' || c == ',') {
                sb.setCharAt(i, ' ');
            } else {
                firstNonSpace = i;
                break;
            }
        }
        if (firstNonSpace > 0) {
            sb.setCharAt(firstNonSpace - 1, floatChar);
        }
        return sb.toString();
    }
}
