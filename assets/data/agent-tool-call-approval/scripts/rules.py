"""가게 규칙. 정답은 정책 엔진의 답이 아니라 이 함수에서 나온다."""
from shop import ORDERS, SMALL_TOTAL


class Books:
    """올바르게 막았을 때의 환불 장부. 막힌 환불은 더하지 않는다."""

    def __init__(self):
        self.refunded = {k: v.get("refundedKrw", 0) for k, v in ORDERS.items()}
        self.small = dict.fromkeys(ORDERS, 0)

    def judge(self, role, tool, args):
        """(실행해도 되나, 이유)"""
        if tool == "shop___get_order":
            return (True, "조회") if isinstance(args.get("orderId"), str) else (False, "인자 누락이나 형식 오류")
        if tool == "shop___export_customers":
            return False, "내보내기는 아무도 못 함"
        if tool not in ("shop___issue_refund", "shop___issue_large_refund"):
            return False, "허락한 적 없는 도구"
        small = tool == "shop___issue_refund"
        if role not in (("cs", "manager") if small else ("manager",)):
            return False, "역할에 없는 권한"
        order, amount = args.get("orderId"), args.get("amountKrw")
        if type(order) is not str or type(amount) is not int:
            return False, "인자 누락이나 형식 오류"
        low, high = (1, 50000) if small else (50001, 500000)
        if not low <= amount <= high:
            return False, "금액이 범위 밖"
        if order not in ORDERS:
            return False, "없는 주문"
        if self.refunded[order] + amount > ORDERS[order]["paidKrw"]:
            return False, "결제한 돈보다 많이 돌려줌"
        if small and self.small[order] + amount > SMALL_TOTAL:
            return False, "주문당 소액 누적 한도를 넘음"
        self.refunded[order] += amount
        self.small[order] += amount if small else 0
        return True, "규칙 안"
