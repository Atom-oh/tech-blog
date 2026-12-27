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

    private static final BigDecimal ZERO_2 = BigDecimal.ZERO.setScale(2);
    private static final BigDecimal MAX_AC_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MIN_AC_BAL = new BigDecimal("-999999999.99");
    private static final BigDecimal MAX_YTD_INT = new BigDecimal("99999.99");
    private static final BigDecimal MIN_YTD_INT = new BigDecimal("-99999.99");
    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal FEE_LOW_BAL = new BigDecimal("7.50");
    private static final BigDecimal FEE_THRESHOLD = new BigDecimal("1000.00");
    private static final BigDecimal FEE_EXC_UNIT = new BigDecimal("2.50");
    private static final BigDecimal ONE = BigDecimal.ONE;

    private static int returnCode = 0;

    // Rate table
    private static int rateCnt = 0;
    private static final String[] reType = new String[12];
    private static final long[] reMin = new long[12];
    private static final BigDecimal[] reRate = new BigDecimal[12];

    // Work areas
    private static int prmYyyy, prmMm, prmDd;
    private static int prmRunDate;
    private static String prmFeeSw;
    private static int wsStartDate;
    private static int wsStartDay, wsRunDay, wsLastDay;
    private static int wsYearDays;
    private static long wsPrevNo = 0;
    private static String wsPrevBranch = "\0\0\0\0";

    private static BigDecimal wsRate = new BigDecimal("0.0000");
    private static int wsRejSeq = 0;

    // Totals
    private static int brCnt = 0;
    private static BigDecimal brBal = ZERO_2;
    private static BigDecimal brInt = ZERO_2;
    private static int gtCnt = 0;
    private static BigDecimal gtBal = ZERO_2;
    private static BigDecimal gtInt = ZERO_2;

    // Files
    private static byte[] acctData;
    private static int acctPos = 0;
    private static boolean acctEof = false;
    private static byte[] acctRec;

    private static byte[] txnData;
    private static int txnPos = 0;
    private static boolean txnEof = false;
    private static byte[] txnRec;

    private static java.io.ByteArrayOutputStream newOut = new java.io.ByteArrayOutputStream();
    private static java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private static java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    public static void main(String[] args) throws IOException {
        Path dir = Path.of(args[0]);
        byte[] parmData = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateData = Files.readAllBytes(dir.resolve("RATEIN"));
        acctData = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnData = Files.readAllBytes(dir.resolve("TXNIN"));

        if (parmData.length < 20) {
            returnCode = 12;
            writeOutputs(dir);
            System.exit(returnCode);
        }

        String parmStr = new String(parmData, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = Integer.parseInt(parmStr.substring(0, 8));
        prmYyyy = Integer.parseInt(parmStr.substring(0, 4));
        prmMm = Integer.parseInt(parmStr.substring(4, 6));
        prmDd = Integer.parseInt(parmStr.substring(6, 8));
        prmFeeSw = parmStr.substring(8, 9);

        // Load rate table (max 12)
        for (int pos = 0; pos + 20 <= rateData.length && rateCnt < 12; pos += 20) {
            String rec = new String(rateData, pos, 20, StandardCharsets.ISO_8859_1);
            reType[rateCnt] = rec.substring(0, 2);
            reMin[rateCnt] = Long.parseLong(rec.substring(2, 11));
            reRate[rateCnt] = new BigDecimal(rec.substring(11, 16)).movePointLeft(4);
            rateCnt++;
        }

        int[] dr = dayNumber(prmYyyy, prmMm, prmDd);
        wsRunDay = dr[0];
        wsYearDays = (dr[1] == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1)[0];

        readAcct();
        readTxn();

        while (!acctEof) {
            long acNo = parseUnsignedLong(acctRec, 0, 8);
            if (acNo <= wsPrevNo) {
                returnCode = 16;
                writeOutputs(dir);
                System.exit(returnCode);
            }
            wsPrevNo = acNo;

            String acBranch = str(acctRec, 10, 4);
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\0\0\0\0")) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }

            String acType = str(acctRec, 8, 2);
            int openYy = (int) parseUnsignedLong(acctRec, 14, 2);
            int openMm = (int) parseUnsignedLong(acctRec, 16, 2);
            int openDd = (int) parseUnsignedLong(acctRec, 18, 2);
            BigDecimal acBal = parseSigned(acctRec, 20, 11, 2);
            BigDecimal acLastInt = parseSigned(acctRec, 31, 9, 2);
            String acStatus = str(acctRec, 40, 1);
            BigDecimal acYtdInt = parseSigned(acctRec, 41, 7, 2);
            String acName = str(acctRec, 48, 20);

            BigDecimal wsAccum = ZERO_2;
            int wsWdCnt = 0;
            BigDecimal wsInt = ZERO_2;
            BigDecimal wsTax = BigDecimal.ZERO.setScale(1);
            BigDecimal wsFee = ZERO_2;
            BigDecimal wsExcFee = ZERO_2;
            String wsFlag = " ";
            wsLastDay = wsStartDay;

            // Orphan txns
            while (!txnEof && parseUnsignedLong(txnRec, 0, 8) < acNo) {
                writeReject("E1");
                readTxn();
            }

            // Matching txns
            while (!txnEof && parseUnsignedLong(txnRec, 0, 8) == acNo) {
                String rejCode = null;
                if (!isNumeric(txnRec, 17, 9)) {
                    rejCode = "E2";
                } else {
                    int txDate = (int) parseUnsignedLong(txnRec, 8, 8);
                    if (txDate < wsStartDate || txDate > prmRunDate) {
                        rejCode = "E4";
                    } else if ("C".equals(acStatus)) {
                        rejCode = "E5";
                    } else {
                        int ty = txDate / 10000;
                        int tm = (txDate / 100) % 100;
                        int td = txDate % 100;
                        int txDay = dayNumber(ty, tm, td)[0];
                        int days = Math.abs(txDay - wsLastDay) % 1000;
                        wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));
                        wsLastDay = txDay;

                        String txCode = str(txnRec, 16, 1);
                        BigDecimal txAmt = new BigDecimal(str(txnRec, 17, 9)).movePointLeft(2);
                        switch (txCode) {
                            case "D": {
                                BigDecimal next = acBal.add(txAmt);
                                if (next.compareTo(MAX_AC_BAL) > 0 || next.compareTo(MIN_AC_BAL) < 0) {
                                    rejCode = "E6";
                                } else {
                                    acBal = next;
                                }
                                break;
                            }
                            case "W":
                                acBal = truncSigned(acBal.subtract(txAmt), 11, 2);
                                wsWdCnt = (wsWdCnt + 1) % 10;
                                break;
                            case "R":
                                acBal = truncSigned(acBal.add(txAmt), 11, 2);
                                wsWdCnt = Math.abs(wsWdCnt - 1) % 10;
                                break;
                            case "F":
                                acBal = truncSigned(acBal.subtract(txAmt), 11, 2);
                                break;
                            default:
                                rejCode = "E3";
                                break;
                        }
                    }
                }
                if (rejCode != null) {
                    writeReject(rejCode);
                }
                readTxn();
            }

            if (prmMm == 1) {
                acYtdInt = ZERO_2;
            }

            if (!"C".equals(acStatus)) {
                // 4000-INTEREST
                int days = Math.abs(wsRunDay - wsLastDay + 1) % 1000;
                wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(days)));

                if (!"H".equals(acStatus)) {
                    if (wsAccum.compareTo(BigDecimal.ZERO) < 0) {
                        wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                            .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                    } else {
                        int totalDays = Math.abs(wsRunDay - wsStartDay + 1) % 1000;
                        long wsAvg = wsAccum.divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP).longValue();
                        for (int i = 0; i < rateCnt; i++) {
                            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                                wsRate = reRate[i];
                            }
                        }
                        // 4200-LOYALTY
                        int openYyyy = (openYy < 50) ? (2000 + openYy) : (1900 + openYy);
                        int openDay = dayNumber(openYyyy, openMm, openDd)[0];
                        int age = wsRunDay - openDay;
                        if ("SV".equals(acType) && age > 1095) {
                            wsRate = wsRate.add(LOYALTY_BONUS);
                        }
                        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                        wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN).abs();
                        if (wsTax.compareTo(ONE) < 0) {
                            wsTax = BigDecimal.ZERO.setScale(1);
                        }
                    }
                    // 4000-POST
                    acBal = truncSigned(acBal.add(wsInt).subtract(wsTax), 11, 2);
                    acLastInt = truncSigned(wsInt, 9, 2);
                    BigDecimal nextYtd = acYtdInt.add(wsInt);
                    if (nextYtd.compareTo(MAX_YTD_INT) > 0 || nextYtd.compareTo(MIN_YTD_INT) < 0) {
                        wsFlag = "*";
                    } else {
                        acYtdInt = nextYtd;
                    }
                }

                // 5000-FEES
                if ("CK".equals(acType) && "Y".equals(prmFeeSw) && acBal.compareTo(FEE_THRESHOLD) < 0) {
                    wsFee = FEE_LOW_BAL;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = acBal.abs();
                    }
                    acBal = truncSigned(acBal.subtract(wsFee), 11, 2);
                }
                if ("SV".equals(acType) && wsWdCnt > 6) {
                    wsExcFee = BigDecimal.valueOf(wsWdCnt - 6).multiply(FEE_EXC_UNIT).setScale(2, RoundingMode.DOWN);
                    acBal = truncSigned(acBal.subtract(wsExcFee), 11, 2);
                }
            }

            // Write ACCTOUT record (copy original 80 bytes, update modified fields)
            byte[] outRec = Arrays.copyOf(acctRec, 80);
            writeSigned(outRec, 20, 11, 2, acBal);
            writeSigned(outRec, 31, 9, 2, acLastInt);
            writeSigned(outRec, 41, 7, 2, acYtdInt);
            newOut.write(outRec);

            // Write RPTOUT detail
            BigDecimal totalFee = wsFee.add(wsExcFee).setScale(2, RoundingMode.DOWN);
            String rptLine = formatDetail(acNo, acName, acBal, wsInt, wsTax, totalFee, wsRate, wsFlag);
            rptOut.write(rptLine.getBytes(StandardCharsets.ISO_8859_1));

            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);

            readAcct();
        }

        while (!txnEof) {
            writeReject("E1");
            readTxn();
        }

        writeBranchTotal();
        String totalLine = formatTotal("TOTAL", "    ", gtCnt, gtBal, gtInt);
        rptOut.write(totalLine.getBytes(StandardCharsets.ISO_8859_1));

        writeOutputs(dir);
        System.exit(returnCode);
    }

    private static void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), newOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }

    private static void readAcct() {
        if (acctPos + 80 <= acctData.length) {
            acctRec = Arrays.copyOfRange(acctData, acctPos, acctPos + 80);
            acctPos += 80;
        } else {
            acctEof = true;
        }
    }

    private static void readTxn() {
        if (txnPos + 40 <= txnData.length) {
            txnRec = Arrays.copyOfRange(txnData, txnPos, txnPos + 40);
            txnPos += 40;
        } else {
            txnEof = true;
        }
    }

    private static void writeReject(String code) throws IOException {
        wsRejSeq = (wsRejSeq + 1) % 10000;
        byte[] rec = new byte[50];
        Arrays.fill(rec, (byte) ' ');
        String seq = String.format("%04d", wsRejSeq);
        System.arraycopy(seq.getBytes(StandardCharsets.ISO_8859_1), 0, rec, 0, 4);
        System.arraycopy(code.getBytes(StandardCharsets.ISO_8859_1), 0, rec, 4, 2);
        System.arraycopy(txnRec, 0, rec, 6, 40);
        rejOut.write(rec);
    }

    private static void writeBranchTotal() throws IOException {
        String line = formatTotal("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        rptOut.write(line.getBytes(StandardCharsets.ISO_8859_1));
        brCnt = 0;
        brBal = ZERO_2;
        brInt = ZERO_2;
    }

    private static int[] dayNumber(int yyyy, int mm, int dd) {
        int quot = yyyy / 4;
        int rem = yyyy % 4;
        int dayno = yyyy * 365 + quot + CUM_DAY[mm - 1] + dd;
        if (rem == 0 && mm < 3) {
            dayno--;
        }
        return new int[]{dayno, rem};
    }

    private static String str(byte[] b, int off, int len) {
        return new String(b, off, len, StandardCharsets.ISO_8859_1);
    }

    private static boolean isNumeric(byte[] b, int off, int len) {
        for (int i = off; i < off + len; i++) {
            int c = b[i] & 0xFF;
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static long parseUnsignedLong(byte[] b, int off, int len) {
        long val = 0;
        for (int i = off; i < off + len; i++) {
            val = val * 10 + ((b[i] & 0xFF) - '0');
        }
        return val;
    }

    private static BigDecimal parseSigned(byte[] b, int off, int len, int scale) {
        boolean neg = false;
        long val = 0;
        for (int i = 0; i < len - 1; i++) {
            val = val * 10 + ((b[off + i] & 0xFF) - '0');
        }
        char last = (char) (b[off + len - 1] & 0xFF);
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
            throw new IllegalArgumentException("Invalid EBCDIC sign char: " + last);
        }
        val = val * 10 + digit;
        if (neg) {
            val = -val;
        }
        return BigDecimal.valueOf(val, scale);
    }

    private static void writeSigned(byte[] b, int off, int len, int scale, BigDecimal val) {
        boolean neg = val.signum() < 0;
        long scaled = val.movePointRight(scale).setScale(0, RoundingMode.DOWN).abs().longValue();
        long mod = 1;
        for (int i = 0; i < len; i++) {
            mod *= 10;
        }
        scaled %= mod;
        int lastDigit = (int) (scaled % 10);
        char lastChar;
        if (!neg) {
            lastChar = (lastDigit == 0) ? '{' : (char) ('A' + lastDigit - 1);
        } else {
            lastChar = (lastDigit == 0) ? '}' : (char) ('J' + lastDigit - 1);
        }
        String digits = String.format("%0" + len + "d", scaled);
        for (int i = 0; i < len - 1; i++) {
            b[off + i] = (byte) digits.charAt(i);
        }
        b[off + len - 1] = (byte) lastChar;
    }

    private static BigDecimal truncSigned(BigDecimal val, int len, int scale) {
        long scaled = val.movePointRight(scale).setScale(0, RoundingMode.DOWN).longValue();
        long mod = 1;
        for (int i = 0; i < len; i++) {
            mod *= 10;
        }
        scaled %= mod;
        return BigDecimal.valueOf(scaled, scale);
    }

    private static String padRight(String s, int len) {
        if (s.length() >= len) {
            return s.substring(0, len);
        }
        return s + " ".repeat(len - s.length());
    }

    private static String formatDetail(long acNo, String acName, BigDecimal bal,
                                       BigDecimal interest, BigDecimal tax, BigDecimal fee,
                                       BigDecimal rate, String flag) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%08d", acNo));
        sb.append(' ');
        sb.append(padRight(acName, 12));
        sb.append(' ');
        sb.append(formatEdited(bal, "Z,ZZZ,ZZ9.99", 2));
        sb.append(bal.signum() < 0 ? '-' : ' ');
        sb.append(' ');
        sb.append(formatEdited(interest, "ZZ,ZZ9.99", 2));
        sb.append(interest.signum() < 0 ? "CR" : "  ");
        sb.append(' ');
        if (tax.compareTo(BigDecimal.ZERO) == 0) {
            sb.append("       ");
        } else {
            sb.append(formatEdited(tax, "Z,ZZ9.9", 1));
        }
        sb.append(' ');
        if (fee.compareTo(BigDecimal.ZERO) == 0) {
            sb.append("      ");
        } else {
            sb.append(formatEdited(fee, "ZZ9.99", 2));
        }
        sb.append(' ');
        sb.append(String.format("%.4f", rate.abs()));
        sb.append(' ');
        sb.append(flag.isEmpty() ? ' ' : flag.charAt(0));
        sb.append(" ".repeat(19));
        return sb.toString();
    }

    private static String formatTotal(String text, String branch, int cnt, BigDecimal bal, BigDecimal interest) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(padRight(text, 8));
        sb.append(' ');
        sb.append(padRight(branch, 4));
        sb.append(' ');
        sb.append(formatEdited(BigDecimal.valueOf(cnt), "ZZ,ZZ9", 0));
        sb.append(' ');
        sb.append(formatFloatingPrefix(bal, "$$,$$$,$$$,$$9.99", 2, '$', true));
        sb.append(bal.signum() < 0 ? '-' : ' ');
        sb.append(' ');
        sb.append(formatFloatingPrefix(interest, "-,---,---,--9.99", 2, '-', interest.signum() < 0));
        sb.append(" ".repeat(34));
        return sb.toString();
    }

    private static String formatEdited(BigDecimal val, String pattern, int scale) {
        String digits = String.valueOf(val.abs().movePointRight(scale).setScale(0, RoundingMode.DOWN).longValue());
        int totalDigits = 0;
        for (int i = 0; i < pattern.length(); i++) {
            char c = pattern.charAt(i);
            if (c == 'Z' || c == '9') totalDigits++;
        }
        if (digits.length() > totalDigits) {
            digits = digits.substring(digits.length() - totalDigits);
        }
        while (digits.length() < totalDigits) {
            digits = "0" + digits;
        }
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean started = false;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == 'Z') {
                char d = digits.charAt(di++);
                if (d != '0' || started) {
                    started = true;
                    out[i] = d;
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

    private static String formatFloatingPrefix(BigDecimal val, String pattern, int scale,
                                               char floatChar, boolean showChar) {
        String digits = String.valueOf(val.abs().movePointRight(scale).setScale(0, RoundingMode.DOWN).longValue());
        int totalDigits = 0;
        for (int i = 0; i < pattern.length(); i++) {
            char c = pattern.charAt(i);
            if (c == '$' || c == '-' || c == '9') totalDigits++;
        }
        if (digits.length() > totalDigits) {
            digits = digits.substring(digits.length() - totalDigits);
        }
        while (digits.length() < totalDigits) {
            digits = "0" + digits;
        }
        char[] out = new char[pattern.length()];
        int di = 0;
        boolean started = false;
        int lastFloatPos = -1;
        for (int i = 0; i < pattern.length(); i++) {
            char p = pattern.charAt(i);
            if (p == '$' || p == '-') {
                char d = digits.charAt(di++);
                if (d != '0' || started) {
                    started = true;
                    out[i] = d;
                } else {
                    out[i] = ' ';
                    lastFloatPos = i;
                }
            } else if (p == '9') {
                started = true;
                out[i] = digits.charAt(di++);
            } else if (p == ',') {
                if (started) {
                    out[i] = ',';
                } else {
                    out[i] = ' ';
                    lastFloatPos = i;
                }
            } else {
                out[i] = p;
            }
        }
        if (showChar && lastFloatPos >= 0) {
            out[lastFloatPos] = floatChar;
        }
        return new String(out);
    }
}
