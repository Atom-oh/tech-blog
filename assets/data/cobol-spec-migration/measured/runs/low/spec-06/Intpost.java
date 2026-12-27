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
    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
    private static final BigDecimal ZERO_1 = BigDecimal.ZERO.setScale(1, RoundingMode.UNNECESSARY);
    private static final BigDecimal ZERO_4 = BigDecimal.ZERO.setScale(4, RoundingMode.UNNECESSARY);
    private static final BigDecimal MAX_BAL = new BigDecimal("1000000000.00");
    private static final BigDecimal MAX_YTD = new BigDecimal("100000.00");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal CK_FEE_THRESHOLD = new BigDecimal("1000.00");
    private static final BigDecimal CK_FEE_AMOUNT = new BigDecimal("7.50");
    private static final BigDecimal EXC_WD_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ONE = BigDecimal.ONE;

    // Rate table (max 12)
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Parameters
    private String prmRunDate;
    private int prmYYYY;
    private int prmMM;
    private int prmDD;
    private char prmFeeSw;

    // Date / work areas
    private int wsRunDay;
    private int wsYearDays;
    private String wsStartDate;
    private int wsStartDay;
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";

    private int wsLastDay;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4; // Intentionally NOT reset per account
    private BigDecimal wsAccum;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private int wsRejSeq = 0;
    private char wsFlag;

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Current account fields
    private byte[] acctBytes;
    private long acNo;
    private String acType;
    private String acBranch;
    private int acOpenYY;
    private int acOpenMM;
    private int acOpenDD;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;
    private String acFiller;

    // Current transaction fields
    private byte[] txnBytes;
    private long txNo;
    private String txDate;
    private char txCode;
    private String txAmtRaw;
    private BigDecimal txAmt;

    // File streams (in-memory fixed-length records)
    private byte[] acctAll;
    private int acctPos = 0;
    private boolean acctEof = false;

    private byte[] txnAll;
    private int txnPos = 0;
    private boolean txnEof = false;

    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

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
        byte[] parmAll = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateAll = Files.readAllBytes(dir.resolve("RATEIN"));
        acctAll = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnAll = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmAll.length < 20) {
            writeOutputs(dir);
            return 12;
        }

        // Parse PARMIN (20 bytes)
        String parmStr = new String(parmAll, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = parmStr.substring(0, 8);
        prmYYYY = Integer.parseInt(parmStr.substring(0, 4));
        prmMM = Integer.parseInt(parmStr.substring(4, 6));
        prmDD = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.charAt(8);

        // Load RATEIN (20 bytes each, up to 12)
        for (int pos = 0; pos + 20 <= rateAll.length && rateCnt < 12; pos += 20) {
            String rec = new String(rateAll, pos, 20, StandardCharsets.ISO_8859_1);
            reType[rateCnt] = rec.substring(0, 2);
            reMin[rateCnt] = Long.parseLong(rec.substring(2, 11));
            reRate[rateCnt] = parseUnsignedDecimal(rec.substring(11, 16), 4);
            rateCnt++;
        }

        // Date setup
        wsRunDay = dayNumber(prmYYYY, prmMM, prmDD);
        wsYearDays = (prmYYYY % 4 == 0) ? 366 : 365;
        wsStartDate = String.format("%04d%02d01", prmYYYY, prmMM);
        wsStartDay = dayNumber(prmYYYY, prmMM, 1);

        readAcct();
        readTxn();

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

            wsAccum = ZERO_2;
            wsWdCnt = 0;
            wsInt = ZERO_2;
            wsTax = ZERO_1;
            wsFee = ZERO_2;
            wsExcFee = ZERO_2;
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                reject("E1");
                readTxn();
            }

            while (!txnEof && txNo == acNo) {
                processTxn();
                readTxn();
            }

            if (prmMM == 1) {
                acYtdInt = ZERO_2;
            }

            if (acStatus != 'C') {
                computeInterest();
                computeFees();
            }

            writeAcct();
            wsFee = wsFee.add(wsExcFee).setScale(2, RoundingMode.DOWN);
            writeRptDetail();

            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            readAcct();
        }

        while (!txnEof) {
            reject("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return 0;
    }

    private void processTxn() {
        if (!isAllDigits(txAmtRaw)) {
            reject("E2");
            return;
        }
        if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
            reject("E4");
            return;
        }
        if (acStatus == 'C') {
            reject("E5");
            return;
        }

        int y = Integer.parseInt(txDate.substring(0, 4));
        int m = Integer.parseInt(txDate.substring(4, 6));
        int d = Integer.parseInt(txDate.substring(6, 8));
        int wsTxnDay = dayNumber(y, m, d);
        int days = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        wsLastDay = wsTxnDay;

        txAmt = parseUnsignedDecimal(txAmtRaw, 2);

        switch (txCode) {
            case 'D' -> {
                BigDecimal nextBal = acBal.add(txAmt);
                if (nextBal.abs().compareTo(MAX_BAL) >= 0) {
                    reject("E6");
                } else {
                    acBal = nextBal;
                }
            }
            case 'W' -> {
                acBal = acBal.subtract(txAmt);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = acBal.add(txAmt);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = acBal.subtract(txAmt);
            default -> reject("E3");
        }
    }

    private void computeInterest() {
        int days = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            postInterest();
            return;
        }

        int totalDays = wsRunDay - wsStartDay + 1;
        BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP);
        long avgLong = wsAvg.longValue();

        for (int i = 0; i < rateCnt; i++) {
            if (reType[i].equals(acType) && avgLong >= reMin[i]) {
                wsRate = reRate[i];
            }
        }

        // Loyalty rate for savings
        int openYYYY = (acOpenYY < 50) ? (2000 + acOpenYY) : (1900 + acOpenYY);
        int wsOpenDay = dayNumber(openYYYY, acOpenMM, acOpenDD);
        int wsAge = wsRunDay - wsOpenDay;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = wsRate.add(LOYALTY_BONUS).setScale(4, RoundingMode.DOWN);
        }

        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
        wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
        if (wsTax.compareTo(ONE) < 0) {
            wsTax = ZERO_1;
        }

        postInterest();
    }

    private void postInterest() {
        acBal = acBal.add(wsInt).subtract(wsTax);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) >= 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void computeFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(CK_FEE_THRESHOLD) < 0) {
            wsFee = CK_FEE_AMOUNT;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
            }
            acBal = acBal.subtract(wsFee);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_WD_FEE_UNIT)
                    .setScale(2, RoundingMode.DOWN);
            acBal = acBal.subtract(wsExcFee);
        }
    }

    private int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int dayNo = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            dayNo--;
        }
        return dayNo;
    }

    private void readAcct() {
        if (acctPos + 80 > acctAll.length) {
            acctEof = true;
            return;
        }
        acctBytes = Arrays.copyOfRange(acctAll, acctPos, acctPos + 80);
        acctPos += 80;
        String rec = new String(acctBytes, StandardCharsets.ISO_8859_1);
        acNo = Long.parseLong(rec.substring(0, 8));
        acType = rec.substring(8, 10);
        acBranch = rec.substring(10, 14);
        acOpenYY = Integer.parseInt(rec.substring(14, 16));
        acOpenMM = Integer.parseInt(rec.substring(16, 18));
        acOpenDD = Integer.parseInt(rec.substring(18, 20));
        acBal = parseOverpunchDecimal(rec.substring(20, 31), 2);
        acLastInt = parseOverpunchDecimal(rec.substring(31, 40), 2);
        acStatus = rec.charAt(40);
        acYtdInt = parseOverpunchDecimal(rec.substring(41, 48), 2);
        acName = rec.substring(48, 68);
        acFiller = rec.substring(68, 80);
    }

    private void readTxn() {
        if (txnPos + 40 > txnAll.length) {
            txnEof = true;
            return;
        }
        txnBytes = Arrays.copyOfRange(txnAll, txnPos, txnPos + 40);
        txnPos += 40;
        String rec = new String(txnBytes, StandardCharsets.ISO_8859_1);
        txNo = Long.parseLong(rec.substring(0, 8));
        txDate = rec.substring(8, 16);
        txCode = rec.charAt(16);
        txAmtRaw = rec.substring(17, 26);
    }

    private void reject(String code) {
        wsRejSeq++;
        StringBuilder sb = new StringBuilder(50);
        sb.append(String.format("%04d", wsRejSeq % 10000));
        sb.append(code);
        sb.append(new String(txnBytes, StandardCharsets.ISO_8859_1));
        sb.append("    ");
        rejOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeAcct() {
        StringBuilder sb = new StringBuilder(80);
        sb.append(String.format("%08d", acNo));
        sb.append(acType);
        sb.append(acBranch);
        sb.append(String.format("%02d%02d%02d", acOpenYY, acOpenMM, acOpenDD));
        sb.append(formatOverpunch(acBal, 11, 2));
        sb.append(formatOverpunch(acLastInt, 9, 2));
        sb.append(acStatus);
        sb.append(formatOverpunch(acYtdInt, 7, 2));
        sb.append(acName);
        sb.append(acFiller);
        acctOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeRptDetail() {
        StringBuilder sb = new StringBuilder(91);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(acName.substring(0, 12));
        sb.append(' ');
        sb.append(formatBalDetail(acBal));
        sb.append(' ');
        sb.append(formatIntDetail(wsInt));
        sb.append(' ');
        sb.append(formatTaxDetail(wsTax));
        sb.append(' ');
        sb.append(formatFeeDetail(wsFee));
        sb.append(' ');
        sb.append(wsRate.setScale(4, RoundingMode.DOWN).toPlainString());
        sb.append(' ');
        sb.append(wsFlag);
        sb.append("                   "); // 19 spaces -> total 90 bytes
        rptOut.writeBytes(sb.substring(0, 90).getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%-8s", text));
        sb.append(' ');
        sb.append(String.format("%-4s", branch));
        sb.append(' ');
        sb.append(formatMaskInt("ZZ,ZZ9", cnt));
        sb.append(' ');
        sb.append(formatTotalBal(bal));
        sb.append(' ');
        sb.append(formatTotalInt(intr));
        sb.append("                                  "); // 34 spaces
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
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

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseOverpunchDecimal(String s, int scale) {
        char last = s.charAt(s.length() - 1);
        int posIdx = POS_OVERPUNCH.indexOf(last);
        int negIdx = NEG_OVERPUNCH.indexOf(last);
        boolean neg = false;
        char digit;
        if (posIdx >= 0) {
            digit = (char) ('0' + posIdx);
        } else if (negIdx >= 0) {
            digit = (char) ('0' + negIdx);
            neg = true;
        } else {
            digit = last;
        }
        String numStr = s.substring(0, s.length() - 1) + digit;
        BigDecimal val = new BigDecimal(numStr).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatOverpunch(BigDecimal val, int totalDigits, int scale) {
        boolean neg = val.signum() < 0;
        String digits = val.abs().setScale(scale, RoundingMode.DOWN).unscaledValue().toString();
        if (digits.length() > totalDigits) {
            digits = digits.substring(digits.length() - totalDigits);
        }
        String padded = "0".repeat(totalDigits - digits.length()) + digits;
        int lastDigit = padded.charAt(totalDigits - 1) - '0';
        char over = (neg ? NEG_OVERPUNCH : POS_OVERPUNCH).charAt(lastDigit);
        return padded.substring(0, totalDigits - 1) + over;
    }

    private static String formatMaskInt(String mask, long value) {
        String digits = Long.toString(Math.abs(value));
        int digitSlots = 0;
        for (int i = 0; i < mask.length(); i++) {
            char c = mask.charAt(i);
            if (c == 'Z' || c == '9') digitSlots++;
        }
        if (digits.length() > digitSlots) {
            digits = digits.substring(digits.length() - digitSlots);
        }
        String padded = "0".repeat(digitSlots - digits.length()) + digits;
        char[] out = new char[mask.length()];
        int di = 0;
        boolean started = false;
        for (int i = 0; i < mask.length(); i++) {
            char m = mask.charAt(i);
            if (m == 'Z') {
                char d = padded.charAt(di++);
                if (d == '0' && !started) {
                    out[i] = ' ';
                } else {
                    started = true;
                    out[i] = d;
                }
            } else if (m == '9') {
                started = true;
                out[i] = padded.charAt(di++);
            } else if (m == ',') {
                out[i] = started ? ',' : ' ';
            } else {
                out[i] = m;
            }
        }
        return new String(out);
    }

    private static String formatBalDetail(BigDecimal val) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = val.signum() < 0;
        String num = formatMaskDecimal("Z,ZZZ,ZZ9.99", val.abs(), 2);
        return num + (neg ? '-' : ' ');
    }

    private static String formatIntDetail(BigDecimal val) {
        // ZZ,ZZ9.99CR (11 chars)
        boolean neg = val.signum() < 0;
        String num = formatMaskDecimal("ZZ,ZZ9.99", val.abs(), 2);
        return num + (neg ? "CR" : "  ");
    }

    private static String formatTaxDetail(BigDecimal val) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "       ";
        }
        return formatMaskDecimal("Z,ZZ9.9", val.abs(), 1);
    }

    private static String formatFeeDetail(BigDecimal val) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "      ";
        }
        return formatMaskDecimal("ZZ9.99", val.abs(), 2);
    }

    private static String formatTotalBal(BigDecimal val) {
        // $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = val.signum() < 0;
        String digits = val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        String mask = "$$,$$$,$$$,$$9.99";
        String num = formatFloating(mask, digits, '$');
        return num + (neg ? '-' : ' ');
    }

    private static String formatTotalInt(BigDecimal val) {
        // -,---,---,--9.99 (16 chars)
        boolean neg = val.signum() < 0;
        String digits = val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString();
        String mask = "-,---,---,--9.99";
        if (neg) {
            return formatFloating(mask, digits, '-');
        } else {
            return formatMaskDecimal("Z,ZZZ,ZZZ,ZZ9.99", val.abs(), 2);
        }
    }

    private static String formatMaskDecimal(String mask, BigDecimal absVal, int scale) {
        String digits = absVal.setScale(scale, RoundingMode.DOWN).unscaledValue().toString();
        int digitSlots = 0;
        for (int i = 0; i < mask.length(); i++) {
            char c = mask.charAt(i);
            if (c == 'Z' || c == '9') digitSlots++;
        }
        if (digits.length() > digitSlots) {
            digits = digits.substring(digits.length() - digitSlots);
        }
        String padded = "0".repeat(digitSlots - digits.length()) + digits;
        char[] out = new char[mask.length()];
        int di = 0;
        boolean started = false;
        for (int i = 0; i < mask.length(); i++) {
            char m = mask.charAt(i);
            if (m == 'Z') {
                char d = padded.charAt(di++);
                if (d == '0' && !started) {
                    out[i] = ' ';
                } else {
                    started = true;
                    out[i] = d;
                }
            } else if (m == '9') {
                started = true;
                out[i] = padded.charAt(di++);
            } else if (m == ',') {
                out[i] = started ? ',' : ' ';
            } else {
                out[i] = m;
            }
        }
        return new String(out);
    }

    private static String formatFloating(String mask, String digits, char floatChar) {
        int digitSlots = 0;
        for (int i = 0; i < mask.length(); i++) {
            char c = mask.charAt(i);
            if (c == floatChar || c == '9') digitSlots++;
        }
        if (digits.length() > digitSlots) {
            digits = digits.substring(digits.length() - digitSlots);
        }
        String padded = "0".repeat(digitSlots - digits.length()) + digits;
        char[] out = new char[mask.length()];
        int di = 0;
        boolean started = false;
        int lastSpaceIdx = -1;
        for (int i = 0; i < mask.length(); i++) {
            char m = mask.charAt(i);
            if (m == floatChar) {
                char d = padded.charAt(di++);
                if (d == '0' && !started) {
                    out[i] = ' ';
                    lastSpaceIdx = i;
                } else {
                    started = true;
                    out[i] = d;
                }
            } else if (m == '9') {
                started = true;
                out[i] = padded.charAt(di++);
            } else if (m == ',') {
                if (started) {
                    out[i] = ',';
                } else {
                    out[i] = ' ';
                    lastSpaceIdx = i;
                }
            } else {
                out[i] = m;
            }
        }
        if (lastSpaceIdx >= 0) {
            out[lastSpaceIdx] = floatChar;
        }
        return new String(out);
    }
}
