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

    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal MIN_BAL_CK = new BigDecimal("1000");
    private static final BigDecimal FEE_CK = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXC = new BigDecimal("2.50");

    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MIN_AC_BAL = new BigDecimal("-999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal MIN_YTD_INT = new BigDecimal("-99999.99");

    // Input streams (as fixed-length byte arrays)
    private byte[] parmData;
    private byte[] rateData;
    private byte[] acctData;
    private byte[] txnData;
    private int acctPos = 0;
    private int txnPos = 0;

    private boolean acctEof = false;
    private boolean txnEof = false;

    // Output buffers
    private final java.io.ByteArrayOutputStream newOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // Current records
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    private final int maxRates = 12;
    private int rateCnt = 0;
    private final String[] reType = new String[maxRates];
    private final long[] reMin = new long[maxRates];
    private final BigDecimal[] reRate = new BigDecimal[maxRates];

    private byte[] acctRec = new byte[80];
    private long acNo;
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

    private byte[] txnRec = new byte[40];
    private long txNo;
    private int txDate;
    private char txCode;
    private boolean txAmtNumeric;
    private BigDecimal txAmt;

    // Date work
    private int dwYyyy;
    private int dwMm;
    private int dwDd;
    private int dwDayno;
    private int dwQuot;
    private int dwRem;

    // Work areas
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsOpenDay;
    private int wsYearDays;
    private int wsDays;
    private int wsAge;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum;
    private long wsAvg;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private String wsRejCode;
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    private int returnCode = 0;
    private final Path dir;

    public Intpost(Path dir) {
        this.dir = dir;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost prog = new Intpost(Path.of(args[0]));
        int rc = prog.run();
        System.exit(rc);
    }

    public int run() throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            returnCode = 12;
            writeOutputs();
            return returnCode;
        }

        // Parse PARMIN
        String prmRunDateStr = ascii(parmData, 0, 8);
        prmRunDate = Integer.parseInt(prmRunDateStr);
        prmYyyy = Integer.parseInt(prmRunDateStr.substring(0, 4));
        prmMm = Integer.parseInt(prmRunDateStr.substring(4, 6));
        prmDd = Integer.parseInt(prmRunDateStr.substring(6, 8));
        prmFeeSw = (char) (parmData[8] & 0xFF);

        // 1100-LOAD-RATE
        int ratePos = 0;
        while (ratePos + 20 <= rateData.length) {
            if (rateCnt < maxRates) {
                reType[rateCnt] = ascii(rateData, ratePos, 2);
                reMin[rateCnt] = Long.parseLong(ascii(rateData, ratePos + 2, 9));
                reRate[rateCnt] = parseUnsignedDecimal(rateData, ratePos + 11, 5, 4);
                rateCnt++;
            }
            ratePos += 20;
        }

        // Run date -> WS-RUN-DAY, WS-YEAR-DAYS
        dwYyyy = prmYyyy;
        dwMm = prmMm;
        dwDd = prmDd;
        dayNumber();
        wsRunDay = dwDayno;
        wsYearDays = (dwRem == 0) ? 366 : 365;

        // Start of month -> WS-START-DATE, WS-START-DAY
        dwDd = 1;
        wsStartDate = dwYyyy * 10000 + dwMm * 100 + 1;
        dayNumber();
        wsStartDay = dwDayno;

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + formatZero(acNo, 8));
                returnCode = 16;
                writeOutputs();
                return returnCode;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!"\0\0\0\0".equals(wsPrevBranch)) {
                    branchTotal();
                }
                wsPrevBranch = acBranch;
            }

            wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsWdCnt = 0;
            wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                orphan();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            }

            if (acStatus != 'C') {
                processInterest();
                processFees();
            }

            writeAcct();
            writeDetail();
            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            readAcct();
        }

        while (!txnEof) {
            orphan();
        }

        branchTotal();
        writeTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs();
        return returnCode;
    }

    private void orphan() {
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
        if (acStatus == 'C') {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }
        dwYyyy = txDate / 10000;
        dwMm = (txDate / 100) % 100;
        dwDd = txDate % 100;
        dayNumber();
        wsTxnDay = dwDayno;
        wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D': {
                BigDecimal next = acBal.add(txAmt);
                if (next.compareTo(MAX_AC_BAL) > 0 || next.compareTo(MIN_AC_BAL) < 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
                }
                break;
            }
            case 'W':
                acBal = truncateDecimal(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = truncateDecimal(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = truncateDecimal(acBal.subtract(txAmt), 9, 2);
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
        wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.compareTo(ZERO) < 0) {
            wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            postInterest();
            return;
        }
        wsDays = wsRunDay - wsStartDay + 1;
        wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue();
        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }
        loyalty();
        BigDecimal daily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        wsInt = wsAccum.multiply(daily).setScale(2, RoundingMode.HALF_UP);
        wsTax = wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN);
        if (wsTax.compareTo(BigDecimal.ONE) < 0) {
            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
        }
        postInterest();
    }

    private void loyalty() {
        if (acOpenYy < 50) {
            dwYyyy = 2000 + acOpenYy;
        } else {
            dwYyyy = 1900 + acOpenYy;
        }
        dwMm = acOpenMm;
        dwDd = acOpenDd;
        dayNumber();
        wsOpenDay = dwDayno;
        wsAge = wsRunDay - wsOpenDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = wsRate.add(RATE_LOYALTY);
        }
    }

    private void postInterest() {
        acBal = acBal.add(wsInt).subtract(wsTax).setScale(2, RoundingMode.DOWN);
        wsInt = wsInt.setScale(2, RoundingMode.DOWN);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.compareTo(MAX_YTD_INT) > 0 || nextYtd.compareTo(MIN_YTD_INT) < 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(MIN_BAL_CK) < 0) {
            wsFee = FEE_CK;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.compareTo(ZERO) < 0 ? acBal.abs() : acBal;
            }
            acBal = acBal.subtract(wsFee);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = FEE_EXC.multiply(BigDecimal.valueOf(wsWdCnt - 6)).setScale(2, RoundingMode.DOWN);
            acBal = acBal.subtract(wsExcFee);
        }
    }

    private void branchTotal() {
        writeTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void dayNumber() {
        dwQuot = dwYyyy / 4;
        dwRem = dwYyyy % 4;
        dwDayno = dwYyyy * 365 + dwQuot + CUM_DAY[dwMm - 1] + dwDd;
        if (dwRem == 0 && dwMm < 3) {
            dwDayno--;
        }
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            return;
        }
        System.arraycopy(acctData, acctPos, acctRec, 0, 80);
        acctPos += 80;

        acNo = Long.parseLong(ascii(acctRec, 0, 8));
        acType = ascii(acctRec, 8, 2);
        acBranch = ascii(acctRec, 10, 4);
        acOpenYy = Integer.parseInt(ascii(acctRec, 14, 2));
        acOpenMm = Integer.parseInt(ascii(acctRec, 16, 2));
        acOpenDd = Integer.parseInt(ascii(acctRec, 18, 2));
        acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        acLastInt = parseSignedDecimal(acctRec, 31, 9, 2);
        acStatus = (char) (acctRec[40] & 0xFF);
        acYtdInt = parseSignedDecimal(acctRec, 41, 7, 2);
        acName = ascii(acctRec, 48, 20);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnData, txnPos, txnRec, 0, 40);
        txnPos += 40;

        txNo = Long.parseLong(ascii(txnRec, 0, 8));
        txDate = Integer.parseInt(ascii(txnRec, 8, 8));
        txCode = (char) (txnRec[16] & 0xFF);
        txAmtNumeric = isNumeric(txnRec, 17, 9);
        if (txAmtNumeric) {
            txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);
        } else {
            txAmt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        }
    }

    private void writeAcct() {
        byte[] out = Arrays.copyOf(acctRec, 80);
        writeSignedDecimal(out, 20, 11, acBal, 2);
        writeSignedDecimal(out, 31, 9, acLastInt, 2);
        writeSignedDecimal(out, 41, 7, acYtdInt, 2);
        newOut.writeBytes(out);
    }

    private void writeReject() {
        wsRejSeq++;
        StringBuilder sb = new StringBuilder(50);
        sb.append(formatZero(wsRejSeq, 4));
        sb.append(wsRejCode);
        sb.append(ascii(txnRec, 0, 40));
        sb.append("    ");
        rejOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeDetail() {
        wsFee = wsFee.add(wsExcFee);
        StringBuilder sb = new StringBuilder(90);
        sb.append(formatZero(acNo, 8));
        sb.append(' ');
        sb.append(padRight(acName, 12));
        sb.append(' ');
        sb.append(formatRdBal(acBal));
        sb.append(' ');
        sb.append(formatRdInt(wsInt));
        sb.append(' ');
        sb.append(formatRdTax(wsTax));
        sb.append(' ');
        sb.append(formatRdFee(wsFee));
        sb.append(' ');
        sb.append(formatRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        sb.append("                   ");
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatRlCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(intl));
        sb.append("                                  ");
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeOutputs() throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    // --- Parsing / formatting helpers ---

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

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        String s = ascii(buf, off, len);
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        char[] chars = new char[len];
        for (int i = 0; i < len - 1; i++) {
            chars[i] = (char) (buf[off + i] & 0xFF);
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        char digit;
        if (last >= '0' && last <= '9') {
            digit = last;
        } else if (last == '{') {
            digit = '0';
        } else if (last >= 'A' && last <= 'I') {
            digit = (char) ('1' + (last - 'A'));
        } else if (last == '}') {
            neg = true;
            digit = '0';
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            digit = (char) ('1' + (last - 'J'));
        } else {
            digit = '0';
        }
        chars[len - 1] = digit;
        BigDecimal val = new BigDecimal(new String(chars)).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, BigDecimal val, int scale) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().setScale(scale, RoundingMode.DOWN).unscaledValue().longValue();
        String s = formatZero(unscaled, len);
        if (s.length() > len) {
            s = s.substring(s.length() - len);
        }
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
        int lastDigit = s.charAt(len - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + (lastDigit - 1));
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + (lastDigit - 1));
        }
        buf[off + len - 1] = (byte) overpunch;
    }

    private static BigDecimal truncateDecimal(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        long mod = 1;
        for (int i = 0; i < intDigits + scale; i++) {
            mod *= 10;
        }
        long u = scaled.unscaledValue().longValue() % mod;
        return BigDecimal.valueOf(u, scale);
    }

    private static String formatZero(long val, int width) {
        String s = Long.toString(val);
        if (s.length() >= width) {
            return s.substring(s.length() - width);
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
    private static String formatRdBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = addCommas(abs.toPlainString(), 7);
        return padLeft(s, 12) + (neg ? "-" : " ");
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = addCommas(abs.toPlainString(), 5);
        return padLeft(s, 9) + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatRdTax(BigDecimal val) {
        BigDecimal v = val.abs().setScale(1, RoundingMode.DOWN);
        if (v.compareTo(ZERO) == 0) {
            return "       ";
        }
        String s = addCommas(v.toPlainString(), 4);
        return padLeft(s, 7);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatRdFee(BigDecimal val) {
        BigDecimal v = val.abs().setScale(2, RoundingMode.DOWN);
        if (v.compareTo(ZERO) == 0) {
            return "      ";
        }
        return padLeft(v.toPlainString(), 6);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal val) {
        return val.abs().setScale(4, RoundingMode.DOWN).toPlainString();
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        String s = addCommasInt(cnt);
        return padLeft(s, 6);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = "$" + addCommas(abs.toPlainString(), 11);
        return padLeft(s, 17) + (neg ? "-" : " ");
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatRlInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = (neg ? "-" : "") + addCommas(abs.toPlainString(), 9);
        return padLeft(s, 16);
    }

    private static String addCommas(String plain, int maxIntDigits) {
        int dot = plain.indexOf('.');
        String intPart = dot >= 0 ? plain.substring(0, dot) : plain;
        String fracPart = dot >= 0 ? plain.substring(dot) : "";
        if (intPart.length() > maxIntDigits) {
            intPart = intPart.substring(intPart.length() - maxIntDigits);
        }
        StringBuilder sb = new StringBuilder();
        int n = intPart.length();
        for (int i = 0; i < n; i++) {
            if (i > 0 && (n - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(intPart.charAt(i));
        }
        return sb.toString() + fracPart;
    }

    private static String addCommasInt(int val) {
        String s = Integer.toString(Math.abs(val) % 100000);
        StringBuilder sb = new StringBuilder();
        int n = s.length();
        for (int i = 0; i < n; i++) {
            if (i > 0 && (n - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(s.charAt(i));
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
