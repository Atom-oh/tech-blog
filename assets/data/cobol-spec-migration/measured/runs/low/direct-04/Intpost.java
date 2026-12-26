import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Arrays;

public class Intpost {

    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN  = 40;
    private static final int REJ_LEN  = 50;
    private static final int RPT_LEN  = 90;

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal BD_0_18  = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_7_50  = new BigDecimal("7.50");
    private static final BigDecimal BD_2_50  = new BigDecimal("2.50");
    private static final BigDecimal BD_1000  = new BigDecimal("1000");
    private static final BigDecimal BD_1     = new BigDecimal("1");
    private static final BigDecimal BD_MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal BD_MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal BD_MAX_INT = new BigDecimal("9999999.99");
    private static final BigDecimal BD_MAX_TAX = new BigDecimal("99999.9");
    private static final BigDecimal BD_MAX_FEE = new BigDecimal("99999.99");
    private static final BigDecimal BD_MAX_EXC = new BigDecimal("999.99");
    private static final BigDecimal BD_MAX_RATE = new BigDecimal("9.9999");

    // Input buffers
    private byte[] parmBytes;
    private byte[] rateBytes;
    private byte[] acctBytes;
    private byte[] txnBytes;
    private int ratePos, acctPos, txnPos;

    // Output buffers
    private final ByteArrayOutputStream acctOut = new ByteArrayOutputStream();
    private final ByteArrayOutputStream rejOut  = new ByteArrayOutputStream();
    private final ByteArrayOutputStream rptOut  = new ByteArrayOutputStream();

    // PARM fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Switches
    private boolean acctEof = false;
    private boolean txnEof = false;

    // Current ACCT record
    private byte[] acctRec = new byte[ACCT_LEN];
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

    // Current TXN record
    private byte[] txnRec = new byte[TXN_LEN];
    private long txNo;
    private int txDate;
    private char txCode;
    private BigDecimal txAmt;
    private boolean txAmtNumeric;

