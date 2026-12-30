#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中言命令行工具 zyc。

用法：
    python3 -m zy run   你好.zy            直接解释运行
    python3 -m zy check 你好.zy            只做语法与语义检查
    python3 -m zy build 你好.zy            编译成可执行文件（默认走 C 后端）
    python3 -m zy build 你好.zy --backend asm   走 x86-64 汇编后端
    python3 -m zy c     你好.zy            只输出生成的 C 代码
    python3 -m zy asm   你好.zy            只输出生成的汇编
    python3 -m zy ide                      启动 中言工坊
    python3 -m zy repl                     交互式解释器（一行一行敲）
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

from . import driver
from .cgen import CCGenerator
from .driver import VERSION, analyze, compile_to_asm, compile_to_c, read_source, run_source
from .errors import ZyError

USAGE = """中言 zyc 命令行  v{ver}

  zyc run   <文件.zy>            解释运行
  zyc check <文件.zy>            只检查语法和语义
  zyc c     <文件.zy> [-o x.c]   输出 C 代码
  zyc asm   <文件.zy> [-o x.s]   输出汇编代码
  zyc build <文件.zy> [-o 程序]  编译成可执行文件
             --backend c|asm    选择后端（默认 c）
             --target win       交叉编译出 Windows 的 exe（需要 mingw-w64 或 tcc）
             --keep            保留中间生成的 .c / .s 文件
  zyc repl [文件.zy]             交互式解释器（可先载入一个文件）
  zyc ide                        打开 中言工坊 图形界面
  zyc version                    显示版本
""".format(ver=VERSION)


