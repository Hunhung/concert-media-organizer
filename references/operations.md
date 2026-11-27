# 执行和回滚

在 Windows 从本目录运行。需要 Python 3.10+。FFprobe 为视频元数据，Pillow 为图片元数据，FFmpeg 和 NumPy 为可选本地音频核对工具。工具缺失时继续只读盘点并记录缺口。媒体目录与工作区分开。复跑换用新的扫描和预览子目录。

## 盘点、生成计划、预检

```powershell
python -X utf8 -B scripts/scan_assets.py $media $scan
python -X utf8 -B scripts/read_windows_dates.py "$scan/inventory.json"
python -X utf8 -B scripts/make_plan.py "$scan/inventory.json" "$work/decisions.json" $preview
python -X utf8 -B scripts/file_nodes.py preview "$work/文件节点.json" "$preview/plan.json"
```

- 将 `$media`、`$scan`、`$work`、`$preview` 换成实际路径。`$scan` 和 `$preview` 应为新的输出目录。`$work` 所在的台账文件夹须已存在。
- 默认扫描第一层。全目录与复跑用 `--recursive`，自定义草稿位置可重复提供 `--drafts`。续整扫描同时加 `--record "$work/文件节点.json"`，沿用已登记的草稿根。Windows 媒体日期命令向终端输出 UTC 时间或缺失值，可以将输出保存到工作区，换算为实际场地时间再使用。
- 初次使用 `make_plan` 创建预览。后续沿用原台账，在命令末尾加 `--record "$work/文件节点.json"`。`decisions.json` 用当前相对路径，工具保留原始文件标识、扩展名和初始文件名。扫描范围需涵盖节点内全部现存素材。
- 展示 `整理预览.md` 中的每个去向及依据。执行前再运行 `preview`，其输出与旁边的 `plan.json.preview.json` 绑定台账状态和本次路径列表。执行授权覆盖该批后，才运行 `apply`。

```powershell
python -X utf8 -B scripts/file_nodes.py apply "$work/文件节点.json" "$preview/plan.json"
python -X utf8 -B scripts/file_nodes.py verify "$work/文件节点.json"
```

同一媒体目录用同一个台账，暂停其他批量文件任务。工具检查计划、现有身份、草稿及目标占用。计划或台账变化须重新预览。碰到阻塞时保留文件位置，核对失败原因，禁止强制覆盖。已无路径变化时 `apply` 输出零变更，可不产生台账。执行结果按已提交节点统计。用相同范围重盘点对比路径集合与计数，包含盘点时已跳过的现存文件及单独登记的用户手动变化。`verify` 核对登记过的文件，原位非媒体也需要对账。身份包含大小、修改时间和内容采样指纹，整文件查重由盘点工具单独做。

## 手动调整、中断和回退

- 用户已自行改名、移动、删除或添加文件时先查只读身份和实际位置，对用户列出拟登记事项后写观察 JSON。如 `{"label":"用户复核","observed":{"初始相对路径.mp4":"实际相对路径.mp4","已外部移除.mp4":null},"added":{"新片.mp4":"新片.mp4"}}`。执行 `file_nodes.py observe <节点JSON> <观察JSON>` 仅更新记录。`added` 可省略。原始键与新文件同名时使用独立路径键，例如 `新增/新片.mp4`，值仍填实际路径。用户已移除的文件才能填 `null`，路径找不到时先排查实际位置并报告。
- 有 `pending` 时先读原预览、核对每个待处理条目的当前实际路径及草稿，向用户汇报状态。在原授权及预览内运行 `file_nodes.py resume <节点JSON>`。若源和目标同时存在、同时缺失、草稿授权已变化或实际身份不符，暂停并报告对应项。使用同一台账，禁止手改节点来绕过检查。
- 回退前确认节点编号和标签。编号 0 是最初盘点。预览记录将列出现存可移动项、外部缺失项、目标节点之后新增而保留的项。目标被占用时暂停。清除冲突属于用户明确授权的独立操作。草稿已有命中时，逐条告知并获取本次回退授权。将 `{"原始键":{"from":"当前路径","to":"回退目标","exact":["预检报告中的完整草稿项目路径"],"possible":[]}}` 保存到工作区，再在预览和执行命令后均加 `--draft-approvals <授权JSON>`。已授权的同名项目须按各自路径列明。
- 文件节点只恢复文件名称和位置。外部删除、已损坏或已被替换的媒体内容要从用户原始副本恢复。回退后向台账追加新节点，历史记录保留。

```powershell
python -X utf8 -B scripts/file_nodes.py preview-rollback "$work/文件节点.json" 0
python -X utf8 -B scripts/file_nodes.py rollback "$work/文件节点.json" 0
```

## 空目录清理与交付

用户已授权时，从计划中找出因本批移出而可能为空的分类子目录。预览每个完整路径，由深到浅检查已解析路径在指定媒体范围内、无链接且 `Get-ChildItem -LiteralPath ... -Force` 无条目。用 PowerShell 检查路径后调用 `[System.IO.Directory]::Delete(绝对路径, $false)`。非递归模式在目录有新文件时拒绝删除。报告清理结果，保留根目录和含任何条目的文件夹。

最终摘要列出盘点范围、媒体数、移动和改名数、原位和外部变化数、失败或跳过项、草稿覆盖范围、存疑分组、节点编号和预览文件位置。对每类存疑附能作决定的路径与证据。用户确认且另有副本时可按单独授权清理临时媒体备份，JSON 继续保留。
