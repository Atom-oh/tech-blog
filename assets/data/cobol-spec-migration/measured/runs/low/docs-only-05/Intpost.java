import java.io.*;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_2_50 = new BigDecimal("2.50");
    private static final BigDecimal BD_1000 = new BigDecimal("1000.00");
    private static final BigDecimal BD_ONE = BigDecimal.ONE;
    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");

    private static class RateEntry {
        String type;
        long min;
        BigDecimal rate; // 9V9(4)
    }

    public static void main(String[] args) {
        if (args.length < 1) {
            System.exit(1);
        }
        try {
            int rc = run(Paths.get(args[0]));
            System.exit(rc);
        } catch (IOException e) {
            e.printStackTrace();
            System.exit(1);
        }
    }

    private static int run(Path dir) throws IOException {
        try (InputStream parmin = Files.newInputStream(dir.resolve("PARMIN"));
             InputStream ratein = Files.newInputStream(dir.resolve("RATEIN"));
             InputStream acctin = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream txnin = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream acctout = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream rejout = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream rptout = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            byte[] prmBuf = readExact(parmin, 20);
            if (prmBuf == null) {
                return 12;
            }
            String prmRec = new String(prmBuf, StandardCharsets.ISO_8859_1);
            int prmYyyy = Integer.parseInt(prmRec.substring(0, 4));
            int prmMm = Integer.parseInt(prmRec.substring(4, 6));
            int prmDd = Integer.parseInt(prmRec.substring(6, 8));
            int prmRunDate = prmYyyy * 10000 + prmMm * 100 + prmDd;
            char prmFeeSw = prmRec.charAt(8);

            // Load RATEIN (max 12)
            RateEntry[] rates = new RateEntry[12];
            int rateCnt = 0;
            byte[] rtBuf;
            while (rateCnt < 12 && (rtBuf = readExact(ratein, 20)) != null) {
                String rtRec = new String(rtBuf, StandardCharsets.ISO_8859_1);
                RateEntry e = new RateEntry();
                e.type = rtRec.substring(0, 2);
                e.min = Long.parseLong(rtRec.substring(2, 11));
                e.rate = parseUnsigned(rtRec.substring(11, 16), 4);
                rates[rateCnt++] = e;
            }

            int runDay = dayNumber(prmYyyy, prmMm, prmDd);
            int yearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            BigDecimal bdYearDays = BigDecimal.valueOf(yearDays);
            int startDate = prmYyyy * 10000 + prmMm * 100 + 1;
            int startDay = dayNumber(prmYyyy, prmMm, 1);

            // State
            int prevNo = 0;
            String prevBranch = "\0\0\0\0";
            BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
            int rejSeq = 0;

            int brCnt = 0;
            BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            int gtCnt = 0;
            BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            // Read first TXN
            byte[] txnBuf = readExact(txnin, 40);

            byte[] acctBuf;
            while ((acctBuf = readExact(acctin, 80)) != null) {
                String acRec = new String(acctBuf, StandardCharsets.ISO_8859_1);
                int acNo = Integer.parseInt(acRec.substring(0, 8));
                if (acNo <= prevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acRec.substring(0, 8));
                    return 16;
                }

                String acType = acRec.substring(8, 10);
                String acBranch = acRec.substring(10, 14);
                int acOpenYy = Integer.parseInt(acRec.substring(14, 16));
                int acOpenMm = Integer.parseInt(acRec.substring(16, 18));
                int acOpenDd = Integer.parseInt(acRec.substring(18, 20));
                BigDecimal acBal = parseSigned(acRec.substring(20, 31), 2);
                BigDecimal acLastInt = parseSigned(acRec.substring(31, 40), 2);
                char acStatus = acRec.charAt(40);
                BigDecimal acYtdInt = parseSigned(acRec.substring(41, 48), 2);
                String acName = acRec.substring(48, 68);
                String acFiller = acRec.substring(68, 80);

                // Branch subtotal check
                if (!acBranch.equals(prevBranch)) {
                    if (!prevBranch.equals("\0\0\0\0")) {
                        writeTotalLine(rptout, "BRANCH  ", prevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                    }
                    prevBranch = acBranch;
                }
                prevNo = acNo;

                // Per-account init (wsRate intentionally NOT reset!)
                BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                int wsWdCnt = 0;
                BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                char wsFlag = ' ';
                int wsLastDay = startDay;

                // Orphan transactions: TX-NO < AC-NO
                while (txnBuf != null) {
                    String txRec = new String(txnBuf, StandardCharsets.ISO_8859_1);
                    int txNo = Integer.parseInt(txRec.substring(0, 8));
                    if (txNo < acNo) {
                        rejSeq = (rejSeq + 1) % 10000;
                        writeReject(rejout, rejSeq, "E1", txnBuf);
                        txnBuf = readExact(txnin, 40);
                    } else {
                        break;
                    }
                }

                // Matching transactions: TX-NO == AC-NO
                while (txnBuf != null) {
                    String txRec = new String(txnBuf, StandardCharsets.ISO_8859_1);
                    int txNo = Integer.parseInt(txRec.substring(0, 8));
                    if (txNo != acNo) {
                        break;
                    }
                    String txAmtStr = txRec.substring(17, 26);
                    if (!isNumeric(txAmtStr)) {
                        rejSeq = (rejSeq + 1) % 10000;
                        writeReject(rejout, rejSeq, "E2", txnBuf);
                        txnBuf = readExact(txnin, 40);
                        continue;
                    }
                    int txDate = Integer.parseInt(txRec.substring(8, 16));
                    if (txDate < startDate || txDate > prmRunDate) {
                        rejSeq = (rejSeq + 1) % 10000;
                        writeReject(rejout, rejSeq, "E4", txnBuf);
                        txnBuf = readExact(txnin, 40);
                        continue;
                    }
                    if (acStatus == 'C') {
                        rejSeq = (rejSeq + 1) % 10000;
                        writeReject(rejout, rejSeq, "E5", txnBuf);
                        txnBuf = readExact(txnin, 40);
                        continue;
                    }

                    // Accumulate BEFORE checking TX-CODE
                    int txYyyy = txDate / 10000;
                    int txMm = (txDate / 100) % 100;
                    int txDd = txDate % 100;
                    int txDay = dayNumber(txYyyy, txMm, txDd);
                    int days = txDay - wsLastDay;
                    wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(days))), 2, 12);
                    wsLastDay = txDay;

                    char txCode = txRec.charAt(16);
                    BigDecimal txAmt = parseUnsigned(txAmtStr, 2);
                    if (txCode == 'D') {
                        BigDecimal newBal = acBal.add(txAmt);
                        if (newBal.abs().compareTo(MAX_AC_BAL) > 0) {
                            rejSeq = (rejSeq + 1) % 10000;
                            writeReject(rejout, rejSeq, "E6", txnBuf);
                        } else {
                            acBal = newBal.setScale(2, RoundingMode.DOWN);
                        }
                    } else if (txCode == 'W') {
                        acBal = truncSigned(acBal.subtract(txAmt), 2, 9);
                        wsWdCnt = (wsWdCnt + 1) % 10;
                    } else if (txCode == 'R') {
                        acBal = truncSigned(acBal.add(txAmt), 2, 9);
                        wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                    } else if (txCode == 'F') {
                        acBal = truncSigned(acBal.subtract(txAmt), 2, 9);
                    } else {
                        rejSeq = (rejSeq + 1) % 10000;
                        writeReject(rejout, rejSeq, "E3", txnBuf);
                    }

                    txnBuf = readExact(txnin, 40);
                }

                // R-22: January resets YTD int
                if (prmMm == 1) {
                    acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                }

                // R-23: Closed accounts skip interest & fees
                if (acStatus != 'C') {
                    // R-24: Remaining period accumulation
                    int remDays = runDay - wsLastDay + 1;
                    wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(remDays))), 2, 12);

                    // R-25: Held accounts skip interest/tax calculation but still run fees
                    if (acStatus != 'H') {
                        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                            // R-26: Overdraft interest (truncated)
                            wsInt = truncSigned(
                                    wsAccum.multiply(BD_0_18).divide(bdYearDays, 2, RoundingMode.DOWN),
                                    2, 7);
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                        } else {
                            // R-27: Normal interest
                            int periodDays = runDay - startDay + 1;
                            BigDecimal wsAvgBD = wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP);
                            long wsAvg = truncSigned(wsAvgBD, 0, 9).longValueExact();

                            // 4100-FIND-RATE
                            for (int i = 0; i < rateCnt; i++) {
                                if (rates[i].type.equals(acType) && wsAvg >= rates[i].min) {
                                    wsRate = rates[i].rate;
                                }
                            }

                            // 4200-LOYALTY
                            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int age = runDay - dayNumber(openYyyy, acOpenMm, acOpenDd);
                            if (acType.equals("SV") && age > 1095) {
                                wsRate = truncUnsigned(wsRate.add(BD_0_0015), 4, 1);
                            }

                            // Daily rate (truncated to 8 decimals)
                            BigDecimal wsDaily = truncUnsigned(
                                    wsRate.divide(bdYearDays, 8, RoundingMode.DOWN),
                                    8, 1);

                            // Interest (rounded half up to 2 decimals)
                            wsInt = truncSigned(
                                    wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                                    2, 7);

                            // Tax (truncated to 1 decimal)
                            wsTax = truncUnsigned(
                                    wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN),
                                    1, 5);
                            if (wsTax.compareTo(BD_ONE) < 0) {
                                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                            }
                        }

                        // R-28: Post interest and tax
                        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 2, 9);
                        acLastInt = truncSigned(wsInt, 2, 7);
                        BigDecimal newYtd = acYtdInt.add(wsInt);
                        if (newYtd.abs().compareTo(MAX_YTD_INT) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = newYtd.setScale(2, RoundingMode.DOWN);
                        }
                    }

                    // R-29: Maintenance fee
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(BD_1000) < 0) {
                        wsFee = BD_7_50;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = truncUnsigned(acBal.abs(), 2, 5);
                        }
                        acBal = truncSigned(acBal.subtract(wsFee), 2, 9);
                    }

                    // R-30: Excess withdrawal fee
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = truncUnsigned(BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50), 2, 3);
                        acBal = truncSigned(acBal.subtract(wsExcFee), 2, 9);
                    }
                }

                // Write ACCTOUT (80 bytes)
                StringBuilder acOut = new StringBuilder(80);
                acOut.append(acRec, 0, 20);
                acOut.append(formatSigned(acBal, 9, 2));
                acOut.append(formatSigned(acLastInt, 7, 2));
                acOut.append(acStatus);
                acOut.append(formatSigned(acYtdInt, 5, 2));
                acOut.append(acName);
                acOut.append(acFiller);
                acctout.write(acOut.toString().getBytes(StandardCharsets.ISO_8859_1));

                // Write RPTOUT detail (90 bytes)
                BigDecimal totalFee = wsFee.add(wsExcFee);
                writeDetailLine(rptout, acRec.substring(0, 8), acName.substring(0, 12),
                        acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                // Accumulate totals
                brCnt = (brCnt + 1) % 1000;
                brBal = truncSigned(brBal.add(acBal), 2, 11);
                brInt = truncSigned(brInt.add(wsInt), 2, 9);

                gtCnt = (gtCnt + 1) % 100000;
                gtBal = truncSigned(gtBal.add(acBal), 2, 11);
                gtInt = truncSigned(gtInt.add(wsInt), 2, 9);
            }

            // Remaining orphan transactions
            while (txnBuf != null) {
                rejSeq = (rejSeq + 1) % 10000;
                writeReject(rejout, rejSeq, "E1", txnBuf);
                txnBuf = readExact(txnin, 40);
            }

            // Final branch subtotal & grand total
            writeTotalLine(rptout, "BRANCH  ", prevBranch, brCnt, brBal, brInt);
            writeTotalLine(rptout, "TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        }
        return 0;
    }

    private static byte[] readExact(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                return off == 0 ? null : buf;
            }
            off += n;
        }
        return buf;
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int dayNo = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            dayNo -= 1;
        }
        return dayNo;
    }

    private static boolean isNumeric(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static BigDecimal parseUnsigned(String s, int scale) {
        long val = Long.parseLong(s);
        return BigDecimal.valueOf(val, scale);
    }

    private static BigDecimal parseSigned(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        int posIdx = POS_OVERPUNCH.indexOf(last);
        int negIdx = NEG_OVERPUNCH.indexOf(last);
        boolean neg = false;
        int lastDigit;
        if (posIdx >= 0) {
            lastDigit = posIdx;
        } else if (negIdx >= 0) {
            lastDigit = negIdx;
            neg = true;
        } else {
            lastDigit = last - '0';
        }
        long prefix = (len > 1) ? Long.parseLong(s.substring(0, len - 1)) : 0L;
        long total = prefix * 10L + lastDigit;
        if (neg && total != 0L) {
            total = -total;
        }
        return BigDecimal.valueOf(total, scale);
    }

    private static String formatSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        BigDecimal abs = scaled.abs();
        long unscaled = abs.movePointRight(scale).longValueExact();
        int totalDigits = intDigits + scale;
        long mod = pow10(totalDigits);
        unscaled = unscaled % mod;
        if (unscaled == 0L) {
            neg = false;
        }
        String digits = String.format("%0" + totalDigits + "d", unscaled);
        int lastDigit = digits.charAt(totalDigits - 1) - '0';
        char overpunch = neg ? NEG_OVERPUNCH.charAt(lastDigit) : POS_OVERPUNCH.charAt(lastDigit);
        return digits.substring(0, totalDigits - 1) + overpunch;
    }

    private static BigDecimal truncSigned(BigDecimal val, int scale, int maxIntDigits) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        int totalDigits = maxIntDigits + scale;
        BigDecimal mod = BigDecimal.TEN.pow(totalDigits);
        BigDecimal unscaled = scaled.movePointRight(scale).remainder(mod);
        return unscaled.movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int scale, int maxIntDigits) {
        return truncSigned(val.abs(), scale, maxIntDigits);
    }

    private static long pow10(int exp) {
        long r = 1L;
        for (int i = 0; i < exp; i++) {
            r *= 10L;
        }
        return r;
    }

    private static void writeReject(OutputStream rejout, int seq, String code, byte[] txnBuf) throws IOException {
        byte[] out = new byte[50];
        String head = String.format("%04d%s", seq, code);
        System.arraycopy(head.getBytes(StandardCharsets.ISO_8859_1), 0, out, 0, 6);
        System.arraycopy(txnBuf, 0, out, 6, 40);
        out[46] = ' ';
        out[47] = ' ';
        out[48] = ' ';
        out[49] = ' ';
        rejout.write(out);
    }

    private static void writeDetailLine(OutputStream rptout, String no, String name12,
                                        BigDecimal bal, BigDecimal intl, BigDecimal tax,
                                        BigDecimal fee, BigDecimal rate, char flag) throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(no).append(' ');
        sb.append(name12).append(' ');
        sb.append(editBalance(bal)).append(' ');
        sb.append(editInt(intl)).append(' ');
        sb.append(editTax(tax)).append(' ');
        sb.append(editFee(fee)).append(' ');
        sb.append(editRate(rate)).append(' ');
        sb.append(flag);
        sb.append(" ".repeat(19));
        rptout.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    // Z,ZZZ,ZZ9.99- (12? note: design says 23..34, check with sample)
    private static String editBalance(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = String.format("%,.2f", val.abs());
        return String.format("%12s%c", num, neg ? '-' : ' ');
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String editInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = String.format("%,.2f", val.abs());
        return String.format("%9s%s", num, neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String editTax(BigDecimal val) {
        if (val.signum() == 0) {
            return "       ";
        }
        String num = String.format("%,.1f", val.abs());
        return String.format("%7s", num);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String editFee(BigDecimal val) {
        if (val.signum() == 0) {
            return "      ";
        }
        String num = String.format("%.2f", val.abs());
        return String.format("%6s", num);
    }

    // 9.9(4) (6 chars)
    private static String editRate(BigDecimal val) {
        return String.format("%.4f", val.abs());
    }

    private static void writeTotalLine(OutputStream rptout, String text, String branch,
                                       int cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(text).append(' ');
        sb.append(branch).append(' ');
        sb.append(String.format("%6s", String.format("%,d", cnt))).append(' ');
        sb.append(editFloatDollar(bal)).append(' ');
        sb.append(editFloatMinus(intl));
        sb.append(" ".repeat(34));
        rptout.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String editFloatDollar(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = "$" + String.format("%,.2f", val.abs());
        return String.format("%17s%c", num, neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String editFloatMinus(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = (neg ? "-" : "") + String.format("%,.2f", val.abs());
        return String.format("%16s", num);
    }
}
