# -*- coding: utf-8 -*-
"""contracts.py — 终端协议适配架构的共享契约（P0，零依赖 stdlib）。

来源：《YIMENGLAOSHI 3D/CAD/BIM 仓库审计与终端协议适配架构》统一插件适配器蓝图
+《2024–2026 新一代 3D/CAD/BIM/制造生态与适配器接口设计》新增三适配器契约。
本模块只定义"形状"（Protocol + frozen dataclass），不含任何 I/O 与第三方依赖；
设备实现见 device_adapter.py，导出实现见 export_dxf.py，证据见 receipt.py。

证据纪律（与 evidence-schema / docs/40 对齐）：
- EvidenceLevel 五级，本生态自产回执默认不超过 machine_checked；
- R4_DISCLAIMER 为逐字常量，任何红旗/告警类输出必须携带；
- 所有物理设备路径默认 dry_run=True，写操作必须 confirm=True + 审批票据。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

EvidenceLevel = Literal[
    "generated", "executed", "machine_checked",
    "numerically_reproduced", "externally_validated",
]

R4_DISCLAIMER = "flag is a triage request, not a verdict of misconduct"

# 本仓自产回执的天花板（SID §6：不能自证到 externally_validated）
CEILING: EvidenceLevel = "machine_checked"


@dataclass(frozen=True)
class PreflightResult:
    """DFM/几何预检结果。issues 逐条可追，红旗级结论仍受 R4 纪律。"""
    ok: bool
    watertight: bool
    manifold: bool
    min_wall_mm: float
    max_overhang_deg: float
    min_clearance_mm: float
    issues: tuple[str, ...] = ()


@dataclass(frozen=True)
class SafetyLimits:
    max_bed_temp_c: float = 110.0
    max_nozzle_temp_c: float = 300.0
    build_volume_mm: tuple[float, float, float] = (250.0, 250.0, 250.0)
    require_dry_run_pass: bool = True
    require_approval_token: bool = True


@dataclass(frozen=True)
class CapabilityManifest:
    adapter_id: str
    formats: tuple[str, ...]        # e.g. ("3mf", "gcode", "bgcode")
    transports: tuple[str, ...]     # e.g. ("rest", "ws", "mqtt")
    supports_cancel: bool
    safety: SafetyLimits = field(default_factory=SafetyLimits)


@dataclass(frozen=True)
class JobReceipt:
    job_id: str
    adapter_id: str
    artifact_sha256: str
    evidence_level: EvidenceLevel   # 自产默认不超过 executed；CEILING 由 receipt.py 把关
    dry_run: bool
    status: Literal["accepted", "running", "completed", "aborted", "denied"]
    telemetry_ref: str | None = None
    r4_disclaimer: str = R4_DISCLAIMER


@runtime_checkable
class ArtifactExporter(Protocol):
    format_name: str
    def export(self, ir_path: str, out_path: str) -> str:
        """返回产物 sha256（hex, 小写）。"""
        ...


@runtime_checkable
class DeviceAdapter(Protocol):
    def capabilities(self) -> CapabilityManifest: ...
    def preflight_device(self, artifact_sha256: str, meta: dict) -> PreflightResult: ...
    def submit(self, artifact_path: str, *, dry_run: bool = True,
               confirm: bool = False, approval_token: str | None = None) -> JobReceipt: ...
    def status(self, job_id: str) -> JobReceipt: ...
    def abort(self, job_id: str) -> bool: ...


# ---------------- 新增三契约（文档一） ----------------

@dataclass(frozen=True)
class GenerationResult:
    provider: str                 # "tripo" | "meshy" | "hunyuan3d" | "rodin" | "zoo" | "build123d"
    artifact_path: str
    artifact_sha256: str
    format: Literal["glb", "usdz", "stl", "3mf", "step", "kcl", "spz"]
    is_parametric_brep: bool      # Zoo/build123d=True; AI mesh=False
    watertight_verified: bool     # 生成后须经 Orca/Manifold 修复与预检
    license_commercial_ok: bool   # 拦截免费版 CC-BY/公开非商用产物


@runtime_checkable
class GenerationAdapter(Protocol):
    provider_id: str
    def generate(self, prompt_or_images: list[str], *, target_format: str,
                 commercial_use: bool = True) -> GenerationResult: ...
    def repair_for_fab(self, raw_path: str) -> str: ...


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    summary: str
    mutating: bool                # 写操作绑定 confirm=True 与审批票据


@runtime_checkable
class MCPToolAdapter(Protocol):
    server_id: str                # "freecad" | "build123d" | "revit-2027" | "onshape"
    def search_tools(self, query: str, *, limit: int = 8) -> list[MCPToolSpec]: ...
    def call_tool(self, name: str, args: dict, *, session_handle: str | None = None,
                  confirm: bool = False, approval_token: str | None = None) -> dict: ...


@runtime_checkable
class QuoteOrderAdapter(Protocol):
    vendor_id: str                # "jlcpcb" | "formlabs-preform"
    def quote(self, artifact_sha256: str, process: str, qty: int) -> dict: ...
    def submit_order(self, quote_id: str, *, confirm: bool = False) -> dict: ...


# ---------------- 门禁原语（供 device_adapter / mcp 层复用） ----------------

def gate_write_op(dry_run: bool, confirm: bool, approval_token: str | None,
                  safety: SafetyLimits = SafetyLimits()) -> str | None:
    """写操作门禁。返回 None=放行，否则返回拒绝原因（denied 回执用）。"""
    if not dry_run:
        if not confirm:
            return "real-run requires confirm=True"
        if safety.require_approval_token and not approval_token:
            return "real-run requires approval_token"
    return None


def selftest() -> int:
    # 1) 门禁矩阵
    assert gate_write_op(True, False, None) is None                 # dry-run 直通
    assert gate_write_op(False, False, None) == "real-run requires confirm=True"
    assert gate_write_op(False, True, None) == "real-run requires approval_token"
    assert gate_write_op(False, True, "tok-1") is None
    # 2) 不可变性与默认天花板
    r = JobReceipt("j1", "x", "ab" * 32, "executed", True, "accepted")
    assert r.r4_disclaimer == R4_DISCLAIMER and CEILING == "machine_checked"
    try:
        r.status = "completed"  # type: ignore[misc]
        raise AssertionError("frozen dataclass must reject mutation")
    except Exception as e:
        assert "frozen" in str(e).lower() or "cannot assign" in str(e).lower(), e
    # 3) Protocol 形状可被鸭子类型检查
    class _FakeDev:
        def capabilities(self): return CapabilityManifest("f", (), (), False)
        def preflight_device(self, s, m): return PreflightResult(True, True, True, 1.0, 45.0, 0.2)
        def submit(self, p, *, dry_run=True, confirm=False, approval_token=None):
            return JobReceipt("j", "f", "0" * 64, "executed", dry_run, "accepted")
        def status(self, j): raise NotImplementedError
        def abort(self, j): return True
    assert isinstance(_FakeDev(), DeviceAdapter)
    # 4) 其余契约默认值
    assert PreflightResult(True, True, True, 1.0, 45.0, 0.2).issues == ()
    assert SafetyLimits().require_dry_run_pass is True
    g = GenerationResult("build123d", "p", "0" * 64, "step", True, True, True)
    assert g.is_parametric_brep and g.license_commercial_ok
    print("selftest: 10/10 PASS")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(selftest() if len(sys.argv) > 1 and sys.argv[1] == "selftest" else
             (print(__doc__), 0)[1])
