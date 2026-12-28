#!/usr/bin/env python3
"""Gate test: renders twice into fresh temp dirs (judge style, via
$MAKEFUN_OUTPUT_DIR) and checks the entry.png contract — whole PNG,
exactly 1024x1024, <= 1 MiB, deterministic, stdlib only."""

import ast
import hashlib
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STDLIB = {"math", "os", "random", "struct", "zlib"}


def render_once():
    out_dir = tempfile.mkdtemp(prefix="penguin-final-")
    env = dict(os.environ, MAKEFUN_OUTPUT_DIR=out_dir)
    subprocess.run([sys.executable, os.path.join(HERE, "main.py")],
                   check=True, env=env, capture_output=True, text=True)
    with open(os.path.join(out_dir, "entry.png"), "rb") as fh:
        return fh.read()


def check_imports():
    with open(os.path.join(HERE, "main.py")) as fh:
        tree = ast.parse(fh.read())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= STDLIB, f"non-stdlib imports: {imported - STDLIB}"


def main():
    check_imports()
    first = render_once()
    second = render_once()

    assert first[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    assert first[12:16] == b"IHDR", "missing IHDR"
    width, height = struct.unpack(">II", first[16:24])
    assert (width, height) == (1024, 1024), f"size is {width}x{height}"
    assert len(first) <= 1024 * 1024, f"too big: {len(first)} bytes"
    assert b"IEND" in first[-12:], "truncated PNG"
    assert hashlib.sha256(first).hexdigest() == \
        hashlib.sha256(second).hexdigest(), "not deterministic"

    print(f"PASS entry.png 1024x1024 {len(first)} bytes deterministic "
          f"stdlib-only")


if __name__ == "__main__":
    main()
