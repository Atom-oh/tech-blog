import java.io.BufferedInputStream;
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

    private static final int MAX_RATES = 12;
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final byte[] LOW_BRANCH = {0, 0, 0, 0};

    private static final long[] POW10 = new long[16];
    static {
        POW10[0] = 1L;
        for (int i = 1; i < POW10.length; i++) {
            POW10[i] = POW10[i - 1] * 10L;
        }
    }

    private final String[] rateType = new String[MAX_RATES];
    private final long[] rateMin = new long[MAX_RATES];
    private final long[] rateVal = new long[MAX_RATES];
    private int rateCnt = 0;

    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private int prmRunDate;
    private byte prmFeeSw;
    private int wsYearDays;
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;

    private long wsPrevNo = 0L;
    private byte[] wsPrevBranch = Arrays.copyOf(LOW_BRANCH, 4);
    private int wsRejSeq = 0;

    // Deliberately NOT reset per account (matches original COBOL behavior)
    private long wsRate = 0L;

    private int brCnt = 0;
    private long brBal = 0L;
    private long brInt = 0L;

    private int gtCnt = 0;
    private long gtBal = 0L;
    private long gtInt = 0L;

    private InputStream parmIn;
    private InputStream rateIn;
    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(12);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        openFiles(dir);
        try {
            byte[] parmRec = readRecord(parmIn, PARM_LEN);
            if (parmRec == null) {
                return 12;
            }
            parseParm(parmRec);

            byte[] rateRec;
            while ((rateRec = readRecord(rateIn, RATE_LEN)) != null) {
                if (rateCnt < MAX_RATES) {
                    rateType[rateCnt] = asciiString(rateRec, 0, 2);
                    rateMin[rateCnt] = parseUnsignedLong(rateRec, 2, 9);
                    rateVal[rateCnt] = parseUnsignedLong(rateRec, 11, 5);
                    rateCnt++;
                }
            }

            wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1);
            wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);

            byte[] acctRec = readRecord(acctIn, ACCT_LEN);
            byte[] txnRec = readRecord(txnIn, TXN_LEN);

            while (acctRec != null) {
                long acNo = parseUnsignedLong(acctRec, 0, 8);
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_BRANCH)) {
                        writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = 0L;
                        brInt = 0L;
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = asciiString(acctRec, 8, 2);
                int openYy = (int) parseUnsignedLong(acctRec, 14, 2);
                int openMm = (int) parseUnsignedLong(acctRec, 16, 2);
                int openDd = (int) parseUnsignedLong(acctRec, 18, 2);
                long acBal = parseSignedOverpunch(acctRec, 20, 11);
                long acLastInt = parseSignedOverpunch(acctRec, 31, 9);
                byte acStatus = acctRec[40];
                long acYtdInt = parseSignedOverpunch(acctRec, 41, 7);

                long wsAccum = 0L;
                int wsWdCnt = 0;
                long wsInt = 0L;
                long wsTax = 0L;
                long wsFee = 0L;
                long wsExcFee = 0L;
                byte wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions (TX-NO < AC-NO)
                while (txnRec != null && parseUnsignedLong(txnRec, 0, 8) < acNo) {
                    writeReject("E1", txnRec);
                    txnRec = readRecord(txnIn, TXN_LEN);
                }

                // Matching transactions (TX-NO == AC-NO)
                while (txnRec != null && parseUnsignedLong(txnRec, 0, 8) == acNo) {
                    if (!isAllDigits(txnRec, 17, 9)) {
                        writeReject("E2", txnRec);
                    } else {
                        int txDate = (int) parseUnsignedLong(txnRec, 8, 8);
                        if (txDate < wsStartDate || txDate > prmRunDate) {
                            writeReject("E4", txnRec);
                        } else if (acStatus == 'C') {
                            writeReject("E5", txnRec);
                        } else {
                            int txYyyy = txDate / 10000;
                            int txMm = (txDate / 100) % 100;
                            int txDd = txDate % 100;
                            int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                            int wsDays = (int) truncUnsigned(wsTxnDay - wsLastDay, 3);
                            wsAccum = truncSigned(wsAccum + acBal * wsDays, 14);
                            wsLastDay = wsTxnDay;

                            byte txCode = txnRec[16];
                            long txAmt = parseUnsignedLong(txnRec, 17, 9);
                            if (txCode == 'D') {
                                long next = acBal + txAmt;
                                if (fitsSigned(next, 11)) {
                                    acBal = next;
                                } else {
                                    writeReject("E6", txnRec);
                                }
                            } else if (txCode == 'W') {
                                acBal = truncSigned(acBal - txAmt, 11);
                                wsWdCnt = (int) truncUnsigned(wsWdCnt + 1, 1);
                            } else if (txCode == 'R') {
                                acBal = truncSigned(acBal + txAmt, 11);
                                wsWdCnt = (int) truncUnsigned(wsWdCnt - 1, 1);
                            } else if (txCode == 'F') {
                                acBal = truncSigned(acBal - txAmt, 11);
                            } else {
                                writeReject("E3", txnRec);
                            }
                        }
                    }
                    txnRec = readRecord(txnIn, TXN_LEN);
                }

                // January YTD reset occurs BEFORE closed ('C') check
                if (prmMm == 1) {
                    acYtdInt = 0L;
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = (int) truncUnsigned(wsRunDay - wsLastDay + 1, 3);
                    wsAccum = truncSigned(wsAccum + acBal * wsDays, 14);

                    if (acStatus != 'H') {
                        boolean applyInterest = true;
                        if (wsAccum < 0L) {
                            BigDecimal overdraft = BigDecimal.valueOf(wsAccum, 2)
                                .multiply(new BigDecimal("0.18"))
                                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                            wsInt = truncSigned(overdraft.unscaledValue().longValueExact(), 9);
                            wsTax = 0L;
                        } else {
                            int periodDays = wsRunDay - wsStartDay + 1;
                            BigDecimal avgBd = BigDecimal.valueOf(wsAccum, 2)
                                .divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP);
                            long wsAvg = truncSigned(avgBd.longValueExact(), 9);

                            // Do NOT break on first match
                            for (int i = 0; i < rateCnt; i++) {
                                if (rateType[i].equals(acType) && wsAvg >= rateMin[i]) {
                                    wsRate = rateVal[i];
                                }
                            }

                            int openYear = (openYy < 50) ? (2000 + openYy) : (1900 + openYy);
                            int wsAge = wsRunDay - dayNumber(openYear, openMm, openDd);
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = truncUnsigned(wsRate + 15L, 5);
                            }

                            BigDecimal dailyBd = BigDecimal.valueOf(wsRate, 4)
                                .divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                            long wsDaily = truncUnsigned(dailyBd.unscaledValue().longValueExact(), 9);

                            BigDecimal intBd = BigDecimal.valueOf(wsAccum, 2)
                                .multiply(BigDecimal.valueOf(wsDaily, 8))
                                .setScale(2, RoundingMode.HALF_UP);
                            wsInt = truncSigned(intBd.unscaledValue().longValueExact(), 9);

                            BigDecimal taxBd = BigDecimal.valueOf(wsInt, 2)
                                .multiply(new BigDecimal("0.154"))
                                .setScale(1, RoundingMode.DOWN);
                            wsTax = truncUnsigned(taxBd.unscaledValue().longValueExact(), 6);
                            if (wsTax < 10L) {
                                wsTax = 0L;
                            }
                        }

                        if (applyInterest) {
                            acBal = truncSigned(acBal + wsInt - wsTax * 10L, 11);
                            acLastInt = wsInt;
                            long nextYtd = acYtdInt + wsInt;
                            if (fitsSigned(nextYtd, 7)) {
                                acYtdInt = nextYtd;
                            } else {
                                wsFlag = '*';
                            }
                        }
                    }

                    // 5000-FEES (runs for both normal and 'H' accounts)
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal < 100000L) {
                        wsFee = 750L;
                        if (acBal < wsFee) {
                            wsFee = truncUnsigned(acBal, 7);
                        }
                        acBal = truncSigned(acBal - wsFee, 11);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = truncUnsigned((wsWdCnt - 6L) * 250L, 5);
                        acBal = truncSigned(acBal - wsExcFee, 11);
                    }
                }

                // Write ACCTOUT preserving untouched bytes
                writeSignedOverpunch(acctRec, 20, 11, acBal);
                writeSignedOverpunch(acctRec, 31, 9, acLastInt);
                writeSignedOverpunch(acctRec, 41, 7, acYtdInt);
                acctOut.write(acctRec);

                // Combine fees for report
                wsFee = truncUnsigned(wsFee + wsExcFee, 7);
                writeDetail(acctRec, acNo, acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

                brCnt = (int) truncUnsigned(brCnt + 1, 3);
                gtCnt = (int) truncUnsigned(gtCnt + 1, 5);
                brBal = truncSigned(brBal + acBal, 13);
                gtBal = truncSigned(gtBal + acBal, 13);
                brInt = truncSigned(brInt + wsInt, 11);
                gtInt = truncSigned(gtInt + wsInt, 11);

                acctRec = readRecord(acctIn, ACCT_LEN);
            }

            // Remaining trailing transactions
            while (txnRec != null) {
                writeReject("E1", txnRec);
                txnRec = readRecord(txnIn, TXN_LEN);
            }

            // Always output BRANCH and TOTAL even if ACCTIN was empty
            writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotal("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
            return 0;
        } finally {
            closeFiles();
        }
    }

    private void openFiles(Path dir) throws IOException {
        parmIn = new BufferedInputStream(Files.newInputStream(dir.resolve("PARMIN")));
        rateIn = new BufferedInputStream(Files.newInputStream(dir.resolve("RATEIN")));
        acctIn = new BufferedInputStream(Files.newInputStream(dir.resolve("ACCTIN")));
        txnIn = new BufferedInputStream(Files.newInputStream(dir.resolve("TXNIN")));
        acctOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("ACCTOUT")));
        rejOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("REJOUT")));
        rptOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("RPTOUT")));
    }

    private void closeFiles() throws IOException {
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

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                return off == 0 ? null : null;
            }
            off += n;
        }
        return buf;
    }

    private void parseParm(byte[] rec) {
        prmYyyy = (int) parseUnsignedLong(rec, 0, 4);
        prmMm = (int) parseUnsignedLong(rec, 4, 2);
        prmDd = (int) parseUnsignedLong(rec, 6, 2);
        prmRunDate = prmYyyy * 10000 + prmMm * 100 + prmDd;
        prmFeeSw = rec[8];
    }

    private void writeReject(String code, byte[] txnRec) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        writeZeroPadded(rec, 0, 4, wsRejSeq);
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.write(rec);
    }

    private void writeDetail(
            byte[] acctRec,
            long acNo,
            long acBal,
            long wsInt,
            long wsTax,
            long wsFee,
            long rate,
            byte flag) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        // [0, 8) RD-NO 9(8)
        writeZeroPadded(rec, 0, 8, acNo);
        // [9, 21) RD-NAME X(12) = AC-NAME[0..12]
        System.arraycopy(acctRec, 48, rec, 9, 12);
        // [22, 35) RD-BAL Z,ZZZ,ZZ9.99- (13 bytes)
        String rdBal = padLeft(formatNumber(Math.abs(acBal), 2, 7, true), 12) + (acBal < 0 ? "-" : " ");
        writeAscii(rec, 22, rdBal);
        // [36, 47) RD-INT ZZ,ZZ9.99CR (11 bytes)
        String rdInt = padLeft(formatNumber(Math.abs(wsInt), 2, 5, true), 9) + (wsInt < 0 ? "CR" : "  ");
        writeAscii(rec, 36, rdInt);
        // [48, 55) RD-TAX Z,ZZ9.9 BLANK WHEN ZERO (7 bytes)
        if (wsTax != 0L) {
            String rdTax = padLeft(formatNumber(Math.abs(wsTax), 1, 4, true), 7);
            writeAscii(rec, 48, rdTax);
        }
        // [56, 62) RD-FEE ZZ9.99 BLANK WHEN ZERO (6 bytes)
        if (wsFee != 0L) {
            String rdFee = padLeft(formatNumber(Math.abs(wsFee), 2, 3, false), 6);
            writeAscii(rec, 56, rdFee);
        }
        // [63, 69) RD-RATE 9.9(4) (6 bytes)
        long r = rate % 100000L;
        String rdRate = (r / 10000L) + "." + zeroPad(r % 10000L, 4);
        writeAscii(rec, 63, rdRate);
        // [70, 71) RD-FLAG
        rec[70] = flag;
        // [71, 90) 19 trailing spaces (91st byte truncated)
        rptOut.write(rec);
    }

    private void writeTotal(String label, byte[] branch, int cnt, long bal, long intr) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        // [0, 8) RL-TEXT
        writeAscii(rec, 0, label);
        // [9, 13) RL-BRANCH
        System.arraycopy(branch, 0, rec, 9, 4);
        // [14, 20) RL-CNT ZZ,ZZ9 (6 bytes)
        String rlCnt = padLeft(formatNumber(cnt, 0, 5, true), 6);
        writeAscii(rec, 14, rlCnt);
        // [21, 39) RL-BAL $$,$$$,$$$,$$9.99- (18 bytes)
        String rlBalNum = "$" + formatNumber(Math.abs(bal), 2, 11, true);
        String rlBal = padLeft(rlBalNum, 17) + (bal < 0 ? "-" : " ");
        writeAscii(rec, 21, rlBal);
        // [40, 56) RL-INT -,---,---,--9.99 (16 bytes)
        String rlIntNum = (intr < 0 ? "-" : "") + formatNumber(Math.abs(intr), 2, 9, true);
        String rlInt = padLeft(rlIntNum, 16);
        writeAscii(rec, 40, rlInt);
        // [56, 90) 34 trailing spaces
        rptOut.write(rec);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return dayNo;
    }

    private static long truncSigned(long val, int totalDigits) {
        return val % POW10[totalDigits];
    }

    private static long truncUnsigned(long val, int totalDigits) {
        return Math.abs(val) % POW10[totalDigits];
    }

    private static boolean fitsSigned(long val, int totalDigits) {
        return Math.abs(val) < POW10[totalDigits];
    }

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            byte b = buf[i];
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0L;
        for (int i = off; i < off + len; i++) {
            int d = buf[i] - '0';
            val = val * 10L + d;
        }
        return val;
    }

    private static long parseSignedOverpunch(byte[] buf, int off, int len) {
        long val = 0L;
        for (int i = off; i < off + len - 1; i++) {
            val = val * 10L + (buf[i] - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        int posIdx = POS_OVERPUNCH.indexOf(last);
        if (posIdx >= 0) {
            return val * 10L + posIdx;
        }
        int negIdx = NEG_OVERPUNCH.indexOf(last);
        if (negIdx >= 0) {
            return -(val * 10L + negIdx);
        }
        return val * 10L + (last - '0');
    }

    private static void writeSignedOverpunch(byte[] buf, int off, int len, long value) {
        boolean neg = value < 0;
        long abs = Math.abs(value) % POW10[len];
        for (int i = off + len - 1; i >= off; i--) {
            int d = (int) (abs % 10L);
            abs /= 10L;
            if (i == off + len - 1) {
                buf[i] = (byte) (neg ? NEG_OVERPUNCH.charAt(d) : POS_OVERPUNCH.charAt(d));
            } else {
                buf[i] = (byte) ('0' + d);
            }
        }
    }

    private static void writeZeroPadded(byte[] buf, int off, int len, long value) {
        long abs = Math.abs(value) % POW10[len];
        for (int i = off + len - 1; i >= off; i--) {
            buf[i] = (byte) ('0' + (int) (abs % 10L));
            abs /= 10L;
        }
    }

    private static String zeroPad(long value, int len) {
        char[] c = new char[len];
        long abs = Math.abs(value) % POW10[len];
        for (int i = len - 1; i >= 0; i--) {
            c[i] = (char) ('0' + (int) (abs % 10L));
            abs /= 10L;
        }
        return new String(c);
    }

    private static String formatNumber(long absScaled, int scale, int intDigits, boolean grouping) {
        long clipped = absScaled % POW10[intDigits + scale];
        long fracPart = clipped % POW10[scale];
        long intPart = clipped / POW10[scale];
        String intStr = Long.toString(intPart);
        if (grouping && intStr.length() > 3) {
            StringBuilder sb = new StringBuilder();
            int len = intStr.length();
            for (int i = 0; i < len; i++) {
                if (i > 0 && (len - i) % 3 == 0) {
                    sb.append(',');
                }
                sb.append(intStr.charAt(i));
            }
            intStr = sb.toString();
        }
        if (scale == 0) {
            return intStr;
        }
        return intStr + "." + zeroPad(fracPart, scale);
    }

    private static String padLeft(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        StringBuilder sb = new StringBuilder(width);
        for (int i = s.length(); i < width; i++) {
            sb.append(' ');
        }
        sb.append(s);
        return sb.toString();
    }

    private static void writeAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    private static String asciiString(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }
}
