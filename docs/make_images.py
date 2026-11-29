"""生成 README 和 GitHub 社交卡片用的示意图。

全部是虚构数据（示例甲 / 示例乙），不含任何真实素材。
改了 README 里的目录结构后，重新跑一次就能更新图片：

    python -X utf8 -B docs/make_images.py

需要 Pillow 和两款字体。Windows 上默认用宋体（画树线）+ 微软雅黑（画文字）；
换系统时用 --font / --font-bold 指定两个 TTF 文件。
"""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = '#eef1f5'
CARD = '#ffffff'
BORDER = '#d8dee4'
INK = '#1f2328'
MUTED = '#6e7781'
FOLDER = '#0b5cad'
DARK = '#0d1117'
DARK_INK = '#e6edf3'
DARK_MUTED = '#8b949e'
ACCENT = '#58a6ff'

BEFORE = [
    ('', 'D:\\Concerts\\2026-10 上海两场\\', MUTED),
    ('├─ ', 'VID_20261018_192312.MP4', INK),
    ('├─ ', 'VID_20261018_195845.MP4', INK),
    ('├─ ', 'VID_20261019_200133.MP4', INK),
    ('├─ ', '剪好的成片.mp4', INK),
    ('└─ ', 'IMG_2231.HEIC', INK),
]

AFTER = [
    ('', 'D:\\Concerts\\2026-10 上海两场\\', MUTED),
    ('├─ ', '示例甲\\', FOLDER),
    ('│  └─ ', '2026-10-18_上海_示例体育馆_晚场\\', FOLDER),
    ('│     ├─ ', '20261018_192312_示例甲_示例曲.mp4', INK),
    ('│     ├─ ', '20261018_195845_示例甲_Talk_成员游戏互动.mp4', INK),
    ('│     └─ ', '已编辑\\', FOLDER),
    ('│        └─ ', '剪好的成片.mp4', INK),
    ('└─ ', '示例乙\\', FOLDER),
    ('   └─ ', '2026-10-19_上海_示例体育馆\\', FOLDER),
    ('      └─ ', '20261019_200133_示例乙_示例曲.mp4', INK),
]


def load(path, size):
    return ImageFont.truetype(str(path), size)


def draw_tree(draw, left, top, lines, mono, label, line_height):
    """树线用等宽字体，名字用中文字体，两者分开画才能对齐。"""
    y = top
    for prefix, name, color in lines:
        if prefix:
            draw.text((left, y), prefix, font=mono, fill=MUTED)
        offset = draw.textlength(prefix, font=mono) if prefix else 0
        draw.text((left + offset, y - 1), name, font=label, fill=color)
        y += line_height


def card(draw, box, title, lines, mono, label, title_font, line_height):
    left, top, right, bottom = box
    draw.rounded_rectangle(box, radius=14, fill=CARD, outline=BORDER, width=1)
    draw.rounded_rectangle((left, top, right, top + 40), radius=14, fill='#f6f8fa')
    draw.rectangle((left, top + 20, right, top + 40), fill='#f6f8fa')
    for index, color in enumerate(('#ff5f57', '#febc2e', '#28c840')):
        cx = left + 20 + index * 18
        draw.ellipse((cx - 5, top + 15, cx + 5, top + 25), fill=color)
    draw.text((left + 86, top + 11), title, font=title_font, fill=MUTED)
    draw_tree(draw, left + 22, top + 60, lines, mono, label, line_height)


def make_before_after(font_path, bold_path, out):
    width, height = 1360, 480
    image = Image.new('RGB', (width, height), BG)
    draw = ImageDraw.Draw(image)
    mono = load(font_path, 16)
    label = load(bold_path, 16)
    title_font = load(bold_path, 15)

    margin, gap = 26, 58
    card_width = (width - margin * 2 - gap) // 2
    card(draw, (margin, 26, margin + card_width, height - 26),
         '整理前 · 6 个文件混在一起，看不出哪场哪首',
         BEFORE, mono, label, title_font, 32)
    right = margin + card_width + gap
    card(draw, (right, 26, right + card_width, height - 26),
         '整理后 · 按场次分好，名字能看懂',
         AFTER, mono, label, title_font, 32)

    draw.text((margin + card_width + gap // 2 - 11, height // 2 - 20), '→',
              font=load(bold_path, 36), fill=MUTED)
    image.save(out, optimize=True)
    return out


def make_social(font_path, bold_path, out):
    width, height = 1280, 640
    image = Image.new('RGB', (width, height), DARK)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        shade = int(13 + 14 * (y / height))
        draw.line([(0, y), (width, y)], fill=(shade, shade + 4, shade + 10))

    draw.text((80, 120), '演唱会素材整理', font=load(bold_path, 64), fill=DARK_INK)
    draw.text((80, 214), '盘点 → 分场次 → 改名归档 → 可回退', font=load(font_path, 28), fill=DARK_MUTED)

    mono = load(font_path, 22)
    draw.text((80, 330), 'VID_20261018_192312.MP4', font=mono, fill=DARK_MUTED)
    draw.text((80, 370), '↓', font=mono, fill=ACCENT)
    draw.text((80, 404), '20261018_192312_示例甲_示例曲.mp4', font=mono, fill=DARK_INK)
    draw.text((80, 474), '先预览，你点头才动文件；每一步都能回退。', font=load(font_path, 24), fill=DARK_MUTED)

    draw.text((80, 560), 'github.com/Hunhung/concert-media-organizer',
              font=load(font_path, 19), fill=ACCENT)
    image.save(out, optimize=True)
    return out


def main():
    parser = argparse.ArgumentParser(description='生成 README 与社交卡片示意图')
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parent / 'images')
    parser.add_argument('--font', default='C:/Windows/Fonts/simsun.ttc')
    parser.add_argument('--font-bold', default='C:/Windows/Fonts/msyhbd.ttc')
    args = parser.parse_args()

    for path in (args.font, args.font_bold):
        if not Path(path).exists():
            parser.exit(1, f'找不到字体：{path}（用 --font / --font-bold 指定）\n')

    args.out.mkdir(parents=True, exist_ok=True)
    for name, maker in (('before-after.png', make_before_after), ('social-preview.png', make_social)):
        print('已生成', maker(args.font, args.font_bold, args.out / name))


if __name__ == '__main__':
    sys.exit(main())
