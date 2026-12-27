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

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final long MAX_BAL = 99_999_999_999L;          // S9(9)V99
    private static final long MOD_BAL = 100_000_000_000L;
    private static final long MAX_YTD_INT = 9_999_999L;           // S9(5)V99
    private static final long MOD_LAST_INT = 1_000_000_000L;      // S9(7)V99
    private static final long MOD_ACCUM = 100_000_000_000_000L;   // S9(12)V99
    private static final long MOD_AVG = 1_000_000_000L;           // S9(9)
    private static final long MOD_TAX = 1_000_000L;               // 9(5)V9
    private static final long MOD_FEE = 10_000_000L;              // 9(5)V99
    private static final long MOD_EXC_FEE = 100_000L;             // 9(3)V99
    private static final int MOD_RATE = 100_000;                  // 9V9(4)
    private static final long MOD_TOTAL_BAL = 10_000_000_000_000L; // S9(11)V99
    private static final long MOD_TOTAL_INT = 100_000_000_000L;    // S9(9)V99

    // Rate table (max 12 entries)
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final int[] reRate = new int[12];

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private byte prmFeeSw;

    // Streams
    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream newOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    // EOF & current records
    private boolean acctEof = false;
    private boolean txnEof = false;
    private final byte[] acctRec = new byte[ACCT_LEN];
    private final byte[] txnRec = new byte[TXN_LEN];

    // Decoded account fields
    private int acNo;
    private String acType;
    private byte[] acBranch = new byte[4];
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;       // cents, S9(9)V99
    private long acLastInt;   // cents, S9(7)V99
    private byte acStatus;
    private long acYtdInt;    // cents, S9(5)V99

    // Working areas
    private int wsPrevNo = 0;
    private byte[] wsPrevBranch = new byte[]{0, 0, 0, 0}; // LOW-VALUES
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private int wsRate = 0;   // 9V9(4) — intentionally NOT reset per account
    private long wsAccum;     // cents, S9(12)V99
    private long wsInt;       // cents, S9(7)V99
    private long wsTax;       // tenths, 9(5)V9
    private long wsFee;       // cents, 9(5)V99
    private long wsExcFee;    // cents, 9(3)V99
    private int wsRejSeq = 0;
    private byte wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private long brBal = 0;
    private long brInt = 0;
    private int gtCnt = 0;
    private long gtBal = 0;
    private long gtInt = 0;

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost prog = new Intpost();
        int rc = prog.run(Path.of(args[0]));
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
            byte[] parmRec = new byte[PARM_LEN];
            if (!readRecord(parmIn, parmRec)) {
                returnCode = 12;
                return returnCode;
            }
            prmRunDate = parseUnsigned(parmRec, 0, 8);
            prmYyyy = parseUnsigned(parmRec, 0, 4);
            prmMm = parseUnsigned(parmRec, 4, 2);
            prmFeeSw = parmRec[8];

            loadRates();

            DayResult runDayRes = dayNumber(prmYyyy, prmMm, parseUnsigned(parmRec, 6, 2));
            wsRunDay = runDayRes.dayNo;
            wsYearDays = (runDayRes.rem == 0) ? 366 : 365;

            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1).dayNo;

            readAcct();
            readTxn();

            while (!acctEof) {
                if (acNo <= wsPrevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + formatUnsigned(acNo, 8));
                    returnCode = 16;
                    return returnCode;
                }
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

                while (!txnEof && parseUnsigned(txnRec, 0, 8) < acNo) {
                    rejectTxn("E1");
                    readTxn();
                }

                while (!txnEof && parseUnsigned(txnRec, 0, 8) == acNo) {
                    processTxn();
                    readTxn();
                }

                if (prmMm == 1) {
                    acYtdInt = 0;
                }

                if (acStatus != 'C') {
                    processInterest();
                    processFees();
                }

                writeAccountAndDetail();
                readAcct();
            }

            while (!txnEof) {
                rejectTxn("E1");
                readTxn();
            }

            writeBranchTotal();
            writeTotalLine("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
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

    private void loadRates() throws IOException {
        byte[] rec = new byte[RATE_LEN];
        while (readRecord(rateIn, rec)) {
            if (rateCnt < 12) {
                reType[rateCnt] = new String(rec, 0, 2, StandardCharsets.ISO_8859_1);
                reMin[rateCnt] = parseUnsignedLong(rec, 2, 9);
                reRate[rateCnt] = parseUnsigned(rec, 11, 5);
                rateCnt++;
            }
        }
    }

    private void readAcct() throws IOException {
        if (!readRecord(acctIn, acctRec)) {
            acctEof = true;
            return;
        }
        acNo = parseUnsigned(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        System.arraycopy(acctRec, 10, acBranch, 0, 4);
        acOpenYy = parseUnsigned(acctRec, 14, 2);
        acOpenMm = parseUnsigned(acctRec, 16, 2);
        acOpenDd = parseUnsigned(acctRec, 18, 2);
        acBal = parseSignedEbcdic(acctRec, 20, 11);
        acLastInt = parseSignedEbcdic(acctRec, 31, 9);
        acStatus = acctRec[40];
        acYtdInt = parseSignedEbcdic(acctRec, 41, 7);
    }

    private void readTxn() throws IOException {
        if (!readRecord(txnIn, txnRec)) {
            txnEof = true;
        }
    }

    private void processTxn() throws IOException {
        String rejCode = null;
        if (!isUnsignedNumeric(txnRec, 17, 9)) {
            rejCode = "E2";
        } else {
            int txDate = parseUnsigned(txnRec, 8, 8);
            if (txDate < wsStartDate || txDate > prmRunDate) {
                rejCode = "E4";
            } else if (acStatus == 'C') {
                rejCode = "E5";
            } else {
                int txYyyy = parseUnsigned(txnRec, 8, 4);
                int txMm = parseUnsigned(txnRec, 12, 2);
                int txDd = parseUnsigned(txnRec, 14, 2);
                int txDay = dayNumber(txYyyy, txMm, txDd).dayNo;
                int wsDays = Math.abs(txDay - wsLastDay) % 1000;
                wsAccum = truncSigned(wsAccum + acBal * wsDays, MOD_ACCUM);
                wsLastDay = txDay;

                long txAmt = parseUnsignedLong(txnRec, 17, 9);
                byte txCode = txnRec[16];
                switch (txCode) {
                    case 'D':
                        if (Math.abs(acBal + txAmt) > MAX_BAL) {
                            rejCode = "E6";
                        } else {
                            acBal = acBal + txAmt;
                        }
                        break;
                    case 'W':
                        acBal = truncSigned(acBal - txAmt, MOD_BAL);
                        wsWdCnt = (wsWdCnt + 1) % 10;
                        break;
                    case 'R':
                        acBal = truncSigned(acBal + txAmt, MOD_BAL);
                        wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                        break;
                    case 'F':
                        acBal = truncSigned(acBal - txAmt, MOD_BAL);
                        break;
                    default:
                        rejCode = "E3";
                        break;
                }
            }
        }
        if (rejCode != null) {
            rejectTxn(rejCode);
        }
    }

    private void processInterest() {
        int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncSigned(wsAccum + acBal * wsDays, MOD_ACCUM);
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum < 0) {
            BigDecimal accumBD = BigDecimal.valueOf(wsAccum, 2);
            BigDecimal intBD = accumBD.multiply(new BigDecimal("0.18"))
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncSigned(intBD.unscaledValue().longValueExact(), MOD_LAST_INT);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal accumBD = BigDecimal.valueOf(wsAccum, 2);
            BigDecimal avgBD = accumBD.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP);
            long wsAvg = truncSigned(avgBD.longValueExact(), MOD_AVG);

            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }

            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd).dayNo;
            int wsAge = wsRunDay - openDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = (wsRate + 15) % MOD_RATE;
            }

            BigDecimal dailyBD = BigDecimal.valueOf(wsRate, 4)
                .divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            BigDecimal intBD = accumBD.multiply(dailyBD).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncSigned(intBD.unscaledValue().longValueExact(), MOD_LAST_INT);

            BigDecimal taxBD = BigDecimal.valueOf(wsInt, 2)
                .multiply(new BigDecimal("0.154"))
                .setScale(1, RoundingMode.DOWN);
            if (taxBD.compareTo(BigDecimal.ONE) < 0) {
                wsTax = 0;
            } else {
                wsTax = Math.abs(taxBD.unscaledValue().longValueExact()) % MOD_TAX;
            }
        }

        // 4000-POST
        acBal = truncSigned(acBal + wsInt - wsTax * 10L, MOD_BAL);
        acLastInt = wsInt;
        if (Math.abs(acYtdInt + wsInt) > MAX_YTD_INT) {
            wsFlag = '*';
        } else {
            acYtdInt = acYtdInt + wsInt;
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal < 100000L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                wsFee = Math.abs(acBal) % MOD_FEE;
            }
            acBal = truncSigned(acBal - wsFee, MOD_BAL);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = ((wsWdCnt - 6) * 250L) % MOD_EXC_FEE;
            acBal = truncSigned(acBal - wsExcFee, MOD_BAL);
        }
    }

    private void writeAccountAndDetail() throws IOException {
        writeSignedEbcdic(acctRec, 20, 11, acBal);
        writeSignedEbcdic(acctRec, 31, 9, acLastInt);
        writeSignedEbcdic(acctRec, 41, 7, acYtdInt);
        newOut.write(acctRec, 0, ACCT_LEN);

        wsFee = (wsFee + wsExcFee) % MOD_FEE;

        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');
        // RD-NO PIC 9(8) at 0..8
        writeAscii(rpt, 0, formatUnsigned(acNo, 8));
        // RD-NAME PIC X(12) at 9..21 (first 12 bytes of AC-NAME at 48..60)
        System.arraycopy(acctRec, 48, rpt, 9, 12);
        // RD-BAL PIC Z,ZZZ,ZZ9.99- at 22..35 (13 bytes)
        writeAscii(rpt, 22, formatBalDetail(acBal));
        // RD-INT PIC ZZ,ZZ9.99CR at 36..47 (11 bytes)
        writeAscii(rpt, 36, formatIntDetail(wsInt));
        // RD-TAX PIC Z,ZZ9.9 BLANK WHEN ZERO at 48..55 (7 bytes)
        writeAscii(rpt, 48, formatTaxDetail(wsTax));
        // RD-FEE PIC ZZ9.99 BLANK WHEN ZERO at 56..62 (6 bytes)
        writeAscii(rpt, 56, formatFeeDetail(wsFee));
        // RD-RATE PIC 9.9(4) at 63..69 (6 bytes)
        writeAscii(rpt, 63, formatRate(wsRate));
        // RD-FLAG PIC X at 70..71
        rpt[70] = wsFlag;
        rptOut.write(rpt, 0, RPT_LEN);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100_000;
        brBal = truncSigned(brBal + acBal, MOD_TOTAL_BAL);
        gtBal = truncSigned(gtBal + acBal, MOD_TOTAL_BAL);
        brInt = truncSigned(brInt + wsInt, MOD_TOTAL_INT);
        gtInt = truncSigned(gtInt + wsInt, MOD_TOTAL_INT);
    }

    private void writeBranchTotal() throws IOException {
        writeTotalLine("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotalLine(String text, byte[] branch, int cnt, long bal, long intr) throws IOException {
        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');
        // RL-TEXT PIC X(8) at 0..8
        writeAscii(rpt, 0, text);
        // RL-BRANCH PIC X(4) at 9..13
        System.arraycopy(branch, 0, rpt, 9, 4);
        // RL-CNT PIC ZZ,ZZ9 at 14..20 (6 bytes)
        writeAscii(rpt, 14, formatCount(cnt));
        // RL-BAL PIC $$,$$$,$$$,$$9.99- at 21..39 (18 bytes)
        writeAscii(rpt, 21, formatTotalBal(bal));
        // RL-INT PIC -,---,---,--9.99 at 40..56 (16 bytes)
        writeAscii(rpt, 40, formatTotalInt(intr));
        rptOut.write(rpt, 0, RPT_LEN);
    }

    private void rejectTxn(String code) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rej = new byte[REJ_LEN];
        Arrays.fill(rej, (byte) ' ');
        writeAscii(rej, 0, formatUnsigned(wsRejSeq, 4));
        writeAscii(rej, 4, code);
        System.arraycopy(txnRec, 0, rej, 6, TXN_LEN);
        rejOut.write(rej, 0, REJ_LEN);
    }

    private static final class DayResult {
        final int dayNo;
        final int rem;
        DayResult(int dayNo, int rem) {
            this.dayNo = dayNo;
            this.rem = rem;
        }
    }

    private static DayResult dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return new DayResult(dayNo, rem);
    }

    // ---- Formatting helpers matching COBOL PICTURE editing ----

    // PIC Z,ZZZ,ZZ9.99- (13 chars, 7 integer digits, 2 decimal digits)
    private static String formatBalDetail(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 1_000_000_000L; // 9 digits max
        if (abs == 0) neg = false;
        String num = formatZeroSuppressed(abs, 7, 2);
        return num + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars, 5 integer digits, 2 decimal digits)
    private static String formatIntDetail(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000L; // 7 digits max
        if (abs == 0) neg = false;
        String num = formatZeroSuppressed(abs, 5, 2);
        return num + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars, 4 integer digits, 1 decimal digit)
    private static String formatTaxDetail(long tenths) {
        long abs = Math.abs(tenths) % 100_000L; // 5 digits max
        if (abs == 0) return "       ";
        return formatZeroSuppressed(abs, 4, 1);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars, 3 integer digits, 2 decimal digits)
    private static String formatFeeDetail(long cents) {
        long abs = Math.abs(cents) % 100_000L; // 5 digits max
        if (abs == 0) return "      ";
        return formatZeroSuppressed(abs, 3, 2);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(int rate) {
        int abs = Math.abs(rate) % 100_000;
        String d = formatUnsigned(abs, 5);
        return d.charAt(0) + "." + d.substring(1);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCount(int cnt) {
        int abs = Math.abs(cnt) % 100_000;
        return formatZeroSuppressed(abs, 5, 0);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars, 10 integer digits + floating '$' slot, 2 decimal digits)
    private static String formatTotalBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 1_000_000_000_000L; // 10 int + 2 dec
        if (abs == 0) neg = false;
        String digits = formatUnsignedLong(abs, 12);
        String intDigits = digits.substring(0, 10);
        String decDigits = digits.substring(10);
        // Template for integer part with leading '$' slot: $$,$$$,$$$,$$9 (14 chars)
        char[] out = new char[14];
        Arrays.fill(out, ' ');
        int firstNonZero = 9; // always show last integer digit
        for (int i = 0; i < 9; i++) {
            if (intDigits.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }
        int[] digitPos = {1, 3, 4, 5, 7, 8, 9, 11, 12, 13};
        for (int i = firstNonZero; i < 10; i++) {
            out[digitPos[i]] = intDigits.charAt(i);
            if (i < 9) {
                int nextPos = digitPos[i + 1];
                if (nextPos - digitPos[i] == 2) {
                    out[digitPos[i] + 1] = ',';
                }
            }
        }
        // Place '$' immediately to the left of the first displayed digit
        int curPos = digitPos[firstNonZero] - 1;
        out[curPos] = '$';
        return new String(out) + "." + decDigits + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (16 chars, 9 integer digits + floating '-' slot, 2 decimal digits)
    private static String formatTotalInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 100_000_000_000L; // 9 int + 2 dec
        if (abs == 0) neg = false;
        String digits = formatUnsignedLong(abs, 11);
        String intDigits = digits.substring(0, 9);
        String decDigits = digits.substring(9);
        // Template for integer part: -,---,---,--9 (13 chars)
        char[] out = new char[13];
        Arrays.fill(out, ' ');
        int firstNonZero = 8; // always show last integer digit
        for (int i = 0; i < 8; i++) {
            if (intDigits.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }
        int[] digitPos = {2, 3, 4, 6, 7, 8, 10, 11, 12};
        for (int i = firstNonZero; i < 9; i++) {
            out[digitPos[i]] = intDigits.charAt(i);
            if (i < 8) {
                int nextPos = digitPos[i + 1];
                if (nextPos - digitPos[i] == 2) {
                    out[digitPos[i] + 1] = ',';
                }
            }
        }
        if (neg) {
            out[digitPos[firstNonZero] - 1] = '-';
        }
        return new String(out) + "." + decDigits;
    }

    private static String formatZeroSuppressed(long absVal, int intLen, int decLen) {
        String digits = formatUnsignedLong(absVal, intLen + decLen);
        String intDigits = digits.substring(0, intLen);
        String decDigits = decLen > 0 ? digits.substring(intLen) : "";
        int commaCount = (intLen - 1) / 3;
        int outLen = intLen + commaCount;
        char[] out = new char[outLen];
        Arrays.fill(out, ' ');
        int firstNonZero = intLen - 1;
        for (int i = 0; i < intLen - 1; i++) {
            if (intDigits.charAt(i) != '0') {
                firstNonZero = i;
                break;
            }
        }
        int pos = outLen - 1;
        int groupCnt = 0;
        for (int i = intLen - 1; i >= firstNonZero; i--) {
            if (groupCnt == 3) {
                out[pos--] = ',';
                groupCnt = 0;
            }
            out[pos--] = intDigits.charAt(i);
            groupCnt++;
        }
        return decLen > 0 ? (new String(out) + "." + decDigits) : new String(out);
    }

    // ---- Low-level numeric / EBCDIC / I/O helpers ----

    private static long truncSigned(long val, long mod) {
        return val % mod;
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

    private static boolean isLowValues(byte[] b) {
        for (byte v : b) {
            if (v != 0) return false;
        }
        return true;
    }

    private static boolean isUnsignedNumeric(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            if (buf[i] < '0' || buf[i] > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsigned(byte[] buf, int off, int len) {
        int v = 0;
        for (int i = off; i < off + len; i++) {
            v = v * 10 + (buf[i] - '0');
        }
        return v;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long v = 0;
        for (int i = off; i < off + len; i++) {
            v = v * 10 + (buf[i] - '0');
        }
        return v;
    }

    private static long parseSignedEbcdic(byte[] buf, int off, int len) {
        long v = 0;
        for (int i = off; i < off + len - 1; i++) {
            v = v * 10 + (buf[i] - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        if (last >= '0' && last <= '9') {
            return v * 10 + (last - '0');
        }
        if (last == '{') return v * 10;
        if (last >= 'A' && last <= 'I') return v * 10 + (last - 'A' + 1);
        if (last == '}') return -(v * 10);
        if (last >= 'J' && last <= 'R') return -(v * 10 + (last - 'J' + 1));
        return v * 10;
    }

    private static void writeSignedEbcdic(byte[] buf, int off, int len, long val) {
        boolean neg = val < 0;
        long abs = Math.abs(val);
        int lastDigit = (int) (abs % 10);
        long rest = abs / 10;
        for (int i = off + len - 2; i >= off; i--) {
            buf[i] = (byte) ('0' + (rest % 10));
            rest /= 10;
        }
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static String formatUnsigned(int val, int width) {
        return formatUnsignedLong(val, width);
    }

    private static String formatUnsignedLong(long val, int width) {
        char[] out = new char[width];
        long v = Math.abs(val);
        for (int i = width - 1; i >= 0; i--) {
            out[i] = (char) ('0' + (v % 10));
            v /= 10;
        }
        return new String(out);
    }

    private static void writeAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    private static void closeQuietly(java.io.Closeable c) {
        if (c != null) {
            try {
                c.close();
            } catch (IOException ignored) {
            }
        }
    }
}
