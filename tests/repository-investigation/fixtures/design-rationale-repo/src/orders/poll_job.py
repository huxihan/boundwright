"""合成实现：旧的定时轮询任务。"""
import warnings


def poll_payment_results(gateway, store):
    # @deprecated 已由 payment_callback.handle_payment_callback 取代，暂未删除
    warnings.warn('poll_payment_results is deprecated', DeprecationWarning)
    for result in gateway.list_recent():
        store.save(result)
