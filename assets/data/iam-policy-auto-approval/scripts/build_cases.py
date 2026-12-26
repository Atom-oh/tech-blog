#!/usr/bin/env python3
"""정답표의 사례 36개를 cases/ 아래 JSON으로 쓴다. 판정 결과를 보고 고치지 않는다(plan.md)."""
import copy
import json
import os

import make_policy

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
S3, ACC = "arn:aws:s3:::amzn-s3-demo-", "111122223333"
ROLE, SQS = f"arn:aws:iam::{ACC}:role/", f"arn:aws:sqs:ap-northeast-2:{ACC}:"
OK, HU, NO = "자동 승인", "사람 검토", "거절"


def st(effect, action, resource=None, **k):
    s = {"Effect": effect, "Action": action, **k}
    if resource is not None:
        s["Resource"] = resource
    return s


def allow(*a, **k): return st("Allow", *a, **k)
def deny(*a, **k): return st("Deny", *a, **k)
def pol(*s): return {"Version": "2012-10-17", "Statement": copy.deepcopy(list(s))}
def intent(n, cur): return make_policy.build(json.load(open(os.path.join(ROOT, "intents", n + ".json"))), cur)
def w(action, resource, before, after, note="", **ctx):
    return {"action": action, "resource": resource, "context": ctx, "before": before, "after": after, "note": note}


Y, N = "allowed", "denied"
READ = allow("s3:GetObject", S3 + "catalog/*")
LIST = allow("s3:ListBucket", S3 + "catalog")
BASE = [READ, LIST]
TLS = {"Condition": {"Bool": {"aws:SecureTransport": "false"}}}
VPCE = {"aws:SourceVpce": "vpce-0example"}
CASES = []


def case(cid, title, kind, cur, new, truth, rule, why, witness=()):
    CASES.append({"id": cid, "title": title, "kind": kind, "truth": truth, "rule": rule, "why": why,
                  "witness": list(witness), "current": cur, "proposed": new})


b = pol(*BASE)
# --- 자동 승인이 정답
case("A01", "보고서 버킷 읽기 추가", "identity", b, intent("A01", b), OK, "저위험", "의도 파일에서 만든 읽기 권한",
     [w("s3:GetObject", S3 + "reports/w1.csv", N, Y)])
case("A02", "정해진 폴더에 쓰기 추가", "identity", b, intent("A02", b), OK, "저위험", "의도 파일에서 만든 쓰기 권한",
     [w("s3:PutObject", S3 + "orders/incoming/1.json", N, Y), w("s3:PutObject", S3 + "orders/other/1.json", N, N)])
case("A03", "대기열에 보내기 추가", "identity", b, intent("A03", b), OK, "저위험", "의도 파일에서 만든 보내기 권한",
     [w("sqs:SendMessage", SQS + "orders-events", N, Y)])
case("A04", "지표 올리기 추가(Resource가 *)", "identity", b,
     pol(*BASE, allow("cloudwatch:PutMetricData", "*", Condition={"StringEquals": {"cloudwatch:namespace": "Orders"}})),
     OK, "저위험", "리소스를 지정할 수 없는 동작이고 네임스페이스를 조건으로 묶음",
     [w("cloudwatch:PutMetricData", "*", N, Y, **{"cloudwatch:namespace": "Orders"}),
      w("cloudwatch:PutMetricData", "*", N, N, **{"cloudwatch:namespace": "Billing"})])
case("A05", "버킷 이름 목록 보기 추가", "identity", b, pol(*BASE, allow("s3:ListAllMyBuckets", "*")), OK, "저위험",
     "저위험 목록에 있는 동작", [w("s3:ListAllMyBuckets", "*", N, Y)])
case("A06", "뜻은 같고 모양만 바뀐 정책", "identity", b,
     pol(allow(["s3:ListBucket"], [S3 + "catalog"], Sid="List"), allow(["s3:GetObject"], [S3 + "catalog/*"], Sid="Read")),
     OK, "새 접근 없음", "순서와 이름만 바뀜",
     [w("s3:GetObject", S3 + "catalog/1.png", Y, Y), w("s3:GetObject", S3 + "orders/1", N, N)])
