import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_LAST_INT = new BigDecimal("9999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal MAX_ACCUM = new BigDecimal("999999999999.99");
    private static final BigDecimal MAX_RATE = new BigDecimal("9.9999");
    private static final BigDecimal MAX_DAILY = new BigDecimal("9.99999999");
    private static final BigDecimal MAX_TAX = new BigDecimal("99999.9");
    private static final BigDecimal MAX_FEE = new BigDecimal("99999.99");
    private static final BigDecimal MAX_EXC_FEE = new BigDecimal("999.99");

    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_MIN_BAL = new BigDecimal("1000.00");
    private static final BigDecimal CK_BASE_FEE = new BigDecimal("7.50");
    private static final BigDecimal SV_EXC_FEE_PER_WD = new BigDecimal("2.50");

    private static final byte[] LOW_VALUES_4 = {0, 0, 0, 0};

    private static final class RateEntry {
        final String type;
        final long minBal;
        final BigDecimal rate;

        RateEntry(String type, long minBal, BigDecimal rate) {
            this.type = type;
            this.minBal = minBal;
            this.rate = rate;
        }
    }

    private final Path dir;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private int rejSeq = 0;

    private Intpost(Path dir) {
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
        try (InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
             InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
             InputStream acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream txnIn = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream aOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream rjOut = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream rpOut = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            this.acctOut = aOut;
            this.rejOut = rjOut;
            this.rptOut = rpOut;

            byte[] parmBuf = new byte[20];
            if (!readRecord(parmIn, parmBuf)) {
                return 12;
            }
            int prmYyyy = parseUnsignedInt(parmBuf, 0, 4);
            int prmMm = parseUnsignedInt(parmBuf, 4, 2);
            int prmDd = parseUnsignedInt(parmBuf, 6, 2);
            int prmRunDate = prmYyyy * 10000 + prmMm * 100 + prmDd;
            byte prmFeeSw = parmBuf[8];

            RateEntry[] rateTable = new RateEntry[12];
            int rateCnt = 0;
            byte[] rateBuf = new byte[20];
            while (readRecord(rateIn, rateBuf)) {
                if (rateCnt < 12) {
                    String rType = ascii(rateBuf, 0, 2);
                    long rMin = parseUnsignedLong(rateBuf, 2, 9);
                    BigDecimal rRate = parseUnsignedDecimal(rateBuf, 11, 5, 4);
                    rateTable[rateCnt++] = new RateEntry(rType, rMin, rRate);
                }
            }

            int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            int wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            int wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            long wsPrevNo = 0;
            byte[] wsPrevBranch = LOW_VALUES_4.clone();
            BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);

            int brCnt = 0;
            BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            int gtCnt = 0;
            BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            byte[] txnBuf = new byte[40];
            boolean hasTxn = readRecord(txnIn, txnBuf);

            byte[] acctBuf = new byte[80];
            while (readRecord(acctIn, acctBuf)) {
                long acNo = parseUnsignedLong(acctBuf, 0, 8);
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = new byte[4];
                System.arraycopy(acctBuf, 10, acBranch, 0, 4);
                if (!bytesEqual(acBranch, wsPrevBranch)) {
                    if (!bytesEqual(wsPrevBranch, LOW_VALUES_4)) {
                        writeTotalRow("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = ascii(acctBuf, 8, 2);
                int acOpenYy = parseUnsignedInt(acctBuf, 14, 2);
                int acOpenMm = parseUnsignedInt(acctBuf, 16, 2);
                int acOpenDd = parseUnsignedInt(acctBuf, 18, 2);
                BigDecimal acBal = parseSignedDecimal(acctBuf, 20, 11, 2);
                BigDecimal acLastInt = parseSignedDecimal(acctBuf, 31, 9, 2);
                byte acStatus = acctBuf[40];
                BigDecimal acYtdInt = parseSignedDecimal(acctBuf, 41, 7, 2);
                byte[] acName12 = new byte[12];
                System.arraycopy(acctBuf, 48, acName12, 0, 12);

                BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                int wsWdCnt = 0;
                BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                byte wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan txns with TX-NO < AC-NO
                while (hasTxn && parseUnsignedLong(txnBuf, 0, 8) < acNo) {
                    writeReject("E1", txnBuf);
                    hasTxn = readRecord(txnIn, txnBuf);
                }

                // Matching txns with TX-NO == AC-NO
                while (hasTxn && parseUnsignedLong(txnBuf, 0, 8) == acNo) {
                    if (!isUnsignedNumeric(txnBuf, 17, 9)) {
                        writeReject("E2", txnBuf);
                    } else {
                        int txYyyy = parseUnsignedInt(txnBuf, 8, 4);
                        int txMm = parseUnsignedInt(txnBuf, 12, 2);
                        int txDd = parseUnsignedInt(txnBuf, 14, 2);
                        int txDate = txYyyy * 10000 + txMm * 100 + txDd;
                        if (txDate < wsStartDate || txDate > prmRunDate) {
                            writeReject("E4", txnBuf);
                        } else if (acStatus == 'C') {
                            writeReject("E5", txnBuf);
                        } else {
                            int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                            int wsDays = wsTxnDay - wsLastDay;
                            wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 2, MAX_ACCUM);
                            wsLastDay = wsTxnDay;

                            byte txCode = txnBuf[16];
                            BigDecimal txAmt = parseUnsignedDecimal(txnBuf, 17, 9, 2);
                            if (txCode == 'D') {
                                BigDecimal newBal = acBal.add(txAmt);
                                if (newBal.abs().compareTo(MAX_BAL) > 0) {
                                    writeReject("E6", txnBuf);
                                } else {
                                    acBal = newBal.setScale(2, RoundingMode.DOWN);
                                }
                            } else if (txCode == 'W') {
                                acBal = truncSigned(acBal.subtract(txAmt), 2, MAX_BAL);
                                wsWdCnt = (wsWdCnt + 1) % 10;
                            } else if (txCode == 'R') {
                                acBal = truncSigned(acBal.add(txAmt), 2, MAX_BAL);
                                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                            } else if (txCode == 'F') {
                                acBal = truncSigned(acBal.subtract(txAmt), 2, MAX_BAL);
                            } else {
                                writeReject("E3", txnBuf);
                            }
                        }
                    }
                    hasTxn = readRecord(txnIn, txnBuf);
                }

                // Rule 3.5: Reset YTD interest in January (after txns, before closed check)
                if (prmMm == 1) {
                    acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = wsRunDay - wsLastDay + 1;
                    wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 2, MAX_ACCUM);

                    if (acStatus != 'H') {
                        if (wsAccum.signum() < 0) {
                            BigDecimal raw = wsAccum.multiply(OVERDRAFT_RATE)
                                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                            wsInt = truncSigned(raw, 2, MAX_LAST_INT);
                        } else {
                            int spanDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvgBd = wsAccum.divide(BigDecimal.valueOf(spanDays), 0, RoundingMode.HALF_UP);
                            long wsAvg = wsAvgBd.longValue();

                            // 4100-FIND-RATE
                            for (int i = 0; i < rateCnt; i++) {
                                RateEntry re = rateTable[i];
                                if (re.type.equals(acType) && wsAvg >= re.minBal) {
                                    wsRate = re.rate;
                                }
                            }

                            // 4200-LOYALTY
                            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = truncUnsigned(wsRate.add(LOYALTY_BONUS), 4, MAX_RATE);
                            }

                            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                            wsDaily = truncUnsigned(wsDaily, 8, MAX_DAILY);

                            BigDecimal rawInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                            wsInt = truncSigned(rawInt, 2, MAX_LAST_INT);

                            BigDecimal rawTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                            wsTax = truncUnsigned(rawTax, 1, MAX_TAX);
                            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                            }
                        }

                        // 4000-POST
                        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 2, MAX_BAL);
                        acLastInt = truncSigned(wsInt, 2, MAX_LAST_INT);
                        BigDecimal newYtd = acYtdInt.add(wsInt);
                        if (newYtd.abs().compareTo(MAX_YTD_INT) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = newYtd.setScale(2, RoundingMode.DOWN);
                        }
                    }

                    // 5000-FEES
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(CK_MIN_BAL) < 0) {
                        wsFee = CK_BASE_FEE;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = truncUnsigned(acBal.abs(), 2, MAX_FEE);
                        }
                        acBal = truncSigned(acBal.subtract(wsFee), 2, MAX_BAL);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = truncUnsigned(
                                SV_EXC_FEE_PER_WD.multiply(BigDecimal.valueOf(wsWdCnt - 6)),
                                2, MAX_EXC_FEE);
                        acBal = truncSigned(acBal.subtract(wsExcFee), 2, MAX_BAL);
                    }
                }

                // Write updated ACCTOUT
                writeSignedDecimal(acctBuf, 20, 11, acBal);
                writeSignedDecimal(acctBuf, 31, 9, acLastInt);
                writeSignedDecimal(acctBuf, 41, 7, acYtdInt);
                acctOut.write(acctBuf);

                // Combine fee for report
                wsFee = truncUnsigned(wsFee.add(wsExcFee), 2, MAX_FEE);

                writeDetailRow(acNo, acName12, acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

                brCnt++;
                brBal = brBal.add(acBal);
                brInt = brInt.add(wsInt);

                gtCnt++;
                gtBal = gtBal.add(acBal);
                gtInt = gtInt.add(wsInt);
            }

            // Remaining orphan transactions
            while (hasTxn) {
                writeReject("E1", txnBuf);
                hasTxn = readRecord(txnIn, txnBuf);
            }

            // Final BRANCH and TOTAL rows
            writeTotalRow("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotalRow("TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), gtCnt, gtBal, gtInt);
            return 0;
        }
    }

    private void writeReject(String code, byte[] txnBuf) throws IOException {
        rejSeq++;
        byte[] out = new byte[50];
        String seqStr = String.format("%04d", rejSeq % 10000);
        writeAscii(out, 0, seqStr);
        writeAscii(out, 4, code);
        System.arraycopy(txnBuf, 0, out, 6, 40);
        for (int i = 46; i < 50; i++) out[i] = ' ';
        rejOut.write(out);
    }

    private void writeDetailRow(long acNo, byte[] acName12, BigDecimal bal, BigDecimal interest,
                                BigDecimal tax, BigDecimal fee, BigDecimal rate, byte flag) throws IOException {
        byte[] out = new byte[90];
        for (int i = 0; i < 90; i++) out[i] = ' ';
        writeAscii(out, 0, String.format("%08d", acNo));
        System.arraycopy(acName12, 0, out, 9, 12);
        writeAscii(out, 22, formatBal(bal));
        writeAscii(out, 36, formatInt(interest));
        writeAscii(out, 48, formatTax(tax));
        writeAscii(out, 56, formatFee(fee));
        writeAscii(out, 63, formatRate(rate));
        out[70] = flag;
        rptOut.write(out);
    }

    private void writeTotalRow(String text8, byte[] branch4, int cnt, BigDecimal bal, BigDecimal interest)
            throws IOException {
        byte[] out = new byte[90];
        for (int i = 0; i < 90; i++) out[i] = ' ';
        writeAscii(out, 0, text8);
        System.arraycopy(branch4, 0, out, 9, 4);
        writeAscii(out, 14, formatCnt(cnt));
        writeAscii(out, 21, formatTotalBal(bal));
        writeAscii(out, 40, formatTotalInt(interest));
        rptOut.write(out);
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = String.format("%,.2f", val.abs());
        return String.format("%12s%c", num, neg ? '-' : ' ');
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = String.format("%,.2f", val.abs());
        return String.format("%9s%s", num, neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal val) {
        if (val.signum() == 0) return "       ";
        String num = String.format("%,.1f", val.abs());
        return String.format("%7s", num);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal val) {
        if (val.signum() == 0) return "      ";
        String num = String.format("%.2f", val.abs());
        return String.format("%6s", num);
    }

    // 9.9(4) (6 chars)
    private static String formatRate(BigDecimal val) {
        return String.format("%.4f", val.abs());
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        return String.format("%,6d", cnt);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = "$" + String.format("%,.2f", val.abs());
        return String.format("%17s%c", num, neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = (neg ? "-" : "") + String.format("%,.2f", val.abs());
        return String.format("%16s", num);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int dayno = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            dayno -= 1;
        }
        return dayno;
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

    private static boolean bytesEqual(byte[] a, byte[] b) {
        if (a.length != b.length) return false;
        for (int i = 0; i < a.length; i++) {
            if (a[i] != b[i]) return false;
        }
        return true;
    }

    private static String ascii(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static void writeAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    private static boolean isUnsignedNumeric(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            byte b = buf[off + i];
            if (b < '0' || b > '9') return false;
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] buf, int off, int len) {
        int v = 0;
        for (int i = 0; i < len; i++) {
            v = v * 10 + (buf[off + i] - '0');
        }
        return v;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long v = 0;
        for (int i = 0; i < len; i++) {
            v = v * 10 + (buf[off + i] - '0');
        }
        return v;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long v = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(v, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        long v = 0;
        for (int i = 0; i < len - 1; i++) {
            v = v * 10 + (buf[off + i] - '0');
        }
        int last = buf[off + len - 1] & 0xFF;
        boolean neg = false;
        int digit;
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
            throw new IllegalArgumentException("Invalid EBCDIC signed byte: " + last);
        }
        v = v * 10 + digit;
        if (neg) v = -v;
        return BigDecimal.valueOf(v, scale);
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().movePointRight(val.scale()).longValue();
        int lastDigit = (int) (unscaled % 10);
        unscaled /= 10;
        for (int i = len - 2; i >= 0; i--) {
            buf[off + i] = (byte) ('0' + (unscaled % 10));
            unscaled /= 10;
        }
        byte overpunch;
        if (!neg) {
            overpunch = (lastDigit == 0) ? (byte) '{' : (byte) ('A' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? (byte) '}' : (byte) ('J' + lastDigit - 1);
        }
        buf[off + len - 1] = overpunch;
    }

    private static BigDecimal truncSigned(BigDecimal val, int scale, BigDecimal maxAbs) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal mod = maxAbs.add(BigDecimal.ONE.movePointLeft(scale));
        if (scaled.abs().compareTo(maxAbs) > 0) {
            BigDecimal rem = scaled.abs().remainder(mod);
            scaled = scaled.signum() < 0 ? rem.negate() : rem;
        }
        return scaled.setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int scale, BigDecimal maxAbs) {
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN);
        BigDecimal mod = maxAbs.add(BigDecimal.ONE.movePointLeft(scale));
        if (scaled.compareTo(maxAbs) > 0) {
            scaled = scaled.remainder(mod);
        }
        return scaled.setScale(scale, RoundingMode.DOWN);
    }
}
