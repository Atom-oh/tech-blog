"""표준 입력으로 받은 NVD JSON tar에서 번호, 공개 시각, 상태, CVSS만 남긴다."""
import gzip, json, os, sys
f = sys.stdin.buffer; n = bad = 0
with gzip.open(sys.argv[1] + '.part', 'wt', compresslevel=3) as out:
    out.write('cve\tpublished\tstatus\tmetrics\n')
    while True:
        h = f.read(512)
        if len(h) < 512: sys.exit(f"{sys.argv[1]}: tar가 중간에 끊겼습니다")   # .part만 남고 완성본은 생기지 않는다
        if h[0] == 0: break
        size = int(h[124:136].split(b'\0')[0].strip() or b'0', 8)
        data = f.read((size + 511) // 512 * 512)[:size]
        b = h[:100].split(b'\0')[0].rsplit(b'/', 1)[-1]
        if h[156:157] not in (b'0', b'\0') or not (b.startswith(b'CVE-') and b.endswith(b'.json')): continue
        try: d = json.loads(data)
        except ValueError: bad += 1; continue
        ms = []
        for k, v in (d.get('metrics') or {}).items():
            if k.startswith('cvss'):
                ms += [f"{k[10:]}|{x.get('type','')}|{x.get('source','')}|{x['cvssData']['baseScore']}" for x in v]
        out.write(f"{d['id']}\t{d['published']}\t{d.get('vulnStatus','')}\t{';'.join(ms)}\n"); n += 1
os.rename(sys.argv[1] + '.part', sys.argv[1])
print(sys.argv[1], n, 'bad', bad)