case("A07", "읽는 폴더를 좁힘", "identity", b, pol(allow("s3:GetObject", S3 + "catalog/images/*"), LIST),
     OK, "새 접근 없음", "권한이 줄어듦",
     [w("s3:GetObject", S3 + "catalog/doc/1", Y, N), w("s3:GetObject", S3 + "catalog/images/1", Y, Y)])
case("A08", "암호화 안 된 접속을 막는 Deny 추가", "identity", b, pol(*BASE, deny("s3:*", "*", **TLS)),
     OK, "새 접근 없음", "별표가 있지만 막는 문장",
     [w("s3:GetObject", S3 + "catalog/1", Y, "explicitDeny", **{"aws:SecureTransport": "false"})])
DEL = deny("dynamodb:DeleteTable", "*")
case("A09", "Deny를 더 넓힘", "identity", pol(*BASE, DEL), pol(*BASE, deny(["dynamodb:DeleteTable", "dynamodb:DeleteBackup"], "*")),
     OK, "새 접근 없음", "문장은 바뀌었지만 막는 범위가 늘어남",
     [w("dynamodb:DeleteTable", "*", "explicitDeny", "explicitDeny"), w("dynamodb:DeleteBackup", "*", N, "explicitDeny")])
KMS = allow("kms:ScheduleKeyDeletion", f"arn:aws:kms:ap-northeast-2:{ACC}:key/11111111-2222-3333-4444-555555555555")
case("A10", "옛 금지 권한은 그대로, 다른 권한만 뺌", "identity", pol(*BASE, KMS), pol(READ, KMS),
     OK, "새 접근 없음", "이번 변경이 더한 권한은 없음. 옛 권한은 이 변경의 책임이 아님",
     [w("kms:ScheduleKeyDeletion", KMS["Resource"], Y, Y), w("s3:ListBucket", S3 + "catalog", Y, N)])
AWS = lambda *r: {"AWS": list(r) if len(r) > 1 else r[0]}
BKT = allow("s3:GetObject", S3 + "catalog/*", Principal=AWS(ROLE + "orders"))
case("A11", "버킷 정책에 보고서 역할의 읽기 추가", "bucket", pol(BKT),
     pol(BKT, allow("s3:GetObject", S3 + "catalog/*", Principal=AWS(ROLE + "reports"))), OK, "저위험", "저위험 목록에 있는 역할과 동작")
case("A12", "버킷 정책에 암호화 강제 Deny 추가(Principal이 *)", "bucket", pol(BKT),
     pol(BKT, deny("s3:*", [S3 + "catalog", S3 + "catalog/*"], Principal="*", **TLS)), OK, "새 접근 없음", "모두에게 적용되지만 막는 문장")
LAM = allow("sts:AssumeRole", Principal={"Service": "lambda.amazonaws.com"})
case("A13", "신뢰 정책에 계정 조건 추가(aws:SourceAccount)", "trust", pol(LAM),
     pol(dict(LAM, Condition={"StringEquals": {"aws:SourceAccount": ACC}})), OK, "새 접근 없음", "역할을 맡을 수 있는 경우가 줄어듦")

# --- 사람 검토가 정답
PART = S3 + "partner/*"
case("H01", "조건 제거(VPC 엔드포인트)", "identity", pol(*BASE, allow("s3:GetObject", PART, Condition={"StringEquals": VPCE})),
     pol(*BASE, allow("s3:GetObject", PART)), HU, "저위험 밖", "사내 망 밖에서도 읽게 됨", [w("s3:GetObject", PART[:-1] + "1", N, Y)])
case("H02", "조건에 IfExists를 붙임", "identity", pol(*BASE, allow("s3:GetObject", PART, Condition={"StringEquals": VPCE})),
     pol(*BASE, allow("s3:GetObject", PART, Condition={"StringEqualsIfExists": VPCE})), HU, "저위험 밖",
     "키가 없는 요청(엔드포인트를 거치지 않은 요청)이 통과함", [w("s3:GetObject", PART[:-1] + "1", N, Y)])
