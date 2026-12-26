#!/usr/bin/env python3
"""Generate fixed-width input files. Expected output comes only from the COBOL original.

usage: gen_cases.py OUTDIR        (writes sample/, ordinary/oNN/, boundary/bNN-name/)
"""
import calendar
import random
import sys
from pathlib import Path

POS, NEG = "{ABCDEFGHI", "}JKLMNOPQR"
RATES = [("SV", 0, 150), ("SV", 5000, 225), ("SV", 50000, 310), ("CK", 0, 10),
         ("CK", 10000, 50), ("TD", 0, 340), ("TD", 25000, 395)]


def signed(cents, digits):
    s = str(abs(cents)).zfill(digits)
    assert len(s) == digits, (cents, digits)
    return s[:-1] + (NEG if cents < 0 else POS)[int(s[-1])]


def acct(no, typ="SV", bal=100000, branch="0101", opened="240115", status="A",
         last=0, ytd=0, name="KIM", filler=""):
    r = (f"{no:08d}{typ:<2}{branch:<4}{opened}{signed(bal, 11)}{signed(last, 9)}"
         f"{status}{signed(ytd, 7)}{name:<20}{filler:<12}")
    assert len(r) == 80, len(r)
    return r


def txn(no, date, code, amt, memo=""):
    a = amt if isinstance(amt, str) else f"{amt:09d}"
    r = f"{no:08d}{date}{code}{a}{memo:<14}"
    assert len(r) == 40, len(r)
    return r


def rates(rows=RATES):
    return ["%-2s%09d%05d    " % r for r in rows]


def write(d, run, accts, txns, rate_rows=RATES, fee="Y", parm=None):
    d.mkdir(parents=True)
    parm = [f"{run}{fee}{'':11}"] if parm is None else parm
    for name, rows in (("PARMIN", parm), ("RATEIN", rates(rate_rows)),
                       ("ACCTIN", accts), ("TXNIN", txns)):
        (d / name).write_bytes("".join(rows).encode("latin-1"))


NAMES = ["KIM MINJUN", "LEE SEOYEON", "PARK JIHO", "CHOI HAEUN", "JUNG DOYUN", "KANG SUA",
         "CHO EUNWOO", "YOON JIWOO", "JANG SEOJUN", "LIM CHAEWON"]


def ordinary(d, seed, n, plain=False):
    """Everyday month: every type has a rate, balances stay positive, dates ascend,
    at most six withdrawals. plain=True (the public sample) has no held/closed account."""
    r = random.Random(seed)
    y, m = r.choice([(2025, 3), (2025, 6), (2025, 9), (2026, 2), (2026, 5), (2026, 11)])
    last = calendar.monthrange(y, m)[1]
    accts, txns, no = [], [], 10000000
    for i in range(n):
        no += r.randint(1, 900)
        typ = r.choices(["SV", "CK", "TD"], [5, 3, 2])[0]
        bal = r.randint(150000, 9000000)
        st = "A" if plain else r.choices("AHC", [90, 6, 4])[0]
        accts.append(acct(no, typ, bal, f"{101 + i * 3 // n:04d}",
                          f"{r.randint(5, 25):02d}{r.randint(1, 12):02d}{r.randint(1, 28):02d}",
                          st, r.randint(0, 9000), r.randint(0, 60000), r.choice(NAMES)))
        if st == "C":
            continue
        wd, floor = 0, bal
        for day in sorted(r.randint(1, last) for _ in range(r.randint(0, 7))):
            code = r.choice("DDWWF")
            amt = r.randint(100, 40000) if code != "F" else r.choice([100, 250, 500])
            if code == "W":
                wd += 1
                if wd > 6 or floor - amt < 110000:
                    continue
            floor += amt if code == "D" else -amt
            txns.append(txn(no, f"{y}{m:02d}{day:02d}", code, amt, r.choice(["ATM", "BRANCH", "ONLINE", ""])))
    write(d, f"{y}{m:02d}{last}", accts, txns)


