import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.DecimalFormat;
import java.text.DecimalFormatSymbols;
import java.util.Locale;

public class Intpost {
    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal SENIORITY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal MIN_BAL_THRESHOLD = new BigDecimal("1000");
    private static final BigDecimal LOW_BAL_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_WD_FEE = new BigDecimal("2.50");
    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4);

    private static final String LOW_BRANCH = "\0\0\0\0";

    private static final class RateEntry {
        final String type;
        final BigDecimal min;
        final BigDecimal rate;

        RateEntry(String type, BigDecimal min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    private int rejSeq = 0;

    public static void main(String[] args) throws IOException {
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

            byte[] parmRec = readRecord(parmIn, PARM_LEN);
            if (parmRec == null) {
                return 12;
            }

            String prmRunDateStr = ascii(parmRec, 0, 8);
            int prmRunDate = Integer.parseInt(prmRunDateStr);
            int prmYyyy = Integer.parseInt(ascii(parmRec, 0, 4));
            int prmMm = Integer.parseInt(ascii(parmRec, 4, 2));
            int prmDd = Integer.parseInt(ascii(parmRec, 6, 2));
            String prmFeeSw = ascii(parmRec, 8, 1);

            int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            int wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            int wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            // Load up to 12 rate table entries
            RateEntry[] rateTable = new RateEntry[12];
            int rateCnt = 0;
            byte[] rateRec;
            while ((rateRec = readRecord(rateIn, RATE_LEN)) != null) {
                if (rateCnt < 12) {
                    String rType = ascii(rateRec, 0, 2);
                    BigDecimal rMin = new BigDecimal(ascii(rateRec, 2, 9));
                    BigDecimal rRate = new BigDecimal(ascii(rateRec, 11, 5)).movePointLeft(4);
                    rateTable[rateCnt++] = new RateEntry(rType, rMin, rRate);
                }
            }

            long wsPrevNo = 0;
            String wsPrevBranch = LOW_BRANCH;
            BigDecimal wsRate = ZERO_4;

            int brCnt = 0;
            BigDecimal brBal = ZERO_2;
            BigDecimal brInt = ZERO_2;

            int gtCnt = 0;
            BigDecimal gtBal = ZERO_2;
            BigDecimal gtInt = ZERO_2;

            byte[] acctRec = readRecord(acctIn, ACCT_LEN);
            byte[] txnRec = readRecord(txnIn, TXN_LEN);

            while (acctRec != null) {
                long acNo = Long.parseLong(ascii(acctRec, 0, 8));
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                String acType = ascii(acctRec, 8, 2);
                String acBranch = ascii(acctRec, 10, 4);
                int acOpenYy = Integer.parseInt(ascii(acctRec, 14, 2));
                int acOpenMm = Integer.parseInt(ascii(acctRec, 16, 2));
                int acOpenDd = Integer.parseInt(ascii(acctRec, 18, 2));
                BigDecimal acBal = parseEbcdicSigned(acctRec, 20, 11, 2);
                BigDecimal acLastInt = parseEbcdicSigned(acctRec, 31, 9, 2);
                String acStatus = ascii(acctRec, 40, 1);
                BigDecimal acYtdInt = parseEbcdicSigned(acctRec, 41, 7, 2);
                String acName = ascii(acctRec, 48, 20);

                if (!acBranch.equals(wsPrevBranch)) {
                    if (!wsPrevBranch.equals(LOW_BRANCH)) {
                        writeTotalLine(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = ZERO_2;
                        brInt = ZERO_2;
                    }
                    wsPrevBranch = acBranch;
                }

                // Per-account reset (do NOT reset wsRate)
                BigDecimal wsAccum = ZERO_2;
                int wsWdCnt = 0;
                BigDecimal wsInt = ZERO_2;
                BigDecimal wsTax = ZERO_1;
                BigDecimal wsFee = ZERO_2;
                BigDecimal wsExcFee = ZERO_2;
                String wsFlag = " ";
                int wsLastDay = wsStartDay;

                // Orphan transactions before this account
                while (txnRec != null && parseTxNo(txnRec) < acNo) {
                    writeReject(rejOut, "E1", txnRec);
                    txnRec = readRecord(txnIn, TXN_LEN);
                }

                // Matching transactions for this account
                while (txnRec != null && parseTxNo(txnRec) == acNo) {
                    if (!isNumeric(txnRec, 17, 9)) {
                        writeReject(rejOut, "E2", txnRec);
                        txnRec = readRecord(txnIn, TXN_LEN);
                        continue;
                    }
                    int txDate = Integer.parseInt(ascii(txnRec, 8, 8));
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        writeReject(rejOut, "E4", txnRec);
                        txnRec = readRecord(txnIn, TXN_LEN);
                        continue;
                    }
                    if (acStatus.equals("C")) {
                        writeReject(rejOut, "E5", txnRec);
                        txnRec = readRecord(txnIn, TXN_LEN);
                        continue;
                    }

                    // Accumulate balance-days BEFORE evaluating TX-CODE
                    int txYyyy = txDate / 10000;
                    int txMm = (txDate / 100) % 100;
                    int txDd = txDate % 100;
                    int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                    int wsDays = wsTxnDay - wsLastDay;
                    wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
                    wsLastDay = wsTxnDay;

                    String txCode = ascii(txnRec, 16, 1);
                    BigDecimal txAmt = new BigDecimal(ascii(txnRec, 17, 9)).movePointLeft(2);
                    switch (txCode) {
                        case "D": {
                            BigDecimal next = acBal.add(txAmt);
                            if (next.abs().compareTo(MAX_BAL) > 0) {
                                writeReject(rejOut, "E6", txnRec);
                            } else {
                                acBal = next;
                            }
                            break;
                        }
                        case "W":
                            acBal = acBal.subtract(txAmt);
                            wsWdCnt = (wsWdCnt + 1) % 10;
                            break;
                        case "R":
                            acBal = acBal.add(txAmt);
                            wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                            break;
                        case "F":
                            acBal = acBal.subtract(txAmt);
                            break;
                        default:
                            writeReject(rejOut, "E3", txnRec);
                            break;
                    }
                    txnRec = readRecord(txnIn, TXN_LEN);
                }

                // Reset YTD interest in January (including closed accounts)
                if (prmMm == 1) {
                    acYtdInt = ZERO_2;
                }

                if (!acStatus.equals("C")) {
                    // End-of-period accumulation (inclusive of run date)
                    int wsDays = wsRunDay - wsLastDay + 1;
                    wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));

                    if (!acStatus.equals("H")) {
                        // 4000-INTEREST
                        if (wsAccum.signum() < 0) {
                            wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                            wsTax = ZERO_1;
                        } else {
                            int periodDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP);
                            for (int i = 0; i < rateCnt; i++) {
                                if (rateTable[i].type.equals(acType) && wsAvg.compareTo(rateTable[i].min) >= 0) {
                                    wsRate = rateTable[i].rate;
                                }
                            }
                            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsAge = wsRunDay - dayNumber(openYyyy, acOpenMm, acOpenDd);
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = wsRate.add(SENIORITY_BONUS);
                            }
                            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                                wsTax = ZERO_1;
                            }
                        }

                        acBal = acBal.add(wsInt).subtract(wsTax);
                        acLastInt = wsInt;
                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
                            wsFlag = "*";
                        } else {
                            acYtdInt = nextYtd;
                        }
                    }

                    // 5000-FEES
                    if (acType.equals("CK") && prmFeeSw.equals("Y") && acBal.compareTo(MIN_BAL_THRESHOLD) < 0) {
                        wsFee = LOW_BAL_FEE;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
                        }
                        acBal = acBal.subtract(wsFee);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_WD_FEE)
                                .setScale(2, RoundingMode.DOWN);
                        acBal = acBal.subtract(wsExcFee);
                    }
                }

                // Write ACCTOUT (preserve FILLER bytes 69-80 and all non-updated fields)
                byte[] outAcct = acctRec.clone();
                writeEbcdicSigned(outAcct, 20, 11, 2, acBal);
                writeEbcdicSigned(outAcct, 31, 9, 2, acLastInt);
                writeEbcdicSigned(outAcct, 41, 7, 2, acYtdInt);
                acctOut.write(outAcct);

                // Write RPTOUT detail
                BigDecimal totalFee = wsFee.add(wsExcFee);
                writeDetailLine(rptOut, acNo, acName, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                // Totals
                brCnt++;
                gtCnt++;
                brBal = brBal.add(acBal);
                gtBal = gtBal.add(acBal);
                brInt = brInt.add(wsInt);
                gtInt = gtInt.add(wsInt);

                acctRec = readRecord(acctIn, ACCT_LEN);
            }

            // Remaining orphan transactions
            while (txnRec != null) {
                writeReject(rejOut, "E1", txnRec);
                txnRec = readRecord(txnIn, TXN_LEN);
            }

            // Unconditionally emit BRANCH and TOTAL lines
            writeTotalLine(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotalLine(rptOut, "TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        }
        return 0;
    }

    private void writeReject(OutputStream out, String code, byte[] txnRec) throws IOException {
        rejSeq++;
        byte[] rec = new byte[REJ_LEN];
        putAscii(rec, 0, String.format(Locale.ROOT, "%04d", rejSeq));
        putAscii(rec, 4, code);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        putAscii(rec, 46, "    ");
        out.write(rec);
    }

    private void writeDetailLine(OutputStream out, long acNo, String acName,
                                 BigDecimal bal, BigDecimal interest, BigDecimal tax,
                                 BigDecimal fee, BigDecimal rate, String flag) throws IOException {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(String.format(Locale.ROOT, "%08d", acNo));          // 1-8
        sb.append(' ');                                                // 9
        sb.append(acName.substring(0, 12));                            // 10-21
        sb.append(' ');                                                // 22
        sb.append(formatBal(bal));                                     // 23-35 (13)
        sb.append(' ');                                                // 36
        sb.append(formatInt(interest));                                // 37-47 (11)
        sb.append(' ');                                                // 48
        sb.append(formatTax(tax));                                     // 49-55 (7)
        sb.append(' ');                                                // 56
        sb.append(formatFee(fee));                                     // 57-62 (6)
        sb.append(' ');                                                // 63
        sb.append(formatRate(rate));                                   // 64-69 (6)
        sb.append(' ');                                                // 70
        sb.append(flag);                                               // 71
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        out.write(sb.substring(0, RPT_LEN).getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeTotalLine(OutputStream out, String label, String branch,
                                int cnt, BigDecimal bal, BigDecimal interest) throws IOException {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(label);                                              // 1-8
        sb.append(' ');                                                // 9
        sb.append(branch);                                             // 10-13
        sb.append(' ');                                                // 14
        sb.append(formatCnt(cnt));                                     // 15-20 (6)
        sb.append(' ');                                                // 21
        sb.append(formatTotalBal(bal));                                // 22-39 (18)
        sb.append(' ');                                                // 40
        sb.append(formatTotalInt(interest));                           // 41-56 (16)
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        out.write(sb.substring(0, RPT_LEN).getBytes(StandardCharsets.ISO_8859_1));
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.ROOT));
        String num = df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "-" : " ";
        return leftPad(num, 12) + sign;
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.ROOT));
        String num = df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "CR" : "  ";
        return leftPad(num, 9) + sign;
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal v) {
        if (v.signum() == 0) {
            return "       ";
        }
        DecimalFormat df = new DecimalFormat("#,##0.0", DecimalFormatSymbols.getInstance(Locale.ROOT));
        return leftPad(df.format(v.abs().setScale(1, RoundingMode.DOWN)), 7);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal v) {
        if (v.signum() == 0) {
            return "      ";
        }
        DecimalFormat df = new DecimalFormat("##0.00", DecimalFormatSymbols.getInstance(Locale.ROOT));
        return leftPad(df.format(v.abs().setScale(2, RoundingMode.DOWN)), 6);
    }

    // 9.9(4) (6 chars)
    private static String formatRate(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("0.0000", DecimalFormatSymbols.getInstance(Locale.ROOT));
        return df.format(v.abs().setScale(4, RoundingMode.DOWN));
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatCnt(int v) {
        DecimalFormat df = new DecimalFormat("#,##0", DecimalFormatSymbols.getInstance(Locale.ROOT));
        return leftPad(df.format(v), 6);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.ROOT));
        String num = "$" + df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "-" : " ";
        return leftPad(num, 17) + sign;
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal v) {
        DecimalFormat df = new DecimalFormat("#,##0.00", DecimalFormatSymbols.getInstance(Locale.ROOT));
        String num = df.format(v.abs().setScale(2, RoundingMode.DOWN));
        String sign = v.signum() < 0 ? "-" : " ";
        return leftPad(sign + num, 16);
    }

    private static String leftPad(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return " ".repeat(width - s.length()) + s;
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static long parseTxNo(byte[] txnRec) {
        return Long.parseLong(ascii(txnRec, 0, 8));
    }

    private static boolean isNumeric(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static BigDecimal parseEbcdicSigned(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        for (int i = off; i < off + len - 1; i++) {
            sb.append((char) (buf[i] & 0xFF));
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        char digit;
        if (last == '{') {
            digit = '0';
        } else if (last >= 'A' && last <= 'I') {
            digit = (char) ('1' + (last - 'A'));
        } else if (last == '}') {
            digit = '0';
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            digit = (char) ('1' + (last - 'J'));
            neg = true;
        } else {
            digit = last;
        }
        sb.append(digit);
        BigDecimal val = new BigDecimal(sb.toString()).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static void writeEbcdicSigned(byte[] buf, int off, int len, int scale, BigDecimal value) {
        boolean neg = value.signum() < 0;
        BigDecimal unscaled = value.abs().setScale(scale, RoundingMode.DOWN).movePointRight(scale);
        String digits = unscaled.toPlainString();
        if (digits.length() > len) {
            digits = digits.substring(digits.length() - len);
        } else if (digits.length() < len) {
            digits = "0".repeat(len - digits.length()) + digits;
        }
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + (lastDigit - 1));
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + (lastDigit - 1));
        }
        buf[off + len - 1] = (byte) overpunch;
    }

    private static String ascii(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static void putAscii(byte[] buf, int off, String s) {
        byte[] bytes = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(bytes, 0, buf, off, bytes.length);
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int total = 0;
        while (total < len) {
            int n = in.read(buf, total, len - total);
            if (n < 0) {
                if (total == 0) {
                    return null;
                }
                return null;
            }
            total += n;
        }
        return buf;
    }
}
