# -*- coding: utf-8 -*-
"""中言 C 代码生成器（后端之一）。

思路：把中文程序翻成一份干净的 C99 源码，再交给 gcc / mingw-w64 编译成 exe。
生成出来的 C 是可读的——IDE 里“查看生成的 C 代码”看到的就是它。

约定：
* 整数 → long long，小数 → double，文本 → char*，列表 → zy_list*
* 列表用堆上的 zy_list*，所以两个变量指向同一个列表时，行为跟解释器一致
* 中文标识符统一换成 v1 / v2 这样的名字（编译器兼容性最稳），顶部会附注释对照表
"""

from __future__ import annotations

from . import ast_nodes as ast
from .errors import CheckError, snippet_of

from .runtime_c import RUNTIME



def c_string_literal(text):
    out = ['"']
    for ch in text:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 32:
            out.append("\\%03o" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


C_TYPE = {"整数": "zy_int", "布尔": "zy_int", "小数": "double", "文本": "zy_str"}
KIND = {"整数": 1, "布尔": 1, "小数": 2, "文本": 3}
ZERO = {"整数": "0", "布尔": "0", "小数": "0.0", "文本": 'zy_str_dup("")'}

STATEMENT_BUILTINS = {"打印", "输出", "不换行打印", "追加", "删除", "排序", "反转",
                      "随机打乱", "退出"}


class CCGenerator:
    def __init__(self, program, result, source=""):
        self.at_file_scope = True
        self.program = program
        self.result = result
        self.source = source
        self.body = []
        self.indent = 0
        self.scopes = []
        self.block_depth = 0
        self.globals_map = {}
        self.func_names = {}
        self.name_counter = 0
        self.temp_counter = 0
        self.notes = []

    # ---------- 工具 ----------
    def emit(self, line=""):
        self.body.append("    " * self.indent + line)

    def new_name(self, prefix="v"):
        self.name_counter += 1
        return f"{prefix}{self.name_counter}"

    def new_temp(self):
        self.temp_counter += 1
        return f"t{self.temp_counter}"

    def fail(self, message, node, hint=""):
        raise CheckError(message, node.line, node.col, hint,
                         snippet_of(self.source, node.line))

    def ty(self, node):
        return self.result.type_of(node)

    def ctype(self, ty, node):
        if ty in C_TYPE:
            return C_TYPE[ty]
        if isinstance(ty, str) and ty.startswith("列表<"):
            return "zy_list*"
        if ty == "空":
            return "void"
        if ty == "任意":
            self.fail(
                "编译成 exe 时，这里必须能确定类型，但现在判断不出来",
                node,
                "给变量一个初值（例如 设 总数 = 0），或者让“返回”的值类型一致")
        self.fail(f"类型“{ty}”暂时不能编译成 exe", node,
                  "编译到 exe 支持 整数 / 小数 / 文本 / 布尔 / 列表，可以先用“运行”看效果")

    def kind(self, ty, node):
        elem = self.elem_ty(ty)
        if elem not in KIND:
            self.fail("列表里装的东西类型不确定，编译成 exe 时判断不出来", node,
                      "给列表一个初值，或者显式声明：设 名单: 文本 = []")
        return KIND[elem]

    @staticmethod
    def elem_ty(ty):
        if isinstance(ty, str) and ty.startswith("列表<") and ty.endswith(">"):
            return ty[3:-1]
        return None

    def lookup(self, name, node):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name in self.globals_map:
            ty, cname = self.globals_map[name]
            return cname, ty
        self.fail(f"内部错误：变量“{name}”没有对应的 C 变量", node)

    def declare(self, name, ty, node):
        cname = self.new_name()
        self.scopes[-1][name] = (cname, ty)
        return cname

    def push(self):
        self.scopes.append({})
        self.block_depth += 1

    def pop(self):
        self.scopes.pop()
        self.block_depth -= 1

    # ---------- 文本/真值/取值 ----------
    def to_text(self, node):
        ty = self.ty(node)
        code = self.expr(node)
        if ty == "文本":
            return code
        if ty in ("整数",):
            return f"zy_fmt_int({code})"
        if ty == "布尔":
            return f"zy_fmt_bool({code})"
        if ty == "小数":
            return f"zy_fmt_num({code})"
        if self.elem_ty(ty) is not None:
            return f"zy_list_text({code})"
        if ty in ("空", "任意", None):
            # 解释器把“空”打印成“空”，C 后端必须一样
            return 'zy_str_dup("空")'
        self.fail("这个值没法变成文本", node,
                  "打印/拼接只支持 整数、小数、文本、布尔、列表")

    def truth(self, node):
        ty = self.ty(node)
        if ty in ("空", None):
            return "0"          # 空值当条件，永远是假（和解释器一致）
        code = self.expr(node)
        if ty == "文本":
            return f"({code} != NULL && {code}[0] != 0)"
        if ty == "小数":
            return f"({code} != 0.0)"
        if self.elem_ty(ty) is not None:
            return f"({code} != NULL && {code}->len > 0)"
        return f"({code} != 0)"

    def num_operand(self, node, want_double):
        ty = self.ty(node)
        code = self.expr(node)
        if want_double and ty != "小数":
            return f"(double)({code})"
        if not want_double and ty == "小数":
            return f"(zy_int)({code})"
        return code

    # ---------- 表达式 ----------
    def expr(self, node):
        cls = type(node).__name__
        method = getattr(self, "expr_" + cls, None)
        if method is None:
            self.fail(f"内部错误：不支持的表达式 {cls}", node)
        return method(node)

    def expr_Num(self, node):
        if isinstance(node.value, int):
            return str(node.value)
        text = repr(float(node.value))
        return text

    def expr_Text(self, node):
        return c_string_literal(node.value)

    def expr_Bool(self, node):
        return "1" if node.value else "0"

    def expr_Nothing(self, node):
        return "0"

    def expr_Name(self, node):
        cname, _ = self.lookup(node.name, node)
        return cname

    def expr_ListLit(self, node):
        if not node.items:
            # 空列表：靠声明类型决定容器种类
            ty = self.ty(node)
            k = self.kind(ty, node)
            kind_param = {1: "1", 2: "2", 3: "3"}[k]
            return f"zy_list_new({kind_param})"
        elem = self.elem_ty(self.ty(node)) or self.ty(node.items[0])
        k = KIND.get(elem)
        if k is None:
            self.fail("列表里的元素类型不一致，编译成 exe 时判断不出来", node,
                      "让列表里装同一种东西：全是数字、全是文本，或者全是真假")
        parts = []
        for item in node.items:
            if k == 1:
                parts.append(self.num_operand(item, False))
            elif k == 2:
                parts.append(self.num_operand(item, True))
            else:
                parts.append(self.to_text(item) if self.ty(item) != "文本" else self.expr(item))
        fn = {1: "zy_list_lit_int", 2: "zy_list_lit_num", 3: "zy_list_lit_str"}[k]
        return f"{fn}({len(parts)}, {', '.join(parts)})" if parts else f"{fn}(0)"

    def expr_Unary(self, node):
        if node.op == "非":
            return f"(!{self.truth(node.operand)})"
        ty = self.ty(node)
        code = self.expr(node.operand)
        return f"(-({code}))" if ty != "小数" else f"(-({code}))"

    def expr_Binary(self, node):
        op = node.op
        lt, rt = self.ty(node.left), self.ty(node.right)
        result_ty = self.ty(node)

        if op in ("且", "或"):
            left = self.truth(node.left)
            right = self.truth(node.right)
            if op == "且":
                return f"({left} && {right})"
            return f"({left} || {right})"

        if op == "+" and result_ty == "文本":
            a, b = self.to_text(node.left), self.to_text(node.right)
            return f"zy_cat({a}, {b})"

        if op == "+" and self.elem_ty(result_ty) is not None:
            self.fail("两个列表相加暂时不支持编译成 exe", node,
                      "可以用 循环 遍历 把元素逐个 追加 到新列表里")

        a_double = lt == "小数" or rt == "小数"
        if op in ("==", "!=", "<", ">", "<=", ">="):
            if lt == "文本" and rt == "文本":
                a, b = self.expr(node.left), self.expr(node.right)
                if op in ("==", "!="):
                    eq = f"zy_text_eq({a}, {b})"
                    return eq if op == "==" else f"(!{eq})"
                return f"(zy_text_cmp({a}, {b}) {op} 0)"
            a = self.num_operand(node.left, a_double)
            b = self.num_operand(node.right, a_double)
            return f"({a} {op} {b})"

        a = self.num_operand(node.left, a_double or op == "/")
        b = self.num_operand(node.right, a_double or op == "/")
        # 整数加减乘用运行时的带溢出版本，超范围时给中文提示，
        # 不能直接写 a + b：long long 会静默回绕，跟解释器结果对不上
        if not a_double:
            if op == "+":
                return f"zy_add_int({a}, {b})"
            if op == "-":
                return f"zy_sub_int({a}, {b})"
            if op == "*":
                return f"zy_mul_int({a}, {b})"
        if op == "+":
            return f"({a} + {b})"
        if op == "-":
            return f"({a} - {b})"
        if op == "*":
            return f"({a} * {b})"
        if op == "/":
            return f"zy_div((double)({self.expr(node.left)}), (double)({self.expr(node.right)}))"
        if op == "%":
            if a_double:
                return f"fmod({a}, {b})"
            return f"zy_mod_int({a}, {b})"
        if op == "^":
            if a_double:
                return f"pow({a}, {b})"
            return f"zy_ipow({a}, {b})"
        self.fail(f"运算符“{op}”暂时不能编译成 exe", node)

    def expr_Index(self, node):
        base_ty = self.ty(node.target)
        idx = self.expr(node.index)
        if base_ty == "文本":
            return f"zy_text_at({self.expr(node.target)}, {idx})"
        elem = self.elem_ty(base_ty)
        if elem is None:
            self.fail("只有列表和文本能用下标取值", node)
        getter = {1: "zy_get_int", 2: "zy_get_num", 3: "zy_get_str"}[KIND.get(elem, 1)]
        return f"{getter}({self.expr(node.target)}, {idx})"

    def expr_Slice(self, node):
        base_ty = self.ty(node.target)
        a = self.expr(node.start) if node.start is not None else "0"
        b = self.expr(node.end) if node.end is not None else "0"
        ha = "1" if node.start is not None else "0"
        hb = "1" if node.end is not None else "0"
        if base_ty == "文本":
            return f"zy_text_slice({self.expr(node.target)}, {a}, {b}, {ha}, {hb})"
        return f"zy_list_slice({self.expr(node.target)}, {a}, {b}, {ha}, {hb})"

    def expr_Call(self, node):
        from .builtins import resolve
        if isinstance(node.func, ast.Name):
            builtin = resolve(node.func.name)
            if builtin is not None:
                if builtin.name in STATEMENT_BUILTINS:
                    self.fail(f"“{builtin.name}”是执行动作的语句，不能写进表达式里", node,
                              "单独写一行：%s" % builtin.example)
                return self.builtin_value(builtin, node)
            cname = self.func_names.get(node.func.name)
            if cname is None:
                self.fail(f"找不到函数“{node.func.name}”", node)
            args = ", ".join(self.expr(a) for a in node.args)
            return f"{cname}({args})" if args else f"{cname}()"
        self.fail("这个位置不能直接调用", node)

    def builtin_value(self, b, node):
        name = b.name
        args = node.args
        arg = lambda i: self.expr(args[i])
        argt = lambda i: self.ty(args[i])
        n = len(args)

        if name == "输入":
            prompt = self.to_text(args[0]) if n == 1 else "0"
            return f"zy_input({prompt})"
        if name == "长度":
            if argt(0) == "文本":
                return f"zy_text_len({arg(0)})"
            return f"zy_list_length({arg(0)})"
        if name in ("转整数", "取整"):
            if argt(0) == "文本":
                return f"zy_text_to_int({arg(0)})"
            if argt(0) == "小数":
                return f"((zy_int)({arg(0)}))"
            return arg(0)
        if name == "转小数":
            if argt(0) == "文本":
                return f"zy_text_to_num({arg(0)})"
            return f"((double)({arg(0)}))"
        if name == "转文本":
            return self.to_text(args[0])
        if name == "绝对值":
            if argt(0) == "小数":
                return f"fabs({arg(0)})"
            return f"(({arg(0)}) < 0 ? -({arg(0)}) : ({arg(0)}))"
        if name == "平方根":
            return f"zy_sqrt((double)({arg(0)}))"
        if name == "随机":
            if n == 0:
                return "zy_rand(0, 99)"
            if n == 1:
                return f"zy_rand(0, ({arg(0)}) - 1)"
            return f"zy_rand({arg(0)}, {arg(1)})"
        if name == "范围":
            if n == 1:
                return f"zy_range(0, {arg(0)}, 1)"
            if n == 2:
                return f"zy_range({arg(0)}, {arg(1)}, 1)"
            return f"zy_range({arg(0)}, {arg(1)}, {arg(2)})"
        if name == "包含":
            if argt(0) == "文本":
                return f"(zy_text_find({arg(0)}, {self.to_text(args[1])}) >= 0)"
            k = self.kind(argt(0), node)
            iv, dv, sv = self.elem_args(self.expr(args[1]), argt(1), k)
            return f"zy_list_contains({arg(0)}, {k}, {iv}, {dv}, {sv})"
        if name == "查找":
            if argt(0) == "文本":
                return f"zy_text_find({arg(0)}, {self.to_text(args[1])})"
            k = self.kind(argt(0), node)
            iv, dv, sv = self.elem_args(self.expr(args[1]), argt(1), k)
            return f"zy_list_index_of({arg(0)}, {k}, {iv}, {dv}, {sv})"
        if name == "求和":
            return f"zy_list_sum_{'num' if argt(0) == '列表<小数>' else 'int'}({arg(0)})"
        if name in ("最大", "最小"):
            self.fail(f"“{name}”暂时不能编译成 exe", node,
                      "可以先 排序(列表) 再取 列表[0]（或 列表[长度(列表)-1]）")
        if name == "是整数":
            return "1" if argt(0) in ("整数", "布尔") else "0"
        if name == "是文本":
            return "1" if argt(0) == "文本" else "0"
        if name == "是列表":
            return "1" if self.elem_ty(argt(0)) is not None else "0"
        if name == "是空":
            return "0"
        self.fail(f"“{name}”暂时不能编译成 exe", node,
                  "这个函数只有解释运行时支持，可以先用“运行”看效果")

    def elem_args(self, code, ty, kind):
        """把要查找的值同时写成三种形态，运行时按列表类型挑一个用。"""
        iv = f"((zy_int)({code}))" if kind == 1 else "0"
        dv = f"((double)({code}))" if kind == 2 else "0.0"
        sv = code if kind == 3 else "0"
        return iv, dv, sv

    # ---------- 语句 ----------
    def gen_stmt(self, node):
        cls = type(node).__name__
        method = getattr(self, "stmt_" + cls, None)
        if method is None:
            self.fail(f"内部错误：不支持的语句 {cls}", node)
        method(node)

    def stmt_ExprStmt(self, node):
        expr = node.expr
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
            from .builtins import resolve
            builtin = resolve(expr.func.name)
            if builtin is not None and builtin.name in STATEMENT_BUILTINS:
                self.stmt_builtin(builtin, expr)
                return
        self.emit(f"{self.expr(expr)};")

    def stmt_builtin(self, b, node):
        name = b.name
        args = node.args
        if name in ("打印", "输出", "不换行打印"):
            if not args:
                self.emit('fputs("\\n", stdout);' if name != "不换行打印" else "")
                return
            for a in args:
                self.emit(f"fputs({self.to_text(a)}, stdout);")
            if name != "不换行打印":
                self.emit('fputs("\\n", stdout);')
            return
        if name == "追加":
            if len(args) != 2:
                self.fail("追加() 需要 2 个参数：追加(列表, 值)", node)
            k = self.kind(self.ty(args[0]), node)
            push = {1: "zy_push_int", 2: "zy_push_num", 3: "zy_push_str"}[k]
            value = self.expr(args[1])
            if k == 3 and self.ty(args[1]) != "文本":
                value = self.to_text(args[1])
            self.emit(f"{push}({self.expr(args[0])}, {value});")
            return
        if name == "删除":
            self.emit(f"zy_list_del({self.expr(args[0])}, {self.expr(args[1])});")
            return
        if name == "排序":
            desc = "1" if len(args) == 2 and args[1].value in ("大", "降序", "倒序") else "0"
            self.emit(f"zy_list_sort({self.expr(args[0])}, {desc});")
            return
        if name == "反转":
            self.emit(f"zy_list_reverse({self.expr(args[0])});")
            return
        if name == "随机打乱":
            self.emit(f"zy_list_shuffle({self.expr(args[0])});")
            return
        if name == "退出":
            code = self.expr(args[0]) if args else "0"
            self.emit(f"exit((int)({code}));")
            return
        self.fail(f"“{name}”还不能作为单独语句编译", node)

    def stmt_VarDecl(self, node):
        # 只有“真的在文件顶层”的 设 才是给全局变量赋值；
        # 顶层 if/循环 块里再写 设 同名，是一个只活在该块里的局部变量
        if node.name in self.globals_map and (node.is_global or (self.at_file_scope and self.block_depth == 0)):
            gty, gname = self.globals_map[node.name]
            if node.value is not None:
                value = self.value_for(node.value, gty)
                if self.ctype(gty, node) == "zy_list*" and self.ty(node.value) == "文本":
                    value = self.to_text(node.value)
                self.emit(f"{gname} = {value};   /* {node.name} */")
            return
        ty = self.ty_of_decl(node)
        cname = self.declare(node.name, ty, node)
        cty = self.ctype(ty, node)
        if node.value is None:
            if cty == "zy_list*":
                self.emit(f"zy_list* {cname} = zy_list_new({self.kind(ty, node)});")
            else:
                self.emit(f"{cty} {cname} = {ZERO.get(ty, '0')};")
        else:
            value = self.value_for(node.value, ty)
            if cty == "zy_list*" and self.ty(node.value) == "文本":
                value = self.to_text(node.value)
            self.emit(f"{cty} {cname} = {value};")

    def value_for(self, expr_node, target_ty):
        """按目标类型生成初值：空列表要按声明里的元素类型建容器。"""
        if isinstance(expr_node, ast.ListLit) and not expr_node.items:
            k = self.kind(target_ty, expr_node)
            return f"zy_list_new({k})"
        return self.expr(expr_node)

    def ty_of_decl(self, node):
        decl_ty = self.ty(node)
        if decl_ty not in ("任意", "冲突") and decl_ty is not None:
            return decl_ty
        if node.value is not None:
            ty = self.ty(node.value)
            elem = self.elem_ty(ty)
            if elem == "任意" and node.hint:
                return f"列表<{node.hint}>"
            if elem == "任意":
                # 空列表且没声明：看看后面有没有被 追加 定型（检查器已尽量推断）
                return ty
            return ty
        if node.hint:
            return f"列表<{node.hint}>"
        self.fail(f"变量“{node.name}”没有初值，编译成 exe 时不知道该用什么类型", node,
                  f"写成 设 {node.name} = 0（或者换成合适的初值）")

    def stmt_Assign(self, node):
        target = node.target
        if isinstance(target, ast.Name):
            cname, ty = self.lookup(target.name, node)
            value = self.value_for(node.value, ty)
            if self.ctype(ty, node) == "zy_list*" and self.ty(node.value) == "文本":
                value = self.to_text(node.value)
            self.emit(f"{cname} = {value};")
            return
        value = self.expr(node.value)
        k = self.kind(self.ty(target.target), node)
        setter = {1: "zy_set_int", 2: "zy_set_num", 3: "zy_set_str"}[k]
        if k == 3 and self.ty(node.value) != "文本":
            value = self.to_text(node.value)
        self.emit(f"{setter}({self.expr(target.target)}, {self.expr(target.index)}, {value});")

    def gen_block(self, body):
        self.emit("{")
        self.indent += 1
        self.push()
        for stmt in body:
            self.gen_stmt(stmt)
        self.pop()
        self.indent -= 1
        self.emit("}")

    def stmt_If(self, node):
        self.emit(f"if ({self.truth(node.cond)}) {{")
        self.indent += 1
        self.push()
        for s in node.then:
            self.gen_stmt(s)
        self.pop()
        self.indent -= 1
        if node.orelse:
            self.emit("} else {")
            self.indent += 1
            self.push()
            for s in node.orelse:
                self.gen_stmt(s)
            self.pop()
            self.indent -= 1
        self.emit("}")

    def stmt_While(self, node):
        self.emit(f"while ({self.truth(node.cond)}) {{")
        self.indent += 1
        self.push()
        for s in node.body:
            self.gen_stmt(s)
        self.pop()
        self.indent -= 1
        self.emit("}")

    def stmt_ForRange(self, node):
        start_ty = self.ty(node.start)
        end_ty = self.ty(node.end)
        step_ty = self.ty(node.step) if node.step is not None else "整数"
        all_int = "小数" not in (start_ty, end_ty, step_ty)
        cname = self.declare(node.var, "整数" if all_int else "小数", node)
        const_step = node.step is None or isinstance(node.step, ast.Num)
        if all_int and const_step:
            a = self.expr(node.start)
            b = self.expr(node.end)
            step_val = 1 if node.step is None else int(node.step.value)
            if step_val == 0:
                self.fail("步长不能是 0", node.step or node)
            step = str(step_val)
            cond = "<" if step_val > 0 else ">"
            self.emit(f"for (zy_int {cname} = {a}; {cname} {cond} {b}; {cname} += ({step})) {{")
            self.indent += 1
            self.push()
            for s in node.body:
                self.gen_stmt(s)
            self.pop()
            self.indent -= 1
            self.emit("}")
            return
        a = self.num_operand(node.start, True)
        b = self.num_operand(node.end, True)
        step = self.num_operand(node.step, True) if node.step is not None else "1.0"
        t_var = self.new_temp()
        self.emit("{")
        self.indent += 1
        self.emit(f"double {t_var} = {step};")
        self.emit(f"if ({t_var} == 0.0) zy_panic(\"步长不能是 0\");")
        self.emit(f"for (double {cname} = {a}; {t_var} > 0 ? {cname} < {b} : {cname} > {b}; {cname} += {t_var}) {{")
        self.indent += 1
        self.push()
        for s in node.body:
            self.gen_stmt(s)
        self.pop()
        self.indent -= 1
        self.emit("}")
        self.indent -= 1
        self.emit("}")

    def stmt_ForEach(self, node):
        it_ty = self.ty(node.iterable)
        elem = self.elem_ty(it_ty)
        if elem is None and it_ty == "文本":
            elem = "文本"
        if elem is None:
            self.fail("“遍历”后面要跟一个列表或文本", node)
        seq = self.new_temp()
        idx = self.new_temp()
        self.emit("{")
        self.indent += 1
        if it_ty == "文本":
            self.emit(f"zy_str {seq} = {self.expr(node.iterable)};")
            self.emit(f"zy_int {idx} = 0, {idx}n = zy_text_len({seq});")
            cname = self.declare(node.var, "文本", node)
            self.emit(f"for (; {idx} < {idx}n; {idx}++) {{")
            self.indent += 1
            self.emit(f"zy_str {cname} = zy_text_at({seq}, {idx});")
            self.push()
            for s in node.body:
                self.gen_stmt(s)
            self.pop()
            self.indent -= 1
            self.emit("}")
        else:
            k = self.kind(it_ty, node)
            getter = {1: "zy_get_int", 2: "zy_get_num", 3: "zy_get_str"}[k]
            self.emit(f"zy_list* {seq} = {self.expr(node.iterable)};")
            cname = self.declare(node.var, elem, node)
            self.emit(f"for (zy_int {idx} = 0; {idx} < {seq}->len; {idx}++) {{")
            self.indent += 1
            self.emit(f"{C_TYPE[elem]} {cname} = {getter}({seq}, {idx});")
            self.push()
            for s in node.body:
                self.gen_stmt(s)
            self.pop()
            self.indent -= 1
            self.emit("}")
        self.indent -= 1
        self.emit("}")

    def stmt_Return(self, node):
        if node.value is None:
            self.emit("return;")
            return
        self.emit(f"return {self.expr(node.value)};")

    def stmt_Break(self, node):
        self.emit("break;")

    def stmt_Continue(self, node):
        self.emit("continue;")

    def stmt_Comment(self, node):
        self.emit(f"/* {node.text} */")

    # ---------- 整体 ----------
    def collect_globals(self):
        for node in self.program.body:
            if isinstance(node, ast.VarDecl):
                ty = self.ty_of_decl(node)
                cname = self.new_name("g")
                self.globals_map[node.name] = (ty, cname)
        # 函数体里写的 全局 设，也要提到文件顶部
        for node in self.all_nodes(self.program.body):
            if isinstance(node, ast.VarDecl) and node.is_global and node.name not in self.globals_map:
                self.globals_map[node.name] = (self.ty(node), self.new_name("g"))

    def all_nodes(self, body):
        for node in body:
            yield node
            for attr in ("then", "orelse", "body"):
                sub = getattr(node, attr, None)
                if isinstance(sub, list) and sub and isinstance(sub[0], ast.Node):
                    yield from self.all_nodes(sub)

    def gen_function(self, decl):
        sig = self.result.sigs[decl.name]
        cname = self.func_names[decl.name]
        ret_ty = sig.ret
        ret_c = "void" if ret_ty in ("空", None) else self.ctype(ret_ty, decl)
        params = []
        self.scopes = [{}]
        self.block_depth = 0
        for (pname, pline, pcol), pty in zip(decl.params, sig.params):
            if pty in ("任意", "冲突"):
                self.fail(
                    f"函数“{decl.name}”的参数“{pname}”类型判断不出来",
                    decl,
                    "让所有调用处传同一种类型（比如都传整数），或者都传同一种东西")
            pc = self.new_name("p")
            self.scopes[-1][pname] = (pc, pty)
            params.append(f"{self.ctype(pty, decl)} {pc}")
        self.at_file_scope = False
        proto = f"static {ret_c} {cname}({', '.join(params) if params else 'void'})"
        self.emit(proto + " {")
        self.indent += 1
        for stmt in decl.body:
            self.gen_stmt(stmt)
        self.indent -= 1
        self.emit("}")
        self.emit("")
        return proto + ";"

    def generate(self):
        self.collect_globals()
        for name, sig in self.result.sigs.items():
            self.func_names[name] = self.new_name("fn")

        # 先算出函数原型（同时把函数体写进单独缓冲区）
        func_bodies = []
        prototypes = []
        saved = self.body
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                self.body = []
                prototypes.append(self.gen_function(node))
                func_bodies.extend(self.body)
        self.body = saved

        # main 里的语句（顶层的 设 是全局变量，初始化写在 main 开头）
        self.scopes = [{}]
        self.block_depth = 0
        self.at_file_scope = True      # 生成函数体时被置成 False 了，这里必须还原
        self.indent = 1
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                continue
            self.gen_stmt(node)
        main_body = self.body
        self.body = []
        self.indent = 0

        out = []
        out.append("/* 由 中言 编译器 自动生成 —— 请用 中言工坊 或 zyc 命令编译，不要手工修改 */")
        out.append("/* 源程序：*/")
        for i, line in enumerate(self.source.splitlines()[:0]):
            out.append("")
        out.append(RUNTIME.strip())
        out.append("")

        if self.globals_map:
            out.append("/* ---------- 全局变量 ---------- */")
            for name, (ty, cname) in self.globals_map.items():
                cty = self.ctype(ty, self.program)
                zero = "zy_list_new(%d)" % self.kind(ty, self.program) if cty == "zy_list*" else ZERO.get(ty, "0")
                out.append(f"static {cty} {cname};   /* {name} */")
            out.append("")

        if prototypes:
            out.append("/* ---------- 函数声明 ---------- */")
            out.extend(prototypes)
            out.append("")

        if func_bodies:
            out.append("/* ---------- 函数 ---------- */")
            out.extend(func_bodies)

        out.append("int main(void) {")
        out.append("#ifdef _WIN32")
        out.append("    SetConsoleOutputCP(65001);   /* 让 Windows 控制台正常显示中文 */")
        out.append("#endif")
        out.append("    srand((unsigned)time(NULL));")
        out.extend(main_body)
        out.append("    return 0;")
        out.append("}")
        return "\n".join(out) + "\n"
