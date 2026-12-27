import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final String LOW_BRANCH = "\0\0\0\0";
    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final BigDecimal BD_ZERO = BigDecimal.ZERO;
    private static final BigDecimal BD_ONE = BigDecimal.ONE;
    private static final BigDecimal BD_OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal BD_LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal BD_TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal BD_MIN_CK_BAL = new BigDecimal("1000.00");
    private static final BigDecimal BD_CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal BD_EXC_FEE_UNIT = new BigDecimal("2.50");
    private static final BigDecimal BD_BAL_LIMIT = new BigDecimal("1000000000.00");
    private static final BigDecimal BD_YTD_LIMIT = new BigDecimal("100000.00");

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = run(dir);
        System.exit(rc);
    }

    private static int run(Path dir) throws IOException {
        try (
            InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
            InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
            InputStream acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
            InputStream txnIn = Files.newInputStream(dir.resolve("TXNIN"));
            OutputStream acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
            OutputStream rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
            OutputStream rptOut = Files.newOutputStream(dir.resolve("RPTOUT"))
        ) {
            String parmRec = readRecord(parmIn, 20);
            if (parmRec == null) {
                return 12;
            }

            String prmRunDate = parmRec.substring(0, 8);
            int prmYYYY = Integer.parseInt(parmRec.substring(0, 4));
            int prmMM = Integer.parseInt(parmRec.substring(4, 6));
            int prmDD = Integer.parseInt(parmRec.substring(6, 8));
            String prmFeeSw = parmRec.substring(8, 9);

            int rateCnt = 0;
            String[] reType = new String[12];
            long[] reMin = new long[12];
            BigDecimal[] reRate = new BigDecimal[12];

            String rateRec;
            while ((rateRec = readRecord(rateIn, 20)) != null) {
                if (rateCnt < 12) {
                    reType[rateCnt] = rateRec.substring(0, 2);
                    reMin[rateCnt] = Long.parseLong(rateRec.substring(2, 11));
                    reRate[rateCnt] = parseUnsignedDecimal(rateRec.substring(11, 16), 4);
                    rateCnt++;
                }
            }

            int wsRunDay = dayNumber(prmYYYY, prmMM, prmDD);
            int wsYearDays = (prmYYYY % 4 == 0) ? 366 : 365;
            String wsStartDate = String.format("%04d%02d01", prmYYYY, prmMM);
            int wsStartDay = dayNumber(prmYYYY, prmMM, 1);

            long wsPrevNo = 0;
            String wsPrevBranch = LOW_BRANCH;
            BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.UNNECESSARY);
            int wsRejSeq = 0;

            int brCnt = 0;
            BigDecimal brBal = zeroScale(2);
            BigDecimal brInt = zeroScale(2);

            int gtCnt = 0;
            BigDecimal gtBal = zeroScale(2);
            BigDecimal gtInt = zeroScale(2);

            String acctRec = readRecord(acctIn, 80);
            String txnRec = readRecord(txnIn, 40);

            while (acctRec != null) {
                long acNo = Long.parseLong(acctRec.substring(0, 8));
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                String acType = acctRec.substring(8, 10);
                String acBranch = acctRec.substring(10, 14);
                int acOpenYY = Integer.parseInt(acctRec.substring(14, 16));
                int acOpenMM = Integer.parseInt(acctRec.substring(16, 18));
                int acOpenDD = Integer.parseInt(acctRec.substring(18, 20));
                BigDecimal acBal = decodeOverpunch(acctRec.substring(20, 31), 2);
                BigDecimal acLastInt = decodeOverpunch(acctRec.substring(31, 40), 2);
                String acStatus = acctRec.substring(40, 41);
                BigDecimal acYtdInt = decodeOverpunch(acctRec.substring(41, 48), 2);
                String acName = acctRec.substring(48, 68);
                String acFiller = acctRec.substring(68, 80);

                if (!acBranch.equals(wsPrevBranch)) {
                    if (!wsPrevBranch.equals(LOW_BRANCH)) {
                        writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = zeroScale(2);
                        brInt = zeroScale(2);
                    }
                    wsPrevBranch = acBranch;
                }

                BigDecimal wsAccum = zeroScale(2);
                int wsWdCnt = 0;
                BigDecimal wsInt = zeroScale(2);
                BigDecimal wsTax = zeroScale(1);
                BigDecimal wsFee = zeroScale(2);
                BigDecimal wsExcFee = zeroScale(2);
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions before this account
                while (txnRec != null && Long.parseLong(txnRec.substring(0, 8)) < acNo) {
                    wsRejSeq = writeReject(rejOut, wsRejSeq, "E1", txnRec);
                    txnRec = readRecord(txnIn, 40);
                }

                // Matching transactions
                while (txnRec != null && Long.parseLong(txnRec.substring(0, 8)) == acNo) {
                    String txDate = txnRec.substring(8, 16);
                    String txCode = txnRec.substring(16, 17);
                    String txAmtStr = txnRec.substring(17, 26);

                    if (!isAllAsciiDigits(txAmtStr)) {
                        wsRejSeq = writeReject(rejOut, wsRejSeq, "E2", txnRec);
                    } else if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
                        wsRejSeq = writeReject(rejOut, wsRejSeq, "E4", txnRec);
                    } else if (acStatus.equals("C")) {
                        wsRejSeq = writeReject(rejOut, wsRejSeq, "E5", txnRec);
                    } else {
                        int ty = Integer.parseInt(txDate.substring(0, 4));
                        int tm = Integer.parseInt(txDate.substring(4, 6));
                        int td = Integer.parseInt(txDate.substring(6, 8));
                        int wsTxnDay = dayNumber(ty, tm, td);
                        int wsDays = wsTxnDay - wsLastDay;
                        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)))
                                .setScale(2, RoundingMode.DOWN);
                        wsLastDay = wsTxnDay;

                        BigDecimal txAmt = parseUnsignedDecimal(txAmtStr, 2);
                        switch (txCode) {
                            case "D": {
                                BigDecimal nextBal = acBal.add(txAmt).setScale(2, RoundingMode.DOWN);
                                if (nextBal.abs().compareTo(BD_BAL_LIMIT) >= 0) {
                                    wsRejSeq = writeReject(rejOut, wsRejSeq, "E6", txnRec);
                                } else {
                                    acBal = nextBal;
                                }
                                break;
                            }
                            case "W":
                                acBal = acBal.subtract(txAmt).setScale(2, RoundingMode.DOWN);
                                wsWdCnt = (wsWdCnt + 1) % 10;
                                break;
                            case "R":
                                acBal = acBal.add(txAmt).setScale(2, RoundingMode.DOWN);
                                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                break;
                            case "F":
                                acBal = acBal.subtract(txAmt).setScale(2, RoundingMode.DOWN);
                                break;
                            default:
                                wsRejSeq = writeReject(rejOut, wsRejSeq, "E3", txnRec);
                                break;
                        }
                    }

                    txnRec = readRecord(txnIn, 40);
                }

                // January YTD reset
                if (prmMM == 1) {
                    acYtdInt = zeroScale(2);
                }

                if (!acStatus.equals("C")) {
                    // 4000-INTEREST
                    int wsDaysRem = wsRunDay - wsLastDay + 1;
                    wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDaysRem)))
                            .setScale(2, RoundingMode.DOWN);

                    if (!acStatus.equals("H")) {
                        if (wsAccum.compareTo(BD_ZERO) < 0) {
                            wsInt = wsAccum.multiply(BD_OVERDRAFT_RATE)
                                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                            wsTax = zeroScale(1);
                        } else {
                            int wsDaysTotal = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDaysTotal), 0, RoundingMode.HALF_UP);
                            long avgLong = wsAvg.longValue();

                            for (int i = 0; i < rateCnt; i++) {
                                if (reType[i].equals(acType) && avgLong >= reMin[i]) {
                                    wsRate = reRate[i];
                                }
                            }

                            int openYYYY = (acOpenYY < 50) ? (2000 + acOpenYY) : (1900 + acOpenYY);
                            int wsOpenDay = dayNumber(openYYYY, acOpenMM, acOpenDD);
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = wsRate.add(BD_LOYALTY_BONUS).setScale(4, RoundingMode.DOWN);
                            }

                            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                            wsTax = wsInt.multiply(BD_TAX_RATE).setScale(1, RoundingMode.DOWN);
                            if (wsTax.compareTo(BD_ONE) < 0) {
                                wsTax = zeroScale(1);
                            }
                        }

                        acBal = acBal.add(wsInt).subtract(wsTax).setScale(2, RoundingMode.DOWN);
                        acLastInt = wsInt;
                        BigDecimal nextYtd = acYtdInt.add(wsInt).setScale(2, RoundingMode.DOWN);
                        if (nextYtd.abs().compareTo(BD_YTD_LIMIT) >= 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = nextYtd;
                        }
                    }

                    // 5000-FEES
                    if (acType.equals("CK") && prmFeeSw.equals("Y") && acBal.compareTo(BD_MIN_CK_BAL) < 0) {
                        wsFee = BD_CK_FEE;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
                        }
                        acBal = acBal.subtract(wsFee).setScale(2, RoundingMode.DOWN);
                    }

                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = BD_EXC_FEE_UNIT.multiply(BigDecimal.valueOf(wsWdCnt - 6))
                                .setScale(2, RoundingMode.DOWN);
                        acBal = acBal.subtract(wsExcFee).setScale(2, RoundingMode.DOWN);
                    }
                }

                // Write ACCTOUT (80 bytes)
                String outAcct = String.format("%08d", acNo)
                        + acType
                        + acBranch
                        + String.format("%02d%02d%02d", acOpenYY, acOpenMM, acOpenDD)
                        + encodeOverpunch(acBal, 11, 2)
                        + encodeOverpunch(acLastInt, 9, 2)
                        + acStatus
                        + encodeOverpunch(acYtdInt, 7, 2)
                        + acName
                        + acFiller;
                writeRecord(acctOut, outAcct, 80);

                // Total fee for report
                BigDecimal totalFee = wsFee.add(wsExcFee).setScale(2, RoundingMode.DOWN);

                // Write RPT-DETAIL (90 bytes)
                writeDetail(rptOut, acNo, acName, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                // Accumulate totals
                brCnt++;
                brBal = brBal.add(acBal).setScale(2, RoundingMode.DOWN);
                brInt = brInt.add(wsInt).setScale(2, RoundingMode.DOWN);
                gtCnt++;
                gtBal = gtBal.add(acBal).setScale(2, RoundingMode.DOWN);
                gtInt = gtInt.add(wsInt).setScale(2, RoundingMode.DOWN);

                acctRec = readRecord(acctIn, 80);
            }

            // Remaining orphan transactions
            while (txnRec != null) {
                wsRejSeq = writeReject(rejOut, wsRejSeq, "E1", txnRec);
                txnRec = readRecord(txnIn, 40);
            }

            // Final branch and grand totals
            String finalBranch = wsPrevBranch.equals(LOW_BRANCH) ? "    " : wsPrevBranch;
            writeTotal(rptOut, "BRANCH  ", finalBranch, brCnt, brBal, brInt);
            writeTotal(rptOut, "TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        }

        return 0;
    }

    private static int dayNumber(int year, int month, int day) {
        int d = year * 365 + (year / 4) + CUM_DAY[month - 1] + day;
        if (year % 4 == 0 && month < 3) {
            d -= 1;
        }
        return d;
    }

    private static BigDecimal zeroScale(int scale) {
        return BigDecimal.ZERO.setScale(scale, RoundingMode.UNNECESSARY);
    }

    private static boolean isAllAsciiDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        long val = Long.parseLong(s);
        return BigDecimal.valueOf(val, scale);
    }

    private static BigDecimal decodeOverpunch(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        char digit;

        int posIdx = POS_OVERPUNCH.indexOf(last);
        if (posIdx >= 0) {
            digit = (char) ('0' + posIdx);
        } else {
            int negIdx = NEG_OVERPUNCH.indexOf(last);
            if (negIdx >= 0) {
                neg = true;
                digit = (char) ('0' + negIdx);
            } else {
                digit = last;
            }
        }

        String digits = s.substring(0, len - 1) + digit;
        long val = Long.parseLong(digits);
        if (neg) {
            val = -val;
        }
        return BigDecimal.valueOf(val, scale);
    }

    private static String encodeOverpunch(BigDecimal value, int totalDigits, int scale) {
        BigDecimal scaled = value.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        String unscaled = scaled.abs().unscaledValue().toString();
        StringBuilder sb = new StringBuilder(totalDigits);
        for (int i = unscaled.length(); i < totalDigits; i++) {
            sb.append('0');
        }
        sb.append(unscaled);
        int lastIdx = totalDigits - 1;
        int d = sb.charAt(lastIdx) - '0';
        char over = neg ? NEG_OVERPUNCH.charAt(d) : POS_OVERPUNCH.charAt(d);
        sb.setCharAt(lastIdx, over);
        return sb.toString();
    }

    private static int writeReject(OutputStream out, int seq, String code, String txnRec) throws IOException {
        int nextSeq = (seq + 1) % 10000;
        String rec = String.format("%04d", nextSeq) + code + txnRec + "    ";
        writeRecord(out, rec, 50);
        return nextSeq;
    }

    private static void writeDetail(
            OutputStream out,
            long acNo,
            String acName,
            BigDecimal acBal,
            BigDecimal wsInt,
            BigDecimal wsTax,
            BigDecimal wsFee,
            BigDecimal wsRate,
            char wsFlag
    ) throws IOException {
        StringBuilder sb = new StringBuilder(90);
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
        sb.append(formatRateDetail(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        while (sb.length() < 90) {
            sb.append(' ');
        }
        writeRecord(out, sb.toString(), 90);
    }

    private static void writeTotal(
            OutputStream out,
            String label,
            String branch,
            int cnt,
            BigDecimal bal,
            BigDecimal intAmt
    ) throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(label);
        sb.append(' ');
        sb.append(branch);
        sb.append(' ');
        sb.append(formatCntTotal(cnt));
        sb.append(' ');
        sb.append(formatBalTotal(bal));
        sb.append(' ');
        sb.append(formatIntTotal(intAmt));
        while (sb.length() < 90) {
            sb.append(' ');
        }
        writeRecord(out, sb.toString(), 90);
    }

    // Z,ZZZ,ZZ9.99- (length 13)
    private static String formatBalDetail(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = padLeft(val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString(), 9, '0');
        String intPart = digits.substring(0, 7);
        String fracPart = digits.substring(7, 9);
        String formatted = formatWithCommasZ(intPart, 6) + "." + fracPart + (neg ? "-" : " ");
        return formatted;
    }

    // ZZ,ZZ9.99CR (length 11)
    private static String formatIntDetail(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = padLeft(val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString(), 7, '0');
        String intPart = digits.substring(0, 5);
        String fracPart = digits.substring(5, 7);
        return formatWithCommasZ(intPart, 4) + "." + fracPart + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (length 7)
    private static String formatTaxDetail(BigDecimal val) {
        if (val.signum() == 0) {
            return "       ";
        }
        String digits = padLeft(val.abs().setScale(1, RoundingMode.DOWN).unscaledValue().toString(), 5, '0');
        String intPart = digits.substring(0, 4);
        String fracPart = digits.substring(4, 5);
        return formatWithCommasZ(intPart, 3) + "." + fracPart;
    }

    // ZZ9.99 BLANK WHEN ZERO (length 6)
    private static String formatFeeDetail(BigDecimal val) {
        if (val.signum() == 0) {
            return "      ";
        }
        String digits = padLeft(val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString(), 5, '0');
        String intPart = digits.substring(0, 3);
        String fracPart = digits.substring(3, 5);
        return suppressLeadingZeros(intPart, 2) + "." + fracPart;
    }

    // 9.9(4) (length 6)
    private static String formatRateDetail(BigDecimal val) {
        String digits = padLeft(val.abs().setScale(4, RoundingMode.DOWN).unscaledValue().toString(), 5, '0');
        return digits.charAt(0) + "." + digits.substring(1, 5);
    }

    // ZZ,ZZ9 (length 6)
    private static String formatCntTotal(int cnt) {
        String digits = padLeft(Integer.toString(Math.abs(cnt)), 5, '0');
        return formatWithCommasZ(digits, 4);
    }

    // $$,$$$,$$$,$$9.99- (length 18)
    private static String formatBalTotal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = padLeft(val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString(), 13, '0');
        String intPart = digits.substring(0, 11);
        String fracPart = digits.substring(11, 13);
        String zPart = formatFloating(intPart, 10, '$');
        return zPart + "." + fracPart + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (length 16)
    private static String formatIntTotal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String digits = padLeft(val.abs().setScale(2, RoundingMode.DOWN).unscaledValue().toString(), 12, '0');
        String intPart = digits.substring(0, 10);
        String fracPart = digits.substring(10, 12);
        String sPart;
        if (neg) {
            sPart = formatFloating(intPart, 9, '-');
        } else {
            sPart = formatWithCommasZ(intPart, 9);
        }
        return sPart + "." + fracPart;
    }

    private static String formatWithCommasZ(String digits, int maxSuppress) {
        StringBuilder sb = new StringBuilder();
        int len = digits.length();
        for (int i = 0; i < len; i++) {
            sb.append(digits.charAt(i));
            int remaining = len - 1 - i;
            if (remaining > 0 && remaining % 3 == 0) {
                sb.append(',');
            }
        }
        char[] arr = sb.toString().toCharArray();
        int suppressed = 0;
        for (int i = 0; i < arr.length && suppressed < maxSuppress; i++) {
            if (arr[i] == '0') {
                arr[i] = ' ';
                suppressed++;
            } else if (arr[i] == ',') {
                arr[i] = ' ';
            } else {
                break;
            }
        }
        return new String(arr);
    }

    private static String formatFloating(String digits, int maxSuppress, char symbol) {
        StringBuilder sb = new StringBuilder();
        int len = digits.length();
        for (int i = 0; i < len; i++) {
            sb.append(digits.charAt(i));
            int remaining = len - 1 - i;
            if (remaining > 0 && remaining % 3 == 0) {
                sb.append(',');
            }
        }
        String raw = sb.toString();
        char[] arr = raw.toCharArray();
        // Find first non-zero digit (or the last digit if all zero)
        int firstNonZero = arr.length - 1;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] >= '1' && arr[i] <= '9') {
                firstNonZero = i;
                break;
            }
        }
        // Replace leading zeros/commas before firstNonZero with spaces, put symbol right before firstNonZero
        for (int i = 0; i < firstNonZero; i++) {
            arr[i] = ' ';
        }
        if (firstNonZero > 0) {
            arr[firstNonZero - 1] = symbol;
        }
        return new String(arr);
    }

    private static String suppressLeadingZeros(String digits, int maxSuppress) {
        char[] arr = digits.toCharArray();
        for (int i = 0; i < maxSuppress; i++) {
            if (arr[i] == '0') {
                arr[i] = ' ';
            } else {
                break;
            }
        }
        return new String(arr);
    }

    private static String padLeft(String s, int width, char pad) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        StringBuilder sb = new StringBuilder(width);
        for (int i = s.length(); i < width; i++) {
            sb.append(pad);
        }
        sb.append(s);
        return sb.toString();
    }

    private static String readRecord(InputStream in, int length) throws IOException {
        byte[] buf = new byte[length];
        int read = 0;
        while (read < length) {
            int n = in.read(buf, read, length - read);
            if (n < 0) {
                if (read == 0) {
                    return null;
                }
                Arrays.fill(buf, read, length, (byte) ' ');
                break;
            }
            read += n;
        }
        return new String(buf, StandardCharsets.ISO_8859_1);
    }

    private static void writeRecord(OutputStream out, String rec, int length) throws IOException {
        byte[] bytes = rec.getBytes(StandardCharsets.ISO_8859_1);
        if (bytes.length == length) {
            out.write(bytes);
        } else if (bytes.length > length) {
            out.write(bytes, 0, length);
        } else {
            out.write(bytes);
            for (int i = bytes.length; i < length; i++) {
                out.write(' ');
            }
        }
    }
}
