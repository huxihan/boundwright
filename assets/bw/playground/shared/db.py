"""共享内存底座（模拟存量仓库数据库与网关日志）。"""
from __future__ import annotations

STORE: dict[str, dict] = {
    'orders': {},
    'audit_events': {},
}


def reset_store() -> None:
    STORE['orders'].clear()
    STORE['audit_events'].clear()


def append_event(order_id: str, action: str, detail: str) -> None:
    bucket = STORE['audit_events'].setdefault(order_id, [])
    bucket.append({'action': action, 'detail': detail})
