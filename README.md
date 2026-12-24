# BIM-IR 一核多后端适配器 —— 千界花园

> [!NOTE]
> **📌 仓库状态** · 🟢 活跃 · `Python` · 最近推送 2026-12-25 · 提交历史见 [commits](https://github.com/YIMENGLAOSHI/garden-openbim-adapter/commits/main) · **工程枢纽与生态**
> 🏠 [账户主页](https://github.com/YIMENGLAOSHI) ｜ 🗂 [全目录 garden-index](https://github.com/YIMENGLAOSHI/garden-index) ｜ 📜 [运营登记 garden-registry](https://github.com/YIMENGLAOSHI/garden-registry)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25142555.svg)](https://doi.org/10.5281/zenodo.25142555)

**主张**：AI 建筑生成不应绑定单一软件。本线定义一个**最小语义 IR**（楼层/构件/属性/几何引用/溯源），经**分层后端**落地：

| 层 | 后端 | 理由 |
|---|---|---|
| T0 通用 | **IFC（IfcOpenShell）** | 写一次，覆盖 Bonsai / FreeCAD / Solibri / That Open Engine(web) / Blender——它们都原生读 IFC |
| T1 保真 | **Revit API（C#）** | 商业管线现实标准；Revit↔IFC 复杂几何有文档化损耗，故需原生通道 |
| T2 枢纽 | **Speckle（规划中，未实现）** | 集线器式扇出，替代逐工具适配；2026.9 起需走 `operations.receive3`/BundleBuilder。**当前代码无实现**，挂账见 `ledger/ledger.csv` GAP-SPECKLE |
| ✗ 反模式 | 直接写 bpy/GDL/各工具私有 API | 维护陷阱；IFC 存在的意义就是避免它 |

**可证伪判据（本线的研究内核）**：
1. **往返一致**：IR→后端→回读→IR'，diff≤容差（几何体积/包围盒、属性集、构件类）；
2. **IDS 合规**：产出模型过 IfcTester（机器可检交付标准）；
3. **能力交集纪律**：IR 只承载公共语义层；后端专属特性走扩展槽位，缺失即声明，不静默降级。

**诚实边界**：无实验室/无商业许可依赖——Revit 路径为"对接现实"，IFC 路径全免费可复现。教育版/试用版限制如实标注（Revit $3,005/年，学生免费，LT 无 API）。

## 🔗 关联项目（千界花园）
| 项目 | 关系 |
|---|---|
| [ai-revit-refactored](https://github.com/YIMENGLAOSHI/ai-revit-refactored) | Revit 侧既有实现（T1 后端对接对象） |
| [score-universal-ir](https://github.com/YIMENGLAOSHI/score-universal-ir) | "规则即数据"双向无损编解码的同构先例 |
| [evidence-schema](https://github.com/YIMENGLAOSHI/evidence-schema) | 判定五态口径 |
| [garden-index](https://github.com/YIMENGLAOSHI/garden-index) | 总目录 |

## 目录说明

| 目录 | 用途 |
|---|---|
| `ir/` | 最小语义 IR：`schema.json`、`examples/` 演示模型、`packs/` 75 套工程模块 |
| `tools/` | IR 校验、**IR←外部格式导入（ir_import：IFC/DXF/STL/OBJ/3MF/GLB/PLY，零依赖）**、IR→IFC、IR→Revit C#、IR→DXF、IFC 往返与三方一致性比较、终端协议适配（contracts/receipt/device_adapter/**slicer_adapter**/**quote_adapter**） |
| `ids/` | IDS 规格（IfcTester 交付标准） |
| `results/` | 生成的 IFC、IDS 报告、往返报告（产物，不手改） |
| `docs/` | 立项说明书、后端适配矩阵、往返审计协议、PACKS 与批次结果 |
| `ledger/` | 往返 / IDS 判定台账 |

## 复现命令

```bash
# IR 校验器自测 + Revit C# 生成器自测
python3 tools/ir_validate.py --selftest
python3 tools/ir_to_revit_csharp.py --selftest

# IR→IFC 与往返比较需要 ifcopenshell
python3 -m pip install -r requirements.txt
python3 tools/ir_to_ifc.py ir/examples/demo_3storey.json /tmp/demo.ifc
python3 tools/roundtrip.py ir/examples/demo_3storey.json /tmp/demo.ifc

# 输入层（零依赖，本机全绿）
python3 tools/ir_import.py selftest
python3 tools/ir_import.py results/packs/chiller_plant_room.ifc /tmp/back.json
```

**未在本机验证**：
- `tools/ir_to_ifc.py`、`tools/roundtrip.py`、`tools/revit_roundtrip.py` 依赖 `ifcopenshell`，本机未安装，**未在本机验证**（CI 装依赖后也只做导入冒烟与 `ir_validate --selftest`）。
- `tools/dynamo_import.py` 依赖 Windows + Revit API（`clr` / pythonnet），Linux 无法运行，记 **NOT_VERIFIED**。

## 输入层（源头格式，零依赖）

`tools/ir_import.py` 把"只出不进"的 IR 核补上进料口，**不依赖 ifcopenshell**：

| 格式 | 还原为 | 边界（缺失即声明） |
|---|---|---|
| `.ifc`（本仓 ir_to_ifc 子集） | extrusion 元素 + 楼层 + placement + psets | CSG/B样条/NURBS → 计入 `NOT_SUPPORTED`，不近似 |
| `.dxf`（R12 闭合 POLYLINE） | extrusion（高度为申报的合成参数） | 2D 源不含高度；LINE/ARC/CIRCLE 记 issues |
| `.stl` / `.obj` / `.3mf` | 单 `mesh_ref` 元素 + bbox/计数/sha256 | **不假装转 B-rep**（is_parametric_brep=False） |
| `.glb`（glTF 2 二进制） | 每 mesh 一个 `mesh_ref`（POSITION accessor 直读） | 材质/动画 NOT_PARSED，只取几何 |
| `.ply`（ascii / binary_little_endian） | `mesh_ref` 点集+面数 | 头无单位→如实 `undeclared`；big_endian NOT_SUPPORTED |

每条 IR 的 `meta.provenance` 带源文件 sha256。实证：75 套 pack 的 IFC 全量回读
**逐元素 id 精确匹配 75/75（1,252 构件，0 降级，~300 文件/秒）**，见 `results/import_sweep.json`；
IR→DXF→IR' 足迹面积闭环与 proxy 类不静默丢失均已固化为自检夹具（22/22）。

## 进度
- S0 IR schema v0 + 校验器 ✅（CI）
- S1 IR→IFC 往返一致 ✅ 判定=通过（4/4 精确；demo.ifc 已修正 IFC4 关系属性顺序）
- S2 IDS 合规（IfcTester）✅ 判定=通过（2/2 规格 0 fail；并抓出 S1 挂层关系反向的隐藏 bug）
- S3 IR→Revit C# 生成器 ✅ 自测通过；**Revit 端执行待教育版安装**（判据已预注册，另立批次）
- S5-IMP 输入层（IFC/DXF/STL/OBJ/3MF/GLB/PLY→IR，零依赖 7 格式）✅ 判定=通过（75/75 包逐元素 id 精确匹配，1,252 构件，0 降级；交叉核对抓出并修复 proxy 静默丢失，固化为夹具；自检 22/22）
- S6-ADP 切片/报价适配器 ✅ 判定=通过（slicer 4/4：OrcaSlicer 2.5.4 检测+无头边界如实 NOT_VERIFIED；quote 8/8：SandboxVendor 确定性夹具 + JLCPCB 凭据门骨架，无凭据不编造）

## 应用包（75 套市场稀缺工程模块包）
- [docs/PACKS.md](docs/PACKS.md)：20ft、消防水泵房、10、数据中心微模块、公共电动汽车充电站、I级洁净手术室模块、间接连接换热站、医用气体站、柴油发电机房、燃气锅炉房、制冷机房、静脉用药调配中心、医院消毒供应中心、污水处理站、UPS、内镜清洗消毒中心、生活给水加压泵房、防烟排烟风机房、检验科、曳引式电梯机房、城镇燃气门站、血液透析中心、压缩空气站、光伏发电站逆变器、建筑雨水收集回用机房、医疗废物暂存与处置间、气体灭火钢瓶间、消防应急照明与疏散、35、医用织物洗涤中心、地下汽车库、理化实验室通风柜、游泳池循环水处理机房、口腔门诊诊室、医药、职工食堂热加工间、输血科、消防高位水箱间、档案馆、数据中心液冷、加氢站、生活垃圾转运站、给水处理厂、冷链物流配送中心、机械式立体停车库、医院放射治疗中心、电子、城市综合管廊、高压氧医学中心、消防控制室、液化石油气、大型商业厨房排油烟净化系统、垃圾填埋场渗滤液处理站、深冷空分制氧制氮装置、发热门诊、工业锅炉补给水除盐水处理、电化学储能电站、通信机房、冰上运动馆、市政排水泵站、康复医学中心、汽车加油加气合建站、工业循环冷却水站、地源热泵机房、10kV、生活垃圾焚烧烟气净化系统、医院重症监护病房、地铁地下车站设备管理区、数据中心、医院产房、地铁车辆段、数据中心冷源站、制药、医院病理科、制药纯化水，75 套可审计 IFC（往返+IDS 双绿，参数全带证据分级）
<img id="packs-iso-banner" src="docs/img/ess_20ft_iso.png" width="480"> <img src="docs/img/fire_pump_room_iso.png" width="300"> <img src="docs/img/distribution_room_iso.png" width="300">

75 套工程模块包的**可视化说明文档**（中文，含三视图/构件溯源表/验证报告）：
[PACK-01](docs/packs_doc/PACK-01_ESS_Prefab_Cabin.docx) · [PACK-02](docs/packs_doc/PACK-02_Fire_Pump_Room.docx) · [PACK-03](docs/packs_doc/PACK-03_Substation_10_04kV.docx) · [PACK-04](docs/packs_doc/PACK-04_DataCenter_MicroModule.docx) · [PACK-05](docs/packs_doc/PACK-05_EV_Charging_Station.docx) · [PACK-06](docs/packs_doc/PACK-06_Clean_Operating_Room.docx) · [PACK-07](docs/packs_doc/PACK-07_Heat_Exchange_Station.docx) · [PACK-08](docs/packs_doc/PACK-08_Medical_Gas_Station.docx) · [PACK-09](docs/packs_doc/PACK-09_Diesel_Generator_Room.docx) · [PACK-10](docs/packs_doc/PACK-10_Gas_Boiler_Room.docx) · [PACK-11](docs/packs_doc/PACK-11_Chiller_Plant_Room.docx) · [PACK-12](docs/packs_doc/PACK-12_PIVAS_Compounding.docx) · [PACK-13](docs/packs_doc/PACK-13_CSSD_Sterilization.docx) · [PACK-14](docs/packs_doc/PACK-14_Wastewater_Treatment.docx) · [PACK-15](docs/packs_doc/PACK-15_UPS_Battery_Room.docx) · [PACK-16](docs/packs_doc/PACK-16_Endoscope_Reprocessing.docx) · [PACK-17](docs/packs_doc/PACK-17_Water_Pump_Station.docx) · [PACK-18](docs/packs_doc/PACK-18_Smoke_Control_Fan_Room.docx) · [PACK-19](docs/packs_doc/PACK-19_BSL2_PCR_Lab.docx) · [PACK-20](docs/packs_doc/PACK-20_Elevator_Machine_Room.docx) · [PACK-21](docs/packs_doc/PACK-21_Gas_Gate_Station.docx) · [PACK-22](docs/packs_doc/PACK-22_Hemodialysis_Center.docx) · [PACK-23](docs/packs_doc/PACK-23_Compressed_Air_Station.docx) · [PACK-24](docs/packs_doc/PACK-24_PV_Inverter_Room.docx) · [PACK-25](docs/packs_doc/PACK-25_Stormwater_Reuse.docx) · [PACK-26](docs/packs_doc/PACK-26_Medical_Waste_Room.docx) · [PACK-27](docs/packs_doc/PACK-27_Gas_Fire_Cylinder_Room.docx) · [PACK-28](docs/packs_doc/PACK-28_EPS_Emergency_Lighting.docx) · [PACK-29](docs/packs_doc/PACK-29_GIS_Switchgear_Room.docx) · [PACK-30](docs/packs_doc/PACK-30_Medical_Linen_Laundry.docx) · [PACK-31](docs/packs_doc/PACK-31_Underground_Garage.docx) · [PACK-32](docs/packs_doc/PACK-32_Fume_Hood_Lab.docx) · [PACK-33](docs/packs_doc/PACK-33_Pool_Treatment_Room.docx) · [PACK-34](docs/packs_doc/PACK-34_Dental_Clinic.docx) · [PACK-35](docs/packs_doc/PACK-35_Cold_Storage.docx) · [PACK-36](docs/packs_doc/PACK-36_Commercial_Kitchen.docx) · [PACK-37](docs/packs_doc/PACK-37_Blood_Transfusion_Dept.docx) · [PACK-38](docs/packs_doc/PACK-38_Fire_Water_Tank_Room.docx) · [PACK-39](docs/packs_doc/PACK-39_Archive_Dense_Shelving.docx) · [PACK-40](docs/packs_doc/PACK-40_Datacenter_Liquid_Cooling.docx) · [PACK-41](docs/packs_doc/PACK-41_Hydrogen_Station.docx) · [PACK-42](docs/packs_doc/PACK-42_Waste_Transfer_Station.docx) · [PACK-43](docs/packs_doc/PACK-43_Water_Treatment_Plant.docx) · [PACK-44](docs/packs_doc/PACK-44_Cold_Chain_Hub.docx) · [PACK-45](docs/packs_doc/PACK-45_Parking_Stack_Library.docx) · [PACK-46](docs/packs_doc/PACK-46_Radiotherapy_Center.docx) · [PACK-47](docs/packs_doc/PACK-47_Electronics_Cleanroom.docx) · [PACK-48](docs/packs_doc/PACK-48_Utility_Tunnel.docx) · [PACK-49](docs/packs_doc/PACK-49_Hyperbaric_Oxygen.docx) · [PACK-50](docs/packs_doc/PACK-50_Fire_Command_Room.docx) · [PACK-51](docs/packs_doc/PACK-51_LPG_Storage_Station.docx) · [PACK-52](docs/packs_doc/PACK-52_Kitchen_Exhaust.docx) · [PACK-53](docs/packs_doc/PACK-53_Landfill_Leachate.docx) · [PACK-54](docs/packs_doc/PACK-54_Air_Separation_Unit.docx) · [PACK-55](docs/packs_doc/PACK-55_Fever_Infectious_Clinic.docx) · [PACK-56](docs/packs_doc/PACK-56_Demin_Water_Plant.docx) · [PACK-57](docs/packs_doc/PACK-57_BESS_Storage_Station.docx) · [PACK-58](docs/packs_doc/PACK-58_Telecom_Room.docx) · [PACK-59](docs/packs_doc/PACK-59_Ice_Rink_Arena.docx) · [PACK-60](docs/packs_doc/PACK-60_Drainage_Pump_Station.docx) · [PACK-61](docs/packs_doc/PACK-61_Rehabilitation_Center.docx) · [PACK-62](docs/packs_doc/PACK-62_Fueling_Station.docx) · [PACK-63](docs/packs_doc/PACK-63_Cooling_Water_Station.docx) · [PACK-64](docs/packs_doc/PACK-64_Ground_Source_HeatPump.docx) · [PACK-65](docs/packs_doc/PACK-65_Ring_Main_Unit.docx) · [PACK-66](docs/packs_doc/PACK-66_Incineration_Flue_Gas.docx) · [PACK-67](docs/packs_doc/PACK-67_Hospital_ICU.docx) · [PACK-68](docs/packs_doc/PACK-68_Metro_Station_EE.docx) · [PACK-69](docs/packs_doc/PACK-69_HVDC_Power_Room.docx) · [PACK-70](docs/packs_doc/PACK-70_Maternity_Center.docx) · [PACK-71](docs/packs_doc/PACK-71_Metro_Depot.docx) · [PACK-72](docs/packs_doc/PACK-72_Datacenter_Cooling_Plant.docx) · [PACK-73](docs/packs_doc/PACK-73_Pharma_GMP_Workshop.docx) · [PACK-74](docs/packs_doc/PACK-74_Hospital_Pathology.docx) · [PACK-75](docs/packs_doc/PACK-75_Pharma_Water_System.docx)

交互式 3D 网页 viewer（75 套全量，含证据徽标）：https://4rlxd9zm.qwenwork.host/
Zenodo：第一辑（PACK-01~24）概念 https://doi.org/10.5281/zenodo.25142555 ｜ 第二辑（PACK-25 起）概念 https://doi.org/10.5281/zenodo.25152879
