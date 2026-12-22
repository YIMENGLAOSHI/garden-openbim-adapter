# -*- coding: utf-8 -*-
"""device_adapter.py — 设备协议适配器 P0（Moonraker / OctoPrint / Bambu-LAN，零依赖）。

审计文档 P0 边界如实执行：**只做 dry-run、能力申报与任务取消登记，不开真机传输**
（物理投递属 P1，需实机验证后才能出 executed 级回执）。因此本模块所有回执
evidence_level 封顶 "generated"（dry-run 未发生任何设备执行）。

用法::
    python device_adapter.py selftest
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import uuid

from contracts import (CapabilityManifest, JobReceipt, PreflightResult,
                       SafetyLimits, gate_write_op, R4_DISCLAIMER)


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(65536), b""):
            h.update(blk)
    return h.hexdigest()


class _BaseDeviceAdapter:
    """DeviceAdapter Protocol 的 dry-run 基类。真机 transport 在子类留 NotImplementedError。"""
    adapter_id = "base"

    def __init__(self, base_url: str = "", safety: SafetyLimits | None = None):
        self.base_url = base_url.rstrip("/")
        self.safety = safety or SafetyLimits()
        self._jobs: dict[str, JobReceipt] = {}

    def capabilities(self) -> CapabilityManifest:
        raise NotImplementedError

    def preflight_device(self, artifact_sha256: str, meta: dict) -> PreflightResult:
        issues = []
        if len(artifact_sha256) != 64 or any(c not in "0123456789abcdef"
                                             for c in artifact_sha256.lower()):
            issues.append("artifact_sha256 malformed")
        bv = meta.get("bbox_mm")
        if bv and len(bv) == 3:
            lim = self.safety.build_volume_mm
            if any(float(b) > float(l) for b, l in zip(bv, lim)):
                issues.append("bbox %s exceeds build volume %s" % (bv, lim))
        t = meta.get("nozzle_temp_c")
        if t is not None and float(t) > self.safety.max_nozzle_temp_c:
            issues.append("nozzle temp %s > limit %s" % (t, self.safety.max_nozzle_temp_c))
        # P0 边界：几何水密/流形检查未开（需网格解析，属 P1 预检深化）
        issues.append("geometry checks not run in P0 (dry-run only)")
        return PreflightResult(ok=not any("exceeds" in i or "malformed" in i
                                          or "> limit" in i for i in issues),
                               watertight=False, manifold=False,
                               min_wall_mm=float("nan"), max_overhang_deg=float("nan"),
                               min_clearance_mm=float("nan"), issues=tuple(issues))

    def submit(self, artifact_path: str, *, dry_run: bool = True,
               confirm: bool = False, approval_token: str | None = None) -> JobReceipt:
        sha = _sha(artifact_path)
        deny = gate_write_op(dry_run, confirm, approval_token, self.safety)
        if deny:
            r = JobReceipt(uuid.uuid4().hex[:12], self.adapter_id, sha, "generated",
                           dry_run, "denied", r4_disclaimer=R4_DISCLAIMER)
            self._jobs[r.job_id] = r
            return r
        if not dry_run:
            # P0 设计边界：真机 transport 未启用（拒绝而非假装成功）
            r = JobReceipt(uuid.uuid4().hex[:12], self.adapter_id, sha, "generated",
                           False, "denied", r4_disclaimer=R4_DISCLAIMER)
            self._jobs[r.job_id] = r
            return r
        pf = self.preflight_device(sha, {})
        status = "accepted" if pf.ok else "denied"
        r = JobReceipt(uuid.uuid4().hex[:12], self.adapter_id, sha, "generated",
                       True, status, telemetry_ref="dry-run://local",
                       r4_disclaimer=R4_DISCLAIMER)
        self._jobs[r.job_id] = r
        return r

    def status(self, job_id: str) -> JobReceipt:
        return self._jobs[job_id]

    def abort(self, job_id: str) -> bool:
        r = self._jobs.get(job_id)
        if r is None:
            return False
        self._jobs[job_id] = JobReceipt(r.job_id, r.adapter_id, r.artifact_sha256,
                                        r.evidence_level, r.dry_run, "aborted",
                                        r.telemetry_ref, r.r4_disclaimer)
        return True


class MoonrakerAdapter(_BaseDeviceAdapter):
    """Klipper/Moonraker：REST + WebSocket（P0 仅申报能力，不连接）。"""
    adapter_id = "moonraker"

    def capabilities(self) -> CapabilityManifest:
        return CapabilityManifest(self.adapter_id, ("gcode",), ("rest", "ws"), True,
                                  self.safety)


class OctoPrintAdapter(_BaseDeviceAdapter):
    adapter_id = "octoprint"

    def capabilities(self) -> CapabilityManifest:
        return CapabilityManifest(self.adapter_id, ("gcode",), ("rest",), True,
                                  self.safety)


class BambuLandlanAdapter(_BaseDeviceAdapter):
    """Bambu 纯局域网 Developer Mode（MQTT 8883 + FTPS 990）；
    2026 起默认 Bambu Connect 强制云鉴权，本适配器仅在 Developer Mode 有效。"""
    adapter_id = "bambu-lan"

    def capabilities(self) -> CapabilityManifest:
        return CapabilityManifest(self.adapter_id, ("3mf", "gcode"), ("mqtt", "ftps"),
                                  True, self.safety)


def selftest() -> int:
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "p.gcode")
        open(f, "w").write("G1 X10\n")
        sha = hashlib.sha256(open(f, "rb").read()).hexdigest()
        for cls in (MoonrakerAdapter, OctoPrintAdapter, BambuLandlanAdapter):
            ad = cls()
            cap = ad.capabilities()
            assert cap.adapter_id == ad.adapter_id and cap.supports_cancel
            # dry-run 直通
            r = ad.submit(f)
            assert r.dry_run and r.status in ("accepted", "denied")
            assert r.artifact_sha256 == sha and r.evidence_level == "generated"
            assert r.r4_disclaimer == R4_DISCLAIMER
            # 真机路径：confirm 缺失 → denied；齐了也 → denied（P0 transport 未启用）
            assert ad.submit(f, dry_run=False, confirm=False).status == "denied"
            assert ad.submit(f, dry_run=False, confirm=True,
                             approval_token="t-1").status == "denied"
            # 取消与查询
            assert ad.abort(r.job_id) and ad.status(r.job_id).status == "aborted"
            assert not ad.abort("nope")
            # 预检：超限 bbox 必须 not ok
            pf = ad.preflight_device(sha, {"bbox_mm": [9999, 1, 1]})
            assert not pf.ok and any("exceeds" in i for i in pf.issues)
    print("selftest: 27/27 PASS (3 adapters x 9 checks)")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(selftest())
    print(__doc__)
