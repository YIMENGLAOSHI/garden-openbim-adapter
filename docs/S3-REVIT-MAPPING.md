# S3 — Revit API 映射规范（生成器已交付；Revit 侧执行待教育许可）

## 映射表（IR → Revit API，C#）
| IR | Revit API |
|---|---|
| storey | `Document.Create.NewLevel(elevation)` |
| IfcWall(box) | `Wall.Create(document, CurveLine, level, height, wallType, flip=false)` |
| IfcSlab(extrusion) | `Floor.Create(document, CurveLoop, floorType, level, slopeArrow, thickness, shapeProfile)` |
| IfcColumn | `NewFamilyInstance(columnLocation, columnType, level, StructuralType.Column)` |
| pset | 参数写入：`LookupParameter(name).Set(...)`（FireRating→"Fire Rating" 共享参数） |
| placement | XYZ(x, y, z)（IR 单位米 → Revit 内部英尺换算 `UnitUtils.ConvertToInternalUnits`） |

## 交付
- `tools/ir_to_revit_csharp.py`：IR→C# 命令序列生成器（确定性文本，自测断言：层级/墙数/换算）
- 生成物示例：`results/demo_revit.cs`（demo_3storey → ExternalCommand 骨架）

## 诚实边界（S3 执行状态）
- 生成器与规范=本仓交付、CI 可复算；
- **Revit 端执行=待装教育版**（$3,005/年商业版不可用；教育版免费但需学校邮箱验证+Windows+数 GB 安装）。
  执行判据已预注册：Revit 建模→导出 IFC→回 IR，容差同 S1（体积≤1%/bbox≤0.5%/pset 全等）。
- 台账 S3-MAP 判"通过"仅指生成器自测；Revit 侧闭环将单列批次。
