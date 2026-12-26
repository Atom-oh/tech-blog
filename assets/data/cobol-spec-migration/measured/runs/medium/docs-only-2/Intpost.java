import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigDecimal;
import java.math.BigInteger;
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

    private static final int MAX_RATES = 12;
    private static final byte[] LOW_VALUES = new byte[] {0, 0, 0, 0};
    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal BAL_LIMIT = new BigDecimal("1000000000.00");
    private static final BigDecimal YTD_LIMIT = new BigDecimal("100000.00");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal PREF_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal MIN_BAL_FEE_THRESHOLD = new BigDecimal("1000.00");
    private static final BigDecimal MAINT_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXCESS_WD_FEE = new BigDecimal("2.50");

    private static final byte[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final byte[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static class RateEntry {
        final String type;
        final BigDecimal min;
        final BigDecimal rate;

        RateEntry(String type, BigDecimal min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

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
            InputStream parmIn = new BufferedInputStream(Files.newInputStream(dir.resolve("PARMIN")));
            InputStream rateIn = new BufferedInputStream(Files.newInputStream(dir.resolve("RATEIN")));
            InputStream acctIn = new BufferedInputStream(Files.newInputStream(dir.resolve("ACCTIN")));
            InputStream txnIn = new BufferedInputStream(Files.newInputStream(dir.resolve("TXNIN")));
            OutputStream acctOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("ACCTOUT")));
            OutputStream rejOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("REJOUT")));
            OutputStream rptOut = new BufferedOutputStream(Files.newOutputStream(dir.resolve("RPTOUT")))
        ) {
            byte[] parmRec = readRecord(parmIn, PARM_LEN);
            if (parmRec == null) {
                return 12;
            }

            int prmYyyy = parseUnsignedInt(parmRec, 0, 4);
            int prmMm = parseUnsignedInt(parmRec, 4, 2);
            int prmDd = parseUnsignedInt(parmRec, 6, 2);
            int prmRunDate = parseUnsignedInt(parmRec, 0, 8);
            byte prmFeeSw = parmRec[8];

            RateEntry[] rates = new RateEntry[MAX_RATES];
            int rateCnt = 0;
            byte[] rateRec;
            while ((rateRec = readRecord(rateIn, RATE_LEN)) != null) {
                if (rateCnt < MAX_RATES) {
                    String rtType = new String(rateRec, 0, 2, StandardCharsets.ISO_8859_1);
                    BigDecimal rtMin = parseUnsignedDecimal(rateRec, 2, 9, 0);
                    BigDecimal rtRate = parseUnsignedDecimal(rateRec, 11, 5, 4);
                    rates[rateCnt++] = new RateEntry(rtType, rtMin, rtRate);
                }
            }

            int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            int wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            int wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            long wsPrevNo = 0;
            byte[] wsPrevBranch = LOW_VALUES.clone();
            int wsRejSeq = 0;

            // WS-RATE is intentionally NOT reset per account (R-011).
            BigDecimal wsRate = BigDecimal.ZERO.setScale(4);

            int brCnt = 0;
            BigDecimal brBal = BigDecimal.ZERO.setScale(2);
            BigDecimal brInt = BigDecimal.ZERO.setScale(2);

            int gtCnt = 0;
            BigDecimal gtBal = BigDecimal.ZERO.setScale(2);
            BigDecimal gtInt = BigDecimal.ZERO.setScale(2);

            byte[] acctRec = readRecord(acctIn, ACCT_LEN);
            byte[] txnRec = readRecord(txnIn, TXN_LEN);

            while (acctRec != null) {
                long acNo = parseUnsignedLong(acctRec, 0, 8);
                if (acNo <= wsPrevNo) {
                    return 16;
                }
                wsPrevNo = acNo;

                byte[] acBranch = Arrays.copyOfRange(acctRec, 10, 14);
                if (!Arrays.equals(acBranch, wsPrevBranch)) {
                    if (!Arrays.equals(wsPrevBranch, LOW_VALUES)) {
                        writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
                        brCnt = 0;
                        brBal = BigDecimal.ZERO.setScale(2);
                        brInt = BigDecimal.ZERO.setScale(2);
                    }
                    wsPrevBranch = acBranch;
                }

                String acType = new String(acctRec, 8, 2, StandardCharsets.ISO_8859_1);
                int acOpenYy = parseUnsignedInt(acctRec, 14, 2);
                int acOpenMm = parseUnsignedInt(acctRec, 16, 2);
                int acOpenDd = parseUnsignedInt(acctRec, 18, 2);
                BigDecimal acBal = parseSignedDecimal(acctRec, 20, 11, 2);
                BigDecimal acLastInt = parseSignedDecimal(acctRec, 31, 9, 2);
                byte acStatus = acctRec[40];
                BigDecimal acYtdInt = parseSignedDecimal(acctRec, 41, 7, 2);

                boolean balDirty = false;
                boolean lastIntDirty = false;
                boolean ytdIntDirty = false;

                // Per-account working variable reset (excluding wsRate).
                BigDecimal wsAccum = BigDecimal.ZERO.setScale(2);
                int wsWdCnt = 0;
                BigDecimal wsInt = BigDecimal.ZERO.setScale(2);
                BigDecimal wsTax = BigDecimal.ZERO.setScale(1);
                BigDecimal wsFee = BigDecimal.ZERO.setScale(2);
                BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2);
                byte wsFlag = ' ';
                int wsLastDay = wsStartDay;

                // Orphan transactions (TX-NO < AC-NO)
                while (txnRec != null && parseUnsignedLong(txnRec, 0, 8) < acNo) {
                    wsRejSeq = (wsRejSeq + 1) % 10000;
                    writeReject(rejOut, wsRejSeq, "E1", txnRec);
                    txnRec = readRecord(txnIn, TXN_LEN);
                }

                // Matching transactions (TX-NO == AC-NO)
                while (txnRec != null && parseUnsignedLong(txnRec, 0, 8) == acNo) {
                    if (!isAllDigits(txnRec, 17, 9)) {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E2", txnRec);
                        txnRec = readRecord(txnIn, TXN_LEN);
                        continue;
                    }

                    int txDate = parseUnsignedInt(txnRec, 8, 8);
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E4", txnRec);
                        txnRec = readRecord(txnIn, TXN_LEN);
                        continue;
                    }

                    if (acStatus == 'C') {
                        wsRejSeq = (wsRejSeq + 1) % 10000;
                        writeReject(rejOut, wsRejSeq, "E5", txnRec);
                        txnRec = readRecord(txnIn, TXN_LEN);
                        continue;
                    }

                    int txY = txDate / 10000;
                    int txM = (txDate / 100) % 100;
                    int txD = txDate % 100;
                    int wsTxnDay = dayNumber(txY, txM, txD);
                    int wsDays = Math.abs(wsTxnDay - wsLastDay) % 1000;
                    wsAccum = storeSigned(
                        wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))),
                        12, 2, false
                    );
                    wsLastDay = wsTxnDay;

                    byte txCode = txnRec[16];
                    BigDecimal txAmt = parseUnsignedDecimal(txnRec, 17, 9, 2);

                    switch (txCode) {
                        case 'D': {
                            BigDecimal nextBal = acBal.add(txAmt);
                            if (nextBal.abs().compareTo(BAL_LIMIT) >= 0) {
                                wsRejSeq = (wsRejSeq + 1) % 10000;
                                writeReject(rejOut, wsRejSeq, "E6", txnRec);
                            } else {
                                acBal = storeSigned(nextBal, 9, 2, false);
                                balDirty = true;
                            }
                            break;
                        }
                        case 'W':
                            acBal = storeSigned(acBal.subtract(txAmt), 9, 2, false);
                            balDirty = true;
                            wsWdCnt = (wsWdCnt + 1) % 10;
                            break;
                        case 'R':
                            acBal = storeSigned(acBal.add(txAmt), 9, 2, false);
                            balDirty = true;
                            wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                            break;
                        case 'F':
                            acBal = storeSigned(acBal.subtract(txAmt), 9, 2, false);
                            balDirty = true;
                            break;
                        default:
                            wsRejSeq = (wsRejSeq + 1) % 10000;
                            writeReject(rejOut, wsRejSeq, "E3", txnRec);
                            break;
                    }

                    txnRec = readRecord(txnIn, TXN_LEN);
                }

                // January YTD reset applies even to closed and held accounts (R-014).
                if (prmMm == 1) {
                    acYtdInt = BigDecimal.ZERO.setScale(2);
                    ytdIntDirty = true;
                }

                if (acStatus != 'C') {
                    // Remaining days accumulation (R-021)
                    int remDays = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
                    wsAccum = storeSigned(
                        wsAccum.add(acBal.multiply(BigDecimal.valueOf(remDays))),
                        12, 2, false
                    );

                    // Held accounts skip interest/tax/posting (R-022)
                    if (acStatus != 'H') {
                        if (wsAccum.signum() < 0) {
                            BigDecimal rawInt = wsAccum
                                .multiply(OVERDRAFT_RATE)
                                .divide(BigDecimal.valueOf(wsYearDays), 36, RoundingMode.DOWN);
                            wsInt = storeSigned(rawInt, 7, 2, false);
                            wsTax = BigDecimal.ZERO.setScale(1);
                        } else {
                            int periodDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
                            BigDecimal wsAvg = storeSigned(
                                wsAccum.divide(BigDecimal.valueOf(periodDays), 36, RoundingMode.DOWN),
                                9, 0, true
                            );

                            for (int i = 0; i < rateCnt; i++) {
                                if (rates[i].type.equals(acType) && wsAvg.compareTo(rates[i].min) >= 0) {
                                    wsRate = rates[i].rate;
                                }
                            }

                            int openYear = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsOpenDay = dayNumber(openYear, acOpenMm, acOpenDd);
                            int wsAge = wsRunDay - wsOpenDay;
                            if ("SV".equals(acType) && wsAge > 1095) {
                                wsRate = storeUnsigned(wsRate.add(PREF_BONUS), 1, 4, false);
                            }

                            BigDecimal wsDaily = storeUnsigned(
                                wsRate.divide(BigDecimal.valueOf(wsYearDays), 36, RoundingMode.DOWN),
                                1, 8, false
                            );
                            wsInt = storeSigned(wsAccum.multiply(wsDaily), 7, 2, true);
                            wsTax = storeUnsigned(wsInt.multiply(TAX_RATE), 5, 1, false);
                            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                                wsTax = BigDecimal.ZERO.setScale(1);
                            }
                        }

                        acBal = storeSigned(acBal.add(wsInt).subtract(wsTax), 9, 2, false);
                        balDirty = true;

                        acLastInt = storeSigned(wsInt, 7, 2, false);
                        lastIntDirty = true;

                        BigDecimal nextYtd = acYtdInt.add(wsInt);
                        if (nextYtd.abs().compareTo(YTD_LIMIT) >= 0) {
                            wsFlag = '*';
                        } else {
                            acYtdInt = storeSigned(nextYtd, 5, 2, false);
                            ytdIntDirty = true;
                        }
                    }

                    // Fee calculations run for held accounts too (R-022, R-028, R-029).
                    if ("CK".equals(acType) && prmFeeSw == 'Y'
                        && acBal.compareTo(MIN_BAL_FEE_THRESHOLD) < 0) {
                        wsFee = MAINT_FEE;
                        if (acBal.compareTo(wsFee) < 0) {
                            wsFee = storeUnsigned(acBal, 5, 2, false);
                        }
                        acBal = storeSigned(acBal.subtract(wsFee), 9, 2, false);
                        balDirty = true;
                    }

                    if ("SV".equals(acType) && wsWdCnt > 6) {
                        wsExcFee = storeUnsigned(
                            BigDecimal.valueOf(wsWdCnt - 6).multiply(EXCESS_WD_FEE),
                            3, 2, false
                        );
                        acBal = storeSigned(acBal.subtract(wsExcFee), 9, 2, false);
                        balDirty = true;
                    }
                }

                // Re-encode only modified fields to preserve raw input bytes (R-004).
                if (balDirty) {
                    writeSignedOverpunch(acctRec, 20, 11, acBal, 2);
                }
                if (lastIntDirty) {
                    writeSignedOverpunch(acctRec, 31, 9, acLastInt, 2);
                }
                if (ytdIntDirty) {
                    writeSignedOverpunch(acctRec, 41, 7, acYtdInt, 2);
                }
                acctOut.write(acctRec);

                wsFee = storeUnsigned(wsFee.add(wsExcFee), 5, 2, false);
                writeDetail(rptOut, acctRec, acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

                brCnt = (brCnt + 1) % 1000;
                gtCnt = (gtCnt + 1) % 100000;
                brBal = storeSigned(brBal.add(acBal), 11, 2, false);
                gtBal = storeSigned(gtBal.add(acBal), 11, 2, false);
                brInt = storeSigned(brInt.add(wsInt), 9, 2, false);
                gtInt = storeSigned(gtInt.add(wsInt), 9, 2, false);

                acctRec = readRecord(acctIn, ACCT_LEN);
            }

            // Remaining orphan transactions after EOF of ACCTIN (R-012, R-013)
            while (txnRec != null) {
                wsRejSeq = (wsRejSeq + 1) % 10000;
                writeReject(rejOut, wsRejSeq, "E1", txnRec);
                txnRec = readRecord(txnIn, TXN_LEN);
            }

            writeTotal(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
            writeTotal(rptOut, "TOTAL   ", new byte[] {' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
            return 0;
        }
    }

    private static byte[] readRecord(InputStream in, int len) throws IOException {
        byte[] buf = in.readNBytes(len);
        return (buf.length < len) ? null : buf;
    }

    private static int dayNumber(int year, int month, int day) {
        int quot = year / 4;
        int rem = year % 4;
        int dayno = year * 365 + quot + CUM_DAY[month] + day;
        if (rem == 0 && month < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static BigDecimal storeSigned(BigDecimal val, int intDigits, int scale, boolean rounded) {
        RoundingMode mode = rounded ? RoundingMode.HALF_UP : RoundingMode.DOWN;
        BigDecimal scaled = val.setScale(scale, mode);
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger unscaled = scaled.unscaledValue().remainder(limit);
        return new BigDecimal(unscaled, scale);
    }

    private static BigDecimal storeUnsigned(BigDecimal val, int intDigits, int scale, boolean rounded) {
        return storeSigned(val.abs(), intDigits, scale, rounded);
    }

    private static boolean isAllDigits(byte[] buf, int offset, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[offset + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static int parseUnsignedInt(byte[] buf, int offset, int len) {
        return (int) parseUnsignedLong(buf, offset, len);
    }

    private static long parseUnsignedLong(byte[] buf, int offset, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            val = val * 10 + ((buf[offset + i] & 0xFF) - '0');
        }
        return val;
    }

    private static BigDecimal parseUnsignedDecimal(byte[] buf, int offset, int len, int scale) {
        long val = parseUnsignedLong(buf, offset, len);
        return BigDecimal.valueOf(val, scale);
    }

    private static BigDecimal parseSignedDecimal(byte[] buf, int offset, int len, int scale) {
        long val = 0;
        boolean negative = false;
        for (int i = 0; i < len - 1; i++) {
            int b = buf[offset + i] & 0xFF;
            val = val * 10 + (b - '0');
        }
        int last = buf[offset + len - 1] & 0xFF;
        int digit;
        if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else if (last == '{') {
            digit = 0;
        } else if (last >= 'A' && last <= 'I') {
            digit = last - 'A' + 1;
        } else if (last == '}') {
            digit = 0;
            negative = true;
        } else if (last >= 'J' && last <= 'R') {
            digit = last - 'J' + 1;
            negative = true;
        } else {
            digit = 0;
        }
        val = val * 10 + digit;
        if (negative && val != 0) {
            val = -val;
        }
        return BigDecimal.valueOf(val, scale);
    }

    private static void writeSignedOverpunch(byte[] buf, int offset, int len, BigDecimal val, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        boolean negative = scaled.signum() < 0;
        BigInteger limit = BigInteger.TEN.pow(len);
        BigInteger absUnscaled = scaled.unscaledValue().abs().remainder(limit);
        if (absUnscaled.signum() == 0) {
            negative = false;
        }
        String digits = padZero(absUnscaled.toString(), len);
        for (int i = 0; i < len - 1; i++) {
            buf[offset + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        buf[offset + len - 1] = negative ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
    }

    private static void writeReject(OutputStream out, int seq, String code, byte[] txnRec) throws IOException {
        byte[] rej = new byte[REJ_LEN];
        Arrays.fill(rej, (byte) ' ');
        writeAscii(rej, 0, padZero(Integer.toString(seq), 4));
        writeAscii(rej, 4, code);
        System.arraycopy(txnRec, 0, rej, 6, TXN_LEN);
        out.write(rej);
    }

    private static void writeDetail(
        OutputStream out,
        byte[] acctRec,
        BigDecimal bal,
        BigDecimal interest,
        BigDecimal tax,
        BigDecimal fee,
        BigDecimal rate,
        byte flag
    ) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        // 0..7: RD-NO
        System.arraycopy(acctRec, 0, rec, 0, 8);
        // 9..20: RD-NAME
        System.arraycopy(acctRec, 48, rec, 9, 12);
        // 22..34: RD-BAL (Z,ZZZ,ZZ9.99-)
        writeAscii(rec, 22, formatZeroSuppressDecimal(bal, 7, 2, true, false) + (bal.signum() < 0 ? "-" : " "));
        // 36..46: RD-INT (ZZ,ZZ9.99CR)
        writeAscii(rec, 36, formatZeroSuppressDecimal(interest, 5, 2, true, false) + (interest.signum() < 0 ? "CR" : "  "));
        // 48..54: RD-TAX (Z,ZZ9.9 BLANK WHEN ZERO)
        writeAscii(rec, 48, formatZeroSuppressDecimal(tax, 4, 1, true, true));
        // 56..61: RD-FEE (ZZ9.99 BLANK WHEN ZERO)
        writeAscii(rec, 56, formatZeroSuppressDecimal(fee, 3, 2, false, true));
        // 63..68: RD-RATE (9.9(4))
        writeAscii(rec, 63, formatFixedRate(rate));
        // 70: RD-FLAG
        rec[70] = flag;

        out.write(rec);
    }

    private static void writeTotal(
        OutputStream out,
        String label,
        byte[] branch,
        int cnt,
        BigDecimal bal,
        BigDecimal interest
    ) throws IOException {
        byte[] rec = new byte[RPT_LEN];
        Arrays.fill(rec, (byte) ' ');

        // 0..7: RL-TEXT
        writeAscii(rec, 0, label);
        // 9..12: RL-BRANCH (raw bytes to preserve LOW-VALUES when ACCTIN is empty)
        System.arraycopy(branch, 0, rec, 9, 4);
        // 14..19: RL-CNT (ZZ,ZZ9)
        writeAscii(rec, 14, formatZeroSuppressInt(cnt, 5));
        // 21..38: RL-BAL ($$,$$$,$$$,$$9.99-)
        writeAscii(rec, 21, formatFloatingDollar(bal, 11, 2));
        // 40..55: RL-INT (-,---,---,--9.99)
        writeAscii(rec, 40, formatFloatingMinus(interest, 9, 2));

        out.write(rec);
    }

    private static String formatZeroSuppressInt(int val, int intDigits) {
        int limit = (int) Math.pow(10, intDigits);
        String digits = padZero(Integer.toString(Math.abs(val) % limit), intDigits);
        return applyZeroSuppression(withCommas(digits));
    }

    private static String formatZeroSuppressDecimal(
        BigDecimal val,
        int intDigits,
        int scale,
        boolean commas,
        boolean blankWhenZero
    ) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger unscaled = scaled.unscaledValue().remainder(limit);
        if (blankWhenZero && unscaled.signum() == 0) {
            int len = intDigits + (commas ? (intDigits - 1) / 3 : 0) + 1 + scale;
            return " ".repeat(len);
        }
        String all = padZero(unscaled.toString(), intDigits + scale);
        String intPart = all.substring(0, intDigits);
        String fracPart = all.substring(intDigits);
        String intFormatted = commas ? withCommas(intPart) : intPart;
        return applyZeroSuppression(intFormatted) + "." + fracPart;
    }

    private static String formatFloatingDollar(BigDecimal val, int intDigits, int scale) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger unscaled = scaled.unscaledValue().remainder(limit);
        String all = padZero(unscaled.toString(), intDigits + scale);
        String intPart = all.substring(0, intDigits);
        String fracPart = all.substring(intDigits);
        String stripped = applyZeroSuppression(withCommas(intPart)).trim();
        int width = intDigits + (intDigits - 1) / 3; // 14 for 11 digits with commas
        String withDollar = "$" + stripped;
        if (withDollar.length() > width) {
            withDollar = "$" + stripped.substring(stripped.length() - (width - 1));
            if (withDollar.length() > 1 && withDollar.charAt(1) == ',') {
                withDollar = "$" + withDollar.substring(2);
            }
        }
        return " ".repeat(width - withDollar.length()) + withDollar + "." + fracPart + (neg ? "-" : " ");
    }

    private static String formatFloatingMinus(BigDecimal val, int intDigits, int scale) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN).abs();
        BigInteger limit = BigInteger.TEN.pow(intDigits + scale);
        BigInteger unscaled = scaled.unscaledValue().remainder(limit);
        String all = padZero(unscaled.toString(), intDigits + scale);
        String intPart = all.substring(0, intDigits);
        String fracPart = all.substring(intDigits);
        String stripped = applyZeroSuppression(withCommas(intPart)).trim();
        int width = 13; // "-,---,---,--9" = 13 chars before '.', total 16 chars
        String body = (neg ? "-" : "") + stripped;
        if (body.length() > width) {
            String digitsPart = stripped.substring(stripped.length() - (width - (neg ? 1 : 0)));
            if (!digitsPart.isEmpty() && digitsPart.charAt(0) == ',') {
                digitsPart = digitsPart.substring(1);
            }
            body = (neg ? "-" : "") + digitsPart;
        }
        return " ".repeat(width - body.length()) + body + "." + fracPart;
    }

    private static String formatFixedRate(BigDecimal rate) {
        BigDecimal scaled = rate.abs().setScale(4, RoundingMode.DOWN);
        BigInteger limit = BigInteger.TEN.pow(5);
        String all = padZero(scaled.unscaledValue().remainder(limit).toString(), 5);
        return all.charAt(0) + "." + all.substring(1);
    }

    private static String withCommas(String digits) {
        StringBuilder sb = new StringBuilder();
        int n = digits.length();
        for (int i = 0; i < n; i++) {
            if (i > 0 && (n - i) % 3 == 0) {
                sb.append(',');
            }
            sb.append(digits.charAt(i));
        }
        return sb.toString();
    }

    private static String applyZeroSuppression(String formatted) {
        char[] chars = formatted.toCharArray();
        for (int i = 0; i < chars.length - 1; i++) {
            if (chars[i] == '0' || chars[i] == ',') {
                chars[i] = ' ';
            } else {
                break;
            }
        }
        return new String(chars);
    }

    private static String padZero(String s, int len) {
        if (s.length() >= len) {
            return s.substring(s.length() - len);
        }
        return "0".repeat(len - s.length()) + s;
    }

    private static void writeAscii(byte[] buf, int offset, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[offset + i] = (byte) s.charAt(i);
        }
    }
}
