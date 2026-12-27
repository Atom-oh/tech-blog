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
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal FEE_LOW_BAL = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXCESS = new BigDecimal("2.50");
    private static final BigDecimal MIN_BAL_FEE = new BigDecimal("1000");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal MIN_YTD_INT = new BigDecimal("-99999.99");

    private static final class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    private static final class AcctRec {
        long no;
        String type;
        String branch;
        int openYy;
        int openMm;
        int openDd;
        BigDecimal bal;     // S9(9)V99
        BigDecimal lastInt; // S9(7)V99
        String status;
        BigDecimal ytdInt;  // S9(5)V99
        String name;        // X(20)
        String filler;      // X(12)
    }

    private static final class TxnRec {
        String raw;
        long no;
        int date;
        String code;
        String amtRaw;
        BigDecimal amt;     // 9(7)V99
        boolean amtNumeric;
    }

    private final byte[] parmData;
    private final byte[] rateData;
    private final byte[] acctData;
    private final byte[] txnData;

    private int acctPos = 0;
    private int txnPos = 0;
    private int ratePos = 0;

    private final java.io.ByteArrayOutputStream newOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    private final RateEntry[] rateTable = new RateEntry[12];
    private int rateCnt = 0;

    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private String prmFeeSw;

    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;

    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsWdCnt = 0;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = BigDecimal.ZERO;
    private long wsAvg = 0;
    private BigDecimal wsInt = BigDecimal.ZERO;
    private BigDecimal wsTax = BigDecimal.ZERO;
    private BigDecimal wsFee = BigDecimal.ZERO;
    private BigDecimal wsExcFee = BigDecimal.ZERO;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private String wsFlag = " ";

    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO;
    private BigDecimal brInt = BigDecimal.ZERO;
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO;
    private BigDecimal gtInt = BigDecimal.ZERO;

    private AcctRec currentAcct = null;
    private TxnRec currentTxn = null;
    private boolean acctEof = false;
    private boolean txnEof = false;

    private int returnCode = 0;

    public Intpost(Path dir) throws IOException {
        this.parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        this.rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        this.acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        this.txnData = Files.readAllBytes(dir.resolve("TXNIN"));
    }

    public int run(Path dir) throws IOException {
        if (parmData.length < 20) {
            returnCode = 12;
            writeOutputs(dir);
            return returnCode;
        }
        String parmStr = str(parmData, 0, 20);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
        prmMm = Integer.parseInt(parmStr.substring(4, 6));
        prmDd = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.substring(8, 9);

        loadRates();

        int[] runDayInfo = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayInfo[0];
        wsYearDays = (runDayInfo[1] == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (currentAcct.no <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + formatUnsigned(currentAcct.no, 8));
                returnCode = 16;
                writeOutputs(dir);
                return returnCode;
            }
            wsPrevNo = currentAcct.no;
            if (!currentAcct.branch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\0\0\0\0")) {
                    branchTotal();
                }
                wsPrevBranch = currentAcct.branch;
            }
            wsAccum = BigDecimal.ZERO;
            wsWdCnt = 0;
            wsInt = BigDecimal.ZERO;
            wsTax = BigDecimal.ZERO;
            wsFee = BigDecimal.ZERO;
            wsExcFee = BigDecimal.ZERO;
            wsFlag = " ";
            wsLastDay = wsStartDay;

            while (!txnEof && currentTxn.no < currentAcct.no) {
                orphanTxn();
            }
            while (!txnEof && currentTxn.no == currentAcct.no) {
                processTxn();
            }
            if (prmMm == 1) {
                currentAcct.ytdInt = new BigDecimal("0.00");
            }
            if (!"C".equals(currentAcct.status)) {
                calcInterest();
                calcFees();
            }
            writeAccountAndReport();
            readAcct();
        }

        while (!txnEof) {
            orphanTxn();
        }

        branchTotal();
        writeReportTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return returnCode;
    }

    private void loadRates() {
        while (ratePos + 20 <= rateData.length) {
            String rec = str(rateData, ratePos, 20);
            ratePos += 20;
            if (rateCnt < 12) {
                RateEntry e = new RateEntry();
                e.type = rec.substring(0, 2);
                e.min = Long.parseLong(rec.substring(2, 11));
                e.rate = parseUnsigned(rec.substring(11, 16), 4);
                rateTable[rateCnt++] = e;
            }
        }
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            currentAcct = null;
            return;
        }
        String rec = str(acctData, acctPos, 80);
        acctPos += 80;
        AcctRec a = new AcctRec();
        a.no = Long.parseLong(rec.substring(0, 8));
        a.type = rec.substring(8, 10);
        a.branch = rec.substring(10, 14);
        a.openYy = Integer.parseInt(rec.substring(14, 16));
        a.openMm = Integer.parseInt(rec.substring(16, 18));
        a.openDd = Integer.parseInt(rec.substring(18, 20));
        a.bal = parseSignedEbcdic(rec.substring(20, 31), 2);
        a.lastInt = parseSignedEbcdic(rec.substring(31, 40), 2);
        a.status = rec.substring(40, 41);
        a.ytdInt = parseSignedEbcdic(rec.substring(41, 48), 2);
        a.name = rec.substring(48, 68);
        a.filler = rec.substring(68, 80);
        currentAcct = a;
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            currentTxn = null;
            return;
        }
        String rec = str(txnData, txnPos, 40);
        txnPos += 40;
        TxnRec t = new TxnRec();
        t.raw = rec;
        t.no = Long.parseLong(rec.substring(0, 8));
        t.date = Integer.parseInt(rec.substring(8, 16));
        t.code = rec.substring(16, 17);
        t.amtRaw = rec.substring(17, 26);
        t.amtNumeric = isNumeric(t.amtRaw);
        if (t.amtNumeric) {
            t.amt = parseUnsigned(t.amtRaw, 2);
        } else {
            t.amt = BigDecimal.ZERO;
        }
        currentTxn = t;
    }

    private void orphanTxn() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
        wsRejCode = "  ";
        if (!currentTxn.amtNumeric) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (currentTxn.date < wsStartDate || currentTxn.date > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if ("C".equals(currentAcct.status)) {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }
        int yyyy = currentTxn.date / 10000;
        int mm = (currentTxn.date / 100) % 100;
        int dd = currentTxn.date % 100;
        int txnDay = dayNumber(yyyy, mm, dd)[0];
        int days = txnDay - wsLastDay;
        wsAccum = wsAccum.add(currentAcct.bal.multiply(BigDecimal.valueOf(days)));
        wsLastDay = txnDay;

        switch (currentTxn.code) {
            case "D": {
                BigDecimal sum = currentAcct.bal.add(currentTxn.amt);
                if (sum.abs().compareTo(new BigDecimal("1000000000")) >= 0) {
                    wsRejCode = "E6";
                } else {
                    currentAcct.bal = sum;
                }
                break;
            }
            case "W":
                currentAcct.bal = currentAcct.bal.subtract(currentTxn.amt);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case "R":
                currentAcct.bal = currentAcct.bal.add(currentTxn.amt);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case "F":
                currentAcct.bal = currentAcct.bal.subtract(currentTxn.amt);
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

    private void calcInterest() {
        int days = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(currentAcct.bal.multiply(BigDecimal.valueOf(days)));
        if ("H".equals(currentAcct.status)) {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            int monthDays = wsRunDay - wsStartDay + 1;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP).longValue();
            for (int i = 0; i < rateCnt; i++) {
                RateEntry e = rateTable[i];
                if (e.type.equals(currentAcct.type) && wsAvg >= e.min) {
                    wsRate = e.rate;
                }
            }
            int openYyyy = (currentAcct.openYy < 50) ? 2000 + currentAcct.openYy : 1900 + currentAcct.openYy;
            int openDay = dayNumber(openYyyy, currentAcct.openMm, currentAcct.openDd)[0];
            int age = wsRunDay - openDay;
            if ("SV".equals(currentAcct.type) && age > 1095) {
                wsRate = wsRate.add(LOYALTY_BONUS);
            }
            BigDecimal daily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(daily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1);
            }
        }
        currentAcct.bal = currentAcct.bal.add(wsInt).subtract(wsTax);
        currentAcct.lastInt = wsInt;
        BigDecimal newYtd = currentAcct.ytdInt.add(wsInt);
        if (newYtd.compareTo(MAX_YTD_INT) > 0 || newYtd.compareTo(MIN_YTD_INT) < 0) {
            wsFlag = "*";
        } else {
            currentAcct.ytdInt = newYtd;
        }
    }

    private void calcFees() {
        if ("CK".equals(currentAcct.type) && "Y".equals(prmFeeSw)
                && currentAcct.bal.compareTo(MIN_BAL_FEE) < 0) {
            wsFee = FEE_LOW_BAL;
            if (currentAcct.bal.compareTo(wsFee) < 0) {
                wsFee = currentAcct.bal.abs();
            }
            currentAcct.bal = currentAcct.bal.subtract(wsFee);
        }
        if ("SV".equals(currentAcct.type) && wsWdCnt > 6) {
            wsExcFee = FEE_EXCESS.multiply(BigDecimal.valueOf(wsWdCnt - 6));
            currentAcct.bal = currentAcct.bal.subtract(wsExcFee);
        }
    }

    private void writeAccountAndReport() {
        StringBuilder ac = new StringBuilder(80);
        ac.append(formatUnsigned(currentAcct.no, 8));
        ac.append(padRight(currentAcct.type, 2));
        ac.append(padRight(currentAcct.branch, 4));
        ac.append(formatUnsigned(currentAcct.openYy, 2));
        ac.append(formatUnsigned(currentAcct.openMm, 2));
        ac.append(formatUnsigned(currentAcct.openDd, 2));
        ac.append(formatSignedEbcdic(currentAcct.bal, 11, 2));
        ac.append(formatSignedEbcdic(currentAcct.lastInt, 9, 2));
        ac.append(padRight(currentAcct.status, 1));
        ac.append(formatSignedEbcdic(currentAcct.ytdInt, 7, 2));
        ac.append(padRight(currentAcct.name, 20));
        ac.append(padRight(currentAcct.filler, 12));
        newOut.writeBytes(ac.toString().getBytes(StandardCharsets.ISO_8859_1));

        StringBuilder rpt = new StringBuilder(90);
        rpt.append(formatUnsigned(currentAcct.no, 8));
        rpt.append(' ');
        rpt.append(padRight(currentAcct.name, 12));
        rpt.append(' ');
        rpt.append(formatBal(currentAcct.bal));
        rpt.append(' ');
        rpt.append(formatInt(wsInt));
        rpt.append(' ');
        rpt.append(formatTax(wsTax));
        rpt.append(' ');
        wsFee = wsFee.add(wsExcFee);
        rpt.append(formatFee(wsFee));
        rpt.append(' ');
        rpt.append(formatRate(wsRate));
        rpt.append(' ');
        rpt.append(wsFlag);
        rpt.append(" ".repeat(19));
        rptOut.writeBytes(rpt.toString().getBytes(StandardCharsets.ISO_8859_1));

        brCnt++;
        gtCnt++;
        brBal = brBal.add(currentAcct.bal);
        gtBal = gtBal.add(currentAcct.bal);
        brInt = brInt.add(wsInt);
        gtInt = gtInt.add(wsInt);
    }

    private void branchTotal() {
        writeReportTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO;
        brInt = BigDecimal.ZERO;
    }

    private void writeReportTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder rpt = new StringBuilder(90);
        rpt.append(padRight(text, 8));
        rpt.append(' ');
        rpt.append(padRight(branch, 4));
        rpt.append(' ');
        rpt.append(formatTotalCnt(cnt));
        rpt.append(' ');
        rpt.append(formatTotalBal(bal));
        rpt.append(' ');
        rpt.append(formatTotalInt(intl));
        rpt.append(" ".repeat(34));
        rptOut.writeBytes(rpt.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeReject() {
        wsRejSeq++;
        StringBuilder rej = new StringBuilder(50);
        rej.append(formatUnsigned(wsRejSeq, 4));
        rej.append(padRight(wsRejCode, 2));
        rej.append(padRight(currentTxn.raw, 40));
        rej.append("    ");
        rejOut.writeBytes(rej.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo--;
        }
        return new int[] { dayNo, rem };
    }

    private static String str(byte[] data, int offset, int len) {
        return new String(data, offset, len, StandardCharsets.ISO_8859_1);
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        return s + " ".repeat(len - s.length());
    }

    private static boolean isNumeric(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return s.length() > 0;
    }

    private static BigDecimal parseUnsigned(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseSignedEbcdic(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        char digit;
        if (last >= '0' && last <= '9') {
            digit = last;
        } else if (last == '{') {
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
            digit = '0';
        }
        String num = s.substring(0, len - 1) + digit;
        BigDecimal val = new BigDecimal(num).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatUnsigned(long val, int width) {
        String s = Long.toString(Math.abs(val));
        if (s.length() > width) {
            s = s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static String formatSignedEbcdic(BigDecimal val, int width, int scale) {
        boolean neg = val.signum() < 0;
        long unscaled = val.setScale(scale, RoundingMode.DOWN).abs().unscaledValue().longValue();
        String s = Long.toString(unscaled);
        if (s.length() > width) {
            s = s.substring(s.length() - width);
        }
        String padded = "0".repeat(width - s.length()) + s;
        char last = padded.charAt(width - 1);
        int d = last - '0';
        char over;
        if (neg && unscaled != 0) {
            over = (d == 0) ? '}' : (char) ('J' + (d - 1));
        } else {
            over = (d == 0) ? '{' : (char) ('A' + (d - 1));
        }
        return padded.substring(0, width - 1) + over;
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = formatWithCommas(val.abs(), 2, 12, "Z,ZZZ,ZZ9.99");
        return num + (neg ? "-" : " ");
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = formatWithCommas(val.abs(), 2, 9, "ZZ,ZZ9.99");
        return num + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal val) {
        BigDecimal scaled = val.setScale(1, RoundingMode.DOWN).abs();
        if (scaled.signum() == 0) {
            return " ".repeat(7);
        }
        return formatWithCommas(scaled, 1, 7, "Z,ZZ9.9");
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal val) {
        BigDecimal scaled = val.setScale(2, RoundingMode.DOWN).abs();
        if (scaled.signum() == 0) {
            return " ".repeat(6);
        }
        return formatWithCommas(scaled, 2, 6, "ZZ9.99");
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal val) {
        BigDecimal scaled = val.setScale(4, RoundingMode.DOWN).abs();
        String s = scaled.toPlainString();
        if (s.length() > 6) {
            s = s.substring(s.length() - 6);
        }
        return s;
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatTotalCnt(int cnt) {
        return formatWithCommas(BigDecimal.valueOf(cnt), 0, 6, "ZZ,ZZ9");
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String raw = formatWithCommas(val.abs(), 2, 17, "$$,$$$,$$$,$$9.99");
        int firstNonSpace = 0;
        while (firstNonSpace < raw.length() && raw.charAt(firstNonSpace) == ' ') {
            firstNonSpace++;
        }
        char[] ch = raw.toCharArray();
        if (firstNonSpace > 0) {
            ch[firstNonSpace - 1] = '$';
        }
        return new String(ch) + (neg ? "-" : " ");
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String raw = formatWithCommas(val.abs(), 2, 16, "-,---,---,--9.99");
        if (!neg) {
            return raw;
        }
        int firstNonSpace = 0;
        while (firstNonSpace < raw.length() && raw.charAt(firstNonSpace) == ' ') {
            firstNonSpace++;
        }
        char[] ch = raw.toCharArray();
        if (firstNonSpace > 0) {
            ch[firstNonSpace - 1] = '-';
        }
        return new String(ch);
    }

    private static String formatWithCommas(BigDecimal absVal, int scale, int width, String pattern) {
        BigDecimal rounded = absVal.setScale(scale, RoundingMode.DOWN);
        String plain = rounded.unscaledValue().toString();
        int intDigitsCount = 0;
        for (int i = 0; i < pattern.length(); i++) {
            char c = pattern.charAt(i);
            if (c == '.') break;
            if (c == 'Z' || c == '9' || c == '$' || c == '-') intDigitsCount++;
        }
        String intPart;
        String fracPart;
        if (scale > 0) {
            if (plain.length() <= scale) {
                intPart = "0";
                fracPart = "0".repeat(scale - plain.length()) + plain;
            } else {
                intPart = plain.substring(0, plain.length() - scale);
                fracPart = plain.substring(plain.length() - scale);
            }
        } else {
            intPart = plain;
            fracPart = "";
        }
        if (intPart.length() > intDigitsCount) {
            intPart = intPart.substring(intPart.length() - intDigitsCount);
        }
        intPart = "0".repeat(intDigitsCount - intPart.length()) + intPart;

        char[] out = new char[width];
        Arrays.fill(out, ' ');
        int digitIdx = 0;
        boolean started = false;
        int outIdx = 0;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == '.') {
                out[outIdx++] = '.';
                for (int j = 0; j < fracPart.length(); j++) {
                    out[outIdx++] = fracPart.charAt(j);
                }
                break;
            } else if (p == ',') {
                if (started) {
                    out[outIdx++] = ',';
                } else {
                    out[outIdx++] = ' ';
                }
            } else {
                char d = intPart.charAt(digitIdx++);
                if (p == '9') {
                    started = true;
                    out[outIdx++] = d;
                } else {
                    if (d != '0' || started) {
                        started = true;
                        out[outIdx++] = d;
                    } else {
                        out[outIdx++] = ' ';
                    }
                }
            }
        }
        return new String(out);
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost(dir).run(dir);
        System.exit(rc);
    }
}
