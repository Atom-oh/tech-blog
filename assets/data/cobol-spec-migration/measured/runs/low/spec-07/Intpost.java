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

    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final BigDecimal BD_ZERO = BigDecimal.ZERO;
    private static final BigDecimal BD_1000 = new BigDecimal("1000");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_2_50 = new BigDecimal("2.50");
    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_1 = BigDecimal.ONE;

    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");

    private static final byte[] LOW_VALUES = new byte[]{0, 0, 0, 0};

    private static class RateEnt {
        final byte[] type;
        final long min;
        final BigDecimal rate;

        RateEnt(byte[] type, long min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    private static class DayResult {
        int dayno;
        int rem;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java Intpost <dir>");
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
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

            byte[] parmRec = readRec(parmIn, 20);
            if (parmRec == null) {
                return 12;
            }

            int prmRunDate = (int) parseUnsigned(parmRec, 0, 8);
            int prmYyyy = (int) parseUnsigned(parmRec, 0, 4);
            int prmMm = (int) parseUnsigned(parmRec, 4, 2);
            int prmDd = (int) parseUnsigned(parmRec, 6, 2);
            byte prmFeeSw = parmRec[8];

            RateEnt[] rates = new RateEnt[12];
            int rateCnt = 0;
            while (true) {
                byte[] rateRec = readRec(rateIn, 20);
                if (rateRec == null) {
                    break;
                }
                if (rateCnt < 12) {
                    byte[] rType = Arrays.copyOfRange(rateRec, 0, 2);
                    long rMin = parseUnsigned(rateRec, 2, 9);
                    BigDecimal rRate = parseUnsignedDec(rateRec, 11, 5, 4);
                    rates[rateCnt++] = new RateEnt(rType, rMin, rRate);
                }
            }

            DayResult runDayRes = dayNumber(prmYyyy, prmMm, prmDd);
            int wsRunDay = runDayRes.dayno;
            int wsYearDays = (runDayRes.rem == 0) ? 366 : 365;
            int wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1).dayno;

            byte[] acctRec = readRec(acctIn, 80);
            byte[] txnRec = readRec(txnIn, 40);

            long wsPrevNo = 0;
            byte[] wsPrevBranch = Arrays.copyOf(LOW_VALUES, 4);
            BigDecimal wsRate = new BigDecimal("0.0000");
            int wsRejSeq = 0;

            long brCnt = 0;
            BigDecimal brBal = new BigDecimal("0.00");
            BigDecimal brInt = new BigDecimal("0.00");
            long gtCnt = 0;
            BigDecimal gtBal = new BigDecimal("0.00");
            BigDecimal gtInt = new BigDecimal("0.00");

            while (acctRec != null) {
                long acNo = parseUnsigned(acctRec, 0, 8);
                if (acNo <= wsPrevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acNo);
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acType = Arrays.copyOfRange(acctRec, 8, 10);
                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                int acOpenYy = (int) parseUnsigned(acctRec, 14, 2);
                int acOpenMm = (int) parseUnsigned(acctRec, 16, 2);
                int acOpenDd = (int) parseUnsigned(acctRec, 18, 2);
                BigDecimal acBal = parseSignedDec(acctRec, 20, 11, 2);
                BigDecimal acLastInt = parseSignedDec(acctRec, 31, 9, 2);
                byte acStatus = acctRec[40];
                BigDecimal acYtdInt = parseSignedDec(acctRec, 41, 7, 2);
                byte[] acName = Arrays.copyOfRange(acctRec, 48, 68);

                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES)) {
                        writeTotal(rptOut, "BRANCH", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = new BigDecimal("0.00");
                        brInt = new BigDecimal("0.00");
                    }
                    wsPrevBranch = Arrays.copyOf(acBranch, 4);
                }

                BigDecimal wsAccum = new BigDecimal("0.00");
                int wsWdCnt = 0;
                BigDecimal wsInt = new BigDecimal("0.00");
                BigDecimal wsTax = new BigDecimal("0.0");
                BigDecimal wsFee = new BigDecimal("0.00");
                BigDecimal wsExcFee = new BigDecimal("0.00");
                byte wsFlag = ' ';
                int wsLastDay = wsStartDay;

                while (txnRec != null && parseUnsigned(txnRec, 0, 8) < acNo) {
                    wsRejSeq = writeReject(rejOut, wsRejSeq, "E1", txnRec);
                    txnRec = readRec(txnIn, 40);
                }

                while (txnRec != null && parseUnsigned(txnRec, 0, 8) == acNo) {
                    String rejCode = null;
                    if (!isAllDigits(txnRec, 17, 9)) {
                        rejCode = "E2";
                    } else {
                        int txDate = (int) parseUnsigned(txnRec, 8, 8);
                        if (txDate < wsStartDate || txDate > prmRunDate) {
                            rejCode = "E4";
                        } else if (acStatus == 'C') {
                            rejCode = "E5";
                        } else {
                            int txYyyy = txDate / 10000;
                            int txMm = (txDate / 100) % 100;
                            int txDd = txDate % 100;
                            int wsTxnDay = dayNumber(txYyyy, txMm, txDd).dayno;
                            int wsDays = wsTxnDay - wsLastDay;
                            wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
                            wsLastDay = wsTxnDay;

                            byte txCode = txnRec[16];
                            BigDecimal txAmt = parseUnsignedDec(txnRec, 17, 9, 2);
                            switch (txCode) {
                                case 'D': {
                                    BigDecimal next = acBal.add(txAmt);
                                    if (next.abs().compareTo(MAX_BAL) > 0) {
                                        rejCode = "E6";
                                    } else {
                                        acBal = next.setScale(2, RoundingMode.DOWN);
                                    }
                                    break;
                                }
                                case 'W':
                                    acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                                    wsWdCnt = Math.abs(wsWdCnt + 1) % 10;
                                    break;
                                case 'R':
                                    acBal = truncSigned(acBal.add(txAmt), 9, 2);
                                    wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                    break;
                                case 'F':
                                    acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                                    break;
                                default:
                                    rejCode = "E3";
                                    break;
                            }
                        }
                    }

                    if (rejCode != null) {
                        wsRejSeq = writeReject(rejOut, wsRejSeq, rejCode, txnRec);
                    }
                    txnRec = readRec(txnIn, 40);
                }

                if (prmMm == 1) {
                    acYtdInt = new BigDecimal("0.00");
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = wsRunDay - wsLastDay + 1;
                    wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
                    if (acStatus != 'H') {
                        if (wsAccum.compareTo(BD_ZERO) < 0) {
                            wsInt = truncSigned(
                                wsAccum.multiply(BD_0_18).divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                                7, 2);
                        } else {
                            wsDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = truncSigned(
                                wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP),
                                9, 0);
                            long avgVal = wsAvg.longValue();
                            for (int i = 0; i < rateCnt; i++) {
                                if (Arrays.equals(rates[i].type, acType) && avgVal >= rates[i].min) {
                                    wsRate = rates[i].rate;
                                }
                            }
                            // 4200-LOYALTY
                            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd).dayno;
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType[0] == 'S' && acType[1] == 'V' && wsAge > 1095) {
                                wsRate = truncUnsigned(wsRate.add(BD_0_0015), 1, 4);
                            }
                            BigDecimal wsDaily = truncUnsigned(
                                wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN),
                                1, 8);
                            wsInt = truncSigned(
                                wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                                7, 2);
                            wsTax = truncUnsigned(
                                wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN),
                                5, 1);
                            if (wsTax.compareTo(BD_1) < 0) {
                                wsTax = new BigDecimal("0.0");
                            }
                        }
                        // 4000-POST
                        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
                        acLastInt = wsInt;
                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
                        }
                    }

                    // 5000-FEES
                    if (acType[0] == 'C' && acType[1] == 'K' && prmFeeSw == 'Y'
                        && acBal.compareTo(BD_1000) < 0) {
                        wsFee = BD_7_50;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = truncUnsigned(acBal.abs(), 5, 2);
                        }
                        acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
                    }
                    if (acType[0] == 'S' && acType[1] == 'V' && wsWdCnt > 6) {
                        wsExcFee = truncUnsigned(
                            BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50),
                            3, 2);
                        acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
                    }
                }

                // Write ACCTOUT
                encodeSignedDec(acctRec, 20, 11, 2, acBal);
                encodeSignedDec(acctRec, 31, 9, 2, acLastInt);
                encodeSignedDec(acctRec, 41, 7, 2, acYtdInt);
                acctOut.write(acctRec);

                // Write RPTOUT detail
                BigDecimal totalFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);
                writeDetail(rptOut, acNo, acName, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                brCnt = (brCnt + 1) % 1000;
                gtCnt = (gtCnt + 1) % 100000;
                brBal = truncSigned(brBal.add(acBal), 11, 2);
                gtBal = truncSigned(gtBal.add(acBal), 11, 2);
                brInt = truncSigned(brInt.add(wsInt), 9, 2);
                gtInt = truncSigned(gtInt.add(wsInt), 9, 2);

                acctRec = readRec(acctIn, 80);
            }

            while (txnRec != null) {
                wsRejSeq = writeReject(rejOut, wsRejSeq, "E1", txnRec);
                txnRec = readRec(txnIn, 40);
            }

            writeTotal(rptOut, "BRANCH", wsPrevBranch, brCnt, brBal, brInt);
            writeTotal(rptOut, "TOTAL", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
        }
        return 0;
    }

    private static byte[] readRec(InputStream in, int len) throws IOException {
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

    private static DayResult dayNumber(int yyyy, int mm, int dd) {
        DayResult r = new DayResult();
        int quot = yyyy / 4;
        r.rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm] + dd;
        if (r.rem == 0 && mm < 3) {
            dayno--;
        }
        r.dayno = dayno;
        return r;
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
            int b = buf[i] & 0xFF;
            int d = (b >= '0' && b <= '9') ? (b - '0') : 0;
            val = val * 10 + d;
        }
        return val;
    }

    private static BigDecimal parseUnsignedDec(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
            char c = (b >= '0' && b <= '9') ? (char) b : '0';
            sb.append(c);
        }
        return new BigDecimal(new BigInteger(sb.toString()), scale);
    }

    private static BigDecimal parseSignedDec(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        boolean neg = false;
        for (int i = off; i < off + len - 1; i++) {
            int b = buf[i] & 0xFF;
            sb.append((b >= '0' && b <= '9') ? (char) b : '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        int digit = 0;
        if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else {
            for (int d = 0; d < 10; d++) {
                if (last == POS_OVERPUNCH[d]) {
                    digit = d;
                    break;
                }
                if (last == NEG_OVERPUNCH[d]) {
                    digit = d;
                    neg = true;
                    break;
                }
            }
        }
        sb.append((char) ('0' + digit));
        BigInteger bi = new BigInteger(sb.toString());
        if (neg) {
            bi = bi.negate();
        }
        return new BigDecimal(bi, scale);
    }

    private static void encodeSignedDec(byte[] buf, int off, int len, int scale, BigDecimal val) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        BigInteger bi = scaled.unscaledValue().abs();
        BigInteger mod = BigInteger.TEN.pow(len);
        bi = bi.mod(mod);
        String digits = bi.toString();
        int pad = len - digits.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < digits.length(); i++) {
            buf[off + pad + i] = (byte) digits.charAt(i);
        }
        int lastDigit = buf[off + len - 1] - '0';
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static BigDecimal truncSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger bi = scaled.unscaledValue();
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        bi = bi.remainder(mod);
        return new BigDecimal(bi, scale);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        BigInteger bi = scaled.unscaledValue();
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        bi = bi.remainder(mod);
        return new BigDecimal(bi, scale);
    }

    private static int writeReject(OutputStream rejOut, int seq, String code, byte[] txnRec) throws IOException {
        seq = (seq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        String seqStr = String.format("%04d", seq);
        for (int i = 0; i < 4; i++) {
            rec[i] = (byte) seqStr.charAt(i);
        }
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.write(rec);
        return seq;
    }

    private static void writeDetail(OutputStream rptOut, long acNo, byte[] acName,
                                    BigDecimal acBal, BigDecimal wsInt, BigDecimal wsTax,
                                    BigDecimal wsFee, BigDecimal wsRate, byte wsFlag) throws IOException {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');
        String sNo = String.format("%08d", acNo);
        putAscii(rec, 0, sNo);
        System.arraycopy(acName, 0, rec, 9, 12);
        putAscii(rec, 22, fmtBal(acBal));
        putAscii(rec, 36, fmtInt(wsInt));
        putAscii(rec, 48, fmtTax(wsTax));
        putAscii(rec, 56, fmtFee(wsFee));
        putAscii(rec, 63, fmtRate(wsRate));
        rec[70] = wsFlag;
        rptOut.write(rec);
    }

    private static void writeTotal(OutputStream rptOut, String label, byte[] branch,
                                   long cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');
        putAscii(rec, 0, label);
        System.arraycopy(branch, 0, rec, 9, 4);
        putAscii(rec, 14, fmtCnt(cnt));
        putAscii(rec, 21, fmtTotalBal(bal));
        putAscii(rec, 40, fmtTotalInt(intl));
        rptOut.write(rec);
    }

    private static void putAscii(byte[] dst, int off, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(b, 0, dst, off, b.length);
    }

    // Z,ZZZ,ZZ9.99-  (length 13)
    private static String fmtBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = v.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 3) {
            d = "0" + d;
        }
        String intPart = d.substring(0, d.length() - 2);
        String decPart = d.substring(d.length() - 2);
        StringBuilder sb = new StringBuilder();
        int len = intPart.length();
        for (int i = 0; i < len; i++) {
            sb.append(intPart.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        String core = sb.toString() + "." + decPart + (neg ? "-" : " ");
        return String.format("%13s", core);
    }

    // ZZ,ZZ9.99CR  (length 11)
    private static String fmtInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = v.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 3) {
            d = "0" + d;
        }
        String intPart = d.substring(0, d.length() - 2);
        String decPart = d.substring(d.length() - 2);
        StringBuilder sb = new StringBuilder();
        int len = intPart.length();
        for (int i = 0; i < len; i++) {
            sb.append(intPart.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        String core = sb.toString() + "." + decPart + (neg ? "CR" : "  ");
        return String.format("%11s", core);
    }

    // Z,ZZ9.9 BLANK WHEN ZERO  (length 7)
    private static String fmtTax(BigDecimal v) {
        if (v.signum() == 0) {
            return "       ";
        }
        String d = v.abs().setScale(1, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 2) {
            d = "0" + d;
        }
        String intPart = d.substring(0, d.length() - 1);
        String decPart = d.substring(d.length() - 1);
        StringBuilder sb = new StringBuilder();
        int len = intPart.length();
        for (int i = 0; i < len; i++) {
            sb.append(intPart.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        String core = sb.toString() + "." + decPart;
        return String.format("%7s", core);
    }

    // ZZ9.99 BLANK WHEN ZERO  (length 6)
    private static String fmtFee(BigDecimal v) {
        if (v.signum() == 0) {
            return "      ";
        }
        String d = v.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 3) {
            d = "0" + d;
        }
        String intPart = d.substring(0, d.length() - 2);
        String decPart = d.substring(d.length() - 2);
        String core = intPart + "." + decPart;
        return String.format("%6s", core);
    }

    // 9.9(4)  (length 6)
    private static String fmtRate(BigDecimal v) {
        String d = v.abs().setScale(4, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 5) {
            d = "0" + d;
        }
        return d.charAt(0) + "." + d.substring(1, 5);
    }

    // ZZ,ZZ9  (length 6)
    private static String fmtCnt(long cnt) {
        String s = Long.toString(cnt);
        StringBuilder sb = new StringBuilder();
        int len = s.length();
        for (int i = 0; i < len; i++) {
            sb.append(s.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        return String.format("%6s", sb.toString());
    }

    // $$,$$$,$$$,$$9.99-  (length 18)
    private static String fmtTotalBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = v.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 3) {
            d = "0" + d;
        }
        String intPart = d.substring(0, d.length() - 2);
        String decPart = d.substring(d.length() - 2);
        StringBuilder sb = new StringBuilder();
        int len = intPart.length();
        for (int i = 0; i < len; i++) {
            sb.append(intPart.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        String core = "$" + sb.toString() + "." + decPart + (neg ? "-" : " ");
        return String.format("%18s", core);
    }

    // -,---,---,--9.99  (length 16)
    private static String fmtTotalInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = v.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        while (d.length() < 3) {
            d = "0" + d;
        }
        String intPart = d.substring(0, d.length() - 2);
        String decPart = d.substring(d.length() - 2);
        StringBuilder sb = new StringBuilder();
        int len = intPart.length();
        for (int i = 0; i < len; i++) {
            sb.append(intPart.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        String core = (neg ? "-" : "") + sb.toString() + "." + decPart;
        return String.format("%16s", core);
    }
}