    // Working storage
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
    private BigDecimal wsDaily;
    private BigDecimal wsAccum;
    private long wsAvg;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private String wsRejCode;
    private int wsRejSeq = 0;
    private char wsFlag;

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2);

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java -cp out Intpost <dir>");
            System.exit(1);
        }
        Path dir = Paths.get(args[0]);
        Intpost app = new Intpost();
        app.run(dir);
        System.exit(app.returnCode);
    }

    private void run(Path dir) throws IOException {
        parmBytes = Files.readAllBytes(dir.resolve("PARMIN"));
        rateBytes = Files.readAllBytes(dir.resolve("RATEIN"));
        acctBytes = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnBytes  = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmBytes.length < PARM_LEN) {
            returnCode = 12;
            writeOutputs(dir);
            return;
        }

        // Parse PARMIN
        String parmStr = new String(parmBytes, 0, PARM_LEN, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
        prmMm = Integer.parseInt(parmStr.substring(4, 6));
        prmDd = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.charAt(8);

        // Load RATEIN (up to 12 entries)
        while (ratePos + RATE_LEN <= rateBytes.length) {
            String rs = new String(rateBytes, ratePos, RATE_LEN, StandardCharsets.ISO_8859_1);
            ratePos += RATE_LEN;
            if (rateCnt < 12) {
                reType[rateCnt] = rs.substring(0, 2);
                reMin[rateCnt] = Long.parseLong(rs.substring(2, 11));
                reRate[rateCnt] = parseUnsignedDecimal(rs.substring(11, 16), 4);
                rateCnt++;
            }
        }

        int[] dr = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = dr[0];
        wsYearDays = (dr[1] == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + formatZeroPad(acNo, 8));
                returnCode = 16;
                writeOutputs(dir);
                return;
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
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                wsRejCode = "E1";
                writeReject();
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

            writeAcct();
            writeReportDetail();
            brCnt = (brCnt + 1) % 1000;
            gtCnt = (gtCnt + 1) % 100000;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            readAcct();
        }

        while (!txnEof) {
            wsRejCode = "E1";
            writeReject();
            readTxn();
        }

        writeBranchTotal();
        writeReportTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
    }

    private void processTxn() {
        wsRejCode = "  ";
        if (!txAmtNumeric) {
            wsRejCode = "E2";
            writeReject();
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            return;
        }
        if (acStatus == 'C') {
            wsRejCode = "E5";
            writeReject();
            return;
        }

        int y = txDate / 10000;
        int m = (txDate / 100) % 100;
        int d = txDate % 100;
        wsTxnDay = dayNumber(y, m, d)[0];
        wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D': {
                BigDecimal nb = acBal.add(txAmt);
                if (nb.abs().compareTo(BD_MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = nb.setScale(2, RoundingMode.DOWN);
                }
                break;
            }
            case 'W':
                acBal = truncateSigned(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = truncateSigned(acBal.add(txAmt), 9, 2);
                // PIC 9 unsigned: subtracting 1 from 0 yields abs(-1) = 1
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = truncateSigned(acBal.subtract(txAmt), 9, 2);
                break;
            default:
                wsRejCode = "E3";
                break;
        }

        if (!wsRejCode.equals("  ")) {
            writeReject();
        }
    }

    private void processInterest() {
        wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(BD_0_18)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncateSigned(wsInt, 7, 2);
        } else {
            wsDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue();
            findRate();
            applyLoyalty();
            wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncateSigned(wsInt, 7, 2);
            wsTax = wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN).abs();
            wsTax = truncateUnsigned(wsTax, 5, 1);
            if (wsTax.compareTo(BD_1) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1);
            }
        }
        // 4000-POST
        acBal = truncateSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncateSigned(wsInt, 7, 2);
        BigDecimal newYtd = acYtdInt.add(wsInt);
        if (newYtd.abs().compareTo(BD_MAX_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = newYtd.setScale(2, RoundingMode.DOWN);
        }
    }

    private void findRate() {
        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                wsRate = reRate[i];
            }
        }
    }

    private void applyLoyalty() {
        int y = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
        wsOpenDay = dayNumber(y, acOpenMm, acOpenDd)[0];
        wsAge = wsRunDay - wsOpenDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = truncateUnsigned(wsRate.add(BD_0_0015), 1, 4);
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(BD_1000) < 0) {
            wsFee = BD_7_50;
            if (acBal.compareTo(wsFee) < 0) {
                // WS-FEE is unsigned PIC 9(5)V99
                wsFee = truncateUnsigned(acBal.abs(), 5, 2);
            }
            acBal = truncateSigned(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncateUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50), 3, 2);
            acBal = truncateSigned(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
    }

    private void readAcct() {
        if (acctPos + ACCT_LEN > acctBytes.length) {
            acctEof = true;
            return;
        }
        System.arraycopy(acctBytes, acctPos, acctRec, 0, ACCT_LEN);
        acctPos += ACCT_LEN;
        String s = new String(acctRec, StandardCharsets.ISO_8859_1);
        acNo = Long.parseLong(s.substring(0, 8));
        acType = s.substring(8, 10);
        acBranch = s.substring(10, 14);
        acOpenYy = Integer.parseInt(s.substring(14, 16));
        acOpenMm = Integer.parseInt(s.substring(16, 18));
        acOpenDd = Integer.parseInt(s.substring(18, 20));
        acBal = parseSignedDecimal(s.substring(20, 31), 2);
        acLastInt = parseSignedDecimal(s.substring(31, 40), 2);
        acStatus = s.charAt(40);
        acYtdInt = parseSignedDecimal(s.substring(41, 48), 2);
        acName = s.substring(48, 68);
    }

    private void readTxn() {
        if (txnPos + TXN_LEN > txnBytes.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnBytes, txnPos, txnRec, 0, TXN_LEN);
        txnPos += TXN_LEN;
        String s = new String(txnRec, StandardCharsets.ISO_8859_1);
        txNo = Long.parseLong(s.substring(0, 8));
        txDate = Integer.parseInt(s.substring(8, 16));
        txCode = s.charAt(16);
        String amtStr = s.substring(17, 26);
        txAmtNumeric = isAllDigits(amtStr);
        if (txAmtNumeric) {
            txAmt = parseUnsignedDecimal(amtStr, 2);
        } else {
            txAmt = BigDecimal.ZERO.setScale(2);
        }
    }

    private void writeAcct() {
        byte[] out = Arrays.copyOf(acctRec, ACCT_LEN);
        putBytes(out, 20, formatSignedEbcdic(acBal, 9, 2));
        putBytes(out, 31, formatSignedEbcdic(acLastInt, 7, 2));
        putBytes(out, 41, formatSignedEbcdic(acYtdInt, 5, 2));
        acctOut.write(out, 0, ACCT_LEN);
    }

    private void writeReject() {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] out = new byte[REJ_LEN];
        Arrays.fill(out, (byte) ' ');
        putBytes(out, 0, formatZeroPad(wsRejSeq, 4));
        putBytes(out, 4, wsRejCode);
        System.arraycopy(txnRec, 0, out, 6, TXN_LEN);
        rejOut.write(out, 0, REJ_LEN);
    }

    private void writeReportDetail() {
        BigDecimal totalFee = truncateUnsigned(wsFee.add(wsExcFee), 5, 2);
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(formatZeroPad(acNo, 8));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
        sb.append(' ');
        sb.append(formatRdBal(acBal));
        sb.append(' ');
        sb.append(formatRdInt(wsInt));
        sb.append(' ');
        sb.append(formatRdTax(wsTax));
        sb.append(' ');
        sb.append(formatRdFee(totalFee));
        sb.append(' ');
        sb.append(formatRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        while (sb.length() < RPT_LEN) sb.append(' ');
        rptOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1), 0, RPT_LEN);
    }

    private void writeBranchTotal() {
        writeReportTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2);
        brInt = BigDecimal.ZERO.setScale(2);
    }

    private void writeReportTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatRlCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(intl));
        while (sb.length() < RPT_LEN) sb.append(' ');
        rptOut.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1), 0, RPT_LEN);
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    // --- Formatting helpers ---

    private static String formatRdBal(BigDecimal v) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 9);
        String intPart = digits.substring(0, 7);
        String decPart = digits.substring(7, 9);
        String raw = intPart.charAt(0) + "," + intPart.substring(1, 4) + "," + intPart.substring(4, 7);
        char[] ch = raw.toCharArray();
        for (int i = 0; i < ch.length - 1; i++) {
            if (ch[i] == '0' || ch[i] == ',') {
                ch[i] = ' ';
            } else {
                break;
            }
        }
        return new String(ch) + "." + decPart + (neg ? "-" : " ");
    }

    private static String formatRdInt(BigDecimal v) {
        // ZZ,ZZ9.99CR (11 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 7);
        String intPart = digits.substring(0, 5);
        String decPart = digits.substring(5, 7);
        String raw = intPart.substring(0, 2) + "," + intPart.substring(2, 5);
        char[] ch = raw.toCharArray();
        for (int i = 0; i < ch.length - 1; i++) {
            if (ch[i] == '0' || ch[i] == ',') {
                ch[i] = ' ';
            } else {
                break;
            }
        }
        return new String(ch) + "." + decPart + (neg ? "CR" : "  ");
    }

    private static String formatRdTax(BigDecimal v) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (v.signum() == 0) return "       ";
        BigDecimal abs = v.abs().setScale(1, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 5);
        String intPart = digits.substring(0, 4);
        String decPart = digits.substring(4, 5);
        String raw = intPart.charAt(0) + "," + intPart.substring(1, 4);
        char[] ch = raw.toCharArray();
        for (int i = 0; i < ch.length - 1; i++) {
            if (ch[i] == '0' || ch[i] == ',') {
                ch[i] = ' ';
            } else {
                break;
            }
        }
        return new String(ch) + "." + decPart;
    }

    private static String formatRdFee(BigDecimal v) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (v.signum() == 0) return "      ";
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 5);
        String intPart = digits.substring(0, 3);
        String decPart = digits.substring(3, 5);
        char[] ch = intPart.toCharArray();
        for (int i = 0; i < ch.length - 1; i++) {
            if (ch[i] == '0') {
                ch[i] = ' ';
            } else {
                break;
            }
        }
        return new String(ch) + "." + decPart;
    }

    private static String formatRate(BigDecimal v) {
        BigDecimal abs = v.abs().setScale(4, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 5);
        return digits.charAt(0) + "." + digits.substring(1);
    }

    private static String formatRlCnt(int cnt) {
        // ZZ,ZZ9 (6 chars)
        String digits = formatZeroPad(cnt, 5);
        String raw = digits.substring(0, 2) + "," + digits.substring(2, 5);
        char[] ch = raw.toCharArray();
        for (int i = 0; i < ch.length - 1; i++) {
            if (ch[i] == '0' || ch[i] == ',') {
                ch[i] = ' ';
            } else {
                break;
            }
        }
        return new String(ch);
    }

    private static String formatRlBal(BigDecimal v) {
        // $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 13);
        String ip = digits.substring(0, 11);
        String dp = digits.substring(11, 13);
        String raw = ip.substring(0, 2) + "," + ip.substring(2, 5) + "," +
                     ip.substring(5, 8) + "," + ip.substring(8, 11);
        // Find first significant digit index (at least the last '9' position)
        int firstSig = raw.length() - 1;
        for (int i = 0; i < raw.length(); i++) {
            if (raw.charAt(i) >= '1' && raw.charAt(i) <= '9') {
                firstSig = i;
                break;
            }
        }
        char[] ch = raw.toCharArray();
        for (int i = 0; i < firstSig - 1; i++) {
            ch[i] = ' ';
        }
        if (firstSig > 0) {
            ch[firstSig - 1] = '$';
        }
        return new String(ch) + "." + dp + (neg ? "-" : " ");
    }

    private static String formatRlInt(BigDecimal v) {
        // -,---,---,--9.99 (16 chars)
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(2, RoundingMode.DOWN);
        String digits = formatZeroPad(abs.unscaledValue().longValue(), 12);
        String ip = digits.substring(0, 10);
        String dp = digits.substring(10, 12);
        String raw = ip.substring(0, 1) + "," + ip.substring(1, 4) + "," +
                     ip.substring(4, 7) + "," + ip.substring(7, 10);
        int firstSig = raw.length() - 1;
        for (int i = 0; i < raw.length(); i++) {
            if (raw.charAt(i) >= '1' && raw.charAt(i) <= '9') {
                firstSig = i;
                break;
            }
        }
        char[] ch = raw.toCharArray();
        for (int i = 0; i < firstSig - 1; i++) {
            ch[i] = ' ';
        }
        if (firstSig > 0) {
            ch[firstSig - 1] = neg ? '-' : ' ';
        }
        return new String(ch) + "." + dp;
    }

    // --- EBCDIC overpunch helpers ---

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal parseSignedDecimal(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        char lastDigit;
        if (last >= '0' && last <= '9') {
            lastDigit = last;
        } else if (last == '{') {
            lastDigit = '0';
        } else if (last >= 'A' && last <= 'I') {
            lastDigit = (char) ('1' + (last - 'A'));
        } else if (last == '}') {
            neg = true;
            lastDigit = '0';
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            lastDigit = (char) ('1' + (last - 'J'));
        } else {
            throw new IllegalArgumentException("Invalid overpunch char: " + last);
        }
        String numStr = (neg ? "-" : "") + s.substring(0, len - 1) + lastDigit;
        return new BigDecimal(numStr).movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
    }

    private static String formatSignedEbcdic(BigDecimal v, int intDigits, int scale) {
        boolean neg = v.signum() < 0;
        BigDecimal abs = v.abs().setScale(scale, RoundingMode.DOWN);
        int totalDigits = intDigits + scale;
        String digits = formatZeroPad(abs.unscaledValue().longValue(), totalDigits);
        int lastDigit = digits.charAt(totalDigits - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        return digits.substring(0, totalDigits - 1) + overpunch;
    }

    private static BigDecimal truncateSigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal scaled = v.setScale(scale, RoundingMode.DOWN);
        long mod = pow10(intDigits + scale);
        long u = scaled.unscaledValue().longValue() % mod;
        return BigDecimal.valueOf(u, scale);
    }

    private static BigDecimal truncateUnsigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal scaled = v.abs().setScale(scale, RoundingMode.DOWN);
        long mod = pow10(intDigits + scale);
        long u = scaled.unscaledValue().longValue() % mod;
        return BigDecimal.valueOf(u, scale);
    }

    private static long pow10(int n) {
        long r = 1;
        for (int i = 0; i < n; i++) r *= 10;
        return r;
    }

    private static boolean isAllDigits(String s) {
        if (s.isEmpty()) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static String formatZeroPad(long n, int width) {
        long mod = pow10(width);
        String s = Long.toString(Math.abs(n) % mod);
        if (s.length() >= width) return s.substring(s.length() - width);
        StringBuilder sb = new StringBuilder(width);
        for (int i = s.length(); i < width; i++) sb.append('0');
        sb.append(s);
        return sb.toString();
    }

    private static String padRight(String s, int width) {
        if (s.length() >= width) return s.substring(0, width);
        StringBuilder sb = new StringBuilder(width);
        sb.append(s);
        for (int i = s.length(); i < width; i++) sb.append(' ');
        return sb.toString();
    }

    private static void putBytes(byte[] dst, int offset, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(b, 0, dst, offset, b.length);
    }
}
