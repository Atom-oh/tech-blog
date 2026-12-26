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
    private static final int PARMIN_LEN = 20;
    private static final int RATEIN_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int MAX_RATES = 12;
    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal MIN_BAL_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_WD_FEE = new BigDecimal("2.50");
    private static final BigDecimal FEE_BAL_LIMIT = new BigDecimal("1000");

    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");

    private static final char[] POS_OVERPUNCH = { '{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I' };
    private static final char[] NEG_OVERPUNCH = { '}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R' };

    private static class RateEntry {
        String type;
        long minBal;
        BigDecimal rate;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = run(dir);
        System.exit(rc);
    }

    private static int run(Path dir) throws IOException {
        try (
            InputStream parmin = Files.newInputStream(dir.resolve("PARMIN"));
            InputStream ratein = Files.newInputStream(dir.resolve("RATEIN"));
            InputStream acctin = Files.newInputStream(dir.resolve("ACCTIN"));
            InputStream txnin = Files.newInputStream(dir.resolve("TXNIN"));
            OutputStream acctout = Files.newOutputStream(dir.resolve("ACCTOUT"));
            OutputStream rejout = Files.newOutputStream(dir.resolve("REJOUT"));
            OutputStream rptout = Files.newOutputStream(dir.resolve("RPTOUT"))
        ) {
            byte[] prmBuf = readRecord(parmin, PARMIN_LEN);
            if (prmBuf == null) {
                return 12;
            }
            String prmRunDate = ascii(prmBuf, 0, 8);
            int prmYyyy = parseInt(prmBuf, 0, 4);
            int prmMm = parseInt(prmBuf, 4, 2);
            int prmDd = parseInt(prmBuf, 6, 2);
            char prmFeeSw = (char) (prmBuf[8] & 0xFF);

            RateEntry[] rates = new RateEntry[MAX_RATES];
            int rateCnt = 0;
            byte[] rtBuf;
            while ((rtBuf = readRecord(ratein, RATEIN_LEN)) != null) {
                if (rateCnt < MAX_RATES) {
                    RateEntry re = new RateEntry();
                    re.type = ascii(rtBuf, 0, 2);
                    re.minBal = parseLong(rtBuf, 2, 9);
                    re.rate = parseUnsignedDecimal(rtBuf, 11, 5, 4);
                    rates[rateCnt++] = re;
                }
            }

            int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            int wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            BigDecimal bdYearDays = BigDecimal.valueOf(wsYearDays);
            String wsStartDate = prmRunDate.substring(0, 6) + "01";
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            long wsPrevNo = 0;
            byte[] wsPrevBranch = new byte[] { 0, 0, 0, 0 };
            int wsRejSeq = 0;

            // WS-RATE is initialized once at program start and persists across accounts
            BigDecimal wsRate = ZERO.setScale(4, RoundingMode.UNNECESSARY);

            int brCnt = 0;
            BigDecimal brBal = ZERO.setScale(2, RoundingMode.UNNECESSARY);
            BigDecimal brInt = ZERO.setScale(2, RoundingMode.UNNECESSARY);

            int gtCnt = 0;
            BigDecimal gtBal = ZERO.setScale(2, RoundingMode.UNNECESSARY);
            BigDecimal gtInt = ZERO.setScale(2, RoundingMode.UNNECESSARY);

            byte[] acBuf = readRecord(acctin, ACCT_LEN);
            byte[] txBuf = readRecord(txnin, TXN_LEN);

            while (acBuf != null) {
                long acNo = parseLong(acBuf, 0, 8);
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acBuf, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!isLowValues(wsPrevBranch)) {
                        writeTotalLine(rptout, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                        brInt = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = ascii(acBuf, 8, 2);
                int acOpenYy = parseInt(acBuf, 14, 2);
                int acOpenMm = parseInt(acBuf, 16, 2);
                int acOpenDd = parseInt(acBuf, 18, 2);
                BigDecimal acBal = parseSignedDecimal(acBuf, 20, 11, 2);
                BigDecimal acLastInt = parseSignedDecimal(acBuf, 31, 9, 2);
                char acStatus = (char) (acBuf[40] & 0xFF);
                BigDecimal acYtdInt = parseSignedDecimal(acBuf, 41, 7, 2);
                byte[] acName12 = Arrays.copyOfRange(acBuf, 48, 60);

                BigDecimal wsAccum = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                int wsWdCnt = 0;
                BigDecimal wsInt = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                BigDecimal wsTax = ZERO.setScale(1, RoundingMode.UNNECESSARY);
                BigDecimal wsFee = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                BigDecimal wsExcFee = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions: TX-NO < AC-NO
                while (txBuf != null && parseLong(txBuf, 0, 8) < acNo) {
                    wsRejSeq++;
                    writeReject(rejout, wsRejSeq, "E1", txBuf);
                    txBuf = readRecord(txnin, TXN_LEN);
                }

                // Matching transactions: TX-NO == AC-NO
                while (txBuf != null && parseLong(txBuf, 0, 8) == acNo) {
                    if (!isAllDigits(txBuf, 17, 9)) {
                        wsRejSeq++;
                        writeReject(rejout, wsRejSeq, "E2", txBuf);
                    } else {
                        String txDate = ascii(txBuf, 8, 8);
                        if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
                            wsRejSeq++;
                            writeReject(rejout, wsRejSeq, "E4", txBuf);
                        } else if (acStatus == 'C') {
                            wsRejSeq++;
                            writeReject(rejout, wsRejSeq, "E5", txBuf);
                        } else {
                            int txYyyy = parseInt(txBuf, 8, 4);
                            int txMm = parseInt(txBuf, 12, 2);
                            int txDd = parseInt(txBuf, 14, 2);
                            int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                            int wsDays = wsTxnDay - wsLastDay;
                            wsAccum = truncateScale(
                                wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))),
                                12, 2, true
                            );
                            wsLastDay = wsTxnDay;

                            char txCode = (char) (txBuf[16] & 0xFF);
                            BigDecimal txAmt = parseUnsignedDecimal(txBuf, 17, 9, 2);
                            switch (txCode) {
                                case 'D': {
                                    BigDecimal next = acBal.add(txAmt);
                                    if (next.abs().compareTo(MAX_AC_BAL) > 0) {
                                        wsRejSeq++;
                                        writeReject(rejout, wsRejSeq, "E6", txBuf);
                                    } else {
                                        acBal = next;
                                    }
                                    break;
                                }
                                case 'W': {
                                    acBal = truncateScale(acBal.subtract(txAmt), 9, 2, true);
                                    wsWdCnt = (wsWdCnt + 1) % 10;
                                    break;
                                }
                                case 'R': {
                                    acBal = truncateScale(acBal.add(txAmt), 9, 2, true);
                                    wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                    break;
                                }
                                case 'F': {
                                    acBal = truncateScale(acBal.subtract(txAmt), 9, 2, true);
                                    break;
                                }
                                default: {
                                    wsRejSeq++;
                                    writeReject(rejout, wsRejSeq, "E3", txBuf);
                                    break;
                                }
                            }
                        }
                    }
                    txBuf = readRecord(txnin, TXN_LEN);
                }

                // REQ-14: January resets YTD interest even for closed accounts
                if (prmMm == 1) {
                    acYtdInt = ZERO.setScale(2, RoundingMode.UNNECESSARY);
                }

                // REQ-15: Skip interest and fees for closed accounts
                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int remDays = wsRunDay - wsLastDay + 1;
                    wsAccum = truncateScale(
                        wsAccum.add(acBal.multiply(BigDecimal.valueOf(remDays))),
                        12, 2, true
                    );

                    if (acStatus != 'H') {
                        if (wsAccum.compareTo(ZERO) < 0) {
                            wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                                .divide(bdYearDays, 2, RoundingMode.DOWN);
                            wsInt = truncateScale(wsInt, 7, 2, true);
                            wsTax = ZERO.setScale(1, RoundingMode.UNNECESSARY);
                        } else {
                            int totalDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = wsAccum.divide(
                                BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP
                            );
                            for (int i = 0; i < rateCnt; i++) {
                                RateEntry re = rates[i];
                                if (re.type.equals(acType)
                                    && wsAvg.compareTo(BigDecimal.valueOf(re.minBal)) >= 0) {
                                    wsRate = re.rate;
                                }
                            }
                            // 4200-LOYALTY
                            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                            int wsAge = wsRunDay - wsOpenDay;
                            if ("SV".equals(acType) && wsAge > 1095) {
                                wsRate = truncateScale(wsRate.add(LOYALTY_BONUS), 1, 4, false);
                            }
                            BigDecimal wsDaily = wsRate.divide(bdYearDays, 8, RoundingMode.DOWN);
                            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                            wsInt = truncateScale(wsInt, 7, 2, true);
                            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                            wsTax = truncateScale(wsTax, 5, 1, false);
                            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                                wsTax = ZERO.setScale(1, RoundingMode.UNNECESSARY);
                            }
                        }

                        // REQ-27: Post interest and tax
                        acBal = truncateScale(acBal.add(wsInt).subtract(wsTax), 9, 2, true);
                        acLastInt = wsInt;
                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(MAX_YTD_INT) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = nextYtd;
                        }
                    }

                    // 5000-FEES
                    if ("CK".equals(acType) && prmFeeSw == 'Y'
                        && acBal.compareTo(FEE_BAL_LIMIT) < 0) {
                        wsFee = MIN_BAL_FEE;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
                            wsFee = truncateScale(wsFee, 5, 2, false);
                        }
                        acBal = truncateScale(acBal.subtract(wsFee), 9, 2, true);
                    }
                    if ("SV".equals(acType) && wsWdCnt > 6) {
                        wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_WD_FEE);
                        wsExcFee = truncateScale(wsExcFee, 3, 2, false);
                        acBal = truncateScale(acBal.subtract(wsExcFee), 9, 2, true);
                    }
                }

                // Write updated ACCTOUT record (preserving untouched bytes)
                writeSignedDecimal(acBuf, 20, 11, 2, acBal);
                writeSignedDecimal(acBuf, 31, 9, 2, acLastInt);
                writeSignedDecimal(acBuf, 41, 7, 2, acYtdInt);
                acctout.write(acBuf);

                // Write RPTOUT detail line
                BigDecimal totalFee = truncateScale(wsFee.add(wsExcFee), 5, 2, false);
                writeDetailLine(rptout, acNo, acName12, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                // Accumulate branch and grand totals
                brCnt = (brCnt + 1) % 1000;
                brBal = truncateScale(brBal.add(acBal), 11, 2, true);
                brInt = truncateScale(brInt.add(wsInt), 9, 2, true);

                gtCnt = (gtCnt + 1) % 100000;
                gtBal = truncateScale(gtBal.add(acBal), 11, 2, true);
                gtInt = truncateScale(gtInt.add(wsInt), 9, 2, true);

                acBuf = readRecord(acctin, ACCT_LEN);
            }

            // Remaining orphan transactions
            while (txBuf != null) {
                wsRejSeq++;
                writeReject(rejout, wsRejSeq, "E1", txBuf);
                txBuf = readRecord(txnin, TXN_LEN);
            }

            // Final BRANCH and TOTAL lines
            writeTotalLine(rptout, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotalLine(rptout, "TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), gtCnt, gtBal, gtInt);

            return 0;
        }
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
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

    private static int dayNumber(int year, int month, int day) {
        int quot = year / 4;
        int rem = year % 4;
        int dayno = year * 365 + quot + CUM_DAY[month] + day;
        if (rem == 0 && month < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static boolean isLowValues(byte[] b) {
        for (byte x : b) {
            if (x != 0) {
                return false;
            }
        }
        return true;
    }

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int c = buf[i] & 0xFF;
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static String ascii(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static int parseInt(byte[] buf, int off, int len) {
        int val = 0;
        for (int i = off; i < off + len; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        return val;
    }

    private static long parseLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len; i++) {
            val = val * 10 + ((buf[i] & 0xFF) - '0');
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        String s = ascii(buf, off, len);
        return new BigDecimal(s).movePointLeft(scale).setScale(scale, RoundingMode.UNNECESSARY);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        char[] chars = new char[len];
        for (int i = 0; i < len - 1; i++) {
            chars[i] = (char) (buf[off + i] & 0xFF);
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int digit = -1;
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
        if (digit < 0) {
            throw new IllegalArgumentException("Invalid overpunch char: " + last);
        }
        chars[len - 1] = (char) ('0' + digit);
        BigDecimal val = new BigDecimal(new String(chars)).movePointLeft(scale);
        if (neg) {
            val = val.negate();
        }
        return val.setScale(scale, RoundingMode.UNNECESSARY);
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, int scale, BigDecimal val) {
        BigDecimal v = truncateScale(val, len - scale, scale, true);
        boolean neg = v.signum() < 0;
        String digits = v.abs().movePointRight(scale).setScale(0, RoundingMode.DOWN).toPlainString();
        if (digits.length() > len) {
            digits = digits.substring(digits.length() - len);
        }
        int pad = len - digits.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < digits.length() - 1; i++) {
            buf[off + pad + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        buf[off + len - 1] = (byte) over;
    }

    private static BigDecimal truncateScale(BigDecimal val, int intDigits, int scale, boolean signed) {
        BigDecimal v = val.setScale(scale, RoundingMode.DOWN);
        if (!signed && v.signum() < 0) {
            v = v.abs();
        }
        BigDecimal mod = BigDecimal.TEN.pow(intDigits);
        BigDecimal unscaled = v.abs().movePointRight(scale);
        BigDecimal modUnscaled = mod.movePointRight(scale);
        BigDecimal rem = unscaled.remainder(modUnscaled);
        BigDecimal res = rem.movePointLeft(scale).setScale(scale, RoundingMode.UNNECESSARY);
        if (signed && v.signum() < 0 && res.signum() != 0) {
            res = res.negate();
        }
        return res;
    }

    private static void writeReject(OutputStream out, int seq, String code, byte[] txnRec) throws IOException {
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        String seqStr = String.format("%04d", seq % 10000);
        copyAscii(rec, 0, seqStr);
        copyAscii(rec, 4, code);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        out.write(rec);
    }

    private static void writeDetailLine(
        OutputStream out,
        long acNo,
        byte[] acName12,
        BigDecimal acBal,
        BigDecimal wsInt,
        BigDecimal wsTax,
        BigDecimal totalFee,
        BigDecimal wsRate,
        char wsFlag
    ) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        copyAscii(rec, 0, String.format("%08d", acNo));
        System.arraycopy(acName12, 0, rec, 9, 12);
        copyAscii(rec, 22, formatRdBal(acBal));
        copyAscii(rec, 36, formatRdInt(wsInt));
        copyAscii(rec, 48, formatRdTax(wsTax));
        copyAscii(rec, 56, formatRdFee(totalFee));
        copyAscii(rec, 63, formatRdRate(wsRate));
        rec[70] = (byte) wsFlag;

        out.write(rec);
    }

    private static void writeTotalLine(
        OutputStream out,
        String label,
        byte[] branch,
        int cnt,
        BigDecimal bal,
        BigDecimal interest
    ) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        copyAscii(rec, 0, label);
        System.arraycopy(branch, 0, rec, 9, 4);
        copyAscii(rec, 14, formatRlCnt(cnt));
        copyAscii(rec, 21, formatRlBal(bal));
        copyAscii(rec, 40, formatRlInt(interest));

        out.write(rec);
    }

    private static void copyAscii(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) (s.charAt(i) & 0xFF);
        }
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatRdBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = formatWithCommas(v.abs(), 2);
        return padLeft(num, 12) + (neg ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = formatWithCommas(v.abs(), 2);
        return padLeft(num, 9) + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 (7 chars; blank when zero)
    private static String formatRdTax(BigDecimal v) {
        if (v.signum() == 0) {
            return "       ";
        }
        String num = formatWithCommas(v.abs(), 1);
        return padLeft(num, 7);
    }

    // ZZ9.99 (6 chars; blank when zero)
    private static String formatRdFee(BigDecimal v) {
        if (v.signum() == 0) {
            return "      ";
        }
        String num = v.abs().setScale(2, RoundingMode.DOWN).toPlainString();
        return padLeft(num, 6);
    }

    // 9.9(4) (6 chars)
    private static String formatRdRate(BigDecimal v) {
        return v.abs().setScale(4, RoundingMode.DOWN).toPlainString();
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        String num = formatWithCommas(BigDecimal.valueOf(cnt), 0);
        return padLeft(num, 6);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = "$" + formatWithCommas(v.abs(), 2);
        return padLeft(num, 17) + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatRlInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = (neg ? "-" : "") + formatWithCommas(v.abs(), 2);
        return padLeft(num, 16);
    }

    private static String formatWithCommas(BigDecimal absVal, int scale) {
        String s = absVal.setScale(scale, RoundingMode.DOWN).toPlainString();
        int dot = s.indexOf('.');
        String intPart = (dot >= 0) ? s.substring(0, dot) : s;
        String fracPart = (dot >= 0) ? s.substring(dot) : "";
        StringBuilder sb = new StringBuilder();
        int n = intPart.length();
        for (int i = 0; i < n; i++) {
            if (i > 0 && (n - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(intPart.charAt(i));
        }
        sb.append(fracPart);
        return sb.toString();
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
}
