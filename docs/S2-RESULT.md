# S2 结果 — IDS 合规测试（IfcTester）

**判定：通过**（overall status=True）

| 规格 | applicable | pass | fail |
|---|---|---|---|
| Walls carry FireRating | 2 | 2 | 0 |
| Slabs contained in storey (IFCRELCONTAINEDINSPATIALSTRUCTURE→IFCBUILDINGSTOREY) | 1 | 1 | 0 |

## S2 抓到的 S1 真 bug（价值证明）
1. **IFC4 关系实体属性顺序**：IfcRelAggregates / IfcRelContainedInSpatialStructure 在 IFC4 中是
   `(GlobalId, OwnerHistory, Name, Description, RelatedObjects, RelatingStructure)` —— 与 IFC2x3 相反。
   S1 初版按 2x3 顺序写，挂层关系全部反向；**S1 往返未查包含关系所以漏检**，IDS 一跑即现形。
   已修复并重新生成 demo.ifc（S1 复跑仍通过）。
2. **ifctester PartOf 大小写陷阱**：`container.is_a().upper() != name` 直接比较 → IDS 实体名必须全大写
   （`IFCBUILDINGSTOREY`），否则恒 fail。
3. **IDS 1.0 正式版 schema**：`ids>info(title…)+specifications>specification(applicability+requirements)`；
   applicability 的 entity name 单值（多类需拆多条 specification）；relation 枚举为全大写 IFC 实体名。

## 判据
预注册（立项说明书 §3）：IfcTester 0 error → 通过。实测 0 fail → **通过**。
