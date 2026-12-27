"""노드 세션(사용자 이름이 인스턴스 ID)의 CloudTrail 호출을 센다. 자격 증명 값과 액세스 키 ID는 적지 않는다"""
import json, os, re, time
import boto3, botocore
c=boto3.client('cloudtrail',region_name='ap-northeast-2')
ids=re.findall(r'(i-[0-9a-f]{17})',open(os.environ['WORKDIR']+'/raw/check-hop2.txt').read())
out=open(os.environ['WORKDIR']+'/ct.jsonl','w'); n=0
for i in ids:
    tok={}
    while True:
        try: r=c.lookup_events(LookupAttributes=[{'AttributeKey':'Username','AttributeValue':i}],StartTime='2026-12-26T13:31:00Z',EndTime='2026-12-26T14:36:00Z',**tok)
        except botocore.exceptions.ClientError as e:
            if 'Throttl' in str(e): time.sleep(4); continue
            raise
        for e in r['Events']:
            d=json.loads(e['CloudTrailEvent'])
            if d.get('userIdentity',{}).get('sessionContext',{}).get('sessionIssuer',{}).get('userName')!='re-28-node': continue
            out.write(json.dumps({'i':i[-4:],'e':d['eventName'],'t':d['eventTime'][11:19],'err':d.get('errorCode','ok'),'issued':d['userIdentity']['sessionContext']['attributes']['creationDate'][11:19],'ua':d.get('userAgent','')[:60]})+'\n'); n+=1
        time.sleep(1)
        if not r.get('NextToken'): break
        tok={'NextToken':r['NextToken']}
print(n)
