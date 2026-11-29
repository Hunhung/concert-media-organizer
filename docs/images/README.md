# 示意图

这里的图片**全部是生成的**，用的是虚构数据（示例甲 / 示例乙），不含任何真实素材、真实路径或真实文件名。

| 文件 | 用在哪 | 怎么来的 |
| --- | --- | --- |
| `before-after.png` | README 开头 | `python -X utf8 -B docs/make_images.py` |
| `social-preview.png` | GitHub 仓库 Settings → Social preview | 同上 |

改完 README 里的目录结构，重跑一次生成脚本就会同步更新。

生成脚本是 [`docs/make_images.py`](../make_images.py)。默认取 Windows 自带的宋体和微软雅黑；
换系统时用 `--font` / `--font-bold` 指定两个 TTF 文件。

`social-preview.png` 需要手动上传：仓库页 **Settings → Social preview → Upload an image**。
GitHub 没有提供接口，所以只能手动一次。
