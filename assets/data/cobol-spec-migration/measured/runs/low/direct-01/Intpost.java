import java.io.*;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {
            0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_2_50 = new BigDecimal("2.50");
    private static final BigDecimal BD_1000 = new BigDecimal("1000");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private record RateEnt(String type, long min, BigDecimal rate) {}

    private static class AcctRec {
        long no;
        String type;
        String branch;
        int openYy, openMm, openDd;
        BigDecimal bal;
        BigDecimal lastInt;
        String status;
        BigDecimal ytdInt;
        String name;
        String filler;

        boolean isHeld() { return "H".equals(status); }
        boolean isClosed() { return "C".equals(status); }
    }

    private static class TxnRec {
        byte[] raw;
        long no;
        int date;
        String code;
        String amtRaw;
        BigDecimal amt;
        boolean amtNumeric;
        String memo;
    }

    // Files
    private InputStream acctIn, txnIn;
    private OutputStream newOut, rejOut, rptOut;
    private boolean acctEof = false, txnEof = false;
    private AcctRec acct;
    private TxnRec txn;

    // Params & Rates
    private int prmRunDate, prmYyyy, prmMm, prmDd;
    private String prmFeeSw;
    private final RateEnt[] rates = new RateEnt[12];
    private int rateCnt = 0;

    // Date work
    private int dwYyyy, dwMm, dwDd, dwDayno, dwQuot, dwRem;

    // Work areas
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate, wsStartDay, wsRunDay, wsLastDay, wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = BigDecimal.ZERO;
    private BigDecimal wsAccum = BigDecimal.ZERO;
    private BigDecimal wsInt = BigDecimal.ZERO;
    private BigDecimal wsTax = BigDecimal.ZERO;
    private BigDecimal wsFee = BigDecimal.ZERO;
    private BigDecimal wsExcFee = BigDecimal.ZERO;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private String wsFlag = " ";

    // Totals
    private int brCnt = 0, gtCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO, gtBal = BigDecimal.ZERO;
    private BigDecimal brInt = BigDecimal.ZERO, gtInt = BigDecimal.ZERO;

    private int returnCode = 0;

    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost app = new Intpost();
        int rc = app.run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        try (InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
             InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
             InputStream aIn = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream tIn = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream nOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream jOut = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream pOut = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            this.acctIn = aIn;
            this.txnIn = tIn;
            this.newOut = nOut;
            this.rejOut = jOut;
            this.rptOut = pOut;

            byte[] parmBuf = readFixed(parmIn, 20);
            if (parmBuf == null) {
                return 12;
            }
            String parmStr = toStr(parmBuf);
            prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
            prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
            prmMm = Integer.parseInt(parmStr.substring(4, 6));
            prmDd = Integer.parseInt(parmStr.substring(6, 8));
            prmFeeSw = parmStr.substring(8, 9);

            while (true) {
                byte[] rBuf = readFixed(rateIn, 20);
                if (rBuf == null) break;
                if (rateCnt < 12) {
                    String s = toStr(rBuf);
                    String type = s.substring(0, 2);
                    long min = Long.parseLong(s.substring(2, 11));
                    BigDecimal rate = parseUnsigned(s.substring(11, 16), 4);
                    rates[rateCnt++] = new RateEnt(type, min, rate);
                }
            }

            dwYyyy = prmYyyy;
            dwMm = prmMm;
            dwDd = prmDd;
            dayNumber();
            wsRunDay = dwDayno;
            wsYearDays = (dwRem == 0) ? 366 : 365;

            dwDd = 1;
            wsStartDate = dwYyyy * 10000 + dwMm * 100 + dwDd;
            dayNumber();
            wsStartDay = dwDayno;

            readAcct();
            readTxn();

            while (!acctEof) {
                if (acct.no <= wsPrevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acct.no));
                    return 16;
                }
                wsPrevNo = acct.no;
                if (!acct.branch.equals(wsPrevBranch)) {
                    if (!"\0\0\0\0".equals(wsPrevBranch)) {
                        writeBranchTotal();
                    }
                    wsPrevBranch = acct.branch;
                }

                wsAccum = BigDecimal.ZERO;
                wsWdCnt = 0;
                wsInt = BigDecimal.ZERO;
                wsTax = BigDecimal.ZERO;
                wsFee = BigDecimal.ZERO;
                wsExcFee = BigDecimal.ZERO;
                wsFlag = " ";
                wsLastDay = wsStartDay;

                while (!txnEof && txn.no < acct.no) {
                    orphan();
                }
                while (!txnEof && txn.no == acct.no) {
                    processTxn();
                }

                if (prmMm == 1) {
                    acct.ytdInt = BigDecimal.ZERO;
                }
                if (!acct.isClosed()) {
                    computeInterest();
                    computeFees();
                }

                writeAcct(acct);
                wsFee = wsFee.add(wsExcFee);
                writeDetail();

                brCnt++;
                gtCnt++;
                brBal = brBal.add(acct.bal);
                gtBal = gtBal.add(acct.bal);
                brInt = brInt.add(wsInt);
                gtInt = gtInt.add(wsInt);

                readAcct();
            }

            while (!txnEof) {
                orphan();
            }

            writeBranchTotal();
            writeTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
            return returnCode;
        }
    }

    private void orphan() throws IOException {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() throws IOException {
        wsRejCode = "  ";
        if (!txn.amtNumeric) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (txn.date < wsStartDate || txn.date > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if (acct.isClosed()) {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }

        dwYyyy = txn.date / 10000;
        dwMm = (txn.date / 100) % 100;
        dwDd = txn.date % 100;
        dayNumber();
        int wsTxnDay = dwDayno;
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(acct.bal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        switch (txn.code) {
            case "D" -> {
                BigDecimal next = acct.bal.add(txn.amt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acct.bal = next;
                }
            }
            case "W" -> {
                acct.bal = acct.bal.subtract(txn.amt);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case "R" -> {
                acct.bal = acct.bal.add(txn.amt);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case "F" -> acct.bal = acct.bal.subtract(txn.amt);
            default -> wsRejCode = "E3";
        }

        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void computeInterest() {
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acct.bal.multiply(BigDecimal.valueOf(wsDays)));
        if (acct.isHeld()) {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(BD_0_18)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            wsDays = wsRunDay - wsStartDay + 1;
            BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP);
            for (int i = 0; i < rateCnt; i++) {
                RateEnt r = rates[i];
                if (r.type.equals(acct.type) && wsAvg.compareTo(BigDecimal.valueOf(r.min)) >= 0) {
                    wsRate = r.rate;
                }
            }
            loyalty();
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1);
            }
        }
        acct.bal = acct.bal.add(wsInt).subtract(wsTax);
        acct.lastInt = wsInt;
        BigDecimal nextYtd = acct.ytdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
            wsFlag = "*";
        } else {
            acct.ytdInt = nextYtd;
        }
    }

    private void loyalty() {
        dwYyyy = (acct.openYy < 50 ? 2000 : 1900) + acct.openYy;
        dwMm = acct.openMm;
        dwDd = acct.openDd;
        dayNumber();
        int wsOpenDay = dwDayno;
        int wsAge = wsRunDay - wsOpenDay;
        if ("SV".equals(acct.type) && wsAge > 1095) {
            wsRate = wsRate.add(BD_0_0015);
        }
    }

    private void computeFees() {
        if ("CK".equals(acct.type) && "Y".equals(prmFeeSw) && acct.bal.compareTo(BD_1000) < 0) {
            wsFee = BD_7_50;
            if (acct.bal.compareTo(wsFee) < 0) {
                wsFee = acct.bal.abs().setScale(2, RoundingMode.DOWN);
            }
            acct.bal = acct.bal.subtract(wsFee);
        }
        if ("SV".equals(acct.type) && wsWdCnt > 6) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50).setScale(2, RoundingMode.DOWN);
            acct.bal = acct.bal.subtract(wsExcFee);
        }
    }

    private void dayNumber() {
        dwQuot = dwYyyy / 4;
        dwRem = dwYyyy % 4;
        dwDayno = dwYyyy * 365 + dwQuot + CUM_DAY[dwMm] + dwDd;
        if (dwRem == 0 && dwMm < 3) {
            dwDayno--;
        }
    }

    private void writeBranchTotal() throws IOException {
        writeTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO;
        brInt = BigDecimal.ZERO;
    }

    private void writeDetail() throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acct.no));
        sb.append(' ');
        sb.append(padRight(acct.name, 12));
        sb.append(' ');
        sb.append(fmtBal(acct.bal));
        sb.append(' ');
        sb.append(fmtInt(wsInt));
        sb.append(' ');
        sb.append(fmtTax(wsTax));
        sb.append(' ');
        sb.append(fmtFee(wsFee));
        sb.append(' ');
        sb.append(wsRate.setScale(4, RoundingMode.DOWN).toPlainString());
        sb.append(' ');
        sb.append(wsFlag);
        while (sb.length() < 90) sb.append(' ');
        rptOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(fmtCnt(cnt));
        sb.append(' ');
        sb.append(fmtRlBal(bal));
        sb.append(' ');
        sb.append(fmtRlInt(intl));
        while (sb.length() < 90) sb.append(' ');
        rptOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeAcct(AcctRec a) throws IOException {
        StringBuilder sb = new StringBuilder(80);
        sb.append(String.format("%08d", a.no));
        sb.append(padRight(a.type, 2));
        sb.append(padRight(a.branch, 4));
        sb.append(String.format("%02d%02d%02d", a.openYy, a.openMm, a.openDd));
        sb.append(formatSigned(a.bal, 11, 2));
        sb.append(formatSigned(a.lastInt, 9, 2));
        sb.append(padRight(a.status, 1));
        sb.append(formatSigned(a.ytdInt, 7, 2));
        sb.append(padRight(a.name, 20));
        sb.append(padRight(a.filler, 12));
        newOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeReject() throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] out = new byte[50];
        Arrays.fill(out, (byte) ' ');
        byte[] seq = String.format("%04d", wsRejSeq).getBytes(StandardCharsets.ISO_8859_1);
        byte[] code = padRight(wsRejCode, 2).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seq, 0, out, 0, 4);
        System.arraycopy(code, 0, out, 4, 2);
        System.arraycopy(txn.raw, 0, out, 6, 40);
        rejOut.write(out);
    }

    private void readAcct() throws IOException {
        byte[] buf = readFixed(acctIn, 80);
        if (buf == null) {
            acctEof = true;
            return;
        }
        String s = toStr(buf);
        AcctRec a = new AcctRec();
        a.no = Long.parseLong(s.substring(0, 8));
        a.type = s.substring(8, 10);
        a.branch = s.substring(10, 14);
        a.openYy = Integer.parseInt(s.substring(14, 16));
        a.openMm = Integer.parseInt(s.substring(16, 18));
        a.openDd = Integer.parseInt(s.substring(18, 20));
        a.bal = parseSigned(s.substring(20, 31), 2);
        a.lastInt = parseSigned(s.substring(31, 40), 2);
        a.status = s.substring(40, 41);
        a.ytdInt = parseSigned(s.substring(41, 48), 2);
        a.name = s.substring(48, 68);
        a.filler = s.substring(68, 80);
        acct = a;
    }

    private void readTxn() throws IOException {
        byte[] buf = readFixed(txnIn, 40);
        if (buf == null) {
            txnEof = true;
            return;
        }
        String s = toStr(buf);
        TxnRec t = new TxnRec();
        t.raw = buf;
        t.no = Long.parseLong(s.substring(0, 8));
        t.date = Integer.parseInt(s.substring(8, 16));
        t.code = s.substring(16, 17);
        t.amtRaw = s.substring(17, 26);
        t.amtNumeric = isAllDigits(t.amtRaw);
        if (t.amtNumeric) {
            t.amt = parseUnsigned(t.amtRaw, 2);
        }
        t.memo = s.substring(26, 40);
        txn = t;
    }

    private static byte[] readFixed(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) return null;
            off += n;
        }
        return buf;
    }

    private static String toStr(byte[] b) {
        return new String(b, StandardCharsets.ISO_8859_1);
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static BigDecimal parseUnsigned(String s, int scale) {
        return new BigDecimal(Long.parseLong(s)).movePointLeft(scale);
    }

    private static BigDecimal parseSigned(String s, int scale) {
        int n = s.length();
        char last = s.charAt(n - 1);
        int neg = 1;
        char digit;
        int idx;
        if ((idx = POS_OVERPUNCH.indexOf(last)) >= 0) {
            digit = (char) ('0' + idx);
        } else if ((idx = NEG_OVERPUNCH.indexOf(last)) >= 0) {
            digit = (char) ('0' + idx);
            neg = -1;
        } else {
            digit = last;
        }
        long val = Long.parseLong(s.substring(0, n - 1) + digit) * neg;
        return BigDecimal.valueOf(val).movePointLeft(scale);
    }

    private static String formatSigned(BigDecimal v, int digits, int scale) {
        BigDecimal scaled = v.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        long abs = scaled.abs().unscaledValue().longValue();
        String s = String.format("%0" + digits + "d", abs);
        if (s.length() > digits) s = s.substring(s.length() - digits);
        int lastDigit = s.charAt(digits - 1) - '0';
        char over = (neg ? NEG_OVERPUNCH : POS_OVERPUNCH).charAt(lastDigit);
        return s.substring(0, digits - 1) + over;
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) return s.substring(0, len);
        return s + " ".repeat(len - s.length());
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String fmtBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = String.format("%,.2f", v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%12s%c", num, neg ? '-' : ' ');
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String fmtInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = String.format("%,.2f", v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%9s%s", num, neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String fmtTax(BigDecimal v) {
        if (v.signum() == 0) return "       ";
        String num = String.format("%,.1f", v.abs().setScale(1, RoundingMode.DOWN));
        return String.format("%7s", num);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String fmtFee(BigDecimal v) {
        if (v.signum() == 0) return "      ";
        String num = String.format("%.2f", v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%6s", num);
    }

    // ZZ,ZZ9 (6 chars)
    private static String fmtCnt(int v) {
        return String.format("%,6d", v);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String fmtRlBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = "$" + String.format("%,.2f", v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%17s%c", num, neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String fmtRlInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String num = (neg ? "-" : "") + String.format("%,.2f", v.abs().setScale(2, RoundingMode.DOWN));
        return String.format("%16s", num);
    }
}
