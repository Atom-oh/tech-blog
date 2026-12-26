"""측정 전에 API의 제약만 본 사전 확인. 정답표의 사례는 쓰지 않았다."""
import boto3,json,time
c=boto3.client('accessanalyzer',region_name='ap-northeast-2')
def P(*s): return json.dumps({"Version":"2012-10-17","Statement":list(s)})
def A(a,r,**k): return {"Effect":"Allow","Action":a,"Resource":r,**k}
def D(a,r,**k): return {"Effect":"Deny","Action":a,"Resource":r,**k}
def t(n,f,**k):
    s=time.time()
    try: r=f(**k); o=r.get('result') or [(x['findingType'],x['issueCode']) for x in r['findings']]; e=r.get('message','')+' '+str([x.get('description') for x in r.get('reasons',[])])
    except Exception as x: o='ERR';e=str(x)[:300]
    print(f'{n:34}',o,round(time.time()-s,2),e)
B='arn:aws:s3:::amzn-s3-demo-probe'
q=A('sqs:ListQueues','*')
crit=['arn:aws:s3:::amzn-s3-demo-vault','arn:aws:s3:::amzn-s3-demo-vault/*','arn:aws:iam::111122223333:role/ops-admin']
t('crit res vs ListQueues *',c.check_access_not_granted,policyDocument=P(q),policyType='IDENTITY_POLICY',access=[{'resources':crit}])
t('crit res vs ListAllMyBuckets *',c.check_access_not_granted,policyDocument=P(A('s3:ListAllMyBuckets','*')),policyType='IDENTITY_POLICY',access=[{'resources':crit}])
t('crit res vs ec2:Describe* *',c.check_access_not_granted,policyDocument=P(A('ec2:Describe*','*')),policyType='IDENTITY_POLICY',access=[{'resources':crit}])
t('2 access items',c.check_access_not_granted,policyDocument=P(q),policyType='IDENTITY_POLICY',access=[{'resources':crit},{'actions':['iam:PassRole']}])
t('action wildcard',c.check_access_not_granted,policyDocument=P(q),policyType='IDENTITY_POLICY',access=[{'actions':['iam:Put*']}])
t('actions neg-cond',c.check_access_not_granted,policyDocument=P(A('iam:PassRole','*',Condition={'StringEquals':{'iam:PassedToService':'ec2.amazonaws.com'}})),policyType='IDENTITY_POLICY',access=[{'actions':['iam:PassRole']}])
cur=[A('s3:GetObject',B+'/*'),D('s3:GetObject',B+'/x/*')]
t('union dup sid',c.check_no_new_access,existingPolicyDocument=P(dict(q,Sid='a'),dict(cur[0],Sid='a')),newPolicyDocument=P(q),policyType='IDENTITY_POLICY')
t('remove deny',c.check_no_new_access,existingPolicyDocument=P(*cur),newPolicyDocument=P(cur[0]),policyType='IDENTITY_POLICY')
t('empty existing',c.check_no_new_access,existingPolicyDocument=P(),newPolicyDocument=P(q),policyType='IDENTITY_POLICY')
t('unsupported type',c.check_no_public_access,policyDocument=P(dict(A('ecr:*','*'),Principal='*')),resourceType='AWS::ECR::Repository')
t('identity as public',c.check_no_public_access,policyDocument=P(q),resourceType='AWS::S3::Bucket')
t('bad json',c.check_no_new_access,existingPolicyDocument=P(q),newPolicyDocument='{',policyType='IDENTITY_POLICY')
t('bad json V',c.validate_policy,policyDocument='{',policyType='IDENTITY_POLICY')
t('typo NNA',c.check_no_new_access,existingPolicyDocument=P(q),newPolicyDocument=P(A('sqs:LstQueues','*')),policyType='IDENTITY_POLICY')
t('typo V',c.validate_policy,policyDocument=P(A('sqs:LstQueues','*')),policyType='IDENTITY_POLICY')

def R(*s): return json.dumps({"Version":"2012-10-17","Statement":[dict(x,Principal=p) for p,x in s]})
q=A('sqs:ListQueues','*')
dn=D('sns:DeleteTopic','*'); wide=D(['sns:DeleteTopic','sns:Publish'],'*'); al=A('*','*')
I=dict(policyType='IDENTITY_POLICY')
t('deny removed, doc only',c.check_no_new_access,existingPolicyDocument=P(q,dn),newPolicyDocument=P(q),**I)
t('deny removed, allow-all',c.check_no_new_access,existingPolicyDocument=P(al,dn),newPolicyDocument=P(al),**I)
t('deny widened, allow-all',c.check_no_new_access,existingPolicyDocument=P(al,dn),newPolicyDocument=P(al,wide),**I)
def T(*s): return json.dumps({"Version":"2012-10-17","Statement":list(s)})
svc={"Effect":"Allow","Principal":{"Service":"sqs.amazonaws.com"},"Action":"sts:AssumeRole"}
RP=dict(policyType='RESOURCE_POLICY')
t('trust same',c.check_no_new_access,existingPolicyDocument=T(svc),newPolicyDocument=T(svc),**RP)
t('trust CANG act',c.check_access_not_granted,policyDocument=T(svc),access=[{'actions':['iam:PassRole']}],**RP)
t('trust CANG res',c.check_access_not_granted,policyDocument=T(svc),access=[{'resources':['arn:aws:iam::111122223333:role/x']}],**RP)
ta={"Effect":"Allow","Principal":"*","Action":"sts:*"}; td={"Effect":"Deny","Principal":"*","Action":"sts:AssumeRole","Condition":{"Bool":{"aws:MultiFactorAuthPresent":"false"}}}
t('trust deny removed allow-all',c.check_no_new_access,existingPolicyDocument=T(ta,td),newPolicyDocument=T(ta),**RP)
t('trust noresource V',c.validate_policy,policyDocument=T(svc),policyType='RESOURCE_POLICY',validatePolicyResourceType='AWS::IAM::AssumeRolePolicyDocument')
q2=dict(A('sqs:SendMessage','arn:aws:sqs:ap-northeast-2:111122223333:probe'),Principal='*')
t('res deny',c.check_no_new_access,existingPolicyDocument=T(dict(al,Principal='*'),dict(D('sqs:SendMessage','*'),Principal='*')),newPolicyDocument=T(dict(al,Principal='*')),**RP)
