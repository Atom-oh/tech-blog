import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;

public class Intpost {
    private static final int[] CUM_DAY = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal OVERDRAFT_RATE = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal CK_MIN_BAL = new BigDecimal("1000");
    private static final BigDecimal CK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");

    private static final char[] POS_OVER = {'{', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'};
    private static final char[] NEG_OVER = {'}', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R'};

    // File data
    private byte[] acctOutBuf;
    private int acctOutLen;
    private byte[] rejOutBuf;
    private int rejOutLen;
    private byte[] rptOutBuf;
    private int rptOutLen;

    // Rate table
    private int rateCnt = 0;
    private final String[] reType = new String[12];
    private final long[] reMin = new long[12];
    private final BigDecimal[] reRate = new BigDecimal[12];

    // Work areas
    private long wsPrevNo = 0;
    private String wsPrevBranch = "\0\0\0\0";
    private int wsStartDate;
    private int wsStartDay;
    private int wsRunDay;
    private int wsLastDay;
    private int wsYearDays;
    private int wsWdCnt;
    private BigDecimal wsRate = new BigDecimal("0.0000");
    private BigDecimal wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
    private BigDecimal wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int wsRejSeq = 0;
    private char wsFlag = ' ';

    // Totals
    private int brCnt = 0;
    private BigDecimal brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private int gtCnt = 0;
    private BigDecimal gtBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    private BigDecimal gtInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        int rc = new Intpost().run(dir);
        System.exit(rc);
    }

    private int run(Path dir) throws IOException {
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        byte[] acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        byte[] txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        acctOutBuf = new byte[acctData.length];
        acctOutLen = 0;
        rejOutBuf = new byte[(txnData.length / 40) * 50];
        rejOutLen = 0;
        rptOutBuf = new byte[((acctData.length / 80) * 2 + 2) * 90];
        rptOutLen = 0;

        int returnCode = 0;

        if (parmData.length < 20) {
            writeOutputs(dir);
            return 12;
        }

        String parmRec = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
        int prmRunDate = parseUnsignedInt(parmRec.substring(0, 8));
        int prmYyyy = parseUnsignedInt(parmRec.substring(0, 4));
        int prmMm = parseUnsignedInt(parmRec.substring(4, 6));
        int prmDd = parseUnsignedInt(parmRec.substring(6, 8));
        char prmFeeSw = parmRec.charAt(8);

        // 1100-LOAD-RATE
        int ratePos = 0;
        while (ratePos + 20 <= rateData.length) {
            if (rateCnt < 12) {
                String rr = new String(rateData, ratePos, 20, StandardCharsets.ISO_8859_1);
                reType[rateCnt] = rr.substring(0, 2);
                reMin[rateCnt] = parseUnsignedLong(rr.substring(2, 11));
                reRate[rateCnt] = parseUnsignedDecimal(rr.substring(11, 16), 4);
                rateCnt++;
            }
            ratePos += 20;
        }

        wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        int acctPos = 0;
        int acctTotal = acctData.length / 80;
        int txnPos = 0;
        int txnTotal = txnData.length / 40;
        int acctIdx = 0;
        int txnIdx = 0;

        while (acctIdx < acctTotal) {
            String acctRec = new String(acctData, acctPos, 80, StandardCharsets.ISO_8859_1);
            long acNo = parseUnsignedLong(acctRec.substring(0, 8));
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acctRec.substring(0, 8));
                writeOutputs(dir);
                return 16;
            }
            wsPrevNo = acNo;
            String acBranch = acctRec.substring(10, 14);
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\0\0\0\0")) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }

            String acType = acctRec.substring(8, 10);
            int acOpenYy = parseUnsignedInt(acctRec.substring(14, 16));
            int acOpenMm = parseUnsignedInt(acctRec.substring(16, 18));
            int acOpenDd = parseUnsignedInt(acctRec.substring(18, 20));
            BigDecimal acBal = parseSignedDecimal(acctRec.substring(20, 31), 2);
            BigDecimal acLastInt = parseSignedDecimal(acctRec.substring(31, 40), 2);
            char acStatus = acctRec.charAt(40);
            BigDecimal acYtdInt = parseSignedDecimal(acctRec.substring(41, 48), 2);
            String acName = acctRec.substring(48, 68);
            String acFiller = acctRec.substring(68, 80);

            wsAccum = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsWdCnt = 0;
            wsInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
            wsFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsExcFee = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            // 2500-ORPHAN until TXN-EOF or TX-NO >= AC-NO
            while (txnIdx < txnTotal) {
                String txnRec = new String(txnData, txnPos, 40, StandardCharsets.ISO_8859_1);
                long txNo = parseUnsignedLong(txnRec.substring(0, 8));
                if (txNo >= acNo) {
                    break;
                }
                writeReject("E1", txnRec);
                txnPos += 40;
                txnIdx++;
            }

            // 3000-TXN until TXN-EOF or TX-NO != AC-NO
            while (txnIdx < txnTotal) {
                String txnRec = new String(txnData, txnPos, 40, StandardCharsets.ISO_8859_1);
                long txNo = parseUnsignedLong(txnRec.substring(0, 8));
                if (txNo != acNo) {
                    break;
                }
                String rejCode = null;
                String txAmtStr = txnRec.substring(17, 26);
                if (!isAllDigits(txAmtStr)) {
                    rejCode = "E2";
                } else {
                    int txDate = parseUnsignedInt(txnRec.substring(8, 16));
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        rejCode = "E4";
                    } else if (acStatus == 'C') {
                        rejCode = "E5";
                    } else {
                        int txYyyy = txDate / 10000;
                        int txMm = (txDate / 100) % 100;
                        int txDd = txDate % 100;
                        int txDay = dayNumber(txYyyy, txMm, txDd);
                        int days = txDay - wsLastDay;
                        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
                        wsLastDay = txDay;

                        BigDecimal txAmt = parseUnsignedDecimal(txAmtStr, 2);
                        char txCode = txnRec.charAt(16);
                        switch (txCode) {
                            case 'D': {
                                BigDecimal next = acBal.add(txAmt);
                                if (next.abs().compareTo(MAX_BAL) > 0) {
                                    rejCode = "E6";
                                } else {
                                    acBal = next;
                                }
                                break;
                            }
                            case 'W':
                                acBal = acBal.subtract(txAmt);
                                wsWdCnt = (wsWdCnt + 1) % 10;
                                break;
                            case 'R':
                                acBal = acBal.add(txAmt);
                                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                break;
                            case 'F':
                                acBal = acBal.subtract(txAmt);
                                break;
                            default:
                                rejCode = "E3";
                                break;
                        }
                    }
                }
                if (rejCode != null) {
                    writeReject(rejCode, txnRec);
                }
                txnPos += 40;
                txnIdx++;
            }

