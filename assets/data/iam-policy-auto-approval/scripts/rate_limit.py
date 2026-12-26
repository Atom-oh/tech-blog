"""초당 3, 5, 8회로 5초 동안 불러 호출 제한이 걸리는지 본다. 재시도는 끈다. 유료 호출 160회."""
import sys,time,json,concurrent.futures as cf,boto3
from botocore.config import Config
c=boto3.client('accessanalyzer',region_name='ap-northeast-2',config=Config(retries={'total_max_attempts':1},max_pool_connections=50))
P=json.dumps({"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"sqs:ListQueues","Resource":"*"}]})
f={'nna':lambda:c.check_no_new_access(existingPolicyDocument=P,newPolicyDocument=P,policyType='IDENTITY_POLICY'),
'cang':lambda:c.check_access_not_granted(policyDocument=P,policyType='IDENTITY_POLICY',access=[{'actions':['iam:PassRole']}]),
'val':lambda:c.validate_policy(policyDocument=P,policyType='IDENTITY_POLICY')}
def one(k):
    try: f[k]();return 'ok'
    except Exception as e: return type(e).__name__
for k in ('nna','cang','val'):
  for rate in (3,5,8):
    n=rate*5; t0=time.time()
    with cf.ThreadPoolExecutor(30) as ex:
        fs=[]
        for i in range(n):
            time.sleep(max(0,t0+i/rate-time.time())); fs.append(ex.submit(one,k))
        r=[x.result() for x in fs]
    print(k,rate,'/s',r.count('ok'),'/',n,set(r),flush=True); time.sleep(3)