def app_dir():
    """中言程序自己所在目录（免安装版里就是 runtime/app）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tool_dirs():
    """随包附带的工具目录：把编译器丢进这里，不用改任何设置就能被找到。

    免安装版的目录长这样：
        中言工坊-<版本>-Windows免安装版/
            工具/tcc/tcc.exe        ← 包根目录下的“工具”
            runtime/app/zy/...      ← app_dir() 是这里
    所以除了 app 旁边的“工具”，还要往上找包根目录的“工具”。
    """
    base = app_dir()
    roots = [base]
    for up in (os.path.dirname(base), os.path.dirname(os.path.dirname(base))):
        # 只有确实像“免安装版根目录”（里面有 runtime/）才往上认，避免误抓无关目录
        if up and up != base and os.path.isdir(os.path.join(up, "runtime")):
            roots.append(up)
    dirs = []
    for root in roots:
        for name in ("工具", "tools"):
            cand = os.path.join(root, name)
            if cand not in dirs:
                dirs.append(cand)
    return dirs


def scan_tool_dir(names, max_depth=3):
    exts = ("", ".exe") if os.name == "nt" else ("",)
    for root in tool_dirs():
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, _files in os.walk(root):
            if dirpath[len(root):].count(os.sep) >= max_depth:
                dirnames[:] = []
                continue
            for name in names:
                for ext in exts:
                    cand = os.path.join(dirpath, name + ext)
                    if os.path.isfile(cand):
                        return cand
    return None


def find_cc(target="native", allow_tcc=True):
    """找一个能用的 C 编译器。

    查找顺序：环境变量 ZY_CC → PATH → 程序旁边的“工具”文件夹 → Windows 常见安装位置。
    免安装版自带 tcc（在“工具/tcc”里），所以开箱即用；想换 MinGW 就丢进“工具”文件夹。
    """
    env = os.environ.get("ZY_CC")
    if env:
        hit = shutil.which(env) or (env if os.path.isfile(env) else None)
        if hit:
            return hit

    if target == "win":
        names = ("x86_64-w64-mingw32-gcc", "i686-w64-mingw32-gcc",
                 "x86_64-w64-mingw32-clang", "tcc")
    else:
        names = ("gcc", "clang", "cc") + (("tcc",) if allow_tcc else ())

    for name in names:
        path = shutil.which(name)
        if path:
            return path

    hit = scan_tool_dir(names)
    if hit:
        return hit

    if os.name == "nt" and target != "win":
        guesses = [
            r"C:\msys64\mingw64\bin\gcc.exe",
            r"C:\msys64\ucrt64\bin\gcc.exe",
            r"C:\mingw64\bin\gcc.exe",
            r"C:\mingw32\bin\gcc.exe",
            r"C:\TDM-GCC-64\bin\gcc.exe",
            r"C:\Program Files\mingw64\bin\gcc.exe",
            r"C:\Program Files\LLVM\bin\clang.exe",
        ]
        for path in guesses:
            if os.path.isfile(path):
                return path
    return None


def cc_extra_flags(cc, target="native"):
    """不同编译器吃的参数不一样：tcc 认得少，clang/msvc 不认 gcc 的字符集参数。"""
    base = os.path.basename(cc).lower()
    if "tcc" in base:
        # tcc 靠 -B 找到自己的 include 与 lib，免安装版里 tcc.exe 旁边就是它们
        flags = ["-B" + os.path.dirname(os.path.abspath(cc))]
        # Windows 上数学函数在 msvcrt 里，不用 -lm（免安装版里 target 就是 native，所以还要看系统）
        if target != "win" and os.name != "nt":
            flags.append("-lm")
        return flags
    if "clang" in base or "clang-cl" in base:
        return []
    return ["-lm", "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]


def is_tcc(cc):
    return "tcc" in os.path.basename(cc).lower()


def cc_version(cc):
    """问出编译器版本号（只要数字部分，问不出来返回空串）。"""
    if not cc:
        return ""
    for flag in ("--version", "-v"):
        try:
            proc = subprocess.run([cc, flag], capture_output=True, text=True, timeout=8)
        except Exception:
            continue
        if proc.returncode != 0:
            continue
        text = (proc.stdout or "") + (proc.stderr or "")
        import re as _re
        for pat in (r"tcc version ([\d.]+)", r"clang version ([\d.]+)",
                    r"gcc \([^)]*\) ([\d.]+)", r"\(([\d.]+)\)"):
            m = _re.search(pat, text)
            if m:
                return m.group(1)
        for line in text.splitlines():
            line = line.strip()
            if not line or "=" in line or ":" in line.split(" ")[0]:
                continue
            parts = line.split()
            if parts and parts[-1][:1].isdigit():
                return parts[-1]
            break
    return ""


def cc_label(cc):
    """给人看的编译器称呼。"""
    if not cc:
        return "未找到"
    if is_tcc(cc):
        return "自带 TinyCC"
    base = os.path.basename(cc)
    if "gcc" in base.lower():
        return "gcc"
    return base


def compile_c_file(c_source, out_path, target="native", keep=False, c_path=None):
    cc = find_cc(target)
    if not cc:
        need = "mingw-w64（x86_64-w64-mingw32-gcc）或 tcc" if target == "win" else "gcc、clang 或 tcc"
        raise ZyError(f"找不到 C 编译器，无法生成可执行文件（需要 {need}）",
                      stage="编译",
                      hint="免安装版自带 tcc（应在“工具/tcc”里）；也可以把 MinGW 解压到"
                           "程序旁边的“工具”文件夹，或用 ZY_CC 环境变量指定编译器路径。"
                           "先 zyc run 解释运行不受影响。")
    tmp_dir = None
    if c_path is None:
        tmp_dir = tempfile.mkdtemp(prefix="zy_")
        c_path = os.path.join(tmp_dir, "main.c")
    try:
        with open(c_path, "w", encoding="utf-8") as f:
            f.write(c_source)
        cmd = [cc, c_path, "-O2", "-o", out_path] + cc_extra_flags(cc, target)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            msg = (proc.stderr or proc.stdout or "").strip()
            raise ZyError("C 编译器报错了（这是中言编译器的内部问题）", stage="编译",
                          hint=msg[-1500:] if msg else "")
    finally:
        # 编译失败也要清掉临时目录，否则每次失败都在 /tmp 留一份 zy_xxxx
        if not keep and tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    return out_path


def compile_asm_file(asm_source, out_path, target="native", keep=False):
    cc = find_cc(target, allow_tcc=False)
    if not cc:
        raise ZyError("找不到 C 编译器（汇编后端需要 gcc 来汇编与链接）", stage="编译")
    tmp_dir = tempfile.mkdtemp(prefix="zy_asm_")
    s_path = os.path.join(tmp_dir, "main.s")
    try:
        with open(s_path, "w", encoding="utf-8") as f:
            f.write(asm_source)
        cmd = [cc, s_path, "-o", out_path, "-lm", "-no-pie"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            msg = (proc.stderr or proc.stdout or "").strip()
            raise ZyError("汇编后端出错（这是中言编译器的内部问题）", stage="编译",
                          hint=msg[-1500:] if msg else "")
        if keep:
            print(f"  保留汇编文件：{s_path}")
    finally:
        if not keep:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    return out_path


def default_binary(name, target="native"):
    if target == "win":
        return name + ".exe"
    return name


def _read_source(path):
    """读源码文件；文件不存在或读不了时给出中文提示，不甩 Python traceback。"""
    try:
        return read_source(path)
    except FileNotFoundError:
        raise ZyError(f"找不到文件：{path}", stage="编译", hint="检查路径和文件名有没有写错，后缀一般是 .zy")
    except UnicodeDecodeError:
        raise ZyError(f"文件不是有效的 UTF-8 文本：{path}", stage="编译",
                      hint="请用记事本/编辑器把文件另存为 UTF-8 编码")
    except OSError as e:
        raise ZyError(f"打不开文件 {path}：{e}", stage="编译", hint="可能是权限不够或文件被占用")


def cmd_run(args):
    if not args:
        print(USAGE)
        return 2
    path = args[0]
    source = _read_source(path)
    try:
        out, code = run_source(source)
    except ZyError as e:
        print(e.pretty(color=sys.stdout.isatty()), file=sys.stderr)
        return 1
    sys.stdout.write(out)
    sys.stdout.flush()
    return code


def cmd_check(args):
    if not args:
        print(USAGE)
        return 2
    source = _read_source(args[0])
    try:
        program, result = analyze(source)
    except ZyError as e:
        print(e.pretty(color=sys.stdout.isatty()), file=sys.stderr)
        return 1
    print(f"✓ 语法与语义检查通过：{len(program.body)} 条顶层语句，"
          f"{len(result.sigs)} 个自定义函数")
    for name, sig in result.sigs.items():
        print(f"    函数 {name}({', '.join(sig.params)}) -> {sig.ret}")
    return 0


def cmd_emit(args, kind):
    if not args:
        print(USAGE)
        return 2
    out_path = None
    if "-o" in args:
        i = args.index("-o")
        out_path = args[i + 1]
        args = args[:i] + args[i + 2:]
    source = _read_source(args[0])
    try:
        text = compile_to_c(source) if kind == "c" else compile_to_asm(source)
    except ZyError as e:
        print(e.pretty(color=sys.stdout.isatty()), file=sys.stderr)
        return 1
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"已写出：{out_path}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_build(args):
    if not args:
        print(USAGE)
        return 2
    backend = "c"
    target = "native"
    keep = False
    out_path = None
    files = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--backend":
            backend = args[i + 1]
            i += 2
            continue
        if a == "--target":
            target = args[i + 1]
            i += 2
            continue
        if a == "--keep":
            keep = True
            i += 1
            continue
        if a == "-o":
            out_path = args[i + 1]
            i += 2
            continue
        files.append(a)
        i += 1
    if not files:
        print(USAGE)
        return 2
    src_path = files[0]
    source = _read_source(src_path)
    name = driver.default_out_name(src_path)
    out_path = out_path or default_binary(name, target)

    try:
        if backend == "asm":
            asm = compile_to_asm(source)
            compile_asm_file(asm, out_path, target, keep)
        else:
            c_source = compile_to_c(source)
            c_path = None
            if keep:
                c_path = os.path.splitext(out_path)[0] + ".c"
            compile_c_file(c_source, out_path, target, keep, c_path)
    except ZyError as e:
        print(e.pretty(color=sys.stdout.isatty()), file=sys.stderr)
        return 1
    size = os.path.getsize(out_path) if os.path.exists(out_path) else 0
    print(f"✓ 编译成功：{out_path}（{size / 1024:.1f} KB，后端 {backend}）")
    if target == "native" and not sys.platform.startswith("win"):
        print(f"  运行它：{out_path}")
    return 0


def cmd_ide(args):
    from .serve import main as serve_main
    return serve_main(args)


def main(argv=None):
    try:
        return _dispatch(argv)
    except ZyError as e:
        print(e.pretty(color=sys.stdout.isatty()), file=sys.stderr)
        return 1
    except RecursionError:
        print("代码嵌套得太深了（括号或表达式套了几千层），先拆开再跑。", file=sys.stderr)
        return 1


def _dispatch(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help", "帮助"):
        print(USAGE)
        return 0
    cmd = argv[0]
    rest = argv[1:]
    if cmd in ("version", "-v", "--version", "版本"):
        print(f"中言 {VERSION}")
        return 0
    if cmd in ("run", "运行"):
        return cmd_run(rest)
    if cmd in ("check", "检查"):
        return cmd_check(rest)
    if cmd in ("c", "C", "生成C"):
        return cmd_emit(rest, "c")
    if cmd in ("asm", "汇编"):
        return cmd_emit(rest, "asm")
    if cmd in ("build", "编译"):
        return cmd_build(rest)
    if cmd in ("repl", "交互", "交互式"):
        from .repl import repl_main
        return repl_main(rest)
    if cmd in ("ide", "工坊", "ide开始"):
        return cmd_ide(rest)
    # 直接给一个 .zy 文件 = 运行
    if cmd.endswith(".zy"):
        return cmd_run(argv)
    print(f"不认识的命令：{cmd}\n")
    print(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main())