            if (prmMm == 1) {
                acYtdInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
            }

            if (acStatus != 'C') {
                // 4000-INTEREST
                int days = wsRunDay - wsLastDay + 1;
                wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
                if (acStatus != 'H') {
                    if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                        wsInt = wsAccum.multiply(OVERDRAFT_RATE)
                                .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                    } else {
                        int totalDays = wsRunDay - wsStartDay + 1;
                        long wsAvg = wsAccum.divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP).longValue();
                        for (int i = 0; i < rateCnt; i++) {
                            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                                wsRate = reRate[i];
                            }
                        }
                        int openYyyy = (acOpenYy < 50) ? (2000 + acOpenYy) : (1900 + acOpenYy);
                        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                        int age = wsRunDay - openDay;
                        if (acType.equals("SV") && age > 1095) {
                            wsRate = wsRate.add(LOYALTY_BONUS);
                        }
                        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                        wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                        if (wsTax.compareTo(BigDecimal.ONE) < 0) {
                            wsTax = BigDecimal.ZERO.setScale(1, RoundingMode.DOWN);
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

                // 5000-FEES
                if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(CK_MIN_BAL) < 0) {
                    wsFee = CK_FEE;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = acBal.abs().setScale(2, RoundingMode.DOWN);
                    }
                    acBal = acBal.subtract(wsFee);
                }
                if (acType.equals("SV") && wsWdCnt > 6) {
                    wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(EXC_FEE_UNIT).setScale(2, RoundingMode.DOWN);
                    acBal = acBal.subtract(wsExcFee);
                }
            }

            // 2000-WRITE
            String outAcct = acctRec.substring(0, 20)
                    + formatSignedDecimal(acBal, 9, 2)
                    + formatSignedDecimal(acLastInt, 7, 2)
                    + acStatus
                    + formatSignedDecimal(acYtdInt, 5, 2)
                    + acName
                    + acFiller;
            appendBytes(acctOutBuf, acctOutLen, outAcct);
            acctOutLen += 80;

            wsFee = wsFee.add(wsExcFee);
            String rptDetail = acctRec.substring(0, 8)
                    + ' '
                    + acName.substring(0, 12)
                    + ' '
                    + formatRdBal(acBal)
                    + ' '
                    + formatRdInt(wsInt)
                    + ' '
                    + formatRdTax(wsTax)
                    + ' '
                    + formatRdFee(wsFee)
                    + ' '
                    + formatRdRate(wsRate)
                    + ' '
                    + wsFlag
                    + " ".repeat(20);
            appendBytes(rptOutBuf, rptOutLen, rptDetail);
            rptOutLen += 90;

            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            acctPos += 80;
            acctIdx++;
        }

        // 2500-ORPHAN remaining transactions
        while (txnIdx < txnTotal) {
            String txnRec = new String(txnData, txnPos, 40, StandardCharsets.ISO_8859_1);
            writeReject("E1", txnRec);
            txnPos += 40;
            txnIdx++;
        }

        writeBranchTotal();
        writeTotalLine("TOTAL   ", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        return returnCode;
    }

    private void writeBranchTotal() {
        writeTotalLine("BRANCH  ", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
        brInt = BigDecimal.ZERO.setScale(2, RoundingMode.DOWN);
    }

    private void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intel) {
        String line = text
                + ' '
                + branch
                + ' '
                + formatRlCnt(cnt)
                + ' '
                + formatRlBal(bal)
                + ' '
                + formatRlInt(intel)
                + " ".repeat(34);
        appendBytes(rptOutBuf, rptOutLen, line);
        rptOutLen += 90;
    }

    private void writeReject(String code, String txnRec) {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        String rej = String.format("%04d", wsRejSeq) + code + txnRec + "    ";
        appendBytes(rejOutBuf, rejOutLen, rej);
        rejOutLen += 50;
    }

    private void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), Arrays.copyOf(acctOutBuf, acctOutLen));
        Files.write(dir.resolve("REJOUT"), Arrays.copyOf(rejOutBuf, rejOutLen));
        Files.write(dir.resolve("RPTOUT"), Arrays.copyOf(rptOutBuf, rptOutLen));
    }

    private static void appendBytes(byte[] dst, int offset, String s) {
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        System.arraycopy(b, 0, dst, offset, b.length);
    }

    private static int dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno -= 1;
        }
        return dayno;
    }

    private static boolean isAllDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') return false;
        }
        return true;
    }

    private static int parseUnsignedInt(String s) {
        return Integer.parseInt(s);
    }

    private static long parseUnsignedLong(String s) {
        return Long.parseLong(s);
    }

    private static BigDecimal parseUnsignedDecimal(String s, int scale) {
        return new BigDecimal(s).movePointLeft(scale);
    }

    private static BigDecimal parseSignedDecimal(String s, int scale) {
        int len = s.length();
        char last = s.charAt(len - 1);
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
        String digits = s.substring(0, len - 1) + lastDigit;
        BigDecimal val = new BigDecimal(digits).movePointLeft(scale);
        return neg ? val.negate() : val;
    }

    private static String formatSignedDecimal(BigDecimal val, int intDigits, int scale) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        long unscaled = val.abs().setScale(scale, RoundingMode.DOWN).unscaledValue().longValue();
        int totalDigits = intDigits + scale;
        String s = String.format("%0" + totalDigits + "d", unscaled);
        if (s.length() > totalDigits) {
            s = s.substring(s.length() - totalDigits);
        }
        int lastDigit = s.charAt(totalDigits - 1) - '0';
        char over = neg ? NEG_OVER[lastDigit] : POS_OVER[lastDigit];
        return s.substring(0, totalDigits - 1) + over;
    }

    // PIC Z,ZZZ,ZZ9.99- (12 chars)
    private static String formatRdBal(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = String.format("%09d", abs.unscaledValue().longValue());
        String intPart = digits.substring(0, 7);
        String decPart = digits.substring(7, 9);
        int firstNonZero = 0;
        while (firstNonZero < 6 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        StringBuilder sb = new StringBuilder(12);
        // Positions: d0 , d1 d2 d3 , d4 d5 d6
        for (int i = 0; i < 7; i++) {
            if (i < firstNonZero) {
                sb.append(' ');
                if (i == 0 || i == 3) sb.append(' ');
            } else {
                sb.append(intPart.charAt(i));
                if (i == 0 || i == 3) sb.append(',');
            }
        }
        sb.append('.').append(decPart).append(neg ? '-' : ' ');
        return sb.toString();
    }

    // PIC ZZ,ZZ9.99CR (11 chars)
    private static String formatRdInt(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = String.format("%07d", abs.unscaledValue().longValue());
        String intPart = digits.substring(0, 5);
        String decPart = digits.substring(5, 7);
        int firstNonZero = 0;
        while (firstNonZero < 4 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        StringBuilder sb = new StringBuilder(11);
        for (int i = 0; i < 5; i++) {
            if (i < firstNonZero) {
                sb.append(' ');
                if (i == 1) sb.append(' ');
            } else {
                sb.append(intPart.charAt(i));
                if (i == 1) sb.append(',');
            }
        }
        sb.append('.').append(decPart).append(neg ? "CR" : "  ");
        return sb.toString();
    }

    // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
    private static String formatRdTax(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "       ";
        }
        BigDecimal abs = val.abs().setScale(1, RoundingMode.DOWN);
        String digits = String.format("%05d", abs.unscaledValue().longValue());
        String intPart = digits.substring(0, 4);
        String decPart = digits.substring(4, 5);
        int firstNonZero = 0;
        while (firstNonZero < 3 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        StringBuilder sb = new StringBuilder(7);
        for (int i = 0; i < 4; i++) {
            if (i < firstNonZero) {
                sb.append(' ');
                if (i == 0) sb.append(' ');
            } else {
                sb.append(intPart.charAt(i));
                if (i == 0) sb.append(',');
            }
        }
        sb.append('.').append(decPart);
        return sb.toString();
    }

    // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
    private static String formatRdFee(BigDecimal val) {
        if (val.compareTo(BigDecimal.ZERO) == 0) {
            return "      ";
        }
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = String.format("%05d", abs.unscaledValue().longValue());
        String intPart = digits.substring(0, 3);
        String decPart = digits.substring(3, 5);
        int firstNonZero = 0;
        while (firstNonZero < 2 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        StringBuilder sb = new StringBuilder(6);
        for (int i = 0; i < 3; i++) {
            sb.append(i < firstNonZero ? ' ' : intPart.charAt(i));
        }
        sb.append('.').append(decPart);
        return sb.toString();
    }

    // PIC 9.9(4) (6 chars)
    private static String formatRdRate(BigDecimal val) {
        String digits = String.format("%05d", val.abs().setScale(4, RoundingMode.DOWN).unscaledValue().longValue());
        return digits.charAt(0) + "." + digits.substring(1, 5);
    }

    // PIC ZZ,ZZ9 (6 chars)
    private static String formatRlCnt(int cnt) {
        String digits = String.format("%05d", cnt);
        int firstNonZero = 0;
        while (firstNonZero < 4 && digits.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        StringBuilder sb = new StringBuilder(6);
        for (int i = 0; i < 5; i++) {
            if (i < firstNonZero) {
                sb.append(' ');
                if (i == 1) sb.append(' ');
            } else {
                sb.append(digits.charAt(i));
                if (i == 1) sb.append(',');
            }
        }
        return sb.toString();
    }

    // PIC $$,$$$,$$$,$$9.99- (18 chars)
    private static String formatRlBal(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = String.format("%013d", abs.unscaledValue().longValue());
        String intPart = digits.substring(0, 11);
        String decPart = digits.substring(11, 13);
        int firstNonZero = 0;
        while (firstNonZero < 10 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        // Build with floating $ just before first significant digit
        StringBuilder num = new StringBuilder();
        for (int i = firstNonZero; i < 11; i++) {
            num.append(intPart.charAt(i));
            int rem = 10 - i;
            if (rem > 0 && rem % 3 == 0) {
                num.append(',');
            }
        }
        String s = "$" + num + "." + decPart + (neg ? '-' : ' ');
        return String.format("%18s", s);
    }

    // PIC -,---,---,--9.99 (16 chars)
    private static String formatRlInt(BigDecimal val) {
        boolean neg = val.compareTo(BigDecimal.ZERO) < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        String digits = String.format("%012d", abs.unscaledValue().longValue());
        String intPart = digits.substring(0, 10);
        String decPart = digits.substring(10, 12);
        int firstNonZero = 0;
        while (firstNonZero < 9 && intPart.charAt(firstNonZero) == '0') {
            firstNonZero++;
        }
        StringBuilder num = new StringBuilder();
        for (int i = firstNonZero; i < 10; i++) {
            num.append(intPart.charAt(i));
            int rem = 9 - i;
            if (rem > 0 && rem % 3 == 0) {
                num.append(',');
            }
        }
        String s = (neg ? "-" : "") + num + "." + decPart;
        return String.format("%16s", s);
    }
}
