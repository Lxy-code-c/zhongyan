# -*- coding: utf-8 -*-
"""中言抽象语法树（AST）。

每个节点都带 line / col，方便报错和 IDE 定位。
命名尽量贴近中文语言本身，便于对照 语言规范.md 阅读。
"""

from __future__ import annotations


class Node:
    __slots__ = ("line", "col")
    kind = "节点"

    def where(self):
        return f"{self.line}:{self.col}"


# ---------------- 表达式 ----------------

class Num(Node):
    __slots__ = ("value", "text")
    kind = "数字"

    def __init__(self, value, text, line, col):
        self.value = value
        self.text = text
        self.line = line
        self.col = col


class Text(Node):
    __slots__ = ("value",)
    kind = "文本"

    def __init__(self, value, line, col):
        self.value = value
        self.line = line
        self.col = col


class Bool(Node):
    __slots__ = ("value",)
    kind = "布尔"

    def __init__(self, value, line, col):
        self.value = value
        self.line = line
        self.col = col


class Nothing(Node):
    __slots__ = ()
    kind = "空"

    def __init__(self, line, col):
        self.line = line
        self.col = col


class Name(Node):
    __slots__ = ("name",)
    kind = "变量"

    def __init__(self, name, line, col):
        self.name = name
        self.line = line
        self.col = col


class ListLit(Node):
    __slots__ = ("items",)
    kind = "列表"

    def __init__(self, items, line, col):
        self.items = items
        self.line = line
        self.col = col


class Unary(Node):
    __slots__ = ("op", "operand")
    kind = "一元运算"

    def __init__(self, op, operand, line, col):
        self.op = op
        self.operand = operand
        self.line = line
        self.col = col


class Binary(Node):
    __slots__ = ("op", "left", "right")
    kind = "二元运算"

    def __init__(self, op, left, right, line, col):
        self.op = op
        self.left = left
        self.right = right
        self.line = line
        self.col = col


class Call(Node):
    __slots__ = ("func", "args")
    kind = "调用"

    def __init__(self, func, args, line, col):
        self.func = func
        self.args = args
        self.line = line
        self.col = col


class Index(Node):
    __slots__ = ("target", "index")
    kind = "取下标"

    def __init__(self, target, index, line, col):
        self.target = target
        self.index = index
        self.line = line
        self.col = col


class Slice(Node):
    """切片：列表[起:止]"""
    __slots__ = ("target", "start", "end")
    kind = "切片"

    def __init__(self, target, start, end, line, col):
        self.target = target
        self.start = start
        self.end = end
        self.line = line
        self.col = col


# ---------------- 语句 ----------------

class Program(Node):
    __slots__ = ("body",)
    kind = "程序"

    def __init__(self, body):
        self.body = body
        self.line = 1
        self.col = 1


class VarDecl(Node):
    __slots__ = ("name", "value", "is_global", "hint")
    kind = "设变量"

    def __init__(self, name, value, line, col, is_global=False, hint=None):
        self.name = name
        self.value = value
        self.line = line
        self.col = col
        self.is_global = is_global
        self.hint = hint          # 类型提示：设 名单: 文本 = [] 里的“文本”


class Assign(Node):
    __slots__ = ("target", "value")
    kind = "赋值"

    def __init__(self, target, value, line, col):
        self.target = target      # Name 或 Index
        self.value = value
        self.line = line
        self.col = col


class If(Node):
    __slots__ = ("cond", "then", "orelse")
    kind = "如果"

    def __init__(self, cond, then, orelse, line, col):
        self.cond = cond
        self.then = then          # [stmt]
        self.orelse = orelse      # [stmt] 或 None
        self.line = line
        self.col = col


class While(Node):
    __slots__ = ("cond", "body")
    kind = "当"

    def __init__(self, cond, body, line, col):
        self.cond = cond
        self.body = body
        self.line = line
        self.col = col


class ForRange(Node):
    __slots__ = ("var", "start", "end", "step", "body")
    kind = "循环到"

    def __init__(self, var, start, end, step, body, line, col):
        self.var = var
        self.start = start
        self.end = end
        self.step = step
        self.body = body
        self.line = line
        self.col = col


class ForEach(Node):
    __slots__ = ("var", "iterable", "body")
    kind = "循环遍历"

    def __init__(self, var, iterable, body, line, col):
        self.var = var
        self.iterable = iterable
        self.body = body
        self.line = line
        self.col = col


class FuncDecl(Node):
    __slots__ = ("name", "params", "body")
    kind = "函数"

    def __init__(self, name, params, body, line, col):
        self.name = name
        self.params = params      # [(名字, 行, 列)]
        self.body = body
        self.line = line
        self.col = col


class Return(Node):
    __slots__ = ("value",)
    kind = "返回"

    def __init__(self, value, line, col):
        self.value = value
        self.line = line
        self.col = col


class Break(Node):
    __slots__ = ()
    kind = "跳出"

    def __init__(self, line, col):
        self.line = line
        self.col = col


class Continue(Node):
    __slots__ = ()
    kind = "继续"

    def __init__(self, line, col):
        self.line = line
        self.col = col


class ExprStmt(Node):
    __slots__ = ("expr",)
    kind = "表达式"

    def __init__(self, expr, line, col):
        self.expr = expr
        self.line = line
        self.col = col


class Comment(Node):
    __slots__ = ("text",)
    kind = "注释"

    def __init__(self, text, line, col):
        self.text = text
        self.line = line
        self.col = col