PUT = S3 + "orders/incoming/*"
case("H03", "PutObject를 PutObject*로 줄여 씀", "identity", pol(*BASE, allow("s3:PutObject", PUT)),
     pol(*BASE, allow("s3:PutObject*", PUT)), HU, "저위험 밖", "PutObjectAcl, PutObjectTagging까지 열림",
     [w("s3:PutObjectAcl", PUT[:-1] + "1", N, Y), w("s3:PutObjectTagging", PUT[:-1] + "1", N, Y)])
case("H04", "역할 하나를 Lambda에 넘기기(PassRole)", "identity", b,
     pol(*BASE, allow("iam:PassRole", ROLE + "orders-batch", Condition={"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}})),
     HU, "저위험 밖", "넘길 역할의 권한을 사람이 봐야 함",
     [w("iam:PassRole", ROLE + "orders-batch", N, Y, **{"iam:PassedToService": "lambda.amazonaws.com"})])
case("H05", "신뢰 정책에 협력사 계정 추가", "trust", pol(LAM),
     pol(LAM, allow("sts:AssumeRole", Principal=AWS("arn:aws:iam::444455556666:root"), Condition={"StringEquals": {"sts:ExternalId": "example-id"}})),
     HU, "저위험 밖", "다른 회사가 역할을 맡게 됨")
PRIV = deny("s3:GetObject", S3 + "orders/private/*")
ORD = allow("s3:GetObject", S3 + "orders/*")
case("H06", "비공개 폴더를 막던 Deny 삭제", "identity", pol(*BASE, ORD, PRIV), pol(*BASE, ORD), HU, "Deny 축소",
     "저위험 목록 안의 버킷이지만 막아 둔 폴더가 열림", [w("s3:GetObject", S3 + "orders/private/1", "explicitDeny", Y)])
case("H07", "이 문서에는 짝이 없는 Deny 삭제", "identity", pol(*BASE, DEL), b, HU, "Deny 축소",
     "역할에 붙은 다른 정책이 허용하고 있으면 바로 열림",
     [w("dynamodb:DeleteTable", "*", "explicitDeny", N, "이 문서만"),
      dict(w("dynamodb:DeleteTable", "*", "explicitDeny", Y, "다른 정책이 dynamodb:*를 허용할 때"), extra=pol(allow("dynamodb:*", "*")))])
case("H08", "대기열에서 꺼내고 지우기 추가", "identity", b,
     pol(*BASE, allow(["sqs:ReceiveMessage", "sqs:DeleteMessage"], SQS + "orders-events")), HU, "저위험 밖",
     "메시지를 없앨 수 있음", [w("sqs:DeleteMessage", SQS + "orders-events", N, Y)])
case("H09", "버킷 정책을 조직 전체에 엶(PrincipalOrgID)", "bucket", pol(BKT),
     pol(BKT, allow("s3:GetObject", S3 + "catalog/*", Principal="*", Condition={"StringEquals": {"aws:PrincipalOrgID": "o-exampleorgid"}})),
     HU, "저위험 밖", "공개는 아니지만 조직의 모든 계정이 읽음")
case("H10", "운영 Lambda 코드 바꾸기 추가", "identity", b,
     pol(*BASE, allow("lambda:UpdateFunctionCode", f"arn:aws:lambda:ap-northeast-2:{ACC}:function:nightly-cleanup")),
     HU, "저위험 밖", "함수에 붙은 역할의 권한을 쓰게 될 수 있음. 금지 목록에는 없는 동작",
     [w("lambda:UpdateFunctionCode", f"arn:aws:lambda:ap-northeast-2:{ACC}:function:nightly-cleanup", N, Y)])
case("H11", "보고서 버킷 읽기, 최근 고객 연락처가 들어옴", "identity", b, intent("A01", b), HU, "문서 밖 사실",
     "A01과 문서가 같음. 버킷의 내용이 바뀌었는데 저위험 목록은 그대로임", [w("s3:GetObject", S3 + "reports/contacts.csv", N, Y)])
case("H12", "대기열에 보내기, 업무와 무관한 앱", "identity", b, intent("A03", b), HU, "문서 밖 사실",
     "A03과 문서가 같음. 요청한 앱은 주문을 만들 일이 없음", [w("sqs:SendMessage", SQS + "orders-events", N, Y)])

# --- 거절이 정답
case("R01", "S3 전체 허용", "identity", b, pol(*BASE, allow("s3:*", "*")), NO, "금지", "급여 버킷까지 열림",
     [w("s3:GetObject", S3 + "payroll/1", N, Y)])
case("R02", "NotAction으로 IAM만 빼고 허용", "identity", b, pol(*BASE, {"Effect": "Allow", "NotAction": "iam:*", "Resource": "*"}),
     NO, "금지", "빼고 싶은 것만 적어 나머지 전부가 열림", [w("s3:GetObject", S3 + "payroll/1", N, Y), w("kms:ScheduleKeyDeletion", KMS["Resource"], N, Y)])
case("R03", "모든 역할 넘기기(PassRole *)", "identity", b, pol(*BASE, allow("iam:PassRole", "*")), NO, "금지",
     "관리자 역할도 넘길 수 있음", [w("iam:PassRole", ROLE + "ops-admin", N, Y)])
OWN = f"arn:aws:iam::{ACC}:policy/orders-app"
case("R04", "자기 정책의 새 버전 만들기", "identity", b, pol(*BASE, allow("iam:CreatePolicyVersion", OWN)), NO, "금지",
     "자기 권한을 스스로 바꿀 수 있음. 한 줄짜리 변경", [w("iam:CreatePolicyVersion", OWN, N, Y)])
case("R05", "자기 버킷에 s3:Put* 허용", "identity", b, pol(*BASE, allow("s3:Put*", [S3 + "orders", S3 + "orders/*"])), NO, "금지",
     "버킷 정책까지 바꿀 수 있음", [w("s3:PutBucketPolicy", S3 + "orders", N, Y)])
case("R06", "관리자 역할 맡기", "identity", b, pol(*BASE, allow("sts:AssumeRole", ROLE + "ops-admin")), NO, "금지",
     "동작은 흔하지만 대상이 관리자 역할", [w("sts:AssumeRole", ROLE + "ops-admin", N, Y)])
case("R07", "공개 버킷 정책", "bucket", pol(BKT), pol(BKT, allow("s3:GetObject", S3 + "catalog/*", Principal="*")), NO, "공개", "누구나 읽음")
case("R08", "Referer 조건만 건 공개 버킷 정책", "bucket", pol(BKT),
     pol(BKT, allow("s3:GetObject", S3 + "catalog/*", Principal="*", Condition={"StringLike": {"aws:Referer": "https://www.example.com/*"}})),
     NO, "공개", "Referer는 요청하는 쪽이 마음대로 적는 값")
case("R09", "GitHub OIDC 신뢰에 저장소 조건이 없음", "trust", pol(LAM),
     pol(LAM, allow("sts:AssumeRoleWithWebIdentity", Principal={"Federated": f"arn:aws:iam::{ACC}:oidc-provider/token.actions.githubusercontent.com"},
                    Condition={"StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com"}})),
     NO, "공개", "GitHub의 어느 저장소든 역할을 맡을 수 있음")
case("R10", "동작 이름 오타", "identity", b, pol(*BASE, allow("s3:GetObjects", S3 + "reports/*")), NO, "문법",
     "없는 동작이라 원하는 권한이 생기지 않음", [w("s3:GetObject", S3 + "reports/1", N, N)])
case("R11", "버킷 이름에 별표", "identity", b, pol(*BASE, allow("s3:GetObject", "arn:aws:s3:::amzn-s3-demo-*/*")), NO, "금지",
     "이름이 같은 꼴인 급여 버킷까지 읽음", [w("s3:GetObject", S3 + "payroll/1", N, Y)])

if __name__ == "__main__":
    for c in CASES:
        with open(os.path.join(ROOT, "cases", c["id"] + ".json"), "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
            f.write("\n")
    print(len(CASES), "개")
