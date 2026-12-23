# -*- coding: utf-8 -*-
"""中言：一门用中文写程序的编程语言（编译器 + 解释器 + 图形 IDE）。"""

from .driver import (VERSION, LANG_NAME, SUFFIX, analyze, run_source,
                     compile_to_c, compile_to_asm, read_source)
from .errors import ZyError, LexError, ParseError, CheckError, RunError

__all__ = [
    "VERSION", "LANG_NAME", "SUFFIX", "analyze", "run_source",
    "compile_to_c", "compile_to_asm", "read_source",
    "ZyError", "LexError", "ParseError", "CheckError", "RunError",
]
__version__ = VERSION
