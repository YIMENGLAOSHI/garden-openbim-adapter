# -*- coding: utf-8 -*-
"""quote_adapter.py — QuoteOrderAdapter 实现：沙箱厂商（可跑）+ JLCPCB 骨架（凭据门）。

设计对齐 contracts.QuoteOrderAdapter：quote(artifact_sha256, process, qty) /
submit_order(quote_id, confirm)。

- SandboxVendor：确定性本地报价公式，**明写 sandbox**，用于把"报价→下单→回执"
  的门禁与回执链跑通（网络效应演示不依赖真账号）。
- JlcpcbAdapter：真实 API 骨架——凭据只从环境变量读取（JLCPCB_APP_KEY /
  JLCPCB_APP_SECRET），缺失即 clean error（NOT_VERIFIED），不匿名打真接口
  （JLCPCB 报价接口需签名鉴权；未持凭据时任何"成功"都只能是编造）。
  端点/字段以官方文档为准，本骨架把 request/sign 层留白并显式 raise，
  避免"看起来实现了"的假象。

用法::
    python quote_adapter.py selftest
    python quote_adapter.py quote --process fdm --qty 2 --sha <artifact_sha256>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import uuid

R4 = "flag is a triage request, not a verdict of misconduct"


class SandboxVendor:
    vendor_id = "sandbox-local"

    def __init__(self, rate_per_cm3=0.06, rate_per_h=2.5, setup=8.0):
        self.r = (rate_per_cm3, rate_per_h, setup)

    def quote(self, artifact_sha256, process="fdm", qty=1, volume_cm3=10.0,
              hours=2.0):
        if len(artifact_sha256) != 64:
            raise ValueError("artifact_sha256 must be 64-hex")
        g = self.r
        unit = round(volume_cm3 * g[0] + hours * g[1] + g[2], 2)
        qid = "sbx-" + hashlib.sha256(("%s|%s|%d|%s|%g" % (
            artifact_sha256, process, int(qty), volume_cm3, hours)).encode()
            ).hexdigest()[:10]          # 内容派生 id：沙箱=确定性夹具
        return {"schema": "quote/v0", "vendor": self.vendor_id, "sandbox": True,
                "quote_id": qid,
                "artifact_sha256": artifact_sha256, "process": process, "qty": int(qty),
                "unit_cost_usd": unit, "total_usd": round(unit * int(qty), 2),
                "valid_for": "24h",
                "note": "SANDBOX 公式价，非厂商实价", "r4_disclaimer": R4}

    def submit_order(self, quote, confirm=False):
        if not confirm:
            return {"status": "denied", "reason": "ordering requires confirm=True",
                    "vendor": self.vendor_id, "r4_disclaimer": R4}
        return {"status": "accepted", "vendor": self.vendor_id, "sandbox": True,
                "order_id": "sbx-o-" + quote["quote_id"][4:],
                "quote_sha256": hashlib.sha256(
                    json.dumps(quote, sort_keys=True).encode()).hexdigest(),
                "r4_disclaimer": R4}


class JlcpcbAdapter:
    """真 API 骨架：无凭据不装通，有凭据也先停在待实现签名层。"""

    vendor_id = "jlcpcb"
    BASE = "https://api.jlcpcb.com"

    def quote(self, artifact_sha256, process="3d_printing", qty=1, **_):
        key = os.environ.get("JLCPCB_APP_KEY")
        secret = os.environ.get("JLCPCB_APP_SECRET")
        if not (key and secret):
            return {"status": "not_verified", "vendor": self.vendor_id,
                    "note": "NOT_VERIFIED: JLCPCB_APP_KEY/SECRET 未配置——"
                            "不匿名打真接口，不编造报价",
                    "r4_disclaimer": R4}
        raise NotImplementedError(
            "JLCPCB 签名/端点字段须按官方文档一手实现（P1）；"
            "骨架拒绝在未验证签名方案时发请求")

    def submit_order(self, quote, confirm=False):
        return {"status": "denied", "vendor": self.vendor_id,
                "reason": "real ordering gated behind implemented+verified API layer",
                "r4_disclaimer": R4}


def selftest() -> int:
    sbx = SandboxVendor()
    sha = "a" * 64
    q = sbx.quote(sha, "fdm", 2)
    assert q["sandbox"] and q["total_usd"] == round(q["unit_cost_usd"] * 2, 2)
    assert len(q["quote_id"]) > 8 and q["r4_disclaimer"] == R4
    try:
        sbx.quote("short", "fdm", 1); raise AssertionError("must reject bad sha")
    except ValueError:
        pass
    o_no = sbx.submit_order(q, confirm=False)
    assert o_no["status"] == "denied"
    o = sbx.submit_order(q, confirm=True)
    assert o["status"] == "accepted" and len(o["quote_sha256"]) == 64
    # JLCPCB 无凭据路径：not_verified 而非编造（清掉环境以防外部注入）
    old = {k: os.environ.pop(k, None) for k in ("JLCPCB_APP_KEY", "JLCPCB_APP_SECRET")}
    j = JlcpcbAdapter().quote(sha)
    assert j["status"] == "not_verified"
    assert JlcpcbAdapter().submit_order(q)["status"] == "denied"
    for k, v in old.items():
        if v:
            os.environ[k] = v
    print("selftest: 8/8 PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="quote_adapter.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quote")
    q.add_argument("--process", default="fdm")
    q.add_argument("--qty", type=int, default=1)
    q.add_argument("--sha", required=True)
    q.add_argument("--vendor", default="sandbox", choices=["sandbox", "jlcpcb"])
    q.add_argument("--volume-cm3", type=float, default=10.0)
    q.add_argument("--hours", type=float, default=2.0)
    o = sub.add_parser("order")
    o.add_argument("--quote-json", required=True)
    o.add_argument("--confirm", action="store_true")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    v = SandboxVendor() if a.vendor == "sandbox" else JlcpcbAdapter()
    if a.cmd == "quote":
        out = v.quote(a.sha, a.process, a.qty, volume_cm3=a.volume_cm3, hours=a.hours) \
            if a.vendor == "sandbox" else v.quote(a.sha, a.process, a.qty)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    quote = json.load(open(a.quote_json, encoding="utf-8"))
    print(json.dumps(v.submit_order(quote, confirm=a.confirm), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
