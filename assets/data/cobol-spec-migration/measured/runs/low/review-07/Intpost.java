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

    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_1 = BigDecimal.ONE;
    private static final BigDecimal BD_2_50 = new BigDecimal("2.50");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_1000 = new BigDecimal("1000");

    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_AC_YTD = new BigDecimal("99999.99");
    private static final BigDecimal MAX_AC_LAST = new BigDecimal("9999999.99");
    private static final BigDecimal MAX_WS_INT = new BigDecimal("9999999.99");
    private static final BigDecimal MAX_WS_TAX = new BigDecimal("99999.9");
    private static final BigDecimal MAX_WS_FEE = new BigDecimal("99999.99");
    private static final BigDecimal MAX_WS_EXC_FEE = new BigDecimal("999.99");
    private static final BigDecimal MAX_BR_BAL = new BigDecimal("99999999999.99");
    private static final BigDecimal MAX_BR_INT = new BigDecimal("999999999.99");

    private static final String LOW_VALUES = "\0\0\0\0";

    private static final class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    private final Path dir;
    private byte[] acctData;
    private byte[] txnData;
    private int acctPos = 0;
    private int txnPos = 0;
    private boolean acctEof = false;
    private boolean txnEof = false;
    private String acctRec = null;
    private String txnRec = null;

    private final StringBuilder newOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    private int prmRunDate;
    private int prmMm;
    private char prmFeeSw;

    private int rateCnt = 0;
    private final RateEntry[] rates = new RateEntry[12];

    private int wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES;
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = BigDecimal.ZERO;
    private BigDecimal wsInt = BigDecimal.ZERO;
    private BigDecimal wsTax = BigDecimal.ZERO;
    private BigDecimal wsFee = BigDecimal.ZERO;
    private BigDecimal wsExcFee = BigDecimal.ZERO;
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO;
    private BigDecimal brInt = BigDecimal.ZERO;
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO;
    private BigDecimal gtInt = BigDecimal.ZERO;

    // Current account fields
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;
    private String acFiller;

    // Current txn fields
    private int txNo;
    private int txDate;
    private char txCode;
    private String txAmtRaw;
    private BigDecimal txAmt;

    private Intpost(Path dir) {
        this.dir = dir;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost(Path.of(args[0])).run();
        System.exit(rc);
    }

    private int run() throws IOException {
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            writeOutputs();
            return 12;
        }

        String parmRec = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmRec.substring(0, 8));
        prmMm = Integer.parseInt(parmRec.substring(4, 6));
        prmFeeSw = parmRec.charAt(8);

        int rPos = 0;
        while (rPos + 20 <= rateData.length) {
            String rec = new String(rateData, rPos, 20, StandardCharsets.ISO_8859_1);
            rPos += 20;
            if (rateCnt < 12) {
                RateEntry e = new RateEntry();
                e.type = rec.substring(0, 2);
                e.min = parseUnsigned(rec.substring(2, 11));
                e.rate = new BigDecimal(rec.substring(11, 16)).movePointLeft(4);
                rates[rateCnt++] = e;
            }
        }

        int yyyy = prmRunDate / 10000;
        int mm = (prmRunDate / 100) % 100;
        int dd = prmRunDate % 100;
        wsRunDay = dayNumber(yyyy, mm, dd);
        wsYearDays = (yyyy % 4 == 0) ? 366 : 365;
        wsStartDate = yyyy * 10000 + mm * 100 + 1;
        wsStartDay = dayNumber(yyyy, mm, 1);

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                writeOutputs();
                return 16;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals(LOW_VALUES)) {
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
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                reject("E1");
                readTxn();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
                readTxn();
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2);
            }
            if (acStatus != 'C') {
                processInterest();
                processFees();
            }

            writeAccount();
            readAcct();
        }

        while (!txnEof) {
            reject("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs();
        return 0;
    }

    private void writeOutputs() throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            return;
        }
        acctRec = new String(acctData, acctPos, 80, StandardCharsets.ISO_8859_1);
        acctPos += 80;
        acNo = (int) parseUnsigned(acctRec.substring(0, 8));
        acType = acctRec.substring(8, 10);
        acBranch = acctRec.substring(10, 14);
        acOpenYy = (int) parseUnsigned(acctRec.substring(14, 16));
        acOpenMm = (int) parseUnsigned(acctRec.substring(16, 18));
        acOpenDd = (int) parseUnsigned(acctRec.substring(18, 20));
        acBal = parseSigned(acctRec.substring(20, 31), 2);
        acLastInt = parseSigned(acctRec.substring(31, 40), 2);
        acStatus = acctRec.charAt(40);
        acYtdInt = parseSigned(acctRec.substring(41, 48), 2);
        acName = acctRec.substring(48, 68);
        acFiller = acctRec.substring(68, 80);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        txnRec = new String(txnData, txnPos, 40, StandardCharsets.ISO_8859_1);
        txnPos += 40;
        txNo = (int) parseUnsigned(txnRec.substring(0, 8));
        txDate = (int) parseUnsigned(txnRec.substring(8, 16));
        txCode = txnRec.charAt(16);
        txAmtRaw = txnRec.substring(17, 26);
        if (isAllDigits(txAmtRaw)) {
            txAmt = new BigDecimal(txAmtRaw).movePointLeft(2);
        } else {
            txAmt = BigDecimal.ZERO;
        }
    }

    private void processTxn() {
        if (!isAllDigits(txAmtRaw)) {
            reject("E2");
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            reject("E4");
            return;
        }
        if (acStatus == 'C') {
            reject("E5");
            return;
        }
        int yyyy = txDate / 10000;
        int mm = (txDate / 100) % 100;
        int dd = txDate % 100;
        int txnDay = dayNumber(yyyy, mm, dd);
        int days = (txnDay - wsLastDay) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        wsLastDay = txnDay;

        String rejCode = null;
        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_AC_BAL) > 0) {
                    rejCode = "E6";
                } else {
                    acBal = next;
                }
            }
            case 'W' -> {
                acBal = truncTo(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = truncTo(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = truncTo(acBal.subtract(txAmt), 9, 2);
            default -> rejCode = "E3";
        }
        if (rejCode != null) {
            reject(rejCode);
        }
    }

    private void processInterest() {
        int days = (wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(BD_0_18)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncTo(wsInt, 7, 2);
        } else {
            int monthDays = (wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal avg = wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP);
            long avgLong = avg.longValue() % 1000000000L;
            for (int i = 0; i < rateCnt; i++) {
                RateEntry e = rates[i];
                if (e.type.equals(acType) && avgLong >= e.min) {
                    wsRate = e.rate;
                }
            }
            int openYear = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int openDay = dayNumber(openYear, acOpenMm, acOpenDd);
            int age = wsRunDay - openDay;
            if ("SV".equals(acType) && age > 1095) {
                wsRate = wsRate.add(BD_0_0015).remainder(BigDecimal.TEN);
            }
            BigDecimal daily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(daily).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncTo(wsInt, 7, 2);
            wsTax = wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN).abs();
            wsTax = truncTo(wsTax, 5, 1);
            if (wsTax.compareTo(BD_1) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1);
            }
        }
        acBal = truncTo(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncTo(wsInt, 7, 2);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_AC_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(BD_1000) < 0) {
            wsFee = BD_7_50;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncTo(acBal.abs(), 5, 2);
            }
            acBal = truncTo(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncTo(BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50), 3, 2);
            acBal = truncTo(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccount() {
        newOut.append(String.format("%08d", acNo))
            .append(acType)
            .append(acBranch)
            .append(String.format("%02d%02d%02d", acOpenYy, acOpenMm, acOpenDd))
            .append(formatSigned(acBal, 9, 2))
            .append(formatSigned(acLastInt, 7, 2))
            .append(acStatus)
            .append(formatSigned(acYtdInt, 5, 2))
            .append(acName)
            .append(acFiller);

        wsFee = truncTo(wsFee.add(wsExcFee), 5, 2);

        StringBuilder r = new StringBuilder(90);
        r.append(String.format("%08d", acNo));
        r.append(' ');
        r.append(acName, 0, 12);
        r.append(' ');
        r.append(fmtBal(acBal));
        r.append(' ');
        r.append(fmtInt(wsInt));
        r.append(' ');
        r.append(fmtTax(wsTax));
        r.append(' ');
        r.append(fmtFee(wsFee));
        r.append(' ');
        r.append(fmtRate(wsRate));
        r.append(' ');
        r.append(wsFlag);
        while (r.length() < 90) {
            r.append(' ');
        }
        rptOut.append(r);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncTo(brBal.add(acBal), 11, 2);
        gtBal = truncTo(gtBal.add(acBal), 11, 2);
        brInt = truncTo(brInt.add(wsInt), 9, 2);
        gtInt = truncTo(gtInt.add(wsInt), 9, 2);
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO;
        brInt = BigDecimal.ZERO;
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder r = new StringBuilder(90);
        r.append(padRight(text, 8));
        r.append(' ');
        r.append(padRight(branch, 4));
        r.append(' ');
        r.append(fmtCnt(cnt));
        r.append(' ');
        r.append(fmtTotalBal(bal));
        r.append(' ');
        r.append(fmtTotalInt(intr));
        while (r.length() < 90) {
            r.append(' ');
        }
        rptOut.append(r);
    }

    private void reject(String code) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        rejOut.append(String.format("%04d", wsRejSeq))
            .append(code)
            .append(txnRec)
            .append("    ");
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

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsigned(String s) {
        return Long.parseLong(s);
    }

    private static BigDecimal parseSigned(String s, int scale) {
        char last = s.charAt(s.length() - 1);
        boolean neg = false;
        int lastDigit;
        if (last == '{') {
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
            lastDigit = last - '0';
        }
        String digits = s.substring(0, s.length() - 1) + (char) ('0' + lastDigit);
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        String digits = scaled.abs().unscaledValue().toString();
        int total = intDigits + scale;
        if (digits.length() > total) {
            digits = digits.substring(digits.length() - total);
        } else if (digits.length() < total) {
            digits = "0".repeat(total - digits.length()) + digits;
        }
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        return digits.substring(0, digits.length() - 1) + overpunch;
    }

    private static BigDecimal truncTo(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal mod = BigDecimal.TEN.pow(intDigits);
        BigDecimal abs = scaled.abs();
        if (abs.compareTo(mod) >= 0) {
            abs = abs.remainder(mod);
            return scaled.signum() < 0 ? abs.negate() : abs;
        }
        return scaled;
    }

    private static String padRight(String s, int width) {
        if (s.length() >= width) {
            return s.substring(0, width);
        }
        return s + " ".repeat(width - s.length());
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String fmtBal(BigDecimal val) {
        BigDecimal s = val.setScale(2, RoundingMode.DOWN);
        boolean neg = s.signum() < 0;
        String num = formatWithCommas(s.abs(), 7, 2);
        return padLeft(num, 12) + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String fmtInt(BigDecimal val) {
        BigDecimal s = val.setScale(2, RoundingMode.DOWN);
        boolean neg = s.signum() < 0;
        String num = formatWithCommas(s.abs(), 5, 2);
        return padLeft(num, 9) + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String fmtTax(BigDecimal val) {
        BigDecimal s = val.setScale(1, RoundingMode.DOWN);
        if (s.signum() == 0) {
            return "       ";
        }
        String num = formatWithCommas(s.abs(), 4, 1);
        return padLeft(num, 7);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String fmtFee(BigDecimal val) {
        BigDecimal s = val.setScale(2, RoundingMode.DOWN);
        if (s.signum() == 0) {
            return "      ";
        }
        String num = formatWithCommas(s.abs(), 3, 2);
        return padLeft(num, 6);
    }

    // PIC 9.9(4) (6 chars)
    private static String fmtRate(BigDecimal val) {
        BigDecimal s = val.setScale(4, RoundingMode.DOWN).abs();
        String digits = s.unscaledValue().toString();
        if (digits.length() > 5) {
            digits = digits.substring(digits.length() - 5);
        } else if (digits.length() < 5) {
            digits = "0".repeat(5 - digits.length()) + digits;
        }
        return digits.charAt(0) + "." + digits.substring(1);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String fmtCnt(int val) {
        String num = formatWithCommas(BigDecimal.valueOf(val), 5, 0);
        return padLeft(num, 6);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String fmtTotalBal(BigDecimal val) {
        BigDecimal s = val.setScale(2, RoundingMode.DOWN);
        boolean neg = s.signum() < 0;
        String num = "$" + formatWithCommas(s.abs(), 11, 2);
        return padLeft(num, 17) + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String fmtTotalInt(BigDecimal val) {
        BigDecimal s = val.setScale(2, RoundingMode.DOWN);
        boolean neg = s.signum() < 0;
        String num = (neg ? "-" : "") + formatWithCommas(s.abs(), 10, 2);
        return padLeft(num, 16);
    }

    private static String formatWithCommas(BigDecimal absVal, int intDigits, int scale) {
        String digits = absVal.setScale(scale, RoundingMode.DOWN).unscaledValue().toString();
        int total = intDigits + scale;
        if (digits.length() > total) {
            digits = digits.substring(digits.length() - total);
        } else if (digits.length() < total) {
            digits = "0".repeat(total - digits.length()) + digits;
        }
        String intPart = digits.substring(0, intDigits);
        String fracPart = digits.substring(intDigits);
        // Strip leading zeros from intPart, keeping last digit
        int firstNonZero = 0;
        while (firstNonZero < intDigits - 1 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        String trimmed = intPart.substring(firstNonZero);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < trimmed.length(); i++) {
            if (i > 0 && (trimmed.length() - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(trimmed.charAt(i));
        }
        if (scale > 0) {
            sb.append('.').append(fracPart);
        }
        return sb.toString();
    }

    private static String padLeft(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return " ".repeat(width - s.length()) + s;
    }
}
