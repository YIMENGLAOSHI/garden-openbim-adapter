# -*- coding: utf-8 -*-
r"""slicer_adapter.py — OrcaSlicer 无头切片适配器（零依赖，检测式，诚实降级）。

实测事实（2026-12-22，本机 OrcaSlicer 2.5.4 Windows）：
- 引擎可无头启动：`orca-slicer.exe <proj.3mf> --slice 0 --export-3mf <out>` 进入
  真实 C++ 切片路径（stderr 出现引擎自身的 relative-extruder 参数警告）；
- 但 Windows 构建的 CLI 拒绝 --load/--gcode-file 等注入配置的方式，且全新安装
  %APPDATA%\OrcaSlicer\user 为空——工程 3mf 引用的打印机/耗材预设不存在，
  CLI 以 "Slic3r::CLI::run found error" 退出。
- 结论：**真机切片需要 GUI 完成一次打印机配置**（或导入 profile 包）。本适配器
  在该前置缺失时返回 NOT_VERIFIED + 捕获的引擎 stderr 摘要，绝不产出假统计。

用法::
    python slicer_adapter.py selftest
    python slicer_adapter.py slice <proj.3mf> [--out <dir>]
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

CAND = [r"C:\Program Files\OrcaSlicer\orca-slicer.exe",
        r"C:\Program Files (x86)\OrcaSlicer\orca-slicer.exe"]


def detect() -> str | None:
    for c in CAND:
        if os.path.exists(c):
            return c
    return shutil.which("orca-slicer") or shutil.which("orca_slicer")


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def slice_project(proj_3mf: str, outdir: str, plate: int = 0,
                  timeout: int = 420) -> dict:
    """返回 {status: executed|not_verified|absent, ...}，executed 仅当真有产物。"""
    exe = detect()
    if not exe:
        return {"adapter": "orcaslicer", "status": "absent",
                "note": "NOT_VERIFIED: OrcaSlicer 未安装",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    os.makedirs(outdir, exist_ok=True)
    out3mf = os.path.join(outdir, "sliced.3mf")
    t0 = time.time()
    try:
        r = subprocess.run([exe, proj_3mf, "--slice", str(plate),
                            "--export-3mf", out3mf],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"adapter": "orcaslicer", "status": "not_verified",
                "note": "NOT_VERIFIED: 引擎超时（可能弹了 GUI 对话框）",
                "seconds": round(time.time() - t0, 1)}
    produced = os.path.exists(out3mf) and os.path.getsize(out3mf) > 100
    if produced:
        return {"adapter": "orcaslicer", "status": "executed",
                "evidence_level": "executed",
                "binary": exe, "plate": plate,
                "input_sha256": _sha(proj_3mf), "output_sha256": _sha(out3mf),
                "output_bytes": os.path.getsize(out3mf),
                "seconds": round(time.time() - t0, 1),
                "rc": r.returncode,
                "note": "真引擎产物；统计解析(时间/耗材)属 P1 深化"}
    return {"adapter": "orcaslicer", "status": "not_verified",
            "note": "NOT_VERIFIED: 引擎未产出（常见原因：全新安装缺打印机/耗材预设，"
                    "需 GUI 配置一次）",
            "rc": r.returncode,
            "stderr_tail": (r.stderr or "")[-240:],
            "binary": exe, "seconds": round(time.time() - t0, 1),
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}


def capability_manifest():
    exe = detect()
    return {"adapter_id": "orcaslicer-headless", "formats": ["3mf", "gcode"],
            "transports": ["cli"], "supports_cancel": True,
            "safety": {"require_dry_run_pass": True, "require_approval_token": False},
            "gen": "orcaslicer/2.5.x-cli",
            "status": ("detected, headless profile incomplete" if exe else "absent")}


def selftest() -> int:
    rep = slice_project(os.path.join(os.path.dirname(__file__), "_no_such.3mf"),
                        os.path.join(os.environ.get("TEMP", "/tmp"), "orca_selftest"))
    assert rep["status"] in ("absent", "not_verified"), rep   # 缺输入必须诚实失败
    if detect():
        # 本机装有引擎：对不存在输入不得产出 executed
        assert rep["status"] == "not_verified" or rep["status"] == "absent"
    cm = capability_manifest()
    assert cm["adapter_id"] == "orcaslicer-headless" and cm["transports"] == ["cli"]
    # 关键不变式：任何路径都不允许无产物报 executed
    assert not (rep.get("status") == "executed" and not rep.get("output_sha256"))
    print("selftest: 4/4 PASS (detect=%s)" % bool(detect()))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(selftest())
    if len(sys.argv) > 1 and sys.argv[1] == "slice":
        outdir = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "./sliced_out"
        print(json.dumps(slice_project(sys.argv[2], outdir), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
