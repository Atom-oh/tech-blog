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

    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1);
    private static final BigDecimal ONE_HUNDRED_THOUSAND = new BigDecimal("100000.00");
    private static final BigDecimal ONE_BILLION = new BigDecimal("1000000000.00");
    private static final BigDecimal RATE_018 = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_MIN_BAL = new BigDecimal("1000.00");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("3.00");

    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    // Inputs
    private byte[] parmData;
    private byte[] rateData;
    private byte[] acctData;
    private byte[] txnData;

    private int ratePos = 0;
    private int acctPos = 0;
    private int txnPos = 0;

    private boolean rateEof = false;
    private boolean acctEof = false;
    private boolean txnEof = false;

    private byte[] curAcct;
    private byte[] curTxn;

    // Outputs
    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Rate table
    private final RateEntry[] rateTable = new RateEntry[12];
    private int rateCnt = 0;

    // Work areas
    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = new byte[]{0, 0, 0, 0};
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;
    private int wsLastDay;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4; // NOT reset per account!
    private BigDecimal wsAccum;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private char wsFlag;
    private int wsRejSeq = 0;

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Parsed current account fields
    private long acNo;
    private String acType;
    private byte[] acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private byte[] acName;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        Intpost prog = new Intpost();
        int rc = prog.run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            writeOutputs(dir);
            return 12;
        }

        prmRunDate = parseUnsignedInt(parmData, 0, 8);
        prmYyyy = parseUnsignedInt(parmData, 0, 4);
        prmMm = parseUnsignedInt(parmData, 4, 2);
        prmDd = parseUnsignedInt(parmData, 6, 2);
        prmFeeSw = (char) (parmData[8] & 0xFF);

        loadRates();

        int[] runDayRes = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayRes[0];
        wsYearDays = (runDayRes[1] == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            int rc = processAccount();
            if (rc != 0) {
                writeOutputs(dir);
                return rc;
            }
        }

        while (!txnEof) {
            rejectOrphan();
        }

        writeBranchTotal();
        writeTotalLine("TOTAL   ", "    ", gtCnt, gtBal, gtInt);

        writeOutputs(dir);
        return 0;
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private void loadRates() {
        while (!rateEof) {
            if (ratePos + 20 > rateData.length) {
                rateEof = true;
                break;
            }
            byte[] rec = Arrays.copyOfRange(rateData, ratePos, ratePos + 20);
            ratePos += 20;
            if (rateCnt < 12) {
                RateEntry e = new RateEntry();
                e.type = new String(rec, 0, 2, StandardCharsets.ISO_8859_1);
                e.min = parseUnsignedLong(rec, 2, 9);
                e.rate = parseUnsignedDecimal(rec, 11, 5, 4);
                rateTable[rateCnt++] = e;
            }
        }
    }

    private void readAcct() {
        if (acctPos + 80 > acctData.length) {
            acctEof = true;
            curAcct = null;
            return;
        }
        curAcct = Arrays.copyOfRange(acctData, acctPos, acctPos + 80);
        acctPos += 80;
        acNo = parseUnsignedLong(curAcct, 0, 8);
        acType = new String(curAcct, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch = Arrays.copyOfRange(curAcct, 10, 14);
        acOpenYy = parseUnsignedInt(curAcct, 14, 2);
        acOpenMm = parseUnsignedInt(curAcct, 16, 2);
        acOpenDd = parseUnsignedInt(curAcct, 18, 2);
        acBal = parseSignedDecimal(curAcct, 20, 11, 2);
        acLastInt = parseSignedDecimal(curAcct, 31, 9, 2);
        acStatus = (char) (curAcct[40] & 0xFF);
        acYtdInt = parseSignedDecimal(curAcct, 41, 7, 2);
        acName = Arrays.copyOfRange(curAcct, 48, 68);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            curTxn = null;
            return;
        }
        curTxn = Arrays.copyOfRange(txnData, txnPos, txnPos + 40);
        txnPos += 40;
    }

    private int processAccount() {
        if (acNo <= wsPrevNo) {
            return 16;
        }
        wsPrevNo = acNo;
        if (!Arrays.equals(acBranch, wsPrevBranch)) {
            if (!isLowValues(wsPrevBranch)) {
                writeBranchTotal();
            }
            wsPrevBranch = Arrays.copyOf(acBranch, 4);
        }

        wsAccum = ZERO_2;
        wsWdCnt = 0;
        wsInt = ZERO_2;
        wsTax = ZERO_1;
        wsFee = ZERO_2;
        wsExcFee = ZERO_2;
        wsFlag = ' ';
        wsLastDay = wsStartDay;
        // wsRate is intentionally NOT reset

        while (!txnEof && parseUnsignedLong(curTxn, 0, 8) < acNo) {
            rejectOrphan();
        }
        while (!txnEof && parseUnsignedLong(curTxn, 0, 8) == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = ZERO_2;
        }

        if (acStatus != 'C') {
            processInterest();
            processFees();
        }

        writeAcctOut();
        wsFee = wsFee.add(wsExcFee).setScale(2, RoundingMode.DOWN);
        writeDetailLine();

        brCnt += 1;
        gtCnt += 1;
        brBal = truncate(brBal.add(acBal), 11, 2);
        gtBal = truncate(gtBal.add(acBal), 11, 2);
        brInt = truncate(brInt.add(wsInt), 9, 2);
        gtInt = truncate(gtInt.add(wsInt), 9, 2);

        readAcct();
        return 0;
    }

    private void rejectOrphan() {
        writeReject("E1");
        readTxn();
    }

    private void processTxn() {
        String rejCode = null;
        if (!isUnsignedNumeric(curTxn, 17, 9)) {
            writeReject("E2");
            readTxn();
            return;
        }
        int txDate = parseUnsignedInt(curTxn, 8, 8);
        if (txDate < wsStartDate || txDate > prmRunDate) {
            writeReject("E4");
            readTxn();
            return;
        }
        if (acStatus == 'C') {
            writeReject("E5");
            readTxn();
            return;
        }

        int txY = txDate / 10000;
        int txM = (txDate / 100) % 100;
        int txD = txDate % 100;
        int wsTxnDay = dayNumber(txY, txM, txD)[0];
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = truncate(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = wsTxnDay;

        char txCode = (char) (curTxn[16] & 0xFF);
        BigDecimal txAmt = parseUnsignedDecimal(curTxn, 17, 9, 2);

        switch (txCode) {
            case 'D': {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(ONE_BILLION) >= 0) {
                    rejCode = "E6";
                } else {
                    acBal = next.setScale(2, RoundingMode.DOWN);
                }
                break;
            }
            case 'W': {
                acBal = truncate(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 100;
                break;
            }
            case 'R': {
                acBal = truncate(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 100;
                break;
            }
            case 'F': {
                acBal = truncate(acBal.subtract(txAmt), 9, 2);
                break;
            }
            default: {
                rejCode = "E3";
                break;
            }
        }

        if (rejCode != null) {
            writeReject(rejCode);
        }
        readTxn();
    }

    private void processInterest() {
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = truncate(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            BigDecimal num = wsAccum.multiply(RATE_018);
            wsInt = num.divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncate(wsInt, 7, 2);
            postInterest();
            return;
        }

        int periodDays = wsRunDay - wsStartDay + 1;
        BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP);
        long avgLong = wsAvg.longValue();

        for (int i = 0; i < rateCnt; i++) {
            RateEntry e = rateTable[i];
            if (e.type.equals(acType) && avgLong >= e.min) {
                wsRate = e.rate;
            }
        }

        int openY = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
        int openDay = dayNumber(openY, acOpenMm, acOpenDd)[0];
        int age = wsRunDay - openDay;
        if ("SV".equals(acType) && age > 1095) {
            wsRate = truncate(wsRate.add(LOYALTY_BONUS), 1, 4);
        }

        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
        wsInt = truncate(wsInt, 7, 2);

        wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
        if (wsTax.compareTo(BigDecimal.ZERO) < 0) {
            wsTax = wsTax.abs();
        }
        wsTax = truncate(wsTax, 5, 1);
        if (wsTax.compareTo(BigDecimal.ONE) < 0) {
            wsTax = ZERO_1;
        }

        postInterest();
    }

    private void postInterest() {
        acBal = truncate(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncate(wsInt, 7, 2);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(ONE_HUNDRED_THOUSAND) >= 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(CK_MIN_BAL) < 0) {
            wsFee = CK_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncate(acBal.abs(), 5, 2);
            }
            acBal = truncate(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 8) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 8).multiply(EXC_FEE_UNIT).setScale(2, RoundingMode.DOWN);
            acBal = truncate(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAcctOut() {
        byte[] out = Arrays.copyOf(curAcct, 80);
        writeSignedDecimal(out, 20, 11, 2, acBal);
        writeSignedDecimal(out, 31, 9, 2, acLastInt);
        writeSignedDecimal(out, 41, 7, 2, acYtdInt);
        acctOut.writeBytes(out);
    }

    private void writeReject(String code) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seq = String.format("%04d", wsRejSeq).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seq, 0, rec, 0, 4);
        byte[] c = code.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(c, 0, rec, 4, 2);
        System.arraycopy(curTxn, 0, rec, 6, 40);
        rejOut.writeBytes(rec);
    }

    private void writeDetailLine() {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(new String(acName, 0, 12, StandardCharsets.ISO_8859_1));
        sb.append(' ');
        sb.append(formatBal(acBal));
        sb.append(' ');
        sb.append(formatInt(wsInt));
        sb.append(' ');
        sb.append(formatTax(wsTax));
        sb.append(' ');
        sb.append(formatFee(wsFee));
        sb.append(' ');
        sb.append(formatRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        sb.append("                   ");
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH  ", new String(wsPrevBranch, StandardCharsets.ISO_8859_1), brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(text);
        sb.append(' ');
        sb.append(branch);
        sb.append(' ');
        sb.append(formatCnt(cnt));
        sb.append(' ');
        sb.append(formatTotalBal(bal));
        sb.append(' ');
        sb.append(formatTotalInt(intr));
        sb.append("                                  ");
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static String formatBal(BigDecimal v) {
        // PIC Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        long cents = Math.abs(v.movePointRight(2).longValue());
        long whole = cents / 100;
        long frac = cents % 100;
        String num = String.format("%,9d.%02d", whole, frac);
        if (num.length() > 12) {
            num = num.substring(num.length() - 12);
        }
        return num + (neg ? "-" : " ");
    }

    private static String formatInt(BigDecimal v) {
        // PIC ZZ,ZZ9.99CR (11 chars)
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        long cents = Math.abs(v.movePointRight(2).longValue());
        long whole = cents / 100;
        long frac = cents % 100;
        String num = String.format("%,6d.%02d", whole, frac);
        if (num.length() > 9) {
            num = num.substring(num.length() - 9);
        }
        return num + (neg ? "CR" : "  ");
    }

    private static String formatTax(BigDecimal v) {
        // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (v.compareTo(BigDecimal.ZERO) == 0) {
            return "       ";
        }
        long tenths = Math.abs(v.movePointRight(1).longValue());
        long whole = tenths / 10;
        long frac = tenths % 10;
        String num = String.format("%,5d.%01d", whole, frac);
        if (num.length() > 7) {
            num = num.substring(num.length() - 7);
        }
        return num;
    }

    private static String formatFee(BigDecimal v) {
        // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (v.compareTo(BigDecimal.ZERO) == 0) {
            return "      ";
        }
        long cents = Math.abs(v.movePointRight(2).longValue());
        long whole = cents / 100;
        long frac = cents % 100;
        String num = String.format("%3d.%02d", whole, frac);
        if (num.length() > 6) {
            num = num.substring(num.length() - 6);
        }
        return num;
    }

    private static String formatRate(BigDecimal v) {
        // PIC 9.9(4) (6 chars)
        long val = Math.abs(v.movePointRight(4).longValue());
        long whole = (val / 10000) % 10;
        long frac = val % 10000;
        return String.format("%d.%04d", whole, frac);
    }

    private static String formatCnt(int cnt) {
        // PIC ZZ,ZZ9 (6 chars)
        String s = String.format("%,6d", cnt);
        if (s.length() > 6) {
            s = s.substring(s.length() - 6);
        }
        return s;
    }

    private static String formatTotalBal(BigDecimal v) {
        // PIC $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        long cents = Math.abs(v.movePointRight(2).longValue());
        long whole = cents / 100;
        long frac = cents % 100;
        String core = "$" + String.format("%,d.%02d", whole, frac);
        if (core.length() > 17) {
            core = core.substring(core.length() - 17);
        }
        return String.format("%17s%s", core, neg ? "-" : " ");
    }

    private static String formatTotalInt(BigDecimal v) {
        // PIC -,---,---,--9.99 (16 chars)
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        long cents = Math.abs(v.movePointRight(2).longValue());
        long whole = cents / 100;
        long frac = cents % 100;
        String core = (neg ? "-" : "") + String.format("%,d.%02d", whole, frac);
        if (core.length() > 16) {
            core = core.substring(core.length() - 16);
        }
        return String.format("%16s", core);
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
    }

    private static boolean isLowValues(byte[] b) {
        for (byte x : b) {
            if (x != 0) return false;
        }
        return true;
    }

    private static boolean isUnsignedNumeric(byte[] data, int off, int len) {
        for (int i = 0; i < len; i++) {
            int c = data[off + i] & 0xFF;
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] data, int off, int len) {
        return (int) parseUnsignedLong(data, off, len);
    }

    private static long parseUnsignedLong(byte[] data, int off, int len) {
        long res = 0;
        for (int i = 0; i < len; i++) {
            int d = (data[off + i] & 0xFF) - '0';
            res = res * 10 + d;
        }
        return res;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] data, int off, int len, int scale) {
        long unscaled = parseUnsignedLong(data, off, len);
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] data, int off, int len, int scale) {
        long unscaled = 0;
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            int d = (data[off + i] & 0xFF) - '0';
            unscaled = unscaled * 10 + d;
        }
        char last = (char) (data[off + len - 1] & 0xFF);
        int posIdx = POS_OVERPUNCH.indexOf(last);
        int negIdx = NEG_OVERPUNCH.indexOf(last);
        if (posIdx >= 0) {
            unscaled = unscaled * 10 + posIdx;
        } else if (negIdx >= 0) {
            unscaled = unscaled * 10 + negIdx;
            neg = true;
        } else {
            unscaled = unscaled * 10 + (last - '0');
        }
        BigDecimal val = BigDecimal.valueOf(unscaled, scale);
        return neg ? val.negate() : val;
    }

    private static void writeSignedDecimal(byte[] out, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        long unscaled = Math.abs(val.movePointRight(scale).longValue());
        long mod = 1;
        for (int i = 0; i < len; i++) mod *= 10;
        unscaled %= mod;

        for (int i = len - 1; i >= 0; i--) {
            int d = (int) (unscaled % 10);
            unscaled /= 10;
            if (i == len - 1) {
                out[off + i] = (byte) (neg ? NEG_OVERPUNCH.charAt(d) : POS_OVERPUNCH.charAt(d));
            } else {
                out[off + i] = (byte) ('0' + d);
            }
        }
    }

    private static BigDecimal truncate(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        long unscaled = scaled.unscaledValue().longValue();
        long mod = 1;
        for (int i = 0; i < intDigits + scale; i++) mod *= 10;
        unscaled %= mod;
        return BigDecimal.valueOf(unscaled, scale);
    }
}
