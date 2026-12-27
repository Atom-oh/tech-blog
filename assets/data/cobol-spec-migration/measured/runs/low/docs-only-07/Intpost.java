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
    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };
    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};
    private static final byte[] LOW_VALUES = {0, 0, 0, 0};

    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_1 = BigDecimal.ONE;
    private static final BigDecimal BD_2_50 = new BigDecimal("2.50");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_1000 = new BigDecimal("1000");
    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");

    private static class RateEntry {
        String type;
        BigDecimal min;
        BigDecimal rate;
    }

    private static int rejSeq = 0;
    private static OutputStream acctOut;
    private static OutputStream rejOut;
    private static OutputStream rptOut;

    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.exit(1);
        }
        Path dir = Path.of(args[0]);

        try (InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
             InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
             InputStream acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream txnIn = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream ao = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream ro = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream rp = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            acctOut = ao;
            rejOut = ro;
            rptOut = rp;

            byte[] parmRec = readRecord(parmIn, 20);
            if (parmRec == null) {
                ao.flush();
                ro.flush();
                rp.flush();
                System.exit(12);
            }

            String prmRunDateStr = str(parmRec, 0, 8);
            int prmYYYY = Integer.parseInt(prmRunDateStr.substring(0, 4));
            int prmMM = Integer.parseInt(prmRunDateStr.substring(4, 6));
            int prmDD = Integer.parseInt(prmRunDateStr.substring(6, 8));
            int prmRunDate = prmYYYY * 10000 + prmMM * 100 + prmDD;
            char prmFeeSw = (char) (parmRec[8] & 0xFF);

            int wsRunDay = dayNumber(prmYYYY, prmMM, prmDD);
            int wsYearDays = (prmYYYY % 4 == 0) ? 366 : 365;
            BigDecimal bdYearDays = BigDecimal.valueOf(wsYearDays);
            int wsStartDate = prmYYYY * 10000 + prmMM * 100 + 1;
            int wsStartDay = dayNumber(prmYYYY, prmMM, 1);

            RateEntry[] rateTable = new RateEntry[12];
            int rateCnt = 0;
            byte[] rateRec;
            while ((rateRec = readRecord(rateIn, 20)) != null) {
                if (rateCnt < 12) {
                    RateEntry e = new RateEntry();
                    e.type = str(rateRec, 0, 2);
                    e.min = parseUnsigned(rateRec, 2, 9, 0);
                    e.rate = parseUnsigned(rateRec, 11, 5, 4);
                    rateTable[rateCnt++] = e;
                }
            }

            byte[] acctRec = readRecord(acctIn, 80);
            byte[] txnRec = readRecord(txnIn, 40);

            int wsPrevNo = 0;
            byte[] wsPrevBranch = LOW_VALUES.clone();
            BigDecimal wsRate = new BigDecimal("0.0000");

            int brCnt = 0;
            BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            int gtCnt = 0;
            BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

            while (acctRec != null) {
                int acNo = Integer.parseInt(str(acctRec, 0, 8));
                if (acNo <= wsPrevNo) {
                    ao.flush();
                    ro.flush();
                    rp.flush();
                    System.exit(16);
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES)) {
                        writeTotalRow("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = str(acctRec, 8, 2);
                int openYY = Integer.parseInt(str(acctRec, 14, 2));
                int openMM = Integer.parseInt(str(acctRec, 16, 2));
                int openDD = Integer.parseInt(str(acctRec, 18, 2));
                BigDecimal acBal = parseSigned(acctRec, 20, 11, 2);
                BigDecimal acLastInt = parseSigned(acctRec, 31, 9, 2);
                char acStatus = (char) (acctRec[40] & 0xFF);
                BigDecimal acYtdInt = parseSigned(acctRec, 41, 7, 2);
                byte[] acName12 = Arrays.copyOfRange(acctRec, 48, 60);

                BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                int wsWdCnt = 0;
                BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions
                while (txnRec != null) {
                    int txNo = Integer.parseInt(str(txnRec, 0, 8));
                    if (txNo < acNo) {
                        writeReject("E1", txnRec);
                        txnRec = readRecord(txnIn, 40);
                    } else {
                        break;
                    }
                }

                // Matching transactions
                while (txnRec != null) {
                    int txNo = Integer.parseInt(str(txnRec, 0, 8));
                    if (txNo != acNo) {
                        break;
                    }

                    if (!isNumeric(txnRec, 17, 9)) {
                        writeReject("E2", txnRec);
                    } else {
                        int txDate = Integer.parseInt(str(txnRec, 8, 8));
                        if (txDate < wsStartDate || txDate > prmRunDate) {
                            writeReject("E4", txnRec);
                        } else if (acStatus == 'C') {
                            writeReject("E5", txnRec);
                        } else {
                            int txYYYY = txDate / 10000;
                            int txMM = (txDate / 100) % 100;
                            int txDD = txDate % 100;
                            int wsTxnDay = dayNumber(txYYYY, txMM, txDD);
                            int wsDays = wsTxnDay - wsLastDay;
                            wsAccum = trunc(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2, true);
                            wsLastDay = wsTxnDay;

                            char txCode = (char) (txnRec[16] & 0xFF);
                            BigDecimal txAmt = parseUnsigned(txnRec, 17, 9, 2);

                            if (txCode == 'D') {
                                BigDecimal nextBal = acBal.add(txAmt);
                                if (nextBal.abs().compareTo(MAX_AC_BAL) > 0) {
                                    writeReject("E6", txnRec);
                                } else {
                                    acBal = trunc(nextBal, 9, 2, true);
                                }
                            } else if (txCode == 'W') {
                                acBal = trunc(acBal.subtract(txAmt), 9, 2, true);
                                wsWdCnt = (wsWdCnt + 1) % 10;
                            } else if (txCode == 'R') {
                                acBal = trunc(acBal.add(txAmt), 9, 2, true);
                                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                            } else if (txCode == 'F') {
                                acBal = trunc(acBal.subtract(txAmt), 9, 2, true);
                            } else {
                                writeReject("E3", txnRec);
                            }
                        }
                    }

                    txnRec = readRecord(txnIn, 40);
                }

                if (prmMM == 1) {
                    acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = wsRunDay - wsLastDay + 1;
                    wsAccum = trunc(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2, true);

                    if (acStatus != 'H') {
                        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                            wsInt = trunc(wsAccum.multiply(BD_0_18).divide(bdYearDays, 2, RoundingMode.DOWN), 7, 2, true);
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                        } else {
                            int periodDays = wsRunDay - wsStartDay + 1;
                            BigDecimal wsAvg = trunc(
                                wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP),
                                9, 0, true
                            );
                            for (int i = 0; i < rateCnt; i++) {
                                if (rateTable[i].type.equals(acType) && wsAvg.compareTo(rateTable[i].min) >= 0) {
                                    wsRate = rateTable[i].rate;
                                }
                            }
                            // 4200-LOYALTY
                            int openYYYY = (openYY < 50) ? 2000 + openYY : 1900 + openYY;
                            int wsOpenDay = dayNumber(openYYYY, openMM, openDD);
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = trunc(wsRate.add(BD_0_0015), 1, 4, false);
                            }
                            BigDecimal wsDaily = trunc(wsRate.divide(bdYearDays, 8, RoundingMode.DOWN), 1, 8, false);
                            wsInt = trunc(wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP), 7, 2, true);
                            wsTax = trunc(wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN), 5, 1, false);
                            if (wsTax.compareTo(BD_1) < 0) {
                                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                            }
                        }
                        // 4000-POST
                        acBal = trunc(acBal.add(wsInt).subtract(wsTax), 9, 2, true);
                        acLastInt = trunc(wsInt, 7, 2, true);
                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(MAX_YTD_INT) > 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = trunc(nextYtd, 5, 2, true);
                        }
                    }

                    // 5000-FEES
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(BD_1000) < 0) {
                        wsFee = BD_7_50;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = trunc(acBal.abs(), 5, 2, false);
                        }
                        acBal = trunc(acBal.subtract(wsFee), 9, 2, true);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = trunc(BigDecimal.valueOf(wsWdCnt - 6).multiply(BD_2_50), 3, 2, false);
                        acBal = trunc(acBal.subtract(wsExcFee), 9, 2, true);
                    }
                }

                // Write ACCTOUT
                writeSigned(acctRec, 20, 11, acBal, 2);
                writeSigned(acctRec, 31, 9, acLastInt, 2);
                writeSigned(acctRec, 41, 7, acYtdInt, 2);
                acctOut.write(acctRec);

                // Write RPTOUT detail row
                BigDecimal totalFee = trunc(wsFee.add(wsExcFee), 3, 2, false);
                writeDetailRow(acctRec, acName12, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

                // Totals
                brCnt++;
                brBal = brBal.add(acBal);
                brInt = brInt.add(wsInt);
                gtCnt++;
                gtBal = gtBal.add(acBal);
                gtInt = gtInt.add(wsInt);

                acctRec = readRecord(acctIn, 80);
            }

            // Remaining orphan transactions
            while (txnRec != null) {
                writeReject("E1", txnRec);
                txnRec = readRecord(txnIn, 40);
            }

            // Last BRANCH row and TOTAL row
            writeTotalRow("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotalRow("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
        }
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n == -1) {
                return off == 0 ? null : null;
            }
            off += n;
        }
        return buf;
    }

    private static String str(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isNumeric(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno--;
        }
        return dayno;
    }

    private static BigDecimal parseUnsigned(byte[] buf, int off, int len, int scale) {
        String s = str(buf, off, len);
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseSigned(byte[] buf, int off, int len, int scale) {
        StringBuilder sb = new StringBuilder(len);
        for (int i = off; i < off + len - 1; i++) {
            sb.append((char) (buf[i] & 0xFF));
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int digit = 0;
        boolean matched = false;
        for (int i = 0; i < 10; i++) {
            if (last == POS_OVERPUNCH[i]) {
                digit = i;
                neg = false;
                matched = true;
                break;
            }
            if (last == NEG_OVERPUNCH[i]) {
                digit = i;
                neg = true;
                matched = true;
                break;
            }
        }
        if (!matched) {
            digit = last - '0';
        }
        sb.append((char) ('0' + digit));
        BigDecimal val = new BigDecimal(sb.toString()).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static void writeSigned(byte[] buf, int off, int len, BigDecimal val, int scale) {
        BigDecimal v = val.setScale(scale, RoundingMode.DOWN);
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        String digits = v.abs().unscaledValue().toString();
        if (digits.length() > len) {
            digits = digits.substring(digits.length() - len);
        } else if (digits.length() < len) {
            digits = "0".repeat(len - digits.length()) + digits;
        }
        for (int i = 0; i < len - 1; i++) {
            buf[off + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static BigDecimal trunc(BigDecimal val, int intDigits, int scale, boolean signed) {
        BigDecimal v = val.setScale(scale, RoundingMode.DOWN);
        if (!signed && v.compareTo(BigDecimal.ZERO) < 0) {
            v = v.abs();
        }
        boolean neg = v.compareTo(BigDecimal.ZERO) < 0;
        BigDecimal mod = BigDecimal.TEN.pow(intDigits + scale);
        BigDecimal unscaled = v.abs().unscaledValue().remainder(mod.toBigInteger()) == null
            ? BigDecimal.ZERO
            : new BigDecimal(v.abs().unscaledValue().remainder(mod.toBigInteger()), scale);
        return neg ? unscaled.negate() : unscaled;
    }

    private static void writeReject(String code, byte[] txnRec) throws IOException {
        rejSeq++;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        String seqStr = String.format("%04d", rejSeq);
        System.arraycopy(seqStr.getBytes(StandardCharsets.ISO_8859_1), 0, rec, 0, 4);
        System.arraycopy(code.getBytes(StandardCharsets.ISO_8859_1), 0, rec, 4, 2);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.write(rec);
    }

    private static void writeDetailRow(
        byte[] acctRec,
        byte[] acName12,
        BigDecimal acBal,
        BigDecimal wsInt,
        BigDecimal wsTax,
        BigDecimal totalFee,
        BigDecimal wsRate,
        char wsFlag
    ) throws IOException {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');

        // 0..8 RD-NO
        System.arraycopy(acctRec, 0, rec, 0, 8);
        // 9..21 RD-NAME
        System.arraycopy(acName12, 0, rec, 9, 12);
        // 22..35 RD-BAL: Z,ZZZ,ZZ9.99- (13 chars)
        putStr(rec, 22, fmtBal(acBal));
        // 36..47 RD-INT: ZZ,ZZ9.99CR (11 chars)
        putStr(rec, 36, fmtInt(wsInt));
        // 48..55 RD-TAX: Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        putStr(rec, 48, fmtTax(wsTax));
        // 56..62 RD-FEE: ZZ9.99 BLANK WHEN ZERO (6 chars)
        putStr(rec, 56, fmtFee(totalFee));
        // 63..69 RD-RATE: 9.9(4) (6 chars)
        putStr(rec, 63, fmtRate(wsRate));
        // 70 RD-FLAG
        rec[70] = (byte) wsFlag;

        rptOut.write(rec);
    }

    private static void writeTotalRow(
        String label,
        byte[] branch,
        int cnt,
        BigDecimal bal,
        BigDecimal interest
    ) throws IOException {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');

        putStr(rec, 0, label);
        System.arraycopy(branch, 0, rec, 9, 4);
        putStr(rec, 14, fmtCnt(cnt));
        putStr(rec, 21, fmtTotalBal(bal));
        putStr(rec, 40, fmtTotalInt(interest));

        rptOut.write(rec);
    }

    private static void putStr(byte[] rec, int off, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(b, 0, rec, off, b.length);
    }

    // Z,ZZZ,ZZ9.99- (12 chars? Wait: Z,ZZZ,ZZ9.99- is 13 chars; check offset 22..34 -> 12 chars)
    // Wait: docs say offset 22, length 12, PIC Z,ZZZ,ZZ9.99-
    // Let's format with 12 chars by checking leading spaces/format carefully.
    private static String fmtBal(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String digits = padDigits(val.abs(), 7, 2); // 7 int + 2 frac
        StringBuilder sb = new StringBuilder();
        sb.append(digits.charAt(0)).append(',')
          .append(digits, 1, 4).append(',')
          .append(digits, 4, 7).append('.')
          .append(digits, 7, 9);
        String body = zeroSuppress(sb.toString(), 9);
        return body + (neg ? '-' : ' ');
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String fmtInt(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String digits = padDigits(val.abs(), 5, 2);
        StringBuilder sb = new StringBuilder();
        sb.append(digits, 0, 2).append(',')
          .append(digits, 2, 5).append('.')
          .append(digits, 5, 7);
        String body = zeroSuppress(sb.toString(), 6);
        return body + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String fmtTax(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "       ";
        }
        String digits = padDigits(val.abs(), 4, 1);
        StringBuilder sb = new StringBuilder();
        sb.append(digits.charAt(0)).append(',')
          .append(digits, 1, 4).append('.')
          .append(digits.charAt(4));
        return zeroSuppress(sb.toString(), 5);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String fmtFee(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "      ";
        }
        String digits = padDigits(val.abs(), 3, 2);
        String raw = digits.substring(0, 3) + "." + digits.substring(3, 5);
        return zeroSuppress(raw, 2);
    }

    // 9.9(4) (6 chars)
    private static String fmtRate(BigDecimal val) {
        String digits = padDigits(val.abs(), 1, 4);
        return digits.charAt(0) + "." + digits.substring(1, 5);
    }

    // ZZ,ZZ9 (6 chars)
    private static String fmtCnt(int cnt) {
        String digits = String.format("%05d", Math.abs(cnt) % 100000);
        String raw = digits.substring(0, 2) + "," + digits.substring(2, 5);
        return zeroSuppress(raw, 5);
    }

    // $$,$$$,$$$,$$9.99- (18 chars? offset 21, len 19 in design doc)
    private static String fmtTotalBal(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String digits = padDigits(val.abs(), 11, 2);
        String raw = digits.substring(0, 2) + "," + digits.substring(2, 5) + ","
            + digits.substring(5, 8) + "," + digits.substring(8, 11) + "." + digits.substring(11, 13);
        String body = floatingSign(raw, '$', 13);
        return body + (neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String fmtTotalInt(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        String digits = padDigits(val.abs(), 10, 2);
        String raw = digits.substring(0, 1) + "," + digits.substring(1, 4) + ","
            + digits.substring(4, 7) + "," + digits.substring(7, 10) + "." + digits.substring(10, 12);
        if (neg) {
            return floatingSign(raw, '-', 12);
        }
        return zeroSuppress(raw, 12);
    }

    private static String padDigits(BigDecimal absVal, int intDigits, int scale) {
        BigDecimal v = absVal.setScale(scale, RoundingMode.DOWN);
        String s = v.unscaledValue().toString();
        int total = intDigits + scale;
        if (s.length() > total) {
            return s.substring(s.length() - total);
        }
        return "0".repeat(total - s.length()) + s;
    }

    private static String zeroSuppress(String formatted, int maxSuppressIndex) {
        char[] ch = formatted.toCharArray();
        for (int i = 0; i < ch.length && i < maxSuppressIndex; i++) {
            if (ch[i] == '0' || ch[i] == ',') {
                ch[i] = ' ';
            } else {
                break;
            }
        }
        return new String(ch);
    }

    private static String floatingSign(String formatted, char sign, int maxSuppressIndex) {
        char[] ch = formatted.toCharArray();
        int lastReplaced = -1;
        for (int i = 0; i < ch.length && i < maxSuppressIndex; i++) {
            if (ch[i] == '0' || ch[i] == ',') {
                ch[i] = ' ';
                lastReplaced = i;
            } else {
                break;
            }
        }
        if (lastReplaced >= 0) {
            ch[lastReplaced] = sign;
            return new String(ch);
        }
        return sign + new String(ch);
    }
}
