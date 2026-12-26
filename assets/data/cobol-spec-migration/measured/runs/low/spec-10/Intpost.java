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
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal THOUSAND = new BigDecimal("1000");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");

    private static final BigInteger POW10_11 = BigInteger.TEN.pow(11);
    private static final BigInteger POW10_9 = BigInteger.TEN.pow(9);
    private static final BigInteger POW10_7 = BigInteger.TEN.pow(7);
    private static final BigInteger POW10_6 = BigInteger.TEN.pow(6);
    private static final BigInteger POW10_5 = BigInteger.TEN.pow(5);
    private static final BigInteger POW10_13 = BigInteger.TEN.pow(13);

    private static final byte[] LOW_VALUES_4 = {0, 0, 0, 0};

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static class RateEnt {
        String type;
        long min;
        BigDecimal rate;
    }

    private final RateEnt[] rates = new RateEnt[12];
    private int rateCnt = 0;

    private long prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private char prmFeeSw;

    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = LOW_VALUES_4.clone();
    private long wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;

    private int wsWdCnt = 0;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = new BigDecimal("0.00");
    private BigDecimal wsInt = new BigDecimal("0.00");
    private BigDecimal wsTax = new BigDecimal("0.0");
    private BigDecimal wsFee = new BigDecimal("0.00");
    private BigDecimal wsExcFee = new BigDecimal("0.00");
    private char wsFlag = ' ';
    private int wsRejSeq = 0;

    private int brCnt = 0;
    private BigDecimal brBal = new BigDecimal("0.00");
    private BigDecimal brInt = new BigDecimal("0.00");
    private int gtCnt = 0;
    private BigDecimal gtBal = new BigDecimal("0.00");
    private BigDecimal gtInt = new BigDecimal("0.00");

    private byte[] acctBuf = new byte[ACCT_LEN];
    private boolean acctEof = false;
    private byte[] txnBuf = new byte[TXN_LEN];
    private boolean txnEof = false;

    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        try (InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
             InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
             InputStream acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream txnIn = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream rptOut = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            byte[] parmBuf = new byte[PARM_LEN];
            if (!readRecord(parmIn, parmBuf)) {
                return 12;
            }
            prmRunDate = parseUnsignedLong(parmBuf, 0, 8);
            prmYyyy = (int) parseUnsignedLong(parmBuf, 0, 4);
            prmMm = (int) parseUnsignedLong(parmBuf, 4, 2);
            prmFeeSw = (char) (parmBuf[8] & 0xFF);

            byte[] rateBuf = new byte[RATE_LEN];
            while (readRecord(rateIn, rateBuf)) {
                if (rateCnt < 12) {
                    RateEnt ent = new RateEnt();
                    ent.type = new String(rateBuf, 0, 2, StandardCharsets.ISO_8859_1);
                    ent.min = parseUnsignedLong(rateBuf, 2, 9);
                    ent.rate = parseUnsignedDecimal(rateBuf, 11, 5, 4);
                    rates[rateCnt++] = ent;
                }
            }

            int[] dayRes = dayNumber(prmYyyy, prmMm, (int) parseUnsignedLong(parmBuf, 6, 2));
            wsRunDay = dayRes[0];
            wsYearDays = (dayRes[1] == 0) ? 366 : 365;
            wsStartDate = (prmRunDate / 100) * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

            acctEof = !readRecord(acctIn, acctBuf);
            txnEof = !readRecord(txnIn, txnBuf);

            while (!acctEof) {
                long acNo = parseUnsignedLong(acctBuf, 0, 8);
                if (acNo <= wsPrevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acNo));
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctBuf, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES_4)) {
                        writeBranchTotal(rptOut);
                    }
                    wsPrevBranch = acBranch;
                }

                wsAccum = new BigDecimal("0.00");
                wsWdCnt = 0;
                wsInt = new BigDecimal("0.00");
                wsTax = new BigDecimal("0.0");
                wsFee = new BigDecimal("0.00");
                wsExcFee = new BigDecimal("0.00");
                wsFlag = ' ';
                wsLastDay = wsStartDay;

                String acType = new String(acctBuf, 8, 2, StandardCharsets.ISO_8859_1);
                int openYy = (int) parseUnsignedLong(acctBuf, 14, 2);
                int openMm = (int) parseUnsignedLong(acctBuf, 16, 2);
                int openDd = (int) parseUnsignedLong(acctBuf, 18, 2);
                BigDecimal acBal = parseSignedEbcdic(acctBuf, 20, 11, 2);
                BigDecimal acLastInt = parseSignedEbcdic(acctBuf, 31, 9, 2);
                char acStatus = (char) (acctBuf[40] & 0xFF);
                BigDecimal acYtdInt = parseSignedEbcdic(acctBuf, 41, 7, 2);
                byte[] acName12 = Arrays.copyOfRange(acctBuf, 48, 60);

                while (!txnEof && parseUnsignedLong(txnBuf, 0, 8) < acNo) {
                    writeReject(rejOut, "E1");
                    txnEof = !readRecord(txnIn, txnBuf);
                }

                while (!txnEof && parseUnsignedLong(txnBuf, 0, 8) == acNo) {
                    acBal = processTxn(rejOut, acStatus, acBal);
                    txnEof = !readRecord(txnIn, txnBuf);
                }

                if (prmMm == 1) {
                    acYtdInt = new BigDecimal("0.00");
                }

                if (acStatus != 'C') {
                    BigDecimal[] postRes = calcInterest(acType, openYy, openMm, openDd, acStatus, acBal, acLastInt, acYtdInt);
                    acBal = postRes[0];
                    acLastInt = postRes[1];
                    acYtdInt = postRes[2];
                    acBal = applyFees(acType, acBal);
                }

                writeSignedEbcdic(acctBuf, 20, 11, 2, acBal);
                writeSignedEbcdic(acctBuf, 31, 9, 2, acLastInt);
                writeSignedEbcdic(acctBuf, 41, 7, 2, acYtdInt);
                acctOut.write(acctBuf);

                wsFee = truncateUnsigned(wsFee.add(wsExcFee), 2, POW10_7);
                writeDetail(rptOut, acNo, acName12, acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

                brCnt = (brCnt + 1) % 1000;
                gtCnt = (gtCnt + 1) % 100000;
                brBal = truncateSigned(brBal.add(acBal), 2, POW10_13);
                gtBal = truncateSigned(gtBal.add(acBal), 2, POW10_13);
                brInt = truncateSigned(brInt.add(wsInt), 2, POW10_11);
                gtInt = truncateSigned(gtInt.add(wsInt), 2, POW10_11);

                acctEof = !readRecord(acctIn, acctBuf);
            }

            while (!txnEof) {
                writeReject(rejOut, "E1");
                txnEof = !readRecord(txnIn, txnBuf);
            }

            writeBranchTotal(rptOut);
            writeTotalLine(rptOut, "TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), gtCnt, gtBal, gtInt);
            return 0;
        }
    }

    private BigDecimal processTxn(OutputStream rejOut, char acStatus, BigDecimal acBal) throws IOException {
        if (!isAllDigits(txnBuf, 17, 9)) {
            writeReject(rejOut, "E2");
            return acBal;
        }
        long txDate = parseUnsignedLong(txnBuf, 8, 8);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            writeReject(rejOut, "E4");
            return acBal;
        }
        if (acStatus == 'C') {
            writeReject(rejOut, "E5");
            return acBal;
        }
        int txY = (int) (txDate / 10000);
        int txM = (int) ((txDate / 100) % 100);
        int txD = (int) (txDate % 100);
        int wsTxnDay = dayNumber(txY, txM, txD)[0];
        int wsDays = (wsTxnDay - wsLastDay) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        char txCode = (char) (txnBuf[16] & 0xFF);
        BigDecimal txAmt = parseUnsignedDecimal(txnBuf, 17, 9, 2);
        String rejCode = null;
        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    rejCode = "E6";
                } else {
                    acBal = next;
                }
            }
            case 'W' -> {
                acBal = truncateSigned(acBal.subtract(txAmt), 2, POW10_11);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = truncateSigned(acBal.add(txAmt), 2, POW10_11);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = truncateSigned(acBal.subtract(txAmt), 2, POW10_11);
            default -> rejCode = "E3";
        }
        if (rejCode != null) {
            writeReject(rejOut, rejCode);
        }
        return acBal;
    }

    private BigDecimal[] calcInterest(String acType, int openYy, int openMm, int openDd,
                                      char acStatus, BigDecimal acBal, BigDecimal acLastInt,
                                      BigDecimal acYtdInt) {
        int wsDays = (wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        if (acStatus == 'H') {
            return new BigDecimal[]{acBal, acLastInt, acYtdInt};
        }
        BigDecimal yearDays = BigDecimal.valueOf(wsYearDays);
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(OVERDRAFT_RATE).divide(yearDays, 2, RoundingMode.DOWN);
        } else {
            int monthDays = (wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP);
            wsAvg = truncateSigned(wsAvg, 0, POW10_9);
            long avgLong = wsAvg.longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (rates[i].type.equals(acType) && avgLong >= rates[i].min) {
                    wsRate = rates[i].rate;
                }
            }
            int openYyyy = (openYy < 50) ? (2000 + openYy) : (1900 + openYy);
            int openDay = dayNumber(openYyyy, openMm, openDd)[0];
            int age = wsRunDay - openDay;
            if ("SV".equals(acType) && age > 1095) {
                wsRate = truncateUnsigned(wsRate.add(LOYALTY_BONUS), 4, POW10_5);
            }
            BigDecimal wsDaily = wsRate.divide(yearDays, 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncateSigned(wsInt, 2, POW10_9);
            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
            wsTax = truncateUnsigned(wsTax, 1, POW10_6);
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = new BigDecimal("0.0");
            }
        }
        acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 2, POW10_11);
        acLastInt = truncateSigned(wsInt, 2, POW10_9);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
        return new BigDecimal[]{acBal, acLastInt, acYtdInt};
    }

    private BigDecimal applyFees(String acType, BigDecimal acBal) {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(THOUSAND) < 0) {
            wsFee = CK_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncateUnsigned(acBal.abs(), 2, POW10_7);
            }
            acBal = truncateSigned(acBal.subtract(wsFee), 2, POW10_11);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncateUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_UNIT), 2, POW10_5);
            acBal = truncateSigned(acBal.subtract(wsExcFee), 2, POW10_11);
        }
        return acBal;
    }

    private void writeReject(OutputStream rejOut, String code) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        byte[] seq = String.format("%04d", wsRejSeq).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seq, 0, rec, 0, 4);
        byte[] codeB = code.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(codeB, 0, rec, 4, 2);
        System.arraycopy(txnBuf, 0, rec, 6, TXN_LEN);
        rejOut.write(rec);
    }

    private void writeDetail(OutputStream rptOut, long acNo, byte[] acName12, BigDecimal acBal,
                             BigDecimal wsInt, BigDecimal wsTax, BigDecimal wsFee,
                             BigDecimal wsRate, char wsFlag) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');
        copyAscii(rec, 0, String.format("%08d", acNo));
        System.arraycopy(acName12, 0, rec, 9, 12);
        copyAscii(rec, 22, formatRdBal(acBal));
        copyAscii(rec, 36, formatRdInt(wsInt));
        copyAscii(rec, 48, formatRdTax(wsTax));
        copyAscii(rec, 56, formatRdFee(wsFee));
        copyAscii(rec, 63, formatRdRate(wsRate));
        rec[70] = (byte) wsFlag;
        rptOut.write(rec);
    }

    private void writeBranchTotal(OutputStream rptOut) throws IOException {
        writeTotalLine(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = new BigDecimal("0.00");
        brInt = new BigDecimal("0.00");
    }

    private void writeTotalLine(OutputStream rptOut, String text, byte[] branch,
                                int cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');
        copyAscii(rec, 0, text);
        System.arraycopy(branch, 0, rec, 9, 4);
        copyAscii(rec, 14, formatRlCnt(cnt));
        copyAscii(rec, 21, formatRlBal(bal));
        copyAscii(rec, 40, formatRlInt(intl));
        rptOut.write(rec);
    }

    private static String formatRdBal(BigDecimal v) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String s = String.format("%,12.2f", abs);
        if (s.length() > 12) s = s.substring(s.length() - 12);
        return s + (neg ? "-" : " ");
    }

    private static String formatRdInt(BigDecimal v) {
        // ZZ,ZZ9.99CR (11 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String s = String.format("%,9.2f", abs);
        if (s.length() > 9) s = s.substring(s.length() - 9);
        return s + (neg ? "CR" : "  ");
    }

    private static String formatRdTax(BigDecimal v) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (v.signum() == 0) return "       ";
        BigDecimal abs = v.abs().setScale(1, RoundingMode.DOWN);
        String s = String.format("%,7.1f", abs);
        if (s.length() > 7) s = s.substring(s.length() - 7);
        return s;
    }

    private static String formatRdFee(BigDecimal v) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (v.signum() == 0) return "      ";
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String s = String.format("%6.2f", abs);
        if (s.length() > 6) s = s.substring(s.length() - 6);
        return s;
    }

    private static String formatRdRate(BigDecimal v) {
        // 9.9(4) (6 chars)
        BigDecimal abs = v.abs().setScale(4, RoundingMode.DOWN);
        String s = String.format("%6.4f", abs);
        if (s.length() > 6) s = s.substring(s.length() - 6);
        return s;
    }

    private static String formatRlCnt(int cnt) {
        // ZZ,ZZ9 (6 chars)
        String s = String.format("%,6d", cnt);
        if (s.length() > 6) s = s.substring(s.length() - 6);
        return s;
    }

    private static String formatRlBal(BigDecimal v) {
        // $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String num = String.format("$%,.2f", abs);
        if (num.length() > 17) num = num.substring(num.length() - 17);
        StringBuilder sb = new StringBuilder(18);
        for (int i = 0; i < 17 - num.length(); i++) sb.append(' ');
        sb.append(num);
        sb.append(neg ? '-' : ' ');
        return sb.toString();
    }

    private static String formatRlInt(BigDecimal v) {
        // -,---,---,--9.99 (16 chars, floating '-')
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String num = (neg ? "-" : "") + String.format("%,.2f", abs);
        if (num.length() > 16) num = num.substring(num.length() - 16);
        StringBuilder sb = new StringBuilder(16);
        for (int i = 0; i < 16 - num.length(); i++) sb.append(' ');
        sb.append(num);
        return sb.toString();
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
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
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') return false;
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            val = val * 10 + ((buf[off + i] & 0xFF) - '0');
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        String s = new String(buf, off, len, StandardCharsets.ISO_8859_1);
        return new BigDecimal(new BigInteger(s), scale);
    }

    private static BigDecimal parseSignedEbcdic(byte[] buf, int off, int len, int scale) {
        StringBuilder digits = new StringBuilder(len);
        for (int i = 0; i < len - 1; i++) {
            digits.append((char) (buf[off + i] & 0xFF));
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int pIdx = POS_OVERPUNCH.indexOf(last);
        int nIdx = NEG_OVERPUNCH.indexOf(last);
        if (pIdx >= 0) {
            digits.append((char) ('0' + pIdx));
        } else if (nIdx >= 0) {
            digits.append((char) ('0' + nIdx));
            neg = true;
        } else {
            digits.append(last);
        }
        BigInteger bi = new BigInteger(digits.toString());
        if (neg && bi.signum() != 0) {
            bi = bi.negate();
        }
        return new BigDecimal(bi, scale);
    }

    private static void writeSignedEbcdic(byte[] buf, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigInteger unscaled = val.setScale(scale, RoundingMode.DOWN).unscaledValue().abs();
        String s = unscaled.toString();
        if (s.length() > len) {
            s = s.substring(s.length() - len);
        }
        int pad = len - s.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < s.length(); i++) {
            buf[off + pad + i] = (byte) s.charAt(i);
        }
        int lastDigit = (buf[off + len - 1] & 0xFF) - '0';
        char over = neg ? NEG_OVERPUNCH.charAt(lastDigit) : POS_OVERPUNCH.charAt(lastDigit);
        buf[off + len - 1] = (byte) over;
    }

    private static BigDecimal truncateSigned(BigDecimal v, int scale, BigInteger mod) {
        BigInteger unscaled = v.setScale(scale, RoundingMode.DOWN).unscaledValue();
        BigInteger rem = unscaled.abs().remainder(mod);
        if (unscaled.signum() < 0 && rem.signum() != 0) {
            rem = rem.negate();
        }
        return new BigDecimal(rem, scale);
    }

    private static BigDecimal truncateUnsigned(BigDecimal v, int scale, BigInteger mod) {
        BigInteger unscaled = v.setScale(scale, RoundingMode.DOWN).unscaledValue().abs();
        return new BigDecimal(unscaled.remainder(mod), scale);
    }

    private static void copyAscii(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) s.charAt(i);
        }
    }
}
