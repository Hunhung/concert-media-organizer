"""Build the exact paths and explanations for a concert-media preview."""

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from file_nodes import load, require, safe_path, snapshot, use_tolerant_console, validate_destination


DOUBTS = {'曲目过短': '过短难辨', '曲目或环节': '曲目或环节', '串烧分界': '串烧分界',
          '成片或原素材': '已编辑或原素材', '时间戳或机位': '时间戳或机位', '来源或画面': '来源或画面',
          '场次归属待确认': '场次归属待确认', '文件无法读取': '文件无法读取'}
LABELS = {'song': '单曲/串烧', 'talk': 'Talk', 'stage': '舞台或互动', 'edited': '已编辑',
          'other': '其他', 'doubt': '存疑', 'keep': '保留原位'}
TIMESTAMP = re.compile(r'(?<!\d)\d{8}_\d{6}(?!\d)')


def component(value):
    require(isinstance(value, str) and value.strip(), '缺少名称字段')
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', value).strip().rstrip('.').rstrip()
    require(bool(cleaned), f'清除非法字符后名称为空：{value!r}')
    if re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?', cleaned, re.I):
        cleaned = '_' + cleaned
    return cleaned


def valid_date(value, pattern):
    try:
        return datetime.strptime(value, pattern).strftime(pattern) == value
    except (TypeError, ValueError):
        return False


def profiles_for(requested):
    events = requested.get('events')
    if events is None:
        return {'': (component(requested.get('artist') or '未知艺人'), '', None)}
    require(events and isinstance(events, dict), '多场次需要明确场次表')
    profiles = {}
    for key, event in events.items():
        require(key and event.get('evidence') and event.get('artist') and
                valid_date(event.get('date'), '%Y-%m-%d'), f'场次 {key} 需要艺人、日期和核对依据')
        artist = component(event['artist'])
        location = [component(event.get(field) or default) for field, default in
                    [('city', '未知城市'), ('venue', '未知场馆'), ('session', '场次未标')]]
        profiles[key] = (artist, f'{artist}/{event["date"]}_{"_".join(location)}', event['date'])
    require(len({folder.casefold() for _, folder, _ in profiles.values()}) == len(profiles),
            '两个场次得到相同目录，请核对场次或提供可区分的场次名')
    return profiles


def destination(original, current, decision, artist, folder):
    item = Path(original)
    kind = decision['kind']
    if kind == 'keep':
        return current
    if kind in {'edited', 'other'}:
        return '/'.join(part for part in (folder, LABELS[kind], item.name) if part)

    prefix = decision.get('timestamp')
    if prefix is not None:
        require(valid_date(prefix, '%Y%m%d_%H%M%S') and decision.get('timestamp_evidence'),
                f'需要有效时间戳与来源：{current}')
    else:
        prefix = next((stamp for stamp in TIMESTAMP.findall(item.stem) if valid_date(stamp, '%Y%m%d_%H%M%S')), None)
    if prefix is None:
        if kind != 'doubt':
            return destination(original, current, {**decision, 'kind': 'doubt', 'reason': '时间戳或机位'}, artist, folder)
        prefix = item.stem.split(f'_{artist}_存疑_', 1)[0]
    if kind == 'doubt':
        reason = decision['reason']
        require(reason in DOUBTS, f'未知存疑类型：{reason}')
        tail = f'ai判断存疑/{DOUBTS[reason]}/{prefix}_{artist}_存疑_{reason}{item.suffix}'
    else:
        title = component(decision['title'])
        kind_prefix = {'talk': 'Talk_', 'stage': '舞台_'}.get(kind, '')
        if kind_prefix and not title.startswith(kind_prefix):
            title = kind_prefix + title
        tag = '_' + component(decision['camera']) if decision.get('camera') else ''
        suffix = '_' + component(decision['suffix']) if decision.get('suffix') else ''
        tail = f'{prefix}_{artist}_{title}{tag}{suffix}{item.suffix}'
    return '/'.join(part for part in (folder, tail) if part)


def path_key(value):
    return value.casefold(), value


