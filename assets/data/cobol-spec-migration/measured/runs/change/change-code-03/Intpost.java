import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class Intpost {
    private static final int[] CUM_DAY = {
            0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4);
    private static final BigDecimal ZERO_8 = BigDecimal.ZERO.setScale(8);
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_MIN_BAL = new BigDecimal("1000.00");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal SV_EXC_UNIT = new BigDecimal("3.00");
    private static final BigDecimal LIMIT_9 = new BigDecimal("1000000000");
    private static final BigDecimal LIMIT_7 = new BigDecimal("10000000");
    private static final BigDecimal LIMIT_5 = new BigDecimal("100000");
    private static final BigDecimal LIMIT_3 = new BigDecimal("1000");
    private static final BigDecimal LIMIT_11 = new BigDecimal("100000000000");
    private static final BigDecimal LIMIT_12 = new BigDecimal("1000000000000");
    private static final BigDecimal LIMIT_1 = new BigDecimal("10");

    private static final String LOW_VALUES_4 = "\0\0\0\0";

    private record RateEntry(String type, BigDecimal min, BigDecimal rate) {}

    private final List<RateEntry> rateTable = new ArrayList<>(12);

    private InputStream acctIn;
    private InputStream txnIn;
    private OutputStream acctOut;
    private OutputStream rejOut;
    private OutputStream rptOut;

    private byte[] acctBuf = new byte[80];
    private boolean acctEof = false;
    private byte[] txnBuf = new byte[40];
    private boolean txnEof = false;

    private int prmRunDate;
    private int prmYYYY;
    private int prmMM;
    private int prmDD;
    private char prmFeeSw;

    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;
    private int wsLastDay;
    private int wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES_4;

    private int wsWdCnt = 0;
    private BigDecimal wsRate = ZERO_4;
    private BigDecimal wsDaily = ZERO_8;
    private BigDecimal wsAccum = ZERO_2;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = ZERO_1;
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Current account fields
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYY;
    private int acOpenMM;
    private int acOpenDD;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // Current transaction fields
    private int txNo;
    private int txDate;
    private char txCode;
    private String txAmtRaw;
    private BigDecimal txAmt;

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
             InputStream aIn = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream tIn = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream aOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream jOut = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream pOut = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            this.acctIn = aIn;
            this.txnIn = tIn;
            this.acctOut = aOut;
            this.rejOut = jOut;
            this.rptOut = pOut;

            byte[] parmBuf = readRecord(parmIn, 20);
            if (parmBuf == null) {
                return 12;
            }
            String parmStr = new String(parmBuf, StandardCharsets.ISO_8859_1);
            prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
            prmYYYY = Integer.parseInt(parmStr.substring(0, 4));
            prmMM = Integer.parseInt(parmStr.substring(4, 6));
            prmDD = Integer.parseInt(parmStr.substring(6, 8));
            prmFeeSw = parmStr.charAt(8);

            byte[] rateBuf;
            while ((rateBuf = readRecord(rateIn, 20)) != null) {
                if (rateTable.size() < 12) {
                    String rs = new String(rateBuf, StandardCharsets.ISO_8859_1);
                    String rType = rs.substring(0, 2);
                    BigDecimal rMin = new BigDecimal(rs.substring(2, 11));
                    BigDecimal rRate = parseUnsignedDecimal(rs.substring(11, 16), 4);
                    rateTable.add(new RateEntry(rType, rMin, rRate));
                }
            }

            int[] runDayInfo = dayNumber(prmYYYY, prmMM, prmDD);
            wsRunDay = runDayInfo[0];
            wsYearDays = (runDayInfo[1] == 0) ? 366 : 365;
            wsStartDate = prmYYYY * 10000 + prmMM * 100 + 1;
            wsStartDay = dayNumber(prmYYYY, prmMM, 1)[0];

            readAcct();
            readTxn();

            while (!acctEof) {
                if (acNo <= wsPrevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acNo);
                    return 16;
                }
                wsPrevNo = acNo;
                if (!acBranch.equals(wsPrevBranch)) {
                    if (!wsPrevBranch.equals(LOW_VALUES_4)) {
                        writeBranchTotal();
                    }
                    wsPrevBranch = acBranch;
                }
                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = ZERO_1;
                wsFee = ZERO_2;
                wsExcFee = ZERO_2;
                wsFlag = ' ';
                wsLastDay = wsStartDay;

                while (!txnEof && txNo < acNo) {
                    rejectTxn("E1");
                    readTxn();
                }
                while (!txnEof && txNo == acNo) {
                    processTxn();
                    readTxn();
                }

                if (prmMM == 1) {
                    acYtdInt = ZERO_2;
                }
                if (acStatus != 'C') {
                    calcInterest();
                    calcFees();
                }
                writeAccountAndDetail();
                readAcct();
            }

            while (!txnEof) {
                rejectTxn("E1");
                readTxn();
            }

            writeBranchTotal();
            writeTotal("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
            return 0;
        }
    }

    private void processTxn() throws IOException {
        if (!isAllDigits(txAmtRaw)) {
            rejectTxn("E2");
            return;
        }
        txAmt = parseUnsignedDecimal(txAmtRaw, 2);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            rejectTxn("E4");
            return;
        }
        if (acStatus == 'C') {
            rejectTxn("E5");
            return;
        }
        int ty = txDate / 10000;
        int tm = (txDate / 100) % 100;
        int td = txDate % 100;
        int wsTxnDay = dayNumber(ty, tm, td)[0];
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = trunc(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), LIMIT_12, 2);
        wsLastDay = wsTxnDay;

        String rejCode = null;
        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(LIMIT_9) >= 0) {
                    rejCode = "E6";
                } else {
                    acBal = next.setScale(2, RoundingMode.DOWN);
                }
            }
            case 'W' -> {
                acBal = trunc(acBal.subtract(txAmt), LIMIT_9, 2);
                wsWdCnt = (wsWdCnt + 1) % 100;
            }
            case 'R' -> {
                acBal = trunc(acBal.add(txAmt), LIMIT_9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 100;
            }
            case 'F' -> acBal = trunc(acBal.subtract(txAmt), LIMIT_9, 2);
            default -> rejCode = "E3";
        }
        if (rejCode != null) {
            rejectTxn(rejCode);
        }
    }

    private void calcInterest() {
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = trunc(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), LIMIT_12, 2);
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = trunc(wsAccum.multiply(RATE_OVERDRAFT)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN), LIMIT_7, 2);
            postInterest();
            return;
        }
        int periodDays = wsRunDay - wsStartDay + 1;
        BigDecimal wsAvg = trunc(wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP), LIMIT_9, 0);
        for (RateEntry entry : rateTable) {
            if (entry.type().equals(acType) && wsAvg.compareTo(entry.min()) >= 0) {
                wsRate = entry.rate();
            }
        }
        applyLoyalty();
        wsDaily = trunc(wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN), LIMIT_1, 8).abs();
        wsInt = trunc(wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP), LIMIT_7, 2);
        wsTax = trunc(wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN), LIMIT_5, 1).abs();
        if (wsTax.compareTo(BigDecimal.ONE) < 0) {
            wsTax = ZERO_1;
        }
        postInterest();
    }

    private void applyLoyalty() {
        int openYYYY = (acOpenYY < 50) ? 2000 + acOpenYY : 1900 + acOpenYY;
        int openDay = dayNumber(openYYYY, acOpenMM, acOpenDD)[0];
        int age = wsRunDay - openDay;
        if (acType.equals("SV") && age > 1095) {
            wsRate = trunc(wsRate.add(LOYALTY_BONUS), LIMIT_1, 4).abs();
        }
    }

    private void postInterest() {
        acBal = trunc(acBal.add(wsInt).subtract(wsTax), LIMIT_9, 2);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(LIMIT_5) >= 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
        }
    }

    private void calcFees() {
        if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(CK_MIN_BAL) < 0) {
            wsFee = CK_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = trunc(acBal.abs(), LIMIT_5, 2);
            }
            acBal = trunc(acBal.subtract(wsFee), LIMIT_9, 2);
        }
        if (acType.equals("SV") && wsWdCnt > 8) {
            wsExcFee = trunc(BigDecimal.valueOf(wsWdCnt - 8).multiply(SV_EXC_UNIT), LIMIT_3, 2).abs();
            acBal = trunc(acBal.subtract(wsExcFee), LIMIT_9, 2);
        }
    }

    private void writeAccountAndDetail() throws IOException {
        String acctStr = new String(acctBuf, StandardCharsets.ISO_8859_1);
        StringBuilder out = new StringBuilder(80);
        out.append(acctStr, 0, 20);
        out.append(formatOverpunch(acBal, 11, 2));
        out.append(formatOverpunch(acLastInt, 9, 2));
        out.append(acStatus);
        out.append(formatOverpunch(acYtdInt, 7, 2));
        out.append(acctStr, 48, 80);
        acctOut.write(out.toString().getBytes(StandardCharsets.ISO_8859_1));

        wsFee = trunc(wsFee.add(wsExcFee), LIMIT_5, 2).abs();

        StringBuilder rpt = new StringBuilder(90);
        rpt.append(padZero(acNo, 8));
        rpt.append(' ');
        rpt.append(acName, 0, 12);
        rpt.append(' ');
        rpt.append(formatBal(acBal));
        rpt.append(' ');
        rpt.append(formatIntCr(wsInt));
        rpt.append(' ');
        rpt.append(formatTax(wsTax));
        rpt.append(' ');
        rpt.append(formatFee(wsFee));
        rpt.append(' ');
        rpt.append(formatRate(wsRate));
        rpt.append(' ');
        rpt.append(wsFlag);
        rpt.append(" ".repeat(19));
        rptOut.write(rpt.toString().getBytes(StandardCharsets.ISO_8859_1));

        brCnt++;
        gtCnt++;
        brBal = trunc(brBal.add(acBal), LIMIT_11, 2);
        gtBal = trunc(gtBal.add(acBal), LIMIT_11, 2);
        brInt = trunc(brInt.add(wsInt), LIMIT_9, 2);
        gtInt = trunc(gtInt.add(wsInt), LIMIT_9, 2);
    }

    private void writeBranchTotal() throws IOException {
        writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotal(String label, String branch, int cnt, BigDecimal bal, BigDecimal intr) throws IOException {
        StringBuilder rpt = new StringBuilder(90);
        rpt.append(label);
        rpt.append(' ');
        rpt.append(branch);
        rpt.append(' ');
        rpt.append(formatCount(cnt));
        rpt.append(' ');
        rpt.append(formatTotalBal(bal));
        rpt.append(' ');
        rpt.append(formatTotalInt(intr));
        rpt.append(" ".repeat(34));
        rptOut.write(rpt.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void rejectTxn(String code) throws IOException {
        wsRejSeq++;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seq = padZero(wsRejSeq, 4).getBytes(StandardCharsets.ISO_8859_1);
        byte[] cd = code.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seq, 0, rec, 0, 4);
        System.arraycopy(cd, 0, rec, 4, 2);
        System.arraycopy(txnBuf, 0, rec, 6, 40);
        rejOut.write(rec);
    }

    private void readAcct() throws IOException {
        byte[] buf = readRecord(acctIn, 80);
        if (buf == null) {
            acctEof = true;
            return;
        }
        acctBuf = buf;
        String s = new String(buf, StandardCharsets.ISO_8859_1);
        acNo = Integer.parseInt(s.substring(0, 8));
        acType = s.substring(8, 10);
        acBranch = s.substring(10, 14);
        acOpenYY = Integer.parseInt(s.substring(14, 16));
        acOpenMM = Integer.parseInt(s.substring(16, 18));
        acOpenDD = Integer.parseInt(s.substring(18, 20));
        acBal = parseOverpunch(s.substring(20, 31), 2);
        acLastInt = parseOverpunch(s.substring(31, 40), 2);
        acStatus = s.charAt(40);
        acYtdInt = parseOverpunch(s.substring(41, 48), 2);
        acName = s.substring(48, 68);
    }

    private void readTxn() throws IOException {
        byte[] buf = readRecord(txnIn, 40);
        if (buf == null) {
            txnEof = true;
            return;
        }
        txnBuf = buf;
        String s = new String(buf, StandardCharsets.ISO_8859_1);
        txNo = Integer.parseInt(s.substring(0, 8));
        txDate = Integer.parseInt(s.substring(8, 16));
        txCode = s.charAt(16);
        txAmtRaw = s.substring(17, 26);
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = in.readNBytes(len);
        if (buf.length < len) {
            return null;
        }
        return buf;
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm] + dd;
        if (rem == 0 && mm < 3) {
            dayNo--;
        }
        return new int[]{dayNo, rem};
    }

    private static BigDecimal trunc(BigDecimal val, BigDecimal limit, int scale) {
        return val.remainder(limit).setScale(scale, RoundingMode.DOWN);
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

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal parseOverpunch(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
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
        String num = s.substring(0, len - 1) + digit;
        BigDecimal val = new BigDecimal(num).movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
        return neg ? val.negate() : val;
    }

    private static String formatOverpunch(BigDecimal val, int totalLen, int scale) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String digits = val.abs().setScale(scale, RoundingMode.DOWN).unscaledValue().toString();
        if (digits.length() > totalLen) {
            digits = digits.substring(digits.length() - totalLen);
        } else if (digits.length() < totalLen) {
            digits = "0".repeat(totalLen - digits.length()) + digits;
        }
        int lastDigit = digits.charAt(totalLen - 1) - '0';
        char over = neg
                ? (lastDigit == 0 ? '}' : (char) ('J' + lastDigit - 1))
                : (lastDigit == 0 ? '{' : (char) ('A' + lastDigit - 1));
        return digits.substring(0, totalLen - 1) + over;
    }

    private static String padZero(int n, int width) {
        String s = String.valueOf(n);
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static String formatWithCommas(String digits, int minWidth) {
        StringBuilder sb = new StringBuilder();
        int len = digits.length();
        for (int i = 0; i < len; i++) {
            sb.append(digits.charAt(i));
            int rem = len - i - 1;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        if (sb.length() < minWidth) {
            return " ".repeat(minWidth - sb.length()) + sb;
        }
        return sb.toString();
    }

    // Z,ZZZ,ZZ9.99- (12)
    private static String formatBal(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String[] parts = val.abs().setScale(2, RoundingMode.DOWN).toPlainString().split("\\.");
        String intPart = formatWithCommas(parts[0], 9);
        if (intPart.length() > 9) {
            intPart = intPart.substring(intPart.length() - 9);
        }
        return intPart + "." + parts[1] + (neg ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11)
    private static String formatIntCr(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String[] parts = val.abs().setScale(2, RoundingMode.DOWN).toPlainString().split("\\.");
        String intPart = formatWithCommas(parts[0], 6);
        if (intPart.length() > 6) {
            intPart = intPart.substring(intPart.length() - 6);
        }
        return intPart + "." + parts[1] + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7)
    private static String formatTax(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return " ".repeat(7);
        }
        String[] parts = val.abs().setScale(1, RoundingMode.DOWN).toPlainString().split("\\.");
        String intPart = formatWithCommas(parts[0], 5);
        if (intPart.length() > 5) {
            intPart = intPart.substring(intPart.length() - 5);
        }
        return intPart + "." + parts[1];
    }

    // ZZ9.99 BLANK WHEN ZERO (6)
    private static String formatFee(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return " ".repeat(6);
        }
        String[] parts = val.abs().setScale(2, RoundingMode.DOWN).toPlainString().split("\\.");
        String intPart = parts[0];
        if (intPart.length() < 3) {
            intPart = " ".repeat(3 - intPart.length()) + intPart;
        } else if (intPart.length() > 3) {
            intPart = intPart.substring(intPart.length() - 3);
        }
        return intPart + "." + parts[1];
    }

    // 9.9(4) (6)
    private static String formatRate(BigDecimal val) {
        return val.abs().setScale(4, RoundingMode.DOWN).toPlainString();
    }

    // ZZ,ZZ9 (6)
    private static String formatCount(int n) {
        String s = formatWithCommas(String.valueOf(n), 6);
        if (s.length() > 6) {
            s = s.substring(s.length() - 6);
        }
        return s;
    }

    // $$,$$$,$$$,$$9.99- (18)
    private static String formatTotalBal(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String[] parts = val.abs().setScale(2, RoundingMode.DOWN).toPlainString().split("\\.");
        String num = "$" + formatWithCommas(parts[0], 0);
        if (num.length() < 14) {
            num = " ".repeat(14 - num.length()) + num;
        } else if (num.length() > 14) {
            num = num.substring(num.length() - 14);
        }
        return num + "." + parts[1] + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (16)
    private static String formatTotalInt(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String[] parts = val.abs().setScale(2, RoundingMode.DOWN).toPlainString().split("\\.");
        String num = (neg ? "-" : "") + formatWithCommas(parts[0], 0);
        if (num.length() < 13) {
            num = " ".repeat(13 - num.length()) + num;
        } else if (num.length() > 13) {
            num = num.substring(num.length() - 13);
        }
        return num + "." + parts[1];
    }
}
