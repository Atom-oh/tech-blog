import java.io.IOException;
import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };
    private static final MathContext MC = new MathContext(34, RoundingMode.DOWN);
    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal FEE_THRESHOLD = new BigDecimal("1000");
    private static final BigDecimal MAINT_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXCESS_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ONE = BigDecimal.ONE;

    private static final String LOW_BRANCH = "\0\0\0\0";

    private static class RateEntry {
        String type;
        BigDecimal min;
        BigDecimal rate;
    }

    private byte[] parmData;
    private byte[] rateData;
    private byte[] acctData;
    private byte[] txnData;

    private int acctPos = 0;
    private int txnPos = 0;
    private boolean acctEof = false;
    private boolean txnEof = false;
    private byte[] curAcct = new byte[80];
    private byte[] curTxn = new byte[40];

    private final List<RateEntry> rates = new ArrayList<>();

    private final List<byte[]> acctOut = new ArrayList<>();
    private final List<byte[]> rejOut = new ArrayList<>();
    private final List<byte[]> rptOut = new ArrayList<>();

    private String prmRunDate;
    private int prmYYYY;
    private int prmMM;
    private int prmDD;
    private char prmFeeSw;

    private String wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;

    private int wsPrevNo = 0;
    private String wsPrevBranch = LOW_BRANCH;

    private int wsLastDay;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO.setScale(4, RoundingMode.DOWN);
    private BigDecimal wsDaily;
    private BigDecimal wsAccum;
    private BigDecimal wsAvg;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private char wsFlag;
    private int wsRejSeq = 0;

    private int brCnt = 0;
    private BigDecimal brBal = ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = ZERO.setScale(2, RoundingMode.DOWN);

    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = ZERO.setScale(2, RoundingMode.DOWN);

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java -cp out Intpost <dir>");
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        try {
            if (parmData.length < 20) {
                return 12;
            }
            prmRunDate = getStr(parmData, 0, 8);
            prmYYYY = Integer.parseInt(prmRunDate.substring(0, 4));
            prmMM = Integer.parseInt(prmRunDate.substring(4, 6));
            prmDD = Integer.parseInt(prmRunDate.substring(6, 8));
            prmFeeSw = (char) (parmData[8] & 0xFF);

            loadRates();

            int[] runDn = dayNumber(prmYYYY, prmMM, prmDD);
            wsRunDay = runDn[0];
            wsYearDays = (runDn[1] == 0) ? 366 : 365;

            wsStartDate = String.format("%04d%02d01", prmYYYY, prmMM);
            wsStartDay = dayNumber(prmYYYY, prmMM, 1)[0];

            readAcct();
            readTxn();

            while (!acctEof) {
                int rc = processAccount();
                if (rc != 0) {
                    return rc;
                }
            }

            while (!txnEof) {
                reject("E1");
                readTxn();
            }

            writeBranchTotal();
            writeTotal("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
            return 0;
        } finally {
            writeRecords(dir.resolve("ACCTOUT"), acctOut);
            writeRecords(dir.resolve("REJOUT"), rejOut);
            writeRecords(dir.resolve("RPTOUT"), rptOut);
        }
    }

    private void loadRates() {
        int pos = 0;
        while (pos + 20 <= rateData.length && rates.size() < 12) {
            RateEntry e = new RateEntry();
            e.type = getStr(rateData, pos, 2);
            e.min = new BigDecimal(getStr(rateData, pos + 2, 9));
            String rateStr = getStr(rateData, pos + 11, 5);
            e.rate = new BigDecimal(rateStr.substring(0, 1) + "." + rateStr.substring(1));
            rates.add(e);
            pos += 20;
        }
    }

    private int processAccount() {
        int acNo = Integer.parseInt(getStr(curAcct, 0, 8));
        if (acNo <= wsPrevNo) {
            return 16;
        }
        wsPrevNo = acNo;

        String acType = getStr(curAcct, 8, 2);
        String acBranch = getStr(curAcct, 10, 4);
        int openYY = Integer.parseInt(getStr(curAcct, 14, 2));
        int openMM = Integer.parseInt(getStr(curAcct, 16, 2));
        int openDD = Integer.parseInt(getStr(curAcct, 18, 2));
        BigDecimal acBal = parseSigned(curAcct, 20, 11, 2);
        BigDecimal acLastInt = parseSigned(curAcct, 31, 9, 2);
        char acStatus = (char) (curAcct[40] & 0xFF);
        BigDecimal acYtdInt = parseSigned(curAcct, 41, 7, 2);
        String acName = getStr(curAcct, 48, 20);

        if (!acBranch.equals(wsPrevBranch)) {
            if (!LOW_BRANCH.equals(wsPrevBranch)) {
                writeBranchTotal();
            }
            wsPrevBranch = acBranch;
        }

        wsAccum = ZERO.setScale(2, RoundingMode.DOWN);
        wsWdCnt = 0;
        wsInt = ZERO.setScale(2, RoundingMode.DOWN);
        wsTax = ZERO.setScale(1, RoundingMode.DOWN);
        wsFee = ZERO.setScale(2, RoundingMode.DOWN);
        wsExcFee = ZERO.setScale(2, RoundingMode.DOWN);
        wsFlag = ' ';
        wsLastDay = wsStartDay;

        while (!txnEof && Integer.parseInt(getStr(curTxn, 0, 8)) < acNo) {
            reject("E1");
            readTxn();
        }

        while (!txnEof && Integer.parseInt(getStr(curTxn, 0, 8)) == acNo) {
            String rejCode = null;
            String txDate = getStr(curTxn, 8, 8);
            char txCode = (char) (curTxn[16] & 0xFF);
            String txAmtRaw = getStr(curTxn, 17, 9);

            if (!isAllDigits(txAmtRaw)) {
                rejCode = "E2";
            } else if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
                rejCode = "E4";
            } else if (acStatus == 'C') {
                rejCode = "E5";
            } else {
                int ty = Integer.parseInt(txDate.substring(0, 4));
                int tm = Integer.parseInt(txDate.substring(4, 6));
                int td = Integer.parseInt(txDate.substring(6, 8));
                int txDay = dayNumber(ty, tm, td)[0];
                int days = txDay - wsLastDay;
                wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(days))), 12, 2);
                wsLastDay = txDay;

                BigDecimal txAmt = new BigDecimal(txAmtRaw.substring(0, 7) + "." + txAmtRaw.substring(7));
                switch (txCode) {
                    case 'D': {
                        BigDecimal nextBal = acBal.add(txAmt);
                        if (fitsSigned(nextBal, 9, 2)) {
                            acBal = nextBal;
                        } else {
                            rejCode = "E6";
                        }
                        break;
                    }
                    case 'W':
                        acBal = truncateSigned(acBal.subtract(txAmt), 9, 2);
                        wsWdCnt = (wsWdCnt + 1) % 10;
                        break;
                    case 'R':
                        acBal = truncateSigned(acBal.add(txAmt), 9, 2);
                        wsWdCnt = (wsWdCnt + 9) % 10;
                        break;
                    case 'F':
                        acBal = truncateSigned(acBal.subtract(txAmt), 9, 2);
                        break;
                    default:
                        rejCode = "E3";
                        break;
                }
            }

            if (rejCode != null) {
                reject(rejCode);
            }
            readTxn();
        }

        if (prmMM == 1) {
            acYtdInt = ZERO.setScale(2, RoundingMode.DOWN);
        }

        if (acStatus != 'C') {
            // 4000-INTEREST
            int days = wsRunDay - wsLastDay + 1;
            wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(days))), 12, 2);

            if (acStatus != 'H') {
                boolean skipToPost = false;
                if (wsAccum.compareTo(ZERO) < 0) {
                    wsInt = truncateSigned(
                        wsAccum.multiply(OVERDRAFT_RATE).divide(BigDecimal.valueOf(wsYearDays), MC),
                        7, 2
                    );
                    skipToPost = true;
                }

                if (!skipToPost) {
                    int monthDays = wsRunDay - wsStartDay + 1;
                    wsAvg = truncateSigned(
                        wsAccum.divide(BigDecimal.valueOf(monthDays), MC).setScale(0, RoundingMode.HALF_UP),
                        9, 0
                    );
                    for (RateEntry re : rates) {
                        if (re.type.equals(acType) && wsAvg.compareTo(re.min) >= 0) {
                            wsRate = re.rate;
                        }
                    }
                    // 4200-LOYALTY
                    int openYYYY = (openYY < 50) ? (2000 + openYY) : (1900 + openYY);
                    int openDay = dayNumber(openYYYY, openMM, openDD)[0];
                    int age = wsRunDay - openDay;
                    if ("SV".equals(acType) && age > 1095) {
                        wsRate = truncateUnsigned(wsRate.add(LOYALTY_BONUS), 1, 4);
                    }

                    wsDaily = truncateUnsigned(
                        wsRate.divide(BigDecimal.valueOf(wsYearDays), MC),
                        1, 8
                    );
                    wsInt = truncateSigned(
                        wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                        7, 2
                    );
                    wsTax = truncateUnsigned(wsInt.multiply(TAX_RATE), 5, 1);
                    if (wsTax.compareTo(ONE) < 0) {
                        wsTax = ZERO.setScale(1, RoundingMode.DOWN);
                    }
                }

                // 4000-POST
                acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
                acLastInt = truncateSigned(wsInt, 7, 2);
                BigDecimal nextYtd = acYtdInt.add(wsInt);
                if (fitsSigned(nextYtd, 5, 2)) {
                    acYtdInt = nextYtd;
                } else {
                    wsFlag = '*';
                }
            }

            // 5000-FEES
            if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(FEE_THRESHOLD) < 0) {
                wsFee = MAINT_FEE;
                if (acBal.compareTo(wsFee) < 0) {
                    wsFee = truncateUnsigned(acBal, 5, 2);
                }
                acBal = truncateSigned(acBal.subtract(wsFee), 9, 2);
            }
            if ("SV".equals(acType) && wsWdCnt > 6) {
                wsExcFee = truncateUnsigned(
                    BigDecimal.valueOf(wsWdCnt - 6).multiply(EXCESS_FEE_UNIT),
                    3, 2
                );
                acBal = truncateSigned(acBal.subtract(wsExcFee), 9, 2);
            }
        }

        // 2000-WRITE
        byte[] outRec = Arrays.copyOf(curAcct, 80);
        writeSigned(outRec, 20, 11, 2, acBal);
        writeSigned(outRec, 31, 9, 2, acLastInt);
        writeSigned(outRec, 41, 7, 2, acYtdInt);
        acctOut.add(outRec);

        wsFee = truncateUnsigned(wsFee.add(wsExcFee), 5, 2);

        StringBuilder rpt = new StringBuilder(91);
        rpt.append(String.format("%08d", acNo));
        rpt.append(' ');
        rpt.append(acName, 0, 12);
        rpt.append(' ');
        rpt.append(formatBal(acBal));
        rpt.append(' ');
        rpt.append(formatInt(wsInt));
        rpt.append(' ');
        rpt.append(formatTax(wsTax));
        rpt.append(' ');
        rpt.append(formatFee(wsFee));
        rpt.append(' ');
        rpt.append(formatRate(wsRate));
        rpt.append(' ');
        rpt.append(wsFlag);
        while (rpt.length() < 90) {
            rpt.append(' ');
        }
        rptOut.add(rpt.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));

        brCnt += 1;
        gtCnt += 1;
        brBal = truncateSigned(brBal.add(acBal), 11, 2);
        gtBal = truncateSigned(gtBal.add(acBal), 11, 2);
        brInt = truncateSigned(brInt.add(wsInt), 9, 2);
        gtInt = truncateSigned(gtInt.add(wsInt), 9, 2);

        readAcct();
        return 0;
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO.setScale(2, RoundingMode.DOWN);
        brInt = ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder rpt = new StringBuilder(90);
        rpt.append(text);
        rpt.append(' ');
        rpt.append(branch);
        rpt.append(' ');
        rpt.append(formatCnt(cnt));
        rpt.append(' ');
        rpt.append(formatTotBal(bal));
        rpt.append(' ');
        rpt.append(formatTotInt(intl));
        while (rpt.length() < 90) {
            rpt.append(' ');
        }
        rptOut.add(rpt.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));
    }

    private void readAcct() {
        if (acctPos + 80 <= acctData.length) {
            System.arraycopy(acctData, acctPos, curAcct, 0, 80);
            acctPos += 80;
        } else {
            acctEof = true;
        }
    }

    private void readTxn() {
        if (txnPos + 40 <= txnData.length) {
            System.arraycopy(txnData, txnPos, curTxn, 0, 40);
            txnPos += 40;
        } else {
            txnEof = true;
        }
    }

    private void reject(String code) {
        wsRejSeq++;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seqBytes = String.format("%04d", wsRejSeq % 10000).getBytes(StandardCharsets.ISO_8859_1);
        byte[] codeBytes = code.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seqBytes, 0, rec, 0, 4);
        System.arraycopy(codeBytes, 0, rec, 4, 2);
        System.arraycopy(curTxn, 0, rec, 6, 40);
        rejOut.add(rec);
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[] { dayno, rem };
    }

    private static String getStr(byte[] data, int off, int len) {
        return new String(data, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return !s.isEmpty();
    }

    private static BigDecimal parseSigned(byte[] data, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len + 2);
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            sb.append((char) (data[off + i] & 0xFF));
        }
        char last = (char) (data[off + len - 1] & 0xFF);
        int digit;
        if (last == '{') {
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
            digit = last - '0';
        }
        sb.append((char) ('0' + digit));
        String digits = sb.toString();
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static void writeSigned(byte[] data, int off, int len, int scale, BigDecimal val) {
        BigDecimal v = truncateSigned(val, len - scale, scale);
        boolean neg = v.signum() < 0;
        String digits = v.abs().movePointRight(scale).toPlainString();
        while (digits.length() < len) {
            digits = "0" + digits;
        }
        if (digits.length() > len) {
            digits = digits.substring(digits.length() - len);
        }
        for (int i = 0; i < len - 1; i++) {
            data[off + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        data[off + len - 1] = (byte) overpunch;
    }

    private static boolean fitsSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        BigDecimal max = BigDecimal.TEN.pow(intDigits).subtract(BigDecimal.ONE.movePointLeft(scale));
        return scaled.compareTo(max) <= 0;
    }

    private static BigDecimal truncateSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal mod = BigDecimal.TEN.pow(intDigits);
        BigDecimal abs = scaled.abs().remainder(mod);
        if (abs.signum() == 0) {
            return ZERO.setScale(scale, RoundingMode.DOWN);
        }
        return scaled.signum() < 0 ? abs.negate() : abs;
    }

    private static BigDecimal truncateUnsigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        BigDecimal mod = BigDecimal.TEN.pow(intDigits);
        return scaled.remainder(mod);
    }

    private static String formatGrouped(BigDecimal val, int intDigits, int scale, boolean floatingDollar, boolean floatingMinus) {
        boolean neg = val.signum() < 0;
        String unscaled = val.abs().setScale(scale, RoundingMode.DOWN).movePointRight(scale).toPlainString();
        int totalDigits = intDigits + scale;
        while (unscaled.length() < totalDigits) {
            unscaled = "0" + unscaled;
        }
        if (unscaled.length() > totalDigits) {
            unscaled = unscaled.substring(unscaled.length() - totalDigits);
        }
        String intPart = unscaled.substring(0, intDigits);
        String fracPart = scale > 0 ? unscaled.substring(intDigits) : "";

        // Build pattern with commas from right to left for intPart
        StringBuilder intBuf = new StringBuilder();
        for (int i = 0; i < intDigits; i++) {
            if (i > 0 && (intDigits - i) % 3 == 0) {
                intBuf.append(',');
            }
            intBuf.append(intPart.charAt(i));
        }
        char[] arr = intBuf.toString().toCharArray();
        int firstNonZero = arr.length - 1; // keep last digit always
        for (int i = 0; i < arr.length - 1; i++) {
            if (arr[i] >= '1' && arr[i] <= '9') {
                firstNonZero = i;
                break;
            }
            arr[i] = ' ';
        }
        if (floatingDollar && firstNonZero > 0) {
            arr[firstNonZero - 1] = '$';
        } else if (floatingMinus && neg && firstNonZero > 0) {
            arr[firstNonZero - 1] = '-';
        }
        String res = new String(arr);
        if (scale > 0) {
            res += "." + fracPart;
        }
        return res;
    }

    private static String formatBal(BigDecimal val) {
        String body = formatGrouped(val, 7, 2, false, false);
        return body + (val.signum() < 0 ? "-" : " ");
    }

    private static String formatInt(BigDecimal val) {
        String body = formatGrouped(val, 5, 2, false, false);
        return body + (val.signum() < 0 ? "CR" : "  ");
    }

    private static String formatTax(BigDecimal val) {
        if (val.signum() == 0) {
            return "       ";
        }
        return formatGrouped(val, 4, 1, false, false);
    }

    private static String formatFee(BigDecimal val) {
        if (val.signum() == 0) {
            return "      ";
        }
        return formatGrouped(val, 3, 2, false, false);
    }

    private static String formatRate(BigDecimal val) {
        BigDecimal v = truncateUnsigned(val, 1, 4);
        return v.toPlainString();
    }

    private static String formatCnt(int cnt) {
        return formatGrouped(BigDecimal.valueOf(cnt), 5, 0, false, false);
    }

    private static String formatTotBal(BigDecimal val) {
        String body = formatGrouped(val, 11, 2, true, false);
        return body + (val.signum() < 0 ? "-" : " ");
    }

    private static String formatTotInt(BigDecimal val) {
        return formatGrouped(val, 10, 2, false, true);
    }

    private static void writeRecords(Path path, List<byte[]> records) throws IOException {
        if (records.isEmpty()) {
            Files.write(path, new byte[0]);
            return;
        }
        int recLen = records.get(0).length;
        byte[] all = new byte[records.size() * recLen];
        for (int i = 0; i < records.size(); i++) {
            System.arraycopy(records.get(i), 0, all, i * recLen, recLen);
        }
        Files.write(path, all);
    }
}
