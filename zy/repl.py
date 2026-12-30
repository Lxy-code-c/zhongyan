# -*- coding: utf-8 -*-
"""中言交互式解释器（REPL）。

为什么要有：写 .zy 文件再跑，改一行就要存一次、跑一次。REPL 能一行一行敲、
立刻看到结果，变量和函数在会话里一直留着——学语言时最省事。

用法：
    python3 -m zy repl            打开交互式解释器
    python3 -m zy repl 例子.zy    先把某个文件载进来再继续敲

设计要点：
- **不调用语义检查器**。检查器是「整份程序一起看」的，REPL 是一段一段进来的，
  跨段引用会误报「变量还没有定义」。所以 REPL 只做词法 + 语法，剩下的问题在运行时
  报出来（报错格式跟别的命令一模一样，带行号列号和提示）。
- 变量存进同一个 `Interpreter.globals`，函数注册进同一个 `interp.funcs`，所以
  「设 甲 = 3」之后下一行就能用 甲，函数定义完下一行就能调。
- 花括号没配平（或行尾是 `{`、`否则`）就继续读下一行，块可以跨多行输入。
- 任何一段出错都不退出会话，报错后接着敲——交互式工具最忌讳一个错就把人踢出去。
"""

from __future__ import annotations

import sys

from .ast_nodes import FuncDecl, Program
from .errors import RunError, ZyError, snippet_of
from .interp import Interpreter, 返回信号, 跳出信号, 继续信号, 类型名, 转显示
from .parser import parse

BANNER = """中言 交互式解释器（敲一行跑一行，变量和函数会一直留着）
写 { 不配平会继续等下一行；:帮助 看命令，:退出 结束。
"""

HELP = """可用命令（都以 : 开头，中文冒号也行）：
  :帮助            看这份说明
  :退出 / :quit    结束会话
  :重置            清空所有变量和函数，回到刚打开的样子
  :查看            列出当前会话里的变量与函数
  :载入 <文件>     把一个 .zy 文件读进当前会话（函数与顶层语句都会生效）
其它任何输入都按中言代码执行，比如：
  设 甲 = 3
  打印(甲 * 2)
  循环 i 从 1 到 3 {
      打印(i)
  }
"""

_QUIT_WORDS = ("退出", "quit", "exit", "q")
_HELP_WORDS = ("帮助", "help", "h", "?")
_RESET_WORDS = ("重置", "reset", "清空")
_LIST_WORDS = ("查看", "变量", "ls", "list")
_LOAD_WORDS = ("载入", "load", "打开")


def _balance(text):
    """花括号还差几个（只数大括号，不数括号：括号配平是语法层面的事）。"""
    return text.count("{") - text.count("}")


def _needs_more(text):
    """这一行还没写完，需要继续读下一行。"""
    if _balance(text) > 0:
        return True
    tail = text.rstrip()
    return tail.endswith("否则") or tail.endswith("不然") or tail.endswith("{")


def _make_interp(out):
    interp = Interpreter(Program([]), "", out=out)
    return interp


def _run_snippet(interp, text, out):
    """执行一段代码，出错就地报出来，绝不抛给调用方。返回是否成功。"""
    try:
        program = parse(text)
    except ZyError as e:
        _print_err(e, out)
        return False
    except RecursionError:
        out.write("代码嵌套得太深了（括号套了几千层），先拆成几步再跑\n")
        return False

    interp.source = text
    for node in program.body:
        if isinstance(node, FuncDecl):
            if node.name in interp.funcs:
                _print_err(RunError(f"函数“{node.name}”已经定义过了，先 :重置 再重定义",
                                    node.line, node.col, snippet=snippet_of(text, node.line)), out)
                return False
            interp.funcs[node.name] = node
    for node in program.body:
        if isinstance(node, FuncDecl):
            continue
        try:
            interp.exec_stmt(node, interp.globals)
        except ZyError as e:
            _print_err(e, out)
            return False
        except 返回信号:
            out.write("“返回”只能写在函数里\n")
            return False
        except 跳出信号:
            out.write("“跳出”只能写在循环里\n")
            return False
        except 继续信号:
            out.write("“继续”只能写在循环里\n")
            return False
        except RecursionError:
            out.write("函数调用层数太多（递归没有出口？）\n")
            return False
        except MemoryError:
            out.write("内存不够用了，少堆一点数据\n")
            return False
        finally:
            try:
                out.flush()
            except Exception:
                pass
    return True


