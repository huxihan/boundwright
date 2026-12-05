[中文](PLAYGROUND.md) | English

# Boundwright Mini Brownfield Playground Walkthrough (3–5 Minutes)

Welcome to the zero-external-dependency mini e-commerce brownfield playground! This repository uses only the Python 3 standard library and condenses the four most typical hazards when mature brownfield projects adopt AI development:

1. **Scattered boolean state flags (`implicit-state-flags`)**: [orders/service.py](orders/service.py) pieces together the lifecycle from loose booleans `is_paid`, `is_shipped`, `is_cancelled`, and `refund_pending`;
2. **Cross-module unauthorized writes (`cross-aggregate-mutation`)**: `orders` bypasses the public interface of [coupons/wallet.py](coupons/wallet.py) and directly tampers with the private `_WALLET_LEDGER`;
3. **Implementation drift (`DRIFT`)**: calling `cancel_order` on a shipped order is not stopped by any guard, producing the contradictory "shipped and cancelled" state and illegally refunding the coupon;
4. **Unknown-outcome blind spot (`GAP`)**: `handle_refund_callback` has no state transition to handle a `"TIMEOUT"` result, and the entire repo starts with **zero unit tests** (shared foundation: [shared/db.py](shared/db.py)).

---

## Step 1 (30 seconds): Run the playground to reproduce the defects and check the status probe

Run in the playground directory:

```sh
python3 demo_cli.py
bw status
```

You will see [demo_cli.py](demo_cli.py) reproduce the `DRIFT` and `GAP` above in milliseconds, while `bw status` reports the workspace as `未初始化 (uninitialized)` and recommends a **single-module lightning cold start**.

---

## Step 2 (2 minutes): Mount the `/bw` skill and start a single-module cold start on `orders`

Lock only the `orders` directory; `coupons` and `shared` are automatically isolated as peripheral protected zones:

```sh
bw install --workspace .
bw quickstart --focus orders
```

Then send this directly in your AI coding assistant (Antigravity / Codex / Claude Code, etc.):

> Use `/bw` to run a single-module lightning cold start on the `orders` directory: detect the `DRIFT` and `GAP` in the state machine, seal the peripheral modules into `L0` black-box protected zones, generate the offline `inspector.html`, and put minimal regression guardrails in place.

---

## Step 3 (1 minute): Open the offline gatekeeping workbench and verify out-of-bounds edit interception

Once baseline hardening is complete, experience the daily minimal-regression loop in the terminal:

```sh
# 1. View and open the single-file offline workbench inspector.html with zero external network requests
bw open

# 2. Verify that changes to the controlled orders module route precisely to the minimal must-run unit tests
bw route --changed orders/service.py

# 3. Verify that the peripheral L0 black-box module coupons is mechanically blocked by the Default-Deny gate (refusing drive-by edits that break adjacent modules)
bw route --changed coupons/wallet.py
```
