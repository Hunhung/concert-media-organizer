"""Record and restore names and paths without deleting or replacing media."""

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def use_tolerant_console():
    """控制台编码不支持中文时用替换字符，别让脚本直接抛 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, state):
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, prefix=path.stem + '-',
                            suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(state, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def safe_path(root, relative):
    require(isinstance(relative, str) and relative, '媒体路径不能为空')
    path = Path(relative)
    require(path.parts and not path.anchor and '..' not in path.parts,
            f'路径必须位于场次目录内：{relative}')
    absolute = root / path
    require(absolute.resolve() == absolute, f'媒体路径包含链接或重定向：{absolute}')
    return absolute


def identity(path):
    before = path.stat()
    checksum = hashlib.sha256()
    block = 128 * 1024
    with path.open('rb') as media:
        for offset in sorted({0, max(0, (before.st_size - block) // 2), max(0, before.st_size - block)}):
            media.seek(offset)
            checksum.update(media.read(block))
    after = path.stat()
    require((before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns), f'读取期间文件变化：{path}')
    return {'size': before.st_size, 'mtime_ns': before.st_mtime_ns, 'sample_sha256': checksum.hexdigest()}


def check_file(path, expected):
    require(path.is_file() and identity(path) == expected, f'文件缺失或内容已变动：{path}')


def node(label, changes):
    require(isinstance(label, str) and label.strip(), '需要节点名称')
    return {'label': label, 'utc': datetime.now(timezone.utc).isoformat(), 'changes': changes}


def snapshot(state, index=None):
    added = set(state.get('introduced', []))
    positions = {key: None if key in added else key for key in state['files']}
    nodes = state['nodes'] if index is None else state['nodes'][:index + 1]
    for stage in nodes:
        for item in stage['changes']:
            key = item['file']
            require(positions[key] == item['from'], f'节点记录不连续：{key}')
            positions[key] = item['to']
    return positions


def verify(state, *, quiet=False):
    require(not state.get('pending'), '有未提交的节点，需先恢复运行')
    root = Path(state['root']).resolve()
    positions = snapshot(state)
    for key, path in positions.items():
        if path is not None:
            check_file(safe_path(root, path), state['files'][key])
    missing = sum(path is None for path in positions.values())
    if not quiet:
        print(f'{len(positions) - missing} 个现存文件与节点 {len(state["nodes"]) - 1} 一致，{missing} 个外部移除或未找到。')


def approved_changes(state, plan):
    root = Path(state['root']).resolve()
    current = snapshot(state)
    destinations = plan['targets']
    require(root == Path(plan['root']).resolve(), '计划和节点所在目录不同')
    require(set(destinations) == set(current), '计划和节点登记的文件集合不同')
    require(not state.get('pending'), '有未提交节点，请先执行 resume 或核对当前布局')
    if 'source_identities' in plan:
        require(plan['source_identities'] == state['files'], '扫描身份与现有节点不一致，请核对素材')
    active = [safe_path(root, value) for value in destinations.values() if value is not None]
    require(len({str(path).casefold() for path in active}) == len(active), '计划中有重复目标路径')
    changes = changes_for(current, destinations)
    for item in changes:
        require(item['from'] is not None and item['to'] is not None, '整理只移动现有素材。手动变动用 observe 登记。')
        source, target = (safe_path(root, item[key]) for key in ('from', 'to'))
        validate_destination(source, target, root)
        check_file(source, state['files'][item['file']])
        vacant(root, target)
    return changes


def validate_destination(source, target, root):
    require(source.suffix == target.suffix, f'需保留原扩展名：{source.name} → {target.name}')
    for part in target.relative_to(root).parts:
        reserved = re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?', part, re.I)
        require(not re.search(r'[<>:"/\\|?*\x00-\x1f]', part) and not reserved and not part.endswith(('.', ' '))
                and len(part.encode('utf-16-le')) <= 510,
                f'Windows 不支持该目标路径：{target}')


def vacant(root, target):
    require(not target.exists(), f'目标已被占用：{target}')
    for parent in target.parents:
        if parent == root:
            break
        require(not parent.exists() or parent.is_dir(), f'目标的上级路径被文件占用：{parent}')


def commit(record, state, stage):
    require(os.name == 'nt', '改名和移动要求 Windows 的禁止覆盖语义')
    root = Path(state['root']).resolve()
    existing = state.get('pending')
    if existing:
        require(existing == stage, '请先恢复正在进行的节点')
    positions = snapshot(state)
    desired = positions.copy()
    for entry in stage['changes']:
        require(entry['from'] is not None and entry['to'] is not None, '移动只能在两个现存文件路径之间执行')
        desired[entry['file']] = entry['to']
    destinations = [path.casefold() for path in desired.values() if path is not None]
    require(len(set(destinations)) == len(destinations), '节点内目标路径冲突')
    checked = []
    for entry in stage['changes']:
        key = entry['file']
        require(positions[key] == entry['from'], f'起始路径与节点不一致：{key}')
        source = safe_path(root, entry['from'])
        target = safe_path(root, entry['to'])
        validate_destination(source, target, root)
        if existing:
            require(source.exists() != target.exists(), f'无法判断操作是否完成：{source} → {target}')
        else:
            vacant(root, target)
        current = source if source.exists() else target
        check_file(current, state['files'][key])
        checked.append((source, target, current, key))

    state['pending'] = stage
    save(record, state)
    for source, target, current, key in checked:
        if current == source:
            require(safe_path(root, target.relative_to(root).as_posix()) == target, '执行期间目标路径发生变化')
            check_file(source, state['files'][key])
            vacant(root, target)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
        check_file(target, state['files'][key])
    next_state = {**state, 'nodes': [*state['nodes'], stage]}
    next_state.pop('pending')
    save(record, next_state)
    print(f'已提交节点 {len(next_state["nodes"]) - 1}「{stage["label"]}」，更新 {len(checked)} 个路径。')


def changes_for(current, destinations):
    return [{'file': key, 'from': current[key], 'to': path}
            for key, path in destinations.items() if current[key] != path]


def observe(record, state, report):
    require(not state.get('pending'), '有未提交节点，先完成或恢复该操作')
    root = Path(state['root']).resolve()
    current = snapshot(state)
    observed = report['observed']
    added = report.get('added', {})
    require(set(observed).issubset(current), '外部调整包含未登记素材')
    require(not (set(added) & set(current)), '新增素材与既有原始键冲突，请选独立的相对路径键')
    desired = {**current, **observed, **added}
    destinations = [path.casefold() for path in desired.values() if path is not None]
    require(len(set(destinations)) == len(destinations), '外部调整路径冲突')
    updates = changes_for(current, observed)
    for entry in updates:
        previous = entry['from']
        if previous is not None:
            require(not safe_path(root, previous).exists(), f'旧位置还存在：{previous}')
    ids = state['files'].copy()
    for key, path in added.items():
        safe_path(root, key)
        ids[key] = identity(safe_path(root, path))
        updates.append({'file': key, 'from': None, 'to': path})
    if updates:
        next_state = {**state, 'files': ids, 'introduced': [*state.get('introduced', []), *added],
                      'nodes': [*state['nodes'], node(report['label'], updates)]}
        verify(next_state)
        save(record, next_state)
    else:
        verify(state)


def fingerprint(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(data).hexdigest()


def draft_check(state, changes, approval_data):
    # The scanner imports shared file identity helpers from this script.
    from scan_assets import inspect_drafts

    root = Path(state['root']).resolve()
    names = defaultdict(list)
    for change in changes:
        name = Path(change['from']).name.casefold()
        names[name].append(change['from'])
    drafts = inspect_drafts(root, names, *draft_roots(state, approval_data))
    approvals = approval_data.get('draft_approvals', {})
    for change in changes:
        source = change['from']
        hits = {category: drafts[category].get(source, []) for category in ('exact', 'possible')}
        if any(hits.values()):
            expected = {'from': source, 'to': change['to'], **hits}
            require(approvals.get(change['file']) == expected,
                    f'草稿命中尚未按本次路径授权：{source} → {change["to"]}，{hits}')
    return drafts['scope']


def draft_roots(*documents):
    return sorted({path for doc in documents for path in [doc.get('draft_root'), *doc.get('draft_roots', [])] if path})


@contextmanager
def record_lock(record, *, writing):
    if not writing:
        yield
        return
    require(os.name == 'nt', '台账的写入锁需要 Windows')
    import msvcrt

    lock = record.with_name(record.name + '.lock')
    with lock.open('a+b') as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError(f'另一个操作正在使用台账：{record}') from error
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def review_or_require(receipt, preview, review):
    if preview:
        save(receipt, review)
        print(json.dumps(review, ensure_ascii=False, indent=2))
    else:
        require(receipt.is_file() and load(receipt) == review, '缺少有效预览或预览已过期，请重新预览并核对')


def run(args):
    command, record = args.command, args.record
    exists = record.exists()
    if command in {'apply', 'preview'}:
        require(args.input, '请指定 plan.json')
        plan_path = Path(args.input).resolve()
        plan = load(plan_path)
        root = Path(plan['root']).resolve()
        require(not record.resolve().is_relative_to(root), '请把节点记录保存在素材目录之外')
        require(not plan_path.is_relative_to(root), '请把计划保存在素材目录之外')
        if exists:
            state = load(record)
        else:
            names = plan['targets']
            require(len({str(safe_path(root, name)).casefold() for name in names}) == len(names), '原文件路径重复')
            ids = plan.get('source_identities', {})
            require(set(ids) == set(names), '初次整理需要绑定扫描身份，请用 make_plan.py 生成计划')
            state = {'root': str(root), 'files': ids, 'nodes': [node('整理前', [])]}
        changes = approved_changes(state, plan)
        verify(state, quiet=True)
        if command == 'apply' and not changes:
            print('路径已符合计划，本次没有移动，也没有新增节点。')
            return
        scope = draft_check(state, changes, plan)
        review = {'operation': 'apply', 'record': str(record.resolve()), 'plan': str(plan_path),
                  'input_hash': fingerprint(plan), 'state_hash': fingerprint(state) if exists else None,
                  'draft_scope': scope, 'files': len(state['files']), 'changes': changes}
        receipt = plan_path.with_name(plan_path.name + '.preview.json')
        review_or_require(receipt, command == 'preview', review)
        if command == 'apply':
            roots = draft_roots(state, plan)
            if roots:
                state['draft_roots'] = roots
            stage = {**node(plan['label'], changes), 'preview': fingerprint(review),
                     'draft_approvals': plan.get('draft_approvals', {}), 'draft_scope': scope}
            commit(record, state, stage)
            verify(load(record))
        return
    state = load(record)
    root = Path(state['root']).resolve()
    require(not record.resolve().is_relative_to(root), '请把节点记录保存在素材目录之外')
    if command == 'verify':
        verify(state)
    elif command == 'observe':
        report_path = Path(args.input).resolve()
        require(not report_path.is_relative_to(root), '观察记录应保存在素材目录外')
        observe(record, state, load(report_path))
    elif command == 'resume':
        stage = state.get('pending')
        require(stage and stage.get('preview'), '没有可按原预览恢复的待提交批次')
        changes = [change for change in stage['changes'] if safe_path(root, change['from']).exists()]
        scope = draft_check(state, changes, stage)
        require(scope == stage.get('draft_scope'), '草稿检查范围变化，请先核对待提交批次')
        commit(record, state, stage)
        verify(load(record))
    else:
        index = int(args.input)
        require(0 <= index < len(state['nodes']), '节点编号无效')
        verify(state, quiet=True)
        current, historical = snapshot(state), snapshot(state, index)
        unavailable = [key for key, path in historical.items() if path is not None and current[key] is None]
        newer = [key for key, path in current.items() if path is not None and historical[key] is None]
        destinations = {**current, **{key: path for key, path in historical.items()
                                     if path is not None and current[key] is not None}}
        changes = changes_for(current, destinations)
        occupied = [path.casefold() for path in destinations.values() if path is not None]
        require(len(set(occupied)) == len(occupied), '回退后将与保留素材重名，请先解决目标冲突')
        for change in changes:
            source, target = (safe_path(root, change[key]) for key in ('from', 'to'))
            validate_destination(source, target, root)
            vacant(root, target)
        approvals_path = Path(args.draft_approvals).resolve() if args.draft_approvals else None
        if approvals_path:
            require(not approvals_path.is_relative_to(root), '草稿授权记录应保存在素材目录外')
        approval_data = {'draft_approvals': load(approvals_path)} if approvals_path else {}
        scope = draft_check(state, changes, approval_data)
        review = {'operation': 'rollback', 'record': str(record.resolve()), 'node': index,
                  'state_hash': fingerprint(state), 'input_hash': fingerprint(approval_data),
                  'draft_scope': scope, 'changes': changes, 'unavailable': unavailable, 'newer_kept': newer}
        receipt = record.with_name(f'{record.name}.rollback-{index}.preview.json')
        if command == 'rollback' and not changes:
            print(json.dumps(review, ensure_ascii=False, indent=2))
            return
        review_or_require(receipt, command == 'preview-rollback', review)
        if command == 'rollback':
            stage = {**node(f'回到节点 {index}「{state["nodes"][index]["label"]}」', changes),
                     'preview': fingerprint(review), 'draft_scope': scope, **approval_data}
            commit(record, state, stage)
            verify(load(record))


def main():
    use_tolerant_console()
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('preview', 'apply', 'preview-rollback', 'rollback', 'verify', 'resume', 'observe'))
    parser.add_argument('record', type=Path)
    parser.add_argument('input', nargs='?')
    parser.add_argument('--draft-approvals')
    args = parser.parse_args()
    try:
        writing = args.command in {'apply', 'rollback', 'resume', 'observe'}
        if writing:
            # Check scope before even opening a lock sidecar.
            spec = load(args.record) if args.record.exists() else load(Path(args.input))
            require(not args.record.resolve().is_relative_to(Path(spec['root']).resolve()), '台账必须在媒体目录外')
        with record_lock(args.record, writing=writing):
            run(args)
    except (RuntimeError, OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'操作暂停：{error}\n')


if __name__ == '__main__':
    main()
