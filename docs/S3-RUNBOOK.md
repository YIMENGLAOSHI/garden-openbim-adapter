# S3 真机运行手册（Revit 教育版 → 三端一致性）

## A. 安装（你来，约 30–60 分钟，大头是下载）
1. 用**学校邮箱**注册 Autodesk 教育账户：https://www.autodesk.com/education/edu-software/overview → 选 Revit
   （验证走 SheerID，康达学院在读证明/邮箱即可；免费 1 年可续，仅限学习用途）
2. 下载 Revit（约 10GB，**装到 D 盘**，D 盘剩 115GB；C 盘紧张）
3. 首次启动登录教育账户。机器已核：Win11 ✓ 31.5GB RAM ✓（GPU 为虚拟适配器，建模/导出不受影响）

## B. 真机导入（两条路任选，推荐 B1 零编译）
**B1 Dynamo Player（Revit 自带）**
1. 打开 Revit → 新建项目（任意建筑样板）
2. 把 `ir/examples/demo_3storey.json` 和 `tools/dynamo_import.py` 放同一目录
3. Manage → Dynamo 打开脚本运行（或 Dynamo Player 直接跑）
4. 看到 `created: N` 输出即成

**B2 ExternalCommand DLL（已具 .NET 8 SDK）**
- `tools/ir_to_revit_csharp.py` 生成 `demo_revit.cs` → 建 net8.0 classlib 引用 RevitAPI.dll → 打包 .addin 运行

## C. 导出 IFC + 一致性判定（我这边跑）
1. Revit 内 Application → Export → IFC（默认 Coordination View）→ 存 `revit_export.ifc`
2. 把文件给我（放 `D:\Synthesis\` 任意位置告诉我路径）
3. 我运行：`python tools/revit_roundtrip.py demo_3storey.json results/demo.ifc revit_export.ifc`
   - 双端全过 → **S3 通过**（三端一致：IR/直写IFC/Revit往返IFC）
   - 仅 Revit 端 fail → 定位 Revit 导出失真项，如实记录（这正是混合架构的交叉验证价值）
4. 结果入 ledger + 链接图；负结果登记 H9

## D. 预注册判据（不变）
体积≤1% / bbox≤0.5% / 构件类精确 / pset 精确 / **containment 必须在位**（S2 教训已纳入）
