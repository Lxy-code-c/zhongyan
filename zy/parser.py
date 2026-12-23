# -*- coding: utf-8 -*-
"""中言语法分析：手写递归下降，输出 AST。

设计原则：宁可多给提示，也不让人猜。
遇到语法不通的地方，错误信息会明确说“这里缺什么、应该写什么”。
"""

from __future__ import annotations

from . import ast_nodes as ast
from .errors import ParseError, snippet_of
from .lexer import tokenize

# 二元运算符优先级（数字越大越先算）
PREC = {
    "或": 1, "||": 1,
    "且": 2, "&&": 2,
    "==": 3, "!=": 3, "等于": 3, "不等于": 3,
    ">": 4, "<": 4, ">=": 4, "<=": 4, "大于": 4, "小于": 4,
    "大于等于": 4, "小于等于": 4,
    "+": 5, "-": 5,
    "*": 6, "/": 6, "%": 6,
    "^": 7, "**": 7,
}

WORD_OPS = {
    "或": "或", "||": "或",
    "且": "且", "&&": "且",
    "等于": "==", "不等于": "!=",
    "大于": ">", "小于": "<", "大于等于": ">=", "小于等于": "<=",
}


class Parser:
    def __init__(self, tokens, source=""):
        self.tokens = tokens
        self.pos = 0
        self.source = source
        self.ate_newline = False   # 刚刚跳过换行了吗（用于判断语句边界）

    # ---------- 基础工具 ----------
    @property
    def cur(self):
        return self.tokens[self.pos]

    def peek(self, k=1):
        idx = min(self.pos + k, len(self.tokens) - 1)
        return self.tokens[idx]

    def advance(self):
        tok = self.cur
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def skip_newlines(self):
        while self.cur.kind == "换行":
            self.advance()
            self.ate_newline = True

    def at_end(self):
        return self.cur.kind == "结束"

    def error(self, msg, hint="", tok=None, length=1):
        tok = tok or self.cur
        shown = "行尾" if tok.kind in ("换行", "结束") else f"“{tok.raw}”"
        raise ParseError(msg, tok.line, tok.col, hint, snippet_of(self.source, tok.line), length)

    def expect_sym(self, sym, hint=""):
        if not self.cur.is_sym(sym):
            got = "行尾" if self.cur.kind in ("换行", "结束") else f"“{self.cur.raw}”"
            raise ParseError(
                f"缺少“{sym}”，这里应该补上",
                self.cur.line, self.cur.col, hint, snippet_of(self.source, self.cur.line))
        return self.advance()

    def describe(self, tok):
        if tok.kind in ("换行", "结束"):
            return "行尾"
        return f"“{tok.raw}”"

    # ---------- 程序 ----------
    def parse_program(self):
        body = self.parse_statements(top=True)
        if not self.at_end():
            self.error("这里有写不进去的内容", "检查是不是多了一个括号或关键字")
        return ast.Program(body)

    def parse_statements(self, top=False):
        body = []
        while True:
            self.skip_newlines()
            if self.at_end():
                break
            if not top and self.cur.is_sym("}"):
                break
            if not top and self.cur.is_sym("{"):
                self.error("这里不该出现“{”", "左花括号要跟在 如果 / 当 / 循环 / 函数 后面")
            self.ate_newline = False
            body.append(self.parse_statement())
            self.end_statement()
        return body

    def end_statement(self):
        """语句之间必须有换行 / 分号 / 右花括号 / 文件结尾。"""
        if self.cur.kind == "换行":
            self.advance()
            self.ate_newline = True
            return
        if self.ate_newline:
            self.ate_newline = False
            return
        if self.cur.kind == "结束" or self.cur.is_sym("}"):
            return
        self.error(
            f"{self.describe(self.cur)}前面少了换行",
            "一条语句写完了要换行，或者用分号 ； 隔开")

    def parse_block(self, opener="块"):
        if not self.cur.is_sym("{"):
            raise ParseError(
                f"{opener}后面要用花括号 {{ }} 包住要做的事",
                self.cur.line, self.cur.col,
                "例如：如果 成绩 >= 60 { 打印(\"及格了\") }",
                snippet_of(self.source, self.cur.line))
        self.advance()
        body = self.parse_statements()
        self.expect_sym("}", "花括号要成对出现，检查是不是少了 }")
        return body

    # ---------- 语句 ----------
    def parse_statement(self):
        tok = self.cur
        if tok.kind == "关键字":
            kw = tok.value
            if kw in ("设", "全局"):
                return self.parse_vardecl()
            if kw == "如果":
                return self.parse_if()
            if kw == "当":
                return self.parse_while()
            if kw == "循环":
                return self.parse_for()
            if kw == "函数":
                return self.parse_func()
            if kw == "返回":
                return self.parse_return()
            if kw == "跳出":
                self.advance()
                return ast.Break(tok.line, tok.col)
            if kw == "继续":
                self.advance()
                return ast.Continue(tok.line, tok.col)
            if kw in ("否则", "否则如果"):
                self.error("“否则”前面必须有一个“如果”", "检查是不是多写了一个 }")
        # 赋值 / 表达式
        return self.parse_assign_or_expr()

    def parse_vardecl(self):
        tok = self.advance()               # 设 / 全局
        is_global = tok.value == "全局"
        if is_global:
            if not self.cur.is_kw("设"):
                self.error("“全局”后面要跟“设”，写成：全局 设 总人数 = 0",
                           "例如：全局 设 记录 = []")
            self.advance()
        if self.cur.kind != "名字":
            self.error("“设”后面要跟一个名字", "例如：设 年龄 = 12")
        name_tok = self.advance()
        hint = None
        if self.cur.is_sym(":"):
            self.advance()
            self.skip_newlines()
            if self.cur.kind != "名字":
                self.error("冒号后面要写类型", "可写：整数 / 小数 / 文本 / 布尔，例如：设 名单: 文本 = []")
            hint = self.advance().value
            if hint not in ("整数", "小数", "文本", "布尔"):
                raise ParseError(f"没有“{hint}”这个类型", name_tok.line, name_tok.col,
                                 "可用类型：整数 / 小数 / 文本 / 布尔",
                                 snippet_of(self.source, name_tok.line))
        value = None
        if self.cur.is_sym("="):
            self.advance()
            value = self.parse_expression()
        return ast.VarDecl(name_tok.value, value, tok.line, tok.col, is_global, hint)

    def parse_if(self):
        tok = self.advance()
        cond = self.parse_expression()
        then = self.parse_block("“如果”")
        self.skip_newlines()
        orelse = None
        if self.cur.is_kw("否则如果"):
            orelse = [self.parse_if_from_else()]
        elif self.cur.is_kw("否则"):
            etok = self.advance()
            self.skip_newlines()
            orelse = self.parse_block("“否则”")
            self.skip_newlines()
        return ast.If(cond, then, orelse, tok.line, tok.col)

    def parse_if_from_else(self):
        """把 否则如果 变成嵌套的 如果（不消耗额外的换行）。"""
        tok = self.advance()               # 否则如果
        cond = self.parse_expression()
        then = self.parse_block("“否则如果”")
        self.skip_newlines()
        orelse = None
        if self.cur.is_kw("否则如果"):
            orelse = [self.parse_if_from_else()]
        elif self.cur.is_kw("否则"):
            self.advance()
            self.skip_newlines()
            orelse = self.parse_block("“否则”")
            self.skip_newlines()
        return ast.If(cond, then, orelse, tok.line, tok.col)

    def parse_while(self):
        tok = self.advance()
        cond = self.parse_expression()
        body = self.parse_block("“当”")
        return ast.While(cond, body, tok.line, tok.col)

    def parse_for(self):
        tok = self.advance()
        if self.cur.kind != "名字":
            self.error("“循环”后面要跟一个变量名", "例如：循环 i 从 1 到 10 { ... }")
        var_tok = self.advance()
        self.skip_newlines()
        if self.cur.is_kw("从"):
            self.advance()
            start = self.parse_expression()
            if not self.cur.is_kw("到"):
                self.error("“从 … 到 …”少了“到”", "例如：循环 i 从 1 到 10 { ... }")
            self.advance()
            end = self.parse_expression()
            step = None
            if self.cur.is_kw("步长"):
                self.advance()
                step = self.parse_expression()
            body = self.parse_block("“循环”")
            return ast.ForRange(var_tok.value, start, end, step, body, tok.line, tok.col)
        if self.cur.is_kw("遍历"):
            self.advance()
            iterable = self.parse_expression()
            body = self.parse_block("“循环”")
            return ast.ForEach(var_tok.value, iterable, body, tok.line, tok.col)
        self.error("“循环”有两种写法：循环 i 从 1 到 10 { } 或者 循环 x 遍历 列表 { }",
                   "补上“从”或者“遍历”")

    def parse_func(self):
        tok = self.advance()
        if self.cur.kind != "名字":
            self.error("“函数”后面要跟函数名", "例如：函数 打招呼(名字) { 打印(名字) }")
        name_tok = self.advance()
        self.expect_sym("(", "函数名后面紧跟圆括号，里面写参数")
        params = []
        self.skip_newlines()
        if not self.cur.is_sym(")"):
            while True:
                self.skip_newlines()
                if self.cur.kind != "名字":
                    self.error("参数位置要写一个名字", "参数之间用逗号隔开，例如 (甲, 乙)")
                p = self.advance()
                params.append((p.value, p.line, p.col))
                self.skip_newlines()
                if self.cur.is_sym(","):
                    self.advance()
                    continue
                break
        self.skip_newlines()
        self.expect_sym(")", "参数列表要用 ) 收尾")
        body = self.parse_block(f"函数“{name_tok.value}”")
        return ast.FuncDecl(name_tok.value, params, body, tok.line, tok.col)

    def parse_return(self):
        tok = self.advance()
        if self.cur.kind in ("换行", "结束") or self.cur.is_sym("}"):
            return ast.Return(None, tok.line, tok.col)
        value = self.parse_expression()
        return ast.Return(value, tok.line, tok.col)

    def parse_assign_or_expr(self):
        tok = self.cur
        expr = self.parse_expression()
        if self.cur.is_sym("="):
            eq = self.advance()
            if not isinstance(expr, (ast.Name, ast.Index)):
                raise ParseError("等号左边只能是变量或者列表的某一格",
                                 eq.line, eq.col,
                                 "例如：总数 = 总数 + 1 或者 名单[0] = \"小明\"",
                                 snippet_of(self.source, eq.line))
            value = self.parse_expression()
            return ast.Assign(expr, value, tok.line, tok.col)
        return ast.ExprStmt(expr, tok.line, tok.col)

    # ---------- 表达式 ----------
    def parse_expression(self, min_prec=1):
        left = self.parse_unary()
        while True:
            tok = self.cur
            op = None
            if tok.kind == "符号" and tok.value in PREC:
                op = WORD_OPS.get(tok.value, tok.value)
            elif tok.kind == "关键字" and tok.value in PREC:
                op = WORD_OPS.get(tok.value, tok.value)
            if op is None:
                break
            prec = PREC.get(tok.value)
            if prec is None or prec < min_prec:
                break
            self.advance()
            self.skip_newlines()
            # 幂运算右结合
            next_min = prec if op in ("^",) else prec + 1
            right = self.parse_expression(next_min)
            left = ast.Binary(op, left, right, tok.line, tok.col)
        return left

    def parse_unary(self):
        tok = self.cur
        if tok.kind == "符号" and tok.value == "-":
            self.advance()
            return ast.Unary("-", self.parse_unary(), tok.line, tok.col)
        if tok.kind == "符号" and tok.value == "+":
            self.advance()
            return self.parse_unary()
        if (tok.kind == "符号" and tok.value == "!") or (tok.kind == "关键字" and tok.value == "非"):
            self.advance()
            return ast.Unary("非", self.parse_unary(), tok.line, tok.col)
        return self.parse_postfix()

    def parse_postfix(self):
        expr = self.parse_primary()
        while True:
            if self.cur.is_sym("("):
                tok = self.advance()
                args = []
                self.skip_newlines()
                if not self.cur.is_sym(")"):
                    while True:
                        self.skip_newlines()
                        args.append(self.parse_expression())
                        self.skip_newlines()
                        if self.cur.is_sym(","):
                            self.advance()
                            continue
                        break
                self.skip_newlines()
                self.expect_sym(")", "调用的参数列表要用 ) 收尾")
                expr = ast.Call(expr, args, tok.line, tok.col)
                continue
            if self.cur.is_sym("["):
                tok = self.advance()
                self.skip_newlines()
                start = None
                if not self.cur.is_sym("]") and not self.cur.is_sym(":"):
                    start = self.parse_expression()
                self.skip_newlines()
                if self.cur.is_sym(":"):
                    self.advance()
                    self.skip_newlines()
                    end = None
                    if not self.cur.is_sym("]"):
                        end = self.parse_expression()
                    self.skip_newlines()
                    self.expect_sym("]", "切片要用 ] 收尾")
                    expr = ast.Slice(expr, start, end, tok.line, tok.col)
                    continue
                self.expect_sym("]", "下标要用 ] 收尾，例如 名单[0]")
                expr = ast.Index(expr, start, tok.line, tok.col)
                continue
            break
        return expr

    def parse_primary(self):
        tok = self.cur
        if tok.kind == "数字":
            self.advance()
            return ast.Num(tok.value, tok.raw, tok.line, tok.col)
        if tok.kind == "文本":
            self.advance()
            return ast.Text(tok.value, tok.line, tok.col)
        if tok.kind == "名字":
            self.advance()
            return ast.Name(tok.value, tok.line, tok.col)
        if tok.kind == "关键字":
            if tok.value == "真":
                self.advance()
                return ast.Bool(True, tok.line, tok.col)
            if tok.value == "假":
                self.advance()
                return ast.Bool(False, tok.line, tok.col)
            if tok.value == "空":
                self.advance()
                return ast.Nothing(tok.line, tok.col)
            self.error(f"“{tok.value}”不能出现在这里",
                       "它是个关键字，不能当表达式用")
        if tok.is_sym("("):
            self.advance()
            self.skip_newlines()
            expr = self.parse_expression()
            self.skip_newlines()
            self.expect_sym(")", "左括号要有右括号配对")
            return expr
        if tok.is_sym("["):
            self.advance()
            items = []
            self.skip_newlines()
            if not self.cur.is_sym("]"):
                while True:
                    self.skip_newlines()
                    items.append(self.parse_expression())
                    self.skip_newlines()
                    if self.cur.is_sym(","):
                        self.advance()
                        continue
                    break
            self.skip_newlines()
            self.expect_sym("]", "列表要用 ] 收尾")
            return ast.ListLit(items, tok.line, tok.col)
        if tok.kind in ("换行", "结束"):
            raise ParseError("这一行还没写完", tok.line, tok.col,
                             "检查是否漏了右括号、或者运算符后面没写内容",
                             snippet_of(self.source, tok.line))
        self.error(f"这里看不懂：{self.describe(tok)}",
                   "标点用中文或英文都可以，但括号要配对")


def parse(source: str):
    return Parser(tokenize(source), source).parse_program()
