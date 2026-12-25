# -*- coding: utf-8 -*-
"""中言解释器（树遍历）。

IDE 里点“运行”走的就是这里：不依赖 gcc，立刻出结果。
它和 C 后端共用同一份 AST，所以两边行为必须一致——测试里会逐条对比。
"""

from __future__ import annotations

import math
import random as _random
import sys

from . import ast_nodes as ast
from .builtins import resolve as resolve_builtin
from .errors import RunError, snippet_of


class 返回信号(Exception):
    def __init__(self, value):
        self.value = value


class 跳出信号(Exception):
    pass


class 继续信号(Exception):
    pass


def 类型名(v):
    if isinstance(v, bool):
        return "布尔"
    if isinstance(v, int):
        return "整数"
    if isinstance(v, float):
        return "小数"
    if isinstance(v, str):
        return "文本"
    if isinstance(v, list):
        return "列表"
    return "空"


def 转文本(v):
    """统一的值 → 文字（解释器和 C 后端都遵守这套规则）。"""
    if isinstance(v, bool):
        return "真" if v else "假"
    if isinstance(v, int):
        try:
            return str(v)
        except ValueError:
            # 整数位数超过 Python 的转换上限（默认 4300 位），别让整个程序带 traceback 崩掉
            raise RunError("这个整数太大了，转成文字会超过 Python 的上限",
                           0, 0, hint="多半是幂运算或连乘把数做得太大，先取模或者把规模降下来")
    if isinstance(v, float):
        if v != v:
            return "非数"
        if v in (float("inf"), float("-inf")):
            return "无穷" if v > 0 else "负无穷"
        if abs(v - round(v)) < 1e-12 and abs(v) < 1e16:
            return str(int(round(v)))
        text = f"{v:.10f}".rstrip("0").rstrip(".")
        return text if text else "0"
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return "[" + ", ".join(转文本(x) for x in v) + "]"
    if v is None:
        return "空"
    return str(v)


def 转显示(v):
    if isinstance(v, str):
        return v
    return 转文本(v)


def 是数值(v):
    """真/假也算数字（真=1，假=0），跟 C 里的习惯保持一致。"""
    return isinstance(v, (int, float))


# 一次运算能把值放多大：文本拼接、列表合并都按这个上限拦一刀。
# 不拦的话 “s = s + s” 循环几十次就是把内存直接拉满（2 的 32 次方个字符），
# 解释器会先被系统 OOM 干掉，用户只看到 IDE 崩了、没有任何提示。
INT_MIN = -(1 << 63)             # 生成 exe 里整数是 long long，范围要和它对齐
INT_MAX = (1 << 63) - 1
MAX_TEXT = 64 * 1024 * 1024      # 单个文本最长 64 M 字符
MAX_LIST = 8 * 1024 * 1024       # 单个列表最多 8 M 个元素

_ABSENT = object()   # 用来区分“这个名字本来不存在”和“本来存在但是空”


