"""원자료에서 계정 ID, 자원 ID, 내부 IP, 경로를 가려 measured/에 쓰고 summary.json을 만든다. 저장소 루트에서 실행한다"""
import gzip, os, re, subprocess, sys
from pathlib import Path
W=Path(os.environ['WORKDIR']); R=W/'raw'; D=Path('assets/data/pod-node-credentials'); M=D/'measured'; M.mkdir(exist_ok=True)
def clean(s):
    s=re.sub(r'(?<![\d.])\d{12}(?!\d)','111122223333',s); s=re.sub(r'\bi-[0-9a-f]{17}\b','i-EXAMPLE',s)
    s=re.sub(r'\b(vpc|subnet|sg|eni|lt|nat|rtb|vol|eipassoc|iip-assoc|ami)-[0-9a-f]{8,}\b',r'\1-EXAMPLE',s)
    s=re.sub(r'\bip-10-\d+-\d+-\d+','ip-10-0-x-x',s); s=re.sub(r'\b10\.\d+\.\d+\.\d+\b','10.0.x.x',s)
    s=re.sub(r'\bARO[A-Z0-9]{10,}','AROAEXAMPLE',s); s=re.sub(r' Go to https://\S*authorization-details.*','',s); s=re.sub(r'/home/\S+','<경로>',s)
    return s
big={'cut','cut-60s','cut-long','tail','long'}
for f in sorted(R.iterdir()):
    if f.name=='matrix-first-stopped.jsonl' or f.name=='survey-templates.txt' or not f.is_file(): continue
    t=clean(f.read_text())
    if f.stem in big and f.suffix=='.jsonl':
        with open(M/(f.name+'.gz'),'wb') as o, gzip.GzipFile(fileobj=o,mode='wb',mtime=0,filename='') as g: g.write(t.encode())
    else: (M/f.name).write_text(t)
s=subprocess.run([sys.executable,D/'scripts/summarize.py',M],capture_output=True,text=True,check=True).stdout; (M/'summary.json').write_text(s)
