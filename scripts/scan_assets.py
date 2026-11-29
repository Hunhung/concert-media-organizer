import argparse
import hashlib
import json
import os
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote

from file_nodes import identity, load, use_tolerant_console

VIDEO = {'.mp4', '.mov', '.m4v', '.mkv', '.avi', '.mts', '.m2ts', '.webm'}
IMAGE = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.heic', '.heif', '.dng', '.cr2', '.cr3', '.arw', '.nef'}


def draft_references(root, draft_root, names):
    references = defaultdict(set)
    possible = defaultdict(set)
    unreadable = []
    inspected = 0
    prefix = root.as_posix().casefold().rstrip('/') + '/'
    for file in sorted(draft_root.rglob('*')):
        if not file.is_file() or (file.suffix.lower() != '.json' or not (
            file.name in {'draft_content.json', 'draft_meta_info.json', 'draft_info.json', 'draft_agency_config.json'}
            or 'draft' in file.stem.lower()
        )):
            continue
        try:
            data = json.loads(file.read_text(encoding='utf-8-sig'))
        except (UnicodeError, ValueError, OSError):
            unreadable.append(str(file.relative_to(draft_root)))
            continue
        inspected += 1
        draft = file.relative_to(draft_root).parts[0]
        stack = [data]
        while stack:
            value = stack.pop()
            if isinstance(value, dict):
                stack.extend(value.values())
            elif isinstance(value, list):
                stack.extend(value)
            elif isinstance(value, str):
                normalized = unquote(value).replace('\\', '/').removeprefix('file:///').casefold()
                normalized = '/'.join(part for part in normalized.split('/') if part != '.')
                name = normalized.rsplit('/', 1)[-1]
                if name in names:
                    for candidate in names[name]:
                        if normalized == prefix + candidate.casefold():
                            references[candidate].add(draft)
                        elif '/' in normalized or normalized == name:
                            possible[candidate].add(draft)
    return {'inspected': inspected, 'unreadable': unreadable,
            'exact': {name: sorted(drafts) for name, drafts in references.items()},
            'possible': {name: sorted(drafts) for name, drafts in possible.items()}}


def inspect_drafts(root, names, *extra_roots):
    locations = {Path(path).resolve() for path in extra_roots if path}
    if os.environ.get('LOCALAPPDATA'):
        locations.add((Path(os.environ['LOCALAPPDATA']) / 'JianyingPro/User Data/Projects/com.lveditor.draft').resolve())
    scope = {}
    inspected = 0
    matches = {category: defaultdict(set) for category in ('exact', 'possible')}
    unreadable = []
    for location in sorted(locations):
        try:
            if not location.is_dir():
                scope[str(location)] = None
                continue
            result = draft_references(root, location, names)
        except OSError as error:
            scope[str(location)] = None
            unreadable.append(f'{location} — {error}')
            continue
        inspected += result['inspected']
        scope[str(location)] = sorted(result['unreadable'])
        unreadable.extend(str(location / file) for file in result['unreadable'])
        for category in matches:
            for name, projects in result[category].items():
                matches[category][name].update(str(location / project) for project in projects)
    return {'inspected': inspected, 'scope': scope, 'unreadable': unreadable,
            **{category: {name: sorted(projects) for name, projects in entries.items()}
               for category, entries in matches.items()}}


def ffprobe_video(file, ffprobe):
    result = subprocess.run([ffprobe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(file)],
                            check=True, capture_output=True, timeout=30)
    data = json.loads(result.stdout)
    streams = data.get('streams', [])
    video = next(stream for stream in streams if stream['codec_type'] == 'video')
    format_data = data['format']
    tags = format_data.get('tags', {})
    duration = format_data.get('duration')
    video_tags = video.get('tags', {})
    return {'duration': float(duration) if duration not in {None, 'N/A'} else None,
            'size': file.stat().st_size, 'width': video['width'], 'height': video['height'],
            'codec': video['codec_name'], 'fps': video.get('avg_frame_rate'),
            'audio': any(stream['codec_type'] == 'audio' for stream in streams),
            'creation': tags.get('creation_time'), 'stream_creation': video_tags.get('creation_time'),
            'rotation': next((side['rotation'] for side in video.get('side_data_list', []) if 'rotation' in side),
                             video_tags.get('rotate')),
            'tag_keys': list(tags), 'handler': video_tags.get('handler_name'),
            'encoder': tags.get('encoder') or video_tags.get('encoder')}


