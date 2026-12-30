# -*- coding: utf-8 -*-
"""中言编译流水线：源码 → 记号 → 语法树 → 语义检查 →（解释执行 / 生成 C / 生成汇编）。"""

from __future__ import annotations

import io
import os

from .checker import check
from .errors import ZyError
from .interp import Interpreter
from .parser import parse

VERSION = "0.10.0"
LANG_NAME = "中言"
SUFFIX = ".zy"


def analyze(source: str):
    """前端三件套：词法 + 语法 + 语义。出错抛 ZyError（带行号列号）。"""
    try:
        program = parse(source)
        result = check(program, source)
    except RecursionError:
        raise ZyError("代码嵌套得太深了（括号或表达式套了几千层），先拆成几步再跑",
                      stage="检查",
                      hint="把长表达式拆成几行，每层括号只包一小段")
    return program, result


def run_source(source, inputs=None, max_steps=30_000_000):
    """解释执行，返回（输出文本, 退出码）。"""
    program, _ = analyze(source)
    buf = io.StringIO()
    interp = Interpreter(program, source, inputs=inputs, out=buf, max_steps=max_steps)
    try:
        code = interp.run()
    except MemoryError:
        raise ZyError("内存不够用了，程序要占的空间太大", stage="运行",
                      hint="少用 s = s + s 这类倍增写法，列表不要一次堆几十万条")
    except RecursionError:
        raise ZyError("函数调用层数太多（递归没有出口？）", stage="运行",
                      hint="检查递归有没有“出口”：每次调用都要往出口靠近")
    return buf.getvalue(), code


def read_source(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def compile_to_c(source):
    from .cgen import CCGenerator
    program, result = analyze(source)
    return CCGenerator(program, result, source).generate()


def compile_to_asm(source):
    from .asmgen import AsmGenerator
    program, result = analyze(source)
    return AsmGenerator(program, result, source).generate()


def ensure_suffix(path, suffix=SUFFIX):
    if not path.lower().endswith(suffix):
        return path + suffix
    return path


def default_out_name(src_path):
    base = os.path.splitext(os.path.basename(src_path))[0] or "程序"
    return base
