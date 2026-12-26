#!/usr/bin/env python3
"""일반 Lambda와 Lambda Managed Instances의 한 달 요금을 견주고 손익분기를 찾는다. Python 3.9 이상, 외부 패키지 없음.

  python3 breakeven.py --calls 30000000 --ms 200 --memory 2048

단가는 2026-12-26에 AWS Price List API로 조회한 서울 리전(ap-northeast-2), arm64, Linux 온디맨드 값이다.
  https://aws.amazon.com/lambda/pricing/  https://aws.amazon.com/ec2/pricing/on-demand/
  https://aws.amazon.com/ebs/pricing/  https://aws.amazon.com/vpc/pricing/  https://aws.amazon.com/privatelink/pricing/
다른 리전이나 할인은 옵션으로 바꿔 넣는다. 공개 가격으로 계산한 값이며 청구서가 아니다.
"""
import argparse
import math

HOURS = 730                       # 한 달
GB_SECOND = 0.0000133334          # 일반 Lambda arm64, 첫 구간
PER_REQUEST = 0.20 / 1_000_000    # 두 방식이 같다
# 종류: (vCPU, 메모리 GiB, EC2 시간당, 관리비 시간당)
INSTANCES = {
    "m7g.large": (2, 8, 0.1003, 0.015045), "m8g.large": (2, 8, 0.11034, 0.016545), "m8g.xlarge": (4, 16, 0.22068, 0.033105),
    "c8g.xlarge": (4, 8, 0.17952, 0.026925), "c9g.xlarge": (4, 8, 0.19568, 0.029352), "r8g.large": (2, 16, 0.14212, 0.021315),
}


def instances_needed(concurrency, a):
    """몰릴 때의 동시 실행을 목표 사용률 안에서 받는 데 필요한 대수. 최소 대수보다 작아지지 않는다."""
    per_instance = a.env_per_instance * a.slots * a.max_util / 100
    return max(a.min_instances, math.ceil(round(concurrency * a.peak / per_instance, 9)))


def managed_fixed(n, a):
    _, _, ec2, fee = INSTANCES[a.instance]
    ec2 = a.ec2_price if a.ec2_price is not None else ec2
    fee = a.fee_price if a.fee_price is not None else fee
    return {
        "인스턴스": n * ec2 * (1 - a.ec2_discount / 100) * HOURS,
        "관리비": n * fee * HOURS,             # 할인은 관리비에 적용되지 않는다
        "디스크": n * a.ebs_gb * a.ebs_price,
        "VPC 엔드포인트": a.endpoints * a.azs * a.endpoint_price * HOURS,
        "NAT": a.nat * a.nat_price * HOURS + a.nat_gb * a.nat_price_gb,
    }


def costs(calls, a):
    concurrency = calls * a.ms / 1000 / (HOURS * 3600)
    n = instances_needed(concurrency, a)
    free_gbs, free_calls = (400_000, 1_000_000) if a.free_tier else (0, 0)
    gb_s = max(0, calls * a.ms / 1000 * a.memory / 1024 - free_gbs)
    requests = max(0, calls - free_calls) * PER_REQUEST
    standard = {"실행 시간": gb_s * a.gb_second * (1 - a.lambda_discount / 100), "요청": requests}
    managed = dict(managed_fixed(n, a), 요청=requests)
    return concurrency, n, standard, managed


def breakeven(a, limit=2000):
    """Managed Instances가 처음 싸지는 월 호출 수. 대수가 늘 때마다 요금이 계단처럼 뛰므로 대수별로 찾는다."""
    per_call = a.ms / 1000 * a.memory / 1024 * a.gb_second * (1 - a.lambda_discount / 100)
    free = 400_000 * a.gb_second * (1 - a.lambda_discount / 100) if a.free_tier else 0
    per_instance = a.env_per_instance * a.slots * a.max_util / 100 / a.peak
    to_calls = HOURS * 3600 / (a.ms / 1000)
    for n in range(a.min_instances, a.min_instances + limit):
        need = (sum(managed_fixed(n, a).values()) + free) / per_call
        low = 0 if n == a.min_instances else (n - 1) * per_instance * to_calls
        if max(need, low) <= n * per_instance * to_calls:
            return max(need, low), n
    return None, None


