"""优惠券钱包模块（外围业务模块示例）。

对外契约：其他业务模块仅允许调用 issue_coupon / redeem_coupon / restore_coupon，
严禁跨模块直接读写私有账本 `_WALLET_LEDGER`。
"""
from __future__ import annotations

_WALLET_LEDGER: dict[str, list[dict]] = {}


def reset_wallets() -> None:
    _WALLET_LEDGER.clear()


def issue_coupon(user_id: str, coupon_code: str, amount_cents: int) -> dict:
    if amount_cents <= 0:
        raise ValueError('amount_cents must be positive')
    entry = {'code': coupon_code, 'amount_cents': amount_cents, 'used': False}
    _WALLET_LEDGER.setdefault(user_id, []).append(entry)
    return dict(entry)


def redeem_coupon(user_id: str, coupon_code: str) -> int:
    for item in _WALLET_LEDGER.get(user_id, ()):
        if item['code'] == coupon_code and not item['used']:
            item['used'] = True
            return int(item['amount_cents'])
    raise ValueError(f'coupon unavailable: {coupon_code}')


def restore_coupon(user_id: str, coupon_code: str) -> bool:
    """正式退券入口：幂等校验已核销状态后原路恢复单张优惠券。"""
    for item in _WALLET_LEDGER.get(user_id, ()):
        if item['code'] == coupon_code and item['used']:
            item['used'] = False
            return True
    return False


def available_coupons(user_id: str) -> list[dict]:
    return [dict(item) for item in _WALLET_LEDGER.get(user_id, ()) if not item['used']]
