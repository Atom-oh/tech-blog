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
    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal RATE_NEG = new BigDecimal("0.18");
    private static final BigDecimal RATE_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal MIN_BAL_FOR_FEE = new BigDecimal("1000");
    private static final BigDecimal MAINT_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");

    private static class RateEntry {
        String type;
        long minBal;
        BigDecimal rate;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        try (
            InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
            InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
            InputStream acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
            InputStream txnIn = Files.newInputStream(dir.resolve("TXNIN"));
            OutputStream acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
            OutputStream rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
            OutputStream rptOut = Files.newOutputStream(dir.resolve("RPTOUT"))
        ) {
            byte[] parmRec = readRecord(parmIn, 20);
            if (parmRec == null) {
                return 12;
            }

            String prmRunDate = slice(parmRec, 0, 8);
            int prmYYYY = Integer.parseInt(prmRunDate.substring(0, 4));
            int prmMM = Integer.parseInt(prmRunDate.substring(4, 6));
            int prmDD = Integer.parseInt(prmRunDate.substring(6, 8));
            String prmFeeSw = slice(parmRec, 8, 1);

            int wsRunDay = dayNumber(prmYYYY, prmMM, prmDD);
            int wsYearDays = (prmYYYY % 4 == 0) ? 366 : 365;
            String wsStartDate = String.format("%04d%02d01", prmYYYY, prmMM);
            int wsStartDay = dayNumber(prmYYYY, prmMM, 1);

            RateEntry[] rateTable = new RateEntry[12];
            int rateCnt = 0;
            byte[] rateRec;
            while ((rateRec = readRecord(rateIn, 20)) != null) {
                if (rateCnt < 12) {
                    RateEntry e = new RateEntry();
                    e.type = slice(rateRec, 0, 2);
                    e.minBal = Long.parseLong(slice(rateRec, 2, 9));
                    e.rate = parseUnsignedDecimal(rateRec, 11, 5, 4);
                    rateTable[rateCnt++] = e;
                }
            }

            long wsPrevNo = 0;
            byte[] wsPrevBranch = new byte[4]; // LOW-VALUES (0x00 * 4)
            BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.UNNECESSARY);
            int rejSeq = 0;

            int brCnt = 0;
            BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
            BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
            int gtCnt = 0;
            BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
            BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);

            byte[] txnRec = readRecord(txnIn, 40);
            byte[] acctRec;
            while ((acctRec = readRecord(acctIn, 80)) != null) {
                long acNo = Long.parseLong(slice(acctRec, 0, 8));
                if (acNo <= wsPrevNo) {
                    System.out.println("ACCOUNT ORDER ERROR: " + acNo);
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!isLowValues(wsPrevBranch)) {
                        writeTotalRow(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = slice(acctRec, 8, 2);
                int acOpenYY = Integer.parseInt(slice(acctRec, 14, 2));
                int acOpenMM = Integer.parseInt(slice(acctRec, 16, 2));
                int acOpenDD = Integer.parseInt(slice(acctRec, 18, 2));
                BigDecimal acBal = parseSignedDecimal(acctRec, 20, 11, 2);
                BigDecimal acLastInt = parseSignedDecimal(acctRec, 31, 9, 2);
                String acStatus = slice(acctRec, 40, 1);
                BigDecimal acYtdInt = parseSignedDecimal(acctRec, 41, 7, 2);
                byte[] acName12 = Arrays.copyOfRange(acctRec, 48, 60);

                // Per-account working variables (wsRate is intentionally NOT reset)
                BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                int wsWdCnt = 0;
                BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.UNNECESSARY);
                BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions with TX-NO < AC-NO
                while (txnRec != null && Long.parseLong(slice(txnRec, 0, 8)) < acNo) {
                    rejSeq++;
                    writeReject(rejOut, rejSeq, "E1", txnRec);
                    txnRec = readRecord(txnIn, 40);
                }

                // Matching transactions with TX-NO == AC-NO
                while (txnRec != null && Long.parseLong(slice(txnRec, 0, 8)) == acNo) {
                    if (!isNumeric(txnRec, 17, 9)) {
                        rejSeq++;
                        writeReject(rejOut, rejSeq, "E2", txnRec);
                    } else {
                        String txDate = slice(txnRec, 8, 8);
                        if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
                            rejSeq++;
                            writeReject(rejOut, rejSeq, "E4", txnRec);
                        } else if ("C".equals(acStatus)) {
                            rejSeq++;
                            writeReject(rejOut, rejSeq, "E5", txnRec);
                        } else {
                            int txYYYY = Integer.parseInt(txDate.substring(0, 4));
                            int txMM = Integer.parseInt(txDate.substring(4, 6));
                            int txDD = Integer.parseInt(txDate.substring(6, 8));
                            int wsTxnDay = dayNumber(txYYYY, txMM, txDD);
                            int wsDays = wsTxnDay - wsLastDay;
                            wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)))
                                    .setScale(2, RoundingMode.DOWN);
                            wsLastDay = wsTxnDay;

                            String txCode = slice(txnRec, 16, 1);
                            BigDecimal txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);
                            switch (txCode) {
                                case "D": {
                                    BigDecimal next = acBal.add(txAmt);
                                    if (next.abs().compareTo(MAX_BAL) > 0) {
                                        rejSeq++;
                                        writeReject(rejOut, rejSeq, "E6", txnRec);
                                    } else {
                                        acBal = next;
                                    }
                                    break;
                                }
                                case "W":
                                    acBal = acBal.subtract(txAmt);
                                    wsWdCnt = (wsWdCnt + 1) % 10;
                                    break;
                                case "R":
                                    acBal = acBal.add(txAmt);
                                    wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                    break;
                                case "F":
                                    acBal = acBal.subtract(txAmt);
                                    break;
                                default:
                                    rejSeq++;
                                    writeReject(rejOut, rejSeq, "E3", txnRec);
                                    break;
                            }
                        }
                    }
                    txnRec = readRecord(txnIn, 40);
                }

                // REQ-14: January YTD reset
                if (prmMM == 1) {
                    acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.UNNECESSARY);
                }

                // REQ-15: Closed accounts skip interest & fees
                if (!"C".equals(acStatus)) {
                    // 4000-INTEREST
                    int wsDays = wsRunDay - wsLastDay + 1;
                    wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)))
                            .setScale(2, RoundingMode.DOWN);

                    if (!"H".equals(acStatus)) {
                        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                            wsInt = wsAccum.multiply(RATE_NEG)
                                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                        } else {
                            int periodDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP);
                            for (int i = 0; i < rateCnt; i++) {
                                RateEntry e = rateTable[i];
                                if (e.type.equals(acType) && wsAvg.compareTo(BigDecimal.valueOf(e.minBal)) >= 0) {
                                    wsRate = e.rate;
                                }
                            }
                            int openYYYY = (acOpenYY < 50) ? (2000 + acOpenYY) : (1900 + acOpenYY);
                            int wsOpenDay = dayNumber(openYYYY, acOpenMM, acOpenDD);
                            int wsAge = wsRunDay - wsOpenDay;
                            if ("SV".equals(acType) && wsAge > 1095) {
                                wsRate = wsRate.add(RATE_BONUS);
                            }
                            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.UNNECESSARY);
                            }
                        }

                        // 4000-POST
                        acBal = acBal.add(wsInt).subtract(wsTax).setScale(2, RoundingMode.DOWN);
                        acLastInt = wsInt;
                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = nextYtd;
                        }
                    }

                    // 5000-FEES
                    if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(MIN_BAL_FOR_FEE) < 0) {
                        wsFee = MAINT_FEE;
                    }
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
                    }
                    acBal = acBal.subtract(wsFee);

                    if ("SV".equals(acType) && wsWdCnt > 6) {
                        wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_UNIT)
                                .setScale(2, RoundingMode.DOWN);
                        acBal = acBal.subtract(wsExcFee);
                    }
                }

                // Write ACCTOUT (preserve original bytes except updated fields)
                writeSignedDecimal(acctRec, 20, 11, 2, acBal);
                writeSignedDecimal(acctRec, 31, 9, 2, acLastInt);
                writeSignedDecimal(acctRec, 41, 7, 2, acYtdInt);
                acctOut.write(acctRec);

                // Write RPTOUT detail row
                wsFee = wsFee.add(wsExcFee);
                writeDetailRow(rptOut, acNo, acName12, acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

                // Update branch & grand totals
                brCnt++;
                brBal = brBal.add(acBal);
                brInt = brInt.add(wsInt);
                gtCnt++;
                gtBal = gtBal.add(acBal);
                gtInt = gtInt.add(wsInt);
            }

            // Remaining orphan transactions
            while (txnRec != null) {
                rejSeq++;
                writeReject(rejOut, rejSeq, "E1", txnRec);
                txnRec = readRecord(txnIn, 40);
            }

            // Final BRANCH and TOTAL rows
            writeTotalRow(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotalRow(rptOut, "TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), gtCnt, gtBal, gtInt);
        }
        return 0;
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int dayNo = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            dayNo -= 1;
        }
        return dayNo;
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                return (off == 0) ? null : buf;
            }
            off += n;
        }
        return buf;
    }

    private static String slice(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isLowValues(byte[] b) {
        for (byte v : b) {
            if (v != 0) return false;
        }
        return true;
    }

    private static boolean isNumeric(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            byte c = buf[off + i];
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int off, int len, int scale) {
        long val = Long.parseLong(slice(buf, off, len));
        return BigDecimal.valueOf(val, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int off, int len, int scale) {
        String s = slice(buf, off, len);
        char last = s.charAt(len - 1);
        boolean neg = false;
        int lastDigit;
        if (last >= '0' && last <= '9') {
            lastDigit = last - '0';
        } else {
            lastDigit = -1;
            for (int i = 0; i < 10; i++) {
                if (last == POS_OVERPUNCH[i]) {
                    lastDigit = i;
                    neg = false;
                    break;
                }
                if (last == NEG_OVERPUNCH[i]) {
                    lastDigit = i;
                    neg = true;
                    break;
                }
            }
            if (lastDigit < 0) {
                throw new IllegalArgumentException("Invalid overpunch char: " + last);
            }
        }
        long prefix = (len > 1) ? Long.parseLong(s.substring(0, len - 1)) : 0;
        long mag = prefix * 10 + lastDigit;
        return BigDecimal.valueOf(neg ? -mag : mag, scale);
    }

    private static void writeSignedDecimal(byte[] buf, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.signum() < 0;
        long unscaled = val.abs().movePointRight(scale).setScale(0, RoundingMode.DOWN).longValue();
        String digits = String.format("%0" + len + "d", unscaled);
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static void writeReject(OutputStream out, int seq, String code, byte[] txnRec) throws IOException {
        String header = String.format("%04d%2s", seq, code);
        out.write(header.getBytes(StandardCharsets.ISO_8859_1));
        out.write(txnRec, 0, 40);
        out.write("    ".getBytes(StandardCharsets.ISO_8859_1));
    }

    private static void writeDetailRow(
            OutputStream out,
            long acNo,
            byte[] acName12,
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
        sb.append(new String(acName12, StandardCharsets.ISO_8859_1));
        sb.append(' ');
        sb.append(formatRdBal(acBal));
        sb.append(' ');
        sb.append(formatRdInt(wsInt));
        sb.append(' ');
        sb.append(formatRdTax(wsTax));
        sb.append(' ');
        sb.append(formatRdFee(wsFee));
        sb.append(' ');
        sb.append(formatRdRate(wsRate));
        sb.append(' ');
        sb.append(wsFlag);
        sb.append("                   "); // 19 spaces
        out.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static void writeTotalRow(
            OutputStream out,
            String label,
            byte[] branch,
            int cnt,
            BigDecimal bal,
            BigDecimal interest
    ) throws IOException {
        StringBuilder sb = new StringBuilder(90);
        sb.append(label);
        sb.append(' ');
        sb.append(new String(branch, StandardCharsets.ISO_8859_1));
        sb.append(' ');
        sb.append(formatRlCnt(cnt));
        sb.append(' ');
        sb.append(formatRlBal(bal));
        sb.append(' ');
        sb.append(formatRlInt(interest));
        sb.append("                                  "); // 34 spaces
        out.write(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatRdBal(BigDecimal v) {
        String s = String.format("%,12.2f", v.abs());
        return s + (v.signum() < 0 ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(BigDecimal v) {
        String s = String.format("%,9.2f", v.abs());
        return s + (v.signum() < 0 ? "CR" : "  ");
    }

    // Z,ZZ9.9 (7 chars, blank when 0)
    private static String formatRdTax(BigDecimal v) {
        if (v.signum() == 0) return "       ";
        return String.format("%,7.1f", v.abs());
    }

    // ZZ9.99 (6 chars, blank when 0)
    private static String formatRdFee(BigDecimal v) {
        if (v.signum() == 0) return "      ";
        return String.format("%6.2f", v.abs());
    }

    // 9.9(4) (6 chars)
    private static String formatRdRate(BigDecimal v) {
        return String.format("%6.4f", v);
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        return String.format("%,6d", cnt);
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(BigDecimal v) {
        String s = String.format("$%,.2f", v.abs());
        if (s.length() < 17) {
            s = " ".repeat(17 - s.length()) + s;
        }
        return s + (v.signum() < 0 ? "-" : " ");
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatRlInt(BigDecimal v) {
        String num = String.format("%,.2f", v.abs());
        String s = (v.signum() < 0 ? "-" : "") + num;
        if (s.length() < 16) {
            s = " ".repeat(16 - s.length()) + s;
        }
        return s;
    }
}
