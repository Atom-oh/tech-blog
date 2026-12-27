import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class Intpost {
    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal FEE_CK = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXCESS = new BigDecimal("2.50");
    private static final BigDecimal MIN_CK_BAL = new BigDecimal("1000");
    private static final BigDecimal MAX_AC_BAL = new BigDecimal("1000000000"); // 10^9
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("100000");    // 10^5

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final char[] EBCDIC_POS = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] EBCDIC_NEG = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    // Rate table
    private static final int MAX_RATES = 12;
    private int rateCnt = 0;
    private final String[] reType = new String[MAX_RATES];
    private final long[] reMin = new long[MAX_RATES];
    private final BigDecimal[] reRate = new BigDecimal[MAX_RATES];

    // Working storage
    private int prmRunDate;
    private int prmYYYY, prmMM, prmDD;
    private String prmFeeSw;

    private int wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;

    private int wsWdCnt = 0;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = new BigDecimal("0.00");
    private BigDecimal wsInt = new BigDecimal("0.00");
    private BigDecimal wsTax = new BigDecimal("0.0");
    private BigDecimal wsFee = new BigDecimal("0.00");
    private BigDecimal wsExcFee = new BigDecimal("0.00");
    private int wsRejSeq = 0;
    private String wsFlag = " ";

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = new BigDecimal("0.00");
    private BigDecimal brInt = new BigDecimal("0.00");
    private int gtCnt = 0;
    private BigDecimal gtBal = new BigDecimal("0.00");
    private BigDecimal gtInt = new BigDecimal("0.00");

    // Current account fields
    private byte[] acctRec;
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYY, acOpenMM, acOpenDD;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private String acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // Current txn fields
    private byte[] txnRec;
    private int txNo;
    private int txDate;
    private String txCode;
    private BigDecimal txAmt;
    private boolean txAmtNumeric;

    // Output buffers
    private final List<byte[]> acctOut = new ArrayList<>();
    private final List<byte[]> rejOut = new ArrayList<>();
    private final List<byte[]> rptOut = new ArrayList<>();

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        Intpost app = new Intpost();
        int rc = app.run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        byte[] parmBytes = Files.readAllBytes(dir.resolve("PARMIN"));
        if (parmBytes.length < 20) {
            writeOutputs(dir);
            return 12;
        }
        String parmStr = new String(parmBytes, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYYYY = Integer.parseInt(parmStr.substring(0, 4));
        prmMM = Integer.parseInt(parmStr.substring(4, 6));
        prmDD = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.substring(8, 9);

        // Load rates
        byte[] rateBytes = Files.readAllBytes(dir.resolve("RATEIN"));
        for (int off = 0; off + 20 <= rateBytes.length; off += 20) {
            if (rateCnt < MAX_RATES) {
                String rs = new String(rateBytes, off, 20, StandardCharsets.ISO_8859_1);
                reType[rateCnt] = rs.substring(0, 2);
                reMin[rateCnt] = Long.parseLong(rs.substring(2, 11));
                reRate[rateCnt] = parseUnsigned(rs.substring(11, 16), 4);
                rateCnt++;
            }
        }

        // Date initialization
        int[] dayInfo = dayNumber(prmYYYY, prmMM, prmDD);
        wsRunDay = dayInfo[0];
        wsYearDays = (dayInfo[1] == 0) ? 366 : 365;
        wsStartDate = prmYYYY * 10000 + prmMM * 100 + 1;
        wsStartDay = dayNumber(prmYYYY, prmMM, 1)[0];

        // Read all accounts and txns
        byte[] acctBytes = Files.readAllBytes(dir.resolve("ACCTIN"));
        int acctPos = 0;
        boolean acctEof = (acctPos + 80 > acctBytes.length);
        if (!acctEof) {
            loadAcct(acctBytes, acctPos);
            acctPos += 80;
        }

        byte[] txnBytes = Files.readAllBytes(dir.resolve("TXNIN"));
        int txnPos = 0;
        boolean txnEof = (txnPos + 40 > txnBytes.length);
        if (!txnEof) {
            loadTxn(txnBytes, txnPos);
            txnPos += 40;
        }

        while (!acctEof) {
            if (acNo <= wsPrevNo) {
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\0\0\0\0")) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }
            wsAccum = new BigDecimal("0.00");
            wsWdCnt = 0;
            wsInt = new BigDecimal("0.00");
            wsTax = new BigDecimal("0.0");
            wsFee = new BigDecimal("0.00");
            wsExcFee = new BigDecimal("0.00");
            wsFlag = " ";
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                reject("E1");
                txnEof = (txnPos + 40 > txnBytes.length);
                if (!txnEof) {
                    loadTxn(txnBytes, txnPos);
                    txnPos += 40;
                }
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
                txnEof = (txnPos + 40 > txnBytes.length);
                if (!txnEof) {
                    loadTxn(txnBytes, txnPos);
                    txnPos += 40;
                }
            }

            if (prmMM == 1) {
                acYtdInt = new BigDecimal("0.00");
            }
            if (!"C".equals(acStatus)) {
                calcInterest();
                calcFees();
            }

            writeAcct();
            writeDetail();
            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            acctEof = (acctPos + 80 > acctBytes.length);
            if (!acctEof) {
                loadAcct(acctBytes, acctPos);
                acctPos += 80;
            }
        }

        while (!txnEof) {
            reject("E1");
            txnEof = (txnPos + 40 > txnBytes.length);
            if (!txnEof) {
                loadTxn(txnBytes, txnPos);
                txnPos += 40;
            }
        }

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return 0;
    }

    private void loadAcct(byte[] buf, int off) {
        acctRec = Arrays.copyOfRange(buf, off, off + 80);
        String s = new String(acctRec, StandardCharsets.ISO_8859_1);
        acNo = Integer.parseInt(s.substring(0, 8));
        acType = s.substring(8, 10);
        acBranch = s.substring(10, 14);
        acOpenYY = Integer.parseInt(s.substring(14, 16));
        acOpenMM = Integer.parseInt(s.substring(16, 18));
        acOpenDD = Integer.parseInt(s.substring(18, 20));
        acBal = parseSigned(s.substring(20, 31), 2);
        acLastInt = parseSigned(s.substring(31, 40), 2);
        acStatus = s.substring(40, 41);
        acYtdInt = parseSigned(s.substring(41, 48), 2);
        acName = s.substring(48, 68);
    }

    private void loadTxn(byte[] buf, int off) {
        txnRec = Arrays.copyOfRange(buf, off, off + 40);
        String s = new String(txnRec, StandardCharsets.ISO_8859_1);
        txNo = Integer.parseInt(s.substring(0, 8));
        txDate = Integer.parseInt(s.substring(8, 16));
        txCode = s.substring(16, 17);
        String amtStr = s.substring(17, 26);
        txAmtNumeric = isAllDigits(amtStr);
        if (txAmtNumeric) {
            txAmt = parseUnsigned(amtStr, 2);
        } else {
            txAmt = ZERO;
        }
    }

    private void processTxn() {
        String rejCode = "  ";
        if (!txAmtNumeric) {
            reject("E2");
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            reject("E4");
            return;
        }
        if ("C".equals(acStatus)) {
            reject("E5");
            return;
        }
        int ty = txDate / 10000;
        int tm = (txDate / 100) % 100;
        int td = txDate % 100;
        int txnDay = dayNumber(ty, tm, td)[0];
        int days = Math.abs(txnDay - wsLastDay) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        wsLastDay = txnDay;

        switch (txCode) {
            case "D" -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_AC_BAL) >= 0) {
                    rejCode = "E6";
                } else {
                    acBal = next;
                }
            }
            case "W" -> {
                acBal = acBal.subtract(txAmt);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case "R" -> {
                acBal = acBal.add(txAmt);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case "F" -> acBal = acBal.subtract(txAmt);
            default -> rejCode = "E3";
        }
        if (!"  ".equals(rejCode)) {
            reject(rejCode);
        }
    }

    private void calcInterest() {
        int days = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        if ("H".equals(acStatus)) {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            int monthDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
            BigDecimal avg = wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP);
            long avgLong = avg.longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && avgLong >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }
            int openYear = (acOpenYY < 50) ? (2000 + acOpenYY) : (1900 + acOpenYY);
            int openDay = dayNumber(openYear, acOpenMM, acOpenDD)[0];
            int age = wsRunDay - openDay;
            if ("SV".equals(acType) && age > 1095) {
                wsRate = wsRate.add(RATE_LOYALTY);
            }
            BigDecimal daily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(daily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN).abs();
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = new BigDecimal("0.0");
            }
        }
        acBal = acBal.add(wsInt).subtract(wsTax);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD_INT) >= 0) {
            wsFlag = "*";
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void calcFees() {
        if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(MIN_CK_BAL) < 0) {
            wsFee = FEE_CK;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
            }
            acBal = acBal.subtract(wsFee);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = FEE_EXCESS.multiply(BigDecimal.valueOf(wsWdCnt - 6)).setScale(2, RoundingMode.DOWN);
            acBal = acBal.subtract(wsExcFee);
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

    private void reject(String code) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        String seqStr = String.format("%04d", wsRejSeq);
        System.arraycopy(seqStr.getBytes(StandardCharsets.ISO_8859_1), 0, rec, 0, 4);
        System.arraycopy(code.getBytes(StandardCharsets.ISO_8859_1), 0, rec, 4, 2);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.add(rec);
    }

    private void writeAcct() {
        byte[] rec = Arrays.copyOf(acctRec, 80);
        writeBytes(rec, 20, formatSigned(acBal, 11, 2));
        writeBytes(rec, 31, formatSigned(acLastInt, 9, 2));
        writeBytes(rec, 41, formatSigned(acYtdInt, 7, 2));
        acctOut.add(rec);
    }

    private void writeDetail() {
        wsFee = wsFee.add(wsExcFee);
        StringBuilder sb = new StringBuilder(91);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(acName, 0, 12);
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
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.add(sb.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = new BigDecimal("0.00");
        brInt = new BigDecimal("0.00");
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%-8s", text));
        sb.append(' ');
        sb.append(String.format("%-4s", branch));
        sb.append(' ');
        sb.append(formatCnt(cnt));
        sb.append(' ');
        sb.append(formatTotBal(bal));
        sb.append(' ');
        sb.append(formatTotInt(intr));
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOut.add(sb.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private String formatBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        long cents = v.abs().movePointRight(2).setScale(0, RoundingMode.DOWN).longValue();
        long whole = cents / 100;
        long frac = cents % 100;
        String num = String.format("%,9d.%02d", whole, frac);
        if (num.length() > 12) {
            num = num.substring(num.length() - 12);
        }
        return num + (neg ? "-" : " ");
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private String formatInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        long cents = v.abs().movePointRight(2).setScale(0, RoundingMode.DOWN).longValue();
        long whole = cents / 100;
        long frac = cents % 100;
        String num = String.format("%,6d.%02d", whole, frac);
        if (num.length() > 9) {
            num = num.substring(num.length() - 9);
        }
        return num + (neg ? "CR" : "  ");
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private String formatTax(BigDecimal v) {
        long tenths = v.abs().movePointRight(1).setScale(0, RoundingMode.DOWN).longValue();
        if (tenths == 0) {
            return "       ";
        }
        long whole = tenths / 10;
        long frac = tenths % 10;
        String num = String.format("%,5d.%d", whole, frac);
        if (num.length() > 7) {
            num = num.substring(num.length() - 7);
        }
        return num;
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private String formatFee(BigDecimal v) {
        long cents = v.abs().movePointRight(2).setScale(0, RoundingMode.DOWN).longValue();
        if (cents == 0) {
            return "      ";
        }
        long whole = cents / 100;
        long frac = cents % 100;
        String num = String.format("%3d.%02d", whole, frac);
        if (num.length() > 6) {
            num = num.substring(num.length() - 6);
        }
        return num;
    }

    // PIC 9.9(4) (6 chars)
    private String formatRate(BigDecimal v) {
        long scaled = v.abs().movePointRight(4).setScale(0, RoundingMode.DOWN).longValue() % 100000;
        return String.format("%d.%04d", scaled / 10000, scaled % 10000);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private String formatCnt(int cnt) {
        String s = String.format("%,6d", cnt);
        if (s.length() > 6) {
            s = s.substring(s.length() - 6);
        }
        return s;
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private String formatTotBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        long cents = v.abs().movePointRight(2).setScale(0, RoundingMode.DOWN).longValue();
        long whole = cents / 100;
        long frac = cents % 100;
        String num = "$" + String.format("%,d.%02d", whole, frac);
        StringBuilder sb = new StringBuilder();
        for (int i = num.length(); i < 17; i++) {
            sb.append(' ');
        }
        sb.append(num);
        if (sb.length() > 17) {
            sb.delete(0, sb.length() - 17);
        }
        sb.append(neg ? '-' : ' ');
        return sb.toString();
    }

    // PIC -,---,---,--9.99 (16 chars)
    private String formatTotInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        long cents = v.abs().movePointRight(2).setScale(0, RoundingMode.DOWN).longValue();
        long whole = cents / 100;
        long frac = cents % 100;
        String num = (neg ? "-" : "") + String.format("%,d.%02d", whole, frac);
        StringBuilder sb = new StringBuilder();
        for (int i = num.length(); i < 16; i++) {
            sb.append(' ');
        }
        sb.append(num);
        if (sb.length() > 16) {
            sb.delete(0, sb.length() - 16);
        }
        return sb.toString();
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

    private static BigDecimal parseUnsigned(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseSigned(String s, int scale) {
        int len = s.length();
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
        String digits = s.substring(0, len - 1) + digit;
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatSigned(BigDecimal v, int totalDigits, int scale) {
        boolean neg = v.signum() < 0;
        long scaled = v.abs().movePointRight(scale).setScale(0, RoundingMode.DOWN).longValue();
        long mod = 1;
        for (int i = 0; i < totalDigits; i++) {
            mod *= 10;
        }
        scaled %= mod;
        String raw = String.format("%0" + totalDigits + "d", scaled);
        int lastDigit = raw.charAt(totalDigits - 1) - '0';
        char signChar = neg ? EBCDIC_NEG[lastDigit] : EBCDIC_POS[lastDigit];
        return raw.substring(0, totalDigits - 1) + signChar;
    }

    private static void writeBytes(byte[] dest, int off, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(b, 0, dest, off, b.length);
    }

    private void writeOutputs(Path dir) throws IOException {
        writeRecords(dir.resolve("ACCTOUT"), acctOut);
        writeRecords(dir.resolve("REJOUT"), rejOut);
        writeRecords(dir.resolve("RPTOUT"), rptOut);
    }

    private static void writeRecords(Path path, List<byte[]> records) throws IOException {
        int total = 0;
        for (byte[] r : records) {
            total += r.length;
        }
        byte[] all = new byte[total];
        int pos = 0;
        for (byte[] r : records) {
            System.arraycopy(r, 0, all, pos, r.length);
            pos += r.length;
        }
        Files.write(path, all);
    }
}
