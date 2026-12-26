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

    private static final BigDecimal BD_0_18 = new BigDecimal("0.18");
    private static final BigDecimal BD_0_154 = new BigDecimal("0.154");
    private static final BigDecimal BD_0_0015 = new BigDecimal("0.0015");
    private static final BigDecimal BD_1000 = new BigDecimal("1000.00");
    private static final BigDecimal BD_7_50 = new BigDecimal("7.50");
    private static final BigDecimal BD_3_00 = new BigDecimal("3.00");
    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_AC_YTD = new BigDecimal("99999.99");

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    private static final class RateEntry {
        String type;
        long min;
        BigDecimal rate; // scale 4
    }

    private final Path dir;
    private byte[] parmBytes;
    private byte[] rateBytes;
    private byte[] acctBytes;
    private byte[] txnBytes;

    private int acctPos = 0;
    private int txnPos = 0;

    private final StringBuilder acctOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    private final RateEntry[] rates = new RateEntry[12];
    private int rateCnt = 0;

    // Parameters
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;

    // Account state
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";

    private long acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;
    private String acFiller;

    // Work areas
    private int wsLastDay;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000"); // persists across accounts!
    private BigDecimal wsAccum;
    private BigDecimal wsInt;
    private BigDecimal wsTax;
    private BigDecimal wsFee;
    private BigDecimal wsExcFee;
    private char wsFlag;
    private int wsRejSeq = 0;

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    public Intpost(Path dir) {
        this.dir = dir;
    }

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        int rc = new Intpost(dir).run();
        System.exit(rc);
    }

    private int run() throws IOException {
        parmBytes = Files.readAllBytes(dir.resolve("PARMIN"));
        rateBytes = Files.readAllBytes(dir.resolve("RATEIN"));
        acctBytes = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnBytes = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmBytes.length < PARM_LEN) {
            writeOutputs();
            return 12;
        }

        String parmRec = slice(parmBytes, 0, PARM_LEN);
        prmRunDate = Integer.parseInt(parmRec.substring(0, 8));
        prmYyyy = Integer.parseInt(parmRec.substring(0, 4));
        prmMm = Integer.parseInt(parmRec.substring(4, 6));
        prmDd = Integer.parseInt(parmRec.substring(6, 8));
        prmFeeSw = parmRec.charAt(8);

        loadRates();

        int[] runDayInfo = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runDayInfo[0];
        wsYearDays = (runDayInfo[1] == 0) ? 366 : 365;

        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        boolean hasAcct = hasNextAcct();
        boolean hasTxn = hasNextTxn();

        String curTxnRec = hasTxn ? readTxn() : null;
        while (hasAcct) {
            String curAcctRec = readAcct();
            parseAcct(curAcctRec);

            if (acNo <= wsPrevNo) {
                writeOutputs();
                return 16;
            }
            wsPrevNo = acNo;

            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\0\0\0\0")) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }

            wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsWdCnt = 0;
            wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (curTxnRec != null && Long.parseLong(curTxnRec.substring(0, 8)) < acNo) {
                writeReject("E1", curTxnRec);
                curTxnRec = hasNextTxn() ? readTxn() : null;
            }

            while (curTxnRec != null && Long.parseLong(curTxnRec.substring(0, 8)) == acNo) {
                processTxn(curTxnRec);
                curTxnRec = hasNextTxn() ? readTxn() : null;
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            }

            if (acStatus != 'C') {
                computeInterest();
                computeFees();
            }

            writeAccountAndDetail();
            hasAcct = hasNextAcct();
        }

        while (curTxnRec != null) {
            writeReject("E1", curTxnRec);
            curTxnRec = hasNextTxn() ? readTxn() : null;
        }

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs();
        return 0;
    }

    private void loadRates() {
        int pos = 0;
        while (pos + RATE_LEN <= rateBytes.length && rateCnt < 12) {
            String rec = slice(rateBytes, pos, RATE_LEN);
            pos += RATE_LEN;
            RateEntry e = new RateEntry();
            e.type = rec.substring(0, 2);
            e.min = Long.parseLong(rec.substring(2, 11));
            e.rate = new BigDecimal(rec.substring(11, 16)).movePointLeft(4);
            rates[rateCnt++] = e;
        }
    }

    private boolean hasNextAcct() {
        return acctPos + ACCT_LEN <= acctBytes.length;
    }

    private String readAcct() {
        String rec = slice(acctBytes, acctPos, ACCT_LEN);
        acctPos += ACCT_LEN;
        return rec;
    }

    private boolean hasNextTxn() {
        return txnPos + TXN_LEN <= txnBytes.length;
    }

    private String readTxn() {
        String rec = slice(txnBytes, txnPos, TXN_LEN);
        txnPos += TXN_LEN;
        return rec;
    }

    private void parseAcct(String rec) {
        acNo = Long.parseLong(rec.substring(0, 8));
        acType = rec.substring(8, 10);
        acBranch = rec.substring(10, 14);
        acOpenYy = Integer.parseInt(rec.substring(14, 16));
        acOpenMm = Integer.parseInt(rec.substring(16, 18));
        acOpenDd = Integer.parseInt(rec.substring(18, 20));
        acBal = parseSigned(rec.substring(20, 31), 2);
        acLastInt = parseSigned(rec.substring(31, 40), 2);
        acStatus = rec.charAt(40);
        acYtdInt = parseSigned(rec.substring(41, 48), 2);
        acName = rec.substring(48, 68);
        acFiller = rec.substring(68, 80);
    }

    private void processTxn(String rec) {
        String amtStr = rec.substring(17, 26);
        if (!isAllDigits(amtStr)) {
            writeReject("E2", rec);
            return;
        }
        int txDate = Integer.parseInt(rec.substring(8, 16));
        if (txDate < wsStartDate || txDate > prmRunDate) {
            writeReject("E4", rec);
            return;
        }
        if (acStatus == 'C') {
            writeReject("E5", rec);
            return;
        }

        int txY = txDate / 10000;
        int txM = (txDate / 100) % 100;
        int txD = txDate % 100;
        int wsTxnDay = dayNumber(txY, txM, txD)[0];
        int wsDays = modInt(wsTxnDay - wsLastDay, 3);
        wsAccum = truncPic(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);
        wsLastDay = wsTxnDay;

        char txCode = rec.charAt(16);
        BigDecimal txAmt = new BigDecimal(amtStr).movePointLeft(2);
        String rejCode = null;
        switch (txCode) {
            case 'D': {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_AC_BAL) > 0) {
                    rejCode = "E6";
                } else {
                    acBal = next.setScale(2, RoundingMode.DOWN);
                }
                break;
            }
            case 'W':
                acBal = truncPic(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 100;
                break;
            case 'R':
                acBal = truncPic(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 100;
                break;
            case 'F':
                acBal = truncPic(acBal.subtract(txAmt), 9, 2);
                break;
            default:
                rejCode = "E3";
                break;
        }
        if (rejCode != null) {
            writeReject(rejCode, rec);
        }
    }

    private void computeInterest() {
        int wsDays = modInt(wsRunDay - wsLastDay + 1, 3);
        wsAccum = truncPic(wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays))), 12, 2);

        if (acStatus == 'H') {
            return;
        }

        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            BigDecimal raw = wsAccum.multiply(BD_0_18)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
            wsInt = truncPic(raw, 7, 2);
        } else {
            int spanDays = modInt(wsRunDay - wsStartDay + 1, 3);
            BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(spanDays), 0, RoundingMode.HALF_UP);
            wsAvg = truncPic(wsAvg, 9, 0);
            long avgLong = wsAvg.longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (rates[i].type.equals(acType) && avgLong >= rates[i].min) {
                    wsRate = rates[i].rate;
                }
            }
            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd)[0];
            int wsAge = wsRunDay - wsOpenDay;
            if ("SV".equals(acType) && wsAge > 1095) {
                wsRate = truncPic(wsRate.add(BD_0_0015), 1, 4).abs();
            }
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsDaily = truncPic(wsDaily, 1, 8).abs();

            BigDecimal rawInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsInt = truncPic(rawInt, 7, 2);

            BigDecimal rawTax = wsInt.multiply(BD_0_154).setScale(1, RoundingMode.DOWN);
            wsTax = truncPic(rawTax, 5, 1).abs();
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            }
        }

        acBal = truncPic(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncPic(wsInt, 7, 2);
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_AC_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd.setScale(2, RoundingMode.DOWN);
        }
    }

    private void computeFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(BD_1000) < 0) {
            wsFee = BD_7_50;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncPic(acBal, 5, 2).abs();
            }
            acBal = truncPic(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 8) {
            wsExcFee = truncPic(BigDecimal.valueOf(wsWdCnt - 8).multiply(BD_3_00), 3, 2).abs();
            acBal = truncPic(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccountAndDetail() {
        StringBuilder acct = new StringBuilder(ACCT_LEN);
        acct.append(padZero(acNo, 8));
        acct.append(acType);
        acct.append(acBranch);
        acct.append(padZero(acOpenYy, 2));
        acct.append(padZero(acOpenMm, 2));
        acct.append(padZero(acOpenDd, 2));
        acct.append(formatSigned(acBal, 9, 2));
        acct.append(formatSigned(acLastInt, 7, 2));
        acct.append(acStatus);
        acct.append(formatSigned(acYtdInt, 5, 2));
        acct.append(acName);
        acct.append(acFiller);
        acctOut.append(acct);

        BigDecimal totalFee = truncPic(wsFee.add(wsExcFee), 5, 2).abs();

        StringBuilder rpt = new StringBuilder(RPT_LEN);
        rpt.append(padZero(acNo, 8));
        rpt.append(' ');
        rpt.append(acName, 0, 12);
        rpt.append(' ');
        rpt.append(formatRdBal(acBal));
        rpt.append(' ');
        rpt.append(formatRdInt(wsInt));
        rpt.append(' ');
        rpt.append(formatRdTax(wsTax));
        rpt.append(' ');
        rpt.append(formatRdFee(totalFee));
        rpt.append(' ');
        rpt.append(formatRdRate(wsRate));
        rpt.append(' ');
        rpt.append(wsFlag);
        rpt.append("                   ");
        rptOut.append(rpt);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncPic(brBal.add(acBal), 11, 2);
        gtBal = truncPic(gtBal.add(acBal), 11, 2);
        brInt = truncPic(brInt.add(wsInt), 9, 2);
        gtInt = truncPic(gtInt.add(wsInt), 9, 2);
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder rpt = new StringBuilder(RPT_LEN);
        rpt.append(padRight(text, 8));
        rpt.append(' ');
        rpt.append(padRight(branch, 4));
        rpt.append(' ');
        rpt.append(formatRlCnt(cnt));
        rpt.append(' ');
        rpt.append(formatRlBal(bal));
        rpt.append(' ');
        rpt.append(formatRlInt(intl));
        rpt.append("                                  ");
        rptOut.append(rpt);
    }

    private void writeReject(String code, String txnRec) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        rejOut.append(padZero(wsRejSeq, 4));
        rejOut.append(code);
        rejOut.append(txnRec);
        rejOut.append("    ");
    }

    private void writeOutputs() throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return new int[]{dayNo, rem};
    }

    private static int modInt(int v, int digits) {
        int mod = 1;
        for (int i = 0; i < digits; i++) mod *= 10;
        return Math.abs(v) % mod;
    }

    private static BigDecimal truncPic(BigDecimal v, int intDigits, int scale) {
        BigDecimal scaled = v.setScale(scale, RoundingMode.DOWN);
        boolean neg = scaled.signum() < 0;
        BigDecimal abs = scaled.abs();
        BigDecimal unscaled = abs.movePointRight(scale);
        BigDecimal mod = BigDecimal.TEN.pow(intDigits + scale);
        BigDecimal truncated = unscaled.remainder(mod).movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
        if (neg && truncated.signum() != 0) {
            return truncated.negate();
        }
        return truncated;
    }

    private static BigDecimal parseSigned(String s, int scale) {
        char last = s.charAt(s.length() - 1);
        int lastDigit = -1;
        boolean neg = false;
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
        String digits = s.substring(0, s.length() - 1) + (char) ('0' + lastDigit);
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return (neg && val.signum() != 0) ? val.negate() : val;
    }

    private static String formatSigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal t = truncPic(v, intDigits, scale);
        boolean neg = t.signum() < 0;
        String digits = t.abs().movePointRight(scale).toPlainString();
        digits = padZeroStr(digits, intDigits + scale);
        int lastDigit = digits.charAt(digits.length() - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        return digits.substring(0, digits.length() - 1) + over;
    }

    // Z,ZZZ,ZZ9.99- (12 chars)
    private static String formatRdBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = padZeroStr(v.abs().movePointRight(2).toPlainString(), 9);
        String body = formatPattern(d, "Z,ZZZ,ZZ9.99");
        return body + (neg ? '-' : ' ');
    }

    // ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = padZeroStr(v.abs().movePointRight(2).toPlainString(), 7);
        String body = formatPattern(d, "ZZ,ZZ9.99");
        return body + (neg ? "CR" : "  ");
    }

    // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatRdTax(BigDecimal v) {
        if (v.signum() == 0) {
            return "       ";
        }
        String d = padZeroStr(v.abs().movePointRight(1).toPlainString(), 5);
        return formatPattern(d, "Z,ZZ9.9");
    }

    // ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatRdFee(BigDecimal v) {
        if (v.signum() == 0) {
            return "      ";
        }
        String d = padZeroStr(v.abs().movePointRight(2).toPlainString(), 5);
        return formatPattern(d, "ZZ9.99");
    }

    // 9.9(4) (6 chars)
    private static String formatRdRate(BigDecimal v) {
        String d = padZeroStr(v.abs().movePointRight(4).toPlainString(), 5);
        return d.charAt(0) + "." + d.substring(1);
    }

    // ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        String d = padZeroStr(Integer.toString(cnt), 5);
        return formatPattern(d, "ZZ,ZZ9");
    }

    // $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = padZeroStr(v.abs().movePointRight(2).toPlainString(), 13);
        String body = formatFloat(d, "$$,$$$,$$$,$$9.99", '$');
        return body + (neg ? '-' : ' ');
    }

    // -,---,---,--9.99 (16 chars)
    private static String formatRlInt(BigDecimal v) {
        boolean neg = v.signum() < 0;
        String d = padZeroStr(v.abs().movePointRight(2).toPlainString(), 11);
        if (neg) {
            return formatFloat("0" + d, "-,---,---,--9.99", '-');
        }
        return "  " + formatPattern(d, "ZZZ,ZZZ,ZZ9.99");
    }

    private static String formatPattern(String digits, String pattern) {
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == 'Z') {
                char c = digits.charAt(di++);
                if (started || c != '0') {
                    started = true;
                    out[i] = c;
                } else {
                    out[i] = ' ';
                }
            } else if (p == '9') {
                started = true;
                out[i] = digits.charAt(di++);
            } else if (p == ',') {
                out[i] = started ? ',' : ' ';
            } else {
                out[i] = p;
            }
        }
        return new String(out);
    }

    private static String formatFloat(String digits, String pattern, char sym) {
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean started = false;
        int lastSuppressIdx = -1;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == sym) {
                char c = digits.charAt(di++);
                if (started || c != '0') {
                    if (!started && lastSuppressIdx >= 0) {
                        out[lastSuppressIdx] = sym;
                    }
                    started = true;
                    out[i] = c;
                } else {
                    out[i] = ' ';
                    lastSuppressIdx = i;
                }
            } else if (p == '9') {
                if (!started && lastSuppressIdx >= 0) {
                    out[lastSuppressIdx] = sym;
                }
                started = true;
                out[i] = digits.charAt(di++);
            } else if (p == ',') {
                if (started) {
                    out[i] = ',';
                } else {
                    out[i] = ' ';
                    lastSuppressIdx = i;
                }
            } else {
                out[i] = p;
            }
        }
        return new String(out);
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static String slice(byte[] data, int offset, int len) {
        return new String(data, offset, len, StandardCharsets.ISO_8859_1);
    }

    private static String padZero(long v, int len) {
        return padZeroStr(Long.toString(v), len);
    }

    private static String padZeroStr(String s, int len) {
        if (s.length() >= len) {
            return s.substring(s.length() - len);
        }
        char[] buf = new char[len];
        Arrays.fill(buf, 0, len - s.length(), '0');
        s.getChars(0, s.length(), buf, len - s.length());
        return new String(buf);
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        char[] buf = new char[len];
        s.getChars(0, s.length(), buf, 0);
        Arrays.fill(buf, s.length(), len, ' ');
        return new String(buf);
    }
}
