import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal FEE_CK = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXC_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ONE_THOUSAND = new BigDecimal("1000");

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Work areas
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private long wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4);
    private BigDecimal wsAccum = BigDecimal.ZERO.setScale(2);
    private long wsAvg;
    private BigDecimal wsInt = BigDecimal.ZERO.setScale(2);
    private BigDecimal wsTax = BigDecimal.ZERO.setScale(1);
    private BigDecimal wsFee = BigDecimal.ZERO.setScale(2);
    private BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2);
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private String wsFlag = " ";

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2);

    // Parm fields
    private long prmRunDate;
    private int prmMm;
    private String prmFeeSw;

    // Current account fields
    private long acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private String acStatus;
    private BigDecimal acYtdInt;
    private String acName;
    private String acFiller;

    // Current transaction fields
    private String txRaw;
    private long txNo;
    private long txDate;
    private String txCode;
    private BigDecimal txAmt;
    private boolean txAmtNumeric;

    // File data & cursors
    private byte[] acctBytes;
    private int acctPos = 0;
    private boolean acctEof = false;

    private byte[] txnBytes;
    private int txnPos = 0;
    private boolean txnEof = false;

    private final StringBuilder newOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        byte[] parmBytes = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateBytes = Files.readAllBytes(dir.resolve("RATEIN"));
        acctBytes = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnBytes = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmBytes.length < 20) {
            writeOutputs(dir);
            return 12;
        }

        String parmRec = new String(parmBytes, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = parseUnsigned(parmRec.substring(0, 8));
        prmMm = (int) parseUnsigned(parmRec.substring(4, 6));
        prmFeeSw = parmRec.substring(8, 9);

        // Load rate table (up to 12 entries)
        int ratePos = 0;
        while (ratePos + 20 <= rateBytes.length) {
            if (rateCnt < 12) {
                String rec = new String(rateBytes, ratePos, 20, StandardCharsets.ISO_8859_1);
                reType[rateCnt] = rec.substring(0, 2);
                reMin[rateCnt] = parseUnsigned(rec.substring(2, 11));
                reRate[rateCnt] = parseUnsignedDecimal(rec.substring(11, 16), 4);
                rateCnt++;
            }
            ratePos += 20;
        }

        int runYyyy = (int) (prmRunDate / 10000);
        int runMm = (int) ((prmRunDate / 100) % 100);
        int runDd = (int) (prmRunDate % 100);
        DayResult runDr = dayNumber(runYyyy, runMm, runDd);
        wsRunDay = runDr.dayNo;
        wsYearDays = (runDr.rem == 0) ? 366 : 365;

        wsStartDate = runYyyy * 10000L + runMm * 100L + 1L;
        wsStartDay = dayNumber(runYyyy, runMm, 1).dayNo;

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\0\0\0\0")) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }
            wsAccum = BigDecimal.ZERO.setScale(2);
            wsWdCnt = 0;
            wsInt = BigDecimal.ZERO.setScale(2);
            wsTax = BigDecimal.ZERO.setScale(1);
            wsFee = BigDecimal.ZERO.setScale(2);
            wsExcFee = BigDecimal.ZERO.setScale(2);
            wsFlag = " ";
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                processOrphan();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
            }
            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2);
            }
            if (!"C".equals(acStatus)) {
                processInterest();
                processFees();
            }
            writeAccount();
            readAcct();
        }

        while (!txnEof) {
            processOrphan();
        }
        writeBranchTotal();
        writeReportTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return 0;
    }

    private void processOrphan() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
        wsRejCode = "  ";
        if (!txAmtNumeric) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if ("C".equals(acStatus)) {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }
        int ty = (int) (txDate / 10000);
        int tm = (int) ((txDate / 100) % 100);
        int td = (int) (txDate % 100);
        int wsTxnDay = dayNumber(ty, tm, td).dayNo;
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case "D": {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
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
                wsRejCode = "E3";
                break;
        }
        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void processInterest() {
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        if ("H".equals(acStatus)) {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            wsDays = wsRunDay - wsStartDay + 1;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }
            int openYyyy = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd).dayNo;
            int wsAge = wsRunDay - wsOpenDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = wsRate.add(RATE_LOYALTY);
            }
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1);
            }
        }
        acBal = acBal.add(wsInt).subtract(wsTax).setScale(2, RoundingMode.DOWN);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD_INT) > 0) {
            wsFlag = "*";
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(ONE_THOUSAND) < 0) {
            wsFee = FEE_CK;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.abs();
            }
            acBal = acBal.subtract(wsFee);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(FEE_EXC_UNIT).setScale(2, RoundingMode.DOWN);
            acBal = acBal.subtract(wsExcFee);
        }
    }

    private void writeAccount() {
        newOut.append(padLeftZero(acNo, 8));
        newOut.append(acType);
        newOut.append(acBranch);
        newOut.append(padLeftZero(acOpenYy, 2));
        newOut.append(padLeftZero(acOpenMm, 2));
        newOut.append(padLeftZero(acOpenDd, 2));
        newOut.append(formatSigned(acBal, 11, 2));
        newOut.append(formatSigned(acLastInt, 9, 2));
        newOut.append(acStatus);
        newOut.append(formatSigned(acYtdInt, 7, 2));
        newOut.append(acName);
        newOut.append(acFiller);

        wsFee = wsFee.add(wsExcFee);
        StringBuilder line = new StringBuilder(90);
        line.append(padLeftZero(acNo, 8));
        line.append(' ');
        line.append(acName, 0, 12);
        line.append(' ');
        line.append(formatRdBal(acBal));
        line.append(' ');
        line.append(formatRdInt(wsInt));
        line.append(' ');
        line.append(formatRdTax(wsTax));
        line.append(' ');
        line.append(formatRdFee(wsFee));
        line.append(' ');
        line.append(formatRdRate(wsRate));
        line.append(' ');
        line.append(wsFlag);
        line.append(" ".repeat(19));
        rptOut.append(line);

        brCnt++;
        gtCnt++;
        brBal = brBal.add(acBal);
        gtBal = gtBal.add(acBal);
        brInt = brInt.add(wsInt);
        gtInt = gtInt.add(wsInt);
    }

    private void writeBranchTotal() {
        writeReportTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2);
        brInt = BigDecimal.ZERO.setScale(2);
    }

    private void writeReportTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder line = new StringBuilder(90);
        line.append(padRightSpace(text, 8));
        line.append(' ');
        line.append(padRightSpace(branch, 4));
        line.append(' ');
        line.append(formatRlCnt(cnt));
        line.append(' ');
        line.append(formatRlBal(bal));
        line.append(' ');
        line.append(formatRlInt(intl));
        line.append(" ".repeat(34));
        rptOut.append(line);
    }

    private void writeReject() {
        wsRejSeq++;
        rejOut.append(padLeftZero(wsRejSeq, 4));
        rejOut.append(wsRejCode);
        rejOut.append(txRaw);
        rejOut.append("    ");
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void readAcct() {
        if (acctPos + 80 > acctBytes.length) {
            acctEof = true;
            return;
        }
        String rec = new String(acctBytes, acctPos, 80, StandardCharsets.ISO_8859_1);
        acctPos += 80;
        acNo = parseUnsigned(rec.substring(0, 8));
        acType = rec.substring(8, 10);
        acBranch = rec.substring(10, 14);
        acOpenYy = (int) parseUnsigned(rec.substring(14, 16));
        acOpenMm = (int) parseUnsigned(rec.substring(16, 18));
        acOpenDd = (int) parseUnsigned(rec.substring(18, 20));
        acBal = parseSignedDecimal(rec.substring(20, 31), 2);
        acLastInt = parseSignedDecimal(rec.substring(31, 40), 2);
        acStatus = rec.substring(40, 41);
        acYtdInt = parseSignedDecimal(rec.substring(41, 48), 2);
        acName = rec.substring(48, 68);
        acFiller = rec.substring(68, 80);
    }

    private void readTxn() {
        if (txnPos + 40 > txnBytes.length) {
            txnEof = true;
            return;
        }
        txRaw = new String(txnBytes, txnPos, 40, StandardCharsets.ISO_8859_1);
        txnPos += 40;
        txNo = parseUnsigned(txRaw.substring(0, 8));
        txDate = parseUnsigned(txRaw.substring(8, 16));
        txCode = txRaw.substring(16, 17);
        String amtStr = txRaw.substring(17, 26);
        txAmtNumeric = isAllDigits(amtStr);
        if (txAmtNumeric) {
            txAmt = parseUnsignedDecimal(amtStr, 2);
        } else {
            txAmt = BigDecimal.ZERO.setScale(2);
        }
    }

    private static final class DayResult {
        final int dayNo;
        final int rem;
        DayResult(int dayNo, int rem) {
            this.dayNo = dayNo;
            this.rem = rem;
        }
    }

    private static DayResult dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo--;
        }
        return new DayResult(dayNo, rem);
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static long parseUnsigned(String s) {
        return Long.parseLong(s.trim());
    }

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        return BigDecimal.valueOf(Long.parseLong(s), scale);
    }

    private static BigDecimal parseSignedDecimal(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        int lastDigit;
        if (last >= '0' && last <= '9') {
            lastDigit = last - '0';
        } else if (last == '{') {
            lastDigit = 0;
        } else if (last >= 'A' && last <= 'I') {
            lastDigit = last - 'A' + 1;
        } else if (last == '}') {
            neg = true;
            lastDigit = 0;
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            lastDigit = last - 'J' + 1;
        } else {
            throw new IllegalArgumentException("Invalid overpunch char: " + last);
        }
        long val = Long.parseLong(s.substring(0, len - 1)) * 10L + lastDigit;
        if (neg) val = -val;
        return BigDecimal.valueOf(val, scale);
    }

    private static String formatSigned(BigDecimal val, int totalDigits, int scale) {
        long unscaled = val.setScale(scale, RoundingMode.DOWN).unscaledValue().longValue();
        boolean neg = unscaled < 0;
        long abs = Math.abs(unscaled);
        String digits = padLeftZero(abs, totalDigits);
        int lastDigit = digits.charAt(totalDigits - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        return digits.substring(0, totalDigits - 1) + overpunch;
    }

    private static String padLeftZero(long val, int width) {
        String s = Long.toString(val);
        if (s.length() >= width) return s.substring(s.length() - width);
        return "0".repeat(width - s.length()) + s;
    }

    private static String padRightSpace(String s, int width) {
        if (s.length() >= width) return s.substring(0, width);
        return s + " ".repeat(width - s.length());
    }

    // Z,ZZZ,ZZ9.99-  (13 chars)
    private static String formatRdBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = formatGrouped(abs, "Z,ZZZ,ZZ9.99");
        return s + (neg ? '-' : ' ');
    }

    // ZZ,ZZ9.99CR  (11 chars)
    private static String formatRdInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = formatGrouped(abs, "ZZ,ZZ9.99");
        return s + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO  (7 chars)
    private static String formatRdTax(BigDecimal val) {
        if (val.signum() == 0) return "       ";
        return formatGrouped(val.abs().setScale(1, RoundingMode.DOWN), "Z,ZZ9.9");
    }

    // ZZ9.99 BLANK WHEN ZERO  (6 chars)
    private static String formatRdFee(BigDecimal val) {
        if (val.signum() == 0) return "      ";
        return formatGrouped(val.abs().setScale(2, RoundingMode.DOWN), "ZZ9.99");
    }

    // 9.9(4)  (6 chars)
    private static String formatRdRate(BigDecimal val) {
        BigDecimal v = val.abs().setScale(4, RoundingMode.DOWN);
        return v.toPlainString();
    }

    // ZZ,ZZ9  (6 chars)
    private static String formatRlCnt(int val) {
        return formatGrouped(BigDecimal.valueOf(val), "ZZ,ZZ9");
    }

    // $$,$$$,$$$,$$9.99-  (18 chars)
    private static String formatRlBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String pattern = "$$,$$$,$$$,$$9.99";
        String digits = digitsForPattern(abs, pattern);
        char[] out = pattern.toCharArray();
        int di = digits.length() - 1;
        for (int i = out.length - 1; i >= 0; i--) {
            char p = out[i];
            if (p == '$' || p == '9') {
                out[i] = digits.charAt(di--);
            }
        }
        // Suppress leading zeros and commas, place '$' immediately before first significant digit
        boolean started = false;
        int lastSuppressed = -1;
        for (int i = 0; i < out.length; i++) {
            char p = pattern.charAt(i);
            if (p == '$' || p == ',') {
                if (!started) {
                    if (p == '$' && out[i] != '0') {
                        started = true;
                    } else {
                        out[i] = ' ';
                        lastSuppressed = i;
                    }
                }
            } else {
                started = true;
            }
        }
        if (lastSuppressed >= 0) {
            out[lastSuppressed] = '$';
        }
        return new String(out) + (neg ? '-' : ' ');
    }

    // -,---,---,--9.99  (16 chars)
    private static String formatRlInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String pattern = "-,---,---,--9.99";
        String digits = digitsForPattern(abs, pattern);
        char[] out = pattern.toCharArray();
        int di = digits.length() - 1;
        for (int i = out.length - 1; i >= 0; i--) {
            char p = out[i];
            if (p == '-' || p == '9') {
                out[i] = digits.charAt(di--);
            }
        }
        boolean started = false;
        int lastSuppressed = -1;
        for (int i = 0; i < out.length; i++) {
            char p = pattern.charAt(i);
            if (p == '-' || p == ',') {
                if (!started) {
                    if (p == '-' && out[i] != '0') {
                        started = true;
                    } else {
                        out[i] = ' ';
                        lastSuppressed = i;
                    }
                }
            } else {
                started = true;
            }
        }
        if (neg && lastSuppressed >= 0) {
            out[lastSuppressed] = '-';
        }
        return new String(out);
    }

    private static String formatGrouped(BigDecimal absVal, String pattern) {
        String digits = digitsForPattern(absVal, pattern);
        char[] out = pattern.toCharArray();
        int di = digits.length() - 1;
        for (int i = out.length - 1; i >= 0; i--) {
            char p = out[i];
            if (p == 'Z' || p == '9') {
                out[i] = digits.charAt(di--);
            }
        }
        boolean started = false;
        for (int i = 0; i < out.length; i++) {
            char p = pattern.charAt(i);
            if (p == 'Z' || p == ',') {
                if (!started) {
                    if (p == 'Z' && out[i] != '0') {
                        started = true;
                    } else {
                        out[i] = ' ';
                    }
                }
            } else {
                started = true;
            }
        }
        return new String(out);
    }

    private static String digitsForPattern(BigDecimal absVal, String pattern) {
        int count = 0;
        for (int i = 0; i < pattern.length(); i++) {
            char c = pattern.charAt(i);
            if (c == 'Z' || c == '9' || c == '$' || c == '-') count++;
        }
        String raw = absVal.unscaledValue().toString();
        if (raw.length() >= count) return raw.substring(raw.length() - count);
        return "0".repeat(count - raw.length()) + raw;
    }
}