def parser():
    p = argparse.ArgumentParser(description="Lambda Managed Instances 손익분기 계산", formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    f = p.add_argument
    f("--calls", type=float, required=True, help="한 달 호출 수"); f("--ms", type=float, required=True, help="호출당 실행 시간(ms)")
    f("--memory", type=int, default=2048, help="지금 일반 Lambda의 메모리(MB)")
    f("--instance", choices=sorted(INSTANCES), default="m8g.large"); f("--min-instances", type=int, default=3, help="늘 떠 있는 대수")
    f("--env-per-instance", type=int, default=1, help="인스턴스 한 대에 뜬 실행 환경 수"); f("--slots", type=int, default=16, help="실행 환경 하나가 동시에 받는 요청 수")
    f("--max-util", type=float, default=45, help="가장 바쁠 때 채울 슬롯 사용률(%%). 직접 잰 자동 확장에서 새로 시작했을 때 45%%, 몰린 직후에는 30%%였다"); f("--peak", type=float, default=1, help="가장 바쁠 때가 평균의 몇 배인가")
    f("--ebs-gb", type=float, default=0, help="인스턴스당 디스크(GB)"); f("--ebs-price", type=float, default=0.0912)
    f("--endpoints", type=int, default=0, help="이 함수 때문에 새로 만든 VPC 엔드포인트 종류 수"); f("--azs", type=int, default=2, help="엔드포인트를 둔 가용 영역 수"); f("--endpoint-price", type=float, default=0.013)
    f("--nat", type=int, default=0, help="이 함수 때문에 새로 만든 NAT 게이트웨이 수"); f("--nat-gb", type=float, default=0, help="NAT를 지나는 월 데이터(GB)"); f("--nat-price", type=float, default=0.059); f("--nat-price-gb", type=float, default=0.059)
    f("--ec2-discount", type=float, default=0, help="EC2 할인율(%%). 관리비에는 적용 안 됨"); f("--lambda-discount", type=float, default=0, help="일반 Lambda 실행 시간 할인율(%%)")
    f("--gb-second", type=float, default=GB_SECOND); f("--ec2-price", type=float); f("--fee-price", type=float); f("--free-tier", action="store_true", help="Lambda 무료 사용량을 뺀다")
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    if min(a.calls, a.ms, a.memory, a.min_instances, a.slots, a.env_per_instance, a.max_util) <= 0 or a.peak < 1:
        raise SystemExit("0보다 큰 값을 넣고, --peak는 1 이상으로 적으세요")
    concurrency, n, standard, managed = costs(a.calls, a)
    total_s, total_m = sum(standard.values()), sum(managed.values())
    show = lambda d: " + ".join(f"{k} {v:,.2f}" for k, v in d.items() if v)
    print(f"평균 동시 실행     {concurrency:.2f}개")
    print(f"일반 Lambda        월 ${total_s:,.2f}")
    print(f"  {show(standard)}")
    print(f"Managed Instances  월 ${total_m:,.2f} ({a.instance} {n}대)")
    print(f"  {show(managed)}")
    print(f"슬롯 사용률        {concurrency / (n * a.env_per_instance * a.slots) * 100:.1f}%  (자리 {n * a.env_per_instance * a.slots}개)")
    print(f"더 싼 쪽           {'Managed Instances' if total_m < total_s else '일반 Lambda'}, 월 ${abs(total_m - total_s):,.2f} 차이")
    calls, m = breakeven(a)
    if calls is None:
        print("손익분기           없음. 호출이 늘어도 싸지지 않음")
    else:
        c = calls * a.ms / 1000 / (HOURS * 3600)
        print(f"손익분기           평균 동시 실행 {c:.2f}개부터 싸짐")
        print(f"  월 {calls:,.0f}회, 슬롯 사용률 {c / (m * a.env_per_instance * a.slots) * 100:.1f}%, {m}대")
        if concurrency > c and total_m >= total_s:
            print(f"  주의: 지금은 {n}대가 필요해 다시 비싸진 구간. 위의 '더 싼 쪽'을 따르세요")


if __name__ == "__main__":
    main()
