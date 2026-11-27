# 演唱会素材整理

整理本地演唱会视频和照片。识别可证实的歌曲、串烧、Talk、游戏和舞台环节，把成片和场馆等其他素材归档。每批先预览，再按授权改名和移动。JSON 台账可把现存文件的名称和路径回退到指定节点。

A local concert media organizer for Codex and other assistants that can read `SKILL.md` and run local tools. File moves and rollback are supported on Windows.

## 安装与更新

在新 Windows 电脑上打开 PowerShell，运行：

```powershell
git clone https://github.com/Hunhung/concert-media-organizer.git "$HOME/.agents/skills/concert-media-organizer"
Set-Location "$HOME/.agents/skills/concert-media-organizer"
python -m pip install -r requirements.txt
```

需要 Git 和 Python 3.10 或更新版本。把 FFmpeg 和 FFprobe 加入系统 `PATH` 后，可读取完整视频属性和对齐音频。Pillow 用于读取照片属性，NumPy 用于音频对齐。仅需基本盘点和路径整理时，可跳过安装这两项可选 Python 依赖，报告会标明缺失的属性。实际改名、移动和回退的脚本目前需要 Windows。

以上安装位置适用于支持用户级本地技能目录的 Codex。已有同名技能时，先确认它的位置，选定一份作为正在使用的版本。若技能未显示，可重新启动 Codex。 [Codex 技能目录说明](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

以后更新已克隆的版本：

```powershell
git -C "$HOME/.agents/skills/concert-media-organizer" pull --ff-only
```

其他支持本地文件和脚本的 AI 助手，可以克隆到任意本地目录，让它先读取该目录下的 [SKILL.md](SKILL.md)，再提供素材目录及执行范围。

## 使用

在 Codex 中输入：

```text
用 $concert-media-organizer 整理“D:\Concerts\示例演出”。
先给我看预览。已有成片保持原名，命中剪映草稿时告诉我。
```

预览会列出原路径、目标路径、分类和依据。确认后可以执行。后续如需回退，提供原台账路径和想恢复的节点编号。看不清具体游戏或 Talk 主题时，使用素材能够证实的简短标签。仍会影响归档的疑点集中复核。

想手动跑脚本可参考 [执行和回退命令](references/operations.md)。 [决定表示例](examples/decisions.json) 使用虚构艺人、日期和文件名，演示混合场次、Talk、成片和归属存疑。

## 换设备继续使用

克隆和安装后即可整理新素材。要接着整理旧场次或回退，还需要单独带上原来的媒体和 `文件节点.json`。台账记录了媒体根目录。盘符或目录变动时，先让助手对账核验，并在工作区保留台账原件和迁移副本。核验通过后再使用迁移副本。

把媒体、剪映草稿、分析副本及场次台账留在仓库之外。这些内容可能含完整本地路径。仓库许可见 [LICENSE](LICENSE)。
