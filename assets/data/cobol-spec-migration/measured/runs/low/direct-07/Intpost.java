import java.io.IOException;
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

    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal ZERO_2 = new BigDecimal("0.00");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_FEE_MIN_BAL = new BigDecimal("1000.00");
    private static final BigDecimal CK_FEE_AMT = new BigDecimal("7.50");
    private static final BigDecimal EXC_WD_RATE = new BigDecimal("2.50");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");

    private static final int PARM_LEN = 20;
    private static final int RATE_LEN = 20;
    private static final int ACCT_LEN = 80;
    private static final int TXN_LEN = 40;

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Date work
    private int dwYyyy, dwMm, dwDd, dwDayNo, dwQuot, dwRem;

    // Input buffers
    private byte[] acctData;
    private int acctPos = 0;
    private boolean acctEof = false;
    private byte[] txnData;
    private int txnPos = 0;
    private boolean txnEof = false;

    // Current account record fields
    private byte[] acctRec = new byte[ACCT_LEN];
    private int acNo;
    private String acType;
    private String acBranch;
    private int acOpenYy, acOpenMm, acOpenDd;
    private BigDecimal acBal;
    private BigDecimal acLastInt;
    private char acStatus;
    private BigDecimal acYtdInt;
    private String acName;

    // Current txn record fields
    private byte[] txnRec = new byte[TXN_LEN];
    private String txnStr;
    private int txNo;
    private String txDate;
    private char txCode;
    private String txAmtRaw;
    private BigDecimal txAmt;

    // Work areas
    private int prmMm;
    private String prmRunDate;
    private char prmFeeSw;
    private int wsPrevNo = 0;
    private String wsPrevBranch = "\u0000\u0000\u0000\u0000";
    private String wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = ZERO_2;
    private long wsAvg = 0;
    private BigDecimal wsInt = ZERO_2;
    private BigDecimal wsTax = new BigDecimal("0.0");
    private BigDecimal wsFee = ZERO_2;
    private BigDecimal wsExcFee = ZERO_2;
    private String wsRejCode = "  ";
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = ZERO_2;
    private BigDecimal brInt = ZERO_2;
    private int gtCnt = 0;
    private BigDecimal gtBal = ZERO_2;
    private BigDecimal gtInt = ZERO_2;

    // Output buffers
    private final StringBuilder newOut = new StringBuilder();
    private final StringBuilder rejOut = new StringBuilder();
    private final StringBuilder rptOut = new StringBuilder();

    private int returnCode = 0;

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        Intpost prog = new Intpost();
        prog.run(dir);
        System.exit(prog.returnCode);
    }

    private void run(Path dir) throws IOException {
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length >= PARM_LEN) {
            String parm = new String(parmData, 0, PARM_LEN, StandardCharsets.ISO_8859_1);
            prmRunDate = parm.substring(0, 8);
            int prmYyyy = Integer.parseInt(parm.substring(0, 4));
            prmMm = Integer.parseInt(parm.substring(4, 6));
            int prmDd = Integer.parseInt(parm.substring(6, 8));
            prmFeeSw = parm.charAt(8);

            // 1100-LOAD-RATE
            int rPos = 0;
            while (rPos + RATE_LEN <= rateData.length) {
                if (rateCnt < 12) {
                    String rec = new String(rateData, rPos, RATE_LEN, StandardCharsets.ISO_8859_1);
                    reType[rateCnt] = rec.substring(0, 2);
                    reMin[rateCnt] = Long.parseLong(rec.substring(2, 11));
                    reRate[rateCnt] = new BigDecimal(rec.substring(11, 12) + "." + rec.substring(12, 16));
                    rateCnt++;
                }
                rPos += RATE_LEN;
            }

            dwYyyy = prmYyyy;
            dwMm = prmMm;
            dwDd = prmDd;
            dayNumber();
            wsRunDay = dwDayNo;
            wsYearDays = (dwRem == 0) ? 366 : 365;

            dwDd = 1;
            wsStartDate = String.format("%04d%02d%02d", dwYyyy, dwMm, dwDd);
            dayNumber();
            wsStartDay = dwDayNo;

            readAcct();
            readTxn();

            while (!acctEof) {
                if (acNo <= wsPrevNo) {
                    returnCode = 16;
                    break;
                }
                wsPrevNo = acNo;
                if (!acBranch.equals(wsPrevBranch)) {
                    if (!"\u0000\u0000\u0000\u0000".equals(wsPrevBranch)) {
                        writeBranchTotal();
                    }
                    wsPrevBranch = acBranch;
                }
                wsAccum = ZERO_2;
                wsWdCnt = 0;
                wsInt = ZERO_2;
                wsTax = new BigDecimal("0.0");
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
                    processInterest();
                    processFees();
                }
                writeAccount();
                readAcct();
            }

            if (returnCode == 0) {
                while (!txnEof) {
                    processOrphan();
                }
                writeBranchTotal();
                writeRptTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
            }
        } else {
            returnCode = 12;
        }

        Files.write(dir.resolve("ACCTOUT"), newOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("REJOUT"), rejOut.toString().getBytes(StandardCharsets.ISO_8859_1));
        Files.write(dir.resolve("RPTOUT"), rptOut.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private void readAcct() {
        if (acctPos + ACCT_LEN > acctData.length) {
            acctEof = true;
            return;
        }
        System.arraycopy(acctData, acctPos, acctRec, 0, ACCT_LEN);
        acctPos += ACCT_LEN;
        String s = new String(acctRec, StandardCharsets.ISO_8859_1);
        acNo = Integer.parseInt(s.substring(0, 8));
        acType = s.substring(8, 10);
        acBranch = s.substring(10, 14);
        acOpenYy = Integer.parseInt(s.substring(14, 16));
        acOpenMm = Integer.parseInt(s.substring(16, 18));
        acOpenDd = Integer.parseInt(s.substring(18, 20));
        acBal = parseSigned(s.substring(20, 31), 2);
        acLastInt = parseSigned(s.substring(31, 40), 2);
        acStatus = s.charAt(40);
        acYtdInt = parseSigned(s.substring(41, 48), 2);
        acName = s.substring(48, 68);
    }

    private void readTxn() {
        if (txnPos + TXN_LEN > txnData.length) {
            txnEof = true;
            return;
        }
        System.arraycopy(txnData, txnPos, txnRec, 0, TXN_LEN);
        txnPos += TXN_LEN;
        txnStr = new String(txnRec, StandardCharsets.ISO_8859_1);
        txNo = Integer.parseInt(txnStr.substring(0, 8));
        txDate = txnStr.substring(8, 16);
        txCode = txnStr.charAt(16);
        txAmtRaw = txnStr.substring(17, 26);
        if (isNumeric(txAmtRaw)) {
            txAmt = new BigDecimal(txAmtRaw).movePointLeft(2);
        } else {
            txAmt = null;
        }
    }

    private void processOrphan() {
        wsRejCode = "E1";
        writeReject();
        readTxn();
    }

    private void processTxn() {
        wsRejCode = "  ";
        if (txAmt == null) {
            wsRejCode = "E2";
            writeReject();
            readTxn();
            return;
        }
        if (txDate.compareTo(wsStartDate) < 0 || txDate.compareTo(prmRunDate) > 0) {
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
        dwYyyy = Integer.parseInt(txDate.substring(0, 4));
        dwMm = Integer.parseInt(txDate.substring(4, 6));
        dwDd = Integer.parseInt(txDate.substring(6, 8));
        dayNumber();
        int wsTxnDay = dwDayNo;
        int wsDays = wsTxnDay - wsLastDay;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        wsLastDay = wsTxnDay;

        switch (txCode) {
            case 'D' -> {
                BigDecimal next = acBal.add(txAmt);
                if (next.abs().compareTo(MAX_BAL) > 0) {
                    wsRejCode = "E6";
                } else {
                    acBal = next;
                }
            }
            case 'W' -> {
                acBal = acBal.subtract(txAmt);
                wsWdCnt = Math.abs(wsWdCnt + 1) % 10;
            }
            case 'R' -> {
                acBal = acBal.add(txAmt);
                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
            }
            case 'F' -> acBal = acBal.subtract(txAmt);
            default -> wsRejCode = "E3";
        }
        if (!"  ".equals(wsRejCode)) {
            writeReject();
        }
        readTxn();
    }

    private void processInterest() {
        int wsDays = wsRunDay - wsLastDay + 1;
        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
        if (acStatus == 'H') {
            return;
        }
        if (wsAccum.signum() < 0) {
            wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                    .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
        } else {
            wsDays = wsRunDay - wsStartDay + 1;
            wsAvg = wsAccum.divide(BigDecimal.valueOf(wsDays), 0, RoundingMode.HALF_UP).longValue();
            for (int i = 0; i < rateCnt; i++) {
                if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                    wsRate = reRate[i];
                }
            }
            applyLoyalty();
            BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
            wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
            wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
            if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                wsTax = new BigDecimal("0.0");
            }
        }
        acBal = acBal.add(wsInt).subtract(wsTax).setScale(2, RoundingMode.DOWN);
        acLastInt = wsInt;
        BigDecimal nextYtd = acYtdInt.add(wsInt);
        if (nextYtd.abs().compareTo(MAX_YTD_INT) > 0) {
            wsFlag = '*';
        } else {
            acYtdInt = nextYtd;
        }
    }

    private void applyLoyalty() {
        dwYyyy = (acOpenYy < 50) ? 2000 + acOpenYy : 1900 + acOpenYy;
        dwMm = acOpenMm;
        dwDd = acOpenDd;
        dayNumber();
        int wsAge = wsRunDay - dwDayNo;
        if ("SV".equals(acType) && wsAge > 1095) {
            wsRate = wsRate.add(LOYALTY_BONUS);
        }
    }

    private void processFees() {
        if ("CK".equals(acType) && prmFeeSw == 'Y' && acBal.compareTo(CK_FEE_MIN_BAL) < 0) {
            wsFee = CK_FEE_AMT;
            if (acBal.compareTo(wsFee) < 0) {
                wsFee = acBal.abs();
            }
            acBal = acBal.subtract(wsFee);
        }
        if ("SV".equals(acType) && wsWdCnt > 6) {
            wsExcFee = EXC_WD_RATE.multiply(BigDecimal.valueOf(wsWdCnt - 6)).setScale(2, RoundingMode.DOWN);
            acBal = acBal.subtract(wsExcFee);
        }
    }

    private void writeAccount() {
        String base = new String(acctRec, StandardCharsets.ISO_8859_1);
        newOut.append(base, 0, 20);
        newOut.append(formatSigned(acBal, 11, 2));
        newOut.append(formatSigned(acLastInt, 9, 2));
        newOut.append(acStatus);
        newOut.append(formatSigned(acYtdInt, 7, 2));
        newOut.append(base, 48, 80);

        wsFee = wsFee.add(wsExcFee);
        StringBuilder line = new StringBuilder(90);
        line.append(String.format("%08d", acNo)).append(' ');
        line.append(padRight(acName, 12)).append(' ');
        line.append(formatBal(acBal)).append(' ');
        line.append(formatIntCr(wsInt)).append(' ');
        line.append(formatTax(wsTax)).append(' ');
        line.append(formatFee(wsFee)).append(' ');
        line.append(formatRate(wsRate)).append(' ');
        line.append(wsFlag);
        line.append("                   ");
        rptOut.append(line);

        brCnt++;
        gtCnt++;
        brBal = brBal.add(acBal);
        gtBal = gtBal.add(acBal);
        brInt = brInt.add(wsInt);
        gtInt = gtInt.add(wsInt);
    }

    private void writeBranchTotal() {
        writeRptTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private void writeRptTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal intl) {
        StringBuilder line = new StringBuilder(90);
        line.append(padRight(text, 8)).append(' ');
        line.append(padRight(branch, 4)).append(' ');
        line.append(formatCnt(cnt)).append(' ');
        line.append(formatTotalBal(bal)).append(' ');
        line.append(formatTotalInt(intl));
        line.append("                                  ");
        rptOut.append(line);
    }

    private void writeReject() {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        rejOut.append(String.format("%04d", wsRejSeq));
        rejOut.append(wsRejCode);
        rejOut.append(txnStr);
        rejOut.append("    ");
    }

    private void dayNumber() {
        dwQuot = dwYyyy / 4;
        dwRem = dwYyyy % 4;
        dwDayNo = dwYyyy * 365 + dwQuot + CUM_DAY[dwMm - 1] + dwDd;
        if (dwRem == 0 && dwMm < 3) {
            dwDayNo--;
        }
    }

    private static boolean isNumeric(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static BigDecimal parseSigned(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
        boolean neg = false;
        int digit;
        if (last >= '0' && last <= '9') {
            digit = last - '0';
        } else if (last == '{') {
            digit = 0;
        } else if (last >= 'A' && last <= 'I') {
            digit = last - 'A' + 1;
        } else if (last == '}') {
            digit = 0;
            neg = true;
        } else if (last >= 'J' && last <= 'R') {
            digit = last - 'J' + 1;
            neg = true;
        } else {
            throw new IllegalArgumentException("Invalid overpunch char: " + last);
        }
        String digits = s.substring(0, len - 1) + digit;
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatSigned(BigDecimal val, int totalDigits, int scale) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN);
        String digits = scaled.unscaledValue().toString();
        if (digits.length() > totalDigits) {
            digits = digits.substring(digits.length() - totalDigits);
        }
        String padded = "0".repeat(totalDigits - digits.length()) + digits;
        int lastDigit = padded.charAt(totalDigits - 1) - '0';
        char over = neg ? NEG_OVERPUNCH[lastDigit] : POS_OVERPUNCH[lastDigit];
        return padded.substring(0, totalDigits - 1) + over;
    }

    private static String padRight(String s, int width) {
        if (s.length() >= width) {
            return s.substring(0, width);
        }
        return s + " ".repeat(width - s.length());
    }

    private static String padLeft(String s, int width) {
        if (s.length() >= width) {
            return s.substring(s.length() - width);
        }
        return " ".repeat(width - s.length()) + s;
    }

    private static String withCommas(long intPart) {
        return String.format("%,d", intPart);
    }

    // PIC Z,ZZZ,ZZ9.99- (13 chars)
    private static String formatBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue();
        long intPart = unscaled / 100;
        long fracPart = unscaled % 100;
        String num = String.format("%s.%02d%c", withCommas(intPart), fracPart, neg ? '-' : ' ');
        return padLeft(num, 13);
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatIntCr(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue();
        long intPart = unscaled / 100;
        long fracPart = unscaled % 100;
        String num = String.format("%s.%02d%s", withCommas(intPart), fracPart, neg ? "CR" : "  ");
        return padLeft(num, 11);
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatTax(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(1, RoundingMode.DOWN);
        if (abs.signum() == 0) {
            return "       ";
        }
        long unscaled = abs.unscaledValue().longValue();
        long intPart = unscaled / 10;
        long fracPart = unscaled % 10;
        String num = String.format("%s.%d", withCommas(intPart), fracPart);
        return padLeft(num, 7);
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatFee(BigDecimal val) {
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        if (abs.signum() == 0) {
            return "      ";
        }
        long unscaled = abs.unscaledValue().longValue();
        long intPart = unscaled / 100;
        long fracPart = unscaled % 100;
        String num = String.format("%d.%02d", intPart, fracPart);
        return padLeft(num, 6);
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRate(BigDecimal val) {
        return val.abs().setScale(4, RoundingMode.DOWN).toPlainString();
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatCnt(int cnt) {
        return padLeft(withCommas(cnt), 6);
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatTotalBal(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue();
        long intPart = unscaled / 100;
        long fracPart = unscaled % 100;
        String num = String.format("$%s.%02d%c", withCommas(intPart), fracPart, neg ? '-' : ' ');
        return padLeft(num, 18);
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatTotalInt(BigDecimal val) {
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long unscaled = abs.unscaledValue().longValue();
        long intPart = unscaled / 100;
        long fracPart = unscaled % 100;
        String num = String.format("%s.%02d", withCommas(intPart), fracPart);
        String padded = padLeft(num, 15);
        return (neg ? "-" : " ") + padded;
    }
}
