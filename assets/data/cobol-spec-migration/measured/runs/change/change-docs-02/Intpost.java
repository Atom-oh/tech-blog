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
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_MIN_BAL = new BigDecimal("1000");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_WD_UNIT_FEE = new BigDecimal("3.00");
    private static final BigDecimal AC_BAL_MAX = new BigDecimal("999999999.99");
    private static final BigDecimal AC_YTD_MAX = new BigDecimal("99999.99");
    private static final String POS_OVERPUNCH = "{ABCDEFGHI";
    private static final String NEG_OVERPUNCH = "}JKLMNOPQR";

    private static final byte[] LOW_BRANCH = {0, 0, 0, 0};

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

    private final Path dir;
    private byte[] acctOut = new byte[0];
    private final List<byte[]> acctOutRecords = new ArrayList<>();
    private final List<byte[]> rejOutRecords = new ArrayList<>();
    private final List<byte[]> rptOutRecords = new ArrayList<>();

    private byte[] parmData;
    private byte[] rateData;
    private byte[] acctData;
    private byte[] txnData;
    private int rateOffset = 0;
    private int acctOffset = 0;
    private int txnOffset = 0;

    private boolean acctEof = false;
    private boolean txnEof = false;
    private byte[] curAcct = null;
    private byte[] curTxn = null;

    private final List<RateEntry> rateTable = new ArrayList<>();

    private int prmRunDate;
    private int prmYyyy;
    private int prmMm;
    private int prmDd;
    private char prmFeeSw;

    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;

    private long wsPrevNo = 0;
    private byte[] wsPrevBranch = LOW_BRANCH.clone();

    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int wsWdCnt = 0;
    private BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
    private BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private char wsFlag = ' ';
    private int wsRejSeq = 0;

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
        if (args.length < 1) {
            System.exit(1);
        }
        Intpost app = new Intpost(Path.of(args[0]));
        int rc = app.run();
        System.exit(rc);
    }

    private int run() throws IOException {
        parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            writeOutputs();
            return 12;
        }

        // Load PARMIN
        String runDateStr = slice(parmData, 0, 8);
        prmRunDate = Integer.parseInt(runDateStr);
        prmYyyy = Integer.parseInt(runDateStr.substring(0, 4));
        prmMm = Integer.parseInt(runDateStr.substring(4, 6));
        prmDd = Integer.parseInt(runDateStr.substring(6, 8));
        prmFeeSw = (char) (parmData[8] & 0xFF);

        // Load RATEIN (max 12 entries)
        while (rateOffset + 20 <= rateData.length) {
            byte[] rec = Arrays.copyOfRange(rateData, rateOffset, rateOffset + 20);
            rateOffset += 20;
            if (rateTable.size() < 12) {
                String rtType = slice(rec, 0, 2);
                BigDecimal rtMin = new BigDecimal(slice(rec, 2, 9));
                BigDecimal rtRate = parseUnsigned(slice(rec, 11, 5), 4);
                rateTable.add(new RateEntry(rtType, rtMin, rtRate));
            }
        }

        DayResult runRes = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = runRes.dayNo;
        wsYearDays = (runRes.rem == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1).dayNo;

        readAcct();
        readTxn();

        while (!acctEof) {
            long acNo = Long.parseLong(slice(curAcct, 0, 8));
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + slice(curAcct, 0, 8));
                writeOutputs();
                return 16;
            }
            wsPrevNo = acNo;

            byte[] acBranch = Arrays.copyOfRange(curAcct, 10, 14);
            if (!Arrays.equals(acBranch, wsPrevBranch)) {
                if (!Arrays.equals(wsPrevBranch, LOW_BRANCH)) {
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
            // NOTE: wsRate is intentionally NOT reset!

            String acType = slice(curAcct, 8, 2);
            int acOpenYy = Integer.parseInt(slice(curAcct, 14, 2));
            int acOpenMm = Integer.parseInt(slice(curAcct, 16, 2));
            int acOpenDd = Integer.parseInt(slice(curAcct, 18, 2));
            BigDecimal acBal = parseSignedEbcdic(curAcct, 20, 11, 2);
            BigDecimal acLastInt = parseSignedEbcdic(curAcct, 31, 9, 2);
            char acStatus = (char) (curAcct[40] & 0xFF);
            BigDecimal acYtdInt = parseSignedEbcdic(curAcct, 41, 7, 2);
            String acName = slice(curAcct, 48, 20);

            // Orphan txns with TX-NO < AC-NO
            while (!txnEof && Long.parseLong(slice(curTxn, 0, 8)) < acNo) {
                reject("E1");
                readTxn();
            }

            // Matching txns with TX-NO == AC-NO
            while (!txnEof && Long.parseLong(slice(curTxn, 0, 8)) == acNo) {
                String rejCode = null;
                String txAmtStr = slice(curTxn, 17, 9);
                int txDate = Integer.parseInt(slice(curTxn, 8, 8));
                if (!isNumeric(txAmtStr)) {
                    rejCode = "E2";
                } else if (txDate < wsStartDate || txDate > prmRunDate) {
                    rejCode = "E4";
                } else if (acStatus == 'C') {
                    rejCode = "E5";
                } else {
                    int txYyyy = txDate / 10000;
                    int txMm = (txDate / 100) % 100;
                    int txDd = txDate % 100;
                    int wsTxnDay = dayNumber(txYyyy, txMm, txDd).dayNo;
                    int wsDays = wsTxnDay - wsLastDay;
                    wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
                    wsLastDay = wsTxnDay;

                    BigDecimal txAmt = parseUnsigned(txAmtStr, 2);
                    char txCode = (char) (curTxn[16] & 0xFF);
                    switch (txCode) {
                        case 'D': {
                            BigDecimal nextBal = acBal.add(txAmt);
                            if (nextBal.abs().compareTo(AC_BAL_MAX) > 0) {
                                rejCode = "E6";
                            } else {
                                acBal = nextBal;
                            }
                            break;
                        }
                        case 'W':
                            acBal = acBal.subtract(txAmt);
                            wsWdCnt = (wsWdCnt + 1) % 100;
                            break;
                        case 'R':
                            acBal = acBal.add(txAmt);
                            wsWdCnt = Math.abs(wsWdCnt - 1) % 100;
                            break;
                        case 'F':
                            acBal = acBal.subtract(txAmt);
                            break;
                        default:
                            rejCode = "E3";
                            break;
                    }
                }
                if (rejCode != null) {
                    reject(rejCode);
                }
                readTxn();
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            }

            if (acStatus != 'C') {
                // 4000-INTEREST
                int remDays = wsRunDay - wsLastDay + 1;
                wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(remDays)));
                if (acStatus != 'H') {
                    boolean postOnly = false;
                    if (wsAccum.compareTo(ZERO) < 0) {
                        wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                        postOnly = true;
                    }
                    if (!postOnly) {
                        int totalDays = wsRunDay - wsStartDay + 1;
                        BigDecimal wsAvg = wsAccum.divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP);
                        for (RateEntry re : rateTable) {
                            if (re.type.equals(acType) && wsAvg.compareTo(re.min) >= 0) {
                                wsRate = re.rate;
                            }
                        }
                        // 4200-LOYALTY
                        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                        int wsOpenDay = dayNumber(openYyyy, acOpenMm, acOpenDd).dayNo;
                        int wsAge = wsRunDay - wsOpenDay;
                        if ("SV".equals(acType) && wsAge > 1095) {
                            wsRate = wsRate.add(LOYALTY_BONUS);
                        }
                        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                        wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                        if (wsTax.compareTo(ONE) < 0) {
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
                        }
                    }
                    // 4000-POST
                    acBal = acBal.add(wsInt).subtract(wsTax);
                    acLastInt = wsInt;
                    BigDecimal nextYtd = acYtdInt.add(wsInt);
                    if (nextYtd.abs().compareTo(AC_YTD_MAX) > 0) {
                        wsFlag = '*';
                    } else {
                        acYtdInt = nextYtd;
                    }
                }

                // 5000-FEES
                if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(CK_MIN_BAL) < 0) {
                    wsFee = CK_FEE;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
                    }
                    acBal = acBal.subtract(wsFee);
                }
                if ("SV".equals(acType) && wsWdCnt > 8) {
                    wsExcFee = EXC_WD_UNIT_FEE.multiply(BigDecimal.valueOf(wsWdCnt - 8))
                            .setScale(2, RoundingMode.DOWN);
                    acBal = acBal.subtract(wsExcFee);
                }
            }

            // 2000-WRITE
            writeSignedEbcdic(curAcct, 20, 11, 2, acBal);
            writeSignedEbcdic(curAcct, 31, 9, 2, acLastInt);
            writeSignedEbcdic(curAcct, 41, 7, 2, acYtdInt);
            acctOutRecords.add(curAcct);

            wsFee = wsFee.add(wsExcFee);
            writeDetail(slice(curAcct, 0, 8), acName.substring(0, 12), acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            readAcct();
        }

        // Remaining orphan txns
        while (!txnEof) {
            reject("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotal("TOTAL   ", new byte[]{' ', ' ', ' ', ' '}, gtCnt, gtBal, gtInt);
        writeOutputs();
        return 0;
    }

    private void readAcct() {
        if (acctOffset + 80 <= acctData.length) {
            curAcct = Arrays.copyOfRange(acctData, acctOffset, acctOffset + 80);
            acctOffset += 80;
            acctEof = false;
        } else {
            curAcct = null;
            acctEof = true;
        }
    }

    private void readTxn() {
        if (txnOffset + 40 <= txnData.length) {
            curTxn = Arrays.copyOfRange(txnData, txnOffset, txnOffset + 40);
            txnOffset += 40;
            txnEof = false;
        } else {
            curTxn = null;
            txnEof = true;
        }
    }

    private void reject(String code) {
        wsRejSeq++;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        byte[] seq = String.format("%04d", wsRejSeq % 10000).getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(seq, 0, rec, 0, 4);
        byte[] c = code.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(c, 0, rec, 4, 2);
        System.arraycopy(curTxn, 0, rec, 6, 40);
        rejOutRecords.add(rec);
    }

    private void writeBranchTotal() {
        writeTotal("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeTotal(String text, byte[] branch, int cnt, BigDecimal bal, BigDecimal intl) {
        byte[] rec = new byte[90];
        Arrays.fill(rec, (byte) ' ');
        int pos = 0;
        System.arraycopy(text.getBytes(StandardCharsets.ISO_8859_1), 0, rec, pos, 8);
        pos += 9;
        System.arraycopy(branch, 0, rec, pos, 4);
        pos += 5;
        String cntStr = formatPic("ZZ,ZZ9", cnt, false);
        System.arraycopy(cntStr.getBytes(StandardCharsets.ISO_8859_1), 0, rec, pos, 6);
        pos += 7;
        String balStr = formatDollarTrailingMinus(bal);
        System.arraycopy(balStr.getBytes(StandardCharsets.ISO_8859_1), 0, rec, pos, 18);
        pos += 19;
        String intStr = formatLeadingMinus(intl);
        System.arraycopy(intStr.getBytes(StandardCharsets.ISO_8859_1), 0, rec, pos, 16);
        rptOutRecords.add(rec);
    }

    private void writeDetail(String no, String name12, BigDecimal bal, BigDecimal intl,
                             BigDecimal tax, BigDecimal fee, BigDecimal rate, char flag) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(no).append(' ');
        sb.append(name12).append(' ');
        sb.append(formatBalTrailingMinus(bal)).append(' ');
        sb.append(formatIntCr(intl)).append(' ');
        if (tax.compareTo(ZERO) == 0) {
            sb.append("       ");
        } else {
            sb.append(formatTax(tax));
        }
        sb.append(' ');
        if (fee.compareTo(ZERO) == 0) {
            sb.append("      ");
        } else {
            sb.append(formatFee(fee));
        }
        sb.append(' ');
        sb.append(rate.setScale(4, RoundingMode.DOWN).toPlainString());
        sb.append(' ');
        sb.append(flag);
        while (sb.length() < 90) {
            sb.append(' ');
        }
        rptOutRecords.add(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static String formatPic(String pattern, long value, boolean padZero) {
        String digits = Long.toString(Math.abs(value));
        int numSlots = 0;
        for (int i = 0; i < pattern.length(); i++) {
            char ch = pattern.charAt(i);
            if (ch == 'Z' || ch == '9') numSlots++;
        }
        if (digits.length() < numSlots) {
            digits = "0".repeat(numSlots - digits.length()) + digits;
        } else if (digits.length() > numSlots) {
            digits = digits.substring(digits.length() - numSlots);
        }
        char[] out = pattern.toCharArray();
        int di = 0;
        boolean started = padZero;
        for (int i = 0; i < out.length; i++) {
            char ch = out[i];
            if (ch == 'Z' || ch == '9') {
                char d = digits.charAt(di++);
                if (ch == 'Z' && !started && d == '0') {
                    out[i] = ' ';
                } else {
                    started = true;
                    out[i] = d;
                }
            } else if (ch == ',') {
                if (!started) {
                    out[i] = ' ';
                }
            }
        }
        return new String(out);
    }

    private static String formatBalTrailingMinus(BigDecimal val) {
        boolean neg = val.compareTo(ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = abs.toPlainString().replace(".", "");
        String main = formatPic("Z,ZZZ,ZZ9.99", Long.parseLong(s), false);
        return main + (neg ? "-" : " ");
    }

    private static String formatIntCr(BigDecimal val) {
        boolean neg = val.compareTo(ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = abs.toPlainString().replace(".", "");
        String main = formatPic("ZZ,ZZ9.99", Long.parseLong(s), false);
        return main + (neg ? "CR" : "  ");
    }

    private static String formatTax(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(1, RoundingMode.DOWN);
        String s = abs.toPlainString().replace(".", "");
        return formatPic("Z,ZZ9.9", Long.parseLong(s), false);
    }

    private static String formatFee(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String s = abs.toPlainString().replace(".", "");
        return formatPic("ZZ9.99", Long.parseLong(s), false);
    }

    private static String formatDollarTrailingMinus(BigDecimal val) {
        boolean neg = val.compareTo(ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = abs.toPlainString().replace(".", "");
        // $$,$$$,$$$,$$9.99 (13 digit slots)
        String pattern = "$$,$$$,$$$,$$9.99";
        int numSlots = 13;
        if (digits.length() < numSlots) {
            digits = "0".repeat(numSlots - digits.length()) + digits;
        } else if (digits.length() > numSlots) {
            digits = digits.substring(digits.length() - numSlots);
        }
        char[] out = pattern.toCharArray();
        int di = 0;
        boolean started = false;
        int lastSuppressed = -1;
        for (int i = 0; i < out.length; i++) {
            char ch = out[i];
            if (ch == '$' || ch == '9') {
                char d = digits.charAt(di++);
                if (ch == '$' && !started && d == '0') {
                    out[i] = ' ';
                    lastSuppressed = i;
                } else {
                    started = true;
                    out[i] = d;
                }
            } else if (ch == ',') {
                if (!started) {
                    out[i] = ' ';
                    lastSuppressed = i;
                }
            }
        }
        if (lastSuppressed >= 0) {
            out[lastSuppressed] = '$';
        }
        return new String(out) + (neg ? "-" : " ");
    }

    private static String formatLeadingMinus(BigDecimal val) {
        boolean neg = val.compareTo(ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = abs.toPlainString().replace(".", "");
        // -,---,---,--9.99 (12 digit slots)
        String pattern = "-,---,---,--9.99";
        int numSlots = 12;
        if (digits.length() < numSlots) {
            digits = "0".repeat(numSlots - digits.length()) + digits;
        } else if (digits.length() > numSlots) {
            digits = digits.substring(digits.length() - numSlots);
        }
        char[] out = pattern.toCharArray();
        int di = 0;
        boolean started = false;
        int lastSuppressed = -1;
        for (int i = 0; i < out.length; i++) {
            char ch = out[i];
            if (ch == '-' || ch == '9') {
                char d = digits.charAt(di++);
                if (ch == '-' && !started && d == '0') {
                    out[i] = ' ';
                    lastSuppressed = i;
                } else {
                    started = true;
                    out[i] = d;
                }
            } else if (ch == ',') {
                if (!started) {
                    out[i] = ' ';
                    lastSuppressed = i;
                }
            }
        }
        if (neg && lastSuppressed >= 0) {
            out[lastSuppressed] = '-';
        }
        return new String(out);
    }

    private void writeOutputs() throws IOException {
        Files.write(dir.resolve("ACCTOUT"), concat(acctOutRecords));
        Files.write(dir.resolve("REJOUT"), concat(rejOutRecords));
        Files.write(dir.resolve("RPTOUT"), concat(rptOutRecords));
    }

    private static byte[] concat(List<byte[]> list) {
        int total = 0;
        for (byte[] b : list) total += b.length;
        byte[] out = new byte[total];
        int pos = 0;
        for (byte[] b : list) {
            System.arraycopy(b, 0, out, pos, b.length);
            pos += b.length;
        }
        return out;
    }

    private static String slice(byte[] data, int off, int len) {
        return new String(data, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isNumeric(String s) {
        if (s.isEmpty()) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static BigDecimal parseUnsigned(String s, int scale) {
        BigDecimal unscaled = new BigDecimal(s);
        return unscaled.movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
    }

    private static BigDecimal parseSignedEbcdic(byte[] data, int off, int len, int scale) {
        String s = slice(data, off, len);
        char last = s.charAt(len - 1);
        boolean neg = false;
        char lastDigit = last;
        int posIdx = POS_OVERPUNCH.indexOf(last);
        int negIdx = NEG_OVERPUNCH.indexOf(last);
        if (posIdx >= 0) {
            lastDigit = (char) ('0' + posIdx);
        } else if (negIdx >= 0) {
            lastDigit = (char) ('0' + negIdx);
            neg = true;
        }
        String digits = s.substring(0, len - 1) + lastDigit;
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale).setScale(scale, RoundingMode.DOWN);
        return neg ? val.negate() : val;
    }

    private static void writeSignedEbcdic(byte[] data, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.compareTo(ZERO) < 0;
        BigDecimal abs = val.abs().setScale(scale, RoundingMode.DOWN);
        String digits = abs.toPlainString().replace(".", "");
        if (digits.length() < len) {
            digits = "0".repeat(len - digits.length()) + digits;
        } else if (digits.length() > len) {
            digits = digits.substring(digits.length() - len);
        }
        for (int i = 0; i < len - 1; i++) {
            data[off + i] = (byte) digits.charAt(i);
        }
        int lastDigit = digits.charAt(len - 1) - '0';
        char overpunch = neg ? NEG_OVERPUNCH.charAt(lastDigit) : POS_OVERPUNCH.charAt(lastDigit);
        data[off + len - 1] = (byte) overpunch;
    }

    private static class DayResult {
        final int dayNo;
        final int rem;

        DayResult(int dayNo, int rem) {
            this.dayNo = dayNo;
            this.rem = rem;
        }
    }

    private static DayResult dayNumber(int yyyy, int mm, int dd) {
        int q = yyyy / 4;
        int r = yyyy % 4;
        int dayNo = yyyy * 365 + q + CUM_DAY[mm - 1] + dd;
        if (r == 0 && mm < 3) {
            dayNo -= 1;
        }
        return new DayResult(dayNo, r);
    }
}
