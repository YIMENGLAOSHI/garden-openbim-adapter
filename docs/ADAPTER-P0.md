# ADAPTER-P0：终端协议适配层落地记录（2026-12-22）

> 分支 `fix/adapter-p0`。依据两份审计/设计文档（生态核查 2024–2026 + 仓库审计与
> 终端协议适配架构）实施 P0 范围，**如实执行其边界**：dry-run 与任务取消登记，
> 不开真机传输（属 P1，需实机验证）。

## 1. 审计核对结果（文档声明 vs 代码实况）

| 声明 | 核实方法 | 结果 |
|---|---|---|
| garden-openbim-adapter 支持 IFC 后端 | `tools/ir_to_ifc.py` 符号计数 | ✅ ifcopenshell×5，`results/packs/` 75 个 IFC 产物 |
| 支持 Revit API 后端 | `tools/ir_to_revit_csharp.py` | ✅ C# 生成器存在，ledger S3-MAP 回执在案（Revit 侧执行待教育版许可） |
| 支持 **Speckle（可选）** | `tools/*.py` 全文检索 | ❌ **代码 0 命中，README 1 命中** → 已写入 ledger `GAP-SPECKLE` 挂账行（修复或降级声明由作者决定） |
| STEP/DXF/3MF 导出 | 同上 | ❌ 全 0 → 本分支补 **DXF**（零依赖 R12），STEP/3MF 留 P1 |
| 设备协议（Moonraker/OctoPrint/GRBL/Bambu） | 两仓全检索 | ❌ 0 命中 → 本分支补 **dry-run 适配器**（真机传输 P1） |
| evidence-schema 回执 | ledger.csv 检查 | 部分：自有 12 列 CSV 纪律良好（S1–S3 带 sha256+verdict），但无 JSON 回执 → 本分支补 `receipt.py` |
| ai-revit-refactored 为"C# Addin + MCP 桥" | 克隆核对 | ✅ 属实且远超文档体量（3.2MB：BridgeServer 全 C#、McpServer、Print3D 含 gate 审批门禁、20+ 测试文件）——审计文档"3KB"系索引元数据误导 |

## 2. 本分支交付（全部零依赖 stdlib）

| 文件 | 内容 | 自检 |
|---|---|---|
| `tools/contracts.py` | 统一契约层：EvidenceLevel 五级 / PreflightResult / SafetyLimits / CapabilityManifest / JobReceipt / ArtifactExporter / DeviceAdapter + 文档一新增 GenerationAdapter / MCPToolAdapter / QuoteOrderAdapter + 写门禁原语 `gate_write_op` | 10/10 |
| `tools/export_dxf.py` | IR→DXF R12 平面分图：图层=楼层，box→矩形，extrusion→闭合多段线；**mesh_ref 不静默丢弃**（占位 TEXT+issues）；$INSUNITS 跟随 IR 单位声明 | 10/10 |
| `tools/receipt.py` | garden-receipt/v0 JSON 回执：逐文件 sha256+bytes，级别天花板 `machine_checked`（超限直接 ValueError），r4_disclaimer 逐字常量；`check` 子命令重哈希验证；同步追加 ledger | 6/6 |
| `tools/device_adapter.py` | Moonraker / OctoPrint / Bambu-LAN(Developer Mode) 三适配器：能力申报、dry-run 提交、预检（bbox/温度限制）、取消；**真机路径一律 denied 而非假装成功**（P0 边界） | 27/27 |
| `results/demo_3storey.dxf` + `results/receipts/S4-EXP.json` | 端到端实证：demo IR→DXF→回执→ledger 行 S4-EXP | check=OK |
| `ledger/ledger.csv` +2 行 | S4-EXP（通过）；GAP-SPECKLE（挂账） | — |

## 3. 纪律对齐

- **证据阶梯**：dry-run 回执 `generated`；本仓自产 JSON 天花板 `machine_checked`；
  `externally_validated` 需外部锚点（SID 命题一，代码强制 ValueError）。
- **R4**：所有 JobReceipt/回执携带逐字常量；红旗/告警≠指控。
- **缺失即声明**：单位未声明写 `$INSUNITS=0` 并记 issue；mesh_ref 无 2D 投影放占位
  实体；P0 几何水密检查显式标注 "not run in P0"。
- **写门禁**：`dry_run=True` 默认；真跑需 `confirm=True`+审批票据（复用
  garden-ecosystem 的 ASK→approve(ttl) 语义，bloombloomgarden 的 confirm 显式化）。

## 4. 遗留（P1 候选，按文档路线图）

1. 真机 transport（Moonraker REST/WS、OctoPrint REST、Bambu MQTT+FTPS）+ executed 级回执；
2. Speckle `operations.receive3`/BundleBuilder 适配器（对齐 2026.9 破坏性变更）或 README 降级声明；
3. STEP（需 OCC 依赖，走 ai-revit 的 docker 路线）与 3MF 容器写出；
4. 几何预检深化（水密/流形/最小壁厚——接 OrcaSlicer `--repair/--inspect-mesh` 或 trimesh）；
5. ai-revit-refactored 侧同契约复用（其 Print3D/gate.py 已具审批雏形，可收敛到本 contracts）。
