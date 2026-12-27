import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {
        0, 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final BigDecimal LIMIT_BAL = new BigDecimal("1000000000.00");
    private static final BigDecimal LIMIT_YTD = new BigDecimal("100000.00");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal MIN_BAL = new BigDecimal("1000.00");
    private static final BigDecimal BASE_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXCESS_WD_FEE = new BigDecimal("2.50");

    private static final String LOW_BRANCH = "\0\0\0\0";

    private static class RateEntry {
        final String type;
        final long min;
        final BigDecimal rate;

        RateEntry(String type, long min, BigDecimal rate) {
            this.type = type;
            this.min = min;
            this.rate = rate;
        }
    }

    private static class RecordReader {
        private final byte[] data;
        private final int recLen;
        private int pos = 0;

        RecordReader(Path path, int recLen) throws IOException {
            this.data = Files.readAllBytes(path);
            this.recLen = recLen;
        }

        byte[] readNext() {
            if (pos + recLen > data.length) {
                return null;
            }
            byte[] rec = Arrays.copyOfRange(data, pos, pos + recLen);
            pos += recLen;
            return rec;
        }
    }

    private static class RecordWriter {
        private final Path path;
        private final java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();

        RecordWriter(Path path) {
            this.path = path;
        }

        void write(byte[] rec) {
            out.write(rec, 0, rec.length);
        }

        void close() throws IOException {
            Files.write(path, out.toByteArray());
        }
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(12);
        }
        int rc = run(Path.of(args[0]));
        System.exit(rc);
    }

    private static int run(Path dir) throws IOException {
        RecordReader parmin = new RecordReader(dir.resolve("PARMIN"), 20);
        RecordReader ratein = new RecordReader(dir.resolve("RATEIN"), 20);
        RecordReader acctin = new RecordReader(dir.resolve("ACCTIN"), 80);
        RecordReader txnin = new RecordReader(dir.resolve("TXNIN"), 40);

        RecordWriter acctout = new RecordWriter(dir.resolve("ACCTOUT"));
        RecordWriter rejout = new RecordWriter(dir.resolve("REJOUT"));
        RecordWriter rptout = new RecordWriter(dir.resolve("RPTOUT"));

        // R-07: Read PARMIN first record
        byte[] parmRec = parmin.readNext();
        if (parmRec == null) {
            acctout.close();
            rejout.close();
            rptout.close();
            return 12;
        }

        String prmRunDateStr = str(parmRec, 0, 8);
        int prmYyyy = Integer.parseInt(prmRunDateStr.substring(0, 4));
        int prmMm = Integer.parseInt(prmRunDateStr.substring(4, 6));
        int prmDd = Integer.parseInt(prmRunDateStr.substring(6, 8));
        int prmRunDate = prmYyyy * 10000 + prmMm * 100 + prmDd;
        String prmFeeSw = str(parmRec, 8, 1);

        // R-08: Load up to 12 RATEIN records
        RateEntry[] rates = new RateEntry[12];
        int rateCnt = 0;
        byte[] rateRec;
        while ((rateRec = ratein.readNext()) != null) {
            if (rateCnt < 12) {
                String rtType = str(rateRec, 0, 2);
                long rtMin = Long.parseLong(str(rateRec, 2, 9));
                BigDecimal rtRate = parseUnsignedDecimal(str(rateRec, 11, 5), 4);
                rates[rateCnt++] = new RateEntry(rtType, rtMin, rtRate);
            }
        }

        // R-09: Run date and month start date calculations
        int wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        int wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        int wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        int wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        // R-10: Prime read ACCTIN and TXNIN
        byte[] acctRec = acctin.readNext();
        byte[] txnRec = txnin.readNext();

        long wsPrevNo = 0;
        String wsPrevBranch = LOW_BRANCH;

        BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
        int wsRejSeq = 0;

        long brCnt = 0;
        BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

        long gtCnt = 0;
        BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

        // Account loop
        while (acctRec != null) {
            long acNo = Long.parseLong(str(acctRec, 0, 8));

            // R-11: Sequence check
            if (acNo <= wsPrevNo) {
                acctout.close();
                rejout.close();
                rptout.close();
                return 16;
            }
            wsPrevNo = acNo;

            String acType = str(acctRec, 8, 2);
            String acBranch = str(acctRec, 10, 4);
            int acOpenYy = Integer.parseInt(str(acctRec, 14, 2));
            int acOpenMm = Integer.parseInt(str(acctRec, 16, 2));
            int acOpenDd = Integer.parseInt(str(acctRec, 18, 2));
            BigDecimal acBal = parseOverpunch(str(acctRec, 20, 11), 2);
            BigDecimal acLastInt = parseOverpunch(str(acctRec, 31, 9), 2);
            String acStatus = str(acctRec, 40, 1);
            BigDecimal acYtdInt = parseOverpunch(str(acctRec, 41, 7), 2);
            String acName = str(acctRec, 48, 20);

            // R-12: Branch control break
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals(LOW_BRANCH)) {
                    rptout.write(formatTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt));
                    brCnt = 0;
                    brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                    brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
                }
                wsPrevBranch = acBranch;
            }

            // R-13: Per-account working variables (WS-RATE intentionally NOT reset)
            BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            int wsWdCnt = 0;
            BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            char wsFlag = ' ';
            int wsLastDay = wsStartDay;

            // R-17: Orphan transactions (TX-NO < AC-NO)
            while (txnRec != null && Long.parseLong(str(txnRec, 0, 8)) < acNo) {
                wsRejSeq = writeReject(rejout, wsRejSeq, "E1", txnRec);
                txnRec = txnin.readNext();
            }

            // R-18, R-19, R-20: Matching transactions (TX-NO == AC-NO)
            while (txnRec != null && Long.parseLong(str(txnRec, 0, 8)) == acNo) {
                String txAmtStr = str(txnRec, 17, 9);
                int txDate = Integer.parseInt(str(txnRec, 8, 8));
                String txCode = str(txnRec, 16, 1);

                if (!isAllDigits(txAmtStr)) {
                    wsRejSeq = writeReject(rejout, wsRejSeq, "E2", txnRec);
                } else if (txDate < wsStartDate || txDate > prmRunDate) {
                    wsRejSeq = writeReject(rejout, wsRejSeq, "E4", txnRec);
                } else if ("C".equals(acStatus)) {
                    wsRejSeq = writeReject(rejout, wsRejSeq, "E5", txnRec);
                } else {
                    BigDecimal txAmt = parseUnsignedDecimal(txAmtStr, 2);

                    // R-19: Accumulate balance-days BEFORE evaluating TX-CODE
                    int txYyyy = txDate / 10000;
                    int txMm = (txDate / 100) % 100;
                    int txDd = txDate % 100;
                    int wsTxnDay = dayNumber(txYyyy, txMm, txDd);
                    int wsDays = wsTxnDay - wsLastDay;
                    wsAccum = truncate(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
                    wsLastDay = wsTxnDay;

                    // R-20: Apply transaction code
                    switch (txCode) {
                        case "D": {
                            BigDecimal nextBal = acBal.add(txAmt);
                            if (nextBal.abs().compareTo(LIMIT_BAL) >= 0) {
                                wsRejSeq = writeReject(rejout, wsRejSeq, "E6", txnRec);
                            } else {
                                acBal = nextBal.setScale(2, RoundingMode.DOWN);
                            }
                            break;
                        }
                        case "W": {
                            acBal = truncate(acBal.subtract(txAmt), 9, 2);
                            wsWdCnt = (wsWdCnt + 1) % 10;
                            break;
                        }
                        case "R": {
                            acBal = truncate(acBal.add(txAmt), 9, 2);
                            wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                            break;
                        }
                        case "F": {
                            acBal = truncate(acBal.subtract(txAmt), 9, 2);
                            break;
                        }
                        default: {
                            wsRejSeq = writeReject(rejout, wsRejSeq, "E3", txnRec);
                            break;
                        }
                    }
                }

                txnRec = txnin.readNext();
            }

            // R-14: Reset YTD interest in January (even if closed)
            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            }

            // R-15: Skip interest and fees for closed accounts
            if (!"C".equals(acStatus)) {
                // R-23: Remaining days accumulation
                int remDays = wsRunDay - wsLastDay + 1;
                wsAccum = truncate(wsAccum.add(acBal.multiply(BigDecimal.valueOf(remDays))), 12, 2);

                // R-24: Hold accounts skip interest/tax calculation & posting, but still run fees
                if (!"H".equals(acStatus)) {
                    if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                        // R-25: Negative accum -> overdraft interest
                        wsInt = truncate(
                            wsAccum.multiply(OVERDRAFT_RATE)
                                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                            7, 2
                        );
                    } else {
                        // R-26: Average balance and rate lookup
                        int periodDays = wsRunDay - wsStartDay + 1;
                        BigDecimal wsAvg = truncate(
                            wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP),
                            9, 0
                        );
                        long avgVal = wsAvg.longValue();
                        for (int i = 0; i < rateCnt; i++) {
                            if (rates[i].type.equals(acType) && avgVal >= rates[i].min) {
                                wsRate = rates[i].rate;
                            }
                        }

                        // R-27: Loyalty bonus (Century Window)
                        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                        int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                        int wsAge = wsRunDay - wsOpenDay;
                        if ("SV".equals(acType) && wsAge > 1095) {
                            wsRate = truncate(wsRate.add(LOYALTY_BONUS), 1, 4);
                        }

                        // R-28: Daily rate, interest, tax
                        BigDecimal wsDaily = truncate(
                            wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN),
                            1, 8
                        );
                        wsInt = truncate(
                            wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                            7, 2
                        );
                        wsTax = truncate(
                            wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN),
                            5, 1
                        );
                        if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                        }
                    }

                    // R-29: Post interest
                    acBal = truncate(acBal.add(wsInt).subtract(wsTax), 9, 2);
                    acLastInt = truncate(wsInt, 7, 2);
                    BigDecimal nextYtd = acYtdInt.add(wsInt);
                    if (nextYtd.abs().compareTo(LIMIT_YTD) >= 0) {
                        wsFlag = '*';
                    } else {
                        acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
                    }
                }

                // R-30: Checking minimum balance fee
                if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(MIN_BAL) < 0) {
                    wsFee = BASE_FEE;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = truncate(acBal.abs(), 5, 2);
                    }
                    acBal = truncate(acBal.subtract(wsFee), 9, 2);
                }

                // R-31: Savings excess withdrawal fee
                if ("SV".equals(acType) && wsWdCnt > 6) {
                    wsExcFee = truncate(
                        BigDecimal.valueOf(wsWdCnt - 6).multiply(EXCESS_WD_FEE),
                        3, 2
                    );
                    acBal = truncate(acBal.subtract(wsExcFee), 9, 2);
                }
            }

            // R-33: Write ACCTOUT
            byte[] outAcct = Arrays.copyOf(acctRec, 80);
            putAscii(outAcct, 20, formatOverpunch(acBal, 9, 2));
            putAscii(outAcct, 31, formatOverpunch(acLastInt, 7, 2));
            putAscii(outAcct, 41, formatOverpunch(acYtdInt, 5, 2));
            acctout.write(outAcct);

            // R-32: Combine fees for report
            BigDecimal rptFee = truncate(wsFee.add(wsExcFee), 5, 2);

            // R-34: Write RPTOUT detail and accumulate totals
            rptout.write(formatDetail(
                str(acctRec, 0, 8),
                acName.substring(0, Math.min(12, acName.length())),
                acBal,
                wsInt,
                wsTax,
                rptFee,
                wsRate,
                wsFlag
            ));

            brCnt++;
            brBal = truncate(brBal.add(acBal), 11, 2);
            brInt = truncate(brInt.add(wsInt), 9, 2);

            gtCnt++;
            gtBal = truncate(gtBal.add(acBal), 11, 2);
            gtInt = truncate(gtInt.add(wsInt), 9, 2);

            acctRec = acctin.readNext();
        }

        // R-16: Remaining orphan transactions after EOF of ACCTIN
        while (txnRec != null) {
            wsRejSeq = writeReject(rejout, wsRejSeq, "E1", txnRec);
            txnRec = txnin.readNext();
        }

        // R-16: Final BRANCH total (even if ACCTIN was empty, wsPrevBranch is LOW_BRANCH)
        rptout.write(formatTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt));
        // R-16: Final TOTAL row
        rptout.write(formatTotal("TOTAL   ", "    ", gtCnt, gtBal, gtInt));

        acctout.close();
        rejout.close();
        rptout.close();
        return 0;
    }

    private static int writeReject(RecordWriter rejout, int seq, String code, byte[] txnRec) {
        seq = (seq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        putAscii(rec, 0, String.format("%04d", seq));
        putAscii(rec, 4, code);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejout.write(rec);
        return seq;
    }

    private static byte[] formatDetail(
        String acNo,
        String name12,
        BigDecimal bal,
        BigDecimal interest,
        BigDecimal tax,
        BigDecimal fee,
        BigDecimal rate,
        char flag
    ) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(acNo);                              // 0..7 (8)
        sb.append(' ');                               // 8 (1)
        sb.append(padRight(name12, 12));              // 9..20 (12)
        sb.append(' ');                               // 21 (1)
        sb.append(editBal(bal));                      // 22..33 (12): Z,ZZZ,ZZ9.99-
        sb.append(' ');                               // 34 (1)
        sb.append(editInt(interest));                 // 35..45 (11): ZZ,ZZ9.99CR
        sb.append(' ');                               // 46 (1)
        sb.append(editTax(tax));                      // 47..53 (7): Z,ZZ9.9 BWZ
        sb.append(' ');                               // 54 (1)
        sb.append(editFee(fee));                      // 55..60 (6): ZZ9.99 BWZ
        sb.append(' ');                               // 61 (1)
        sb.append(editRate(rate));                    // 62..67 (6): 9.9(4)
        sb.append(' ');                               // 68 (1)
        sb.append(flag);                              // 69 (1)
        sb.append("                   ");             // 71..89 (19 spaces)
        return sb.toString().getBytes(StandardCharsets.ISO_8859_1);
    }

    private static byte[] formatTotal(
        String label8,
        String branch4,
        long cnt,
        BigDecimal bal,
        BigDecimal interest
    ) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(label8, 8));               // 0..7 (8)
        sb.append(' ');                               // 8 (1)
        sb.append(branch4);                           // 9..12 (4)
        sb.append(' ');                               // 13 (1)
        sb.append(editCnt(cnt));                      // 14..19 (6): ZZ,ZZ9
        sb.append(' ');                               // 20 (1)
        sb.append(editTotBal(bal));                   // 21..38 (18): $$,$$$,$$$,$$9.99-
        sb.append(' ');                               // 39 (1)
        sb.append(editTotInt(interest));              // 40..55 (16): -,---,---,--9.99
        sb.append("                                  "); // 56..89 (34 spaces)
        return sb.toString().getBytes(StandardCharsets.ISO_8859_1);
    }

    // Z,ZZZ,ZZ9.99- (12 chars)
    private static String editBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = editWithCommas(val.abs(), 7, 2, ' ');
        return num + (neg ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String editInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String num = editWithCommas(val.abs(), 5, 2, ' ');
        return num + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String editTax(BigDecimal val) {
        if (val.signum() == 0) {
            return "       ";
        }
        return editWithCommas(val.abs(), 4, 1, ' ');
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String editFee(BigDecimal val) {
        if (val.signum() == 0) {
            return "      ";
        }
        return editWithCommas(val.abs(), 3, 2, ' ');
    }

    // 9.9(4) (6 chars)
    private static String editRate(BigDecimal val) {
        String s = val.abs().setScale(4, RoundingMode.DOWN).toPlainString();
        return s;
    }

    // ZZ,ZZ9 (6 chars)
    private static String editCnt(long cnt) {
        return editWithCommas(BigDecimal.valueOf(Math.abs(cnt)), 5, 0, ' ');
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String editTotBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String s = editWithCommas(val.abs(), 11, 2, ' ');
        int firstNonSpace = 0;
        while (firstNonSpace < s.length() && s.charAt(firstNonSpace) == ' ') {
            firstNonSpace++;
        }
        char[] arr = s.toCharArray();
        if (firstNonSpace > 0) {
            arr[firstNonSpace - 1] = '$';
        }
        return new String(arr) + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (16 chars)
    private static String editTotInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String s = "  " + editWithCommas(val.abs(), 9, 2, ' ');
        if (neg) {
            int firstNonSpace = 0;
            while (firstNonSpace < s.length() && s.charAt(firstNonSpace) == ' ') {
                firstNonSpace++;
            }
            if (firstNonSpace > 0) {
                char[] chars = s.toCharArray();
                chars[firstNonSpace - 1] = '-';
                return new String(chars);
            }
        }
        return s;
    }

    private static String editWithCommas(BigDecimal absVal, int intDigits, int scale, char pad) {
        String raw = absVal.setScale(scale, RoundingMode.DOWN).unscaledValue().toString();
        int totalDigits = intDigits + scale;
        if (raw.length() > totalDigits) {
            raw = raw.substring(raw.length() - totalDigits);
        } else {
            raw = "0".repeat(totalDigits - raw.length()) + raw;
        }

        String intPart = raw.substring(0, intDigits);
        String fracPart = scale > 0 ? raw.substring(intDigits) : "";

        // Build right-to-left with commas every 3 digits
        StringBuilder intWithCommas = new StringBuilder();
        for (int i = 0; i < intDigits; i++) {
            int fromRight = intDigits - 1 - i;
            intWithCommas.append(intPart.charAt(i));
            if (fromRight > 0 && fromRight % 3 == 0) {
                intWithCommas.append(',');
            }
        }

        // Suppress leading zeros and commas before the first non-zero digit (keep last integer digit)
        char[] arr = intWithCommas.toString().toCharArray();
        for (int i = 0; i < arr.length - 1; i++) {
            if (arr[i] == '0' || arr[i] == ',') {
                arr[i] = pad;
            } else {
                break;
            }
        }

        if (scale > 0) {
            return new String(arr) + "." + fracPart;
        }
        return new String(arr);
    }

    private static String editFloatingPrefix(BigDecimal absVal, int intDigits, int scale, char prefix) {
        String s = editWithCommas(absVal, intDigits, scale, ' ');
        // For PIC $$,$$$,$$$,$$9.99-, total digits = 11 + 2 = 13, total chars with $ = 18
        // s has 11 digits + 3 commas + 1 dot + 2 frac = 17 chars
        String full = " " + s;
        int firstNonSpace = 0;
        while (firstNonSpace < full.length() && full.charAt(firstNonSpace) == ' ') {
            firstNonSpace++;
        }
        char[] arr = full.toCharArray();
        if (firstNonSpace > 0) {
            arr[firstNonSpace - 1] = prefix;
        }
        return new String(arr);
    }

    private static BigDecimal truncate(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        BigDecimal modulus = BigDecimal.TEN.pow(intDigits);
        return scaled.remainder(modulus).setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseOverpunch(String s, int scale) {
        char last = s.charAt(s.length() - 1);
        String prefix = s.substring(0, s.length() - 1);
        boolean neg = false;
        char digit = last;

        if (last == '{') {
            digit = '0';
        } else if (last >= 'A' && last <= 'I') {
            digit = (char) ('1' + (last - 'A'));
        } else if (last == '}') {
            neg = true;
            digit = '0';
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            digit = (char) ('1' + (last - 'J'));
        }

        BigDecimal val = new BigDecimal(prefix + digit).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatOverpunch(BigDecimal val, int intDigits, int scale) {
        BigDecimal t = truncate(val, intDigits, scale);
        boolean neg = t.signum() < 0;
        String raw = t.abs().unscaledValue().toString();
        int totalDigits = intDigits + scale;
        if (raw.length() > totalDigits) {
            raw = raw.substring(raw.length() - totalDigits);
        } else {
            raw = "0".repeat(totalDigits - raw.length()) + raw;
        }
        int lastDigit = raw.charAt(raw.length() - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        return raw.substring(0, raw.length() - 1) + over;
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

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm] + dd;
        if (rem == 0 && mm < 3) {
            dayno--;
        }
        return dayno;
    }

    private static String str(byte[] buf, int offset, int len) {
        return new String(buf, offset, len, StandardCharsets.ISO_8859_1);
    }

    private static void putAscii(byte[] buf, int offset, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(b, 0, buf, offset, b.length);
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        return s + " ".repeat(len - s.length());
    }
}
