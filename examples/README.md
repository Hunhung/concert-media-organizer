# 示例

两样东西：

- `decisions.json` —— 决定表的写法示例。虚构的艺人、日期、文件名，演示混合场次、Talk、成片和归属存疑。
- `make_demo.py` —— 现场造一套虚构素材，把整个流程跑通。不需要真实素材。

## 五分钟跑一遍

```powershell
# 1. 造素材（会用到 ffmpeg）
python -X utf8 -B examples/make_demo.py "$env:TEMP\cmo-demo"

# 2. 盘点
python -X utf8 -B scripts/scan_assets.py "$env:TEMP\cmo-demo" "$env:TEMP\cmo-demo-scan"

# 3. 按示例决定表生成预览
python -X utf8 -B scripts/make_plan.py "$env:TEMP\cmo-demo-scan/inventory.json" examples/decisions.json "$env:TEMP\cmo-demo-preview"
```

打开 `$env:TEMP\cmo-demo-preview\整理预览.md`，会看到每个文件的原路径、目标路径、分类和依据。

生成的文件名和 `decisions.json` 是对上的，所以第 3 步不用改任何东西。

## 生成的素材长什么样

四段 1 秒的彩条视频，文件名是虚构的拍摄时间：

```text
20261018_192312.MP4   单曲
20261018_201211.mp4   Talk
剪好的成片.mp4         已编辑
CAM104.MP4            场次归属不明
```

这些是假数据，可以直接删掉，不会影响任何真实素材。
