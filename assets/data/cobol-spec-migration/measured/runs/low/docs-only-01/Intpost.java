import java.io.IOException;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.DecimalFormat;
import java.text.DecimalFormatSymbols;
import java.util.Locale;

public class Intpost {

    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal FEE_CK = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXC_UNIT = new BigDecimal("2.50");
    private static final BigDecimal BAL_MIN_CK = new BigDecimal("1000.00");

    private static class RateEntry {
        final String type;
        final BigDecimal min;
        final BigDecimal rate;

        RateEntry(String type, BigDecimal min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);

        byte[] parmBytes = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateBytes = Files.readAllBytes(dir.resolve("RATEIN"));
        byte[] acctBytes = Files.readAllBytes(dir.resolve("ACCTIN"));
        byte[] txnBytes = Files.readAllBytes(dir.resolve("TXNIN"));

        try (OutputStream acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream rptOut = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            // R2-02: empty PARMIN -> RC=12
            if (parmBytes.length < 20) {
                acctOut.flush();
                rejOut.flush();
                rptOut.flush();
                System.exit(12);
            }

            String prmRunDateStr = str(parmBytes, 0, 8);
            int prmRunDate = Integer.parseInt(prmRunDateStr);
            int prmYyyy = Integer.parseInt(prmRunDateStr.substring(0, 4));
            int prmMm = Integer.parseInt(prmRunDateStr.substring(4, 6));
            int prmDd = Integer.parseInt(prmRunDateStr.substring(6, 8));
            char prmFeeSw = (char) (parmBytes[8] & 0xFF);

            // R2-03: load up to 12 rate entries
            int maxRates = Math.min(12, rateBytes.length / 20);
            RateEntry[] rateTable = new RateEntry[maxRates];
            for (int i = 0; i < maxRates; i++) {
                int off = i * 20;
                String rtType = str(rateBytes, off, 2);
                BigDecimal rtMin = new BigDecimal(str(rateBytes, off + 2, 9));
                BigDecimal rtRate = new BigDecimal(str(rateBytes, off + 11, 5)).movePointLeft(4);
                rateTable[i] = new RateEntry(rtType, rtMin, rtRate);
            }

            // R2-04 & R2-05: dates
            int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            BigDecimal wsYearDays = BigDecimal.valueOf((prmYyyy % 4 == 0) ? 366 : 365);
            int wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            int acctCount = acctBytes.length / 80;
            int txnCount = txnBytes.length / 40;
            int txnIdx = 0;

            int wsPrevNo = 0;
            byte[] wsPrevBranch = new byte[]{0, 0, 0, 0}; // LOW-VALUES

            // WS-RATE is NOT reset per account
            BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
            int wsRejSeq = 0;

            int brCnt = 0;
            BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            int gtCnt = 0;
            BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            for (int ai = 0; ai < acctCount; ai++) {
                int aOff = ai * 80;
                byte[] acRec = new byte[80];
                System.arraycopy(acctBytes, aOff, acRec, 0, 80);

                int acNo = Integer.parseInt(str(acRec, 0, 8));
                // R4-01: account order check
                if (acNo <= wsPrevNo) {
                    acctOut.flush();
                    rejOut.flush();
                    rptOut.flush();
                    System.exit(16);
                }
                wsPrevNo = acNo;

                String acType = str(acRec, 8, 2);
                byte[] acBranch = new byte[4];
                System.arraycopy(acRec, 10, acBranch, 0, 4);

                // R4-02: branch break
                if (!bytesEqual(acBranch, wsPrevBranch)) {
                    if (!isLowValues(wsPrevBranch)) {
                        writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                    }
                    System.arraycopy(acBranch, 0, wsPrevBranch, 0, 4);
                }

                int openYy = Integer.parseInt(str(acRec, 14, 2));
                int openMm = Integer.parseInt(str(acRec, 16, 2));
                int openDd = Integer.parseInt(str(acRec, 18, 2));
                BigDecimal acBal = parseSignedDecimal(acRec, 20, 11, 2);
                BigDecimal acLastInt = parseSignedDecimal(acRec, 31, 9, 2);
                char acStatus = (char) (acRec[40] & 0xFF);
                BigDecimal acYtdInt = parseSignedDecimal(acRec, 41, 7, 2);
                byte[] acName = new byte[20];
                System.arraycopy(acRec, 48, acName, 0, 20);

                // R4-03: per-account working storage init (WS-RATE kept!)
                BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                int wsWdCnt = 0;
                BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // R4-05: reset YTD interest in January
                if (prmMm == 1) {
                    acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                }

                // R4-06: orphan transactions (TX-NO < AC-NO)
                while (txnIdx < txnCount) {
                    int tOff = txnIdx * 40;
                    int txNo = Integer.parseInt(str(txnBytes, tOff, 8));
                    if (txNo < acNo) {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E1", txnBytes, tOff);
                        txnIdx++;
                    } else {
                        break;
                    }
                }

                // R5: matching transactions (TX-NO == AC-NO)
                while (txnIdx < txnCount) {
                    int tOff = txnIdx * 40;
                    int txNo = Integer.parseInt(str(txnBytes, tOff, 8));
                    if (txNo != acNo) {
                        break;
                    }

                    // R5-01: E2 non-numeric amount
                    String txAmtStr = str(txnBytes, tOff + 17, 9);
                    if (!isAllDigits(txAmtStr)) {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E2", txnBytes, tOff);
                        txnIdx++;
                        continue;
                    }

                    String txDateStr = str(txnBytes, tOff + 8, 8);
                    int txDate = Integer.parseInt(txDateStr);
                    // R5-02: E4 date out of range
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E4", txnBytes, tOff);
                        txnIdx++;
                        continue;
                    }

                    // R5-03: E5 closed account
                    if (acStatus == 'C') {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E5", txnBytes, tOff);
                        txnIdx++;
                        continue;
                    }

                    // R5-04: accumulate product before txn code validation
                    int txYyyy = txDate / 10000;
                    int txMm = (txDate / 100) % 100;
                    int txDd = txDate % 100;
                    int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                    int wsDays = wsTxnDay - wsLastDay;
                    wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
                    wsLastDay = wsTxnDay;

                    char txCode = (char) (txnBytes[tOff + 16] & 0xFF);
                    BigDecimal txAmt = new BigDecimal(txAmtStr).movePointLeft(2);

                    // R5-05: txn code processing
                    switch (txCode) {
                        case 'D': {
                            BigDecimal nextBal = acBal.add(txAmt);
                            if (nextBal.abs().compareTo(MAX_BAL) > 0) {
                                wsRejSeq = (wsRejSeq + 1) % 10000;
                                writeReject(rejOut, wsRejSeq, "E6", txnBytes, tOff);
                            } else {
                                acBal = nextBal;
                            }
                            break;
                        }
                        case 'W':
                            acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                            wsWdCnt = (wsWdCnt + 1) % 10;
                            break;
                        case 'R':
                            acBal = truncSigned(acBal.add(txAmt), 9, 2);
                            wsWdCnt = (wsWdCnt + 9) % 10;
                            break;
                        case 'F':
                            acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                            break;
                        default:
                            wsRejSeq = (wsRejSeq + 1) % 10000;
                            writeReject(rejOut, wsRejSeq, "E3", txnBytes, tOff);
                            break;
                    }

                    txnIdx++;
                }

                // R6-01: skip interest & fees if closed
                if (acStatus != 'C') {
                    // R6-02: final accumulation
                    int remDays = wsRunDay - wsLastDay + 1;
                    wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(remDays))), 12, 2);

