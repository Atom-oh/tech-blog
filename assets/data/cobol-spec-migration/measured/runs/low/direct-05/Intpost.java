import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal CHECKING_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXCESS_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal MIN_BAL_FEE = new BigDecimal("1000.00");

    private static class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    private static class AcctRec {
        byte[] raw;
        int no;
        String type;
        String branch;
        int openYY;
        int openMM;
        int openDD;
        BigDecimal bal;
        BigDecimal lastInt;
        char status;
        BigDecimal ytdInt;
        String name;
    }

    private static class TxnRec {
        String raw;
        int no;
        int date;
        char code;
        String amtStr;
        BigDecimal amt;
    }

    private FileInputStream parmIn;
    private FileInputStream rateIn;
    private FileInputStream acctIn;
    private FileInputStream txnIn;
    private FileOutputStream acctOut;
    private FileOutputStream rejOut;
    private FileOutputStream rptOut;

    private boolean acctEof = false;
    private boolean txnEof = false;
    private boolean rateEof = false;

    private int prmRunDate;
    private int prmMM;
    private char prmFeeSw;

    private int rateCnt = 0;
    private final RateEntry[] rates = new RateEntry[12];

    private int wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4;
    private BigDecimal wsAccum;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private String wsRejCode;
    private int wsRejSeq = 0;
    private char wsFlag;

    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    private AcctRec curAcct;
    private TxnRec curTxn;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmIn = new FileInputStream(dir.resolve("PARMIN").toFile());
        rateIn = new FileInputStream(dir.resolve("RATEIN").toFile());
        acctIn = new FileInputStream(dir.resolve("ACCTIN").toFile());
        txnIn = new FileInputStream(dir.resolve("TXNIN").toFile());
        acctOut = new FileOutputStream(dir.resolve("ACCTOUT").toFile());
        rejOut = new FileOutputStream(dir.resolve("REJOUT").toFile());
        rptOut = new FileOutputStream(dir.resolve("RPTOUT").toFile());

        try {
            byte[] parmBuf = readFixed(parmIn, 20);
            if (parmBuf == null) {
                return 12;
            }
            String parmStr = new String(parmBuf, StandardCharsets.ISO_8859_1);
            prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
            prmMM = Integer.parseInt(parmStr.substring(4, 6));
            prmFeeSw = parmStr.charAt(8);

            loadRates();

            int[] runDayInfo = dayNumber(prmRunDate);
            wsRunDay = runDayInfo[0];
            wsYearDays = (runDayInfo[1] == 0) ? 366 : 365;
            wsStartDate = (prmRunDate / 100) * 100 + 1;
            wsStartDay = dayNumber(wsStartDate)[0];

            readAcct();
            readTxn();

            while (!acctEof) {
                int rc = processAccount();
                if (rc != 0) {
                    return rc;
                }
            }

            while (!txnEof) {
                orphan();
            }

            writeBranchTotal();
            writeRpt(formatTotal("TOTAL", "    ", gtCnt, gtBal, gtInt));
            return 0;
        } finally {
            closeQuietly(parmIn);
            closeQuietly(rateIn);
            closeQuietly(acctIn);
            closeQuietly(txnIn);
            closeQuietly(acctOut);
            closeQuietly(rejOut);
            closeQuietly(rptOut);
        }
    }

    private void loadRates() throws IOException {
        while (!rateEof) {
            byte[] buf = readFixed(rateIn, 20);
            if (buf == null) {
                rateEof = true;
                break;
            }
            if (rateCnt < 12) {
                String s = new String(buf, StandardCharsets.ISO_8859_1);
                RateEntry e = new RateEntry();
                e.type = s.substring(0, 2);
                e.min = Long.parseLong(s.substring(2, 11));
                e.rate = new BigDecimal(s.substring(11, 12) + "." + s.substring(12, 16));
                rates[rateCnt++] = e;
            }
        }
    }

    private int processAccount() throws IOException {
        if (curAcct.no <= wsPrevNo) {
            System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + curAcct.no);
            return 16;
        }
        wsPrevNo = curAcct.no;
        if (!curAcct.branch.equals(wsPrevBranch)) {
            if (!wsPrevBranch.equals("\0\0\0\0")) {
                writeBranchTotal();
            }
            wsPrevBranch = curAcct.branch;
        }
        wsAccum = ZERO_2;
        wsWdCnt = 0;
        wsInt = ZERO_2;
        wsTax = ZERO_1;
        wsFee = ZERO_2;
        wsExcFee = ZERO_2;
        wsFlag = ' ';
        wsLastDay = wsStartDay;

        while (!txnEof && curTxn.no < curAcct.no) {
            orphan();
        }
        while (!txnEof && curTxn.no == curAcct.no) {
            processTxn();
        }

        if (prmMM == 1) {
            curAcct.ytdInt = ZERO_2;
        }
        if (curAcct.status != 'C') {
            processInterest();
            processFees();
        }

        writeAcct(curAcct);
        wsFee = wsFee.add(wsExcFee);
        writeRpt(formatDetail(curAcct.no, curAcct.name, curAcct.bal, wsInt, wsTax, wsFee, wsRate, wsFlag));

        brCnt++;
        gtCnt++;
        brBal = brBal.add(curAcct.bal);
        gtBal = gtBal.add(curAcct.bal);
        brInt = brInt.add(wsInt);
        gtInt = gtInt.add(wsInt);

        readAcct();
        return 0;
    }

    private void orphan() throws IOException {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() throws IOException {
        wsRejCode = "  ";
        if (!isAllDigits(curTxn.amtStr)) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (curTxn.date < wsStartDate || curTxn.date > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if (curAcct.status == 'C') {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }
        int txnDay = dayNumber(curTxn.date)[0];
        int days = txnDay - wsLastDay;
        wsAccum = wsAccum.add(curAcct.bal.multiply(BigDecimal.valueOf(days)));
        wsLastDay = txnDay;

        switch (curTxn.code) {
            case 'D': {
                BigDecimal next = curAcct.bal.add(curTxn.amt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    curAcct.bal = next;
                }
                break;
            }
            case 'W':
                curAcct.bal = curAcct.bal.subtract(curTxn.amt);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                curAcct.bal = curAcct.bal.add(curTxn.amt);
                wsWdCnt = (wsWdCnt + 9) % 10;
                break;
            case 'F':
                curAcct.bal = curAcct.bal.subtract(curTxn.amt);
                break;
            default:
                wsRejCode = "E3";
                break;
        }

        if (!wsRejCode.equals("  ")) {
            writeReject();
        }
        readTxn();
    }

    private void processInterest() {
        int days = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(curAcct.bal.multiply(BigDecimal.valueOf(days)));
        if (curAcct.status == 'H') {
            return;
        }
        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            int periodDays = wsRunDay - wsStartDay + 1;
            long avg = wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP).longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (rates[i].type.equals(curAcct.type) && avg >= rates[i].min) {
                    wsRate = rates[i].rate;
                }
            }
            int openYYYY = (curAcct.openYY < 50 ? 2000 : 1900) + curAcct.openYY;
            int openDate = openYYYY * 10000 + curAcct.openMM * 100 + curAcct.openDD;
            int openDay = dayNumber(openDate)[0];
            int age = wsRunDay - openDay;
            if (curAcct.type.equals("SV") && age > 1095) {
                wsRate = wsRate.add(LOYALTY_BONUS);
            }
            BigDecimal daily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(daily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = ZERO_1;
            }
        }
        curAcct.bal = curAcct.bal.add(wsInt).subtract(wsTax);
        curAcct.lastInt = wsInt;
        BigDecimal nextYtd = curAcct.ytdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD_INT) > 0) {
            wsFlag = '*';
        } else {
            curAcct.ytdInt = nextYtd;
        }
    }

    private void processFees() {
        if (curAcct.type.equals("CK") && prmFeeSw == 'Y' && curAcct.bal.compareTo(MIN_BAL_FEE) < 0) {
            wsFee = CHECKING_FEE;
            if (curAcct.bal.compareTo(wsFee) < 0) {
                wsFee = curAcct.bal;
            }
            curAcct.bal = curAcct.bal.subtract(wsFee);
        }
        if (curAcct.type.equals("SV") && wsWdCnt > 6) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXCESS_FEE_UNIT).setScale(2, RoundingMode.DOWN);
            curAcct.bal = curAcct.bal.subtract(wsExcFee);
        }
    }

    private void writeBranchTotal() throws IOException {
        writeRpt(formatTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt));
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private static int[] dayNumber(int yyyymmdd) {
        int yyyy = yyyymmdd / 10000;
        int mm = (yyyymmdd / 100) % 100;
        int dd = yyyymmdd % 100;
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo--;
        }
        return new int[]{dayNo, rem};
    }

    private void readAcct() throws IOException {
        byte[] buf = readFixed(acctIn, 80);
        if (buf == null) {
            acctEof = true;
            curAcct = null;
            return;
        }
        String s = new String(buf, StandardCharsets.ISO_8859_1);
        AcctRec a = new AcctRec();
        a.raw = buf;
        a.no = Integer.parseInt(s.substring(0, 8));
        a.type = s.substring(8, 10);
        a.branch = s.substring(10, 14);
        a.openYY = Integer.parseInt(s.substring(14, 16));
        a.openMM = Integer.parseInt(s.substring(16, 18));
        a.openDD = Integer.parseInt(s.substring(18, 20));
        a.bal = parseSigned(s.substring(20, 31), 2);
        a.lastInt = parseSigned(s.substring(31, 40), 2);
        a.status = s.charAt(40);
        a.ytdInt = parseSigned(s.substring(41, 48), 2);
        a.name = s.substring(48, 68);
        curAcct = a;
    }

    private void readTxn() throws IOException {
        byte[] buf = readFixed(txnIn, 40);
        if (buf == null) {
            txnEof = true;
            curTxn = null;
            return;
        }
        String s = new String(buf, StandardCharsets.ISO_8859_1);
        TxnRec t = new TxnRec();
        t.raw = s;
        t.no = Integer.parseInt(s.substring(0, 8));
        t.date = Integer.parseInt(s.substring(8, 16));
        t.code = s.charAt(16);
        t.amtStr = s.substring(17, 26);
        t.amt = isAllDigits(t.amtStr)
                ? new BigDecimal(t.amtStr.substring(0, 7) + "." + t.amtStr.substring(7, 9))
                : ZERO_2;
        curTxn = t;
    }

    private void writeAcct(AcctRec a) throws IOException {
        byte[] out = Arrays.copyOf(a.raw, 80);
        putBytes(out, 20, formatSigned(a.bal, 11, 2));
        putBytes(out, 31, formatSigned(a.lastInt, 9, 2));
        putBytes(out, 41, formatSigned(a.ytdInt, 7, 2));
        acctOut.write(out);
    }

    private void writeReject() throws IOException {
        wsRejSeq++;
        String rec = String.format("%04d", wsRejSeq % 10000) + wsRejCode + curTxn.raw + "    ";
        rejOut.write(rec.getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeRpt(String rec) throws IOException {
        rptOut.write(rec.getBytes(StandardCharsets.ISO_8859_1));
    }

    private static String formatDetail(int no, String name, BigDecimal bal, BigDecimal intr,
                                       BigDecimal tax, BigDecimal fee, BigDecimal rate, char flag) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", no));
        sb.append(' ');
        sb.append(padRight(name, 12));
        sb.append(' ');
        sb.append(formatBalDetail(bal));
        sb.append(' ');
        sb.append(formatIntDetail(intr));
        sb.append(' ');
        sb.append(formatTaxDetail(tax));
        sb.append(' ');
        sb.append(formatFeeDetail(fee));
        sb.append(' ');
        sb.append(formatRate(rate));
        sb.append(' ');
        sb.append(flag);
        sb.append("                   ");
        return sb.toString();
    }

    private static String formatTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatCount(cnt));
        sb.append(' ');
        sb.append(formatBalTotal(bal));
        sb.append(' ');
        sb.append(formatIntTotal(intr));
        sb.append("                                  ");
        return sb.toString();
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBalDetail(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String digits = String.format("%09d", v.abs().movePointRight(2).longValue());
        String s = withCommas(digits.substring(0, 7)) + "." + digits.substring(7, 9);
        return s + (neg ? "-" : " ");
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatIntDetail(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String digits = String.format("%07d", v.abs().movePointRight(2).longValue());
        String s = withCommas(digits.substring(0, 5)) + "." + digits.substring(5, 7);
        return s + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTaxDetail(BigDecimal v) {
        if (v.signum() == 0) {
            return "       ";
        }
        String digits = String.format("%05d", v.abs().movePointRight(1).longValue());
        return withCommas(digits.substring(0, 4)) + "." + digits.substring(4, 5);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFeeDetail(BigDecimal v) {
        if (v.signum() == 0) {
            return "      ";
        }
        String digits = String.format("%05d", v.abs().movePointRight(2).longValue());
        return suppressLeadingZeros(digits.substring(0, 3), 1) + "." + digits.substring(3, 5);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal v) {
        String digits = String.format("%05d", v.abs().movePointRight(4).longValue());
        return digits.substring(0, 1) + "." + digits.substring(1, 5);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCount(int v) {
        return withCommas(String.format("%05d", v));
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatBalTotal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String digits = String.format("%013d", v.abs().movePointRight(2).longValue());
        String intPart = withCommas(digits.substring(0, 11));
        int firstDigit = 0;
        while (firstDigit < intPart.length() && intPart.charAt(firstDigit) == ' ') {
            firstDigit++;
        }
        char[] arr = intPart.toCharArray();
        arr[Math.max(0, firstDigit - 1)] = '$';
        return new String(arr) + "." + digits.substring(11, 13) + (neg ? "-" : " ");
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatIntTotal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String digits = String.format("%011d", v.abs().movePointRight(2).longValue());
        String intPart = "  " + withCommas(digits.substring(0, 9));
        int firstDigit = 0;
        while (firstDigit < intPart.length() && intPart.charAt(firstDigit) == ' ') {
            firstDigit++;
        }
        char[] arr = intPart.toCharArray();
        if (neg) {
            arr[firstDigit - 1] = '-';
        }
        return new String(arr) + "." + digits.substring(9, 11);
    }

    private static String withCommas(String intDigits) {
        int n = intDigits.length();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            sb.append(intDigits.charAt(i));
            int rem = n - 1 - i;
            if (rem > 0 && rem % 3 == 0) {
                sb.append(',');
            }
        }
        char[] arr = sb.toString().toCharArray();
        for (int i = 0; i < arr.length - 1; i++) {
            char c = arr[i];
            if (c == '0' || c == ',') {
                arr[i] = ' ';
            } else {
                break;
            }
        }
        return new String(arr);
    }

    private static String suppressLeadingZeros(String s, int keep) {
        char[] arr = s.toCharArray();
        for (int i = 0; i < arr.length - keep; i++) {
            if (arr[i] == '0') {
                arr[i] = ' ';
            } else {
                break;
            }
        }
        return new String(arr);
    }

    private static BigDecimal parseSigned(String s, int scale) {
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
            lastDigit = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            lastDigit = last - 'J' + 1;
            neg = true;
        } else {
            throw new IllegalArgumentException("Invalid overpunch char: " + last);
        }
        String digits = s.substring(0, len - 1) + lastDigit;
        BigDecimal v = new BigDecimal(digits).movePointLeft(scale);
        return neg ? v.negate() : v;
    }

    private static String formatSigned(BigDecimal v, int totalDigits, int scale) {
        boolean neg = v.signum() < 0;
        long unscaled = v.abs().movePointRight(scale).longValue();
        String fmt = "%0" + totalDigits + "d";
        String digits = String.format(fmt, unscaled);
        if (digits.length() > totalDigits) {
            digits = digits.substring(digits.length() - totalDigits);
        }
        int lastDigit = digits.charAt(totalDigits - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        return digits.substring(0, totalDigits - 1) + overpunch;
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

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        return s + " ".repeat(len - s.length());
    }

    private static byte[] readFixed(FileInputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int r = in.read(buf, off, len - off);
            if (r == -1) {
                return null;
            }
            off += r;
        }
        return buf;
    }

    private static void putBytes(byte[] dst, int off, String s) {
        byte[] src = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(src, 0, dst, off, src.length);
    }

    private static void closeQuietly(AutoCloseable c) {
        if (c != null) {
            try {
                c.close();
            } catch (Exception ignored) {
            }
        }
    }
}
