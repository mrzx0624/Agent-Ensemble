"""单文件包离线增量更新。只读旧版本，验证后以新路径原子发布，不加载包内代码。"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import struct
import tempfile
import zipfile
import zlib


_LIMIT = 8 * 1024 * 1024
_HEADER = struct.Struct(">4s32s32s")  # 格式版本、旧包和目标包的 SHA-256
_PART = struct.Struct(">II")  # 来源偏移 + 1（0 代表随附数据）、长度
_MAGIC = b"AEU1"


def options(cmd):
    modes = cmd.add_subparsers(dest="operation", required=True)
    for name, help_text in [("build", "用新旧完整包生成差异"), ("check", "在内存中重建并验证"),
                            ("apply", "验证后写入新路径，保留原版本")]:
        mode = modes.add_parser(name, help=help_text)
        mode.add_argument("base", type=Path, help="原始完整单文件包 .pyz")
        if name == "build":
            mode.add_argument("target", type=Path, help="目标完整单文件包 .pyz")
        else:
            mode.add_argument("--sha256", required=True, help="从可信发布渠道另行核对的目标完整包 SHA-256")
        mode.add_argument("patch", type=Path, help="差异文件 .aep")
        if name == "apply":
            mode.add_argument("output", type=Path, help="尚不存在的目标路径 .pyz")


def _read(path, suffix):
    if path.suffix.lower() != suffix or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"需要普通 {suffix} 文件，不接受软链接")
    with path.open("rb") as source:
        data = source.read(_LIMIT + 1)
    if not 0 < len(data) <= _LIMIT:
        raise ValueError("输入为空或超过 8 MiB")
    return data


def _publish(path, suffix, data):
    if path.suffix.lower() != suffix or os.path.lexists(path):
        raise ValueError(f"目标须为尚不存在的 {suffix} 路径")
    with tempfile.TemporaryDirectory(dir=path.parent.resolve(), prefix=".ae-") as work:
        staged = Path(work) / "verified"
        with staged.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        # 同一文件系统上建立新名称，竞争创建时失败，绝不替换已有安装。
        os.link(staged, path)


def _members(data):
    """直接复用 ZIP 原始记录，不解包到磁盘，也不依赖 zlib 重压缩结果相同。"""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            files = sorted(package.infolist(), key=lambda item: item.header_offset)
            names = {item.filename for item in files}
            if (not {"__main__.py", "workflow.py", "runner.py", "service.py"} <= names
                    or len(names) != len(files) or len(files) > 256 or files[0].header_offset != 0
                    or sum(f.file_size for f in files) > 4 * _LIMIT):
                raise ValueError("需要完整的 Agent Ensemble 单文件包")
            for f in files:
                if (f.orig_filename != f.filename or ":" in f.filename or "\\" in f.filename
                        or any(p in ("", ".", "..") for p in f.filename.split("/"))
                        or stat.S_IFMT(f.external_attr >> 16) not in (0, stat.S_IFREG)
                        or f.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise ValueError("包内路径或文件类型不受支持")
            if package.testzip() is not None:
                raise ValueError("单文件包内容校验失败")
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, struct.error) as exc:
        raise ValueError("无法读取单文件包") from exc
    offsets = [item.header_offset for item in files] + [len(data)]
    return {f.filename: (start, end) for f, start, end in zip(files, offsets, offsets[1:])}


def _digest(data):
    return hashlib.sha256(data).digest()


def _build(base, target, members):
    patch = bytearray(_HEADER.pack(_MAGIC, _digest(base), _digest(target)))
    for name, (start, end) in _members(target).items():
        old, stop = members.get(name, (0, 0))
        part = target[start:end]
        if base[old:stop] == part:
            patch.extend(_PART.pack(old + 1, len(part)))
        else:
            patch.extend(_PART.pack(0, len(part)))
            patch.extend(part)
    if len(patch) > _LIMIT:
        raise ValueError("差异过大，请直接分发完整包")
    return patch


def _rebuild(base, patch, sha256):
    if len(patch) < _HEADER.size:
        raise ValueError("差异文件不完整")
    magic, old, expected = _HEADER.unpack_from(patch)
    if magic != _MAGIC or old != _digest(base):
        raise ValueError("差异格式或原始版本不匹配")
    if sha256.lower() != expected.hex():
        raise ValueError("目标摘要与可信发布值不符")
    pos, count = _HEADER.size, 0
    result = bytearray()
    while pos < len(patch):
        count += 1
        if count > 256 or pos + _PART.size > len(patch):
            raise ValueError("差异记录无效")
        offset, size = _PART.unpack_from(patch, pos)
        pos += _PART.size
        source, start = (base, offset - 1) if offset else (patch, pos)
        if not size or start + size > len(source) or len(result) + size > _LIMIT:
            raise ValueError("差异记录长度或偏移无效")
        result.extend(source[start:start + size])
        if not offset:
            pos += size
    if _digest(result) != expected:
        raise ValueError("重建内容与目标摘要不符")
    _members(result)
    return result


def run(args):
    base = _read(args.base, ".pyz")
    members = _members(base)
    if args.operation == "build":
        target = _read(args.target, ".pyz")
        patch = _build(base, target, members)
        _publish(args.patch, ".aep", patch)
    else:
        patch = _read(args.patch, ".aep")
        target = _rebuild(base, patch, args.sha256)
        if args.operation == "apply":
            _publish(args.output, ".pyz", target)
    return dict(operation=args.operation, base_sha256=_digest(base).hex(), target_sha256=_digest(target).hex(),
                target_bytes=len(target), patch_bytes=len(patch))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options(parser)
    try:
        print(json.dumps(run(parser.parse_args()), indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"离线更新失败 · {error}\n")
