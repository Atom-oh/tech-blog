import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };
    private static final byte[] LOW_VALUES = new byte[] {0, 0, 0, 0};
    private static final MathContext DIV_MC = new MathContext(34, RoundingMode.DOWN);
    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal THOUSAND = new BigDecimal("1000");
    private static final BigDecimal MAINT_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static class RateEntry {
        String type;
        BigDecimal min;
        BigDecimal rate;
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

            byte[] parmRec = readFixed(parmIn, 20);
            if (parmRec == null) {
                return 12;
            }

            String prmRunDate = ascii(parmRec, 0, 8);
            int prmYyyy = Integer.parseInt(prmRunDate.substring(0, 4));
            int prmMm = Integer.parseInt(prmRunDate.substring(4, 6));
            int prmDd = Integer.parseInt(prmRunDate.substring(6, 8));
            char prmFeeSw = (char) (parmRec[8] & 0xFF);

            int wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            BigDecimal bdYearDays = BigDecimal.valueOf(wsYearDays);
            int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            String wsStartDate = String.format("%04d%02d01", prmYyyy, prmMm);
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            RateEntry[] rates = new RateEntry[12];
            int rateCnt = 0;
            byte[] rateRec;
            while ((rateRec = readFixed(rateIn, 20)) != null) {
                if (rateCnt < 12) {
                    RateEntry e = new RateEntry();
                    e.type = ascii(rateRec, 0, 2);
                    e.min = parseUnsigned(rateRec, 2, 9, 0);
                    e.rate = parseUnsigned(rateRec, 11, 5, 4);
                    rates[rateCnt++] = e;
                }
            }

            byte[] acctRec = readFixed(acctIn, 80);
            byte[] txnRec = readFixed(txnIn, 40);

            long wsPrevNo = 0;
            byte[] wsPrevBranch = LOW_VALUES.clone();
            int rejSeq = 0;

            BigDecimal wsRate = ZERO.setScale(4, RoundingMode.DOWN);

            long brCnt = 0;
            BigDecimal brBal = ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal brInt = ZERO.setScale(2, RoundingMode.DOWN);

            long totCnt = 0;
            BigDecimal totBal = ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal totInt = ZERO.setScale(2, RoundingMode.DOWN);

            while (acctRec != null) {
                long acNo = parseLongDigits(acctRec, 0, 8);
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES)) {
                        writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = ZERO.setScale(2, RoundingMode.DOWN);
                        brInt = ZERO.setScale(2, RoundingMode.DOWN);
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = ascii(acctRec, 8, 2);
                int acOpenYy = (int) parseLongDigits(acctRec, 14, 2);
                int acOpenMm = (int) parseLongDigits(acctRec, 16, 2);
                int acOpenDd = (int) parseLongDigits(acctRec, 18, 2);
                BigDecimal acBal = parseSigned(acctRec, 20, 11, 2);
                BigDecimal acLastInt = parseSigned(acctRec, 31, 9, 2);
                char acStatus = (char) (acctRec[40] & 0xFF);
                BigDecimal acYtdInt = parseSigned(acctRec, 41, 7, 2);
                byte[] acName12 = Arrays.copyOfRange(acctRec, 48, 60);

                BigDecimal wsAccum = ZERO.setScale(2, RoundingMode.DOWN);
                int wsWdCnt = 0;
                BigDecimal wsInt = ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsTax = ZERO.setScale(1, RoundingMode.DOWN);
                BigDecimal wsFee = ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsExcFee = ZERO.setScale(2, RoundingMode.DOWN);
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions before current account
                while (txnRec != null && parseLongDigits(txnRec, 0, 8) < acNo) {
                    rejSeq++;
                    writeRej(rejOut, rejSeq, "E1", txnRec);
                    txnRec = readFixed(txnIn, 40);
                }

                // Matching transactions
                while (txnRec != null && parseLongDigits(txnRec, 0, 8) == acNo) {
                    if (!isNumeric(txnRec, 17, 9)) {
                        rejSeq++;
                        writeRej(rejOut, rejSeq, "E2", txnRec);
                    } else {
                        String txDate = ascii(txnRec, 8, 8);
                        if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
                            rejSeq++;
                            writeRej(rejOut, rejSeq, "E4", txnRec);
                        } else if (acStatus == 'C') {
                            rejSeq++;
                            writeRej(rejOut, rejSeq, "E5", txnRec);
                        } else {
                            int txY = Integer.parseInt(txDate.substring(0, 4));
                            int txM = Integer.parseInt(txDate.substring(4, 6));
                            int txD = Integer.parseInt(txDate.substring(6, 8));
                            int wsTxnDay = dayNumber(txY, txM, txD);
                            int wsDays = wsTxnDay - wsLastDay;
                            wsAccum = truncate(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
                            wsLastDay = wsTxnDay;

                            char txCode = (char) (txnRec[16] & 0xFF);
                            BigDecimal txAmt = parseUnsigned(txnRec, 17, 9, 2);
                            switch (txCode) {
                                case 'D' -> {
                                    BigDecimal newBal = acBal.add(txAmt);
                                    if (newBal.abs().compareTo(MAX_BAL) > 0) {
                                        rejSeq++;
                                        writeRej(rejOut, rejSeq, "E6", txnRec);
                                    } else {
                                        acBal = newBal.setScale(2, RoundingMode.DOWN);
                                    }
                                }
                                case 'W' -> {
                                    acBal = truncate(acBal.subtract(txAmt), 9, 2);
                                    wsWdCnt = (wsWdCnt + 1) % 10;
                                }
                                case 'R' -> {
                                    acBal = truncate(acBal.add(txAmt), 9, 2);
                                    wsWdCnt = (wsWdCnt + 9) % 10;
                                }
                                case 'F' -> {
                                    acBal = truncate(acBal.subtract(txAmt), 9, 2);
                                }
                                default -> {
                                    rejSeq++;
                                    writeRej(rejOut, rejSeq, "E3", txnRec);
                                }
                            }
                        }
                    }
                    txnRec = readFixed(txnIn, 40);
                }

                // Year-start reset
                if (prmMm == 1) {
                    acYtdInt = ZERO.setScale(2, RoundingMode.DOWN);
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = wsRunDay - wsLastDay + 1;
                    wsAccum = truncate(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

                    if (acStatus != 'H') {
                        if (wsAccum.compareTo(ZERO) < 0) {
                            BigDecimal tmp = wsAccum.multiply(RATE_OVERDRAFT).divide(bdYearDays, DIV_MC);
                            wsInt = truncate(tmp, 7, 2);
                            wsTax = ZERO.setScale(1, RoundingMode.DOWN);
                        } else {
                            int spanDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = truncateHalfUp(
                                wsAccum.divide(BigDecimal.valueOf(spanDays), DIV_MC), 9, 0);

                            // 4100-FIND-RATE
                            for (int i = 0; i < rateCnt; i++) {
                                if (rates[i].type.equals(acType) && wsAvg.compareTo(rates[i].min) >= 0) {
                                    wsRate = rates[i].rate;
                                }
                            }

                            // 4200-LOYALTY
                            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = truncate(wsRate.add(RATE_LOYALTY), 1, 4);
                            }

                            BigDecimal wsDaily = truncate(wsRate.divide(bdYearDays, DIV_MC), 1, 8);
                            wsInt = truncateHalfUp(wsAccum.multiply(wsDaily), 7, 2);

                            wsTax = truncate(wsInt.multiply(TAX_RATE), 5, 1).abs();
                            if (wsTax.compareTo(ONE) < 0) {
                                wsTax = ZERO.setScale(1, RoundingMode.DOWN);
                            }
                        }

                        // 4000-POST
                        acBal = truncate(acBal.add(wsInt).subtract(wsTax), 9, 2);
                        acLastInt = wsInt;
                        BigDecimal newYtd = acYtdInt.add(wsInt);
                        if (newYtd.abs().compareTo(MAX_YTD) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = newYtd.setScale(2, RoundingMode.DOWN);
                        }
                    }

                    // 5000-FEES
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(THOUSAND) < 0) {
                        wsFee = MAINT_FEE;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = truncate(acBal.abs(), 5, 2);
                        }
                        acBal = truncate(acBal.subtract(wsFee), 9, 2);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = truncate(BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_UNIT), 3, 2);
                        acBal = truncate(acBal.subtract(wsExcFee), 9, 2);
                    }
                }

                // Write ACCTOUT
                writeSigned(acctRec, 20, 11, 2, acBal);
                writeSigned(acctRec, 31, 9, 2, acLastInt);
                writeSigned(acctRec, 41, 7, 2, acYtdInt);
                acctOut.write(acctRec);

                // Write RPT-DETAIL
                BigDecimal feeSum = truncate(wsFee.add(wsExcFee), 5, 2);
                writeDetail(rptOut, acNo, acName12, acBal, wsInt, wsTax, feeSum, wsRate, wsFlag);

                brCnt++;
                brBal = brBal.add(acBal);
                brInt = brInt.add(wsInt);
                totCnt++;
                totBal = totBal.add(acBal);
                totInt = totInt.add(wsInt);

                acctRec = readFixed(acctIn, 80);
            }

            // Remaining orphan transactions
            while (txnRec != null) {
                rejSeq++;
                writeRej(rejOut, rejSeq, "E1", txnRec);
                txnRec = readFixed(txnIn, 40);
            }

            // Final BRANCH and TOTAL rows
            writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotal(rptOut, "TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), totCnt, totBal, totInt);
        }
        return 0;
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static BigDecimal truncate(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal mod = BigDecimal.TEN.pow(intDigits + scale);
        BigDecimal unscaled = scaled.unscaledValue() != null ? new BigDecimal(scaled.unscaledValue()) : ZERO;
        BigDecimal rem = unscaled.remainder(mod);
        return new BigDecimal(rem.toBigInteger(), scale);
    }

    private static BigDecimal truncateHalfUp(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.HALF_UP);
        BigDecimal mod = BigDecimal.TEN.pow(intDigits + scale);
        BigDecimal unscaled = new BigDecimal(scaled.unscaledValue());
        BigDecimal rem = unscaled.remainder(mod);
        return new BigDecimal(rem.toBigInteger(), scale);
    }

    private static byte[] readFixed(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                if (off == 0) {
                    return null;
                }
                return null;
            }
            off += n;
        }
        return buf;
    }

    private static String ascii(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isNumeric(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseLongDigits(byte[] buf, int off, int len) {
        long v = 0;
        for (int i = 0; i < len; i++) {
            v = v * 10 + ((buf[off + i] & 0xFF) - '0');
        }
        return v;
    }

    private static BigDecimal parseUnsigned(byte[] buf, int off, int len, int scale) {
        String s = ascii(buf, off, len);
        return new BigDecimal(new java.math.BigInteger(s), scale);
    }

    private static BigDecimal parseSigned(byte[] buf, int off, int len, int scale) {
        char[] chars = new char[len];
        for (int i = 0; i < len - 1; i++) {
            chars[i] = (char) (buf[off + i] & 0xFF);
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int digit = -1;
        for (int d = 0; d <= 9; d++) {
            if (last == POS_OVERPUNCH[d]) {
                digit = d;
                neg = false;
                break;
            }
            if (last == NEG_OVERPUNCH[d]) {
                digit = d;
                neg = true;
                break;
            }
        }
        if (digit == -1 && last >= '0' && last <= '9') {
            digit = last - '0';
        }
        chars[len - 1] = (char) ('0' + digit);
        java.math.BigInteger bi = new java.math.BigInteger(new String(chars));
        if (neg && bi.signum() != 0) {
            bi = bi.negate();
        }
        return new BigDecimal(bi, scale);
    }

    private static void writeSigned(byte[] buf, int off, int len, int scale, BigDecimal val) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        String digits = scaled.unscaledValue().abs().toString();
        if (digits.length() > len) {
            digits = digits.substring(digits.length() - len);
        } else if (digits.length() < len) {
            digits = "0".repeat(len - digits.length()) + digits;
        }
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        buf[off + len - 1] = (byte) over;
    }

    private static void writeRej(OutputStream out, int seq, String code, byte[] txnRec) throws IOException {
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seqBytes = String.format("%04d", seq % 10000).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seqBytes, 0, rec, 0, 4);
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        out.write(rec);
    }

    private static void writeDetail(OutputStream out, long acNo, byte[] acName12,
                                    BigDecimal acBal, BigDecimal wsInt, BigDecimal wsTax,
                                    BigDecimal feeSum, BigDecimal wsRate, char wsFlag) throws IOException {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');
        byte[] noBytes = String.format("%08d", acNo).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(noBytes, 0, rec, 0, 8);
        System.arraycopy(acName12, 0, rec, 9, 12);
        putStr(rec, 22, fmtBalDetail(acBal));
        putStr(rec, 36, fmtIntDetail(wsInt));
        putStr(rec, 48, fmtTaxDetail(wsTax));
        putStr(rec, 56, fmtFeeDetail(feeSum));
        putStr(rec, 63, fmtRate(wsRate));
        rec[70] = (byte) wsFlag;
        out.write(rec);
    }

    private static void writeTotal(OutputStream out, String text, byte[] branch,
                                   long cnt, BigDecimal bal, BigDecimal intel) throws IOException {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');
        putStr(rec, 0, text);
        System.arraycopy(branch, 0, rec, 9, 4);
        putStr(rec, 14, fmtCntTotal(cnt));
        putStr(rec, 21, fmtBalTotal(bal));
        putStr(rec, 40, fmtIntTotal(intel));
        out.write(rec);
    }

    private static void putStr(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String fmtBalDetail(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = absDigits(val, 2, 9); // 7 int + 2 dec
        StringBuilder sb = new StringBuilder(13);
        String intPart = d.substring(0, 7);
        String decPart = d.substring(7, 9);
        char[] out = new char[9]; // Z,ZZZ,ZZ9
        int p = 0;
        out[p++] = intPart.charAt(0);
        out[p++] = ',';
        out[p++] = intPart.charAt(1);
        out[p++] = intPart.charAt(2);
        out[p++] = intPart.charAt(3);
        out[p++] = ',';
        out[p++] = intPart.charAt(4);
        out[p++] = intPart.charAt(5);
        out[p] = intPart.charAt(6);
        suppressLeadingZeros(out, 8);
        sb.append(out).append('.').append(decPart).append(neg ? '-' : ' ');
        return sb.toString();
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String fmtIntDetail(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = absDigits(val, 2, 7); // 5 int + 2 dec
        String intPart = d.substring(0, 5);
        String decPart = d.substring(5, 7);
        char[] out = new char[6]; // ZZ,ZZ9
        out[0] = intPart.charAt(0);
        out[1] = intPart.charAt(1);
        out[2] = ',';
        out[3] = intPart.charAt(2);
        out[4] = intPart.charAt(3);
        out[5] = intPart.charAt(4);
        suppressLeadingZeros(out, 5);
        return new String(out) + '.' + decPart + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String fmtTaxDetail(BigDecimal val) {
        if (val.signum() == 0) {
            return "       ";
        }
        String d = absDigits(val, 1, 5); // 4 int + 1 dec
        String intPart = d.substring(0, 4);
        String decPart = d.substring(4, 5);
        char[] out = new char[5]; // Z,ZZ9
        out[0] = intPart.charAt(0);
        out[1] = ',';
        out[2] = intPart.charAt(1);
        out[3] = intPart.charAt(2);
        out[4] = intPart.charAt(3);
        suppressLeadingZeros(out, 4);
        return new String(out) + '.' + decPart;
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String fmtFeeDetail(BigDecimal val) {
        if (val.signum() == 0) {
            return "      ";
        }
        String d = absDigits(val, 2, 5); // 3 int + 2 dec
        String intPart = d.substring(0, 3);
        String decPart = d.substring(3, 5);
        char[] out = intPart.toCharArray();
        suppressLeadingZeros(out, 2);
        return new String(out) + '.' + decPart;
    }

    // 9.9(4) (6 chars)
    private static String fmtRate(BigDecimal val) {
        String d = absDigits(val, 4, 5); // 1 int + 4 dec
        return d.substring(0, 1) + '.' + d.substring(1, 5);
    }

    // ZZ,ZZ9 (6 chars)
    private static String fmtCntTotal(long cnt) {
        String s = String.format("%05d", Math.abs(cnt) % 100000);
        char[] out = new char[6];
        out[0] = s.charAt(0);
        out[1] = s.charAt(1);
        out[2] = ',';
        out[3] = s.charAt(2);
        out[4] = s.charAt(3);
        out[5] = s.charAt(4);
        suppressLeadingZeros(out, 5);
        return new String(out);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String fmtBalTotal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = absDigits(val, 2, 13); // 11 int + 2 dec
        String intPart = d.substring(0, 11);
        String decPart = d.substring(11, 13);
        char[] out = new char[14]; // $$,$$$,$$$,$$9
        int p = 0;
        out[p++] = intPart.charAt(0);
        out[p++] = intPart.charAt(1);
        out[p++] = ',';
        out[p++] = intPart.charAt(2);
        out[p++] = intPart.charAt(3);
        out[p++] = intPart.charAt(4);
        out[p++] = ',';
        out[p++] = intPart.charAt(5);
        out[p++] = intPart.charAt(6);
        out[p++] = intPart.charAt(7);
        out[p++] = ',';
        out[p++] = intPart.charAt(8);
        out[p++] = intPart.charAt(9);
        out[p] = intPart.charAt(10);
        // Floating '$'
        int firstNonZero = -1;
        for (int i = 0; i < 13; i++) {
            if (out[i] == ',') {
                continue;
            }
            if (out[i] != '0') {
                firstNonZero = i;
                break;
            }
        }
        int floatPos = (firstNonZero == -1) ? 12 : firstNonZero - 1;
        for (int i = 0; i < floatPos; i++) {
            out[i] = ' ';
        }
        out[floatPos] = '$';
        return new String(out) + '.' + decPart + (neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String fmtIntTotal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = absDigits(val, 2, 12); // 10 int + 2 dec
        String intPart = d.substring(0, 10);
        String decPart = d.substring(10, 12);
        char[] out = new char[13]; // -,---,---,--9
        int p = 0;
        out[p++] = intPart.charAt(0);
        out[p++] = ',';
        out[p++] = intPart.charAt(1);
        out[p++] = intPart.charAt(2);
        out[p++] = intPart.charAt(3);
        out[p++] = ',';
        out[p++] = intPart.charAt(4);
        out[p++] = intPart.charAt(5);
        out[p++] = intPart.charAt(6);
        out[p++] = ',';
        out[p++] = intPart.charAt(7);
        out[p++] = intPart.charAt(8);
        out[p] = intPart.charAt(9);
        // First non-zero digit among positions 0..11 (position 12 is always kept)
        int firstNonZero = -1;
        for (int i = 0; i < 12; i++) {
            if (out[i] == ',') {
                continue;
            }
            if (out[i] != '0') {
                firstNonZero = i;
                break;
            }
        }
        int stop = (firstNonZero == -1) ? 12 : firstNonZero;
        for (int i = 0; i < stop; i++) {
            out[i] = ' ';
        }
        if (neg && stop > 0) {
            out[stop - 1] = '-';
        }
        return new String(out) + '.' + decPart;
    }

    private static void suppressLeadingZeros(char[] out, int lastSuppressIdx) {
        for (int i = 0; i < lastSuppressIdx; i++) {
            if (out[i] == '0' || out[i] == ',') {
                out[i] = ' ';
            } else {
                break;
            }
        }
    }

    private static String absDigits(BigDecimal val, int scale, int totalDigits) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        String s = scaled.unscaledValue().abs().toString();
        if (s.length() > totalDigits) {
            return s.substring(s.length() - totalDigits);
        }
        if (s.length() < totalDigits) {
            return "0".repeat(totalDigits - s.length()) + s;
        }
        return s;
    }
}