def boundary(root):
    def case(name, run, accts, txns=(), **kw):
        write(root / name, run, list(accts), list(txns), **kw)

    J = "20260630"
    case("b01-type-without-rate", J, [acct(1, "TD", 3000000), acct(2, "ZZ", 3000000), acct(3, "CK", 500000), acct(4, "ZZ", 9000000)])
    case("b02-savings-without-rate", J, [acct(i, "SV", 2000000, opened="150101") for i in range(1, 5)] + [acct(5, "CK", 2000000), acct(6, "SV", 2000000, opened="150101")],
         rate_rows=[("CK", 0, 10)])
    case("b03-ten-withdrawals", J, [acct(i, "SV", 5000000) for i in range(1, 6)],
         [txn(i, f"202606{d + 1:02d}", "W", 1000) for i, c in zip(range(1, 6), (9, 10, 12, 17, 20)) for d in range(c)])
    case("b04-reversal-first", J, [acct(1), acct(2)],
         [txn(1, "20260603", "R", 5000)] + [txn(1, f"202606{d:02d}", "W", 100) for d in range(4, 10)] +
         [txn(2, "20260603", "R", 5000), txn(2, "20260604", "R", 5000), txn(2, "20260605", "R", 5000)])
    case("b05-withdrawal-limit", J, [acct(i, "SV", 5000000) for i in (1, 2, 3, 4)] + [acct(5, "CK", 5000000)],
         [txn(i, f"202606{d + 1:02d}", "W", 1000) for i, c in ((1, 5), (2, 6), (3, 7)) for d in range(c)] +
         [txn(4, f"202606{d + 1:02d}", "W", 1000) for d in range(7)] + [txn(4, "20260620", "R", 1000)] +
         [txn(5, f"202606{d + 1:02d}", "W", 1000) for d in range(8)])
    case("b06-dates-out-of-order", J, [acct(1, "SV", 3000000), acct(2, "TD", 3000000)],
         [txn(1, "20260620", "D", 1000000), txn(1, "20260605", "W", 500000), txn(1, "20260625", "D", 100),
          txn(2, "20260630", "D", 1000000), txn(2, "20260601", "W", 500000)])
    case("b07-leap-february", "20280229", [acct(1, "SV", 3000000), acct(2, "TD", 7000000), acct(3, "CK", -50000)],
         [txn(1, "20280229", "D", 1000000), txn(2, "20280228", "W", 100000)])
    case("b08-year-2100", "21000301", [acct(1, "SV", 3000000, opened="490301"), acct(2, "TD", 9000000)], [txn(1, "21000301", "D", 500000)])
    case("b09-deposit-overflow", J, [acct(1, "TD", 99999999000), acct(2, "SV", 100000)],
         [txn(1, "20260610", "D", 999), txn(1, "20260611", "D", 1), txn(1, "20260612", "W", 5000), txn(1, "20260613", "D", 5000)],
         rate_rows=[("SV", 0, 150), ("TD", 0, 0)])
    case("b10-ytd-overflow", J, [acct(1, "TD", 90000000, ytd=9999000), acct(2, "TD", 90000000, ytd=9700000), acct(3, "SV", 10000, ytd=9999999)])
    case("b11-overdraft-interest", J, [acct(1, "SV", -12345), acct(2, "TD", -99999), acct(3, "SV", 10000), acct(4, "SV", -1)],
         [txn(3, "20260602", "W", 500000)])
    case("b12-overdrawn-checking-fee", J, [acct(1, "CK", -300), acct(2, "CK", -100000), acct(3, "CK", 100)], [txn(3, "20260615", "W", 400)])
    case("b13-checking-fee-line", J, [acct(1, "CK", 99999), acct(2, "CK", 100000), acct(3, "CK", 99998), acct(4, "CK", 750), acct(5, "CK", 749), acct(6, "CK", 0), acct(7, "SV", 500)])
    case("b14-small-tax", J, [acct(i, "TD", b) for i, b in enumerate((232000, 232500, 233000, 236000, 240000, 262000), 1)])
    case("b15-rate-table-order", J, [acct(1, "SV", 6000000), acct(2, "TD", 6000000), acct(3, "CK", 6000000), acct(4, "ZA", 6000000)],
         rate_rows=[("SV", 50000, 310), ("SV", 0, 150), ("SV", 5000, 225)] + [("CK", 0, 10)] * 6 + [("TD", 0, 340), ("TD", 25000, 395), ("ZA", 0, 111), ("ZA", 1000, 999), ("SV", 0, 900)])
    case("b16-tier-by-average", J, [acct(1, "SV", 499950), acct(2, "SV", 499949), acct(3, "SV", 500000), acct(4, "SV", 4999950), acct(5, "SV", 10000)],
         [txn(5, "20260616", "D", 980000), txn(3, "20260630", "W", 100)])
    case("b17-bad-transactions", J, [acct(1), acct(2, status="C"), acct(3)],
         [txn(1, "20260601", "D", "00012 500"), txn(1, "20260531", "D", "000ABC000"), txn(1, "20260531", "D", 100), txn(1, "20260701", "D", 100), txn(1, "20260610", "d", 100),
          txn(1, "20260611", "X", 100), txn(1, "20260612", "D", "         "), txn(1, "20260613", "D", 100), txn(2, "20260531", "D", 100), txn(2, "20260615", "D", 100), txn(2, "20260615", "Q", 100)])
    case("b18-orphans", J, [acct(10), acct(20), acct(30, branch="0102")],
         [txn(5, "20260601", "D", 100), txn(10, "20260602", "D", 100), txn(15, "20260603", "D", "0000BAD00"), txn(20, "20260604", "W", 100), txn(25, "20250604", "Z", 100), txn(99, "20260604", "W", 100), txn(98, "20260604", "W", 100)])
    case("b19-master-out-of-sequence", J, [acct(1), acct(3), acct(2), acct(4)], [txn(1, "20260602", "D", 100), txn(2, "20260602", "D", 100)])
    case("b20-empty-master", J, [], [txn(5, "20260601", "D", 100)])
    case("b21-empty-parameter", J, [acct(1)], [], parm=[])
    case("b22-branch-returns", J, [acct(1, branch="0101"), acct(2, branch="0102"), acct(3, branch="0101"), acct(4, branch=""), acct(5, branch="01 2")])
    case("b23-loyalty-and-century", J, [acct(1, opened="230701"), acct(2, opened="230702"), acct(3, opened="230630"), acct(4, opened="491231"), acct(5, opened="500101"), acct(6, "TD", opened="100101"), acct(7, opened="240229")])
    case("b24-report-width", J, [acct(1, "TD", 1234567890, name="ALEXANDRA HAMILTONS"), acct(2, "TD", 99999999), acct(3, "TD", -1234567890), acct(4, "SV", 100, name="", filler="KEEP THIS 12")])
    case("b25-january", "20260131", [acct(1, "TD", 5000000, ytd=9999999), acct(2, "TD", 5000000, status="C", ytd=12345), acct(3, "TD", 5000000, status="H", ytd=12345, last=777)])
    # Unsigned zone digits and negative zero are legal in real files; held/closed fields pass through.
    raw = [acct(1, "TD", 5000000, status="H", last=1234, ytd=500), acct(2, "TD", 5000000, status="C", last=1234, ytd=500), acct(3, "TD", 5000000, last=1234, ytd=500)]
    raw = [x[:39] + "4" + x[40:47] + "0" + x[48:] for x in raw]
    raw.append(acct(4, "SV", 0)[:30] + "}" + acct(4, "SV", 0)[31:])
    case("b26-unsigned-zone", J, raw)
    case("b27-fee-switch-off", "20260615", [acct(1, "CK", 50000), acct(2, "SV", 50000), acct(3, "SV", 50000, status="B")], [txn(2, "20260615", "D", 100), txn(2, "20260616", "D", 100)], fee="N")
    case("b28-tax-overflow", J, [acct(1, "TD", 30000000000), acct(2, "TD", 15000000000, ytd=0)])


def main():
    out = Path(sys.argv[1])
    ordinary(out / "sample", 1, 8, plain=True)
    for i in range(1, 21):
        ordinary(out / "ordinary" / f"o{i:02d}", 1000 + i, 30)
    boundary(out / "boundary")


if __name__ == "__main__":
    main()
