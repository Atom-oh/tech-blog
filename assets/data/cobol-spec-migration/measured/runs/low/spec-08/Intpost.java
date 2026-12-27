import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.DecimalFormat;
import java.text.DecimalFormatSymbols;
import java.util.Locale;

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

    private static final BigDecimal ZERO_2 = new BigDecimal("0.00");
    private static final BigDecimal ZERO_1 = new BigDecimal("0.0");
    private static final BigDecimal ZERO_4 = new BigDecimal("0.0000");
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal RATE_LOYALTY = new BigDecimal("0.0015");
    private static final BigDecimal RATE_TAX = new BigDecimal("0.154");
    private static final BigDecimal FEE_LOW_BAL = new BigDecimal("7.50");
    private static final BigDecimal FEE_EXC_WD = new BigDecimal("2.50");
    private static final BigDecimal MIN_BAL_CK = new BigDecimal("1000.00");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal ONE = BigDecimal.ONE;

    private static final DecimalFormatSymbols US_SYM = DecimalFormatSymbols.getInstance(Locale.US);

    private static class RateEntry {
        String type;
        long min;
        BigDecimal rate;
    }

    private final byte[] parmData;
    private final byte[] rateData;
    private final byte[] acctData;
    private final byte[] txnData;

    private final StringBuilder acctOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    private int acctPos = 0;
    private int txnPos = 0;
    private boolean acctEof = false;
    private boolean txnEof = false;

    private final RateEntry[] rateTable = new RateEntry[12];
    private int rateCnt = 0;

    private long prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    private long wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;

    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";

    private BigDecimal wsRate = ZERO_4; // NOT reset per account (matches COBOL)
    private BigDecimal wsAccum = ZERO_2;
    private int wsLastDay = 0;
    private int wsWdCnt = 0;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = ZERO_1;
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private char wsFlag = ' ';
    private int wsRejSeq = 0;

    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Current account fields
    private String curAcctRec;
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

    // Current txn fields
    private String curTxnRec;
    private long txNo;
    private long txDate;
    private char txCode;
    private String txAmtRaw;
    private BigDecimal txAmt;

    private Intpost(Path dir) throws IOException {
        this.parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        this.rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        this.acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        this.txnData = Files.readAllBytes(dir.resolve("TXNIN"));
    }

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        Intpost app = new Intpost(dir);
        int rc = app.run();
        Files.write(dir.resolve("ACCTOUT"), app.acctOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), app.rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), app.rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        System.exit(rc);
    }

    private int run() {
        // 1000-INIT
        if (parmData.length < PARM_LEN) {
            return 12;
        }
        String parm = new String(parmData, 0, PARM_LEN, StandardCharsets.ISO_8859_1);
        prmRunDate = Long.parseLong(parm.substring(0, 8));
        prmYyyy = Integer.parseInt(parm.substring(0, 4));
        prmMm = Integer.parseInt(parm.substring(4, 6));
        prmDd = Integer.parseInt(parm.substring(6, 8));
        prmFeeSw = parm.charAt(8);

        // 1100-LOAD-RATE
        int ratePos = 0;
        while (ratePos + RATE_LEN <= rateData.length) {
            String rec = new String(rateData, ratePos, RATE_LEN, StandardCharsets.ISO_8859_1);
            ratePos += RATE_LEN;
            if (rateCnt < 12) {
                RateEntry e = new RateEntry();
                e.type = rec.substring(0, 2);
                e.min = Long.parseLong(rec.substring(2, 11));
                e.rate = new BigDecimal(rec.substring(11, 16)).movePointLeft(4);
                rateTable[rateCnt++] = e;
            }
        }

        wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        wsStartDate = (prmYyyy * 10000L) + (prmMm * 100L) + 1L;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        readAcct();
        readTxn();

        // 2000-ACCOUNT
        while (!acctEof) {
            if (acNo <= wsPrevNo) {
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
                rejectTxn("E1");
                readTxn();
            }
            while (!txnEof && txNo == acNo) {
                processTxn();
                readTxn();
            }
            if (prmMm == 1) {
                acYtdInt = ZERO_2;
            }
            if (acStatus != 'C') {
                computeInterest();
                computeFees();
            }
            writeAccount();
            readAcct();
        }

        // Remaining orphan txns
        while (!txnEof) {
            rejectTxn("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
        return 0;
    }

    private void processTxn() {
        if (!isAllDigits(txAmtRaw)) {
            rejectTxn("E2");
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            rejectTxn("E4");
            return;
        }
        if (acStatus == 'C') {
            rejectTxn("E5");
            return;
        }
        int ty = (int) (txDate / 10000L);
        int tm = (int) ((txDate / 100L) % 100L);
        int td = (int) (txDate % 100L);
        int txnDay = dayNumber(ty, tm, td);
        int days = txnDay - wsLastDay;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        wsLastDay = txnDay;

        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    rejectTxn("E6");
                } else {
                    acBal = next;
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
            case 'F' -> {
                acBal = acBal.subtract(txAmt);
            }
            default -> rejectTxn("E3");
        }
    }

    private void computeInterest() {
        int days = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            int monthDays = wsRunDay - wsStartDay + 1;
            BigDecimal avg = wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP);
            long avgLong = avg.longValue();
            for (int i = 0; i < rateCnt; i++) {
                RateEntry e = rateTable[i];
                if (e.type.equals(acType) && avgLong >= e.min) {
                    wsRate = e.rate;
                }
            }
            // 4200-LOYALTY
            int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
            int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
            int age = wsRunDay - openDay;
            if (acType.equals("SV") && age > 1095) {
                wsRate = wsRate.add(RATE_LOYALTY);
            }
            BigDecimal daily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(daily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(RATE_TAX).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = ZERO_1;
            }
        }
        // 4000-POST
        acBal = acBal.add(wsInt).subtract(wsTax);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void computeFees() {
        if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(MIN_BAL_CK) < 0) {
            wsFee = FEE_LOW_BAL;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.abs();
            }
            acBal = acBal.subtract(wsFee);
        }
        if (acType.equals("SV") && wsWdCnt > 6) {
            wsExcFee = FEE_EXC_WD.multiply(BigDecimal.valueOf(wsWdCnt - 6)).setScale(2, RoundingMode.UNNECESSARY);
            acBal = acBal.subtract(wsExcFee);
        }
    }

    private void writeAccount() {
        StringBuilder ac = new StringBuilder(ACCT_LEN);
        ac.append(padLeftZero(acNo, 8));
        ac.append(acType);
        ac.append(acBranch);
        ac.append(padLeftZero(acOpenYy, 2));
        ac.append(padLeftZero(acOpenMm, 2));
        ac.append(padLeftZero(acOpenDd, 2));
        ac.append(encodeSigned(acBal, 9, 2));
        ac.append(encodeSigned(acLastInt, 7, 2));
        ac.append(acStatus);
        ac.append(encodeSigned(acYtdInt, 5, 2));
        ac.append(acName);
        ac.append(acFiller);
        acctOut.append(ac);

        wsFee = wsFee.add(wsExcFee);

        StringBuilder rpt = new StringBuilder(RPT_LEN);
        rpt.append(padLeftZero(acNo, 8));
        rpt.append(' ');
        rpt.append(acName.substring(0, 12));
        rpt.append(' ');
        rpt.append(formatBalDetail(acBal));
        rpt.append(' ');
        rpt.append(formatIntDetail(wsInt));
        rpt.append(' ');
        rpt.append(formatTaxDetail(wsTax));
        rpt.append(' ');
        rpt.append(formatFeeDetail(wsFee));
        rpt.append(' ');
        rpt.append(formatRate(wsRate));
        rpt.append(' ');
        rpt.append(wsFlag);
        while (rpt.length() < RPT_LEN) {
            rpt.append(' ');
        }
        rptOut.append(rpt, 0, RPT_LEN);

        brCnt++;
        gtCnt++;
        brBal = brBal.add(acBal);
        gtBal = gtBal.add(acBal);
        brInt = brInt.add(wsInt);
        gtInt = gtInt.add(wsInt);
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotalLine(String label, String branch, int cnt, BigDecimal bal, BigDecimal interest) {
        StringBuilder rpt = new StringBuilder(RPT_LEN);
        rpt.append(padRightSpace(label, 8));
        rpt.append(' ');
        rpt.append(padRightSpace(branch, 4));
        rpt.append(' ');
        rpt.append(padLeftSpace(new DecimalFormat("#,##0", US_SYM).format(cnt), 6));
        rpt.append(' ');
        rpt.append(formatTotalBal(bal));
        rpt.append(' ');
        rpt.append(formatTotalInt(interest));
        while (rpt.length() < RPT_LEN) {
            rpt.append(' ');
        }
        rptOut.append(rpt, 0, RPT_LEN);
    }

    private void rejectTxn(String code) {
        wsRejSeq++;
        StringBuilder rj = new StringBuilder(REJ_LEN);
        rj.append(padLeftZero(wsRejSeq, 4));
        rj.append(code);
        rj.append(curTxnRec);
        rj.append("    ");
        rejOut.append(rj);
    }

    private void readAcct() {
        if (acctPos + ACCT_LEN > acctData.length) {
            acctEof = true;
            return;
        }
        curAcctRec = new String(acctData, acctPos, ACCT_LEN, StandardCharsets.ISO_8859_1);
        acctPos += ACCT_LEN;
        acNo = Long.parseLong(curAcctRec.substring(0, 8));
        acType = curAcctRec.substring(8, 10);
        acBranch = curAcctRec.substring(10, 14);
        acOpenYy = Integer.parseInt(curAcctRec.substring(14, 16));
        acOpenMm = Integer.parseInt(curAcctRec.substring(16, 18));
        acOpenDd = Integer.parseInt(curAcctRec.substring(18, 20));
        acBal = decodeSigned(curAcctRec.substring(20, 31), 2);
        acLastInt = decodeSigned(curAcctRec.substring(31, 40), 2);
        acStatus = curAcctRec.charAt(40);
        acYtdInt = decodeSigned(curAcctRec.substring(41, 48), 2);
        acName = curAcctRec.substring(48, 68);
        acFiller = curAcctRec.substring(68, 80);
    }

    private void readTxn() {
        if (txnPos + TXN_LEN > txnData.length) {
            txnEof = true;
            return;
        }
        curTxnRec = new String(txnData, txnPos, TXN_LEN, StandardCharsets.ISO_8859_1);
        txnPos += TXN_LEN;
        txNo = Long.parseLong(curTxnRec.substring(0, 8));
        txDate = Long.parseLong(curTxnRec.substring(8, 16));
        txCode = curTxnRec.charAt(16);
        txAmtRaw = curTxnRec.substring(17, 26);
        if (isAllDigits(txAmtRaw)) {
            txAmt = new BigDecimal(txAmtRaw).movePointLeft(2);
        } else {
            txAmt = ZERO_2;
        }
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

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static BigDecimal decodeSigned(String s, int scale) {
        int lastIdx = s.length() - 1;
        char last = s.charAt(lastIdx);
        boolean neg = false;
        char lastDigit;
        if (last == '{') {
            lastDigit = '0';
        } else if (last >= 'A' && last <= 'I') {
            lastDigit = (char) ('1' + (last - 'A'));
        } else if (last == '}') {
            neg = true;
            lastDigit = '0';
        } else if (last >= 'J' && last <= 'R') {
            neg = true;
            lastDigit = (char) ('1' + (last - 'J'));
        } else {
            lastDigit = last;
        }
        String digits = s.substring(0, lastIdx) + lastDigit;
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String encodeSigned(BigDecimal val, int intDigits, int scale) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN);
        String unscaled = scaled.unscaledValue().toString();
        int totalLen = intDigits + scale;
        if (unscaled.length() > totalLen) {
            unscaled = unscaled.substring(unscaled.length() - totalLen);
        }
        String padded = padLeftZero(unscaled, totalLen);
        int lastDigit = padded.charAt(totalLen - 1) - '0';
        char overpunch;
        if (neg) {
            overpunch = (lastDigit == 0) ? '}' : (char) ('J' + (lastDigit - 1));
        } else {
            overpunch = (lastDigit == 0) ? '{' : (char) ('A' + (lastDigit - 1));
        }
        return padded.substring(0, totalLen - 1) + overpunch;
    }

    private static String formatBalDetail(BigDecimal val) {
        // Z,ZZZ,ZZ9.99- (13 chars)
        String num = new DecimalFormat("#,##0.00", US_SYM).format(val.abs().setScale(2, RoundingMode.DOWN));
        String sign = val.signum() < 0 ? "-" : " ";
        return padLeftSpace(num + sign, 13);
    }

    private static String formatIntDetail(BigDecimal val) {
        // ZZ,ZZ9.99CR (11 chars)
        String num = new DecimalFormat("#,##0.00", US_SYM).format(val.abs().setScale(2, RoundingMode.DOWN));
        String sign = val.signum() < 0 ? "CR" : "  ";
        return padLeftSpace(num + sign, 11);
    }

    private static String formatTaxDetail(BigDecimal val) {
        // Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (val.signum() == 0) {
            return "       ";
        }
        String num = new DecimalFormat("#,##0.0", US_SYM).format(val.abs().setScale(1, RoundingMode.DOWN));
        return padLeftSpace(num, 7);
    }

    private static String formatFeeDetail(BigDecimal val) {
        // ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (val.signum() == 0) {
            return "      ";
        }
        String num = new DecimalFormat("0.00", US_SYM).format(val.abs().setScale(2, RoundingMode.DOWN));
        return padLeftSpace(num, 6);
    }

    private static String formatRate(BigDecimal val) {
        // 9.9(4) (6 chars)
        return new DecimalFormat("0.0000", US_SYM).format(val.abs().setScale(4, RoundingMode.DOWN));
    }

    private static String formatTotalBal(BigDecimal val) {
        // $$,$$$,$$$,$$9.99- (18 chars)
        String num = "$" + new DecimalFormat("#,##0.00", US_SYM).format(val.abs().setScale(2, RoundingMode.DOWN));
        String sign = val.signum() < 0 ? "-" : " ";
        return padLeftSpace(num + sign, 18);
    }

    private static String formatTotalInt(BigDecimal val) {
        // -,---,---,--9.99 (16 chars)
        String num = new DecimalFormat("#,##0.00", US_SYM).format(val.abs().setScale(2, RoundingMode.DOWN));
        String prefix = val.signum() < 0 ? "-" : "";
        return padLeftSpace(prefix + num, 16);
    }

    private static String padLeftZero(long val, int width) {
        return padLeftZero(Long.toString(val), width);
    }

    private static String padLeftZero(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return "0".repeat(width - s.length()) + s;
    }

    private static String padLeftSpace(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return " ".repeat(width - s.length()) + s;
    }

    private static String padRightSpace(String s, int width) {
        if (s.length() >= width) {
            return s.substring(0, width);
        }
        return s + " ".repeat(width - s.length());
    }
}
