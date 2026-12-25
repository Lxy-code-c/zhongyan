#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中言工坊 启动器。

双击这个文件（Windows 上双击 中言工坊.bat 更稳）就会：
  1. 在本机 127.0.0.1 上开一个小服务（只有你自己能访问）
  2. 打开一个像桌面程序一样的窗口（有 pywebview 用原生窗口，
     没有就用 Chrome / Edge 的“应用窗口”，再没有就用默认浏览器）

命令行用法与 zyc 一致：python zhongyan.py [--no-browser]
"""

from __future__ import annotations

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

NO_CONSOLE = sys.stdout is None or sys.stderr is None


def log_path():
    """出错信息写进这个文件，方便排查。

    免安装版的结构是「包根/runtime/app/zhongyan.py」，日志就放在包根
    （和 中言工坊.exe 并排），用户一眼能看到、也方便整份发过来。
    写不进去就退回 app 目录，绝不因为日志把程序搞崩。
    """
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.dirname(os.path.abspath(sys.executable)))
    else:
        parent = os.path.dirname(HERE)
        if os.path.basename(HERE) == "app" and os.path.basename(parent) == "runtime":
            candidates.append(os.path.dirname(parent))     # 免安装版包根
        candidates.append(HERE)
    for d in candidates:
        path = os.path.join(d, "中言工坊.log")
        try:
            with open(path, "a", encoding="utf-8"):
                pass
            return path
        except Exception:
            continue
    return os.path.join(HERE, "中言工坊.log")


def fail(msg):
    print(msg)
    try:
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass
    # 用 pythonw 启动时没有任何控制台，出错必须弹个窗，不能让用户对着空气发呆
    if NO_CONSOLE and os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg[:1200], "中言工坊 启动失败", 0x10)
        except Exception:
            pass


def ensure_streams():
    """打包成无控制台的 exe（--windowed）时，sys.stdout / sys.stderr 是 None，
    这时任何 print 都会炸。这里把它们接到日志文件上，程序才稳。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        stream = open(log_path(), "a", encoding="utf-8", buffering=1)
    except Exception:
        import io
        stream = io.StringIO()
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def main(argv=None):
    ensure_streams()
    if sys.version_info < (3, 8):
        fail("需要 Python 3.8 或更高版本，当前是 %s" % sys.version.split()[0])
        return 1
    try:
        from zy.serve import main as serve_main
    except Exception:
        fail("启动失败：找不到中言编译器（zy 文件夹）。请把整个“中言”文件夹一起拷贝，不要只拷一个文件。\n"
             + traceback.format_exc())
        return 1
    try:
        return serve_main(list(argv if argv is not None else sys.argv[1:]))
    except KeyboardInterrupt:
        return 0
    except Exception:
        fail("中言工坊异常退出：\n" + traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
