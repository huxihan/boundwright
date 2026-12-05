中文 | [English](PLAYGROUND.en.md)

# Boundwright（筑界）迷你存量靶场实操导览（3–5 分钟）

欢迎来到零外部依赖的迷你电商存量仓库靶场！本仓库仅使用 Python 3 标准库，浓缩了成熟存量项目引入 AI 开发时最典型的四类隐患：

1. **散装布尔状态标志（`implicit-state-flags`）**：[orders/service.py](orders/service.py) 用 `is_paid`、`is_shipped`、`is_cancelled`、`refund_pending` 散装布尔值拼凑生命周期；
2. **跨模块越权直写（`cross-aggregate-mutation`）**：`orders` 绕过 [coupons/wallet.py](coupons/wallet.py) 的公开接口直接篡改私有 `_WALLET_LEDGER`；
3. **实现漂移（`DRIFT`）**：已发货订单调用 `cancel_order` 未被守卫拦截，产生“已发货且已取消”矛盾态并违规退券；
4. **未知去向盲区（`GAP`）**：`handle_refund_callback` 收到 `"TIMEOUT"` 时缺少状态去向处理，且全仓处于**零初始单测**状态（共享底座见 [shared/db.py](shared/db.py)）。

---

## 第 1 步（30 秒）：直跑靶场复现病灶并查看状态探针

在当前靶场目录执行：

```sh
python3 demo_cli.py
bw status
```

你会看到 [demo_cli.py](demo_cli.py) 毫秒级复现上述 `DRIFT` 与 `GAP`，且 `bw status` 报告当前处于 `未初始化（uninitialized）` 并推荐**单模块极速破冰**。

---

## 第 2 步（2 分钟）：挂载 `/bw` 技能并对 `orders` 启动单模块极速破冰

只锁定 `orders` 一个目录，把 `coupons` 与 `shared` 自动隔离为外围保护区：

```sh
bw install --workspace .
bw quickstart --focus orders
```

随后在你的 AI 编程助手（Antigravity / Codex / Claude Code 等）中直接发送：

> 使用 `/bw` 对 `orders` 目录执行单模块极速破冰：检出状态机里的 `DRIFT` 与 `GAP`，把外围模块封为 `L0` 黑盒保护区，生成离线 `inspector.html` 并落地最小回归护栏。

---

## 第 3 步（1 分钟）：打开离线把关台并验证越界修改拦截

定标硬化完成后，在终端体验日常最小回归闭环：

```sh
# 1. 查看并打开零外部网络请求的单文件离线把关台 inspector.html
bw open

# 2. 验证受控模块 orders 改动精准路由最小必跑单测
bw route --changed orders/service.py

# 3. 验证外围 L0 黑盒模块 coupons 被 Default-Deny 门禁机械拦截（拒绝越界顺手改坏邻接模块）
bw route --changed coupons/wallet.py
```
