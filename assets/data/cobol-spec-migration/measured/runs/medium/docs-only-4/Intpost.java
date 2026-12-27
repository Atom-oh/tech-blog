import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public final class Intpost {

    private static final char[] POS_OVERPUNCH = "{ABCDEFGHI".toCharArray();
    private static final char[] NEG_OVERPUNCH = "}JKLMNOPQR".toCharArray();
    private static final int[] CUM_DAYS = {
            0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };
    private static final long[] POW10 = new long[16];
    private static final byte[] LOW_VALUES_4 = new byte[4];

    static {
        POW10[0] = 1L;
        for (int i = 1; i < POW10.length; i++) {
            POW10[i] = POW10[i - 1] * 10L;
        }
    }

    private static final class RateEntry {
        final String type;
        final long minAvg;
        final int rateE4;

        RateEntry(String type, long minAvg, int rateE4) {
            this.type = type;
            this.minAvg = minAvg;
            this.rateE4 = rateE4;
        }
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java Intpost <dir>");
            System.exit(1);
        }
        int rc = run(Path.of(args[0]));
        System.exit(rc);
    }

    static int run(Path dir) throws IOException {
        try (InputStream parmin = new BufferedInputStream(Files.newInputStream(dir.resolve("PARMIN")));
             InputStream ratein = new BufferedInputStream(Files.newInputStream(dir.resolve("RATEIN")));
             InputStream acctin = new BufferedInputStream(Files.newInputStream(dir.resolve("ACCTIN")));
             InputStream txnin = new BufferedInputStream(Files.newInputStream(dir.resolve("TXNIN")));
             OutputStream acctout = new BufferedOutputStream(Files.newOutputStream(dir.resolve("ACCTOUT")));
             OutputStream rejout = new BufferedOutputStream(Files.newOutputStream(dir.resolve("REJOUT")));
             OutputStream rptout = new BufferedOutputStream(Files.newOutputStream(dir.resolve("RPTOUT")))) {

            byte[] parmRec = readRecord(parmin, 20);
            if (parmRec == null) {
                return 12;
            }

            int prmYear = (int) parseUnsigned(parmRec, 0, 4);
            int prmMonth = (int) parseUnsigned(parmRec, 4, 2);
            int prmDay = (int) parseUnsigned(parmRec, 6, 2);
            int prmRunDate = prmYear * 10000 + prmMonth * 100 + prmDay;
            char prmFeeSw = (char) (parmRec[8] & 0xFF);

            RateEntry[] rates = new RateEntry[12];
            int rateCnt = 0;
            byte[] rateRec;
            while ((rateRec = readRecord(ratein, 20)) != null) {
                if (rateCnt < 12) {
                    String type = asciiStr(rateRec, 0, 2);
                    long min = parseUnsigned(rateRec, 2, 9);
                    int rate = (int) parseUnsigned(rateRec, 11, 5);
                    rates[rateCnt++] = new RateEntry(type, min, rate);
                }
            }

            int wsYearDays = (prmYear % 4 == 0) ? 366 : 365;
            int wsRunDay = dayNumber(prmYear, prmMonth, prmDay);
            int wsStartDate = prmYear * 10000 + prmMonth * 100 + 1;
            int wsStartDay = dayNumber(prmYear, prmMonth, 1);

            long wsPrevNo = 0L;
            byte[] wsPrevBranch = new byte[4];
            int wsRate = 0; // Persists across accounts!
            int wsRejSeq = 0;

            int brCnt = 0;
            long brBal = 0L;
            long brInt = 0L;

            int gtCnt = 0;
            long gtBal = 0L;
            long gtInt = 0L;

            byte[] acctRec = readRecord(acctin, 80);
            byte[] txnRec = readRecord(txnin, 40);

            while (acctRec != null) {
                long acNo = parseUnsigned(acctRec, 0, 8);
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES_4)) {
                        writeTotalLine(rptout, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = 0L;
                        brInt = 0L;
                    }
                    wsPrevBranch = acBranch;
                }

                // Per-account working storage reset (WS-RATE intentionally NOT reset)
                long wsAccum = 0L;
                int wsWdCnt = 0;
                long wsInt = 0L;
                long wsTax = 0L;
                long wsFee = 0L;
                long wsExcFee = 0L;
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                String acType = asciiStr(acctRec, 8, 2);
                int acOpenYY = (int) parseUnsigned(acctRec, 14, 2);
                int acOpenMM = (int) parseUnsigned(acctRec, 16, 2);
                int acOpenDD = (int) parseUnsigned(acctRec, 18, 2);
                long acBal = decodeSigned(acctRec, 20, 11);
                long acLastInt = decodeSigned(acctRec, 31, 9);
                char acStatus = (char) (acctRec[40] & 0xFF);
                long acYtdInt = decodeSigned(acctRec, 41, 7);

                // Reject orphan transactions (TX-NO < AC-NO)
                while (txnRec != null && parseUnsigned(txnRec, 0, 8) < acNo) {
                    wsRejSeq = writeReject(rejout, wsRejSeq, "E1", txnRec);
                    txnRec = readRecord(txnin, 40);
                }

                // Process matching transactions (TX-NO == AC-NO)
                while (txnRec != null && parseUnsigned(txnRec, 0, 8) == acNo) {
                    if (!isAllDigits(txnRec, 17, 9)) {
                        wsRejSeq = writeReject(rejout, wsRejSeq, "E2", txnRec);
                    } else {
                        int txDate = (int) parseUnsigned(txnRec, 8, 8);
                        if (txDate < wsStartDate || txDate > prmRunDate) {
                            wsRejSeq = writeReject(rejout, wsRejSeq, "E4", txnRec);
                        } else if (acStatus == 'C') {
                            wsRejSeq = writeReject(rejout, wsRejSeq, "E5", txnRec);
                        } else {
                            int txYYYY = txDate / 10000;
                            int txMM = (txDate / 100) % 100;
                            int txDD = txDate % 100;
                            int txnDay = dayNumber(txYYYY, txMM, txDD);
                            int wsDays = Math.abs(txnDay - wsLastDay) % 1000;
                            wsAccum = truncSigned(wsAccum + acBal * wsDays, 14);
                            wsLastDay = txnDay;

                            char txCode = (char) (txnRec[16] & 0xFF);
                            long txAmt = parseUnsigned(txnRec, 17, 9);
                            switch (txCode) {
                                case 'D' -> {
                                    long nextBal = acBal + txAmt;
                                    if (Math.abs(nextBal) >= POW10[11]) {
                                        wsRejSeq = writeReject(rejout, wsRejSeq, "E6", txnRec);
                                    } else {
                                        acBal = nextBal;
                                    }
                                }
                                case 'W' -> {
                                    acBal = truncSigned(acBal - txAmt, 11);
                                    wsWdCnt = Math.abs(wsWdCnt + 1) % 10;
                                }
                                case 'R' -> {
                                    acBal = truncSigned(acBal + txAmt, 11);
                                    wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                }
                                case 'F' -> acBal = truncSigned(acBal - txAmt, 11);
                                default -> wsRejSeq = writeReject(rejout, wsRejSeq, "E3", txnRec);
                            }
                        }
                    }
                    txnRec = readRecord(txnin, 40);
                }

                // Reset YTD interest in January regardless of account status
                if (prmMonth == 1) {
                    acYtdInt = 0L;
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
                    wsAccum = truncSigned(wsAccum + acBal * wsDays, 14);

                    if (acStatus != 'H') {
                        if (wsAccum < 0L) {
                            wsInt = BigDecimal.valueOf(wsAccum)
                                    .multiply(BigDecimal.valueOf(18L))
                                    .divide(BigDecimal.valueOf(100L * wsYearDays), 0, RoundingMode.DOWN)
                                    .longValue();
                            wsInt = truncSigned(wsInt, 9);
                        } else {
                            int periodDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
                            long wsAvg = BigDecimal.valueOf(wsAccum)
                                    .divide(BigDecimal.valueOf(100L * periodDays), 0, RoundingMode.HALF_UP)
                                    .longValue();
                            wsAvg = truncSigned(wsAvg, 9);

                            // 4100-FIND-RATE
                            for (int i = 0; i < rateCnt; i++) {
                                RateEntry re = rates[i];
                                if (re.type.equals(acType) && wsAvg >= re.minAvg) {
                                    wsRate = re.rateE4;
                                }
                            }

                            // 4200-LOYALTY
                            int openYear = (acOpenYY < 50) ? (2000 + acOpenYY) : (1900 + acOpenYY);
                            int openDay = dayNumber(openYear, acOpenMM, acOpenDD);
                            int age = wsRunDay - openDay;
                            if ("SV".equals(acType) && age > 1095) {
                                wsRate = (wsRate + 15) % 100_000;
                            }

                            long wsDaily = BigDecimal.valueOf(wsRate)
                                    .multiply(BigDecimal.valueOf(10_000L))
                                    .divide(BigDecimal.valueOf(wsYearDays), 0, RoundingMode.DOWN)
                                    .longValue();
                            wsDaily = Math.abs(wsDaily) % 1_000_000_000L;

                            wsInt = BigDecimal.valueOf(wsAccum)
                                    .multiply(BigDecimal.valueOf(wsDaily))
                                    .divide(BigDecimal.valueOf(100_000_000L), 0, RoundingMode.HALF_UP)
                                    .longValue();
                            wsInt = truncSigned(wsInt, 9);

                            wsTax = BigDecimal.valueOf(wsInt)
                                    .multiply(BigDecimal.valueOf(154L))
                                    .divide(BigDecimal.valueOf(10_000L), 0, RoundingMode.DOWN)
                                    .longValue();
                            wsTax = Math.abs(wsTax) % 1_000_000L;
                            if (wsTax < 10L) {
                                wsTax = 0L;
                            }
                        }

                        // Apply interest and tax
                        acBal = truncSigned(acBal + wsInt - wsTax * 10L, 11);
                        acLastInt = truncSigned(wsInt, 9);
                        long nextYtd = acYtdInt + wsInt;
                        if (Math.abs(nextYtd) >= POW10[7]) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = nextYtd;
                        }
                    }

                    // 5000-FEES (applies to H as well, not C)
                    if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal < 100_000L) {
                        wsFee = 750L;
                        if (acBal < wsFee) {
                            wsFee = Math.abs(acBal) % 10_000_000L;
                        }
                        acBal = truncSigned(acBal - wsFee, 11);
                    }
                    if ("SV".equals(acType) && wsWdCnt > 6) {
                        wsExcFee = Math.abs((wsWdCnt - 6L) * 250L) % 100_000L;
                        acBal = truncSigned(acBal - wsExcFee, 11);
                    }
                    wsFee = (wsFee + wsExcFee) % 10_000_000L;
                }

                // Write ACCTOUT preserving all other bytes
                encodeSigned(acBal, acctRec, 20, 11);
                encodeSigned(acLastInt, acctRec, 31, 9);
                encodeSigned(acYtdInt, acctRec, 41, 7);
                acctout.write(acctRec);

                // Write RPTOUT detail record (90 bytes)
                writeDetailLine(rptout, acctRec, acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

                // Accumulate branch and grand totals
                brCnt = (brCnt + 1) % 1000;
                gtCnt = (gtCnt + 1) % 100_000;
                brBal = truncSigned(brBal + acBal, 13);
                gtBal = truncSigned(gtBal + acBal, 13);
                brInt = truncSigned(brInt + wsInt, 11);
                gtInt = truncSigned(gtInt + wsInt, 11);

                acctRec = readRecord(acctin, 80);
            }

            // Remaining transactions after ACCTIN EOF
            while (txnRec != null) {
                wsRejSeq = writeReject(rejout, wsRejSeq, "E1", txnRec);
                txnRec = readRecord(txnin, 40);
            }

            // Always write final BRANCH subtotal (even if ACCTIN was empty) and TOTAL
            writeTotalLine(rptout, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotalLine(rptout, "TOTAL   ", "    ".getBytes(StandardCharsets.ISO_8859_1), gtCnt, gtBal, gtInt);
            return 0;
        }
    }

    private static int dayNumber(int year, int month, int day) {
        int quot = year / 4;
        int rem = year % 4;
        int dayno = year * 365 + quot + CUM_DAYS[month] + day;
        if (rem == 0 && month < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static byte[] readRecord(InputStream in, int length) throws IOException {
        byte[] buf = in.readNBytes(length);
        return buf.length == length ? buf : null;
    }

    private static boolean isAllDigits(byte[] buf, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int b = buf[i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsigned(byte[] buf, int off, int len) {
        long val = 0L;
        for (int i = off; i < off + len; i++) {
            val = val * 10L + ((buf[i] & 0xFF) - '0');
        }
        return val;
    }

    private static String asciiStr(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static long decodeSigned(byte[] buf, int off, int len) {
        long val = 0L;
        for (int i = off; i < off + len - 1; i++) {
            val = val * 10L + ((buf[i] & 0xFF) - '0');
        }
        char last = (char) (buf[off + len - 1] & 0xFF);
        boolean neg = false;
        int digit = 0;
        if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else if (last == '{') {
            digit = 0;
        } else if (last >= 'A' && last <= 'I') {
            digit = last - 'A' + 1;
        } else if (last == '}') {
            neg = true;
            digit = 0;
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            digit = last - 'J' + 1;
        } else {
            throw new IllegalArgumentException("Invalid overpunch char: " + last);
        }
        val = val * 10L + digit;
        return neg ? -val : val;
    }

    private static void encodeSigned(long value, byte[] dst, int off, int width) {
        boolean neg = value < 0L;
        long abs = Math.abs(value) % POW10[width];
        long head = abs / 10L;
        int lastDigit = (int) (abs % 10L);
        for (int i = width - 2; i >= 0; i--) {
            dst[off + i] = (byte) ('0' + (head % 10L));
            head /= 10L;
        }
        dst[off + width - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static long truncSigned(long value, int digits) {
        long mod = POW10[digits];
        long abs = Math.abs(value) % mod;
        return value < 0L ? -abs : abs;
    }

    private static int writeReject(OutputStream rejout, int seq, String code, byte[] txnRec) throws IOException {
        seq = (seq + 1) % 10_000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        writeZeroPaddedInt(rec, 0, 4, seq);
        rec[4] = (byte) code.charAt(0);
        rec[5] = (byte) code.charAt(1);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejout.write(rec);
        return seq;
    }

    private static void writeZeroPaddedInt(byte[] dst, int off, int len, long value) {
        long v = Math.abs(value) % POW10[len];
        for (int i = len - 1; i >= 0; i--) {
            dst[off + i] = (byte) ('0' + (v % 10L));
            v /= 10L;
        }
    }

    private static void writeDetailLine(
            OutputStream rptout,
            byte[] acctRec,
            long acBal,
            long wsInt,
            long wsTax,
            long wsFee,
            int wsRate,
            char wsFlag
    ) throws IOException {
        byte[] line = new byte[90];
        Arrays.fill(line, (byte) ' ');
        // 0..8: AC-NO
        System.arraycopy(acctRec, 0, line, 0, 8);
        // 9..21: AC-NAME[0..12)
        System.arraycopy(acctRec, 48, line, 9, 12);
        // 22..35: RD-BAL (Z,ZZZ,ZZ9.99-)
        writeAscii(line, 22, formatZCommaDec(acBal, 7, 2) + (acBal < 0L ? "-" : " "));
        // 36..47: RD-INT (ZZ,ZZ9.99CR)
        writeAscii(line, 36, formatZCommaDec(wsInt, 5, 2) + (wsInt < 0L ? "CR" : "  "));
        // 48..55: RD-TAX (Z,ZZ9.9, BLANK WHEN ZERO)
        if (wsTax != 0L) {
            writeAscii(line, 48, formatZCommaDec(wsTax, 4, 1));
        }
        // 56..62: RD-FEE (ZZ9.99, BLANK WHEN ZERO)
        if (wsFee != 0L) {
            writeAscii(line, 56, formatZCommaDec(wsFee, 3, 2));
        }
        // 63..69: RD-RATE (9.9999)
        int r = Math.abs(wsRate) % 100_000;
        writeAscii(line, 63, (r / 10_000) + "." + String.format("%04d", r % 10_000));
        // 70..71: RD-FLAG
        line[70] = (byte) wsFlag;
        rptout.write(line);
    }

    private static void writeTotalLine(
            OutputStream rptout,
            String text,
            byte[] branch,
            int cnt,
            long bal,
            long totInt
    ) throws IOException {
        byte[] line = new byte[90];
        Arrays.fill(line, (byte) ' ');
        // 0..8: RL-TEXT
        writeAscii(line, 0, text);
        // 9..13: RL-BRANCH
        System.arraycopy(branch, 0, line, 9, 4);
        // 14..20: RL-CNT (ZZ,ZZ9)
        writeAscii(line, 14, formatZCommaDec(cnt, 5, 0));
        // 21..39: RL-BAL ($$,$$$,$$$,$$9.99-)
        writeAscii(line, 21, formatFloatDollar(bal, 11, 2) + (bal < 0L ? "-" : " "));
        // 40..56: RL-INT (-,---,---,--9.99)
        writeAscii(line, 40, formatFloatMinus(totInt, 9, 2));
        rptout.write(line);
    }

    private static void writeAscii(byte[] dst, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            dst[off + i] = (byte) s.charAt(i);
        }
    }

    /**
     * Format a number with comma grouping and leading-zero suppression.
     * Supports intDigits >= 1 and fracDigits >= 0.
     */
    private static String formatZCommaDec(long value, int intDigits, int fracDigits) {
        long abs = Math.abs(value) % POW10[intDigits + fracDigits];
        long intPart = abs / POW10[fracDigits];
        long fracPart = abs % POW10[fracDigits];

        String intStr = zeroPad(intPart, intDigits);
        StringBuilder sb = new StringBuilder();
        boolean started = false;
        for (int i = 0; i < intDigits; i++) {
            char c = intStr.charAt(i);
            int remaining = intDigits - i;
            if (i > 0 && remaining % 3 == 0) {
                sb.append(started ? ',' : ' ');
            }
            if (c != '0' || i == intDigits - 1) {
                started = true;
            }
            sb.append(started ? c : ' ');
        }
        if (fracDigits > 0) {
            sb.append('.').append(zeroPad(fracPart, fracDigits));
        }
        return sb.toString();
    }

    /**
     * Format $$,$$$,$$$,$$9.99 (11 slots: 10 floating $ + 1 fixed 9, 14 chars + ".99" = 17 chars).
     */
    private static String formatFloatDollar(long value, int intDigits, int fracDigits) {
        return formatFloatingPrefix(value, intDigits, fracDigits, '$', true);
    }

    /**
     * Format -,---,---,--9.99 (10 slots: 9 floating - + 1 fixed 9, 13 chars + ".99" = 16 chars).
     */
    private static String formatFloatMinus(long value, int intDigits, int fracDigits) {
        return formatFloatingPrefix(value, intDigits + 1, fracDigits, '-', value < 0L);
    }

    private static String formatFloatingPrefix(
            long value,
            int totalSlots,
            int fracDigits,
            char prefixChar,
            boolean showPrefix
    ) {
        long abs = Math.abs(value) % POW10[totalSlots + fracDigits];
        long intPart = abs / POW10[fracDigits];
        long fracPart = abs % POW10[fracDigits];

        String intStr = zeroPad(intPart, totalSlots);
        char[] out = new char[totalSlots + (totalSlots - 1) / 3];
        int pos = 0;
        boolean started = false;
        int firstDigitPos = -1;
        for (int i = 0; i < totalSlots; i++) {
            int remaining = totalSlots - i;
            if (i > 0 && remaining % 3 == 0) {
                out[pos++] = started ? ',' : ' ';
            }
            char c = intStr.charAt(i);
            if (!started && (c != '0' || i == totalSlots - 1)) {
                started = true;
                firstDigitPos = pos;
            }
            out[pos++] = started ? c : ' ';
        }
        if (showPrefix) {
            int p = firstDigitPos - 1;
            if (p >= 0 && out[p] == ',') {
                p--;
            }
            if (p >= 0) {
                out[p] = prefixChar;
            }
        }
        StringBuilder sb = new StringBuilder();
        sb.append(out);
        if (fracDigits > 0) {
            sb.append('.').append(zeroPad(fracPart, fracDigits));
        }
        return sb.toString();
    }

    private static String zeroPad(long v, int width) {
        String s = Long.toString(v);
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }
}
