import java.io.ByteArrayOutputStream;
import java.io.IOException;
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

    private static final long MAX_AC_BAL = 100_000_000_000L;     // S9(9)V99 in cents
    private static final long MAX_LAST_INT = 10_000_000_00L;     // S9(7)V99 in cents (10^9)
    private static final long MAX_YTD_INT = 10_000_000L;         // S9(5)V99 in cents (10^7)
    private static final long MAX_WS_FEE = 10_000_000L;          // 9(5)V99 in cents (10^7)
    private static final long MAX_WS_EXC_FEE = 100_000L;         // 9(3)V99 in cents (10^5)
    private static final long MAX_WS_TAX = 1_000_000L;           // 9(5)V9 in tenths (10^6)
    private static final long MAX_WS_AVG = 1_000_000_000L;       // S9(9)
    private static final long MAX_WS_ACCUM = 100_000_000_000_000L; // S9(12)V99 in cents (10^14)
    private static final long MAX_BR_BAL = 10_000_000_000_000L;  // S9(11)V99 in cents (10^13)
    private static final long MAX_BR_INT = 100_000_000_000L;     // S9(9)V99 in cents (10^11)
    private static final int MAX_WS_RATE = 100_000;              // 9V9(4) scaled by 10^4

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal HUNDRED = new BigDecimal("100");
    private static final BigDecimal TEN = new BigDecimal("10");
    private static final BigDecimal TEN_THOUSAND = new BigDecimal("10000");

    // Record reader helper
    private static class RecordReader {
        private final byte[] data;
        private final int recLen;
        private int pos = 0;

        RecordReader(Path path, int recLen) throws IOException {
            this.data = Files.readAllBytes(path);
            this.recLen = recLen;
        }

        byte[] readNext() {
            if (pos + recLen > data.length) {
                return null;
            }
            byte[] rec = Arrays.copyOfRange(data, pos, pos + recLen);
            pos += recLen;
            return rec;
        }
    }

    // State
    private final Path dir;
    private final ByteArrayOutputStream acctOut = new ByteArrayOutputStream();
    private final ByteArrayOutputStream rejOut = new ByteArrayOutputStream();
    private final ByteArrayOutputStream rptOut = new ByteArrayOutputStream();

    private RecordReader acctReader;
    private RecordReader txnReader;

    private byte[] acctRec;
    private byte[] txnRec;
    private boolean acctEof = false;
    private boolean txnEof = false;

    // PARM
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private byte prmFeeSw;

    // RATE table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final int[] reRate = new int[12]; // scaled by 10^4

    // Account fields
    private long acNo;
    private String acType;
    private byte[] acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;     // cents, S9(9)V99
    private long acLastInt; // cents, S9(7)V99
    private byte acStatus;
    private long acYtdInt;  // cents, S9(5)V99

    // Transaction fields
    private long txNo;
    private int txDate;
    private byte txCode;
    private boolean txAmtNumeric;
    private long txAmt;     // cents, 9(7)V99

    // Work areas
    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = new byte[] {0, 0, 0, 0}; // LOW-VALUES
    private int wsStartDate;
    private long wsStartDay;
    private long wsRunDay;
    private long wsLastDay;
    private int wsYearDays;
    private int wsWdCnt = 0;
    private int wsRate = 0; // scaled by 10^4, NOT reset between accounts
    private long wsAccum = 0; // cents, S9(12)V99
    private long wsInt = 0;   // cents, S9(7)V99
    private long wsTax = 0;   // tenths, 9(5)V9
    private long wsFee = 0;   // cents, 9(5)V99
    private long wsExcFee = 0; // cents, 9(3)V99
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private byte wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private long brBal = 0; // cents, S9(11)V99
    private long brInt = 0; // cents, S9(9)V99
    private int gtCnt = 0;
    private long gtBal = 0; // cents, S9(11)V99
    private long gtInt = 0; // cents, S9(9)V99

    public Intpost(Path dir) {
        this.dir = dir;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost(Path.of(args[0])).run();
        System.exit(rc);
    }

    private int run() throws IOException {
        RecordReader parmReader = new RecordReader(dir.resolve("PARMIN"), PARM_LEN);
        RecordReader rateReader = new RecordReader(dir.resolve("RATEIN"), RATE_LEN);
        acctReader = new RecordReader(dir.resolve("ACCTIN"), ACCT_LEN);
        txnReader = new RecordReader(dir.resolve("TXNIN"), TXN_LEN);

        byte[] parmRec = parmReader.readNext();
        if (parmRec == null) {
            closeOutputs();
            return 12;
        }

        prmRunDate = (int) parseUnsigned(parmRec, 0, 8);
        prmYyyy = (int) parseUnsigned(parmRec, 0, 4);
        prmMm = (int) parseUnsigned(parmRec, 4, 2);
        prmDd = (int) parseUnsigned(parmRec, 6, 2);
        prmFeeSw = parmRec[8];

        // Load up to 12 rate records
        byte[] rRec;
        while ((rRec = rateReader.readNext()) != null) {
            if (rateCnt < 12) {
                reType[rateCnt] = new String(rRec, 0, 2, StandardCharsets.ISO_8859_1);
                reMin[rateCnt] = parseUnsigned(rRec, 2, 9);
                reRate[rateCnt] = (int) parseUnsigned(rRec, 11, 5);
                rateCnt++;
            }
        }

        long[] runDayRes = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayRes[0];
        wsYearDays = (runDayRes[1] == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                closeOutputs();
                return 16;
            }
            wsPrevNo = acNo;
            if (!Arrays.equals(acBranch, wsPrevBranch)) {
                if (!isLowValues(wsPrevBranch)) {
                    writeBranchTotal();
                }
                wsPrevBranch = Arrays.copyOf(acBranch, 4);
            }

            // Reset per-account work areas (note: wsRate is intentionally NOT reset!)
            wsAccum = 0;
            wsWdCnt = 0;
            wsInt = 0;
            wsTax = 0;
            wsFee = 0;
            wsExcFee = 0;
            wsFlag = ' ';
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
                processInterest();
                processFees();
            }

            writeAccount();
            readAcct();
        }

        while (!txnEof) {
            processOrphan();
        }

        writeBranchTotal();
        writeTotal("TOTAL", new byte[] {' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
        closeOutputs();
        return 0;
    }

    private void readAcct() {
        acctRec = acctReader.readNext();
        if (acctRec == null) {
            acctEof = true;
            return;
        }
        acNo = parseUnsigned(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch = Arrays.copyOfRange(acctRec, 10, 14);
        acOpenYy = (int) parseUnsigned(acctRec, 14, 2);
        acOpenMm = (int) parseUnsigned(acctRec, 16, 2);
        acOpenDd = (int) parseUnsigned(acctRec, 18, 2);
        acBal = parseSignedEbcdic(acctRec, 20, 11);
        acLastInt = parseSignedEbcdic(acctRec, 31, 9);
        acStatus = acctRec[40];
        acYtdInt = parseSignedEbcdic(acctRec, 41, 7);
    }

    private void readTxn() {
        txnRec = txnReader.readNext();
        if (txnRec == null) {
            txnEof = true;
            return;
        }
        txNo = parseUnsigned(txnRec, 0, 8);
        txDate = (int) parseUnsigned(txnRec, 8, 8);
        txCode = txnRec[16];
        txAmtNumeric = isAllAsciiDigits(txnRec, 17, 9);
        txAmt = txAmtNumeric ? parseUnsigned(txnRec, 17, 9) : 0;
    }

    private void processOrphan() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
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

        int tY = txDate / 10000;
        int tM = (txDate / 100) % 100;
        int tD = txDate % 100;
        long wsTxnDay = dayNumber(tY, tM, tD)[0];
        long wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncSigned(wsAccum + acBal * wsDays, MAX_WS_ACCUM);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D' -> {
                long sum = acBal + txAmt;
                if (sum >= MAX_AC_BAL || sum <= -MAX_AC_BAL) {
                    wsRejCode = "E6";
                } else {
                    acBal = sum;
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
            case 'F' -> acBal = truncSigned(acBal - txAmt, MAX_AC_BAL);
            default -> wsRejCode = "E3";
        }

        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void processInterest() {
        long wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncSigned(wsAccum + acBal * wsDays, MAX_WS_ACCUM);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum < 0) {
            // COMPUTE WS-INT = WS-ACCUM * 0.18 / WS-YEAR-DAYS (truncated toward zero)
            BigDecimal val = BigDecimal.valueOf(wsAccum)
                .multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(wsYearDays), 0, RoundingMode.DOWN);
            wsInt = truncSigned(val.longValueExact(), MAX_LAST_INT);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            // COMPUTE WS-AVG ROUNDED = WS-ACCUM / WS-DAYS
            // wsAccum is in cents, wsAvg is whole dollars (S9(9))
            long wsAvg = BigDecimal.valueOf(wsAccum)
                .divide(BigDecimal.valueOf(wsDays * 100L), 0, RoundingMode.HALF_UP)
                .longValueExact();
            wsAvg = truncSigned(wsAvg, MAX_WS_AVG);

            // 4100-FIND-RATE
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }

            // 4200-LOYALTY
            int openYear = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
            long wsOpenDay = dayNumber(openYear, acOpenMm, acOpenDd)[0];
            long wsAge = wsRunDay - wsOpenDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = (wsRate + 15) % MAX_WS_RATE;
            }

            // COMPUTE WS-DAILY = WS-RATE / WS-YEAR-DAYS (PIC 9V9(8), truncated)
            BigDecimal rateDec = BigDecimal.valueOf(wsRate).divide(TEN_THOUSAND);
            BigDecimal wsDaily = rateDec.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);

            // COMPUTE WS-INT ROUNDED = WS-ACCUM * WS-DAILY (in cents, HALF_UP)
            BigDecimal intCents = BigDecimal.valueOf(wsAccum)
                .multiply(wsDaily)
                .setScale(0, RoundingMode.HALF_UP);
            wsInt = truncSigned(intCents.longValueExact(), MAX_LAST_INT);

            // COMPUTE WS-TAX = WS-INT * 0.154 (PIC 9(5)V9, truncated)
            // wsInt is in cents; wsTax is in tenths => (wsInt / 100) * 0.154 * 10 = wsInt * 0.154 / 10
            BigDecimal taxTenths = BigDecimal.valueOf(wsInt)
                .multiply(RATE_TAX)
                .divide(TEN, 0, RoundingMode.DOWN);
            wsTax = Math.abs(taxTenths.longValueExact()) % MAX_WS_TAX;
            if (wsTax < 10) {
                wsTax = 0;
            }
        }

        // 4000-POST
        // AC-BAL = AC-BAL + WS-INT - WS-TAX (wsTax tenths * 10 = cents)
        acBal = truncSigned(acBal + wsInt - wsTax * 10L, MAX_AC_BAL);
        acLastInt = wsInt;

        long newYtd = acYtdInt + wsInt;
        if (newYtd >= MAX_YTD_INT || newYtd <= -MAX_YTD_INT) {
            wsFlag = '*';
        } else {
            acYtdInt = newYtd;
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal < 100_000L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                // MOVE AC-BAL TO WS-FEE (unsigned PIC 9(5)V99 drops sign and truncates)
                wsFee = Math.abs(acBal) % MAX_WS_FEE;
            }
            acBal = truncSigned(acBal - wsFee, MAX_AC_BAL);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = ((wsWdCnt - 6L) * 250L) % MAX_WS_EXC_FEE;
            acBal = truncSigned(acBal - wsExcFee, MAX_AC_BAL);
        }
    }

    private void writeAccount() {
        // Update ACCT-REC and write to ACCTOUT
        writeSignedEbcdic(acctRec, 20, 11, acBal);
        writeSignedEbcdic(acctRec, 31, 9, acLastInt);
        writeSignedEbcdic(acctRec, 41, 7, acYtdInt);
        acctOut.writeBytes(acctRec);

        // Build RPT-DETAIL (truncated to 90 bytes)
        byte[] line = new byte[RPT_LEN];
        Arrays.fill(line, (byte) ' ');
        putString(line, 0, formatUnsigned(acNo, 8));
        System.arraycopy(acctRec, 48, line, 9, 12); // RD-NAME
        putString(line, 22, formatRdBal(acBal));
        putString(line, 36, formatRdInt(wsInt));
        putString(line, 48, formatRdTax(wsTax));
        wsFee = (wsFee + wsExcFee) % MAX_WS_FEE;
        putString(line, 56, formatRdFee(wsFee));
        putString(line, 63, formatRdRate(wsRate));
        line[70] = wsFlag;
        rptOut.writeBytes(line);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncSigned(brBal + acBal, MAX_BR_BAL);
        gtBal = truncSigned(gtBal + acBal, MAX_BR_BAL);
        brInt = truncSigned(brInt + wsInt, MAX_BR_INT);
        gtInt = truncSigned(gtInt + wsInt, MAX_BR_INT);
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotal(String text, byte[] branch, int cnt, long bal, long intr) {
        byte[] line = new byte[RPT_LEN];
        Arrays.fill(line, (byte) ' ');
        putString(line, 0, text);
        System.arraycopy(branch, 0, line, 9, 4);
        putString(line, 14, formatRlCnt(cnt));
        putString(line, 21, formatRlBal(bal));
        putString(line, 40, formatRlInt(intr));
        rptOut.writeBytes(line);
    }

    private void writeReject() {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        putString(rec, 0, formatUnsigned(wsRejSeq, 4));
        putString(rec, 4, wsRejCode);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.writeBytes(rec);
    }

    private void closeOutputs() throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private static long[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        long dayno = yyyy * 365L + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new long[] {dayno, rem};
    }

    private static boolean isLowValues(byte[] b) {
        for (byte v : b) {
            if (v != 0) {
                return false;
            }
        }
        return true;
    }

    private static boolean isAllAsciiDigits(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            byte c = buf[off + i];
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsigned(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            byte c = buf[off + i];
            int d = (c >= '0' && c <= '9') ? (c - '0') : 0;
            val = val * 10 + d;
        }
        return val;
    }

    private static long parseSignedEbcdic(byte[] buf, int off, int len) {
        long val = 0;
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            byte c = buf[off + i];
            int d = (c >= '0' && c <= '9') ? (c - '0') : 0;
            val = val * 10 + d;
        }
        byte last = buf[off + len - 1];
        int d = 0;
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
        }
        val = val * 10 + d;
        return neg ? -val : val;
    }

    private static void writeSignedEbcdic(byte[] buf, int off, int len, long value) {
        boolean neg = value < 0;
        long abs = Math.abs(value);
        for (int i = len - 1; i >= 0; i--) {
            int d = (int) (abs % 10);
            abs /= 10;
            if (i == len - 1) {
                if (neg) {
                    buf[off + i] = (byte) (d == 0 ? '}' : ('J' + d - 1));
                } else {
                    buf[off + i] = (byte) (d == 0 ? '{' : ('A' + d - 1));
                }
            } else {
                buf[off + i] = (byte) ('0' + d);
            }
        }
    }

    private static long truncSigned(long val, long limit) {
        return val % limit;
    }

    private static String formatUnsigned(long val, int width) {
        String s = Long.toString(Math.abs(val));
        if (s.length() > width) {
            return s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static void putString(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) s.charAt(i);
        }
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatRdBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 1_000_000_000L; // 7 int + 2 frac
        long dollars = abs / 100;
        long frac = abs % 100;
        String num = formatZeroSuppressed(dollars, "Z,ZZZ,ZZ9");
        return num + "." + formatUnsigned(frac, 2) + (neg ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000L; // 5 int + 2 frac
        long dollars = abs / 100;
        long frac = abs % 100;
        String num = formatZeroSuppressed(dollars, "ZZ,ZZ9");
        return num + "." + formatUnsigned(frac, 2) + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatRdTax(long tenths) {
        long abs = Math.abs(tenths) % 100_000L; // 4 int + 1 frac
        if (abs == 0) {
            return "       ";
        }
        long whole = abs / 10;
        long frac = abs % 10;
        return formatZeroSuppressed(whole, "Z,ZZ9") + "." + frac;
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatRdFee(long cents) {
        long abs = Math.abs(cents) % 100_000L; // 3 int + 2 frac
        if (abs == 0) {
            return "      ";
        }
        long dollars = abs / 100;
        long frac = abs % 100;
        return formatZeroSuppressed(dollars, "ZZ9") + "." + formatUnsigned(frac, 2);
    }

    // 9.9(4) (6 chars)
    private static String formatRdRate(int scaledRate) {
        int abs = Math.abs(scaledRate) % 100_000;
        return (abs / 10000) + "." + formatUnsigned(abs % 10000, 4);
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        return formatZeroSuppressed(Math.abs(cnt) % 100_000, "ZZ,ZZ9");
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 10_000_000_000_000L; // 11 int + 2 frac
        long dollars = abs / 100;
        long frac = abs % 100;
        String num = formatFloatingPrefix(dollars, "$$,$$$,$$$,$$9", '$', true);
        return num + "." + formatUnsigned(frac, 2) + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatRlInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents) % 100_000_000_000L; // 9 int + 2 frac
        long dollars = abs / 100;
        long frac = abs % 100;
        String num = formatFloatingPrefix(dollars, "-,---,---,--9", '-', neg);
        return num + "." + formatUnsigned(frac, 2);
    }

    private static String formatZeroSuppressed(long val, String pattern) {
        char[] out = new char[pattern.length()];
        long v = val;
        int firstNonZero = pattern.length();
        for (int i = pattern.length() - 1; i >= 0; i--) {
            char p = pattern.charAt(i);
            if (p == ',') {
                out[i] = ',';
            } else {
                int d = (int) (v % 10);
                v /= 10;
                out[i] = (char) ('0' + d);
                if (d != 0 || p == '9') {
                    firstNonZero = i;
                }
            }
        }
        for (int i = 0; i < firstNonZero; i++) {
            out[i] = ' ';
        }
        return new String(out);
    }

    private static String formatFloatingPrefix(long val, String pattern, char signChar, boolean showChar) {
        char[] out = new char[pattern.length()];
        long v = val;
        int firstShown = pattern.length();
        for (int i = pattern.length() - 1; i >= 0; i--) {
            char p = pattern.charAt(i);
            if (p == ',') {
                out[i] = ',';
            } else {
                int d = (int) (v % 10);
                v /= 10;
                out[i] = (char) ('0' + d);
                if (d != 0 || p == '9') {
                    firstShown = i;
                }
            }
        }
        for (int i = 0; i < firstShown; i++) {
            out[i] = ' ';
        }
        if (showChar && firstShown > 0) {
            out[firstShown - 1] = signChar;
        }
        return new String(out);
    }
}
