import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final BigDecimal BD_018 = new BigDecimal("0.18");
    private static final BigDecimal BD_0154 = new BigDecimal("0.154");
    private static final BigDecimal BD_00015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_1 = BigDecimal.ONE;
    private static final BigDecimal BD_1000 = new BigDecimal("1000");
    private static final BigDecimal BD_750 = new BigDecimal("7.50");
    private static final BigDecimal BD_250 = new BigDecimal("2.50");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MIN_BAL = new BigDecimal("-999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal MIN_YTD = new BigDecimal("-99999.99");

    private static final class RecordReader {
        private final byte[] data;
        private final int recLen;
        private int pos = 0;

        RecordReader(Path path, int recLen) throws IOException {
            this.data = Files.exists(path) ? Files.readAllBytes(path) : new byte[0];
            this.recLen = recLen;
        }

        byte[] read() {
            if (pos + recLen > data.length) {
                return null;
            }
            byte[] rec = Arrays.copyOfRange(data, pos, pos + recLen);
            pos += recLen;
            return rec;
        }
    }

    private static final class RecordWriter {
        private final java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();

        void write(byte[] rec) {
            out.write(rec, 0, rec.length);
        }

        void writeLatin1(String s) {
            byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
            out.write(b, 0, b.length);
        }

        void flushTo(Path path) throws IOException {
            Files.write(path, out.toByteArray());
        }
    }

    private static final class RateEnt {
        final String type;
        final long min;
        final BigDecimal rate;

        RateEnt(String type, long min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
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

    private static boolean isLeapRemZero(int yyyy) {
        return (yyyy % 4) == 0;
    }

    private static String ascii(byte[] rec, int off, int len) {
        return new String(rec, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isNumericUnsigned(byte[] rec, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = rec[i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsigned(byte[] rec, int off, int len) {
        long v = 0;
        for (int i = off; i < off + len; i++) {
            int b = rec[i] & 0xFF;
            v = v * 10 + (b - '0');
        }
        return v;
    }

    private static BigDecimal parseUnsignedScaled(byte[] rec, int off, int len, int scale) {
        long unscaled = parseUnsigned(rec, off, len);
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static BigDecimal parseSignedEbcdic(byte[] rec, int off, int len, int scale) {
        long unscaled = 0;
        boolean neg = false;
        for (int i = off; i < off + len - 1; i++) {
            int b = rec[i] & 0xFF;
            unscaled = unscaled * 10 + (b - '0');
        }
        int last = rec[off + len - 1] & 0xFF;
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
            digit = 0;
        }
        unscaled = unscaled * 10 + digit;
        if (neg) {
            unscaled = -unscaled;
        }
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static void writeSignedEbcdic(byte[] rec, int off, int len, BigDecimal val, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        long unscaled = scaled.unscaledValue().longValue();
        boolean neg = unscaled < 0;
        if (neg) {
            unscaled = -unscaled;
        }
        long mod = 1;
        for (int i = 0; i < len; i++) {
            mod *= 10;
        }
        unscaled %= mod;
        int lastDigit = (int) (unscaled % 10);
        unscaled /= 10;
        for (int i = off + len - 2; i >= off; i--) {
            rec[i] = (byte) ('0' + (int) (unscaled % 10));
            unscaled /= 10;
        }
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        rec[off + len - 1] = (byte) overpunch;
    }

    private static String formatPic9(long val, int width) {
        String s = Long.toString(Math.abs(val));
        if (s.length() > width) {
            s = s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static String padRight(String s, int width) {
        if (s.length() >= width) {
            return s.substring(0, width);
        }
        return s + " ".repeat(width - s.length());
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 1000000000L;
        long whole = unscaled / 100;
        int frac = (int) (unscaled % 100);
        String w = String.format("%d", whole);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < w.length(); i++) {
            if (i > 0 && (w.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(w.charAt(i));
        }
        String res = String.format("%s.%02d%c", sb, frac, neg ? '-' : ' ');
        if (res.length() < 13) {
            res = " ".repeat(13 - res.length()) + res;
        }
        return res;
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 10000000L;
        long whole = unscaled / 100;
        int frac = (int) (unscaled % 100);
        String w = String.format("%d", whole);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < w.length(); i++) {
            if (i > 0 && (w.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(w.charAt(i));
        }
        String res = String.format("%s.%02d%s", sb, frac, neg ? "CR" : "  ");
        if (res.length() < 11) {
            res = " ".repeat(11 - res.length()) + res;
        }
        return res;
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(1, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 100000L;
        if (unscaled == 0) {
            return "       ";
        }
        long whole = unscaled / 10;
        int frac = (int) (unscaled % 10);
        String w = String.format("%d", whole);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < w.length(); i++) {
            if (i > 0 && (w.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(w.charAt(i));
        }
        String res = String.format("%s.%d", sb, frac);
        if (res.length() < 7) {
            res = " ".repeat(7 - res.length()) + res;
        }
        return res;
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 100000L;
        if (unscaled == 0) {
            return "      ";
        }
        long whole = unscaled / 100;
        int frac = (int) (unscaled % 100);
        String res = String.format("%d.%02d", whole, frac);
        if (res.length() < 6) {
            res = " ".repeat(6 - res.length()) + res;
        }
        return res;
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(4, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 100000L;
        return String.format("%d.%04d", unscaled / 10000, unscaled % 10000);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(long val) {
        long v = Math.abs(val) % 100000L;
        String w = String.format("%d", v);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < w.length(); i++) {
            if (i > 0 && (w.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(w.charAt(i));
        }
        String res = sb.toString();
        if (res.length() < 6) {
            res = " ".repeat(6 - res.length()) + res;
        }
        return res;
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 10000000000000L;
        long whole = unscaled / 100;
        int frac = (int) (unscaled % 100);
        String w = String.format("%d", whole);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < w.length(); i++) {
            if (i > 0 && (w.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(w.charAt(i));
        }
        String res = String.format("$%s.%02d%c", sb, frac, neg ? '-' : ' ');
        if (res.length() < 18) {
            res = " ".repeat(18 - res.length()) + res;
        }
        return res;
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue() % 100000000000L;
        long whole = unscaled / 100;
        int frac = (int) (unscaled % 100);
        String w = String.format("%d", whole);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < w.length(); i++) {
            if (i > 0 && (w.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(w.charAt(i));
        }
        String res = String.format("%s%s.%02d", neg ? "-" : "", sb, frac);
        if (res.length() < 16) {
            res = " ".repeat(16 - res.length()) + res;
        }
        return res;
    }

    private static String formatTotalLine(String text, String branch, long cnt, BigDecimal bal, BigDecimal intl) {
        return padRight(text, 8) + " "
                + padRight(branch, 4) + " "
                + formatCnt(cnt) + " "
                + formatTotalBal(bal) + " "
                + formatTotalInt(intl)
                + " ".repeat(34);
    }

    private static void writeReject(RecordWriter rejOut, int rejSeq, String code, byte[] txnRec) {
        String prefix = formatPic9(rejSeq, 4) + padRight(code, 2);
        byte[] out = new byte[50];
        Arrays.fill(out, (byte) ' ');
        byte[] pb = prefix.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(pb, 0, out, 0, 6);
        System.arraycopy(txnRec, 0, out, 6, 40);
        rejOut.write(out);
    }

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        RecordReader parmIn = new RecordReader(dir.resolve("PARMIN"), 20);
        RecordReader rateIn = new RecordReader(dir.resolve("RATEIN"), 20);
        RecordReader acctIn = new RecordReader(dir.resolve("ACCTIN"), 80);
        RecordReader txnIn = new RecordReader(dir.resolve("TXNIN"), 40);

        RecordWriter acctOut = new RecordWriter();
        RecordWriter rejOut = new RecordWriter();
        RecordWriter rptOut = new RecordWriter();

        byte[] parmRec = parmIn.read();
        if (parmRec == null) {
            acctOut.flushTo(dir.resolve("ACCTOUT"));
            rejOut.flushTo(dir.resolve("REJOUT"));
            rptOut.flushTo(dir.resolve("RPTOUT"));
            System.exit(12);
        }

        long prmRunDate = parseUnsigned(parmRec, 0, 8);
        int prmYyyy = (int) parseUnsigned(parmRec, 0, 4);
        int prmMm = (int) parseUnsigned(parmRec, 4, 2);
        int prmDd = (int) parseUnsigned(parmRec, 6, 2);
        String prmFeeSw = ascii(parmRec, 8, 1);

        RateEnt[] rates = new RateEnt[12];
        int rateCnt = 0;
        byte[] rateRec;
        while ((rateRec = rateIn.read()) != null) {
            if (rateCnt < 12) {
                rates[rateCnt++] = new RateEnt(
                        ascii(rateRec, 0, 2),
                        parseUnsigned(rateRec, 2, 9),
                        parseUnsignedScaled(rateRec, 11, 5, 4));
            }
        }

        int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        int wsYearDays = isLeapRemZero(prmYyyy) ? 366 : 365;
        long wsStartDate = prmYyyy * 10000L + prmMm * 100L + 1L;
        int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        long wsPrevNo = 0;
        String wsPrevBranch = null; // LOW-VALUES
        BigDecimal wsRate = BigDecimal.ZERO; // NOT reset per account (preserves COBOL bug)
        int wsRejSeq = 0;

        long brCnt = 0, gtCnt = 0;
        BigDecimal brBal = BigDecimal.ZERO, brInt = BigDecimal.ZERO;
        BigDecimal gtBal = BigDecimal.ZERO, gtInt = BigDecimal.ZERO;

        byte[] acctRec = acctIn.read();
        byte[] txnRec = txnIn.read();

        while (acctRec != null) {
            long acNo = parseUnsigned(acctRec, 0, 8);
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acNo);
                acctOut.flushTo(dir.resolve("ACCTOUT"));
                rejOut.flushTo(dir.resolve("REJOUT"));
                rptOut.flushTo(dir.resolve("RPTOUT"));
                System.exit(16);
            }
            wsPrevNo = acNo;

            String acBranch = ascii(acctRec, 10, 4);
            if (wsPrevBranch == null || !acBranch.equals(wsPrevBranch)) {
                if (wsPrevBranch != null) {
                    rptOut.writeLatin1(formatTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt));
                    brCnt = 0;
                    brBal = BigDecimal.ZERO;
                    brInt = BigDecimal.ZERO;
                }
                wsPrevBranch = acBranch;
            }

            String acType = ascii(acctRec, 8, 2);
            int acOpenYy = (int) parseUnsigned(acctRec, 14, 2);
            int acOpenMm = (int) parseUnsigned(acctRec, 16, 2);
            int acOpenDd = (int) parseUnsigned(acctRec, 18, 2);
            BigDecimal acBal = parseSignedEbcdic(acctRec, 20, 11, 2);
            BigDecimal acLastInt = parseSignedEbcdic(acctRec, 31, 9, 2);
            String acStatus = ascii(acctRec, 40, 1);
            BigDecimal acYtdInt = parseSignedEbcdic(acctRec, 41, 7, 2);
            String acName = ascii(acctRec, 48, 20);

            BigDecimal wsAccum = BigDecimal.ZERO;
            int wsWdCnt = 0;
            BigDecimal wsInt = BigDecimal.ZERO;
            BigDecimal wsTax = BigDecimal.ZERO;
            BigDecimal wsFee = BigDecimal.ZERO;
            BigDecimal wsExcFee = BigDecimal.ZERO;
            String wsFlag = " ";
            int wsLastDay = wsStartDay;

            // 2500-ORPHAN until TXN-EOF or TX-NO >= AC-NO
            while (txnRec != null && parseUnsigned(txnRec, 0, 8) < acNo) {
                wsRejSeq = (wsRejSeq + 1) % 10000;
                writeReject(rejOut, wsRejSeq, "E1", txnRec);
                txnRec = txnIn.read();
            }

            // 3000-TXN until TXN-EOF or TX-NO != AC-NO
            while (txnRec != null && parseUnsigned(txnRec, 0, 8) == acNo) {
                String wsRejCode = "  ";
                if (!isNumericUnsigned(txnRec, 17, 9)) {
                    wsRejCode = "E2";
                } else {
                    long txDate = parseUnsigned(txnRec, 8, 8);
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        wsRejCode = "E4";
                    } else if ("C".equals(acStatus)) {
                        wsRejCode = "E5";
                    } else {
                        int txYyyy = (int) parseUnsigned(txnRec, 8, 4);
                        int txMm = (int) parseUnsigned(txnRec, 12, 2);
                        int txDd = (int) parseUnsigned(txnRec, 14, 2);
                        int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                        int wsDays = wsTxnDay - wsLastDay;
                        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
                        wsLastDay = wsTxnDay;
                        String txCode = ascii(txnRec, 16, 1);
                        BigDecimal txAmt = parseUnsignedScaled(txnRec, 17, 9, 2);
                        switch (txCode) {
                            case "D": {
                                BigDecimal newBal = acBal.add(txAmt);
                                if (newBal.compareTo(MAX_BAL) > 0 || newBal.compareTo(MIN_BAL) < 0) {
                                    wsRejCode = "E6";
                                } else {
                                    acBal = newBal;
                                }
                                break;
                            }
                            case "W":
                                acBal = acBal.subtract(txAmt);
                                wsWdCnt = (wsWdCnt + 1) % 10;
                                break;
                            case "R":
                                acBal = acBal.add(txAmt);
                                wsWdCnt = (wsWdCnt - 1 + 10) % 10;
                                break;
                            case "F":
                                acBal = acBal.subtract(txAmt);
                                break;
                            default:
                                wsRejCode = "E3";
                                break;
                        }
                    }
                }
                if (!"  ".equals(wsRejCode)) {
                    wsRejSeq = (wsRejSeq + 1) % 10000;
                    writeReject(rejOut, wsRejSeq, wsRejCode, txnRec);
                }
                txnRec = txnIn.read();
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO;
            }

            if (!"C".equals(acStatus)) {
                // 4000-INTEREST
                int wsDays = wsRunDay - wsLastDay + 1;
                wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
                if (!"H".equals(acStatus)) {
                    if (wsAccum.signum() < 0) {
                        wsInt = wsAccum.multiply(BD_018)
                                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                    } else {
                        int periodDays = wsRunDay - wsStartDay + 1;
                        BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP);
                        long avgLong = wsAvg.longValue();
                        for (int i = 0; i < rateCnt; i++) {
                            if (rates[i].type.equals(acType) && avgLong >= rates[i].min) {
                                wsRate = rates[i].rate;
                            }
                        }
                        // 4200-LOYALTY
                        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                        int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                        int wsAge = wsRunDay - wsOpenDay;
                        if ("SV".equals(acType) && wsAge > 1095) {
                            wsRate = wsRate.add(BD_00015);
                        }
                        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                        wsTax = wsInt.multiply(BD_0154).setScale(1, RoundingMode.DOWN);
                        if (wsTax.compareTo(BD_1) < 0) {
                            wsTax = BigDecimal.ZERO;
                        }
                    }
                    // 4000-POST
                    acBal = acBal.add(wsInt).subtract(wsTax);
                    acLastInt = wsInt;
                    BigDecimal newYtd = acYtdInt.add(wsInt);
                    if (newYtd.compareTo(MAX_YTD) > 0 || newYtd.compareTo(MIN_YTD) < 0) {
                        wsFlag = "*";
                    } else {
                        acYtdInt = newYtd;
                    }
                }

                // 5000-FEES
                if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(BD_1000) < 0) {
                    wsFee = BD_750;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = acBal;
                    }
                    acBal = acBal.subtract(wsFee);
                }
                if ("SV".equals(acType) && wsWdCnt > 6) {
                    wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_250);
                    acBal = acBal.subtract(wsExcFee);
                }
            }

            // 2000-WRITE
            writeSignedEbcdic(acctRec, 20, 11, acBal, 2);
            writeSignedEbcdic(acctRec, 31, 9, acLastInt, 2);
            writeSignedEbcdic(acctRec, 41, 7, acYtdInt, 2);
            acctOut.write(acctRec);

            BigDecimal totalFee = wsFee.add(wsExcFee);
            String detail = formatPic9(acNo, 8) + " "
                    + padRight(acName, 12) + " "
                    + formatBal(acBal) + " "
                    + formatInt(wsInt) + " "
                    + formatTax(wsTax) + " "
                    + formatFee(totalFee) + " "
                    + formatRate(wsRate) + " "
                    + wsFlag
                    + " ".repeat(19);
            rptOut.writeLatin1(detail);

            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            acctRec = acctIn.read();
        }

        // Remaining orphan transactions
        while (txnRec != null) {
            wsRejSeq = (wsRejSeq + 1) % 10000;
            writeReject(rejOut, wsRejSeq, "E1", txnRec);
            txnRec = txnIn.read();
        }

        // Final branch total & grand total
        rptOut.writeLatin1(formatTotalLine("BRANCH", wsPrevBranch == null ? "" : wsPrevBranch, brCnt, brBal, brInt));
        rptOut.writeLatin1(formatTotalLine("TOTAL", "", gtCnt, gtBal, gtInt));

        acctOut.flushTo(dir.resolve("ACCTOUT"));
        rejOut.flushTo(dir.resolve("REJOUT"));
        rptOut.flushTo(dir.resolve("RPTOUT"));
    }
}
