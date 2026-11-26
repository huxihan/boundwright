"""存量电商订单服务（故意保留四类典型架构坏味道供靶场实操诊断）。

内置问题导览：
1. 散装隐式布尔标志（`implicit-state-flags`）：用 is_paid / is_shipped / is_cancelled / refund_pending
   组合表达订单生命周期，缺少单一显式状态机守卫；
2. 跨聚合越权直写（`cross-aggregate-mutation`）：cancel_order 绕过 coupons.wallet.restore_coupon，
   直接篡改 `wallet._WALLET_LEDGER` 私有字典并凭空追加退券条目；
3. 实现漂移（`DRIFT`）：业务规则禁止对已发货（is_shipped=True）订单直接执行普通取消退券，
   但 cancel_order 漏检 `is_shipped`，导致已发货订单被静默取消并违规退券；
4. 状态流转盲区（`GAP`）：handle_refund_callback 仅处理了 SUCCESS 与 REJECTED，
   当支付网关回调 TIMEOUT 时去向未定义（订单悬空卡死在 refund_pending=True）。
"""
from __future__ import annotations

from coupons import wallet
from shared import db


def create_order(order_id: str, user_id: str, total_cents: int, coupon_code: str | None = None) -> dict:
    if order_id in db.STORE['orders']:
        raise ValueError(f'duplicate order: {order_id}')
    discount = wallet.redeem_coupon(user_id, coupon_code) if coupon_code else 0
    payable = max(0, total_cents - discount)
    order = {
        'order_id': order_id,
        'user_id': user_id,
        'total_cents': total_cents,
        'payable_cents': payable,
        'coupon_code': coupon_code,
        'discount_cents': discount,
        # 坏味道 1：散装布尔标志代替显式生命周期枚举
        'is_paid': False,
        'is_shipped': False,
        'is_cancelled': False,
        'refund_pending': False,
    }
    db.STORE['orders'][order_id] = order
    db.append_event(order_id, 'created', f'payable={payable}')
    return dict(order)


def pay_order(order_id: str) -> dict:
    order = db.STORE['orders'][order_id]
    if order['is_cancelled']:
        raise ValueError('cannot pay cancelled order')
    if order['is_paid']:
        raise ValueError('order already paid')
    order['is_paid'] = True
    db.append_event(order_id, 'paid', 'payment captured')
    return dict(order)


def ship_order(order_id: str) -> dict:
    order = db.STORE['orders'][order_id]
    if not order['is_paid'] or order['is_cancelled']:
        raise ValueError('order must be paid and active before shipping')
    order['is_shipped'] = True
    db.append_event(order_id, 'shipped', 'parcel dispatched')
    return dict(order)


def cancel_order(order_id: str) -> dict:
    """取消订单（含存量 DRIFT 漏洞与跨模块私有账本越权直写）。"""
    order = db.STORE['orders'][order_id]
    if order['is_cancelled']:
        return dict(order)

    # 坏味道 3（DRIFT）：未拦截 order['is_shipped']，已发货订单仍可被取消并退券！
    order['is_cancelled'] = True
    if order['is_paid']:
        order['refund_pending'] = True

    if order['coupon_code']:
        # 坏味道 2（跨聚合越权直写）：绕过 wallet.restore_coupon 强行向私有 _WALLET_LEDGER 塞入新券！
        wallet._WALLET_LEDGER.setdefault(order['user_id'], []).append({
            'code': order['coupon_code'],
            'amount_cents': order['discount_cents'],
            'used': False,
        })

    db.append_event(order_id, 'cancelled', 'cancelled without shipped guard')
    return dict(order)


def handle_refund_callback(order_id: str, gateway_result: str) -> dict:
    """处理异步退款网关回调（含存量 GAP 未知去向盲区）。"""
    order = db.STORE['orders'][order_id]
    if not order['refund_pending']:
        raise ValueError('no pending refund')

    if gateway_result == 'SUCCESS':
        order['refund_pending'] = False
        order['is_paid'] = False
        db.append_event(order_id, 'refund-settled', 'ok')
    elif gateway_result == 'REJECTED':
        order['refund_pending'] = False
        db.append_event(order_id, 'refund-rejected', 'manual check')
    # 坏味道 4（GAP）：gateway_result == "TIMEOUT"（或其它状态码）时无分支处理，状态悬空！
    return dict(order)
