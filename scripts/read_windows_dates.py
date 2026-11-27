"""Read Windows file properties without writing media or changing system settings."""

import argparse
import ctypes as ct
import json
import os
import uuid
from ctypes import wintypes as win
from datetime import datetime, timedelta, timezone
from pathlib import Path

from file_nodes import load, require, safe_path


class PropertyKey(ct.Structure):
    _fields_ = [('format', ct.c_ubyte * 16), ('id', win.DWORD)]


class Value(ct.Structure):
    # PROPVARIANT's union includes two pointers on 64-bit Windows.
    _fields_ = [('type', win.WORD), ('reserved', win.WORD * 3), ('data', ct.c_void_p * 2)]


PROPERTY_NAMES = ('System.Media.DateEncoded', 'System.Photo.DateTaken', 'System.ItemDate')
STORE_INTERFACE = (ct.c_ubyte * 16).from_buffer_copy(uuid.UUID('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99').bytes_le)
FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)


def check(result):
    if result < 0:
        raise OSError(f'Windows 文件属性读取错误 0x{result & 0xffffffff:08x}')


def read_dates(file, shell, ole, keys):
    store = ct.c_void_p()
    check(shell.SHGetPropertyStoreFromParsingName(str(file), None, 0, ct.byref(STORE_INTERFACE), ct.byref(store)))
    methods = ct.cast(store, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
    get = ct.WINFUNCTYPE(ct.c_long, ct.c_void_p, ct.POINTER(PropertyKey), ct.POINTER(Value))(methods[5])
    release = ct.WINFUNCTYPE(win.ULONG, ct.c_void_p)(methods[2])
    row = {}
    try:
        for name, key in keys.items():
            value = Value()
            try:
                check(get(store, ct.byref(key), ct.byref(value)))
                if value.type == 64:  # VT_FILETIME
                    ticks = ct.c_uint64.from_buffer(value, Value.data.offset).value
                    row[name] = (FILETIME_EPOCH + timedelta(microseconds=ticks // 10)).isoformat() if ticks else None
                else:
                    row[name] = None
            finally:
                ole.PropVariantClear(ct.byref(value))
    finally:
        release(store)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('inventory', type=Path)
    args = parser.parse_args()
    require(os.name == 'nt', '系统媒体日期读取仅支持 Windows')
    media = load(args.inventory)
    root = Path(media['root']).resolve()
    ole = ct.windll.ole32
    shell = ct.windll.shell32
    props = ct.windll.propsys
    shell.SHGetPropertyStoreFromParsingName.argtypes = [win.LPCWSTR, ct.c_void_p, win.DWORD,
                                                        ct.c_void_p, ct.POINTER(ct.c_void_p)]
    props.PSGetPropertyKeyFromName.argtypes = [win.LPCWSTR, ct.POINTER(PropertyKey)]
    check(ole.CoInitialize(None))
    try:
        keys = {}
        for name in PROPERTY_NAMES:
            key = PropertyKey()
            check(props.PSGetPropertyKeyFromName(name, ct.byref(key)))
            keys[name] = key
        rows = []
        for asset in media['assets']:
            row = {'path': asset['path']}
            try:
                row.update(read_dates(safe_path(root, asset['path']), shell, ole, keys))
            except (OSError, RuntimeError, OverflowError) as error:
                row['error'] = str(error)
            rows.append(row)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    finally:
        ole.CoUninitialize()


if __name__ == '__main__':
    main()
