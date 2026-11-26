#!/usr/bin/env python3
"""零外部依赖存量靶场交互演练入口：一键重现隐式布尔状态、越权直写、DRIFT 与 GAP。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from coupons import wallet
from orders import service
from shared import db


def run_demo_scenario() -> dict:
    db.reset_store()
    wallet.reset_wallets()

    wallet.issue_coupon('u-100', 'WELCOME50', 500)
    created = service.create_order('ord-1', 'u-100', total_cents=2000, coupon_code='WELCOME50')
    paid = service.pay_order('ord-1')
    shipped = service.ship_order('ord-1')

    # 触发存量 DRIFT + 跨模块私有账本直写：订单已发货仍被静默取消并退回优惠券
    drifted_cancel = service.cancel_order('ord-1')
    # 触发存量 GAP：网关返回 TIMEOUT 后 refund_pending 永久卡死为 True
    gap_after_timeout = service.handle_refund_callback('ord-1', 'TIMEOUT')

    return {
        'createdPayableCents': created['payable_cents'],
        'shippedBeforeCancel': shipped['is_shipped'],
        'driftShippedAndCancelledSimultaneously': (
            drifted_cancel['is_shipped'] and drifted_cancel['is_cancelled']
        ),
        'availableCouponsAfterDriftCancel': len(wallet.available_coupons('u-100')),
        'gapStuckInRefundPendingAfterTimeout': gap_after_timeout['refund_pending'],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='以 JSON 输出靶场复现结果')
    args = parser.parse_args()
    summary = run_demo_scenario()
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print('=== Boundwright（筑界）迷你存量靶场复现报告 ===')
        print(f"1. 用券下单应付金额 (分): {summary['createdPayableCents']}")
        print(
            '2. [DRIFT + 散装布尔矛盾态] 已发货订单被取消 (is_shipped & is_cancelled 同为 True): '
            f"{summary['driftShippedAndCancelledSimultaneously']}"
        )
        print(
            '3. [跨模块私有账本越权直写] 绕过公开接口直接向 _WALLET_LEDGER 塞回可用券数: '
            f"{summary['availableCouponsAfterDriftCancel']}"
        )
        print(
            '4. [GAP 状态流转盲区] 网关 TIMEOUT 回调后 refund_pending 悬空卡死: '
            f"{summary['gapStuckInRefundPendingAfterTimeout']}"
        )
        print('\n下一步请阅读 PLAYGROUND.md，运行 `bw status` 与 `bw quickstart --focus orders` 开始破冰！')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
