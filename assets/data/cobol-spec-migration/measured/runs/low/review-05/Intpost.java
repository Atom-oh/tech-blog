import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal BD_NEG_RATE = new BigDecimal("0.18");
    private static final BigDecimal BD_TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal BD_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal BD_SCALE_100 = new BigDecimal("100");
    private static final long MAX_BAL_CENTS = 999_999_999_99L; // S9(9)V99
    private static final long MAX_YTD_CENTS = 9_999_999L;      // S9(5)V99

    private byte[] acctData;
    private int acctPos = 0;
    private byte[] txnData;
    private int txnPos = 0;

    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    private boolean acctEof = false;
    private boolean txnEof = false;

    private byte[] currAcct;
    private byte[] currTxn;

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Parm fields
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    // Current account fields
    private long acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private long acBal;       // cents
    private long acLastInt;   // cents
    private char acStatus;
    private long acYtdInt;    // cents
    private String acName;

    // Current txn fields
    private long txNo;
    private int txDate;
    private char txCode;
    private String txAmtRaw;
    private long txAmt;       // cents

    // Work areas
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0"; // LOW-VALUES
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt = 0;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
    private BigDecimal wsAccum = BigDecimal.ZERO; // in dollars (exact cents)
    private long wsAvg = 0;
    private long wsInt = 0;     // cents
    private long wsTax = 0;     // tenths of a dollar (PIC 9(5)V9)
    private long wsFee = 0;     // cents (PIC 9(5)V99)
    private long wsExcFee = 0;  // cents (PIC 9(3)V99)
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private long brBal = 0; // cents
    private long brInt = 0; // cents
    private int gtCnt = 0;
    private long gtBal = 0; // cents
    private long gtInt = 0; // cents

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: Intpost <dir>");
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < PARM_LEN) {
            returnCode = 12;
            writeOutputs(dir);
            return returnCode;
        }

        String parmStr = new String(parmData, 0, PARM_LEN, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
        prmMm = Integer.parseInt(parmStr.substring(4, 6));
        prmDd = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.charAt(8);

        // Load rate table (max 12)
        for (int pos = 0; pos + RATE_LEN <= rateData.length && rateCnt < 12; pos += RATE_LEN) {
            String rec = new String(rateData, pos, RATE_LEN, StandardCharsets.ISO_8859_1);
            reType[rateCnt] = rec.substring(0, 2);
            reMin[rateCnt] = Long.parseLong(rec.substring(2, 11));
            reRate[rateCnt] = new BigDecimal(rec.substring(11, 12) + "." + rec.substring(12, 16));
            rateCnt++;
        }

        int[] runDayInfo = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayInfo[0];
        wsYearDays = (runDayInfo[1] == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                returnCode = 16;
                writeOutputs(dir);
                return returnCode;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!"\0\0\0\0".equals(wsPrevBranch)) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }
            wsAccum = BigDecimal.ZERO;
            wsWdCnt = 0;
            wsInt = 0;
            wsTax = 0;
            wsFee = 0;
            wsExcFee = 0;
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                orphanTxn();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
            }
            if (prmMm == 1) {
                acYtdInt = 0;
            }
            if (acStatus != 'C') {
                calcInterest();
                calcFees();
            }
            writeAccount();
            readAcct();
        }

        while (!txnEof) {
            orphanTxn();
        }

        writeBranchTotal();
        writeTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);

        writeOutputs(dir);
        return returnCode;
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private void readAcct() {
        if (acctPos + ACCT_LEN > acctData.length) {
            acctEof = true;
            return;
        }
        currAcct = Arrays.copyOfRange(acctData, acctPos, acctPos + ACCT_LEN);
        acctPos += ACCT_LEN;
        String s = new String(currAcct, StandardCharsets.ISO_8859_1);
        acNo = Long.parseLong(s.substring(0, 8));
        acType = s.substring(8, 10);
        acBranch = s.substring(10, 14);
        acOpenYy = Integer.parseInt(s.substring(14, 16));
        acOpenMm = Integer.parseInt(s.substring(16, 18));
        acOpenDd = Integer.parseInt(s.substring(18, 20));
        acBal = parseSignedZoned(s.substring(20, 31));
        acLastInt = parseSignedZoned(s.substring(31, 40));
        acStatus = s.charAt(40);
        acYtdInt = parseSignedZoned(s.substring(41, 48));
        acName = s.substring(48, 68);
    }

    private void readTxn() {
        if (txnPos + TXN_LEN > txnData.length) {
            txnEof = true;
            return;
        }
        currTxn = Arrays.copyOfRange(txnData, txnPos, txnPos + TXN_LEN);
        txnPos += TXN_LEN;
        String s = new String(currTxn, StandardCharsets.ISO_8859_1);
        txNo = Long.parseLong(s.substring(0, 8));
        txDate = Integer.parseInt(s.substring(8, 16));
        txCode = s.charAt(16);
        txAmtRaw = s.substring(17, 26);
        if (isAllDigits(txAmtRaw)) {
            txAmt = Long.parseLong(txAmtRaw);
        } else {
            txAmt = 0;
        }
    }

    private void orphanTxn() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
        wsRejCode = "  ";
        if (!isAllDigits(txAmtRaw)) {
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
        int ty = txDate / 10000;
        int tm = (txDate / 100) % 100;
        int td = txDate % 100;
        int wsTxnDay = dayNumber(ty, tm, td)[0];
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(BigDecimal.valueOf(acBal).movePointLeft(2).multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D': {
                long newBal = acBal + txAmt;
                if (newBal > MAX_BAL_CENTS || newBal < -MAX_BAL_CENTS) {
                    wsRejCode = "E6";
                } else {
                    acBal = newBal;
                }
                break;
            }
            case 'W':
                acBal -= txAmt;
                wsWdCnt = (wsWdCnt + 1) % 10;
                break;
            case 'R':
                acBal += txAmt;
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                break;
            case 'F':
                acBal -= txAmt;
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
        wsAccum = wsAccum.add(BigDecimal.valueOf(acBal).movePointLeft(2).multiply(BigDecimal.valueOf(wsDays)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.signum() < 0) {
            BigDecimal raw = wsAccum.multiply(BD_NEG_RATE)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = raw.movePointRight(2).longValueExact();
        } else {
            int monthDays = wsRunDay - wsStartDay + 1;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP).longValueExact();
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }
            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
            int wsAge = wsRunDay - openDay;
            if (acType.equals("SV") && wsAge > 1095) {
                wsRate = wsRate.add(BD_LOYALTY).setScale(4, RoundingMode.DOWN);
            }
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            BigDecimal rawInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsInt = rawInt.movePointRight(2).longValueExact();
            BigDecimal rawTax = rawInt.multiply(BD_TAX_RATE).setScale(1, RoundingMode.DOWN);
            wsTax = rawTax.movePointRight(1).longValueExact();
            if (wsTax < 10) {
                wsTax = 0;
            }
        }
        // 4000-POST
        acBal = acBal + wsInt - (wsTax * 10L);
        acLastInt = wsInt;
        long newYtd = acYtdInt + wsInt;
        if (newYtd > MAX_YTD_CENTS || newYtd < -MAX_YTD_CENTS) {
            wsFlag = '*';
        } else {
            acYtdInt = newYtd;
        }
    }

    private void calcFees() {
        if (acType.equals("CK") && prmFeeSw == 'Y' && acBal < 1000_00L) {
            wsFee = 750L;
            if (acBal < wsFee) {
                wsFee = acBal;
            }
            acBal -= wsFee;
        }
        if (acType.equals("SV") && wsWdCnt > 6) {
            wsExcFee = (wsWdCnt - 6) * 250L;
            acBal -= wsExcFee;
        }
    }

    private void writeAccount() {
        // Update numeric fields in currAcct
        byte[] balBytes = formatSignedZoned(acBal, 11).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(balBytes, 0, currAcct, 20, 11);
        byte[] lastIntBytes = formatSignedZoned(acLastInt, 9).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(lastIntBytes, 0, currAcct, 31, 9);
        byte[] ytdBytes = formatSignedZoned(acYtdInt, 7).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(ytdBytes, 0, currAcct, 41, 7);
        acctOut.writeBytes(currAcct);

        long totalFee = wsFee + wsExcFee;

        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(padZero(acNo, 8));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
        sb.append(' ');
        sb.append(formatBal(acBal));
        sb.append(' ');
        sb.append(formatIntCr(wsInt));
        sb.append(' ');
        sb.append(formatTax(wsTax));
        sb.append(' ');
        sb.append(formatFee(totalFee));
        sb.append(' ');
        sb.append(wsRate.toPlainString());
        sb.append(' ');
        sb.append(wsFlag);
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));

        brCnt++;
        gtCnt++;
        brBal += acBal;
        gtBal += acBal;
        brInt += wsInt;
        gtInt += wsInt;
    }

    private void writeReject() {
        wsRejSeq++;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        byte[] seqBytes = padZero(wsRejSeq, 4).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seqBytes, 0, rec, 0, 4);
        byte[] codeBytes = wsRejCode.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(codeBytes, 0, rec, 4, 2);
        System.arraycopy(currTxn, 0, rec, 6, TXN_LEN);
        rejOut.writeBytes(rec);
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotal(String text, String branch, int cnt, long bal, long intr) {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch == null ? "" : branch, 4));
        sb.append(' ');
        sb.append(formatCnt(cnt));
        sb.append(' ');
        sb.append(formatTotalBal(bal));
        sb.append(' ');
        sb.append(formatTotalInt(intr));
        while (sb.length() < RPT_LEN) {
            sb.append(' ');
        }
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[] { dayno, rem };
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

    private static long parseSignedZoned(String s) {
        int len = s.length();
        long val = Long.parseLong(s.substring(0, len - 1));
        char last = s.charAt(len - 1);
        int digit;
        boolean neg = false;
        if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else if (last == '{') {
            digit = 0;
        } else if (last >= 'A' && last <= 'I') {
            digit = last - 'A' + 1;
        } else if (last == '}') {
            digit = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            digit = last - 'J' + 1;
            neg = true;
        } else {
            throw new IllegalArgumentException("Invalid EBCDIC sign char: " + last);
        }
        long res = val * 10 + digit;
        return neg ? -res : res;
    }

    private static String formatSignedZoned(long value, int width) {
        boolean neg = value < 0;
        long abs = Math.abs(value);
        String digits = padZero(abs, width);
        int lastDigit = digits.charAt(width - 1) - '0';
        char signChar;
        if (!neg) {
            signChar = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        } else {
            signChar = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        }
        return digits.substring(0, width - 1) + signChar;
    }

    private static String padZero(long v, int width) {
        String s = Long.toString(v);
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

    private static String formatWithCommas(long integerPart) {
        String raw = Long.toString(integerPart);
        StringBuilder sb = new StringBuilder();
        int len = raw.length();
        for (int i = 0; i < len; i++) {
            if (i > 0 && (len - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(raw.charAt(i));
        }
        return sb.toString();
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String num = formatWithCommas(abs / 100) + "." + padZero(abs % 100, 2);
        String padded = " ".repeat(Math.max(0, 12 - num.length())) + num;
        if (padded.length() > 12) {
            padded = padded.substring(padded.length() - 12);
        }
        return padded + (neg ? '-' : ' ');
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatIntCr(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String num = formatWithCommas(abs / 100) + "." + padZero(abs % 100, 2);
        String padded = " ".repeat(Math.max(0, 9 - num.length())) + num;
        if (padded.length() > 9) {
            padded = padded.substring(padded.length() - 9);
        }
        return padded + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(long tenths) {
        if (tenths == 0) {
            return "       ";
        }
        String num = formatWithCommas(tenths / 10) + "." + (tenths % 10);
        String padded = " ".repeat(Math.max(0, 7 - num.length())) + num;
        if (padded.length() > 7) {
            padded = padded.substring(padded.length() - 7);
        }
        return padded;
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(long cents) {
        if (cents == 0) {
            return "      ";
        }
        String num = (cents / 100) + "." + padZero(cents % 100, 2);
        String padded = " ".repeat(Math.max(0, 6 - num.length())) + num;
        if (padded.length() > 6) {
            padded = padded.substring(padded.length() - 6);
        }
        return padded;
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        String num = formatWithCommas(cnt);
        String padded = " ".repeat(Math.max(0, 6 - num.length())) + num;
        if (padded.length() > 6) {
            padded = padded.substring(padded.length() - 6);
        }
        return padded;
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String num = "$" + formatWithCommas(abs / 100) + "." + padZero(abs % 100, 2);
        String padded = " ".repeat(Math.max(0, 17 - num.length())) + num;
        if (padded.length() > 17) {
            padded = padded.substring(padded.length() - 17);
        }
        return padded + (neg ? '-' : ' ');
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(long cents) {
        boolean neg = cents < 0;
        long abs = Math.abs(cents);
        String num = (neg ? "-" : "") + formatWithCommas(abs / 100) + "." + padZero(abs % 100, 2);
        String padded = " ".repeat(Math.max(0, 16 - num.length())) + num;
        if (padded.length() > 16) {
            padded = padded.substring(padded.length() - 16);
        }
        return padded;
    }
}
