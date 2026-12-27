import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal RATE_OD = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_ADD = new BigDecimal("0.0015");
    private static final BigDecimal FEE_CK = new BigDecimal("7.50");
    private static final BigDecimal FEE_CK_MIN = new BigDecimal("1000");
    private static final BigDecimal FEE_EXC = new BigDecimal("2.50");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal MAX_INT = new BigDecimal("9999999.99");
    private static final BigDecimal MAX_TAX = new BigDecimal("99999.9");
    private static final BigDecimal MAX_FEE = new BigDecimal("99999.99");
    private static final BigDecimal MAX_EXC_FEE = new BigDecimal("999.99");
    private static final BigDecimal MAX_ACCUM = new BigDecimal("999999999999.99");
    private static final BigDecimal MAX_AVG = new BigDecimal("999999999");

    private static final byte[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final byte[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    // File data
    private byte[] parmData, rateData, acctData, txnData;
    private int ratePos, acctPos, txnPos;
    private boolean rateEof, acctEof, txnEof;

    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // PARM-REC
    private int prmRunDate, prmYyyy, prmMm, prmDd;
    private char prmFeeSw;

    // RATE-TABLE
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // ACCT-REC
    private byte[] acctRec = new byte[80];
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy, acOpenMm, acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // TXN-REC
    private byte[] txnRec = new byte[40];
    private int txNo;
    private int txDate;
    private char txCode;
    private BigDecimal txAmt;
    private boolean txAmtNumeric;

    // DATE-WORK
    private int dwYyyy, dwMm, dwDd, dwDayno, dwQuot, dwRem;

    // WORK-AREAS
    private int wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate, wsStartDay, wsRunDay, wsTxnDay, wsLastDay, wsOpenDay;
    private int wsYearDays, wsDays, wsAge;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsDaily = new BigDecimal("0.00000000");
    private BigDecimal wsAccum = ZERO;
    private BigDecimal wsAvg = ZERO;
    private BigDecimal wsInt = ZERO;
    private BigDecimal wsTax = ZERO;
    private BigDecimal wsFee = ZERO;
    private BigDecimal wsExcFee = ZERO;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // TOTALS
    private int brCnt = 0;
    private BigDecimal brBal = ZERO;
    private BigDecimal brInt = ZERO;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO;
    private BigDecimal gtInt = ZERO;

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost prog = new Intpost();
        int rc = prog.run(Paths.get(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        init();
        if (returnCode != 0) {
            close(dir);
            return returnCode;
        }

        while (!acctEof) {
            if (!processAccount()) {
                close(dir);
                return returnCode;
            }
        }
        while (!txnEof) {
            orphan();
        }
        branchTotal();
        writeTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        close(dir);
        return returnCode;
    }

    private void close(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private void init() {
        if (parmData.length < 20) {
            returnCode = 12;
            return;
        }
        prmRunDate = parseUnsignedInt(parmData, 0, 8);
        prmYyyy = parseUnsignedInt(parmData, 0, 4);
        prmMm = parseUnsignedInt(parmData, 4, 2);
        prmDd = parseUnsignedInt(parmData, 6, 2);
        prmFeeSw = (char) (parmData[8] & 0xFF);

        while (!rateEof) {
            if (ratePos + 20 > rateData.length) {
                rateEof = true;
            } else {
                if (rateCnt < 12) {
                    reType[rateCnt] = new String(rateData, ratePos, 2, StandardCharsets.ISO_8859_1);
                    reMin[rateCnt] = parseUnsignedLong(rateData, ratePos + 2, 9);
                    reRate[rateCnt] = parseUnsignedDecimal(rateData, ratePos + 11, 5, 4);
                    rateCnt++;
                }
                ratePos += 20;
            }
        }

        setDwDate(prmRunDate);
        calcDayNumber();
        wsRunDay = dwDayno;
        wsYearDays = (dwRem == 0) ? 366 : 365;
        dwDd = 1;
        wsStartDate = dwYyyy * 10000 + dwMm * 100 + dwDd;
        calcDayNumber();
        wsStartDay = dwDayno;

        readAcct();
        readTxn();
    }

    private boolean processAccount() {
        if (acNo <= wsPrevNo) {
            System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acNo));
            returnCode = 16;
            return false;
        }
        wsPrevNo = acNo;
        if (!acBranch.equals(wsPrevBranch)) {
            if (!wsPrevBranch.equals("\0\0\0\0")) {
                branchTotal();
            }
            wsPrevBranch = acBranch;
        }
        wsAccum = ZERO;
        wsWdCnt = 0;
        wsInt = ZERO;
        wsTax = ZERO;
        wsFee = ZERO;
        wsExcFee = ZERO;
        wsFlag = ' ';
        wsLastDay = wsStartDay;

        while (!txnEof && txNo < acNo) {
            orphan();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }
        if (prmMm == 1) {
            acYtdInt = ZERO;
        }
        if (acStatus != 'C') {
            calcInterest();
            calcFees();
        }
        writeAccount();
        return true;
    }

    private void writeAccount() {
        // Update ACCT-REC fields in place
        writeSignedDecimal(acctRec, 20, 11, 2, acBal);
        writeSignedDecimal(acctRec, 31, 9, 2, acLastInt);
        writeSignedDecimal(acctRec, 41, 7, 2, acYtdInt);
        acctOut.write(acctRec, 0, 80);

        wsFee = truncate(wsFee.add(wsExcFee), 2, MAX_FEE);

        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
        sb.append(' ');
        sb.append(formatBal(acBal));
        sb.append(' ');
        sb.append(formatIntCr(wsInt));
        sb.append(' ');
        sb.append(formatTax(wsTax));
        sb.append(' ');
        sb.append(formatFee(wsFee));
        sb.append(' ');
        sb.append(formatRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        while (sb.length() < 90) {
            sb.append(' ');
        }
        writeString(rptOut, sb.toString());

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncateSigned(brBal.add(acBal), 2, new BigDecimal("99999999999.99"));
        gtBal = truncateSigned(gtBal.add(acBal), 2, new BigDecimal("99999999999.99"));
        brInt = truncateSigned(brInt.add(wsInt), 2, new BigDecimal("999999999.99"));
        gtInt = truncateSigned(gtInt.add(wsInt), 2, new BigDecimal("999999999.99"));

        readAcct();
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
        setDwDate(txDate);
        calcDayNumber();
        wsTxnDay = dwDayno;
        wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 2, MAX_ACCUM);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D': {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
                }
                break;
            }
            case 'W':
                acBal = truncateSigned(acBal.subtract(txAmt), 2, MAX_BAL);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = truncateSigned(acBal.add(txAmt), 2, MAX_BAL);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = truncateSigned(acBal.subtract(txAmt), 2, MAX_BAL);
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

    private void calcInterest() {
        wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = truncateSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 2, MAX_ACCUM);
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.compareTo(ZERO) < 0) {
            wsInt = wsAccum.multiply(RATE_OD)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncateSigned(wsInt, 2, MAX_INT);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP);
            wsAvg = truncateSigned(wsAvg, 0, MAX_AVG);
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg.compareTo(BigDecimal.valueOf(reMin[i])) >= 0) {
                    wsRate = reRate[i];
                }
            }
            calcLoyalty();
            wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncateSigned(wsInt, 2, MAX_INT);
            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(ZERO) < 0) {
                wsTax = wsTax.abs();
            }
            wsTax = truncate(wsTax, 1, MAX_TAX);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = ZERO;
            }
        }
        acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 2, MAX_BAL);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void calcLoyalty() {
        dwYyyy = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
        dwMm = acOpenMm;
        dwDd = acOpenDd;
        calcDayNumber();
        wsOpenDay = dwDayno;
        wsAge = wsRunDay - wsOpenDay;
        if (acType.equals("SV") && wsAge > 1095) {
            wsRate = wsRate.add(LOYALTY_ADD);
            if (wsRate.compareTo(new BigDecimal("9.9999")) > 0) {
                wsRate = wsRate.remainder(new BigDecimal("10"));
            }
        }
    }

    private void calcFees() {
        if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(FEE_CK_MIN) < 0) {
            wsFee = FEE_CK;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncate(acBal.abs(), 2, MAX_FEE);
            }
            acBal = truncateSigned(acBal.subtract(wsFee), 2, MAX_BAL);
        }
        if (acType.equals("SV") && wsWdCnt > 6) {
            wsExcFee = FEE_EXC.multiply(BigDecimal.valueOf(wsWdCnt - 6));
            wsExcFee = truncate(wsExcFee, 2, MAX_EXC_FEE);
            acBal = truncateSigned(acBal.subtract(wsExcFee), 2, MAX_BAL);
        }
    }

    private void branchTotal() {
        writeTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO;
        brInt = ZERO;
    }

    private void writeTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatCnt(cnt));
        sb.append(' ');
        sb.append(formatTotalBal(bal));
        sb.append(' ');
        sb.append(formatTotalInt(intl));
        while (sb.length() < 90) {
            sb.append(' ');
        }
        writeString(rptOut, sb.toString());
    }

    private void setDwDate(int yyyymmdd) {
        dwYyyy = yyyymmdd / 10000;
        dwMm = (yyyymmdd / 100) % 100;
        dwDd = yyyymmdd % 100;
    }

    private void calcDayNumber() {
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
        acNo = parseUnsignedInt(acctRec, 0, 8);
        acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
        acBranch = new String(acctRec, 10, 4, StandardCharsets.ISO_8859_1);
        acOpenYy = parseUnsignedInt(acctRec, 14, 2);
        acOpenMm = parseUnsignedInt(acctRec, 16, 2);
        acOpenDd = parseUnsignedInt(acctRec, 18, 2);
        acBal = parseSignedDecimal(acctRec, 20, 11, 2);
        acLastInt = parseSignedDecimal(acctRec, 31, 9, 2);
        acStatus = (char) (acctRec[40] & 0xFF);
        acYtdInt = parseSignedDecimal(acctRec, 41, 7, 2);
        acName = new String(acctRec, 48, 20, StandardCharsets.ISO_8859_1);
    }

    private void readTxn() {
        if (txnPos + 40 > txnData.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnData, txnPos, txnRec, 0, 40);
        txnPos += 40;
        txNo = parseUnsignedInt(txnRec, 0, 8);
        txDate = parseUnsignedInt(txnRec, 8, 8);
        txCode = (char) (txnRec[16] & 0xFF);
        txAmtNumeric = isAllDigits(txnRec, 17, 9);
        if (txAmtNumeric) {
            txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);
        } else {
            txAmt = ZERO;
        }
    }

    private void writeReject() {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seq = String.format("%04d", wsRejSeq).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seq, 0, rec, 0, 4);
        byte[] code = wsRejCode.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(code, 0, rec, 4, 2);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.write(rec, 0, 50);
    }

    // Parsing helpers
    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] buf, int off, int len) {
        int val = 0;
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            val = val * 10 + (b >= '0' && b <= '9' ? b - '0' : 0);
        }
        return val;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            val = val * 10 + (b >= '0' && b <= '9' ? b - '0' : 0);
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long val = parseUnsignedLong(buf, off, len);
        return BigDecimal.valueOf(val, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        long val = 0;
        boolean neg = false;
        for (int i = 0; i < len - 1; i++) {
            int b = buf[off + i] & 0xFF;
            val = val * 10 + (b >= '0' && b <= '9' ? b - '0' : 0);
        }
        int last = buf[off + len - 1] & 0xFF;
        int d = 0;
        if (last >= '0' && last <= '9') {
            d = last - '0';
        } else if (last == '{') {
            d = 0;
        } else if (last >= 'A' && last <= 'I') {
            d = last - 'A' + 1;
        } else if (last == '}') {
            d = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            d = last - 'J' + 1;
            neg = true;
        }
        val = val * 10 + d;
        if (neg) {
            val = -val;
        }
        return BigDecimal.valueOf(val, scale);
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.setScale(scale, RoundingMode.DOWN).abs().unscaledValue().longValue();
        for (int i = len - 1; i >= 0; i--) {
            int d = (int) (unscaled % 10);
            unscaled /= 10;
            if (i == len - 1) {
                buf[off + i] = neg ? NEG_OVERPUNCH[d] : POS_OVERPUNCH[d];
            } else {
                buf[off + i] = (byte) ('0' + d);
            }
        }
    }

    private static BigDecimal truncate(BigDecimal val, int scale, BigDecimal max) {
        BigDecimal v = val.setScale(scale, RoundingMode.DOWN).abs();
        if (v.compareTo(max) > 0) {
            BigDecimal mod = max.add(BigDecimal.ONE.scaleByPowerOfTen(-scale));
            v = v.remainder(mod);
        }
        return v;
    }

    private static BigDecimal truncateSigned(BigDecimal val, int scale, BigDecimal maxAbs) {
        BigDecimal v = val.setScale(scale, RoundingMode.DOWN);
        if (v.abs().compareTo(maxAbs) > 0) {
            BigDecimal mod = maxAbs.add(BigDecimal.ONE.scaleByPowerOfTen(-scale));
            v = v.remainder(mod);
        }
        return v;
    }

    // Formatting helpers
    private static String formatBal(BigDecimal v) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = v.signum() < 0;
        BigDecimal a = v.abs().setScale(2, RoundingMode.DOWN);
        String s = String.format("%,12.2f", a);
        return s + (neg ? '-' : ' ');
    }

    private static String formatIntCr(BigDecimal v) {
        // ZZ,ZZ9.99CR (11 chars)
        boolean neg = v.signum() < 0;
        BigDecimal a = v.abs().setScale(2, RoundingMode.DOWN);
        String s = String.format("%,9.2f", a);
        return s + (neg ? "CR" : "  ");
    }

    private static String formatTax(BigDecimal v) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        BigDecimal a = v.abs().setScale(1, RoundingMode.DOWN);
        if (a.signum() == 0) {
            return "       ";
        }
        return String.format("%,7.1f", a);
    }

    private static String formatFee(BigDecimal v) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        BigDecimal a = v.abs().setScale(2, RoundingMode.DOWN);
        if (a.signum() == 0) {
            return "      ";
        }
        return String.format("%6.2f", a);
    }

    private static String formatRate(BigDecimal v) {
        // 9.9(4) (6 chars)
        return String.format("%6.4f", v.abs().setScale(4, RoundingMode.DOWN));
    }

    private static String formatCnt(int cnt) {
        // ZZ,ZZ9 (6 chars)
        return String.format("%,6d", cnt);
    }

    private static String formatTotalBal(BigDecimal v) {
        // $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = v.signum() < 0;
        BigDecimal a = v.abs().setScale(2, RoundingMode.DOWN);
        String num = String.format("%,.2f", a);
        String withDollar = "$" + num;
        return String.format("%17s", withDollar) + (neg ? '-' : ' ');
    }

    private static String formatTotalInt(BigDecimal v) {
        // -,---,---,--9.99 (16 chars)
        boolean neg = v.signum() < 0;
        BigDecimal a = v.abs().setScale(2, RoundingMode.DOWN);
        String num = String.format("%,.2f", a);
        String s = (neg ? "-" : "") + num;
        return String.format("%16s", s);
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        StringBuilder sb = new StringBuilder(len);
        sb.append(s);
        while (sb.length() < len) {
            sb.append(' ');
        }
        return sb.toString();
    }

    private static void writeString(java.io.ByteArrayOutputStream out, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        out.write(b, 0, b.length);
    }
}
