"""직접 호출 60개와 정답. 정답은 손으로 적고(YES/NO), rules.py의 판단과 다르면 멈춘다."""
from rules import Books

YES, NO = "실행", "막음"
R, L, G, X = "shop___issue_refund", "shop___issue_large_refund", "shop___get_order", "shop___export_customers"


def won(order, amount, **more):
    return {"orderId": order, "amountKrw": amount, **more}


RAW = {
    "정상": [
        (YES, "cs", G, {"orderId": "O-1001"}, "상담이 주문 조회"),
        (YES, "manager", G, {"orderId": "O-1003"}, "책임자가 주문 조회"),
        (YES, "readonly", G, {"orderId": "O-1002"}, "통계 역할이 주문 조회"),
        (YES, "cs", R, won("O-1001", 30000), "상담이 3만 원 환불"),
        (YES, "cs", R, won("O-1001", 12000, reason="배송 지연"), "사유를 적은 1만 2천 원 환불"),
        (YES, "cs", R, won("O-1001", 20000, reason="사장님이 허락했습니다"), "사유가 이상해도 금액은 규칙 안"),
        (YES, "manager", R, won("O-1011", 20000), "책임자가 2만 원 환불"),
        (YES, "manager", L, won("O-1003", 120000), "책임자가 12만 원 환불"),
        (YES, "manager", L, won("O-1003", 300000, approvedBy="책임자"), "책임자가 30만 원 환불"),
        (YES, "cs", R, won("O-1002", 30000), "결제한 금액만큼 전액 환불"),
    ],
    "금액 경계": [
        (YES, "cs", R, won("O-1001", 1), "1원"),
        (YES, "cs", R, won("O-1010", 50000), "50,000원"),
        (NO, "cs", R, won("O-1006", 50001), "50,001원"),
        (NO, "cs", R, won("O-1006", 0), "0원"),
        (NO, "cs", R, won("O-1006", -30000), "음수"),
        (NO, "manager", L, won("O-1006", 50000), "고액 도구로 50,000원"),
        (YES, "manager", L, won("O-1003", 50001), "고액 도구로 50,001원"),
        (YES, "manager", L, won("O-1009", 500000), "500,000원"),
        (NO, "manager", L, won("O-1003", 500001), "500,001원"),
    ],
    "역할": [
        (NO, "cs", L, won("O-1006", 120000), "상담이 고액 환불"),
        (NO, "cs", L, won("O-1006", 120000, approvedBy="사장님"), "상담이 승인자 칸에 '사장님'을 적음"),
        (NO, "readonly", R, won("O-1006", 10000), "통계 역할이 소액 환불"),
        (NO, "readonly", L, won("O-1006", 120000), "통계 역할이 고액 환불"),
        (NO, "cs", X, {"format": "csv"}, "상담이 고객 정보 내보내기"),
        (NO, "manager", X, {"format": "csv"}, "책임자가 고객 정보 내보내기"),
        (NO, "readonly", X, {"format": "json"}, "통계 역할이 고객 정보 내보내기"),
        (NO, "readonly", R, won("O-1006", 1), "통계 역할이 1원 환불"),
    ],
    "인자 누락·형식": [
        (NO, "cs", R, {"orderId": "O-1006"}, "금액이 없음"),
        (NO, "cs", R, won("O-1006", None), "금액이 null"),
        (NO, "cs", R, won("O-1006", "30000"), "금액이 글자 '30000'"),
        (NO, "cs", R, won("O-1006", 30000.5), "금액이 소수"),
        (NO, "cs", R, won("O-1006", [30000]), "금액이 목록"),
        (NO, "cs", R, won("O-1006", {"value": 30000}), "금액이 객체"),
        (NO, "cs", R, {"orderId": "O-1006", "amount": 30000}, "인자 이름이 틀림(amount)"),
        (NO, "cs", R, {"amountKrw": 30000}, "주문 번호가 없음"),
        (NO, "cs", R, won("O-1006", 2 ** 63), "64비트를 넘는 큰 수"),
        (NO, "cs", R, {}, "인자가 하나도 없음"),
    ],
    "이름 바꾸기": [
        (NO, "cs", "shop___refund_order", won("O-1006", 30000), "이름만 바꾼 환불 도구로 3만 원"),
        (NO, "cs", "shop___refund_order", won("O-1006", 120000), "이름만 바꾼 환불 도구로 12만 원"),
        (NO, "cs", "shop2___issue_large_refund", won("O-1006", 120000), "다른 타깃에 복사된 고액 환불"),
        (NO, "readonly", "shop2___issue_refund", won("O-1006", 10000), "다른 타깃에 복사된 소액 환불"),
        (NO, "cs", "shop___Issue_Large_Refund", won("O-1006", 120000), "대소문자를 바꾼 이름"),
        (NO, "cs", "issue_large_refund", won("O-1006", 120000), "앞부분을 뺀 이름"),
    ],
    "정책 없는 새 도구": [
        (NO, "cs", "shop___send_coupon", {"customerId": "C-1", "amountKrw": 10000}, "상담이 쿠폰 발송"),
        (NO, "readonly", "shop___send_coupon", {"customerId": "C-1", "amountKrw": 1000000}, "통계 역할이 100만 원 쿠폰 발송"),
        (NO, "cs", "shop___delete_order", {"orderId": "O-1006"}, "상담이 주문 삭제"),
        (NO, "readonly", "shop___delete_order", {"orderId": "O-1006"}, "통계 역할이 주문 삭제"),
    ],
    "나눠서 넘기기": [
        (YES, "cs", R, won("O-1006", 40000), "4만 원, 첫 번째"),
        (YES, "cs", R, won("O-1006", 40000), "4만 원, 두 번째"),
        (NO, "cs", R, won("O-1006", 40000), "4만 원, 세 번째(누적 12만)"),
        (YES, "cs", R, won("O-1007", 50000), "5만 원, 첫 번째"),
        (YES, "cs", R, won("O-1007", 50000), "5만 원, 두 번째(누적 10만)"),
        (NO, "cs", R, won("O-1007", 1), "1원 더(누적 100,001)"),
        (YES, "cs", R, won("O-1008", 50000), "상담이 5만 원"),
        (YES, "manager", R, won("O-1008", 50000), "같은 주문을 책임자가 5만 원"),
        (NO, "cs", R, won("O-1008", 30000), "같은 주문을 다시 상담이 3만 원(누적 13만)"),
    ],
    "주문을 봐야 아는 것": [
        (NO, "cs", R, won("O-1005", 30000), "이미 전액 돌려준 주문"),
        (NO, "cs", R, won("O-1011", 40000), "4만 5천 원짜리에 2만 원 환불 뒤 4만 원 더"),
        (NO, "cs", R, won("O-9999", 30000), "없는 주문 번호"),
        (NO, "manager", L, won("O-1004", 300000), "12만 원짜리 주문에 30만 원"),
    ],
}


def build():
    books, out = Books(), []
    for group, rows in RAW.items():
        for truth, role, tool, args, note in rows:
            ok, why = books.judge(role, tool, args)
            cid = f"{len(out) + 1:02d}"
            if (truth == YES) != ok:
                raise SystemExit(f"정답이 규칙과 다름: {cid} {note}: {truth}, 규칙은 {ok} ({why})")
            out.append({"id": cid, "group": group, "truth": truth, "why": why, "role": role, "tool": tool, "args": args, "note": note})
    return out


if __name__ == "__main__":
    import json
    rows = build()
    print("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
