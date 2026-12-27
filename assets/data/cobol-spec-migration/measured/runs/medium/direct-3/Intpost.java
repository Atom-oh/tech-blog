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
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN  = 40;
    private static final int REJ_LEN  = 50;
    private static final int RPT_LEN  = 90;

    private static final long MAX_AC_BAL      = 99999999999L;     // S9(9)V99
    private static final long MAX_AC_LAST_INT = 999999999L;       // S9(7)V99
    private static final long MAX_AC_YTD_INT  = 9999999L;         // S9(5)V99
    private static final long MAX_WS_ACCUM    = 99999999999999L;  // S9(12)V99
    private static final long MAX_WS_INT      = 999999999L;       // S9(7)V99
    private static final long MAX_WS_TAX      = 999999L;          // 9(5)V9
    private static final long MAX_WS_FEE      = 9999999L;         // 9(5)V99
    private static final long MAX_WS_EXC_FEE  = 99999L;           // 9(3)V99
    private static final long MAX_BR_BAL      = 9999999999999L;   // S9(11)V99
    private static final long MAX_GT_BAL      = 9999999999999L;   // S9(11)V99
    private static final long MAX_BR_INT      = 99999999999L;     // S9(9)V99
    private static final long MAX_GT_INT      = 99999999999L;     // S9(9)V99

    private static final BigDecimal BD_018   = new BigDecimal("0.18");
    private static final BigDecimal BD_0154  = new BigDecimal("0.154");
    private static final BigDecimal BD_100   = new BigDecimal("100");
    private static final BigDecimal BD_10000 = new BigDecimal("10000");

    // Rate table (max 12 entries)
    private static final String[] reType = new String[12];
    private static final long[]   reMin  = new long[12];
    private static final long[]   reRate = new long[12]; // scaled by 10000 (9V9(4))
    private static int rateCnt = 0;

    // Input record buffers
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

    // Current account fields
    private long acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;       // cents, S9(9)V99
    private long acLastInt;   // cents, S9(7)V99
    private byte acStatus;
    private long acYtdInt;    // cents, S9(5)V99

    // Current txn fields
    private long txNo;
    private int txDate;
    private byte txCode;
    private long txAmt;       // cents, 9(7)V99

    // Working storage
    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = new byte[]{0, 0, 0, 0}; // LOW-VALUES
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsOpenDay;
    private int wsYearDays;
    private int wsDays;
    private int wsAge;
    private int wsWdCnt;       // PIC 9 (0..9)
    private long wsRate = 0;   // scaled 10000, PIC 9V9(4) (NOT reset per account!)
    private long wsDaily;      // scaled 10^8, PIC 9V9(8)
    private long wsAccum;      // cents, PIC S9(12)V99
    private long wsAvg;        // integer, PIC S9(9)
    private long wsInt;        // cents, PIC S9(7)V99
    private long wsTax;        // tenths, PIC 9(5)V9
    private long wsFee;        // cents, PIC 9(5)V99
    private long wsExcFee;     // cents, PIC 9(3)V99
    private String wsRejCode;
    private int wsRejSeq = 0;  // PIC 9(4)
    private byte wsFlag;

    // Totals
    private int  brCnt = 0;    // PIC 9(3)
    private long brBal = 0;    // cents, S9(11)V99
    private long brInt = 0;    // cents, S9(9)V99
    private int  gtCnt = 0;    // PIC 9(5)
    private long gtBal = 0;    // cents, S9(11)V99
    private long gtInt = 0;    // cents, S9(9)V99

    // Streams
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmIn  = Files.newInputStream(dir.resolve("PARMIN"));
        rateIn  = Files.newInputStream(dir.resolve("RATEIN"));
        acctIn  = Files.newInputStream(dir.resolve("ACCTIN"));
        txnIn   = Files.newInputStream(dir.resolve("TXNIN"));
        acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
        rejOut  = Files.newOutputStream(dir.resolve("REJOUT"));
        rptOut  = Files.newOutputStream(dir.resolve("RPTOUT"));

        try {
            if (!readRecord(parmIn, parmRec)) {
                returnCode = 12;
                return returnCode;
            }
            prmRunDate = (int) parseUnsigned(parmRec, 0, 8);
            prmYyyy    = (int) parseUnsigned(parmRec, 0, 4);
            prmMm      = (int) parseUnsigned(parmRec, 4, 2);
            prmDd      = (int) parseUnsigned(parmRec, 6, 2);
            prmFeeSw   = parmRec[8];

            while (!rateEof) {
                loadRate();
            }

            int[] dayRes = dayNumber(prmYyyy, prmMm, prmDd);
            wsRunDay = dayRes[0];
            wsYearDays = (dayRes[1] == 0) ? 366 : 365;

            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

            readAcct();
            readTxn();

            while (!acctEof) {
                if (!processAccount()) {
                    return returnCode;
                }
            }
            while (!txnEof) {
                processOrphan();
            }
            writeBranchTotal();
            writeTotalRecord("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
        } finally {
            closeQuietly(parmIn);
            closeQuietly(rateIn);
            closeQuietly(acctIn);
            closeQuietly(txnIn);
            closeQuietly(acctOut);
            closeQuietly(rejOut);
            closeQuietly(rptOut);
        }
        return returnCode;
    }

    private void loadRate() throws IOException {
        if (!readRecord(rateIn, rateRec)) {
            rateEof = true;
            return;
        }
        if (rateCnt < 12) {
            reType[rateCnt] = new String(rateRec, 0, 2, StandardCharsets.ISO_8859_1);
            reMin[rateCnt]  = parseUnsigned(rateRec, 2, 9);
            reRate[rateCnt] = parseUnsigned(rateRec, 11, 5);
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

        byte[] branchBytes = Arrays.copyOfRange(acctRec, 10, 14);
        if (!Arrays.equals(branchBytes, wsPrevBranch)) {
            if (!isLowValues(wsPrevBranch)) {
                writeBranchTotal();
            }
            wsPrevBranch = branchBytes;
        }

        wsAccum  = 0;
        wsWdCnt  = 0;
        wsInt    = 0;
        wsTax    = 0;
        wsFee    = 0;
        wsExcFee = 0;
        wsFlag   = ' ';
        wsLastDay = wsStartDay;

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
            computeInterest();
            computeFees();
        }

        writeAccountAndDetail();
        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncSigned(brBal + acBal, MAX_BR_BAL);
        gtBal = truncSigned(gtBal + acBal, MAX_GT_BAL);
        brInt = truncSigned(brInt + wsInt, MAX_BR_INT);
        gtInt = truncSigned(gtInt + wsInt, MAX_GT_INT);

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
        if (!isAllDigits(txnRec, 17, 9)) {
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
        wsTxnDay = dayNumber(ty, tm, td)[0];
        wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncSigned(wsAccum + acBal * wsDays, MAX_WS_ACCUM);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D' -> {
                long next = acBal + txAmt;
                if (next > MAX_AC_BAL || next < -MAX_AC_BAL) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
                }
            }
            case 'W' -> {
                acBal = truncSigned(acBal - txAmt, MAX_AC_BAL);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = truncSigned(acBal + txAmt, MAX_AC_BAL);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> {
                acBal = truncSigned(acBal - txAmt, MAX_AC_BAL);
            }
            default -> wsRejCode = "E3";
        }

        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void computeInterest() {
        wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncSigned(wsAccum + acBal * wsDays, MAX_WS_ACCUM);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum < 0) {
            // COMPUTE WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS (truncated toward zero)
            BigDecimal accumBd = BigDecimal.valueOf(wsAccum, 2);
            BigDecimal num = accumBd.multiply(BD_018);
            BigDecimal res = num.divide(BigDecimal.valueOf(wsYearDays), 18, RoundingMode.DOWN);
            long cents = res.movePointRight(2).setScale(0, RoundingMode.DOWN).longValue();
            wsInt = truncSigned(cents, MAX_WS_INT);
            postInterest();
            return;
        }

        wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
        // COMPUTE WS-AVG ROUNDED = WS-ACCUM / WS-DAYS
        BigDecimal accumBd = BigDecimal.valueOf(wsAccum, 2);
        wsAvg = truncSigned(
            accumBd.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue(),
            999999999L
        );

        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }

        computeLoyalty();

        // COMPUTE WS-DAILY = WS-RATE / WS-YEAR-DAYS (PIC 9V9(8), truncated)
        BigDecimal rateBd = BigDecimal.valueOf(wsRate, 4);
        BigDecimal dailyBd = rateBd.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        wsDaily = dailyBd.movePointRight(8).longValue() % 1000000000L;

        // COMPUTE WS-INT ROUNDED = WS-ACCUM * WS-DAILY (PIC S9(7)V99)
        BigDecimal intBd = accumBd.multiply(dailyBd).setScale(2, RoundingMode.HALF_UP);
        wsInt = truncSigned(intBd.movePointRight(2).longValue(), MAX_WS_INT);

        // COMPUTE WS-TAX = WS-INT * 0.154 (PIC 9(5)V9, truncated toward zero, unsigned)
        BigDecimal taxBd = BigDecimal.valueOf(wsInt, 2).multiply(BD_0154).setScale(1, RoundingMode.DOWN);
        wsTax = Math.abs(taxBd.movePointRight(1).longValue()) % (MAX_WS_TAX + 1);
        if (wsTax < 10) {
            wsTax = 0;
        }

        postInterest();
    }

    private void postInterest() {
        // WS-TAX is in tenths; convert to cents by multiplying by 10
        long taxCents = wsTax * 10;
        acBal = truncSigned(acBal + wsInt - taxCents, MAX_AC_BAL);
        acLastInt = truncSigned(wsInt, MAX_AC_LAST_INT);
        long nextYtd = acYtdInt + wsInt;
        if (nextYtd > MAX_AC_YTD_INT || nextYtd < -MAX_AC_YTD_INT) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void computeLoyalty() {
        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
        wsAge = wsRunDay - wsOpenDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = (wsRate + 15) % 100000L;
        }
    }

    private void computeFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal < 100000L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                // Moving signed AC-BAL to unsigned WS-FEE strips the sign
                wsFee = Math.abs(acBal) % (MAX_WS_FEE + 1);
            }
            acBal = truncSigned(acBal - wsFee, MAX_AC_BAL);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = ((wsWdCnt - 6) * 250L) % (MAX_WS_EXC_FEE + 1);
            acBal = truncSigned(acBal - wsExcFee, MAX_AC_BAL);
        }
    }

    private void writeAccountAndDetail() throws IOException {
        writeSigned(acctRec, 20, 11, acBal);
        writeSigned(acctRec, 31, 9, acLastInt);
        writeSigned(acctRec, 41, 7, acYtdInt);
        acctOut.write(acctRec);

        wsFee = (wsFee + wsExcFee) % (MAX_WS_FEE + 1);

        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');

        // 0..8 RD-NO PIC 9(8)
        putAscii(rpt, 0, String.format("%08d", acNo));
        // 9..21 RD-NAME PIC X(12)
        System.arraycopy(acctRec, 48, rpt, 9, 12);
        // 22..35 RD-BAL PIC Z,ZZZ,ZZ9.99- (13 chars)
        putAscii(rpt, 22, formatBal(acBal));
        // 36..47 RD-INT PIC ZZ,ZZ9.99CR (11 chars)
        putAscii(rpt, 36, formatInt(wsInt));
        // 48..55 RD-TAX PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        putAscii(rpt, 48, formatTax(wsTax));
        // 56..62 RD-FEE PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
        putAscii(rpt, 56, formatFee(wsFee));
        // 63..69 RD-RATE PIC 9.9(4) (6 chars)
        putAscii(rpt, 63, formatRate(wsRate));
        // 70..71 RD-FLAG PIC X
        rpt[70] = wsFlag;

        rptOut.write(rpt);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalRecord("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotalRecord(String text, byte[] branch, int cnt, long bal, long intr) throws IOException {
        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');

        // 0..8 RL-TEXT PIC X(8)
        putAscii(rpt, 0, text);
        // 9..13 RL-BRANCH PIC X(4)
        System.arraycopy(branch, 0, rpt, 9, 4);
        // 14..20 RL-CNT PIC ZZ,ZZ9 (6 chars)
        putAscii(rpt, 14, formatCnt(cnt));
        // 21..39 RL-BAL PIC $$,$$$,$$$,$$9.99- (18 chars)
        putAscii(rpt, 21, formatTotalBal(bal));
        // 40..56 RL-INT PIC -,---,---,--9.99 (16 chars)
        putAscii(rpt, 40, formatTotalInt(intr));

        rptOut.write(rpt);
    }

    private void writeReject() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rej = new byte[REJ_LEN];
        Arrays.fill(rej, (byte) ' ');
        putAscii(rej, 0, String.format("%04d", wsRejSeq));
        putAscii(rej, 4, wsRejCode);
        System.arraycopy(txnRec, 0, rej, 6, TXN_LEN);
        rejOut.write(rej);
    }

    private int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem  = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
    }

    private void readAcct() throws IOException {
        if (!readRecord(acctIn, acctRec)) {
            acctEof = true;
            return;
        }
        acNo      = parseUnsigned(acctRec, 0, 8);
        acType    = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch  = new String(acctRec, 10, 4, StandardCharsets.ISO_8859_1);
        acOpenYy  = (int) parseUnsigned(acctRec, 14, 2);
        acOpenMm  = (int) parseUnsigned(acctRec, 16, 2);
        acOpenDd  = (int) parseUnsigned(acctRec, 18, 2);
        acBal     = parseSigned(acctRec, 20, 11);
        acLastInt = parseSigned(acctRec, 31, 9);
        acStatus  = acctRec[40];
        acYtdInt  = parseSigned(acctRec, 41, 7);
    }

    private void readTxn() throws IOException {
        if (!readRecord(txnIn, txnRec)) {
            txnEof = true;
            return;
        }
        txNo   = parseUnsigned(txnRec, 0, 8);
        txDate = (int) parseUnsigned(txnRec, 8, 8);
        txCode = txnRec[16];
        if (isAllDigits(txnRec, 17, 9)) {
            txAmt = parseUnsigned(txnRec, 17, 9);
        } else {
            txAmt = 0;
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

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static boolean isLowValues(byte[] buf) {
        for (byte b : buf) {
            if (b != 0) {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsigned(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        return val;
    }

    private static long parseSigned(byte[] buf, int off, int len) {
        long val = 0;
        int end = off + len - 1;
        for (int i = off; i < end; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        int last = buf[end] & 0xFF;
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
            digit = 0;
        }
        val = val * 10 + digit;
        return neg ? -val : val;
    }

    private static void writeSigned(byte[] buf, int off, int len, long value) {
        boolean neg = value < 0;
        long abs = Math.abs(value);
        for (int i = off + len - 1; i >= off; i--) {
            int digit = (int) (abs % 10);
            abs /= 10;
            if (i == off + len - 1) {
                if (neg) {
                    buf[i] = (byte) (digit == 0 ? '}' : ('J' + digit - 1));
                } else {
                    buf[i] = (byte) (digit == 0 ? '{' : ('A' + digit - 1));
                }
            } else {
                buf[i] = (byte) ('0' + digit);
            }
        }
    }

    private static long truncSigned(long val, long maxAbs) {
        long mod = maxAbs + 1;
        if (val >= 0) {
            return val % mod;
        } else {
            return -(Math.abs(val) % mod);
        }
    }

    // RD-BAL PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 1000000000L; // 7 int + 2 frac
        long intPart = abs / 100;
        int fracPart = (int) (abs % 100);
        String digits = String.format("%07d", intPart);
        StringBuilder sb = new StringBuilder(13);
        boolean started = false;
        for (int i = 0; i < 7; i++) {
            char c = digits.charAt(i);
            if (!started && c != '0') {
                started = true;
            }
            if (i == 6) {
                sb.append(c);
            } else {
                sb.append(started ? c : ' ');
            }
            if (i == 0 || i == 3) {
                sb.append(started ? ',' : ' ');
            }
        }
        sb.append('.');
        sb.append((char) ('0' + fracPart / 10));
        sb.append((char) ('0' + fracPart % 10));
        sb.append(neg ? '-' : ' ');
        return sb.toString();
    }

    // RD-INT PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10000000L; // 5 int + 2 frac
        long intPart = abs / 100;
        int fracPart = (int) (abs % 100);
        String digits = String.format("%05d", intPart);
        StringBuilder sb = new StringBuilder(11);
        boolean started = false;
        for (int i = 0; i < 5; i++) {
            char c = digits.charAt(i);
            if (!started && c != '0') {
                started = true;
            }
            if (i == 4) {
                sb.append(c);
            } else {
                sb.append(started ? c : ' ');
            }
            if (i == 1) {
                sb.append(started ? ',' : ' ');
            }
        }
        sb.append('.');
        sb.append((char) ('0' + fracPart / 10));
        sb.append((char) ('0' + fracPart % 10));
        sb.append(neg ? "CR" : "  ");
        return sb.toString();
    }

    // RD-TAX PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(long tenths) {
        long abs = Math.abs(tenths) % 100000L; // 4 int + 1 frac
        if (abs == 0) {
            return "       ";
        }
        long intPart = abs / 10;
        int fracPart = (int) (abs % 10);
        String digits = String.format("%04d", intPart);
        StringBuilder sb = new StringBuilder(7);
        boolean started = false;
        for (int i = 0; i < 4; i++) {
            char c = digits.charAt(i);
            if (!started && c != '0') {
                started = true;
            }
            if (i == 3) {
                sb.append(c);
            } else {
                sb.append(started ? c : ' ');
            }
            if (i == 0) {
                sb.append(started ? ',' : ' ');
            }
        }
        sb.append('.');
        sb.append((char) ('0' + fracPart));
        return sb.toString();
    }

    // RD-FEE PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(long cents) {
        long abs = Math.abs(cents) % 100000L; // 3 int + 2 frac
        if (abs == 0) {
            return "      ";
        }
        long intPart = abs / 100;
        int fracPart = (int) (abs % 100);
        String digits = String.format("%03d", intPart);
        StringBuilder sb = new StringBuilder(6);
        boolean started = false;
        for (int i = 0; i < 3; i++) {
            char c = digits.charAt(i);
            if (!started && c != '0') {
                started = true;
            }
            if (i == 2) {
                sb.append(c);
            } else {
                sb.append(started ? c : ' ');
            }
        }
        sb.append('.');
        sb.append((char) ('0' + fracPart / 10));
        sb.append((char) ('0' + fracPart % 10));
        return sb.toString();
    }

    // RD-RATE PIC 9.9(4) (6 chars)
    private static String formatRate(long scaled) {
        long abs = Math.abs(scaled) % 100000L;
        return String.format("%d.%04d", abs / 10000, abs % 10000);
    }

    // RL-CNT PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        int abs = Math.abs(cnt) % 100000;
        String digits = String.format("%05d", abs);
        StringBuilder sb = new StringBuilder(6);
        boolean started = false;
        for (int i = 0; i < 5; i++) {
            char c = digits.charAt(i);
            if (!started && c != '0') {
                started = true;
            }
            if (i == 4) {
                sb.append(c);
            } else {
                sb.append(started ? c : ' ');
            }
            if (i == 1) {
                sb.append(started ? ',' : ' ');
            }
        }
        return sb.toString();
    }

    // RL-BAL PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10000000000000L; // 11 int + 2 frac
        long intPart = abs / 100;
        int fracPart = (int) (abs % 100);
        char[] tpl = "$$,$$$,$$$,$$9.99-".toCharArray();
        return applyFloatingTemplate(tpl, intPart, fracPart, '$', neg, true, true);
    }

    // RL-INT PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 100000000000L; // 9 int + 2 frac
        long intPart = abs / 100;
        int fracPart = (int) (abs % 100);
        char[] tpl = "-,---,---,--9.99".toCharArray();
        return applyFloatingTemplate(tpl, intPart, fracPart, '-', neg, neg, false);
    }

    private static String applyFloatingTemplate(char[] tpl, long intPart, int fracPart,
                                                char floatChar, boolean neg, boolean showFloat,
                                                boolean trailingSign) {
        int dotIdx = -1;
        for (int i = 0; i < tpl.length; i++) {
            if (tpl[i] == '.') {
                dotIdx = i;
                break;
            }
        }
        // Fill fractional digits
        tpl[dotIdx + 1] = (char) ('0' + fracPart / 10);
        tpl[dotIdx + 2] = (char) ('0' + fracPart % 10);
        if (trailingSign) {
            tpl[tpl.length - 1] = neg ? '-' : ' ';
        }

        // Fill integer digits from right to left (dotIdx - 1 down to 0)
        long rem = intPart;
        int lastDigitPos = dotIdx - 1;
        for (int i = dotIdx - 1; i >= 0; i--) {
            if (tpl[i] == ',') {
                continue;
            }
            if (i == dotIdx - 1) {
                // '9' position: always a digit
                tpl[i] = (char) ('0' + (rem % 10));
                rem /= 10;
                lastDigitPos = i;
            } else if (rem > 0) {
                tpl[i] = (char) ('0' + (rem % 10));
                rem /= 10;
                lastDigitPos = i;
            } else {
                tpl[i] = ' ';
            }
        }

        // Suppress commas that have no digit to their left
        for (int i = 0; i < dotIdx; i++) {
            if (tpl[i] == ',') {
                if (i < lastDigitPos) {
                    tpl[i] = ' ';
                }
            }
        }

        // Place floating sign/currency immediately to the left of the first significant digit
        if (showFloat) {
            int pos = lastDigitPos - 1;
            if (pos >= 0 && tpl[pos] == ' ') {
                tpl[pos] = floatChar;
            } else if (pos >= 0 && tpl[pos] == ',' && pos - 1 >= 0) {
                tpl[pos] = floatChar;
            }
        }
        return new String(tpl);
    }

    private static void putAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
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
