# -*- coding: utf-8 -*-
"""中言语义分析 + 类型推断。

做三件事：
1. 检查名字有没有定义、有没有重复定义、有没有在函数外“返回”、循环外“跳出”；
2. 检查内置函数的参数个数；
3. 推断每个表达式和变量的类型，供“编译成 exe”使用（解释器不依赖它）。

类型取值：整数 / 小数 / 文本 / 布尔 / 列表<元素类型> / 空 / 任意
“任意”表示暂时说不准（或本来就动态），此时照样能解释运行，
但要用 C 后端生成 exe，就必须能推断出具体类型。
"""

from __future__ import annotations

from . import ast_nodes as ast
from .builtins import resolve as resolve_builtin
from .errors import CheckError, snippet_of

NUMERIC = ("整数", "小数", "布尔")

# 整数是 64 位（和生成 exe 里的 long long 对齐），越界字面量在这里就拦下，
# 不然解释器（Python 任意精度）照常打印，编成 exe 却静默回绕，两个后端两种答案。
_INT_MIN = -(1 << 63)
_INT_MAX = (1 << 63) - 1


class SemType:
    """类型工具函数集合（用字符串表示类型，列表写成 列表<整数>）。"""

    @staticmethod
    def elem(ty):
        if ty and ty.startswith("列表<") and ty.endswith(">"):
            return ty[3:-1]
        if ty == "列表" or ty == "任意" or ty is None:
            return "任意"
        return None

    @staticmethod
    def list_of(elem):
        return f"列表<{elem}>"

    @staticmethod
    def is_numeric(ty):
        return ty in NUMERIC

    @staticmethod
    def merge(a, b):
        if a is None:
            return b
        if b is None:
            return a
        if a == b:
            return a
        if a == "任意":
            return b
        if b == "任意":
            return a
        # 数字家族：布尔 < 整数 < 小数
        order = {"布尔": 0, "整数": 1, "小数": 2}
        if a in order and b in order:
            return "小数" if order[a] + order[b] >= 3 else ("整数" if order[a] + order[b] >= 1 else "布尔")
        ea, eb = SemType.elem(a), SemType.elem(b)
        if ea is not None and eb is not None:
            return SemType.list_of(SemType.merge(ea, eb))
        return "冲突"


def merge(*types):
    out = None
    for t in types:
        out = SemType.merge(out, t)
    return out


class FuncSig:
    __slots__ = ("name", "params", "ret", "decl")

    def __init__(self, name, params, ret, decl):
        self.name = name
        self.params = params        # [类型]
        self.ret = ret
        self.decl = decl

    def to_dict(self):
        return {"名字": self.name, "参数": list(self.params), "返回": self.ret,
                "行": self.decl.line if self.decl else 0}


class CheckResult:
    def __init__(self, sigs, globals_ty, types):
        self.sigs = sigs            # 名字 -> FuncSig
        self.globals = globals_ty   # 名字 -> 类型
        self.types = types          # id(节点) -> 类型

    def type_of(self, node):
        return self.types.get(id(node), "任意")

    def to_dict(self):
        return {
            "函数": {k: v.to_dict() for k, v in self.sigs.items()},
            "全局变量": dict(self.globals),
        }