def _print_err(e, out):
    out.write(e.pretty(color=False) + "\n")


def _show_session(interp, out):
    names = sorted(interp.globals)
    if not names:
        out.write("（还没有变量）\n")
    else:
        out.write(f"变量 {len(names)} 个：\n")
        for n in names:
            v = interp.globals[n]
            text = 转显示(v)
            if len(text) > 40:
                text = text[:40] + "…"
            out.write(f"  {n} = {text}   （{类型名(v)}）\n")
    funcs = sorted(interp.funcs)
    if funcs:
        out.write(f"函数 {len(funcs)} 个：\n")
        for n in funcs:
            ps = ", ".join(p[0] for p in interp.funcs[n].params)
            out.write(f"  {n}({ps})\n")


def _load_file(interp, arg, out, prompt):
    from .driver import read_source

    path = (arg or "").strip().strip('"').strip("'")
    if not path:
        path = prompt("要载入的文件：").strip().strip('"').strip("'")
        if not path:
            out.write("没给文件名，跳过\n")
            return
    try:
        text = read_source(path)
    except OSError as e:
        out.write(f"打不开 {path}：{e}\n")
        return
    ok = _run_snippet(interp, text, out)
    out.write(f"已载入 {path}" + ("" if ok else "（中途出错了，前面的部分已生效）") + "\n")


def run_repl(source_text=None, stdin=None, out=None, prompt_text="» "):
    """跑一次 REPL。source_text 是先载入的文件内容（可 None）。

    返回退出码（0 正常退出，2 输入结束）。
    """
    stdin = stdin if stdin is not None else sys.stdin
    out = out if out is not None else sys.stdout
    interactive = getattr(stdin, "isatty", lambda: False)() and out is sys.stdout

    def ask(text):
        out.write(text)
        out.flush()
        line = stdin.readline()
        if not line:
            return None
        return line.rstrip("\n")

    out.write(BANNER)
    interp = _make_interp(out)
    if source_text:
        _run_snippet(interp, source_text, out)

    buf = []
    while True:
        try:
            line = ask(prompt_text if not buf else "… ") if interactive else ask("")
        except KeyboardInterrupt:
            out.write("\n")
            if not buf:
                out.write("（按 :退出 或 Ctrl-D 结束）\n")
                continue
            buf = []
            continue
        if line is None:
            if interactive:
                out.write("\n")
            return 2
        if not buf:
            stripped = line.strip()
            if not stripped:
                continue
            # 命令
            if stripped[0] in ":@" and len(stripped) > 1:
                body = stripped[1:].strip()
                head, _, rest = body.partition(" ")
                head = head.strip()
                if head in _QUIT_WORDS:
                    return 0
                if head in _HELP_WORDS:
                    out.write(HELP)
                    continue
                if head in _RESET_WORDS:
                    interp = _make_interp(out)
                    out.write("已重置：变量和函数都清空了\n")
                    continue
                if head in _LIST_WORDS:
                    _show_session(interp, out)
                    continue
                if head in _LOAD_WORDS:
                    _load_file(interp, rest, out, ask)
                    continue
                out.write(f"不认识的命令：{head}（敲 :帮助 看有哪些）\n")
                continue
        buf.append(line)
        text = "\n".join(buf)
        if _needs_more(text):
            continue
        buf = []
        _run_snippet(interp, text, out)


def repl_main(args=None):
    """命令行入口：zy repl [文件]"""
    args = list(args or [])
    preload = None
    if args:
        from .driver import read_source

        try:
            preload = read_source(args[0])
        except OSError as e:
            print(f"打不开 {args[0]}：{e}", file=sys.stderr)
            return 1
    try:
        return run_repl(preload)
    except KeyboardInterrupt:
        print()
        return 0
