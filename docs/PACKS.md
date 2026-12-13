# PACKS — 市场稀缺工程模块包（可审计 IFC）

**定位**：开源生态（buildingSMART 样例 / Bonsai / Speckle）沉淀集中在**房建/基础设施**；
**新型电力系统与机电工艺模块**（储能预制舱、消防泵房、变电所）几乎无开源、可复现、
带依据标注的 IFC 模型。GB/T 51048-2025（2026-04 实施）与 DL/T 3077-2026（2026-12-26 实施）
刚落地，市场上模型库基本空白。本包用花园纪律补齐：**每个参数自带证据状态**。

## 三套模块
| 包 | 内容 | 依据标准 | 元素数 | 往返 | IDS |
|---|---|---|---|---|---|
| PACK-01 `ess_20ft` | 20ft 锂电储能预制舱单元（舱体/4电池簇/PCS/空调/消防/道路≥4m） | GB/T 51048-2025, DL/T 3077-2026, ISO 668 | 15 | 通过 | 通过 |
| PACK-02 `fire_pump_room` | 消防水泵房（2用1备/控制柜/排水坑/2m设备门洞） | GB 50974-2014 | 12 | 通过 | 通过 |
| PACK-03 `distribution_room` | 10/0.4kV 变电所（2×干变/10kV 柜列/低压柜列/电缆沟） | GB 50053-2013 | 18 | 通过 | 通过 |

## 证据分级（Pset_Source，全构件强制）
- `sourced` — 标准条文可引用（如 ISO 668 舱体外形、GB/T 51048 5.2.6 道路≥4m）
- `typical-needs-verification` — 行业典型值，条号已标待核
- `design-input` — 尺寸/布置为设计输入，非标准断言
- `needs-verification` — 条号存疑处**如实标 `?`**，不冒充精确

IDS `ids/packs.ids` 强制：墙有 FireRating、设备有 Evidence、板/设备必须挂层。

## 验证链（可复现）
`ir/packs/*.json` →（tools/ir_to_ifc.py 纯文本生成，\X2\ CJK 转义）→ `results/packs/*.ifc`
→（tools/roundtrip.py：体积≤1%/bbox≤0.5%/类/挂层/pset 逐字）→（ifctester Json 报告，全 applicable pass）

## 修复记录（本批发现）
IfcOpenShell STEP 解析器对**裸非 ASCII 字符静默丢弃**（即使 '2;4' 头）——
pset 中文值写出后回读变空。修复：写前 \X2\ UTF-16BE 转义 + 落盘用自产文本而非重序列化。
4/4 探针验证通过；三包 + 两旧 demo 全回归绿。

许可：CC BY 4.0。设计参数不构成工程意见；施工以设计文件为准。
## 第二批（v1.1 追加）
| 包 | 内容 | 依据标准 | 元素数 | 往返 | IDS |
|---|---|---|---|---|---|
| PACK-04 `dc_micro` | 数据中心微模块（2列42U机柜/冷通道封闭/列间空调/2N UPS/活动地板） | GB 50174-2017(A级), IEC 60297-2 | 16 | 通过 | 通过 |
| PACK-05 `ev_station` | 公共充电站（4枪直流混布/钢顶棚/防撞柱/箱变/值班棚） | GB 50966-2014, GB/T 18487.1 | 20 | 通过 | 通过 |
| PACK-06 `clean_or` | I级洁净手术室（H14层流天花/吊塔/辅房/净化机组/压差面板） | GB 50333-2013 | 13 | 通过 | 通过 |

批次2过程记录：ev_station 首跑 IDS 判"未通过"——敞开站场无墙使 FireRating spec applicable=0；
处置为**补真实存在的值班棚**（非改判据），复跑 4/4 全 applicable 通过。

可视化说明文档（第二批）：docs/packs_doc/PACK-04~06；渲染图 docs/img/*_iso/plan/elev.png。

## 第三批（v1.2 追加）
| 包 | 内容 | 依据标准 | 元素数 | 往返 | IDS |
|---|---|---|---|---|---|
| PACK-07 `heat_exchange` | 间接连接换热站（板换2用1备/循环泵2用1备/定压补水/软水箱/除污器/PLC柜/检修吊杆） | GB 55010-2021, CJJ 34 | 17 | 通过 | 通过 |
| PACK-08 `med_gas_station` | 医用气体站（PSA制氧1用1备/缓冲罐/钢瓶汇流排/真空泵/无油空压机/区域阀门箱+报警/氧气间排风） | GB 50751-2012, GB 50016, TSG 21 | 15 | 通过 | 通过 |
| PACK-09 `diesel_gen_room` | 柴油发电机房（2×800kW常用+备/日用油箱+围堰/储油间/散热器/进风百叶/桥架/吊杆/CO探测） | GB 50052-2009, GB 50016-2014(2018), GB 50116 | 17 | 通过 | 通过 |

批次3选题理由：换热站/医用气体站/柴发机房均为**机电工艺单体、单价高、专业打架多、
公开可审计参考模型接近空白**；其中医用气体站贴合编制人医学背景。全部沿用同一验证链与
IDS 判据（墙 FireRating / 设备 Evidence / 挂层强制），4/4 reqs applicable 全 pass。

可视化说明文档（第三批）：docs/packs_doc/PACK-07~09；渲染图 docs/img/heat_exchange|med_gas_station|diesel_gen_room_{iso,plan,elev}.png。
