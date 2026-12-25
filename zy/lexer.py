# -*- coding: utf-8 -*-
"""中言词法分析：把源码切成有位置的记号（Token）。

特点：
* 中文/英文标识符都能用（“总数”“count”“得分2”）
* 中文标点自动兼容：（），；：“”『』
* 中文句号“。”当作语句结尾（等于换行）
* 支持 # 与 // 两种行注释，以及 /* 块注释 */
"""

from __future__ import annotations

import re

from .errors import LexError, snippet_of

# ---- 关键字 ----
KEYWORDS = {
    "设", "如果", "否则", "否则如果", "当", "循环", "从", "到", "步长", "遍历",
    "函数", "返回", "跳出", "继续", "真", "假", "空", "且", "或", "非",
    "并且", "或者", "不", "等于", "不等于", "大于", "小于", "大于等于", "小于等于",
    "全局",
}

# 关键字别名 -> 规范名
ALIAS = {
    "并且": "且",
    "或者": "或",
    "不": "非",
}

# 中文标点 -> 英文标点
PUNCT = {
    "（": "(", "）": ")", "｛": "{", "｝": "}", "，": ",", "；": ";",
    "：": ":", "。": ";", "、": ",",
    "＋": "+", "－": "-", "×": "*", "÷": "/", "＝": "=",
    "＜": "<", "＞": ">", "％": "%",
    "“": '"', "”": '"', "『": '"', "』": '"', "‘": "'", "’": "'",
    "！": "!", "？": "?",
}

OPERATORS = [
    "==", "!=", "<=", ">=", "&&", "||", "**",
    "+", "-", "*", "/", "%", "^", "!", "=", "<", ">",
    "(", ")", "{", "}", "[", "]", ",", ";", ".", ":",
]

# 标识符：Unicode 字母/汉字开头，后面可带数字下划线
IDENT_RE = re.compile(r"[^\W\d]\w*", re.UNICODE)
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


class Token:
    __slots__ = ("kind", "value", "line", "col", "raw")

    def __init__(self, kind, value, line, col, raw=None):
        self.kind = kind      # 数字 / 文本 / 名字 / 关键字 / 符号 / 换行 / 结束
        self.value = value
        self.line = line
        self.col = col
        self.raw = value if raw is None else raw

    def __repr__(self):
        return f"Token({self.kind},{self.value!r},@{self.line}:{self.col})"

    def is_sym(self, *syms):
        return self.kind == "符号" and self.value in syms

    def is_kw(self, *kws):
        return self.kind == "关键字" and self.value in kws