def inventory_positions(inventory, record):
    if record is None:
        return {row['path']: row['path'] for row in inventory['assets']}, {
            row['path']: row['identity'] for row in inventory['assets']}
    state = load(record)
    require(Path(state['root']).resolve() == Path(inventory['root']).resolve(), '节点与扫描目录不同')
    require(not state.get('pending'), '先处理待恢复节点')
    positions = snapshot(state)
    require({path for path in positions.values() if path is not None} == {row['path'] for row in inventory['assets']},
            '扫描与节点素材不同，请先登记手动调整或把新增素材单列，使用完整盘点范围')
    return positions, state['files']


def main():
    use_tolerant_console()
    parser = argparse.ArgumentParser()
    parser.add_argument('inventory', type=Path)
    parser.add_argument('decisions', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--record', type=Path, help='沿用已有节点的原始文件键')
    args = parser.parse_args()
    inventory = load(args.inventory)
    requested = load(args.decisions)
    root = Path(inventory['root']).resolve()
    require(not args.output.resolve().is_relative_to(root), '整理计划应保存在媒体目录外')
    profiles = profiles_for(requested)
    positions, identities = inventory_positions(inventory, args.record)
    assets = {row['path']: row for row in inventory['assets']}
    rows = requested['assets']
    decisions = {row['path']: row for row in rows}
    require(len(assets) == len(rows) == len(decisions) and set(decisions) == set(assets),
            '请为盘点内每个文件填写一次处理方式')
    drafts = inventory['drafts']
    skipped = inventory.get('skipped', [])
    unavailable = {row['path'] for row in skipped}
    original_keys = {path: key for key, path in positions.items() if path is not None}
    groups = [sorted(group, key=lambda path: path_key(original_keys[path])) for group in inventory.get('duplicates', [])]
    duplicates = {path: group for group in groups for path in group[1:]}
    targets, notes, approvals = {}, [], {}
    # Keep all currently occupied source names reserved throughout the batch.
    occupied = {path.casefold(): path for path in assets}
    pending = {}
    for original, current in sorted(positions.items(), key=lambda pair: path_key(pair[0])):
        if current is None:
            targets[original] = None
            continue
        decision = decisions[current].copy()
        kind = decision['kind']
        require(kind in LABELS and decision.get('detail'), f'缺少处理方式或核对依据：{current}')
        asset = assets[current]
        require(asset['identity'] == identities[original], f'扫描身份与既有节点不一致：{current}')
        hits = {category: drafts[category].get(current, []) for category in ('exact', 'possible')}
        detail = decision['detail']
        default_version = '成片' if kind == 'edited' else '存疑' if kind in {'doubt', 'keep'} else '原素材'
        version = decision.get('version', default_version)
        require(version in {'成片', '存疑', '原素材'} and (kind != 'edited' or version == '成片'), f'版本字段矛盾：{current}')
        event = decision.get('event')
        require(not event or event in profiles, f'未定义场次：{event}')
        artist, folder, event_date = profiles.get(event or '', ('未知艺人', '', None))
        stamps = [stamp for stamp in TIMESTAMP.findall(Path(original).stem) if valid_date(stamp, '%Y%m%d_%H%M%S')]
        used_stamp = decision.get('timestamp') or (stamps[0] if stamps else None)
        date_conflict = (event_date and used_stamp and valid_date(used_stamp, '%Y%m%d_%H%M%S') and
                         used_stamp[:8] != event_date.replace('-', '') and not decision.get('cross_date_evidence'))
        if kind == 'keep' or current in unavailable:
            kind = 'keep'
        elif current in duplicates:
            kind, detail = 'keep', f'{detail}；字节重复，保留原位，与 {duplicates[current][0]} 相同'
        elif ('' not in profiles and not event) or date_conflict or (artist == '未知艺人' and kind in {'song', 'talk', 'stage'}):
            kind, detail = 'doubt', f'{detail}；没有足够证据归入某场次'
            decision['reason'] = '场次归属待确认'
            artist, folder = '未知艺人', ''
        elif kind in {'song', 'talk', 'stage'}:
            if used_stamp is None:
                kind, detail = 'doubt', f'{detail}；缺少可靠的秒级拍摄时间'
                decision['reason'] = '时间戳或机位'
        default = destination(original, current, {**decision, 'kind': kind}, artist, folder)
        pending[original] = (current, default, kind, detail, hits, version, decision)
    # Reserve unsuffixed candidates so one conflict cannot take a later intended name.
    preferred = {row[1].casefold() for row in pending.values()}
    for original, (current, default, kind, detail, hits, version, decision) in pending.items():
        target = default
        try:
            if target != current:
                candidate = safe_path(root, target)
                if target.casefold() == current.casefold():
                    raise RuntimeError('仅修改大小写会撞到源文件，保留当前大小写')
                candidate_has_file_parent = any(parent.is_file() for parent in candidate.parents if parent != root and parent.is_relative_to(root))
                require(not candidate_has_file_parent and not candidate.is_dir(), '目标与现有文件夹层级冲突')
                if kind in {'edited', 'other'}:
                    require(target.casefold() not in occupied and not candidate.exists(), '归档目标重名，保留原名和原位')
                counter = 0
                while target != current and (target.casefold() in occupied or (root / target).exists() or (
                    target != default and target.casefold() in preferred
                )):
                    counter += 1
                    target = candidate.with_name(f'{candidate.stem}_片段{counter:02d}{candidate.suffix}').relative_to(root).as_posix()
                if target != default:
                    detail = f'{detail}；重名已加片段编号'
                validate_destination(safe_path(root, current), safe_path(root, target), root)
        except (RuntimeError, OSError) as error:
            target, kind, detail = current, 'keep', f'{detail}；跳过：{error}'
        if target != current and any(hits.values()):
            if decision.get('draft_change_approved') is True and decision.get('draft_approved_target') == target:
                approvals[original] = {'from': current, 'to': target, **hits}
            else:
                detail = f'{detail}；草稿命中，待授权候选：{target}'
                target, kind = current, 'keep'
        occupied[target.casefold()] = target
        targets[original] = target
        notes.append((current, target, LABELS[kind], version, detail, '、'.join(
            f'{tag} {name}' for category, tag in [('exact', '同路径'), ('possible', '同名')]
            for name in hits[category])))
    args.output.mkdir(parents=True, exist_ok=True)
    require(not (args.output / 'plan.json').exists() and not (args.output / '整理预览.md').exists(),
            '输出目录已有预览，请改用一个新目录')
    plan = {'root': str(root), 'label': requested.get('label', '演唱会素材整理'), 'targets': targets,
            'source_identities': identities, 'draft_roots': drafts.get('roots', []), 'draft_approvals': approvals}
    with (args.output / 'plan.json').open('x', encoding='utf-8') as stream:
        json.dump(plan, stream, ensure_ascii=False, indent=2)
    counts = Counter(note[2] for note in notes)
    report = ['# 素材整理预览', '', '，'.join(f'{key} {count} 条' for key, count in counts.items()) or '无可处理媒体。', '',
              f'{drafts["status"]}。读取 {drafts["inspected"]} 份数据，{len(drafts["unreadable"])} 份未解析。', '',
              '| 原路径 | 目标路径 | 分类 | 版本 | 核对依据 | 草稿 |',
              '| --- | --- | --- | --- | --- | --- | --- |']
    for cells in sorted(notes, key=lambda row: (path_key(row[1]), path_key(row[0]))):
        report.append('| ' + ' | '.join(cell.replace('|', r'\|').replace('\n', ' ') for cell in cells) + ' |')
    if skipped:
        report.extend(['', '## 跳过或读取异常', ''])
        report.extend(f'- {row["path"]} — {row["reason"]}' for row in skipped)
    incomplete = [path for path, problems in drafts.get('scope', {}).items() if problems is None]
    gaps = [f'未定位或不可读：{path}' for path in incomplete]
    gaps += [f'未解析：{path}' for path in drafts['unreadable']]
    if gaps:
        # 剪映草稿一多，缺口清单会有几百行，正文只留前几条，全量另存一个文件
        report.extend(['', '## 草稿检查缺口', ''])
        report.extend(f'- {line}' for line in gaps[:8])
        if len(gaps) > 8:
            report.append(f'- ……其余 {len(gaps) - 8} 项见 `草稿检查缺口.txt`')
            with (args.output / '草稿检查缺口.txt').open('w', encoding='utf-8') as stream:
                stream.write('\n'.join(gaps) + '\n')
    if groups:
        report.extend(['', '## 字节重复组', ''])
        report.extend('- ' + ' / '.join(group) for group in groups)
    with (args.output / '整理预览.md').open('x', encoding='utf-8') as stream:
        stream.write('\n'.join(report) + '\n')
    print(f'已生成 {len(notes)} 条整理预览，{len(skipped)} 条盘点异常或跳过。')


if __name__ == '__main__':
    main()
