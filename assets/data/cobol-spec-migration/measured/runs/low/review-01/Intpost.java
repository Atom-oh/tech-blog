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

    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1, RoundingMode.UNNECESSARY);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4, RoundingMode.UNNECESSARY);
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal THOUSAND = new BigDecimal("1000");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_RATE = new BigDecimal("2.50");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");

    // Rate table (max 12)
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];
    private int rateCnt = 0;

    // Input buffers
    private byte[] acctData;
    private int acctPos = 0;
    private boolean acctEof = false;
    private byte[] acctRec = new byte[80];

    private byte[] txnData;
    private int txnPos = 0;
    private boolean txnEof = false;
    private byte[] txnRec = new byte[40];

    // Output buffers
    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private String prmFeeSw;

    // Work areas
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\u0000\u0000\u0000\u0000";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4; // Intentionally NOT reset per account (matches COBOL)
    private BigDecimal wsAccum = ZERO_2;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = ZERO_1;
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Current account fields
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

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    private Path dir;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        this.dir = dir;
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        if (parmData.length < 20) {
            writeOutputs();
            return 12;
        }
        String parmStr = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
        prmMm = Integer.parseInt(parmStr.substring(4, 6));
        prmDd = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.substring(8, 9);

        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        for (int p = 0; p + 20 <= rateData.length && rateCnt < 12; p += 20) {
            String r = new String(rateData, p, 20, StandardCharsets.ISO_8859_1);
            reType[rateCnt] = r.substring(0, 2);
            reMin[rateCnt] = Long.parseLong(r.substring(2, 11));
            reRate[rateCnt] = new BigDecimal(r.substring(11, 12) + "." + r.substring(12, 16));
            rateCnt++;
        }

        wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));
        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acNo);
                writeOutputs();
                return 16;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\u0000\u0000\u0000\u0000")) {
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

            while (!txnEof && parseTxnNo() < acNo) {
                orphan();
            }
            while (!txnEof && parseTxnNo() == acNo) {
                processTxn();
            }

            if (prmMm == 1) {
                acYtdInt = ZERO_2;
            }
            if (acStatus != 'C') {
                calcInterest();
                calcFees();
            }

            writeAcct();
            writeDetailReport();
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

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs();
        return 0;
    }

    private void writeOutputs() throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private void readAcct() {
        if (acctPos + 80 <= acctData.length) {
            System.arraycopy(acctData, acctPos, acctRec, 0, 80);
            acctPos += 80;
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
        } else {
            acctEof = true;
        }
    }

    private void writeAcct() {
        StringBuilder sb = new StringBuilder(80);
        sb.append(String.format("%08d", acNo));
        sb.append(acType);
        sb.append(acBranch);
        sb.append(String.format("%02d%02d%02d", acOpenYy, acOpenMm, acOpenDd));
        sb.append(formatSignedDecimal(acBal, 11, 2));
        sb.append(formatSignedDecimal(acLastInt, 9, 2));
        sb.append(acStatus);
        sb.append(formatSignedDecimal(acYtdInt, 7, 2));
        sb.append(acName);
        byte[] head = sb.toString().getBytes(StandardCharsets.ISO_8859_1);
        acctOut.write(head, 0, 68);
        acctOut.write(acctRec, 68, 12);
    }

    private void readTxn() {
        if (txnPos + 40 <= txnData.length) {
            System.arraycopy(txnData, txnPos, txnRec, 0, 40);
            txnPos += 40;
        } else {
            txnEof = true;
        }
    }

    private long parseTxnNo() {
        String s = new String(txnRec, 0, 8, StandardCharsets.ISO_8859_1);
        return Long.parseLong(s);
    }

    private void orphan() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
        String s = new String(txnRec, StandardCharsets.ISO_8859_1);
        wsRejCode = "  ";
        String amtStr = s.substring(17, 26);
        if (!isAllDigits(amtStr)) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        int txDate = Integer.parseInt(s.substring(8, 16));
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
        int txY = txDate / 10000;
        int txM = (txDate / 100) % 100;
        int txD = txDate % 100;
        int wsTxnDay = dayNumber(txY, txM, txD);
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        BigDecimal txAmt = new BigDecimal(amtStr.substring(0, 7) + "." + amtStr.substring(7, 9));
        char txCode = s.charAt(16);
        switch (txCode) {
            case 'D':
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
                }
                break;
            case 'W':
                acBal = acBal.subtract(txAmt);
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal = acBal.add(txAmt);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal = acBal.subtract(txAmt);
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
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            wsDays = wsRunDay - wsStartDay + 1;
            long wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }
            int openYear = (acOpenYy < 50 ? 2000 : 1900) + acOpenYy;
            int openDay = dayNumber(openYear, acOpenMm, acOpenDd);
            int age = wsRunDay - openDay;
            if (acType.equals("SV") && age > 1095) {
                wsRate = wsRate.add(LOYALTY_BONUS);
            }
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = ZERO_1;
            }
        }
        acBal = acBal.add(wsInt).subtract(wsTax);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void calcFees() {
        if (acType.equals("CK") && prmFeeSw.equals("Y") && acBal.compareTo(THOUSAND) < 0) {
            wsFee = CK_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
            }
            acBal = acBal.subtract(wsFee);
        }
        if (acType.equals("SV") && wsWdCnt > 6) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_RATE).setScale(2, RoundingMode.UNNECESSARY);
            acBal = acBal.subtract(wsExcFee);
        }
    }

    private void writeReject() {
        wsRejSeq++;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] head = (String.format("%04d", wsRejSeq) + wsRejCode).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(head, 0, rec, 0, 6);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.write(rec, 0, 50);
    }

    private void writeDetailReport() {
        BigDecimal totalFee = wsFee.add(wsExcFee).setScale(2, RoundingMode.DOWN);
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(padRight(acName, 12));
        sb.append(' ');
        sb.append(formatBal(acBal));
        sb.append(' ');
        sb.append(formatInt(wsInt));
        sb.append(' ');
        sb.append(formatTax(wsTax));
        sb.append(' ');
        sb.append(formatFee(totalFee));
        sb.append(' ');
        sb.append(wsRate.setScale(4, RoundingMode.DOWN).toPlainString());
        sb.append(' ');
        sb.append(wsFlag);
        sb.append("                    "); // 20 spaces
        byte[] bytes = sb.toString().getBytes(StandardCharsets.ISO_8859_1);
        rptOut.write(bytes, 0, 90);
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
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
        sb.append("                                  "); // 34 spaces
        byte[] bytes = sb.toString().getBytes(StandardCharsets.ISO_8859_1);
        rptOut.write(bytes, 0, 90);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int dayno = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static BigDecimal parseSignedDecimal(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        int lastDigit;
        if (last == '{') {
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
            lastDigit = last - '0';
        }
        String digits = s.substring(0, len - 1) + (char) ('0' + lastDigit);
        long unscaled = Long.parseLong(digits);
        if (neg) unscaled = -unscaled;
        return BigDecimal.valueOf(unscaled, scale);
    }

    private static String formatSignedDecimal(BigDecimal val, int width, int scale) {
        long unscaled = val.setScale(scale, RoundingMode.DOWN).unscaledValue().longValue();
        boolean neg = unscaled < 0;
        long abs = Math.abs(unscaled);
        long mod = 1;
        for (int i = 0; i < width; i++) mod *= 10;
        abs %= mod;
        String digits = String.format("%0" + width + "d", abs);
        int lastDigit = digits.charAt(width - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        }
        return digits.substring(0, width - 1) + overpunch;
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) return s.substring(0, len);
        return s + " ".repeat(len - s.length());
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal v) {
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        String num = String.format("%,12.2f", v.abs().setScale(2, RoundingMode.DOWN));
        if (num.length() > 12) num = num.substring(num.length() - 12);
        return num + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatInt(BigDecimal v) {
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        String num = String.format("%,9.2f", v.abs().setScale(2, RoundingMode.DOWN));
        if (num.length() > 9) num = num.substring(num.length() - 9);
        return num + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal v) {
        BigDecimal s = v.abs().setScale(1, RoundingMode.DOWN);
        if (s.compareTo(BigDecimal.ZERO) == 0) return "       ";
        String num = String.format("%,7.1f", s);
        if (num.length() > 7) num = num.substring(num.length() - 7);
        return num;
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal v) {
        BigDecimal s = v.abs().setScale(2, RoundingMode.DOWN);
        if (s.compareTo(BigDecimal.ZERO) == 0) return "      ";
        String num = String.format("%6.2f", s);
        if (num.length() > 6) num = num.substring(num.length() - 6);
        return num;
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int c) {
        String num = String.format("%,6d", c);
        if (num.length() > 6) num = num.substring(num.length() - 6);
        return num;
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal v) {
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        String num = String.format("%,.2f", v.abs().setScale(2, RoundingMode.DOWN));
        String withDollar = "$" + num;
        if (withDollar.length() < 17) {
            withDollar = " ".repeat(17 - withDollar.length()) + withDollar;
        } else if (withDollar.length() > 17) {
            withDollar = withDollar.substring(withDollar.length() - 17);
        }
        return withDollar + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal v) {
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        String num = String.format("%,.2f", v.abs().setScale(2, RoundingMode.DOWN));
        String s = (neg ? "-" : "") + num;
        if (s.length() < 16) {
            s = " ".repeat(16 - s.length()) + s;
        } else if (s.length() > 16) {
            s = s.substring(s.length() - 16);
        }
        return s;
    }
}