class Checker:
    def __init__(self, program, source=""):
        self.program = program
        self.source = source
        self.sigs = {}
        self.globals = {}
        self.types = {}
        self.scopes = []
        self.loop_depth = 0
        self.func_stack = []
        self.call_args = {}     # 函数名 -> [ [参数类型...] ]
        self.return_types = {}  # 函数名 -> [类型...]
        self.refined = {}       # 变量名 -> 经过 追加/下标赋值 补充后的类型
        self.top_declared = set()
        self.iteration = 0

    # ---------- 作用域 ----------
    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def lookup(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def declare(self, name, ty, node):
        scope = self.scopes[-1]
        if name in scope:
            raise CheckError(f"“{name}”已经在同一个范围里定义过了", node.line, node.col,
                             "换个名字，或者直接给它赋值（不加“设”）",
                             snippet_of(self.source, node.line))
        if resolve_builtin(name):
            raise CheckError(f"“{name}”是内置函数的名字，不能拿来当变量名", node.line, node.col,
                             "换一个名字，例如加个前缀：我的" + name,
                             snippet_of(self.source, node.line))
        scope[name] = ty

    def known(self, name):
        ty = self.lookup(name)
        if ty is None:
            raise CheckError(f"变量“{name}”还没有定义", self.cur_line, self.cur_col,
                             f"先用“设 {name} = ...”声明它；注意中言区分大小写和汉字写法",
                             snippet_of(self.source, self.cur_line))

    # ---------- 主流程 ----------
    def analyze(self):
        # 第一遍：收集所有函数与全局变量名
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                if node.name in self.sigs:
                    raise CheckError(f"函数“{node.name}”定义了两次", node.line, node.col,
                                     "函数名不能重复", snippet_of(self.source, node.line))
                if resolve_builtin(node.name):
                    raise CheckError(f"“{node.name}”是内置函数的名字，不能拿来定义函数",
                                     node.line, node.col, "换一个函数名",
                                     snippet_of(self.source, node.line))
                self.sigs[node.name] = FuncSig(node.name, ["任意"] * len(node.params), "任意", node)
                self.call_args[node.name] = []
                self.return_types[node.name] = []
            elif isinstance(node, ast.VarDecl):
                self.globals.setdefault(node.name, "任意")

        # 迭代若干轮，让类型信息稳定下来（函数互相调用时也能收敛）
        final_change = True
        for _ in range(5):
            self.iteration += 1
            refined_before = dict(self.refined)
            self.top_declared = set()
            self.types = {}
            self.scopes = [dict(self.globals)]
            self.loop_depth = 0
            self.func_stack = []
            self.call_args = {name: [] for name in self.sigs}
            self.return_types = {name: [] for name in self.sigs}
            for node in self.program.body:
                if isinstance(node, ast.FuncDecl):
                    sig = self.sigs[node.name]
                    self.push()
                    for i, (pname, pline, pcol) in enumerate(node.params):
                        if pname in self.scopes[-1]:
                            raise CheckError(f"参数“{pname}”重复了", pline, pcol,
                                             "同一个函数里参数名不能一样",
                                             snippet_of(self.source, pline))
                        self.scopes[-1][pname] = sig.params[i]
                    self.func_stack.append(node.name)
                    for stmt in node.body:
                        self.walk(stmt)
                    self.func_stack.pop()
                    self.pop()
                else:
                    self.walk(node)
            # 用调用点推断参数类型、用 返回 推断返回类型
            changed = False
            for name, sig in self.sigs.items():
                calls = self.call_args.get(name) or []
                for idx in range(len(sig.params)):
                    tys = [c[idx] for c in calls if len(c) > idx]
                    inferred = merge(*tys) if tys else sig.params[idx]
                    if inferred == "冲突":
                        inferred = "任意"
                    if inferred != sig.params[idx]:
                        sig.params[idx] = inferred
                        changed = True
                rets = [t for t in self.return_types.get(name, []) if t is not None]
                inferred_ret = merge(*rets) if rets else "空"
                if inferred_ret == "冲突":
                    inferred_ret = "任意"
                if inferred_ret != sig.ret:
                    sig.ret = inferred_ret
                    changed = True
            if self.refined != refined_before:
                changed = True
            final_change = changed
            if not changed:
                break

        return CheckResult(self.sigs, self.globals, self.types)

    # ---------- 遍历 ----------
    def walk(self, node):
        self.cur_line = node.line
        self.cur_col = node.col
        method = getattr(self, "walk_" + type(node).__name__, None)
        if method is None:
            raise CheckError(f"内部错误：不认识的节点 {type(node).__name__}", node.line, node.col)
        return method(node)

    def set_type(self, node, ty):
        self.types[id(node)] = ty
        return ty

    @staticmethod
    def elem_of(ty):
        if isinstance(ty, str) and ty.startswith("列表<") and ty.endswith(">"):
            return ty[3:-1]
        return None

    def refine_list(self, node, value_ty):
        """把“追加 / 下标赋值”里出现的类型，补回到列表声明上。

        这样 设 名单 = [] 之后 追加(名单, "小明")，就能推断出 名单 是 列表<文本>，
        编译成 exe 时也知道该用哪种容器。
        """
        if value_ty in ("空", None):
            return
        if isinstance(node, ast.Name):
            cur = self.lookup(node.name)
            if cur is None:
                return
            elem = SemType.elem(cur)
            if elem is None:
                return
            new_elem = SemType.merge(elem, value_ty)
            if "冲突" in str(new_elem):
                new_elem = "任意"
            new_ty = SemType.list_of(new_elem)
            for scope in reversed(self.scopes):
                if node.name in scope:
                    scope[node.name] = new_ty
                    break
            self.types[id(node)] = new_ty
            self.refined[node.name] = new_ty
            if node.name in self.globals:
                self.globals[node.name] = new_ty

    def walk_Comment(self, node):
        return None

    def walk_VarDecl(self, node):
        # 函数里写“全局 设 名字”（不带 = 值）的意思是：我要用这个全局变量，不要新建
        if node.is_global and node.value is None and len(self.scopes) > 1:
            if node.name not in self.globals:
                raise CheckError(f"全局变量“{node.name}”还没有定义", node.line, node.col,
                                 f"先在顶层写：全局 设 {node.name} = 0，再在函数里写 全局 设 {node.name}",
                                 snippet_of(self.source, node.line))
            self.scopes[-1][node.name] = self.globals[node.name]
            self.set_type(node, self.globals[node.name])
            return self.globals[node.name]

        vty = None
        if node.value is not None:
            vty = self.walk(node.value)
            if vty == "空":
                vty = "任意"
        ty = "任意"
        if node.hint:
            ty = SemType.list_of(node.hint)
            if vty is not None and not (vty == "任意" or SemType.elem(vty) is not None
                                        or vty == "空"):
                raise CheckError(
                    f"冒号后面写的是列表里装什么（{node.hint}），只能配列表用",
                    node.line, node.col,
                    f"写成：设 {node.name}: {node.hint} = []；不是列表就别写冒号",
                    snippet_of(self.source, node.line))
            if vty is not None:
                merged = SemType.merge(ty, vty)
                if "冲突" in merged:
                    raise CheckError(
                        f"这个列表声明成装“{node.hint}”，但里面出现了别的类型",
                        node.line, node.col,
                        "让列表里的元素跟冒号后面声明的类型一致，或者去掉冒号声明",
                        snippet_of(self.source, node.line))
                ty = merged
        elif vty is not None:
            ty = vty
        if self.elem_of(ty) == "任意" and node.name in self.refined:
            ty = self.refined[node.name]
        self.set_type(node, ty)
        if node.is_global or len(self.scopes) == 1:
            # 顶层语句或显式 全局 设 —— 都是全局变量
            if len(self.scopes) == 1:
                if node.name in self.top_declared:
                    raise CheckError(f"“{node.name}”已经定义过了（第 {node.line} 行）",
                                     node.line, node.col,
                                     "变量名不能重复，换个名字或者直接赋值（不加“设”）",
                                     snippet_of(self.source, node.line))
                self.top_declared.add(node.name)
            self.globals[node.name] = SemType.merge(self.globals.get(node.name, "任意"), ty)
            self.scopes[0][node.name] = self.globals[node.name]
            if len(self.scopes) > 1:
                if node.name in self.scopes[-1]:
                    raise CheckError(f"“{node.name}”在当前范围里已经定义过了", node.line, node.col,
                                     "换一个名字", snippet_of(self.source, node.line))
                self.scopes[-1][node.name] = self.globals[node.name]
            return self.globals[node.name]
        self.declare(node.name, ty, node)
        return ty

    def walk_Assign(self, node):
        value_ty = self.walk(node.value)
        target = node.target
        if isinstance(target, ast.Name):
            cur = self.lookup(target.name)
            if cur is None:
                raise CheckError(f"变量“{target.name}”还没有定义", target.line, target.col,
                                 f"先写：设 {target.name} = ...",
                                 snippet_of(self.source, target.line))
            new_ty = SemType.merge(cur, value_ty)
            for scope in reversed(self.scopes):
                if target.name in scope:
                    scope[target.name] = new_ty
                    break
            if self.scopes and node.target.name in self.scopes[0]:
                self.globals[target.name] = new_ty
            return new_ty
        # 列表下标赋值
        base_ty = self.walk(target.target)
        self.walk(target.index)
        elem = SemType.elem(base_ty)
        if elem is None:
            if base_ty == "任意":
                return "任意"
            raise CheckError("只有列表才能按下标赋值", target.line, target.col,
                             "例如：名单[0] = \"小明\"", snippet_of(self.source, target.line))
        merged = SemType.merge(elem, value_ty)
        if "冲突" not in str(merged):
            self.refine_list(target.target, value_ty)
        return merged

    def walk_If(self, node):
        self.walk(node.cond)
        self.push()
        for s in node.then:
            self.walk(s)
        self.pop()
        if node.orelse:
            self.push()
            for s in node.orelse:
                self.walk(s)
            self.pop()

    def walk_While(self, node):
        self.walk(node.cond)
        self.push()
        self.loop_depth += 1
        for s in node.body:
            self.walk(s)
        self.loop_depth -= 1
        self.pop()

    def walk_ForRange(self, node):
        self.walk(node.start)
        self.walk(node.end)
        if node.step is not None:
            self.walk(node.step)
        self.push()
        self.declare(node.var, "整数", node)
        self.loop_depth += 1
        for s in node.body:
            self.walk(s)
        self.loop_depth -= 1
        self.pop()

    def walk_ForEach(self, node):
        it_ty = self.walk(node.iterable)
        elem = SemType.elem(it_ty)
        if it_ty == "文本":
            elem = "文本"
        if elem is None:
            if it_ty not in ("任意",):
                raise CheckError("“遍历”后面要跟一个列表或文本", node.line, node.col,
                                 "例如：循环 名字 遍历 名单 { 打印(名字) }",
                                 snippet_of(self.source, node.line))
            elem = "任意"
        self.push()
        self.declare(node.var, elem, node)
        self.loop_depth += 1
        for s in node.body:
            self.walk(s)
        self.loop_depth -= 1
        self.pop()

    def walk_FuncDecl(self, node):
        return None

    def walk_Return(self, node):
        if not self.func_stack:
            raise CheckError("“返回”只能写在函数里面", node.line, node.col,
                             "把它放到 函数 … { } 的花括号里", snippet_of(self.source, node.line))
        ty = "空"
        if node.value is not None:
            ty = self.walk(node.value)
        self.return_types.setdefault(self.func_stack[-1], []).append(ty)
        return ty

    def walk_Break(self, node):
        if self.loop_depth == 0:
            raise CheckError("“跳出”只能写在循环里面", node.line, node.col,
                             "它用来提前结束循环", snippet_of(self.source, node.line))

    def walk_Continue(self, node):
        if self.loop_depth == 0:
            raise CheckError("“继续”只能写在循环里面", node.line, node.col,
                             "它用来直接进入下一轮循环", snippet_of(self.source, node.line))

    def walk_ExprStmt(self, node):
        self.walk(node.expr)

    # ---------- 表达式 ----------
    def walk_Num(self, node, allow_min=False):
        if isinstance(node.value, int) and not isinstance(node.value, bool):
            is_min_literal = allow_min and node.value == (1 << 63)
            if node.value < _INT_MIN or (node.value > _INT_MAX and not is_min_literal):
                raise CheckError(
                    f"整数 {node.value} 超出 64 位范围（-9223372036854775808 ~ 9223372036854775807）",
                    node.line, node.col,
                    "中言的整数是 64 位的；这么大的数请改用小数，或者先约分",
                    snippet_of(self.source, node.line))
        return self.set_type(node, "整数" if isinstance(node.value, int) else "小数")

    def walk_Text(self, node):
        return self.set_type(node, "文本")

    def walk_Bool(self, node):
        return self.set_type(node, "布尔")

    def walk_Nothing(self, node):
        return self.set_type(node, "空")

    def walk_Name(self, node):
        ty = self.lookup(node.name)
        if ty is None:
            if resolve_builtin(node.name):
                return self.set_type(node, "函数")
            raise CheckError(f"变量“{node.name}”还没有定义", node.line, node.col,
                             f"先用“设 {node.name} = ...”声明它",
                             snippet_of(self.source, node.line))
        return self.set_type(node, ty)

    def walk_ListLit(self, node):
        elem = None
        for item in node.items:
            elem = SemType.merge(elem, self.walk(item))
        if elem in (None, "空"):
            elem = "任意"
        return self.set_type(node, SemType.list_of(elem))

    def walk_Unary(self, node):
        # -9223372036854775808 是 long long 的最小合法值：字面量 2^63 本身越界，
        # 只有前面带负号时才放行。
        if node.op == "-" and isinstance(node.operand, ast.Num) and node.operand.value == (1 << 63):
            ty = self.walk_Num(node.operand, allow_min=True)
        else:
            ty = self.walk(node.operand)
        if node.op == "非":
            return self.set_type(node, "布尔")
        return self.set_type(node, ty if ty != "布尔" else "整数")

    def walk_Binary(self, node):
        lt = self.walk(node.left)
        rt = self.walk(node.right)
        op = node.op
        if op in ("==", "!=", "<", ">", "<=", ">="):
            return self.set_type(node, "布尔")
        if op in ("且", "或"):
            return self.set_type(node, "布尔")
        if op == "+":
            if lt == "文本" or rt == "文本":
                return self.set_type(node, "文本")
            if lt == "列表<文本>" or rt == "列表<文本>" or (SemType.elem(lt) and SemType.elem(rt)):
                return self.set_type(node, SemType.merge(lt, rt))
            if lt == "小数" or rt == "小数":
                return self.set_type(node, "小数")
            return self.set_type(node, "整数")
        if op == "/":
            return self.set_type(node, "小数")
        if op == "%":
            return self.set_type(node, "整数" if lt != "小数" and rt != "小数" else "小数")
        if op in ("-", "*", "^"):
            if lt == "小数" or rt == "小数":
                return self.set_type(node, "小数")
            return self.set_type(node, "整数")
        return self.set_type(node, "任意")

    def check_list_elem(self, node, lty, vty):
        """追加(x, v) 时检查 x 里能不能放下 v 这种类型。"""
        elem = SemType.elem(lty) if lty else None
        if elem in (None, "任意") or vty in ("任意", "空", None):
            return
        merged = SemType.merge(elem, vty)
        if "冲突" in merged:
            raise CheckError(
                f"这个列表装的是“{elem}”，不能放“{vty}”进去",
                node.line, node.col,
                f"列表里的元素类型要统一；想要别的类型，请写成 设 名字: {vty} = []",
                snippet_of(self.source, node.line))

    def walk_Call(self, node):
        if isinstance(node.func, ast.Name):
            fname = node.func.name
            builtin = resolve_builtin(fname)
            if builtin is not None:
                arg_tys = [self.walk(a) for a in node.args]
                problem = builtin.check_args(len(node.args))
                if problem:
                    raise CheckError(problem, node.line, node.col,
                                     f"用法示例：{builtin.example}" if builtin.example else "",
                                     snippet_of(self.source, node.line))
                if fname == "追加" and len(node.args) == 2:
                    self.check_list_elem(node, arg_tys[0], arg_tys[1])
                    self.refine_list(node.args[0], arg_tys[1])
                if fname in ("排序", "反转", "随机打乱", "删除") and node.args:
                    # 这些函数只是整理同一个列表，不改初始化类型
                    self.types.setdefault(id(node.args[0]), self.types.get(id(node.args[0]), "任意"))
                if builtin.ret == "随参":
                    ret = arg_tys[0] if arg_tys else "任意"
                    if ret == "布尔":
                        ret = "整数"
                    return self.set_type(node, ret)
                if builtin.name == "范围":
                    return self.set_type(node, "列表<整数>")
                if builtin.name == "最大" or builtin.name == "最小":
                    elem = SemType.elem(arg_tys[0]) if arg_tys else "任意"
                    return self.set_type(node, elem or "任意")
                return self.set_type(node, builtin.ret)
            sig = self.sigs.get(fname)
            if sig is not None:
                arg_tys = [self.walk(a) for a in node.args]
                if len(arg_tys) != len(sig.params):
                    raise CheckError(
                        f"函数“{fname}”需要 {len(sig.params)} 个参数，你给了 {len(arg_tys)} 个",
                        node.line, node.col,
                        "调用时参数个数要跟定义一致", snippet_of(self.source, node.line))
                self.call_args.setdefault(fname, []).append(arg_tys)
                return self.set_type(node, sig.ret)
            # 变量里存的函数？v1 不支持
            ty = self.lookup(fname)
            if ty is None:
                raise CheckError(f"找不到函数“{fname}”", node.line, node.col,
                                 "检查名字有没有写错；要用内置函数请写 打印 / 长度 / 转整数 等",
                                 snippet_of(self.source, node.line))
            raise CheckError(f"“{fname}”不是一个函数", node.line, node.col,
                             "中言暂时不支持把函数存进变量再调用",
                             snippet_of(self.source, node.line))
        # 其他表达式当函数用
        self.walk(node.func)
        for a in node.args:
            self.walk(a)
        raise CheckError("这个位置不能直接调用", node.line, node.col,
                         "被调用的应该是函数名，例如 打印(1)",
                         snippet_of(self.source, node.line))

    def walk_Index(self, node):
        base = self.walk(node.target)
        idx = self.walk(node.index)
        if idx not in ("整数", "任意"):
            raise CheckError("下标必须是整数", node.line, node.col,
                             "例如 名单[0]、名单[i]",
                             snippet_of(self.source, node.line))
        elem = SemType.elem(base)
        if elem is not None:
            return self.set_type(node, elem)
        if base == "文本":
            return self.set_type(node, "文本")
        if base == "任意":
            return self.set_type(node, "任意")
        raise CheckError("只有列表或文本才能用下标取值", node.line, node.col,
                         "例如 名单[0]、文本[2]", snippet_of(self.source, node.line))

    def walk_Slice(self, node):
        base = self.walk(node.target)
        if node.start is not None:
            self.walk(node.start)
        if node.end is not None:
            self.walk(node.end)
        return self.set_type(node, base)


def check(program, source=""):
    return Checker(program, source).analyze()
