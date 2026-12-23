# -*- coding: utf-8 -*-
"""中言 x86-64 汇编后端（AT&T 语法，Linux / Windows-mingw 通用）。

这是一条“不走 C 语言”的路：把语法树直接翻成汇编指令，
再用 gcc 把 .s 汇编链接成可执行文件。适合看“程序在机器上到底被翻译成了什么”。

支持范围（故意做得小而确定）：
    整数、布尔、文本（字面量与变量）、函数、如果/否则、当、循环到、
    跳出/继续、打印、加减乘除取余、比较、且/或/非、返回

超出范围的东西（列表、小数运算、输入、字符串拼接……）会明确提示改用 C 后端。
"""

from __future__ import annotations

from . import ast_nodes as ast
from .errors import CheckError, snippet_of


class AsmGenerator:
    def __init__(self, program, result, source=""):
        self.program = program
        self.result = result
        self.source = source
        self.code = []
        self.rodata = []
        self.strings = {}
        self.label_n = 0
        self.depth = 0
        self.locals = {}
        self.frame = 0
        self.funcs = {}
        self.globals = {}
        self.in_func = False

    # ---------- 基础 ----------
    def emit(self, line=""):
        self.code.append(("    " + line) if line else "")

    def label(self, hint="L"):
        self.label_n += 1
        return f".L{hint}{self.label_n}"

    def call(self, target):
        """调用前保证栈指针对齐到 16 字节（System V ABI 要求）。"""
        pad = self.depth % 2
        if pad:
            self.emit("subq $8, %rsp")
        self.emit(f"call {target}")
        if pad:
            self.emit("addq $8, %rsp")

    def push(self, reg="%rax"):
        self.emit(f"pushq {reg}")
        self.depth += 1

    def pop(self, reg="%rax"):
        self.emit(f"popq {reg}")
        self.depth -= 1

    def fail(self, message, node, hint=""):
        raise CheckError(message, getattr(node, "line", 0), getattr(node, "col", 0), hint,
                         snippet_of(self.source, getattr(node, "line", 0)))

    def unsupported(self, what, node):
        self.fail(f"汇编后端还不支持{what}", node,
                  "汇编后端只覆盖 整数/布尔/文本 的基础语法；"
                  "完整功能请用 C 后端：zyc build 程序.zy（默认就是 C 后端）")

    def string_const(self, text):
        if text in self.strings:
            return self.strings[text]
        label = f".Lstr{len(self.strings) + 1}"
        self.strings[text] = label
        data = text.encode("utf-8") + b"\0"
        self.rodata.append((label, data))
        return label

    # ---------- 变量 ----------
    def slot(self, name, node):
        if name in self.locals:
            return f"-{self.locals[name]}(%rbp)"
        if name in self.globals:
            return f"{self.globals[name]}(%rip)"
        self.fail(f"变量“{name}”还没有定义", node)

    def collect_names(self, body, acc):
        for node in body:
            if isinstance(node, (ast.VarDecl,)):
                acc.append(node.name)
            elif isinstance(node, ast.ForRange):
                acc.append(node.var)
                self.collect_names(node.body, acc)
            elif isinstance(node, ast.ForEach):
                acc.append(node.var)
                self.collect_names(node.body, acc)
            elif isinstance(node, ast.If):
                self.collect_names(node.then, acc)
                if node.orelse:
                    self.collect_names(node.orelse, acc)
            elif isinstance(node, (ast.While, ast.FuncDecl)):
                self.collect_names(node.body, acc)

    # ---------- 表达式 ----------
    def expr(self, node):
        cls = type(node).__name__
        method = getattr(self, "expr_" + cls, None)
        if method is None:
            self.unsupported(f"这种表达式（{cls}）", node)
        method(node)

    def expr_Num(self, node):
        if isinstance(node.value, float):
            self.unsupported("小数", node)
        self.emit(f"movq ${node.value}, %rax")

    def expr_Bool(self, node):
        self.emit(f"movq ${1 if node.value else 0}, %rax")

    def expr_Text(self, node):
        label = self.string_const(node.value)
        self.emit(f"leaq {label}(%rip), %rax")

    def expr_Name(self, node):
        self.emit(f"movq {self.slot(node.name, node)}, %rax")

    def expr_Nothing(self, node):
        self.emit("xorq %rax, %rax")

    def expr_ListLit(self, node):
        self.unsupported("列表", node)

    def expr_Index(self, node):
        self.unsupported("下标取值", node)

    def expr_Slice(self, node):
        self.unsupported("切片", node)

    def expr_Unary(self, node):
        if node.op == "非":
            self.expr(node.operand)
            self.emit("cmpq $0, %rax")
            self.emit("sete %al")
            self.emit("movzbq %al, %rax")
            return
        self.expr(node.operand)
        self.emit("negq %rax")

    def expr_Binary(self, node):
        op = node.op
        if op in ("且", "或"):
            end = self.label("logic")
            self.expr(node.left)
            self.emit("cmpq $0, %rax")
            if op == "且":
                self.emit(f"je {end}_假")
                self.expr(node.right)
                self.emit("cmpq $0, %rax")
                self.emit("setne %al")
                self.emit("movzbq %al, %rax")
                self.emit(f"jmp {end}_完")
                self.emit(f"{end}_假:")
                self.emit("xorq %rax, %rax")
                self.emit(f"{end}_完:")
            else:
                self.emit(f"jne {end}_真")
                self.expr(node.right)
                self.emit("cmpq $0, %rax")
                self.emit("setne %al")
                self.emit("movzbq %al, %rax")
                self.emit(f"jmp {end}_完")
                self.emit(f"{end}_真:")
                self.emit("movq $1, %rax")
                self.emit(f"{end}_完:")
            return

        lt = self.result.type_of(node.left)
        rt = self.result.type_of(node.right)
        if lt == "文本" or rt == "文本":
            if op in ("+",):
                self.unsupported("文本拼接", node)
            if op in ("==", "!=", "<", ">", "<=", ">="):
                self.unsupported("文本比较", node)
            self.unsupported("文本运算", node)
        if lt == "小数" or rt == "小数":
            self.unsupported("小数运算", node)

        self.expr(node.left)
        self.push()
        self.expr(node.right)
        self.emit("movq %rax, %rcx")
        self.pop("%rax")

        if op == "+":
            self.emit("addq %rcx, %rax")
        elif op == "-":
            self.emit("subq %rcx, %rax")
        elif op == "*":
            self.emit("imulq %rcx, %rax")
        elif op in ("/", "%"):
            ok = self.label("div")
            self.emit("cmpq $0, %rcx")
            self.emit(f"jne {ok}")
            self.emit(f"leaq {self.string_const('不能除以 0')}(%rip), %rdi")
            self.call("zy_fail")
            self.emit(f"{ok}:")
            self.emit("cqto")
            self.emit("idivq %rcx")
            if op == "%":
                self.emit("movq %rdx, %rax")
        elif op in ("==", "!=", "<", ">", "<=", ">="):
            self.emit("cmpq %rcx, %rax")
            cc = {"==": "e", "!=": "ne", "<": "l", ">": "g", "<=": "le", ">=": "ge"}[op]
            self.emit(f"set{cc} %al")
            self.emit("movzbq %al, %rax")
        elif op == "^":
            self.unsupported("乘方运算", node)
        else:
            self.unsupported(f"运算符“{op}”", node)

    def expr_Call(self, node):
        if not isinstance(node.func, ast.Name):
            self.unsupported("复杂调用", node)
        name = node.func.name
        from .builtins import resolve
        if resolve(name) is not None:
            self.unsupported(f"内置函数“{name}”（在表达式里）", node)
        label = self.funcs.get(name)
        if label is None:
            self.fail(f"找不到函数“{name}”", node)
        regs = ["%rdi", "%rsi", "%rdx", "%rcx", "%r8", "%r9"]
        if len(node.args) > 6:
            self.unsupported("超过 6 个参数的函数调用", node)
        for arg in node.args:
            self.expr(arg)
            self.push()
        for i in range(len(node.args) - 1, -1, -1):
            self.pop(regs[i])
        self.call(label)

    # ---------- 真值判断 ----------
    def truth_jump_false(self, node, label):
        self.expr(node)
        self.emit("cmpq $0, %rax")
        self.emit(f"je {label}")

    # ---------- 语句 ----------
    def gen_block(self, body):
        for stmt in body:
            self.gen_stmt(stmt)

    def gen_stmt(self, node):
        cls = type(node).__name__
        method = getattr(self, "stmt_" + cls, None)
        if method is None:
            self.unsupported(f"这种语句（{cls}）", node)
        method(node)

    def stmt_Comment(self, node):
        self.emit(f"# {node.text}")

    def stmt_VarDecl(self, node):
        if node.value is not None:
            self.expr(node.value)
        else:
            self.emit("xorq %rax, %rax")
        name = self.slot(node.name, node)
        self.emit(f"movq %rax, {name}")

    def stmt_Assign(self, node):
        if not isinstance(node.target, ast.Name):
            self.unsupported("列表下标赋值", node)
        self.expr(node.value)
        self.emit(f"movq %rax, {self.slot(node.target.name, node)}")

    def stmt_ExprStmt(self, node):
        expr = node.expr
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
            from .builtins import resolve
            builtin = resolve(expr.func.name)
            if builtin is not None and builtin.name in ("打印", "输出", "不换行打印"):
                self.print_call(expr, newline=builtin.name != "不换行打印")
                return
            if builtin is not None:
                self.unsupported(f"内置函数“{builtin.name}”", node)
            self.expr(expr)
            return
        self.unsupported("这种表达式语句", node)

    def print_call(self, node, newline=True):
        for arg in node.args:
            ty = self.result.type_of(arg)
            if ty == "文本":
                self.expr(arg)
                self.emit("movq %rax, %rsi")
                self.emit(f"leaq {self.string_const('%s')}(%rip), %rdi")
                self.emit("xorl %eax, %eax")
                self.call("printf@PLT")
            elif ty == "布尔":
                self.expr(arg)
                true_l = self.string_const("真")
                false_l = self.string_const("假")
                self.emit("cmpq $0, %rax")
                self.emit(f"leaq {false_l}(%rip), %rsi")
                self.emit(f"je 1f")
                self.emit(f"leaq {true_l}(%rip), %rsi")
                self.emit("1:")
                self.emit(f"leaq {self.string_const('%s')}(%rip), %rdi")
                self.emit("xorl %eax, %eax")
                self.call("printf@PLT")
            elif ty == "整数":
                self.expr(arg)
                self.emit("movq %rax, %rsi")
                self.emit(f"leaq {self.string_const('%lld')}(%rip), %rdi")
                self.emit("xorl %eax, %eax")
                self.call("printf@PLT")
            else:
                self.unsupported(f"打印“{ty}”类型的值", node)
        if newline and not node.args:
            self.emit(f"leaq {self.string_const('')}(%rip), %rdi")
            self.call("puts@PLT")
        elif newline:
            self.emit(f"leaq {self.string_const('')}(%rip), %rdi")
            self.call("puts@PLT")

    def stmt_If(self, node):
        else_l = self.label("else")
        end_l = self.label("endif")
        self.truth_jump_false(node.cond, else_l)
        self.gen_block(node.then)
        if node.orelse:
            self.emit(f"jmp {end_l}")
            self.emit(f"{else_l}:")
            self.gen_block(node.orelse)
            self.emit(f"{end_l}:")
        else:
            self.emit(f"{else_l}:")

    def stmt_While(self, node):
        top = self.label("while")
        end = self.label("endwhile")
        self.emit(f"{top}:")
        self.truth_jump_false(node.cond, end)
        self.gen_block(node.body)
        self.emit(f"jmp {top}")
        self.emit(f"{end}:")

    def stmt_ForRange(self, node):
        from .builtins import resolve  # noqa: F401
        step = 1
        if node.step is not None:
            step = self.const_int(node.step)
            if step is None:
                self.unsupported("不是整数常量的步长", node)
            if step == 0:
                self.fail("步长不能是 0", node)
        self.expr(node.start)
        self.emit(f"movq %rax, {self.slot(node.var, node)}")
        top = self.label("for")
        end = self.label("endfor")
        self.emit(f"{top}:")
        self.expr(node.end)
        self.emit("movq %rax, %rcx")
        self.emit(f"cmpq %rcx, {self.slot(node.var, node)}")
        self.emit(f"{'jge' if step > 0 else 'jle'} {end}")
        self.gen_block(node.body)
        self.emit(f"addq ${step}, {self.slot(node.var, node)}")
        self.emit(f"jmp {top}")
        self.emit(f"{end}:")

    def is_simple_int(self, node):
        return isinstance(node, ast.Num) and isinstance(node.value, int)

    def const_int(self, node):
        """能当成整数常量的就返回 int，否则返回 None（支持 -2 这种写法）。"""
        if isinstance(node, ast.Num) and isinstance(node.value, int):
            return int(node.value)
        if isinstance(node, ast.Unary) and node.op == "-":
            inner = self.const_int(node.operand)
            if inner is not None:
                return -inner
        return None

    def stmt_ForEach(self, node):
        self.unsupported("遍历循环", node)

    def stmt_Return(self, node):
        if node.value is not None:
            self.expr(node.value)
        else:
            self.emit("xorq %rax, %rax")
        self.emit("leave")
        self.emit("ret")

    def stmt_Break(self, node):
        self.unsupported("跳出（汇编后端暂未支持）", node)

    def stmt_Continue(self, node):
        self.unsupported("继续（汇编后端暂未支持）", node)

    # ---------- 函数 ----------
    def gen_function(self, decl):
        label = self.funcs[decl.name]
        sig = self.result.sigs[decl.name]
        for ty in sig.params:
            if ty == "小数":
                self.unsupported("小数参数（汇编后端只做整数）", decl)
        names = []
        for (p, _, _) in decl.params:
            names.append(p)
        self.collect_names(decl.body, names)
        seen = []
        for n in names:
            if n not in seen:
                seen.append(n)
        self.locals = {}
        offset = 8
        for n in seen:
            self.locals[n] = offset
            offset += 8
        self.frame = ((offset - 8) // 16 + 1) * 16
        self.emit(f"# 函数 {decl.name}")
        self.emit(f"{label}:")
        self.emit("pushq %rbp")
        self.emit("movq %rsp, %rbp")
        self.emit(f"subq ${self.frame}, %rsp")
        regs = ["%rdi", "%rsi", "%rdx", "%rcx", "%r8", "%r9"]
        for i, (p, _, _) in enumerate(decl.params):
            self.emit(f"movq {regs[i]}, -{self.locals[p]}(%rbp)")
        self.gen_block(decl.body)
        self.emit("xorq %rax, %rax")
        self.emit("leave")
        self.emit("ret")
        self.emit("")

    # ---------- 整体 ----------
    def generate(self):
        # 函数标签
        for name in self.result.sigs:
            self.funcs[name] = "zyf_" + str(len(self.funcs) + 1)
        # 全局变量
        for node in self.program.body:
            if isinstance(node, ast.VarDecl):
                self.globals[node.name] = "zyg_" + str(len(self.globals) + 1)

        head = self.code
        func_code = []
        self.emit("# 由 中言 编译器（汇编后端）自动生成")
        self.emit(".text")
        self.emit("")

        # zy_fail：打印错误并退出
        self.emit("zy_fail:")
        self.emit("pushq %rbp")
        self.emit("movq %rsp, %rbp")
        self.emit("movq %rdi, %rsi")
        err_fmt = self.string_const("运行出错：%s\n")
        self.emit(f"leaq {err_fmt}(%rip), %rdi")
        self.emit("xorl %eax, %eax")
        self.call("printf@PLT")
        self.emit("movl $1, %edi")
        self.emit("call exit@PLT")
        self.emit("")

        # 函数体
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                self.gen_function(node)

        # main
        names = []
        self.collect_names([n for n in self.program.body if not isinstance(n, ast.FuncDecl)], names)
        seen = []
        for n in names:
            if n not in self.globals and n not in seen:
                seen.append(n)
        self.locals = {}
        offset = 8
        for n in seen:
            self.locals[n] = offset
            offset += 8
        self.frame = ((offset - 8) // 16 + 1) * 16
        self.emit(".globl main")
        self.emit("main:")
        self.emit("pushq %rbp")
        self.emit("movq %rsp, %rbp")
        self.emit(f"subq ${self.frame}, %rsp")
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                continue
            self.gen_stmt(node)
        self.emit("xorl %eax, %eax")
        self.emit("leave")
        self.emit("ret")
        self.emit("")

        out = list(self.code)
        out.append(".data")
        if self.globals:
            out.append("# 全局变量")
            for name, label in self.globals.items():
                out.append(f"{label}:")
                out.append("    .quad 0")
        out.append(".section .rodata")
        for label, data in self.rodata:
            out.append(f"{label}:")
            chunks = [", ".join(str(b) for b in data[i:i + 16]) for i in range(0, len(data), 16)]
            for chunk in chunks:
                out.append(f"    .byte {chunk}")
        out.append("")
        return "\n".join(out)