                    // R6-03: hold account skips interest/tax/post but runs fees
                    if (acStatus != 'H') {
                        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                            // R6-04: overdraft interest
                            wsInt = truncSigned(
                                    wsAccum.multiply(RATE_OVERDRAFT).divide(wsYearDays, 2, RoundingMode.DOWN),
                                    7, 2);
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                        } else {
                            // R6-05: average balance
                            int totalDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = truncSigned(
                                    wsAccum.divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP),
                                    9, 0);

                            // R6-06: rate table lookup (last match wins)
                            for (int ri = 0; ri < maxRates; ri++) {
                                RateEntry re = rateTable[ri];
                                if (re.type.equals(acType) && wsAvg.compareTo(re.min) >= 0) {
                                    wsRate = re.rate;
                                }
                            }

                            // R6-07: loyalty bonus
                            int openYyyy = (openYy < 50) ? (2000 + openYy) : (1900 + openYy);
                            int wsOpenDay = dayNumber(openYyyy, openMm, openDd);
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = truncUnsigned(wsRate.add(RATE_LOYALTY), 1, 4);
                            }

                            // R6-08: interest & tax
                            BigDecimal wsDaily = truncUnsigned(
                                    wsRate.divide(wsYearDays, 8, RoundingMode.DOWN),
                                    1, 8);
                            wsInt = truncSigned(
                                    wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                                    7, 2);
                            wsTax = truncUnsigned(
                                    wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN),
                                    5, 1);
                            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                            }
                        }

                        // R6-09: post interest & tax
                        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
                        acLastInt = truncSigned(wsInt, 7, 2);
                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = nextYtd;
                        }
                    }

                    // R7: fees
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(BAL_MIN_CK) < 0) {
                        wsFee = FEE_CK;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = truncUnsigned(acBal.abs(), 5, 2);
                        }
                        acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = truncUnsigned(
                                BigDecimal.valueOf(wsWdCnt - 6).multiply(FEE_EXC_UNIT),
                                3, 2);
                        acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
                    }
                }

                // R8-01: write ACCTOUT
                writeSignedDecimal(acRec, 20, 11, acBal);
                writeSignedDecimal(acRec, 31, 9, acLastInt);
                writeSignedDecimal(acRec, 41, 7, acYtdInt);
                acctOut.write(acRec);

                // R8-02: write RPTOUT detail
                BigDecimal totalFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);
                writeDetail(rptOut, acNo, acName, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                // R8-03: totals
                brCnt++;
                gtCnt++;
                brBal = brBal.add(acBal);
                gtBal = gtBal.add(acBal);
                brInt = brInt.add(wsInt);
                gtInt = gtInt.add(wsInt);
            }

            // R4-07: remaining orphan transactions after EOF
            while (txnIdx < txnCount) {
                int tOff = txnIdx * 40;
                wsRejSeq = (wsRejSeq + 1) % 10000;
                writeReject(rejOut, wsRejSeq, "E1", txnBytes, tOff);
                txnIdx++;
            }

            // R4-08: final branch total & grand total
            writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotal(rptOut, "TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), gtCnt, gtBal, gtInt);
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

    private static BigDecimal truncSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger unscaled = scaled.unscaledValue();
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger truncated = unscaled.abs().remainder(mod);
        if (unscaled.signum() < 0) {
            truncated = truncated.negate();
        }
        return new BigDecimal(truncated, scale);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigInteger unscaled = scaled.unscaledValue().abs();
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger truncated = unscaled.remainder(mod);
        return new BigDecimal(truncated, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            sb.append((char) (buf[off + i] & 0xFF));
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        int digit = -1;
        for (int d = 0; d < 10; d++) {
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
        if (digit == -1) {
            digit = last - '0';
            neg = false;
        }
        sb.append((char) ('0' + digit));
        BigDecimal v = new BigDecimal(sb.toString()).movePointLeft(scale);
        return neg ? v.negate() : v;
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigInteger unscaled = val.unscaledValue().abs();
        String s = unscaled.toString();
        if (s.length() > len) {
            s = s.substring(s.length() - len);
        }
        int pad = len - s.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < s.length() - 1; i++) {
            buf[off + pad + i] = (byte) s.charAt(i);
        }
        int lastDigit = s.charAt(s.length() - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        buf[off + len - 1] = (byte) over;
    }

    private static void writeReject(OutputStream out, int seq, String code, byte[] txnBytes, int tOff) throws IOException {
        byte[] rec = new byte[50];
        String seqStr = String.format("%04d", seq);
        writeAscii(rec, 0, seqStr);
        writeAscii(rec, 4, code);
        System.arraycopy(txnBytes, tOff, rec, 6, 40);
        for (int i = 46; i < 50; i++) {
            rec[i] = ' ';
        }
        out.write(rec);
    }

    private static void writeDetail(OutputStream out, int acNo, byte[] acName, BigDecimal bal,
                                    BigDecimal interest, BigDecimal tax, BigDecimal fee,
                                    BigDecimal rate, char flag) throws IOException {
        byte[] rec = new byte[90];
        for (int i = 0; i < 90; i++) {
            rec[i] = ' ';
        }
        writeAscii(rec, 0, String.format("%08d", acNo));
        System.arraycopy(acName, 0, rec, 9, 12);
        writeAscii(rec, 22, formatBal(bal));
        writeAscii(rec, 36, formatInt(interest));
        writeAscii(rec, 48, formatTax(tax));
        writeAscii(rec, 56, formatFee(fee));
        writeAscii(rec, 63, formatRate(rate));
        rec[70] = (byte) flag;
        out.write(rec);
    }

    private static void writeTotal(OutputStream out, String text, byte[] branch, int cnt,
                                   BigDecimal bal, BigDecimal interest) throws IOException {
        byte[] rec = new byte[90];
        for (int i = 0; i < 90; i++) {
            rec[i] = ' ';
        }
        writeAscii(rec, 0, text);
        System.arraycopy(branch, 0, rec, 9, 4);
        writeAscii(rec, 14, formatCnt(cnt));
        writeAscii(rec, 21, formatTotalBal(bal));
        writeAscii(rec, 40, formatTotalInt(interest));
        out.write(rec);
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.US));
        String num = df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "-" : " ";
        return String.format("%12s%s", num, sign);
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.US));
        String num = df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "CR" : "  ";
        return String.format("%9s%s", num, sign);
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal v) {
        if (v.compareTo(BigDecimal.ZERO) == 0) {
            return "       ";
        }
        DecimalFormat df = new DecimalFormat("#,##0.0", DecimalFormatSymbols.getInstance(Locale.US));
        String num = df.format(v.abs().setScale(1, RoundingMode.DOWN));
        return String.format("%7s", num);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal v) {
        if (v.compareTo(BigDecimal.ZERO) == 0) {
            return "      ";
        }
        DecimalFormat df = new DecimalFormat("##0.00", DecimalFormatSymbols.getInstance(Locale.US));
        String num = df.format(v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%6s", num);
    }

    // 9.9(4) (6 chars)
    private static String formatRate(BigDecimal v) {
        return v.setScale(4, RoundingMode.DOWN).toPlainString();
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        DecimalFormat df = new DecimalFormat("#,##0", DecimalFormatSymbols.getInstance(Locale.US));
        return String.format("%6s", df.format(cnt));
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.US));
        String num = "$" + df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "-" : " ";
        return String.format("%17s%s", num, sign);
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.US));
        String num = (v.signum() < 0 ? "-" : "") + df.format(v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%16s", num);
    }

    private static String str(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static void writeAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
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

    private static boolean isLowValues(byte[] a) {
        for (byte b : a) {
            if (b != 0) return false;
        }
        return true;
    }
}
