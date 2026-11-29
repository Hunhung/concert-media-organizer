"""生成一套虚构的演唱会素材，用来把 README 的流程完整跑一遍。

不需要任何真实素材：用 ffmpeg 现场造几段 1 秒的彩条视频。
生成的目录是虚构的，可以随便删。

用法：
    python -X utf8 -B examples/make_demo.py 输出目录
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

# 文件名和 examples/decisions.json 里写的完全一致，所以生成完就能直接走完整流程
CLIPS = [
    ('20261018_192312.MP4', '0x3355AA', 440),
    ('20261018_201211.mp4', '0xAA5533', 523),
    ('剪好的成片.mp4', '0x338855', 659),
    ('CAM104.MP4', '0x555555', 349),
]


def main():
    parser = argparse.ArgumentParser(description='生成一套虚构的演唱会素材')
    parser.add_argument('output', type=Path, help='输出目录，不存在会自动创建')
    parser.add_argument('--ffmpeg', default='ffmpeg', help='ffmpeg 可执行文件，默认取 PATH 里的')
    args = parser.parse_args()

    ffmpeg = args.ffmpeg if Path(args.ffmpeg).exists() else shutil.which(args.ffmpeg)
    if not ffmpeg:
        parser.exit(1, '找不到 ffmpeg。装好并加入 PATH，或用 --ffmpeg 指定路径。\n')

    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        parser.exit(1, f'输出目录不是空的，换一个：{output}\n')
    output.mkdir(parents=True, exist_ok=True)

    for name, color, frequency in CLIPS:
        target = output / name
        command = [ffmpeg, '-y', '-loglevel', 'error',
                   '-f', 'lavfi', '-i', f'color=c={color}:s=320x240:d=1',
                   '-f', 'lavfi', '-i', f'sine=frequency={frequency}:duration=1',
                   '-shortest', '-pix_fmt', 'yuv420p', str(target)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            parser.exit(1, f'生成 {name} 失败：{result.stderr.strip()}\n')
        print(f'已生成 {name}')

    print()
    print('下一步（把 <演示目录> 换成你实际用的目录）：')
    print(f'  python -X utf8 -B scripts/scan_assets.py "{output}" "<演示目录>-scan"')
    print(f'  python -X utf8 -B scripts/make_plan.py "<演示目录>-scan/inventory.json" '
          f'examples/decisions.json "<演示目录>-preview"')
    print('然后打开 <演示目录>-preview/整理预览.md 看结果。')


if __name__ == '__main__':
    sys.exit(main())
