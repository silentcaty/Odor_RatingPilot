"""Atomic snapshots with bounded retries for Windows file sharing conflicts."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time


REPLACE_DELAYS = (.02, .05, .10)


def atomic_write_text(path, content, *, encoding="utf-8", allow_recovery=False):
    """Return the committed path, or a complete recovery file if replacement is blocked.

    Never truncate the destination as a fallback. Other I/O errors still propagate.
    A unique staging file avoids overwriting evidence left by an earlier failure.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=path.stem+".recovery_", suffix=path.suffix,
                                        dir=str(path.parent))
    staged = Path(name)
    retain = False
    try:
        with os.fdopen(descriptor, "w", encoding=encoding, newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(len(REPLACE_DELAYS)+1):
            try:
                staged.replace(path)
                return path
            except OSError as exc:
                # WinError 5/32/33 are access/sharing/lock errors. Do not retry
                # disk-full, missing directories, or an invalid destination.
                if not isinstance(exc, PermissionError) and getattr(exc, "winerror", None) not in (5, 32, 33):
                    raise
                if attempt < len(REPLACE_DELAYS):
                    time.sleep(REPLACE_DELAYS[attempt])
                    continue
                retain = True
                if allow_recovery:
                    return staged
                raise PermissionError(
                    f"无法替换 {path}。请关闭占用文件的程序并检查目录权限；"
                    f"本次完整内容保留在 {staged}。") from exc
    finally:
        if not retain:
            try:
                staged.unlink()
            except OSError:
                pass
