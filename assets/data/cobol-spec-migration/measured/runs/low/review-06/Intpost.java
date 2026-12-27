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

    private static final BigDecimal RATE_OVERDRAFT = new BigDecimal("0.18");
    private static final BigDecimal TAX_RATE = new BigDecimal("0.154");
    private static final BigDecimal LOYALTY_BONUS = new BigDecimal("0.0015");
    private static final BigDecimal MAX_BAL = new BigDecimal("999999999.99");
    private static final BigDecimal MIN_BAL = new BigDecimal("-999999999.99");
    private static final BigDecimal MAX_YTD = new BigDecimal("99999.99");
    private static final BigDecimal MIN_YTD = new BigDecimal("-99999.99");
    private static final BigDecimal ZERO = BigDecimal.ZERO;
    private static final BigDecimal ONE = BigDecimal.ONE;
    private static final BigDecimal CHECK_MIN = new BigDecimal("1000");
    private static final BigDecimal CHECK_FEE = new BigDecimal("7.50");
    private static final BigDecimal EXC_FEE_UNIT = new BigDecimal("2.50");

    // Rate table
    private static int rateCnt = 0;
    private static final String[] reType = new String[12];
    private static final long[] reMin = new long[12];
    private static final BigDecimal[] reRate = new BigDecimal[12];

    // Work areas
    private static long wsPrevNo = 0;
    private static String wsPrevBranch = "\u0000\u0000\u0000\u0000";
    private static int wsStartDate;
    private static int wsStartDay;
    private static int wsRunDay;
    private static int wsYearDays;
    private static int prmRunDate;
    private static int prmMm;
    private static char prmFeeSw;

    private static int wsLastDay;
    private static int wsWdCnt;
    private static BigDecimal wsRate = new BigDecimal("0.0000");
    private static BigDecimal wsAccum = ZERO;
    private static BigDecimal wsInt = ZERO;
    private static BigDecimal wsTax = ZERO;
    private static BigDecimal wsFee = ZERO;
    private static BigDecimal wsExcFee = ZERO;
    private static char wsFlag = ' ';
    private static int wsRejSeq = 0;

    // Totals
    private static int brCnt = 0;
    private static BigDecimal brBal = ZERO;
    private static BigDecimal brInt = ZERO;
    private static int gtCnt = 0;
    private static BigDecimal gtBal = ZERO;
    private static BigDecimal gtInt = ZERO;

    // Output buffers
    private static final java.io.ByteArrayOutputStream acctOut = new java.io.ByteArrayOutputStream();
    private static final java.io.ByteArrayOutputStream rejOut = new java.io.ByteArrayOutputStream();
    private static final java.io.ByteArrayOutputStream rptOut = new java.io.ByteArrayOutputStream();

    // Transaction cursor
    private static byte[] txnBytes;
    private static int txnPos = 0;
    private static boolean txnEof = false;
    private static String txRec;
    private static long txNo;
    private static int txDate;
    private static char txCode;
    private static String txAmtStr;
    private static BigDecimal txAmt;

    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.exit(12);
        }
        Path dir = Path.of(args[0]);
        byte[] parmBytes = Files.readAllBytes(dir.resolve("PARMIN"));
        byte[] rateBytes = Files.readAllBytes(dir.resolve("RATEIN"));
        byte[] acctBytes = Files.readAllBytes(dir.resolve("ACCTIN"));
        txnBytes = Files.readAllBytes(dir.resolve("TXNIN"));

        int rc = 0;
        if (parmBytes.length < 20) {
            rc = 12;
            writeOutputs(dir);
            System.exit(rc);
        }

        String parmRec = new String(parmBytes, 0, 20, StandardCharsets.ISO_8859_1);
        prmRunDate = parseInt(parmRec, 0, 8);
        int prmYyyy = parseInt(parmRec, 0, 4);
        prmMm = parseInt(parmRec, 4, 2);
        int prmDd = parseInt(parmRec, 6, 2);
        prmFeeSw = parmRec.charAt(8);

        // Load rate table
        for (int pos = 0; pos + 20 <= rateBytes.length; pos += 20) {
            if (rateCnt < 12) {
                String rec = new String(rateBytes, pos, 20, StandardCharsets.ISO_8859_1);
                reType[rateCnt] = rec.substring(0, 2);
                reMin[rateCnt] = parseLong(rec, 2, 9);
                reRate[rateCnt] = new BigDecimal(rec.substring(11, 12) + "." + rec.substring(12, 16));
                rateCnt++;
            }
        }

        wsRunDay = dayNumber(prmYyyy, prmMm, prmDd);
        wsYearDays = (prmYyyy % 4 == 0) ? 366 : 365;
        wsStartDate = prmYyyy * 10000 + prmMm * 100 + 1;
        wsStartDay = dayNumber(prmYyyy, prmMm, 1);

        readTxn();

        for (int pos = 0; pos + 80 <= acctBytes.length; pos += 80) {
            String acctRec = new String(acctBytes, pos, 80, StandardCharsets.ISO_8859_1);
            long acNo = parseLong(acctRec, 0, 8);
            if (acNo <= wsPrevNo) {
                System.out.println("INTPOST: ACCOUNT OUT OF SEQUENCE " + acctRec.substring(0, 8));
                rc = 16;
                writeOutputs(dir);
                System.exit(rc);
            }
            wsPrevNo = acNo;
            String acType = acctRec.substring(8, 10);
            String acBranch = acctRec.substring(10, 14);
            if (!acBranch.equals(wsPrevBranch)) {
                if (!wsPrevBranch.equals("\u0000\u0000\u0000\u0000")) {
                    writeBranchTotal();
                }
                wsPrevBranch = acBranch;
            }

            int acOpenYy = parseInt(acctRec, 14, 2);
            int acOpenMm = parseInt(acctRec, 16, 2);
            int acOpenDd = parseInt(acctRec, 18, 2);
            BigDecimal acBal = parseSignedDecimal(acctRec.substring(20, 31), 2);
            BigDecimal acLastInt = parseSignedDecimal(acctRec.substring(31, 40), 2);
            char acStatus = acctRec.charAt(40);
            BigDecimal acYtdInt = parseSignedDecimal(acctRec.substring(41, 48), 2);
            String acName = acctRec.substring(48, 68);
            String acFiller = acctRec.substring(68, 80);

            wsAccum = ZERO;
            wsWdCnt = 0;
            wsInt = ZERO;
            wsTax = ZERO;
            wsFee = ZERO;
            wsExcFee = ZERO;
            wsFlag = ' ';
            wsLastDay = wsStartDay;

            while (!txnEof && txNo < acNo) {
                writeReject("E1");
                readTxn();
            }

            while (!txnEof && txNo == acNo) {
                String rejCode = "  ";
                if (!isNumeric(txAmtStr)) {
                    rejCode = "E2";
                } else if (txDate < wsStartDate || txDate > prmRunDate) {
                    rejCode = "E4";
                } else if (acStatus == 'C') {
                    rejCode = "E5";
                } else {
                    int ty = txDate / 10000;
                    int tm = (txDate / 100) % 100;
                    int td = txDate % 100;
                    int wsTxnDay = dayNumber(ty, tm, td);
                    int wsDays = wsTxnDay - wsLastDay;
                    wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
                    wsLastDay = wsTxnDay;

                    switch (txCode) {
                        case 'D' -> {
                            BigDecimal next = acBal.add(txAmt);
                            if (next.compareTo(MAX_BAL) > 0 || next.compareTo(MIN_BAL) < 0) {
                                rejCode = "E6";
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
                            wsWdCnt = (wsWdCnt + 9) % 10;
                        }
                        case 'F' -> acBal = acBal.subtract(txAmt);
                        default -> rejCode = "E3";
                    }
                }
                if (!rejCode.equals("  ")) {
                    writeReject(rejCode);
                }
                readTxn();
            }

            if (prmMm == 1) {
                acYtdInt = ZERO;
            }

            if (acStatus != 'C') {
                // 4000-INTEREST
                int wsDays = wsRunDay - wsLastDay + 1;
                wsAccum = wsAccum.add(acBal.multiply(BigDecimal.valueOf(wsDays)));
                if (acStatus != 'H') {
                    if (wsAccum.compareTo(ZERO) < 0) {
                        wsInt = wsAccum.multiply(RATE_OVERDRAFT)
                            .divide(BigDecimal.valueOf(wsYearDays), 2, RoundingMode.DOWN);
                    } else {
                        int totalDays = wsRunDay - wsStartDay + 1;
                        long wsAvg = wsAccum.divide(BigDecimal.valueOf(totalDays), 0, RoundingMode.HALF_UP).longValue();
                        for (int i = 0; i < rateCnt; i++) {
                            if (reType[i].equals(acType) && wsAvg >= reMin[i]) {
                                wsRate = reRate[i];
                            }
                        }
                        // 4200-LOYALTY
                        int openYyyy = (acOpenYy < 50 ? 2000 : 1900) + acOpenYy;
                        int openDay = dayNumber(openYyyy, acOpenMm, acOpenDd);
                        int wsAge = wsRunDay - openDay;
                        if (acType.equals("SV") && wsAge > 1095) {
                            wsRate = wsRate.add(LOYALTY_BONUS).remainder(BigDecimal.TEN);
                        }
                        BigDecimal wsDaily = wsRate.divide(BigDecimal.valueOf(wsYearDays), 8, RoundingMode.DOWN);
                        wsInt = wsAccum.multiply(wsDaily).setScale(2, RoundingMode.HALF_UP);
                        wsTax = wsInt.multiply(TAX_RATE).setScale(1, RoundingMode.DOWN);
                        if (wsTax.compareTo(ONE) < 0) {
                            wsTax = ZERO;
                        }
                    }
                    // 4000-POST
                    acBal = acBal.add(wsInt).subtract(wsTax);
                    acLastInt = wsInt;
                    BigDecimal nextYtd = acYtdInt.add(wsInt);
                    if (nextYtd.compareTo(MAX_YTD) > 0 || nextYtd.compareTo(MIN_YTD) < 0) {
                        wsFlag = '*';
                    } else {
                        acYtdInt = nextYtd;
                    }
                }
                // 5000-FEES
                if (acType.equals("CK") && prmFeeSw == 'Y' && acBal.compareTo(CHECK_MIN) < 0) {
                    wsFee = CHECK_FEE;
                    if (acBal.compareTo(wsFee) < 0) {
                        wsFee = acBal.abs();
                    }
                    acBal = acBal.subtract(wsFee);
                }
                if (acType.equals("SV") && wsWdCnt > 6) {
                    wsExcFee = EXC_FEE_UNIT.multiply(BigDecimal.valueOf(wsWdCnt - 6));
                    acBal = acBal.subtract(wsExcFee);
                }
            }

            // 2000-WRITE
            String newRec = acctRec.substring(0, 20)
                + formatSignedDecimal(acBal, 11, 2)
                + formatSignedDecimal(acLastInt, 9, 2)
                + acStatus
                + formatSignedDecimal(acYtdInt, 7, 2)
                + acName
                + acFiller;
            acctOut.writeBytes(newRec.getBytes(StandardCharsets.ISO_8859_1));

            wsFee = wsFee.add(wsExcFee);
            writeDetail(acctRec.substring(0, 8), acName.substring(0, 12), acBal, wsInt, wsTax, wsFee, wsRate, wsFlag);

            brCnt++;
            gtCnt++;
            brBal = brBal.add(acBal);
            gtBal = gtBal.add(acBal);
            brInt = brInt.add(wsInt);
            gtInt = gtInt.add(wsInt);
        }

        while (!txnEof) {
            writeReject("E1");
            readTxn();
        }

        writeBranchTotal();
        writeTotalLine("TOTAL", "    ", gtCnt, gtBal, gtInt);
        writeOutputs(dir);
        System.exit(rc);
    }

    private static void readTxn() {
        if (txnPos + 40 > txnBytes.length) {
            txnEof = true;
            return;
        }
        txRec = new String(txnBytes, txnPos, 40, StandardCharsets.ISO_8859_1);
        txnPos += 40;
        txNo = parseLong(txRec, 0, 8);
        txDate = parseInt(txRec, 8, 8);
        txCode = txRec.charAt(16);
        txAmtStr = txRec.substring(17, 26);
        if (isNumeric(txAmtStr)) {
            txAmt = new BigDecimal(txAmtStr.substring(0, 7) + "." + txAmtStr.substring(7, 9));
        } else {
            txAmt = ZERO;
        }
    }

    private static void writeReject(String code) {
        wsRejSeq++;
        String rec = String.format("%04d", wsRejSeq) + code + txRec + "    ";
        rejOut.writeBytes(rec.getBytes(StandardCharsets.ISO_8859_1));
    }

    private static void writeBranchTotal() {
        writeTotalLine("BRANCH", wsPrevBranch, brCnt, brBal, brInt);
        brCnt = 0;
        brBal = ZERO;
        brInt = ZERO;
    }

    private static void writeDetail(String no, String name, BigDecimal bal, BigDecimal intr,
                                    BigDecimal tax, BigDecimal fee, BigDecimal rate, char flag) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(no).append(' ');
        sb.append(name).append(' ');
        sb.append(formatBal(bal)).append(' ');
        sb.append(formatInt(intr)).append(' ');
        sb.append(formatTax(tax)).append(' ');
        sb.append(formatFee(fee)).append(' ');
        sb.append(formatRate(rate)).append(' ');
        sb.append(flag);
        sb.append("                   ");
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static void writeTotalLine(String text, String branch, int cnt, BigDecimal bal, BigDecimal intr) {
        StringBuilder sb = new StringBuilder(90);
        sb.append(String.format("%-8s", text)).append(' ');
        sb.append(branch).append(' ');
        sb.append(formatCnt(cnt)).append(' ');
        sb.append(formatTotalBal(bal)).append(' ');
        sb.append(formatTotalInt(intr));
        sb.append("                                  ");
        rptOut.writeBytes(sb.toString().getBytes(StandardCharsets.ISO_8859_1));
    }

    private static String formatBal(BigDecimal val) {
        // PIC Z,ZZZ,ZZ9.99- (13 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long cents = abs.movePointRight(2).longValue();
        long dollars = (cents / 100) % 10_000_000L;
        long c = cents % 100;
        String num = String.format("%,d.%02d", dollars, c);
        return String.format("%12s%c", num, neg ? '-' : ' ');
    }

    private static String formatInt(BigDecimal val) {
        // PIC ZZ,ZZ9.99CR (11 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long cents = abs.movePointRight(2).longValue();
        long dollars = (cents / 100) % 100_000L;
        long c = cents % 100;
        String num = String.format("%,d.%02d", dollars, c);
        return String.format("%9s%s", num, neg ? "CR" : "  ");
    }

    private static String formatTax(BigDecimal val) {
        // PIC Z,ZZ9.9 BLANK WHEN ZERO (7 chars)
        if (val.signum() == 0) {
            return "       ";
        }
        BigDecimal abs = val.abs().setScale(1, RoundingMode.DOWN);
        long tenths = abs.movePointRight(1).longValue();
        long dollars = (tenths / 10) % 10_000L;
        long t = tenths % 10;
        String num = String.format("%,d.%d", dollars, t);
        return String.format("%7s", num);
    }

    private static String formatFee(BigDecimal val) {
        // PIC ZZ9.99 BLANK WHEN ZERO (6 chars)
        if (val.signum() == 0) {
            return "      ";
        }
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long cents = abs.movePointRight(2).longValue();
        long dollars = (cents / 100) % 1_000L;
        long c = cents % 100;
        String num = String.format("%d.%02d", dollars, c);
        return String.format("%6s", num);
    }

    private static String formatRate(BigDecimal val) {
        // PIC 9.9(4) (6 chars)
        BigDecimal v = val.abs().setScale(4, RoundingMode.DOWN);
        return v.toPlainString();
    }

    private static String formatCnt(int cnt) {
        // PIC ZZ,ZZ9 (6 chars)
        return String.format("%6s", String.format("%,d", cnt));
    }

    private static String formatTotalBal(BigDecimal val) {
        // PIC $$,$$$,$$$,$$9.99- (18 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long cents = abs.movePointRight(2).longValue();
        long dollars = cents / 100;
        long c = cents % 100;
        String num = "$" + String.format("%,d.%02d", dollars, c);
        return String.format("%17s%c", num, neg ? '-' : ' ');
    }

    private static String formatTotalInt(BigDecimal val) {
        // PIC -,---,---,--9.99 (16 chars)
        boolean neg = val.signum() < 0;
        BigDecimal abs = val.abs().setScale(2, RoundingMode.DOWN);
        long cents = abs.movePointRight(2).longValue();
        long dollars = cents / 100;
        long c = cents % 100;
        String num = (neg ? "-" : "") + String.format("%,d.%02d", dollars, c);
        return String.format("%16s", num);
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

    private static String formatSignedDecimal(BigDecimal val, int totalDigits, int scale) {
        boolean neg = val.signum() < 0;
        BigDecimal scaled = val.abs().setScale(scale, RoundingMode.DOWN).movePointRight(scale);
        String digits = String.format("%0" + totalDigits + "d", scaled.longValueExact());
        char last = digits.charAt(totalDigits - 1);
        int d = last - '0';
        char overpunch;
        if (neg) {
            overpunch = (d == 0) ? '}' : (char) ('J' + (d - 1));
        } else {
            overpunch = (d == 0) ? '{' : (char) ('A' + (d - 1));
        }
        return digits.substring(0, totalDigits - 1) + overpunch;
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

    private static int parseInt(String s, int start, int len) {
        return Integer.parseInt(s.substring(start, start + len));
    }

    private static long parseLong(String s, int start, int len) {
        return Long.parseLong(s.substring(start, start + len));
    }

    private static void writeOutputs(Path dir) throws IOException {
        Files.write(dir.resolve("ACCTOUT"), acctOut.toByteArray());
        Files.write(dir.resolve("REJOUT"), rejOut.toByteArray());
        Files.write(dir.resolve("RPTOUT"), rptOut.toByteArray());
    }
}
