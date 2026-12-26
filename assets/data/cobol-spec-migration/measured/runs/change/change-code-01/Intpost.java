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
    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;
    private static final int REJ_LEN = 50;
    private static final int RPT_LEN = 90;

    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final String LOW_VALUES = "\0\0\0\0";

    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal CK_MIN_BAL = new BigDecimal("1000");
    private static final BigDecimal EXC_FEE_RATE = new BigDecimal("3.00");
    private static final BigDecimal ONE = BigDecimal.ONE;

    private record RateEntry(String type, long min, BigDecimal rate) {}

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

    private final List<RateEntry> rates = new ArrayList<>(12);
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;

    private long wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES;
    private BigDecimal wsRate = BigDecimal.ZERO.setScale(4, RoundingMode.DOWN);
    private int wsRejSeq = 0;

    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    private final StringBuilder acctOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    private byte[] curTxn;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(12);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        RecordReader parmReader = new RecordReader(dir.resolve("PARMIN"), PARM_LEN);
        RecordReader rateReader = new RecordReader(dir.resolve("RATEIN"), RATE_LEN);
        RecordReader acctReader = new RecordReader(dir.resolve("ACCTIN"), ACCT_LEN);
        RecordReader txnReader = new RecordReader(dir.resolve("TXNIN"), TXN_LEN);

        byte[] parmRec = parmReader.readNext();
        if (parmRec == null) {
            writeOutputs(dir);
            return 12;
        }

        String parmStr = toStr(parmRec);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
        prmMm = Integer.parseInt(parmStr.substring(4, 6));
        prmDd = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.charAt(8);

        byte[] rateRec;
        while ((rateRec = rateReader.readNext()) != null) {
            if (rates.size() < 12) {
                String rs = toStr(rateRec);
                String type = rs.substring(0, 2);
                long min = Long.parseLong(rs.substring(2, 11));
                BigDecimal rate = new BigDecimal(rs.substring(11, 16)).movePointLeft(4);
                rates.add(new RateEntry(type, min, rate));
            }
        }

        int[] runDayRes = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayRes[0];
        wsYearDays = (runDayRes[1] == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        byte[] acctRec = acctReader.readNext();
        curTxn = txnReader.readNext();

        while (acctRec != null) {
            String acStr = toStr(acctRec);
            long acNo = Long.parseLong(acStr.substring(0, 8));
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acNo);
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;

            String acType = acStr.substring(8, 10);
            String acBranch = acStr.substring(10, 14);
            int acOpenYy = Integer.parseInt(acStr.substring(14, 16));
            int acOpenMm = Integer.parseInt(acStr.substring(16, 18));
            int acOpenDd = Integer.parseInt(acStr.substring(18, 20));
            BigDecimal acBal = parseSigned(acStr.substring(20, 31), 2);
            BigDecimal acLastInt = parseSigned(acStr.substring(31, 40), 2);
            char acStatus = acStr.charAt(40);
            BigDecimal acYtdInt = parseSigned(acStr.substring(41, 48), 2);
            String acName = acStr.substring(48, 68);
            String acFiller = acStr.substring(68, 80);

            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals(LOW_VALUES)) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }

            BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            int wsWdCnt = 0;
            BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            char wsFlag = ' ';
            int wsLastDay = wsStartDay;

            // Orphan txns < acNo
            while (curTxn != null) {
                long txNo = Long.parseLong(toStr(curTxn).substring(0, 8));
                if (txNo >= acNo) break;
                writeReject("E1", curTxn);
                curTxn = txnReader.readNext();
            }

            // Matching txns == acNo
            while (curTxn != null) {
                String txStr = toStr(curTxn);
                long txNo = Long.parseLong(txStr.substring(0, 8));
                if (txNo != acNo) break;

                String txAmtStr = txStr.substring(17, 26);
                String txRejCode = "  ";
                if (!isAllDigits(txAmtStr)) {
                    txRejCode = "E2";
                } else {
                    int txDate = Integer.parseInt(txStr.substring(8, 16));
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        txRejCode = "E4";
                    } else if (acStatus == 'C') {
                        txRejCode = "E5";
                    } else {
                        int txYyyy = txDate / 10000;
                        int txMm = (txDate / 100) % 100;
                        int txDd = txDate % 100;
                        int wsTxnDay = dayNumber(txYyyy, txMm, txDd)[0];
                        int wsDays = wsTxnDay - wsLastDay;
                        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
                        wsLastDay = wsTxnDay;

                        BigDecimal txAmt = new BigDecimal(txAmtStr).movePointLeft(2);
                        char txCode = txStr.charAt(16);
                        switch (txCode) {
                            case 'D': {
                                BigDecimal nextBal = acBal.add(txAmt);
                                if (nextBal.abs().compareTo(MAX_AC_BAL) > 0) {
                                    txRejCode = "E6";
                                } else {
                                    acBal = nextBal;
                                }
                                break;
                            }
                            case 'W':
                                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                                wsWdCnt = (wsWdCnt + 1) % 100;
                                break;
                            case 'R':
                                acBal = truncSigned(acBal.add(txAmt), 9, 2);
                                wsWdCnt = (wsWdCnt + 99) % 100;
                                break;
                            case 'F':
                                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                                break;
                            default:
                                txRejCode = "E3";
                                break;
                        }
                    }
                }

                if (!txRejCode.equals("  ")) {
                    writeReject(txRejCode, curTxn);
                }
                curTxn = txnReader.readNext();
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            }

            if (acStatus != 'C') {
                // 4000-INTEREST
                int wsDays = wsRunDay - wsLastDay + 1;
                wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

                if (acStatus != 'H') {
                    if (wsAccum.signum() < 0) {
                        wsInt = truncSigned(
                            wsAccum.multiply(OVERDRAFT_RATE).divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                            7, 2
                        );
                    } else {
                        int periodDays = wsRunDay - wsStartDay + 1;
                        BigDecimal wsAvg = truncSigned(
                            wsAccum.divide(BigDecimal.valueOf(periodDays), 0, RoundingMode.HALF_UP),
                            9, 0
                        );
                        for (RateEntry re : rates) {
                            if (re.type().equals(acType) && wsAvg.compareTo(BigDecimal.valueOf(re.min())) >= 0) {
                                wsRate = re.rate();
                            }
                        }
                        int openYyyy = acOpenYy < 50 ? 2000 + acOpenYy : 1900 + acOpenYy;
                        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
                        int wsAge = wsRunDay - openDay;
                        if (acType.equals("SV") && wsAge > 1095) {
                            wsRate = truncUnsigned(wsRate.add(LOYALTY_BONUS), 1, 4);
                        }
                        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                        wsInt = truncSigned(
                            wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                            7, 2
                        );
                        wsTax = truncUnsigned(
                            wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN).abs(),
                            5, 1
                        );
                        if (wsTax.compareTo(ONE) < 0) {
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                        }
                    }

                    // 4000-POST
                    acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
                    acLastInt = wsInt;
                    BigDecimal nextYtd = acYtdInt.add(wsInt);
                    if (nextYtd.abs().compareTo(MAX_YTD_INT) > 0) {
                        wsFlag = '*';
                    } else {
                        acYtdInt = nextYtd;
                    }
                }

                // 5000-FEES
                if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(CK_MIN_BAL) < 0) {
                    wsFee = CK_FEE;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = truncUnsigned(acBal.abs(), 5, 2);
                    }
                    acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
                }
                if (acType.equals("SV") && wsWdCnt > 8) {
                    wsExcFee = truncUnsigned(
                        BigDecimal.valueOf(wsWdCnt - 8).multiply(EXC_FEE_RATE),
                        3, 2
                    );
                    acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
                }
            }

            // 2000-WRITE
            StringBuilder newRec = new StringBuilder(ACCT_LEN);
            newRec.append(padZero(acNo, 8));
            newRec.append(acType);
            newRec.append(acBranch);
            newRec.append(padZero(acOpenYy, 2));
            newRec.append(padZero(acOpenMm, 2));
            newRec.append(padZero(acOpenDd, 2));
            newRec.append(formatSigned(acBal, 9, 2));
            newRec.append(formatSigned(acLastInt, 7, 2));
            newRec.append(acStatus);
            newRec.append(formatSigned(acYtdInt, 5, 2));
            newRec.append(acName);
            newRec.append(acFiller);
            acctOut.append(newRec);

            BigDecimal totalFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);
            writeDetail(acNo, acName.substring(0, 12), acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);

            brCnt = (brCnt + 1) % 1000;
            gtCnt = (gtCnt + 1) % 100000;
            brBal = truncSigned(brBal.add(acBal), 11, 2);
            gtBal = truncSigned(gtBal.add(acBal), 11, 2);
            brInt = truncSigned(brInt.add(wsInt), 9, 2);
            gtInt = truncSigned(gtInt.add(wsInt), 9, 2);

            acctRec = acctReader.readNext();
        }

        while (curTxn != null) {
            writeReject("E1", curTxn);
            curTxn = txnReader.readNext();
        }

        writeBranchTotal();
        writeTotal("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return 0;
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeDetail(long acNo, String name12, BigDecimal bal, BigDecimal interest,
                             BigDecimal tax, BigDecimal fee, BigDecimal rate, char flag) {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(padZero(acNo, 8)).append(' ');
        sb.append(name12).append(' ');
        sb.append(formatRdBal(bal)).append(' ');
        sb.append(formatRdInt(interest)).append(' ');
        sb.append(formatRdTax(tax)).append(' ');
        sb.append(formatRdFee(fee)).append(' ');
        sb.append(formatRdRate(rate)).append(' ');
        sb.append(flag);
        while (sb.length() < RPT_LEN) sb.append(' ');
        rptOut.append(sb, 0, RPT_LEN);
    }

    private void writeTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal interest) {
        StringBuilder sb = new StringBuilder(RPT_LEN);
        sb.append(text).append(' ');
        sb.append(branch).append(' ');
        sb.append(formatRlCnt(cnt)).append(' ');
        sb.append(formatRlBal(bal)).append(' ');
        sb.append(formatRlInt(interest));
        while (sb.length() < RPT_LEN) sb.append(' ');
        rptOut.append(sb, 0, RPT_LEN);
    }

    private void writeReject(String code, byte[] txnRec) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        rejOut.append(padZero(wsRejSeq, 4));
        rejOut.append(code);
        rejOut.append(toStr(txnRec));
        rejOut.append("    ");
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return new int[]{dayno, rem};
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static BigDecimal parseSigned(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        char digit;
        if (last >= '0' && last <= '9') {
            digit = last;
        } else if (last == '{') {
            digit = '0';
        } else if (last >= 'A' && last <= 'I') {
            digit = (char) ('1' + (last - 'A'));
        } else if (last == '}') {
            neg = true;
            digit = '0';
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            digit = (char) ('1' + (last - 'J'));
        } else {
            digit = '0';
        }
        String digits = s.substring(0, len - 1) + digit;
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatSigned(BigDecimal val, int intDigits, int scale) {
        boolean neg = val.signum() < 0;
        String digits = unscaledTrunc(val.abs(), intDigits + scale, scale);
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        char overpunch;
        if (!neg) {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        } else {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        }
        return digits.substring(0, digits.length() - 1) + overpunch;
    }

    private static BigDecimal truncSigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.setScale(scale, RoundingMode.DOWN);
        long mod = pow10(intDigits + scale);
        boolean neg = scaled.signum() < 0;
        long unscaled = scaled.abs().movePointRight(scale).longValue() % mod;
        BigDecimal res = BigDecimal.valueOf(unscaled).movePointLeft(scale);
        return neg && unscaled != 0 ? res.negate() : res;
    }

    private static BigDecimal truncUnsigned(BigDecimal val, int intDigits, int scale) {
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN);
        long mod = pow10(intDigits + scale);
        long unscaled = scaled.movePointRight(scale).longValue() % mod;
        return BigDecimal.valueOf(unscaled).movePointLeft(scale);
    }

    private static String unscaledTrunc(BigDecimal absVal, int totalDigits, int scale) {
        String s = absVal.setScale(scale, RoundingMode.DOWN).unscaledValue().toString();
        if (s.length() > totalDigits) {
            s = s.substring(s.length() - totalDigits);
        }
        while (s.length() < totalDigits) {
            s = "0" + s;
        }
        return s;
    }

    private static long pow10(int n) {
        long p = 1;
        for (int i = 0; i < n; i++) p *= 10;
        return p;
    }

    private static String padZero(long v, int width) {
        String s = Long.toString(Math.abs(v));
        if (s.length() > width) s = s.substring(s.length() - width);
        return "0".repeat(width - s.length()) + s;
    }

    // Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatRdBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = unscaledTrunc(val.abs(), 9, 2);
        String body = suppressWithCommas(d.substring(0, 7), "Z,ZZZ,ZZ9") + "." + d.substring(7);
        return body + (neg ? "-" : " ");
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = unscaledTrunc(val.abs(), 7, 2);
        String body = suppressWithCommas(d.substring(0, 5), "ZZ,ZZ9") + "." + d.substring(5);
        return body + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatRdTax(BigDecimal val) {
        String d = unscaledTrunc(val.abs(), 5, 1);
        if (d.equals("00000")) return "       ";
        return suppressWithCommas(d.substring(0, 4), "Z,ZZ9") + "." + d.substring(4);
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatRdFee(BigDecimal val) {
        String d = unscaledTrunc(val.abs(), 5, 2);
        if (d.equals("00000")) return "      ";
        return suppressWithCommas(d.substring(0, 3), "ZZ9") + "." + d.substring(3);
    }

    // 9.9(4) (6 chars)
    private static String formatRdRate(BigDecimal val) {
        String d = unscaledTrunc(val.abs(), 5, 4);
        return d.charAt(0) + "." + d.substring(1);
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        String d = padZero(cnt, 5);
        return suppressWithCommas(d, "ZZ,ZZ9");
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = unscaledTrunc(val.abs(), 13, 2);
        String num = floatingPrefix(d.substring(0, 11), "$$,$$$,$$$,$$9", '$');
        return num + "." + d.substring(11) + (neg ? "-" : " ");
    }

    // -,---,---,--9.99 (15 chars)
    private static String formatRlInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        String d = unscaledTrunc(val.abs(), 11, 2);
        String num = floatingPrefix("0" + d.substring(0, 9), "-,---,---,--9", neg ? '-' : ' ');
        return num + "." + d.substring(9);
    }

    private static String suppressWithCommas(String digits, String pic) {
        StringBuilder out = new StringBuilder(pic.length());
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pic.length(); i++) {
            char p = pic.charAt(i);
            if (p == ',') {
                out.append(started ? ',' : ' ');
            } else if (p == '9') {
                started = true;
                out.append(digits.charAt(di++));
            } else { // Z
                char c = digits.charAt(di++);
                if (!started && c == '0') {
                    out.append(' ');
                } else {
                    started = true;
                    out.append(c);
                }
            }
        }
        return out.toString();
    }

    private static String floatingPrefix(String digits, String pic, char sym) {
        StringBuilder out = new StringBuilder(pic.length());
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pic.length(); i++) {
            char p = pic.charAt(i);
            if (p == ',') {
                out.append(started ? ',' : ' ');
            } else if (p == '9') {
                if (!started && out.length() > 0) {
                    int pos = out.length() - 1;
                    while (pos >= 0 && out.charAt(pos) == ',') pos--;
                    if (pos >= 0) out.setCharAt(pos, sym);
                }
                started = true;
                out.append(digits.charAt(di++));
            } else {
                char c = digits.charAt(di++);
                if (!started && c == '0') {
                    out.append(' ');
                } else {
                    if (!started && out.length() > 0) {
                        int pos = out.length() - 1;
                        while (pos >= 0 && out.charAt(pos) == ',') pos--;
                        if (pos >= 0) out.setCharAt(pos, sym);
                    }
                    started = true;
                    out.append(c);
                }
            }
        }
        return out.toString();
    }

    private static String toStr(byte[] b) {
        return new String(b, StandardCharsets.ISO_8859_1);
    }
}