def metadata(file, kind, ffprobe):
    try:
        if kind == 'video':
            return ffprobe_video(file, ffprobe)
        from PIL import Image
        with Image.open(file) as image:
            exif = image.getexif()
            return {'width': image.width, 'height': image.height, 'camera': exif.get(272),
                    'software': exif.get(305), 'capture': exif.get_ifd(34665).get(36867)}
    except (ImportError, OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as error:
        return {'metadata_error': f'{type(error).__name__}: {error}'}


def scan(args):
    root = args.source.resolve(strict=True)
    if args.output.resolve().is_relative_to(root):
        raise ValueError('扫描结果应保存在媒体目录外')
    args.output.mkdir(parents=True, exist_ok=True)
    paths = sorted(root.rglob('*') if args.recursive else root.iterdir(), key=lambda path: (str(path).casefold(), str(path)))
    skipped = []
    files = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if path.resolve() != path:
            skipped.append({'path': relative, 'reason': '链接或重定向'})
        elif path.is_file():
            if path.suffix.lower() in VIDEO | IMAGE:
                files.append(path)
            else:
                skipped.append({'path': relative, 'reason': '非受支持的视频或图片'})
        elif path.is_dir() and not args.recursive:
            skipped.append({'path': relative, 'reason': '子目录未纳入此次盘点'})
    names = defaultdict(list)
    for path in files:
        names[path.name.casefold()].append(path.relative_to(root).as_posix())
    previous = load(args.record) if args.record else {}
    if previous and Path(previous['root']).resolve() != root:
        raise ValueError('节点与扫描目录不同')
    custom = [*args.drafts, *previous.get('draft_roots', []), previous.get('draft_root')]
    locations = sorted({str(Path(path).resolve()) for path in custom if path})
    drafts = inspect_drafts(root, names, *locations)
    drafts['roots'] = locations
    drafts['status'] = ('已检查本机可访问的草稿范围' if any(value is not None for value in drafts['scope'].values())
                        else '未定位到可访问的本机草稿目录')

    def entry(file):
        kind = 'video' if file.suffix.lower() in VIDEO else 'image'
        key = identity(file)
        result = metadata(file, kind, args.ffprobe)
        stat = file.stat()
        if (stat.st_size, stat.st_mtime_ns) != (key['size'], key['mtime_ns']):
            raise RuntimeError(f'扫描期间素材变动，请重新扫描：{file}')
        return {'path': file.relative_to(root).as_posix(), 'type': kind, 'identity': key, **result}

    def try_entry(file):
        try:
            return entry(file), None
        except (OSError, RuntimeError) as error:
            return None, {'path': file.relative_to(root).as_posix(), 'reason': str(error)}

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(try_entry, files))
    rows = [row for row, _ in results if row is not None]
    skipped.extend(failure for _, failure in results if failure is not None)
    candidates = defaultdict(list)
    for row in rows:
        key = row['identity']
        candidates[key['size'], key['sample_sha256']].append(row)
    duplicates = []
    for group in candidates.values():
        if len(group) == 1:
            continue
        hashes = defaultdict(list)
        for row in group:
            file = root / row['path']
            try:
                digest = hashlib.sha256()
                with file.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(block)
                if identity(file) != row['identity']:
                    raise RuntimeError('查重期间文件变化')
                hashes[digest.hexdigest()].append(row['path'])
            except (OSError, RuntimeError) as error:
                skipped.append({'path': row['path'], 'reason': f'查重无法完成，保留原位：{error}'})
        duplicates.extend(paths for paths in hashes.values() if len(paths) > 1)
    inventory = {'root': str(root), 'assets': rows, 'drafts': drafts, 'skipped': skipped,
                 'duplicates': duplicates, 'recursive': args.recursive}
    result = args.output / 'inventory.json'
    with result.open('x', encoding='utf-8') as stream:
        json.dump(inventory, stream, ensure_ascii=False, indent=2)
    videos = sum(row['type'] == 'video' for row in rows)
    print(f'{videos} 个视频、{len(rows) - videos} 张图片。{drafts["status"]}。清单：{result}')


if __name__ == '__main__':
    use_tolerant_console()
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--drafts', type=Path, action='append', default=[])
    parser.add_argument('--record', type=Path, help='沿用台账登记的草稿根')
    parser.add_argument('--ffprobe', default='ffprobe')
    parser.add_argument('--recursive', action='store_true')
    scan(parser.parse_args())
