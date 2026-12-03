"""合成实现：支付回调入口，按幂等键对账后回写订单。"""


def handle_payment_callback(store, event):
    if store.seen(event['idempotencyKey']):
        return 'duplicate'
    order = store.load(event['orderId'])
    order['status'] = 'paid'
    store.save(order)
    return 'ok'