def tokenize(source: str):
    src = source.replace("\r\n", "\n").replace("\r", "\n")
    if src.startswith("\ufeff"):
        src = src[1:]
    # 空字节在 C 后端里会把字符串提前截断，两个后端结果就对不上；这里直接拦下
    if "\0" in src:
        raise LexError("源码里不能有空字节（\\0）", 1, 1,
                       "检查文件是不是被别的程序存成了带空字节的二进制", snippet_of(src, 1))
    tokens = []
    i = 0
    n = len(src)
    line = 1
    col = 1

    def advance(k):
        nonlocal i, line, col
        for _ in range(k):
            if i < n and src[i] == "\n":
                line += 1
                col = 1
            else:
                col += 1
            i += 1

    def err(msg, hint=""):
        raise LexError(msg, line, col, hint, snippet_of(src, line))

    # 记录换行：连续空行只保留一个换行记号，便于语法分析
    def push_newline(ln, cl):
        if tokens and tokens[-1].kind in ("换行",):
            return
        if not tokens:
            return
        tokens.append(Token("换行", "\n", ln, cl))

    while i < n:
        ch = src[i]

        # 空白
        if ch in " \t\u3000":
            advance(1)
            continue

        # 换行
        if ch == "\n":
            push_newline(line, col)
            advance(1)
            continue

        # 注释
        if ch == "#" or (ch == "/" and i + 1 < n and src[i + 1] == "/"):
            while i < n and src[i] != "\n":
                advance(1)
            continue
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            start_line, start_col = line, col
            advance(2)
            closed = False
            while i < n:
                if src[i] == "*" and i + 1 < n and src[i + 1] == "/":
                    advance(2)
                    closed = True
                    break
                advance(1)
            if not closed:
                raise LexError("块注释没有收尾", start_line, start_col,
                               "补一个 */ 结束注释", snippet_of(src, start_line))
            continue

        # 中文引号包裹的文本
        if ch in ("\u201c", "\u201d", "\u300e", "\u300f"):
            start_line, start_col = line, col
            closer = {"\u201c": "\u201d", "\u201d": "\u201c",
                      "\u300e": "\u300f", "\u300f": "\u300e"}[ch]
            advance(1)
            buf = []
            while True:
                if i >= n:
                    raise LexError("引号没有配对", start_line, start_col,
                                   "中文引号要成对：\u201c\u2026\u201d",
                                   snippet_of(src, start_line))
                c = src[i]
                if c == closer:
                    advance(1)
                    break
                if c == "\n":
                    raise LexError("文本内容不能直接换行", start_line, start_col,
                                   "需要换行请写 \\n", snippet_of(src, start_line))
                buf.append(c)
                advance(1)
            tokens.append(Token("文本", "".join(buf), start_line, start_col))
            continue

        # 文本
        if ch in ('"', "'"):
            quote = ch
            start_line, start_col = line, col
            advance(1)
            buf = []
            while True:
                if i >= n:
                    raise LexError("文本没有收尾的引号", start_line, start_col,
                                   '在结尾补一个 " 号', snippet_of(src, start_line))
                c = src[i]
                if c == "\\":
                    advance(1)
                    if i >= n:
                        raise LexError("文本没有收尾的引号", start_line, start_col,
                                       '在结尾补一个 " 号', snippet_of(src, start_line))
                    esc = src[i]
                    if esc == "0":
                        raise LexError("\\0 转义不支持（空字节会把生成的字符串提前截断）", line, col,
                                       "需要空字符请换个写法", snippet_of(src, line))
                    mapping = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'", "r": "\r"}
                    if esc in mapping:
                        buf.append(mapping[esc])
                        advance(1)
                    elif esc == "u":  # \u4e2d 转义
                        hexs = src[i + 1:i + 5]
                        if len(hexs) == 4 and all(h in "0123456789abcdefABCDEF" for h in hexs):
                            buf.append(chr(int(hexs, 16)))
                            advance(5)
                        else:
                            raise LexError("\\u 后面要跟 4 位十六进制数字", line, col,
                                           "例如 \\u4e2d 表示“中”", snippet_of(src, line))
                    else:
                        buf.append(esc)
                        advance(1)
                    continue
                if c == quote:
                    advance(1)
                    break
                if c == "\n":
                    raise LexError("文本内容不能直接换行", start_line, start_col,
                                   "需要换行请写 \\n", snippet_of(src, start_line))
                buf.append(c)
                advance(1)
            tokens.append(Token("文本", "".join(buf), start_line, start_col))
            continue

        # 数字
        m = NUMBER_RE.match(src, i)
        if m and ch.isdigit():
            text = m.group(0)
            advance(len(text))
            if "." in text or "e" in text or "E" in text:
                tokens.append(Token("数字", float(text), line, col - len(text), text))
            else:
                tokens.append(Token("数字", int(text), line, col - len(text), text))
            continue

        # 标识符 / 关键字
        m = IDENT_RE.match(src, i)
        if m:
            word = m.group(0)
            sl, sc = line, col
            advance(len(word))
            word = ALIAS.get(word, word)
            if word in KEYWORDS:
                tokens.append(Token("关键字", word, sl, sc))
            else:
                tokens.append(Token("名字", word, sl, sc))
            continue

        # 中文标点映射
        if ch in PUNCT:
            mapped = PUNCT[ch]
            sl, sc = line, col
            advance(1)
            if mapped == ";":
                push_newline(sl, sc)
            else:
                tokens.append(Token("符号", mapped, sl, sc, ch))
            continue

        # 符号
        for op in OPERATORS:
            if src.startswith(op, i):
                sl, sc = line, col
                advance(len(op))
                tokens.append(Token("符号", op, sl, sc))
                break
        else:
            raise LexError(f"看不懂的字符“{ch}”", line, col,
                           "中言支持中文与英文的字母、数字、下划线和常见运算符", snippet_of(src, line))

    tokens.append(Token("结束", "", line, col))
    return tokens
