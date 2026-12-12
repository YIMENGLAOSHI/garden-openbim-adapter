# S1 结果 — IR→IFC 往返一致审计（demo_3storey）

**判定：通过**（4/4 构件：体积相对误差 0.0、bbox 0.0、类映射 100%、pset 全等、fails=[]）

## 关键工程记录（踩坑留痕，供复用）
1. **IfcOpenShell 0.9.0 (py3.14) 的 Python wrapper API 对关系实体不可靠**：
   `create_entity("IfcRelContainedInSpatialStructure", GlobalId=...)` 抛
   "Attribute index out of bounds"；api.run 的 spatial/aggregate 亦需预初始化反属性。
   → **改用纯 STEP 文本生成器 + C++ 核心 from_string 解析**（确定性、可审计、无 wrapper 依赖）。
2. **STEP select 值语法**（实测）：
   - `IFCPROPERTYSINGLEVALUE('X',$,IFCLABEL('EI60'),$)` ✅ 读回 entity_instance
   - `("IFCLABEL"('EI60'))` ❌ 整行被解析器静默丢弃（文件截断！）
   - `('IFCLABEL'('EI60'))` ⚠️ 解析但值丢失（读回 tuple）
   - 裸 `'EI60'` ⚠️ 读回 str，类型信息丢失
3. **整数陷阱**：STEP 发射器里 int=实体引用、实数须 float 序列化——坐标 0 写成 `0` 会引用 #0。
4. 环境：`D:\sylva_tools\python_libs` 的坏 numpy（cp311）会劫持 import，运行需剥离 PYTHONPATH。

## 产物
- `tools/ir_to_ifc.py`（STEP 生成器，自校验：写前 from_string 解析+计数）
- `tools/roundtrip.py`（解析回读→分析式体积/bbox/pset diff→五态判定）
- `results/demo.ifc`（4 构件 IFC4）+ `results/roundtrip_demo.json`
