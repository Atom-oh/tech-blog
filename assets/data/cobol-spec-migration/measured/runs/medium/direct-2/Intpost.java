import java.io.IOException;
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

    private static final int[] CUM_DAY = {
        0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334
    };

    private static final BigDecimal ZERO_2 = new BigDecimal("0.00");
    private static final BigDecimal ZERO_1 = new BigDecimal("0.0");
    private static final BigDecimal ZERO_4 = new BigDecimal("0.0000");
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal FEE_THRESHOLD = new BigDecimal("1000");
    private static final BigDecimal MONTHLY_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXCESS_WD_FEE = new BigDecimal("2.50");
    private static final BigDecimal ONE = BigDecimal.ONE;

    private static final BigDecimal BAL_LIMIT = new BigDecimal("1000000000");
    private static final BigDecimal YTD_LIMIT = new BigDecimal("100000");

    private static final String LOW_VALUES_4 = "\0\0\0\0";

    private static final char[] POS_OVERPUNCH = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVERPUNCH = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    // File buffers
    private byte[] parmData;
    private int parmPos;
    private byte[] rateData;
    private int ratePos;
    private byte[] acctData;
    private int acctPos;
    private byte[] txnData;
    private int txnPos;

    private final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // Switches
    private boolean acctEof;
    private boolean txnEof;
    private boolean rateEof;

    // Current records
    private byte[] parmRec = new byte[PARM_LEN];
    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private byte prmFeeSw;

    private byte[] rateRec = new byte[RATE_LEN];
    private int rateCnt;
    private final String[] reType = new String[12];
    private final BigDecimal[] reMin = new BigDecimal[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    private byte[] acctRec = new byte[ACCT_LEN];
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy;
    private int acOpenMm;
    private int acOpenDd;
    private BigDecimal acBal = ZERO_2;
    private BigDecimal acLastInt = ZERO_2;
    private byte acStatus;
    private BigDecimal acYtdInt = ZERO_2;
    private byte[] acName = new byte[20];

    private byte[] txnRec = new byte[TXN_LEN];
    private int txNo;
    private int txDate;
    private byte txCode;
    private BigDecimal txAmt = ZERO_2;

    // Work areas
    private int wsPrevNo = 0;
    private String wsPrevBranch = LOW_VALUES_4;
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsTxnDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = ZERO_4;
    private BigDecimal wsAccum = ZERO_2;
    private BigDecimal wsAvg = BigDecimal.ZERO;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = ZERO_1;
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private byte wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("Usage: java Intpost <dir>");
            System.exit(1);
        }
        Path dir = Path.of(args[0]);
        Intpost prog = new Intpost();
        int rc = prog.run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        try {
            init();
            while (!acctEof) {
                processAccount();
            }
            while (!txnEof) {
                processOrphan();
            }
            writeBranchTotal();
            writeTotalRecord("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        } catch (EarlyExit e) {
            // RETURN-CODE already set
        }

        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
        return returnCode;
    }

    private static class EarlyExit extends RuntimeException {}

    private void init() {
        if (!readParm()) {
            returnCode = 12;
            throw new EarlyExit();
        }
        while (!rateEof) {
            loadRate();
        }
        wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1);
        readAcct();
        readTxn();
    }

    private void loadRate() {
        if (!readRate()) {
            rateEof = true;
        }
        if (!rateEof && rateCnt < 12) {
            reType[rateCnt] = asciiStr(rateRec, 0, 2);
            reMin[rateCnt] = BigDecimal.valueOf(parseUnsignedLong(rateRec, 2, 9));
            reRate[rateCnt] = new BigDecimal(BigInteger.valueOf(parseUnsignedLong(rateRec, 11, 5)), 4);
            rateCnt++;
        }
    }

    private void processAccount() {
        if (acNo <= wsPrevNo) {
            System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + String.format("%08d", acNo));
            returnCode = 16;
            throw new EarlyExit();
        }
        wsPrevNo = acNo;
        if (!acBranch.equals(wsPrevBranch)) {
            if (!wsPrevBranch.equals(LOW_VALUES_4)) {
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
            processOrphan();
        }
        while (!txnEof && txNo == acNo) {
            processTxn();
        }

        if (prmMm == 1) {
            acYtdInt = ZERO_2;
        }

        if (acStatus != 'C') {
            computeInterest();
            computeFees();
        }

        writeAccountAndReport();
    }

    private void processOrphan() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
        wsRejCode = "  ";
        if (!isNumeric(txnRec, 17, 9)) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (txDate < wsStartDate || txDate > prmRunDate) {
            wsRejCode = "E4";
            writeReject();
            readTxn();
            return;
        }
        if (acStatus == 'C') {
            wsRejCode = "E5";
            writeReject();
            readTxn();
            return;
        }

        int y = txDate / 10000;
        int m = (txDate / 100) % 100;
        int d = txDate % 100;
        wsTxnDay = dayNumber(y, m, d);
        int days = modUnsigned(wsTxnDay - wsLastDay, 1000);
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(days))), 12, 2);
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D' -> {
                BigDecimal cand = acBal.add(txAmt);
                if (cand.abs().compareTo(BAL_LIMIT) >= 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = cand;
                }
            }
            case 'W' -> {
                acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
                wsWdCnt = (wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = truncSigned(acBal.add(txAmt), 9, 2);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = truncSigned(acBal.subtract(txAmt), 9, 2);
            default -> wsRejCode = "E3";
        }

        if (!wsRejCode.equals("  ")) {
            writeReject();
        }
        readTxn();
    }

    private void computeInterest() {
        int days = modUnsigned(wsRunDay - wsLastDay + 1, 1000);
        wsAccum = truncSigned(wsAccum.add(acBal.multiply(BigDecimal.valueOf(days))), 12, 2);
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
            wsInt = truncSigned(
                wsAccum.multiply(RATE_OVERDRAFT).divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN),
                7, 2);
        } else {
            int monthDays = modUnsigned(wsRunDay - wsStartDay + 1, 1000);
            wsAvg = truncSigned(
                wsAccum.divide(BigDecimal.valueOf(monthDays), 0, RoundingMode.HALF_UP),
                9, 0);
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg.compareTo(reMin[i]) >= 0) {
                    wsRate = reRate[i];
                }
            }
            computeLoyalty();
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = truncSigned(
                wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP),
                7, 2);
            wsTax = truncUnsigned(
                wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN),
                5, 1);
            if (wsTax.compareTo(ONE) < 0) {
                wsTax = ZERO_1;
            }
        }

        // 4000-POST
        acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 9, 2);
        acLastInt = truncSigned(wsInt, 7, 2);
        BigDecimal ytdCand = acYtdInt.add(wsInt);
        if (ytdCand.abs().compareTo(YTD_LIMIT) >= 0) {
            wsFlag = '*';
        } else {
            acYtdInt = ytdCand;
        }
    }

    private void computeLoyalty() {
        int openYear = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
        int openDay = dayNumber(openYear, acOpenMm, acOpenDd);
        int age = wsRunDay - openDay;
        if ("SV".equals(acType) && age > 1095) {
            wsRate = truncUnsigned(wsRate.add(LOYALTY_BONUS), 1, 4);
        }
    }

    private void computeFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(FEE_THRESHOLD) < 0) {
            wsFee = MONTHLY_FEE;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = truncUnsigned(acBal, 5, 2);
            }
            acBal = truncSigned(acBal.subtract(wsFee), 9, 2);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = truncUnsigned(
                BigDecimal.valueOf(wsWdCnt - 6).multiply(EXCESS_WD_FEE),
                3, 2);
            acBal = truncSigned(acBal.subtract(wsExcFee), 9, 2);
        }
    }

    private void writeAccountAndReport() {
        // Write updated fields back into acctRec preserving untouched bytes
        writeSigned(acctRec, 20, 11, acBal, 2);
        writeSigned(acctRec, 31, 9, acLastInt, 2);
        writeSigned(acctRec, 41, 7, acYtdInt, 2);
        acctOut.write(acctRec, 0, ACCT_LEN);

        wsFee = truncUnsigned(wsFee.add(wsExcFee), 5, 2);

        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');
        int p = 0;
        // RD-NO: PIC 9(8)
        writeAscii(rpt, p, String.format("%08d", acNo)); p += 8;
        p += 1;
        // RD-NAME: PIC X(12)
        System.arraycopy(acName, 0, rpt, p, 12); p += 12;
        p += 1;
        // RD-BAL: PIC Z,ZZZ,ZZ9.99- (13)
        writeAscii(rpt, p, formatCommaZ(acBal, 7, 2) + (acBal.signum() < 0 ? "-" : " ")); p += 13;
        p += 1;
        // RD-INT: PIC ZZ,ZZ9.99CR (11)
        writeAscii(rpt, p, formatCommaZ(wsInt, 5, 2) + (wsInt.signum() < 0 ? "CR" : "  ")); p += 11;
        p += 1;
        // RD-TAX: PIC Z,ZZ9.9 BLANK WHEN ZERO (7)
        if (wsTax.signum() == 0) {
            writeAscii(rpt, p, "       ");
        } else {
            writeAscii(rpt, p, formatCommaZ(wsTax, 4, 1));
        }
        p += 7;
        p += 1;
        // RD-FEE: PIC ZZ9.99 BLANK WHEN ZERO (6)
        if (wsFee.signum() == 0) {
            writeAscii(rpt, p, "      ");
        } else {
            writeAscii(rpt, p, formatCommaZ(wsFee, 3, 2));
        }
        p += 6;
        p += 1;
        // RD-RATE: PIC 9.9(4) (6)
        BigDecimal rateScaled = truncUnsigned(wsRate, 1, 4);
        writeAscii(rpt, p, rateScaled.toPlainString()); p += 6;
        p += 1;
        // RD-FLAG: PIC X (1)
        rpt[p] = wsFlag;
        rptOut.write(rpt, 0, RPT_LEN);

        brCnt = (brCnt + 1) % 1000;
        gtCnt = (gtCnt + 1) % 100000;
        brBal = truncSigned(brBal.add(acBal), 11, 2);
        gtBal = truncSigned(gtBal.add(acBal), 11, 2);
        brInt = truncSigned(brInt.add(wsInt), 9, 2);
        gtInt = truncSigned(gtInt.add(wsInt), 9, 2);

        readAcct();
    }

    private void writeBranchTotal() {
        writeTotalRecord("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeTotalRecord(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        byte[] rpt = new byte[RPT_LEN];
        Arrays.fill(rpt, (byte) ' ');
        int p = 0;
        // RL-TEXT: X(8)
        writeAscii(rpt, p, text); p += 8;
        p += 1;
        // RL-BRANCH: X(4)
        for (int i = 0; i < 4; i++) {
            rpt[p + i] = (byte) (i < branch.length() ? branch.charAt(i) : ' ');
        }
        p += 4;
        p += 1;
        // RL-CNT: ZZ,ZZ9 (6)
        writeAscii(rpt, p, formatCommaZ(BigDecimal.valueOf(cnt), 5, 0)); p += 6;
        p += 1;
        // RL-BAL: $$,$$$,$$$,$$9.99- (18)
        writeAscii(rpt, p, formatFloatingSign(bal, 10, 2, '$') + (bal.signum() < 0 ? "-" : " ")); p += 18;
        p += 1;
        // RL-INT: -,---,---,--9.99 (16)
        writeAscii(rpt, p, formatFloatingSign(intl, 9, 2, '-')); p += 16;
        rptOut.write(rpt, 0, RPT_LEN);
    }

    private void writeReject() {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[REJ_LEN];
        Arrays.fill(rec, (byte) ' ');
        writeAscii(rec, 0, String.format("%04d", wsRejSeq));
        writeAscii(rec, 4, wsRejCode);
        System.arraycopy(txnRec, 0, rec, 6, TXN_LEN);
        rejOut.write(rec, 0, REJ_LEN);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayNo = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayNo -= 1;
        }
        return dayNo;
    }

    private boolean readParm() {
        if (parmPos + PARM_LEN > parmData.length) {
            return false;
        }
        System.arraycopy(parmData, parmPos, parmRec, 0, PARM_LEN);
        parmPos += PARM_LEN;
        prmRunDate = (int) parseUnsignedLong(parmRec, 0, 8);
        prmYyyy = (int) parseUnsignedLong(parmRec, 0, 4);
        prmMm = (int) parseUnsignedLong(parmRec, 4, 2);
        prmDd = (int) parseUnsignedLong(parmRec, 6, 2);
        prmFeeSw = parmRec[8];
        return true;
    }

    private boolean readRate() {
        if (ratePos + RATE_LEN > rateData.length) {
            return false;
        }
        System.arraycopy(rateData, ratePos, rateRec, 0, RATE_LEN);
        ratePos += RATE_LEN;
        return true;
    }

    private void readAcct() {
        if (acctPos + ACCT_LEN > acctData.length) {
            acctEof = true;
            return;
        }
        System.arraycopy(acctData, acctPos, acctRec, 0, ACCT_LEN);
        acctPos += ACCT_LEN;
        acNo = (int) parseUnsignedLong(acctRec, 0, 8);
        acType = asciiStr(acctRec, 8, 2);
        acBranch = asciiStr(acctRec, 10, 4);
        acOpenYy = (int) parseUnsignedLong(acctRec, 14, 2);
        acOpenMm = (int) parseUnsignedLong(acctRec, 16, 2);
        acOpenDd = (int) parseUnsignedLong(acctRec, 18, 2);
        acBal = parseSigned(acctRec, 20, 11, 2);
        acLastInt = parseSigned(acctRec, 31, 9, 2);
        acStatus = acctRec[40];
        acYtdInt = parseSigned(acctRec, 41, 7, 2);
        System.arraycopy(acctRec, 48, acName, 0, 20);
    }

    private void readTxn() {
        if (txnPos + TXN_LEN > txnData.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnData, txnPos, txnRec, 0, TXN_LEN);
        txnPos += TXN_LEN;
        txNo = (int) parseUnsignedLong(txnRec, 0, 8);
        txDate = (int) parseUnsignedLong(txnRec, 8, 8);
        txCode = txnRec[16];
        if (isNumeric(txnRec, 17, 9)) {
            txAmt = new BigDecimal(BigInteger.valueOf(parseUnsignedLong(txnRec, 17, 9)), 2);
        } else {
            txAmt = ZERO_2;
        }
    }

    private static boolean isNumeric(byte[] buf, int off, int len) {
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            if (b < '0' || b > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] buf, int off, int len) {
        long val = 0;
        for (int i = 0; i < len; i++) {
            int b = buf[off + i] & 0xFF;
            int d = (b >= '0' && b <= '9') ? (b - '0') : 0;
            val = val * 10 + d;
        }
        return val;
    }

    private static BigDecimal parseSigned(byte[] buf, int off, int len, int scale) {
        BigInteger val = BigInteger.ZERO;
        boolean neg = false;
        for (int i = 0; i < len; i++) {
            char c = (char) (buf[off + i] & 0xFF);
            int d;
            if (i == len - 1) {
                if (c >= '0' && c <= '9') {
                    d = c - '0';
                } else if (c == '{') {
                    d = 0;
                } else if (c >= 'A' && c <= 'I') {
                    d = c - 'A' + 1;
                } else if (c == '}') {
                    d = 0;
                    neg = true;
                } else if (c >= 'J' && c <= 'R') {
                    d = c - 'J' + 1;
                    neg = true;
                } else {
                    d = 0;
                }
            } else {
                d = (c >= '0' && c <= '9') ? (c - '0') : 0;
            }
            val = val.multiply(BigInteger.TEN).add(BigInteger.valueOf(d));
        }
        if (neg) {
            val = val.negate();
        }
        return new BigDecimal(val, scale);
    }

    private static void writeSigned(byte[] buf, int off, int len, BigDecimal value, int scale) {
        BigDecimal v = value.setScale(scale, RoundingMode.DOWN);
        boolean neg = v.signum() < 0;
        BigInteger u = v.unscaledValue().abs();
        BigInteger mod = BigInteger.TEN.pow(len);
        u = u.remainder(mod);
        String digits = u.toString();
        int pad = len - digits.length();
        for (int i = 0; i < pad; i++) {
            buf[off + i] = '0';
        }
        for (int i = 0; i < digits.length(); i++) {
            buf[off + pad + i] = (byte) digits.charAt(i);
        }
        int lastDigit = buf[off + len - 1] - '0';
        buf[off + len - 1] = (byte) (neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit]);
    }

    private static BigDecimal truncSigned(BigDecimal v, int intDigits, int scale) {
        BigDecimal s = v.setScale(scale, RoundingMode.DOWN);
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        return new BigDecimal(s.unscaledValue().remainder(mod), scale);
    }

    private static BigDecimal truncUnsigned(BigDecimal v, int intDigits, int scale) {
        return truncSigned(v, intDigits, scale).abs();
    }

    private static int modUnsigned(int v, int mod) {
        return Math.abs(v) % mod;
    }

    private static String asciiStr(byte[] buf, int off, int len) {
        return new String(buf, off, len, StandardCharsets.ISO_8859_1);
    }

    private static void writeAscii(byte[] buf, int off, String s) {
        for (int i = 0; i < s.length(); i++) {
            buf[off + i] = (byte) s.charAt(i);
        }
    }

    // Formats magnitude with leading Z/comma suppression, intDigits integer positions, scale fraction digits.
    private static String formatCommaZ(BigDecimal value, int intDigits, int scale) {
        BigDecimal v = value.setScale(scale, RoundingMode.DOWN).abs();
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger u = v.unscaledValue().remainder(mod);
        String raw = u.toString();
        while (raw.length() < intDigits + scale) {
            raw = "0" + raw;
        }
        String intPart = raw.substring(0, intDigits);
        String fracPart = raw.substring(intDigits);

        StringBuilder sb = new StringBuilder();
        boolean started = false;
        for (int i = 0; i < intDigits; i++) {
            char c = intPart.charAt(i);
            boolean isLast = (i == intDigits - 1);
            if (!started && c == '0' && !isLast) {
                sb.append(' ');
            } else {
                started = true;
                sb.append(c);
            }
            int remaining = intDigits - 1 - i;
            if (remaining > 0 && remaining % 3 == 0) {
                sb.append(started ? ',' : ' ');
            }
        }
        if (scale > 0) {
            sb.append('.').append(fracPart);
        }
        return sb.toString();
    }

    // Formats with floating prefix symbol ('$' always shown, '-' only shown when negative).
    private static String formatFloatingSign(BigDecimal value, int intDigits, int scale, char sym) {
        boolean neg = value.signum() < 0;
        boolean showSym = (sym == '$') || neg;
        BigDecimal v = value.setScale(scale, RoundingMode.DOWN).abs();
        BigInteger mod = BigInteger.TEN.pow(intDigits + scale);
        BigInteger u = v.unscaledValue().remainder(mod);
        String raw = u.toString();
        while (raw.length() < intDigits + scale) {
            raw = "0" + raw;
        }
        String intPart = raw.substring(0, intDigits);
        String fracPart = raw.substring(intDigits);

        // Build full template of length (1 + intDigits + commas + (scale > 0 ? 1 + scale : 0))
        StringBuilder sb = new StringBuilder();
        // Leading slot for leftmost floating symbol (plus suppressed comma slot if intDigits is a multiple of 3)
        sb.append(' ');
        if (intDigits % 3 == 0) {
            sb.append(' ');
        }
        boolean started = false;
        for (int i = 0; i < intDigits; i++) {
            char c = intPart.charAt(i);
            boolean isLast = (i == intDigits - 1);
            if (!started && c == '0' && !isLast) {
                sb.append(' ');
            } else {
                started = true;
                sb.append(c);
            }
            int remaining = intDigits - 1 - i;
            if (remaining > 0 && remaining % 3 == 0) {
                sb.append(started ? ',' : ' ');
            }
        }
        if (scale > 0) {
            sb.append('.').append(fracPart);
        }
        if (showSym) {
            // Place symbol immediately before the first non-space character
            int firstNonSpace = 0;
            while (firstNonSpace < sb.length() && sb.charAt(firstNonSpace) == ' ') {
                firstNonSpace++;
            }
            sb.setCharAt(firstNonSpace - 1, sym);
        }
        return sb.toString();
    }
}