class Interpreter:
    def __init__(self, program, source="", inputs=None, max_steps=30_000_000, out=None):
        self.program = program
        self.source = source
        self.globals = {}
        self.funcs = {}
        self.steps = 0
        self.max_steps = max_steps
        self.depth = 0
        self.max_depth = 800
        self.inputs = list(inputs) if inputs is not None else None
        self.input_pos = 0
        self.out = out if out is not None else sys.stdout
        self.loop_depth = 0
        self.call_stack = []

    # ---------- 输出 ----------
    def emit(self, text):
        try:
            self.out.write(text)
        except UnicodeEncodeError:
            self.out.write(text.encode("utf-8", "replace").decode("utf-8"))

    def tick(self, node):
        self.steps += 1
        if self.steps > self.max_steps:
            raise RunError("程序跑得太久了，可能是死循环",
                           getattr(node, "line", 0), getattr(node, "col", 0),
                           "检查循环条件有没有机会变成假；也可以按“跳出”提前结束",
                           snippet_of(self.source, getattr(node, "line", 0)))

    def check_int(self, value, node):
        """整数超出 64 位范围就报错。

        不拦的话，解释器（Python 任意精度）会给出 9223372036854775808，
        而编成的 exe（long long）会静默回绕成负数——同一个程序两种结果。
        """
        if isinstance(value, int) and not isinstance(value, bool):
            if value < INT_MIN or value > INT_MAX:
                raise RunError("整数超出范围（-9223372036854775808 ~ 9223372036854775807）",
                               getattr(node, "line", 0), getattr(node, "col", 0),
                               "中言的整数是 64 位的，算这么大的数请改用小数，或者先约分/取模",
                               snippet_of(self.source, getattr(node, "line", 0)))
        return value

    # ---------- 运行 ----------
    def run(self):
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                if node.name in self.funcs:
                    raise RunError(f"函数“{node.name}”定义了两次", node.line, node.col)
                self.funcs[node.name] = node
        for node in self.program.body:
            if isinstance(node, ast.FuncDecl):
                continue
            self.exec_stmt(node, self.globals)
        return 0

    def exec_block(self, body, env):
        """执行一个块。块里用“设”声明的名字只活在这个块里（跟 C 一样），
        出了块就还原成外面的值，这样 设 甲 = 2 写在块里不会污染外面的 甲。
        （全局 设 写的是全局，不受块结束影响。）"""
        names = []
        for stmt in body:
            cls = type(stmt).__name__
            if cls == "VarDecl":
                if not stmt.is_global:
                    names.append(stmt.name)
            elif cls in ("ForRange", "ForEach"):
                names.append(stmt.var)
        saved = [(n, env.get(n, _ABSENT)) for n in names]
        try:
            for stmt in body:
                self.exec_stmt(stmt, env)
        finally:
            for name, old in reversed(saved):
                if old is _ABSENT:
                    env.pop(name, None)
                else:
                    env[name] = old

    def exec_stmt(self, node, env):
        self.tick(node)
        cls = type(node).__name__
        if cls == "ExprStmt":
            self.eval(node.expr, env)
        elif cls == "VarDecl":
            # 函数里的“全局 设 名字”（不带值）只是声明“我要用这个全局变量”，不能把它清空
            if node.is_global and node.value is None and env is not self.globals:
                if node.name not in self.globals:
                    raise RunError(f"全局变量“{node.name}”还没有定义", node.line, node.col,
                                   f"先在顶层写：全局 设 {node.name} = 0")
                return
            value = self.eval(node.value, env) if node.value is not None else None
            (self.globals if node.is_global else env)[node.name] = value
        elif cls == "Assign":
            value = self.eval(node.value, env)
            target = node.target
            if isinstance(target, ast.Name):
                if target.name in env:
                    env[target.name] = value
                elif target.name in self.globals:
                    self.globals[target.name] = value
                else:
                    raise RunError(f"变量“{target.name}”还没有定义", target.line, target.col,
                                   f"先写：设 {target.name} = ...",
                                   snippet_of(self.source, target.line))
            else:
                box = self.eval(target.target, env)
                idx = self.eval(target.index, env)
                if not isinstance(box, list):
                    raise RunError("只有列表才能按下标赋值", target.line, target.col)
                i = self.check_index(box, idx, target)
                box[i] = value
        elif cls == "If":
            if self.truth(self.eval(node.cond, env)):
                self.exec_block(node.then, env)
            elif node.orelse:
                self.exec_block(node.orelse, env)
        elif cls == "While":
            guard = 0
            while self.truth(self.eval(node.cond, env)):
                guard += 1
                self.tick(node)
                try:
                    self.exec_block(node.body, env)
                except 继续信号:
                    continue
                except 跳出信号:
                    break
                if guard > 100_000_000:
                    raise RunError("循环次数过多，可能是死循环", node.line, node.col)
        elif cls == "ForRange":
            start = self.eval(node.start, env)
            end = self.eval(node.end, env)
            step = self.eval(node.step, env) if node.step is not None else 1
            if not 是数值(start) or not 是数值(end) or not 是数值(step):
                raise RunError("“从 … 到 …”里要写数字", node.line, node.col)
            if step == 0:
                raise RunError("步长不能是 0", node.line, node.col,
                               "步子为 0 会一直原地打转")
            i = start
            if isinstance(start, int) and isinstance(end, int) and isinstance(step, int):
                rng = range(start, end, step)
                for k in rng:
                    self.tick(node)
                    env[node.var] = k
                    try:
                        self.exec_block(node.body, env)
                    except 继续信号:
                        continue
                    except 跳出信号:
                        break
            else:
                while (step > 0 and i < end) or (step < 0 and i > end):
                    self.tick(node)
                    env[node.var] = i
                    try:
                        self.exec_block(node.body, env)
                    except 继续信号:
                        pass
                    except 跳出信号:
                        break
                    i += step
        elif cls == "ForEach":
            seq = self.eval(node.iterable, env)
            if isinstance(seq, str):
                seq = list(seq)
            if not isinstance(seq, list):
                raise RunError("“遍历”后面要跟一个列表或文本", node.line, node.col,
                               "例如：循环 名字 遍历 名单 { 打印(名字) }")
            for item in list(seq):
                self.tick(node)
                env[node.var] = item
                try:
                    self.exec_block(node.body, env)
                except 继续信号:
                    continue
                except 跳出信号:
                    break
        elif cls == "FuncDecl":
            self.funcs[node.name] = node
        elif cls == "Return":
            value = self.eval(node.value, env) if node.value is not None else None
            raise 返回信号(value)
        elif cls == "Break":
            raise 跳出信号()
        elif cls == "Continue":
            raise 继续信号()
        elif cls == "Comment":
            pass
        else:
            raise RunError(f"内部错误：不认识的语句 {cls}", node.line, node.col)

    def truth(self, v):
        if isinstance(v, bool):
            return v
        if v is None:
            return False
        if isinstance(v, (int, float)):
            return v != 0
        if isinstance(v, str):
            return len(v) > 0
        if isinstance(v, list):
            return len(v) > 0
        return bool(v)

    def check_index(self, seq, idx, node):
        if not isinstance(idx, int) or isinstance(idx, bool):
            raise RunError("下标必须是整数", node.line, node.col,
                           "例如 名单[0]；小数可以先取整：取整(1.0)")
        n = len(seq)
        if idx < 0:
            idx += n
        if idx < 0 or idx >= n:
            raise RunError(f"下标 {idx} 超出范围（一共只有 {n} 格，从 0 数到 {n - 1}）",
                           node.line, node.col,
                           "中言的下标从 0 开始；也可能是列表本身是空的")
        return idx

    # ---------- 表达式 ----------
    def eval(self, node, env):
        self.tick(node)
        cls = type(node).__name__
        if cls == "Num":
            return node.value
        if cls == "Text":
            return node.value
        if cls == "Bool":
            return node.value
        if cls == "Nothing":
            return None
        if cls == "Name":
            if node.name in env:
                return env[node.name]
            if node.name in self.globals:
                return self.globals[node.name]
            raise RunError(f"变量“{node.name}”还没有定义", node.line, node.col,
                           f"先用“设 {node.name} = ...”声明它",
                           snippet_of(self.source, node.line))
        if cls == "ListLit":
            return [self.eval(x, env) for x in node.items]
        if cls == "Unary":
            v = self.eval(node.operand, env)
            if node.op == "非":
                return not self.truth(v)
            if node.op == "-":
                if not 是数值(v):
                    raise RunError(f"“{类型名(v)}”不能取负号", node.line, node.col)
                return -v
            return v
        if cls == "Binary":
            return self.binary(node, env)
        if cls == "Call":
            return self.call(node, env)
        if cls == "Index":
            seq = self.eval(node.target, env)
            idx = self.eval(node.index, env)
            if isinstance(seq, str):
                i = self.check_index(seq, idx, node)
                return seq[i]
            if not isinstance(seq, list):
                raise RunError(f"“{类型名(seq)}”不能用下标取值", node.line, node.col,
                               "只有列表和文本可以，例如 名单[0]",
                               snippet_of(self.source, node.line))
            return seq[self.check_index(seq, idx, node)]
        if cls == "Slice":
            seq = self.eval(node.target, env)
            start = self.eval(node.start, env) if node.start is not None else None
            end = self.eval(node.end, env) if node.end is not None else None
            if not isinstance(seq, (list, str)):
                raise RunError("只有列表和文本可以切片", node.line, node.col)
            return seq[start:end]
        raise RunError(f"内部错误：不认识的表达式 {cls}", node.line, node.col)

    def binary(self, node, env):
        op = node.op
        if op == "且":
            left = self.eval(node.left, env)
            if not self.truth(left):
                return False
            return self.truth(self.eval(node.right, env))
        if op == "或":
            left = self.eval(node.left, env)
            if self.truth(left):
                return True
            return self.truth(self.eval(node.right, env))
        left = self.eval(node.left, env)
        right = self.eval(node.right, env)

        if op == "+":
            if isinstance(left, str) or isinstance(right, str):
                a, b = 转文本(left), 转文本(right)
                if len(a) + len(b) > MAX_TEXT:
                    raise RunError("文本太长了（超过了 64 M 个字符）",
                                   getattr(node, "line", 0), getattr(node, "col", 0),
                                   "多半是 s = s + s 这类倍增写法：每轮都会翻倍，二十几轮就把内存用光了",
                                   snippet_of(self.source, getattr(node, "line", 0)))
                return a + b
            if isinstance(left, list) and isinstance(right, list):
                if len(left) + len(right) > MAX_LIST:
                    raise RunError("列表太长了（超过了 800 万个元素）",
                                   getattr(node, "line", 0), getattr(node, "col", 0),
                                   "列表合并或反复追加时注意规模，分段处理更稳",
                                   snippet_of(self.source, getattr(node, "line", 0)))
                return left + right
            self.need_number(left, right, node, "+")
            return self.check_int(left + right, node)
        if op in ("-", "*", "/", "%", "^"):
            self.need_number(left, right, node, op)
            if op == "-":
                return self.check_int(left - right, node)
            if op == "*":
                return self.check_int(left * right, node)
            if op == "/":
                if right == 0:
                    raise RunError("不能除以 0", node.line, node.col,
                                   "先判断 除数 != 0 再除")
                return left / right
            if op == "%":
                if right == 0:
                    raise RunError("不能对 0 取余", node.line, node.col)
                if isinstance(left, int) and isinstance(right, int):
                    return left % right
                return math.fmod(left, right)
            if op == "^":
                if isinstance(left, int) and isinstance(right, int) and not isinstance(left, bool) \
                        and right > 0 and abs(left) > 1:
                    # 先估位数：2^10亿 这种会直接把内存吃光，提前拦住
                    bits = right * math.log2(abs(left))
                    if bits > 4_000_000:
                        raise RunError(f"幂运算结果太大（约 {bits / 1e6:.1f} 百万位二进制）",
                                       node.line, node.col,
                                       "先取模（用 % 取模后的快速幂）或者把指数降下来")
                try:
                    result = left ** right
                except (OverflowError, ZeroDivisionError):
                    raise RunError("幂运算结果太大或底数为 0 的负数次方", node.line, node.col)
                if isinstance(result, complex):
                    raise RunError("负数不能开偶次方", node.line, node.col)
                return result
        if op in ("==", "!="):
            eq = self.equal(left, right)
            return eq if op == "==" else not eq
        if op in ("<", ">", "<=", ">="):
            if isinstance(left, str) and isinstance(right, str):
                a, b = left, right
            elif 是数值(left) and 是数值(right):
                a, b = left, right
            else:
                raise RunError(f"“{类型名(left)}”和“{类型名(right)}”不能比较大小",
                               node.line, node.col,
                               "两边要是同一种类型：都是数字，或者都是文本")
            return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
        raise RunError(f"内部错误：不认识的运算符 {op}", node.line, node.col)

    def need_number(self, left, right, node, op="运算"):
        if not (是数值(left) and 是数值(right)):
            raise RunError(
                f"“{类型名(left)}”和“{类型名(right)}”不能做 {op} 运算",
                node.line, node.col,
                "数字才能做算术；文本拼接用 +，转数字用 转整数() / 转小数()",
                snippet_of(self.source, node.line))

    def equal(self, a, b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a == b
        return a == b

    # ---------- 调用 ----------
    def call(self, node, env):
        func = node.func
        if isinstance(func, ast.Name):
            builtin = resolve_builtin(func.name)
            if builtin is not None:
                args = [self.eval(a, env) for a in node.args]
                return self.call_builtin(builtin, args, node)
            decl = self.funcs.get(func.name)
            if decl is None:
                raise RunError(f"找不到函数“{func.name}”", node.line, node.col,
                               "检查名字有没有写错",
                               snippet_of(self.source, node.line))
            if len(node.args) != len(decl.params):
                raise RunError(
                    f"函数“{decl.name}”需要 {len(decl.params)} 个参数，你给了 {len(node.args)} 个",
                    node.line, node.col)
            args = [self.eval(a, env) for a in node.args]
            return self.invoke(decl, args, node)
        raise RunError("这个位置不能直接调用", node.line, node.col)

    def invoke(self, decl, args, node):
        if self.depth >= self.max_depth:
            raise RunError(f"函数调用太深（超过 {self.max_depth} 层）", node.line, node.col,
                           "检查递归有没有“出口”：每次调用都要往出口靠近")
        self.depth += 1
        self.call_stack.append(decl.name)
        local = {}
        for (pname, _, _), value in zip(decl.params, args):
            local[pname] = value
        try:
            self.exec_block(decl.body, local)
            result = None
        except 返回信号 as sig:
            result = sig.value
        except 跳出信号:
            raise RunError("“跳出”用在了循环外面", node.line, node.col)
        except 继续信号:
            raise RunError("“继续”用在了循环外面", node.line, node.col)
        finally:
            self.depth -= 1
            self.call_stack.pop()
        return result

    def read_input(self, prompt):
        if prompt:
            self.emit(prompt)
        if self.inputs is not None:
            if self.input_pos < len(self.inputs):
                line = self.inputs[self.input_pos]
                self.input_pos += 1
                return line
            return ""
        try:
            return input()
        except EOFError:
            return ""

    def call_builtin(self, b, args, node):
        name = b.name
        n = len(args)
        problem = b.check_args(n)
        if problem:
            raise RunError(problem, node.line, node.col, f"用法示例：{b.example}")

        if name == "打印" or name == "输出":
            self.emit("".join(转显示(a) for a in args) + "\n")
            return None
        if name == "不换行打印":
            self.emit("".join(转显示(a) for a in args))
            return None
        if name == "输入":
            return self.read_input(转显示(args[0]) if args else "")
        if name == "长度":
            v = args[0]
            if isinstance(v, (str, list)):
                return len(v)
            raise RunError(f"“{类型名(v)}”没有长度", node.line, node.col,
                           "长度() 只能用于文本和列表")
        if name in ("转整数", "取整"):
            return self.to_int(args[0], node)
        if name == "转小数":
            return self.to_float(args[0], node)
        if name == "转文本":
            return 转文本(args[0])
        if name == "绝对值":
            return abs(self.to_number(args[0], node))
        if name == "平方根":
            v = self.to_number(args[0], node)
            if v < 0:
                raise RunError("负数不能开平方", node.line, node.col,
                               "先取绝对值：平方根(绝对值(x))")
            return math.sqrt(v)
        if name == "随机":
            if n == 0:
                return _random.randrange(100)
            if n == 1:
                hi = self.to_int(args[0], node)
                if hi <= 0:
                    raise RunError("随机(上限) 的上限要大于 0", node.line, node.col)
                return _random.randrange(hi)
            a, b2 = self.to_int(args[0], node), self.to_int(args[1], node)
            if b2 < a:
                a, b2 = b2, a
            return _random.randint(a, b2)
        if name == "范围":
            nums = [self.to_int(a, node) for a in args]
            if n == 1:
                return list(range(nums[0]))
            if n == 2:
                return list(range(nums[0], nums[1]))
            if nums[2] == 0:
                raise RunError("范围的步长不能是 0", node.line, node.col)
            return list(range(nums[0], nums[1], nums[2]))
        if name == "追加":
            lst = args[0]
            if not isinstance(lst, list):
                raise RunError("追加() 的第一个参数要是列表", node.line, node.col)
            if len(lst) >= MAX_LIST:
                raise RunError("列表太长了（超过了 800 万个元素）", node.line, node.col,
                               "换成按批处理，或者用多个列表分段装",
                               snippet_of(self.source, node.line))
            lst.append(args[1])
            return None
        if name == "删除":
            lst = args[0]
            if not isinstance(lst, list):
                raise RunError("删除() 的第一个参数要是列表", node.line, node.col)
            i = self.check_index(lst, self.to_int(args[1], node), node)
            del lst[i]
            return None
        if name == "包含":
            lst = args[0]
            if isinstance(lst, str):
                return 转文本(args[1]) in lst
            if not isinstance(lst, list):
                raise RunError("包含() 的第一个参数要是列表或文本", node.line, node.col)
            return any(self.equal(x, args[1]) for x in lst)
        if name == "查找":
            lst = args[0]
            if isinstance(lst, str):
                return lst.find(转文本(args[1]))
            if not isinstance(lst, list):
                raise RunError("查找() 的第一个参数要是列表或文本", node.line, node.col)
            for i, x in enumerate(lst):
                if self.equal(x, args[1]):
                    return i
            return -1
        if name == "排序":
            lst = args[0]
            if not isinstance(lst, list):
                raise RunError("排序() 的参数要是列表", node.line, node.col)
            reverse = n == 2 and 转文本(args[1]) in ("大", "降序", "倒序")
            try:
                lst.sort(reverse=reverse)
            except TypeError:
                raise RunError("列表里的元素类型不一样，没法排序", node.line, node.col,
                               "保证列表里都是数字或者都是文本")
            return None
        if name == "求和":
            lst = args[0]
            if not isinstance(lst, list):
                raise RunError("求和() 的参数要是列表", node.line, node.col)
            total = 0
            for x in lst:
                total += self.to_number(x, node)
            return total
        if name == "最大" or name == "最小":
            lst = args[0]
            if not isinstance(lst, list) or not lst:
                raise RunError(f"{name}() 需要一个非空列表", node.line, node.col)
            try:
                return max(lst) if name == "最大" else min(lst)
            except TypeError:
                raise RunError("列表里的元素类型不一样，没法比较", node.line, node.col)
        if name == "反转":
            lst = args[0]
            if isinstance(lst, list):
                lst.reverse()
                return None
            raise RunError("反转() 的参数要是列表", node.line, node.col)
        if name == "随机打乱":
            lst = args[0]
            if not isinstance(lst, list):
                raise RunError("随机打乱() 的参数要是列表", node.line, node.col)
            _random.shuffle(lst)
            return None
        if name == "是整数":
            return isinstance(args[0], int) and not isinstance(args[0], bool)
        if name == "是文本":
            return isinstance(args[0], str)
        if name == "是列表":
            return isinstance(args[0], list)
        if name == "是空":
            return args[0] is None
        if name == "退出":
            code = self.to_int(args[0], node) if args else 0
            raise SystemExit(code)
        raise RunError(f"内部错误：内置函数“{name}”没有实现", node.line, node.col)

    # ---------- 类型转换 ----------
    def to_int(self, v, node):
        if isinstance(v, bool):
            return 1 if v else 0
        if isinstance(v, int):
            return v
        if isinstance(v, float):
            return int(v)
        if isinstance(v, str):
            text = v.strip()
            if text == "":
                raise RunError("这段文字是空的，转不出数字", node.line, node.col,
                               "如果是 输入() 拿到的内容，先确认程序确实读到了你的输入",
                               snippet_of(self.source, node.line))
            try:
                if "." in text or "e" in text.lower():
                    return int(float(text))
                return int(text)
            except ValueError:
                raise RunError(f"“{v}”不是数字，转不了整数", node.line, node.col,
                               "检查文本里是不是混了别的字")
        raise RunError(f"“{类型名(v)}”转不了整数", node.line, node.col)

    def to_float(self, v, node):
        if isinstance(v, bool):
            return 1.0 if v else 0.0
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v.strip())
            except ValueError:
                raise RunError(f"“{v}”不是数字，转不了小数", node.line, node.col)
        raise RunError(f"“{类型名(v)}”转不了小数", node.line, node.col)

    def to_number(self, v, node):
        if isinstance(v, (int, float)):
            return v
        if isinstance(v, str):
            return self.to_float(v, node)
        raise RunError(f"“{类型名(v)}”不是数字", node.line, node.col)


def run(program, source="", inputs=None, out=None, max_steps=30_000_000):
    interp = Interpreter(program, source, inputs, max_steps, out)
    return interp.run()
