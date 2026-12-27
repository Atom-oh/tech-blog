import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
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
    private static final String POS_SIGNS = "{ABCDEFGHI";
    private static final String NEG_SIGNS = "}JKLMNOPQR";
    private static final String LOW_VALUES = "\u0000\u0000\u0000\u0000";

    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final DecimalFormatSymbols US_SYMS = DecimalFormatSymbols.getInstance(Locale.US);

    private static final long[] POW10 = {
        1L,
        10L,
        100L,
        1_000L,
        10_000L,
        100_000L,
        1_000_000L,
        10_000_000L,
        100_000_000L,
        1_000_000_000L,
        10_000_000_000L,
        100_000_000_000L,
        1_000_000_000_000L,
        10_000_000_000_000L,
        100_000_000_000_000L
    };

    private int rateCnt = 0;
    private final String[] rateType = new String[12];
    private final long[] rateMin = new long[12];
    private final long[] rateVal = new long[12]; // scale 4

    private long wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES;
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsYearDays;
    private long wsRate = 0; // intentionally NOT reset between accounts
    private int wsRejSeq = 0;

    private int brCnt = 0;
    private long brBal = 0;
    private long brInt = 0;
    private int gtCnt = 0;
    private long gtBal = 0;
    private long gtInt = 0;

    private boolean txnEof = false;
    private String txnRec;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java -cp out Intpost <dir>");
            System.exit(1);
        }
        int rc = new Intpost().run(Path.of(args[0]));
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        try (InputStream parmIn = Files.newInputStream(dir.resolve("PARMIN"));
             InputStream rateIn = Files.newInputStream(dir.resolve("RATEIN"));
             InputStream acctIn = Files.newInputStream(dir.resolve("ACCTIN"));
             InputStream txnIn = Files.newInputStream(dir.resolve("TXNIN"));
             OutputStream acctOut = Files.newOutputStream(dir.resolve("ACCTOUT"));
             OutputStream rejOut = Files.newOutputStream(dir.resolve("REJOUT"));
             OutputStream rptOut = Files.newOutputStream(dir.resolve("RPTOUT"))) {

            String parmRec = readRecord(parmIn, PARM_LEN);
            if (parmRec == null) {
                return 12;
            }

            while (true) {
                String rec = readRecord(rateIn, RATE_LEN);
                if (rec == null) {
                    break;
                }
                if (rateCnt < 12) {
                    rateType[rateCnt] = rec.substring(0, 2);
                    rateMin[rateCnt] = Long.parseLong(rec.substring(2, 11));
                    rateVal[rateCnt] = Long.parseLong(rec.substring(11, 16));
                    rateCnt++;
                }
            }

            int prmRunDate = Integer.parseInt(parmRec.substring(0, 8));
            int prmYyyy = Integer.parseInt(parmRec.substring(0, 4));
            int prmMm = Integer.parseInt(parmRec.substring(4, 6));
            int prmDd = Integer.parseInt(parmRec.substring(6, 8));
            char prmFeeSw = parmRec.charAt(8);

            wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
            wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
            wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
            wsStartDay = dayNumber(prmYyyy, prmMm, 1);

            String acctRec = readRecord(acctIn, ACCT_LEN);
            boolean acctEof = (acctRec == null);
            readTxn(txnIn);

            while (!acctEof) {
                long acNo = Long.parseLong(acctRec.substring(0, 8));
                if (acNo <= wsPrevNo) {
                    System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acctRec.substring(0, 8));
                    return 16;
                }
                wsPrevNo = acNo;

                String acType = acctRec.substring(8, 10);
                String acBranch = acctRec.substring(10, 14);
                int acOpenYy = Integer.parseInt(acctRec.substring(14, 16));
                int acOpenMm = Integer.parseInt(acctRec.substring(16, 18));
                int acOpenDd = Integer.parseInt(acctRec.substring(18, 20));
                long acBal = decodeEbcdicSigned(acctRec.substring(20, 31));
                long acLastInt = decodeEbcdicSigned(acctRec.substring(31, 40));
                char acStatus = acctRec.charAt(40);
                long acYtdInt = decodeEbcdicSigned(acctRec.substring(41, 48));
                String acName = acctRec.substring(48, 68);
                String acFiller = acctRec.substring(68, 80);

                if (!acBranch.equals(wsPrevBranch)) {
                    if (!wsPrevBranch.equals(LOW_VALUES)) {
                        writeBranchTotal(rptOut);
                    }
                    wsPrevBranch = acBranch;
                }

                long wsAccum = 0;
                int wsWdCnt = 0;
                long wsInt = 0;
                long wsTax = 0; // scale 1
                long wsFee = 0; // scale 2
                long wsExcFee = 0; // scale 2
                char wsFlag = ' ';
                int wsLastDay = wsStartDay;

                while (!txnEof && parseTxnNo(txnRec) < acNo) {
                    writeReject(rejOut, "E1", txnRec);
                    readTxn(txnIn);
                }

                while (!txnEof && parseTxnNo(txnRec) == acNo) {
                    String txDateStr = txnRec.substring(8, 16);
                    char txCode = txnRec.charAt(16);
                    String txAmtStr = txnRec.substring(17, 26);

                    String rejCode = null;
                    if (!isNumericAscii(txAmtStr)) {
                        rejCode = "E2";
                    } else {
                        int txDate = Integer.parseInt(txDateStr);
                        if (txDate < wsStartDate || txDate > prmRunDate) {
                            rejCode = "E4";
                        } else if (acStatus == 'C') {
                            rejCode = "E5";
                        } else {
                            long txAmt = Long.parseLong(txAmtStr);
                            int txY = txDate / 10000;
                            int txM = (txDate / 100) % 100;
                            int txD = txDate % 100;
                            int wsTxnDay = dayNumber(txY, txM, txD);
                            int wsDays = (int) truncUnsigned(wsTxnDay - wsLastDay, 3);
                            wsAccum = truncSigned(wsAccum + acBal * wsDays, 14);
                            wsLastDay = wsTxnDay;

                            switch (txCode) {
                                case 'D' -> {
                                    long nextBal = acBal + txAmt;
                                    if (fitsSigned(nextBal, 11)) {
                                        acBal = nextBal;
                                    } else {
                                        rejCode = "E6";
                                    }
                                }
                                case 'W' -> {
                                    acBal = truncSigned(acBal - txAmt, 11);
                                    wsWdCnt = (int) truncUnsigned(wsWdCnt + 1, 1);
                                }
                                case 'R' -> {
                                    acBal = truncSigned(acBal + txAmt, 11);
                                    wsWdCnt = (int) truncUnsigned(wsWdCnt - 1, 1);
                                }
                                case 'F' -> {
                                    acBal = truncSigned(acBal - txAmt, 11);
                                }
                                default -> rejCode = "E3";
                            }
                        }
                    }

                    if (rejCode != null) {
                        writeReject(rejOut, rejCode, txnRec);
                    }
                    readTxn(txnIn);
                }

                if (prmMm == 1) {
                    acYtdInt = 0;
                }

                if (acStatus != 'C') {
                    // 4000-INTEREST
                    int wsDays = (int) truncUnsigned(wsRunDay - wsLastDay + 1, 3);
                    wsAccum = truncSigned(wsAccum + acBal * wsDays, 14);

                    if (acStatus != 'H') {
                        if (wsAccum < 0) {
                            BigDecimal overdraft = BigDecimal.valueOf(wsAccum, 2)
                                .multiply(OVERDRAFT_RATE)
                                .divide(BigDecimal.valueOf(wsYearDays), 30, RoundingMode.DOWN)
                                .setScale(2, RoundingMode.DOWN);
                            wsInt = truncSigned(overdraft.movePointRight(2).longValueExact(), 9);
                        } else {
                            int totDays = wsRunDay - wsStartDay + 1;
                            BigDecimal avgBd = BigDecimal.valueOf(wsAccum, 2)
                                .divide(BigDecimal.valueOf(totDays), 0, RoundingMode.HALF_UP);
                            long wsAvg = truncSigned(avgBd.longValueExact(), 9);

                            for (int i = 0; i < rateCnt; i++) {
                                if (rateType[i].equals(acType) && wsAvg >= rateMin[i]) {
                                    wsRate = rateVal[i];
                                }
                            }

                            int openYear = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                            int wsOpenDay = dayNumber(openYear, acOpenMm, acOpenDd);
                            int wsAge = wsRunDay - wsOpenDay;
                            if (acType.equals("SV") && wsAge > 1095) {
                                wsRate = truncUnsigned(wsRate + 15L, 5);
                            }

                            BigDecimal dailyBd = BigDecimal.valueOf(wsRate, 4)
                                .divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                            long wsDaily = truncUnsigned(dailyBd.movePointRight(8).longValueExact(), 9);

                            BigDecimal intBd = BigDecimal.valueOf(wsAccum, 2)
                                .multiply(BigDecimal.valueOf(wsDaily, 8))
                                .setScale(2, RoundingMode.HALF_UP);
                            wsInt = truncSigned(intBd.movePointRight(2).longValueExact(), 9);

                            BigDecimal taxBd = BigDecimal.valueOf(wsInt, 2)
                                .multiply(TAX_RATE)
                                .setScale(1, RoundingMode.DOWN);
                            wsTax = truncUnsigned(taxBd.movePointRight(1).longValueExact(), 6);
                            if (wsTax < 10L) {
                                wsTax = 0L;
                            }
                        }

                        // 4000-POST
                        acBal = truncSigned(acBal + wsInt - wsTax * 10L, 11);
                        acLastInt = truncSigned(wsInt, 9);
                        long nextYtd = acYtdInt + wsInt;
                        if (fitsSigned(nextYtd, 7)) {
                            acYtdInt = nextYtd;
                        } else {
                            wsFlag = '*';
                        }
                    }

                    // 5000-FEES
                    if (acType.equals("CK") && prmFeeSw == 'Y' && acBal < 100_000L) {
                        wsFee = 750L;
                        if (acBal < wsFee) {
                            wsFee = truncUnsigned(acBal, 7);
                        }
                        acBal = truncSigned(acBal - wsFee, 11);
                    }
                    if (acType.equals("SV") && wsWdCnt > 6) {
                        wsExcFee = truncUnsigned((wsWdCnt - 6L) * 250L, 5);
                        acBal = truncSigned(acBal - wsExcFee, 11);
                    }
                }

                // 2000-WRITE
                String newAcct = acctRec.substring(0, 20)
                    + encodeEbcdicSigned(acBal, 11)
                    + encodeEbcdicSigned(acLastInt, 9)
                    + acStatus
                    + encodeEbcdicSigned(acYtdInt, 7)
                    + acName
                    + acFiller;
                writeRecord(acctOut, newAcct);

                wsFee = truncUnsigned(wsFee + wsExcFee, 7);
                String detail = acctRec.substring(0, 8)
                    + " "
                    + acName.substring(0, 12)
                    + " "
                    + formatRdBal(acBal)
                    + " "
                    + formatRdInt(wsInt)
                    + " "
                    + formatRdTax(wsTax)
                    + " "
                    + formatRdFee(wsFee)
                    + " "
                    + formatRdRate(wsRate)
                    + " "
                    + wsFlag
                    + "                   ";
                writeRecord(rptOut, detail);

                brCnt = (int) truncUnsigned(brCnt + 1L, 3);
                gtCnt = (int) truncUnsigned(gtCnt + 1L, 5);
                brBal = truncSigned(brBal + acBal, 13);
                gtBal = truncSigned(gtBal + acBal, 13);
                brInt = truncSigned(brInt + wsInt, 11);
                gtInt = truncSigned(gtInt + wsInt, 11);

                acctRec = readRecord(acctIn, ACCT_LEN);
                acctEof = (acctRec == null);
            }

            while (!txnEof) {
                writeReject(rejOut, "E1", txnRec);
                readTxn(txnIn);
            }

            writeBranchTotal(rptOut);
            writeTotalLine(rptOut, "TOTAL   ", "    ", gtCnt, gtBal, gtInt);
            return 0;
        }
    }

    private void readTxn(InputStream txnIn) throws IOException {
        txnRec = readRecord(txnIn, TXN_LEN);
        txnEof = (txnRec == null);
    }

    private void writeBranchTotal(OutputStream rptOut) throws IOException {
        writeTotalLine(rptOut, "BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = 0;
        brInt = 0;
    }

    private void writeTotalLine(OutputStream rptOut, String label, String branch,
                                int cnt, long bal, long intr) throws IOException {
        String line = label
            + " "
            + branch
            + " "
            + formatRlCnt(cnt)
            + " "
            + formatRlBal(bal)
            + " "
            + formatRlInt(intr)
            + " ".repeat(34);
        writeRecord(rptOut, line);
    }

    private void writeReject(OutputStream rejOut, String code, String rawTxn) throws IOException {
        wsRejSeq = (int) truncUnsigned(wsRejSeq + 1L, 4);
        String rej = String.format(Locale.US, "%04d", wsRejSeq) + code + rawTxn + "    ";
        writeRecord(rejOut, rej);
    }

    private static String readRecord(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                if (off == 0) {
                    return null;
                }
                for (int i = off; i < len; i++) {
                    buf[i] = ' ';
                }
                break;
            }
            off += n;
        }
        return new String(buf, StandardCharsets.ISO_8859_1);
    }

    private static void writeRecord(OutputStream out, String rec) throws IOException {
        out.write(rec.getBytes(StandardCharsets.ISO_8859_1));
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo--;
        }
        return dayNo;
    }

    private static long parseTxnNo(String rec) {
        return Long.parseLong(rec.substring(0, 8));
    }

    private static boolean isNumericAscii(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static long truncSigned(long val, int totalDigits) {
        return val % POW10[totalDigits];
    }

    private static long truncUnsigned(long val, int totalDigits) {
        return Math.abs(val) % POW10[totalDigits];
    }

    private static boolean fitsSigned(long val, int totalDigits) {
        return Math.abs(val) < POW10[totalDigits];
    }

    private static long decodeEbcdicSigned(String s) {
        int len = s.length();
        char last = s.charAt(len - 1);
        long mag = 0;
        for (int i = 0; i < len - 1; i++) {
            mag = mag * 10 + (s.charAt(i) - '0');
        }
        int posIdx = POS_SIGNS.indexOf(last);
        if (posIdx >= 0) {
            return mag * 10 + posIdx;
        }
        int negIdx = NEG_SIGNS.indexOf(last);
        if (negIdx >= 0) {
            return -(mag * 10 + negIdx);
        }
        return mag * 10 + (last - '0');
    }

    private static String encodeEbcdicSigned(long val, int totalDigits) {
        boolean neg = val < 0;
        long abs = Math.abs(val) % POW10[totalDigits];
        String digits = String.format(Locale.US, "%0" + totalDigits + "d", abs);
        int lastDigit = digits.charAt(totalDigits - 1) - '0';
        char overpunch = neg ? NEG_SIGNS.charAt(lastDigit) : POS_SIGNS.charAt(lastDigit);
        return digits.substring(0, totalDigits - 1) + overpunch;
    }

    private static String leftPad(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return " ".repeat(width - s.length()) + s;
    }

    private static String formatRdBal(long val) {
        long abs = Math.abs(val) % POW10[9]; // 7 int + 2 frac
        DecimalFormat df = new DecimalFormat("#,###,##0.00", US_SYMS);
        String body = df.format(BigDecimal.valueOf(abs, 2));
        return leftPad(body, 12) + (val < 0 ? '-' : ' ');
    }

    private static String formatRdInt(long val) {
        long abs = Math.abs(val) % POW10[7]; // 5 int + 2 frac
        DecimalFormat df = new DecimalFormat("##,##0.00", US_SYMS);
        String body = df.format(BigDecimal.valueOf(abs, 2));
        return leftPad(body, 9) + (val < 0 ? "CR" : "  ");
    }

    private static String formatRdTax(long val) {
        long abs = Math.abs(val) % POW10[5]; // 4 int + 1 frac
        if (abs == 0) {
            return "       ";
        }
        DecimalFormat df = new DecimalFormat("#,##0.0", US_SYMS);
        return leftPad(df.format(BigDecimal.valueOf(abs, 1)), 7);
    }

    private static String formatRdFee(long val) {
        long abs = Math.abs(val) % POW10[5]; // 3 int + 2 frac
        if (abs == 0) {
            return "      ";
        }
        DecimalFormat df = new DecimalFormat("##0.00", US_SYMS);
        return leftPad(df.format(BigDecimal.valueOf(abs, 2)), 6);
    }

    private static String formatRdRate(long val) {
        long abs = Math.abs(val) % POW10[5]; // 1 int + 4 frac
        long intPart = abs / 10_000L;
        long fracPart = abs % 10_000L;
        return String.format(Locale.US, "%d.%04d", intPart, fracPart);
    }

    private static String formatRlCnt(int val) {
        long abs = Math.abs(val) % POW10[5]; // 5 int
        DecimalFormat df = new DecimalFormat("##,##0", US_SYMS);
        return leftPad(df.format(abs), 6);
    }

    private static String formatRlBal(long val) {
        long abs = Math.abs(val) % POW10[13]; // 11 int + 2 frac
        DecimalFormat df = new DecimalFormat("#,###,###,##0.00", US_SYMS);
        String body = "$" + df.format(BigDecimal.valueOf(abs, 2));
        return leftPad(body, 17) + (val < 0 ? '-' : ' ');
    }

    private static String formatRlInt(long val) {
        long abs = Math.abs(val) % POW10[11]; // 9 int + 2 frac
        DecimalFormat df = new DecimalFormat("#,###,###,##0.00", US_SYMS);
        String body = (val < 0 ? "-" : "") + df.format(BigDecimal.valueOf(abs, 2));
        return leftPad(body, 16);
    }
}
