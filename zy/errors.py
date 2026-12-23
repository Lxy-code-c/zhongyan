# -*- coding: utf-8 -*-
"""中言（ZhongYan）统一错误报告。

所有阶段（词法 / 语法 / 语义 / 运行）都用同一种错误格式，方便 IDE 解析与定位：

    出错了：第 3 行 第 5 列 —— 变量“总数”还没有定义
      3 | 打印(总数)
        |      ^^^

    提示：……

机器可读信息保存在 ZyError 的字段里（stage / line / col / message / hint）。
"""

from __future__ import annotations


class ZyError(Exception):
    """中言编译/运行错误基类。"""

    def __init__(self, message, line=0, col=0, stage="编译", hint="", snippet="", length=1):
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col
        self.stage = stage          # 词法 / 语法 / 语义 / 运行
        self.hint = hint
        self.snippet = snippet      # 出错那一行的源码
        self.length = max(1, length)

    # ---- 渲染 ----
    def to_dict(self):
        return {
            "stage": self.stage,
            "line": self.line,
            "col": self.col,
            "length": self.length,
            "message": self.message,
            "hint": self.hint,
        }

    def pretty(self, color=False):
        head = f"{self._c('出错了', '31', color)}："
        where = ""
        if self.line:
            where = f"第 {self.line} 行"
            if self.col:
                where += f" 第 {self.col} 列"
            where = f"{self._c(where, '36', color)} —— "
        text = f"{head}{where}{self.message}"
        lines = [text]
        if self.snippet:
            num = str(self.line)
            lines.append(f"  {num} | {self.snippet}")
            if self.col:
                pad = " " * (len(num) + 4 + self.col - 1)
                lines.append(f"{pad}{'^' * self.length}")
        if self.hint:
            lines.append(f"  {self._c('提示', '33', color)}：{self.hint}")
        return "\n".join(lines)

    @staticmethod
    def _c(text, code, enabled):
        return f"\033[{code}m{text}\033[0m" if enabled else text

    def __str__(self):
        return self.pretty()


class LexError(ZyError):
    def __init__(self, message, line=0, col=0, hint="", snippet=""):
        super().__init__(message, line, col, "词法", hint, snippet)


class ParseError(ZyError):
    def __init__(self, message, line=0, col=0, hint="", snippet="", length=1):
        super().__init__(message, line, col, "语法", hint, snippet, length)


class CheckError(ZyError):
    def __init__(self, message, line=0, col=0, hint="", snippet="", length=1):
        super().__init__(message, line, col, "语义", hint, snippet, length)


class RunError(ZyError):
    def __init__(self, message, line=0, col=0, hint="", snippet="", length=1):
        super().__init__(message, line, col, "运行", hint, snippet, length)


def snippet_of(source, line):
    if not source:
        return ""
    rows = source.splitlines()
    if 1 <= line <= len(rows):
        return rows[line - 1].rstrip()
    return ""
