# -*- coding: utf-8 -*-
"""中言自动测试。

检查四件事：
1. 解释执行的输出是否符合预期
2. 编译成可执行文件后的输出，是否和解释执行一字不差（两条后端必须一致）
3. 出错时的中文提示是否正确（行号、关键字）
4. 词法/语法的边角情况（中文标点、注释、空行……）

直接运行：python3 tests/test_all.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from zy.driver import analyze, compile_to_c, compile_to_asm, run_source  # noqa: E402
from zy.errors import ZyError  # noqa: E402
from zy.repl import run_repl  # noqa: E402

PASS = 0
FAIL = 0
FAILURES = []


def ok(name, detail=""):
    global PASS
    PASS += 1


def bad(name, detail):
    global FAIL
    FAIL += 1
    FAILURES.append((name, detail))
    print(f"  ✗ {name}\n    {detail}")


def check_equal(name, got, want):
    if got == want:
        ok(name)
    else:
        bad(name, f"期望：{want!r}\n           实际：{got!r}")


def check_true(name, cond, detail=""):
    if cond:
        ok(name)
    else:
        bad(name, detail or "条件不成立")


def check_error(name, source, stage, contains, line=None):
    try:
        program, _ = analyze(source)
        run_source(source)
    except ZyError as e:
        if e.stage != stage:
            bad(name, f"阶段应为 {stage}，实际 {e.stage}：{e.message}")
            return
        if contains not in e.message:
            bad(name, f"错误信息应包含“{contains}”，实际：“{e.message}”")
            return
        if line is not None and e.line != line:
            bad(name, f"行号应为 {line}，实际 {e.line}")
            return
        ok(name)
    else:
        bad(name, "本该报错，却运行成功了")


# ---------------------------------------------------------------- 用例
CASES = []


def case(name, source, expected=None, inputs=None, native=True):
    CASES.append({"name": name, "source": source, "expected": expected,
                  "inputs": inputs, "native": native})


case("你好世界", """
打印("你好，世界！")
""", "你好，世界！\n")

case("变量与算术", """
设 甲 = 10
设 乙 = 4
打印(甲 + 乙)
打印(甲 - 乙)
打印(甲 * 乙)
打印(甲 / 乙)
打印(甲 % 乙)
打印(2 ^ 10)
""", "14\n6\n40\n2.5\n2\n1024\n")

case("布尔与比较", """
打印(3 > 2)
打印(3 == 2)
打印(真 且 假)
打印(真 或 假)
打印(非 假)
打印(1 != 1)
""", "真\n假\n假\n真\n真\n假\n")

case("如果否则", """
设 分 = 85
如果 分 >= 90 {
    打印("优秀")
} 否则如果 分 >= 60 {
    打印("及格")
} 否则 {
    打印("要加油")
}
""", "及格\n")

case("当循环与跳出", """
设 i = 0
当 真 {
    i = i + 1
    如果 i > 3 {
        跳出
    }
    打印(i)
}
""", "1\n2\n3\n")

case("循环到与继续", """
循环 i 从 1 到 7 {
    如果 i % 2 == 0 {
        继续
    }
    打印(i)
}
""", "1\n3\n5\n")

case("倒着循环", """
循环 i 从 5 到 1 步长 -2 {
    打印(i)
}
""", "5\n3\n")

case("遍历列表", """
设 名单 = ["小明", "小红", "小刚"]
循环 谁 遍历 名单 {
    打印("你好，", 谁)
}
""", "你好，小明\n你好，小红\n你好，小刚\n")

case("遍历文本", """
设 字们 = ""
循环 字 遍历 "中言" {
    字们 = 字们 + 字 + "-"
}
打印(字们)
""", "中-言-\n")

case("递归阶乘", """
函数 阶乘(数) {
    如果 数 <= 1 {
        返回 1
    }
    返回 数 * 阶乘(数 - 1)
}
循环 i 从 1 到 6 {
    打印(i, "! = ", 阶乘(i))
}
""", "1! = 1\n2! = 2\n3! = 6\n4! = 24\n5! = 120\n")

case("斐波那契", """
函数 斐(第几个) {
    如果 第几个 <= 2 {
        返回 1
    }
    返回 斐(第几个 - 1) + 斐(第几个 - 2)
}
设 结果 = []
循环 i 从 1 到 11 {
    追加(结果, 斐(i))
}
打印(结果)
""", "[1, 1, 2, 3, 5, 8, 13, 21, 34, 55]\n")

case("文本处理", """
设 句 = "中言编程真好玩"
打印(长度(句))
打印(句[0])
打印(句[-1])
打印(句[0:4])
打印("你好" + "，" + "世界")
打印(包含(句, "编程"))
打印(查找(句, "真好玩"))
""", "7\n中\n玩\n中言编程\n你好，世界\n真\n4\n")

case("列表全套", """
设 分 = [88, 95, 72]
追加(分, 100)
打印(长度(分))
打印(分)
排序(分)
打印(分)
排序(分, "大")
打印(分)
删除(分, 0)
打印(分)
分[0] = 60
打印(分)
打印(求和(分))
打印(包含(分, 88))
反转(分)
打印(分)
""", "4\n[88, 95, 72, 100]\n[72, 88, 95, 100]\n[100, 95, 88, 72]\n[95, 88, 72]\n[60, 88, 72]\n220\n真\n[72, 88, 60]\n")

case("小数与取整", """
设 圆周率 = 3.14159
打印(圆周率)
打印(取整(圆周率))
打印(绝对值(-3.5))
打印(平方根(16))
打印(圆周率 * 2)
打印(7.0 / 2)
""", "3.14159\n3\n3.5\n4\n6.28318\n3.5\n")

case("类型转换", """
打印(转整数("42") + 8)
打印(转小数("2.5") * 2)
打印(转文本(2026) + "年")
打印(是整数(5))
打印(是文本(5))
""", "50\n5\n2026年\n真\n假\n")

case("范围与求和", """
设 总和 = 0
循环 数 遍历 范围(1, 101) {
    总和 = 总和 + 数
}
打印(总和)
打印(范围(5))
打印(范围(0, 6, 2))
""", "5050\n[0, 1, 2, 3, 4]\n[0, 2, 4]\n")

case("嵌套与作用域", """
函数 外(甲) {
    函数 内 在这里不行
    返回 甲
}
""", None, native=False)   # 这个会被下面当作错误用例替换（占位，见 ERRORS）

case("输入", """
设 名字 = 输入("请输名字：")
打印("你好，", 名字)
""", "请输名字：你好，小明\n", inputs=["小明"])

case("全局变量", """
全局 设 计数 = 0
函数 加一() {
    计数 = 计数 + 1
    返回 计数
}
加一()
加一()
打印(计数)
""", "2\n")

case("多函数互相调用", """
函数 是偶数(数) {
    如果 数 % 2 == 0 {
        返回 真
    }
    返回 假
}
函数 描述(数) {
    如果 是偶数(数) {
        返回 "偶数"
    }
    返回 "奇数"
}
打印(描述(7), 描述(8))
""", "奇数偶数\n")

case("布尔打印", """
设 开 = 真
如果 开 {
    打印("灯亮着")
}
打印(开)
打印(转文本(假))
""", "灯亮着\n真\n假\n")

case("字符串里带引号", '''
打印("他说：\\"你好\\"")
打印("换行\\n结束")
''', '他说："你好"\n换行\n结束\n')

case("中文标点也能用", """
设 数 = 5
如果 数 ＞ 3 ｛
    打印（“大于三”）
｝
""", "大于三\n")

case("注释", """
# 这是一行注释
设 甲 = 1  // 这也是注释
/* 块注释
   可以写好几行 */
打印(甲)
""", "1\n")

case("空行与分号", """
设 甲 = 1；设 乙 = 2
打印(甲 + 乙)

打印("空行没问题")
""", "3\n空行没问题\n")

case("列表切片", """
设 数 = [1, 2, 3, 4, 5]
打印(数[1:3])
打印(数[:2])
打印(数[3:])
""", "[2, 3]\n[1, 2]\n[4, 5]\n")

case("小数列表", """
设 数 = [1.5, 2.5]
追加(数, 3.5)
打印(数)
打印(求和(数))
排序(数, "大")
打印(数)
""", "[1.5, 2.5, 3.5]\n7.5\n[3.5, 2.5, 1.5]\n")

case("声明列表类型", """
设 名单: 文本 = []
追加(名单, "甲")
追加(名单, "乙")
打印(名单)
""", "[甲, 乙]\n")

case("全局变量在函数里累加", """
全局 设 计数 = 0
函数 加一() {
    全局 设 计数
    计数 = 计数 + 1
}
加一()
加一()
加一()
打印(计数)
""", "3\n")

case("块作用域遮蔽", """
设 甲 = 1
如果 真 {
    设 甲 = 2
    打印(甲)
}
打印(甲)
""", "2\n1\n")

case("嵌套循环", """
循环 甲 从 1 到 4 {
    循环 乙 从 1 到 4 {
        如果 乙 <= 甲 {
            不换行打印("★")
        }
    }
    打印("")
}
""", "★\n★★\n★★★\n")


# ---------------------------------------------------------------- 错误用例
ERRORS = [
    ("未定义变量", """
打印(没定义的)
""", "语义", "还没有定义", 2),
    ("函数外返回", """
返回 1
""", "语义", "只能写在函数里面", 2),
    ("循环外跳出", """
跳出
""", "语义", "只能写在循环里面", 2),
    ("括号不配对", """
打印(1
""", "语法", "缺少", None),
    ("少了右花括号", """
如果 真 {
    打印(1)
""", "语法", "缺少", None),
    ("除以零", """
设 甲 = 1
打印(甲 / 0)
""", "运行", "不能除以 0", 3),
    ("下标越界", """
设 数 = [1, 2]
打印(数[5])
""", "运行", "超出范围", 3),
    ("参数个数不对", """
函数 加(甲, 乙) {
    返回 甲 + 乙
}
打印(加(1))
""", "语义", "需要 2 个参数", 5),
    ("重复定义", """
设 甲 = 1
设 甲 = 2
""", "语义", "定义过", 3),
    ("文本不能减", """
打印("甲" - 1)
""", "运行", "不能做", 2),
    ("找不到函数", """
打印(不存在的函数(1))
""", "语义", "找不到函数", 2),
    ("类型提示只能配列表", """
设 甲: 整数 = 0
打印(甲)
""", "语义", "只能配列表用", 2),
    ("列表元素类型不符", """
设 表: 整数 = []
追加(表, "甲")
""", "语义", "不能放", 3),
]

EXTREME_ERRORS = [
    ("超大正整数", "打印(999999999999999999999999999999)", "语义", "64 位范围", None),
    ("超出负下界", "打印(-9223372036854775809)", "语义", "64 位范围", None),
    ("源码空字节", "打印(\"a\x00b\")", "词法", "空字节", None),
    ("\0 转义", '打印("a\\0b")', "词法", "转义不支持", None),
    ("递归没有出口", "函数 f() { f() }\nf()", "运行", "层数太多", None),
    ("空列表求最大", "打印(最大([]))", "运行", "非空列表", None),
    ("空列表求最小", "打印(最小([]))", "运行", "非空列表", None),
    ("除零取余", "打印(5 % 0)", "运行", "对 0 取余", None),
]


# ---------------------------------------------------------------- 汇编后端用例
# 汇编后端有意做小：只支持 整数/布尔/文本字面量、变量、函数、如果、当、循环到、打印、返回。
# 这里每个用例都要求“解释执行”和“汇编编译执行”输出完全一致。
ASM_CASES = [
    ("汇编-算术", """
设 甲 = 7
设 乙 = 3
打印(甲 + 乙)
打印(甲 - 乙)
打印(甲 * 乙)
打印(甲 % 乙)
打印(-甲)
"""),
    ("汇编-比较与逻辑", """
打印(3 > 2)
打印(3 == 2)
打印(真 且 假)
打印(非 假)
"""),
    ("汇编-如果分支", """
设 分 = 58
如果 分 >= 60 {
    打印("及格")
} 否则如果 分 >= 50 {
    打印("差一点")
} 否则 {
    打印("要加油")
}
"""),
    ("汇编-当循环", """
设 计数 = 0
当 计数 < 4 {
    打印(计数)
    计数 = 计数 + 1
}
"""),
    ("汇编-循环到与递减", """
循环 i 从 1 到 4 {
    打印(i)
}
循环 j 从 6 到 2 步长 -2 {
    打印(j)
}
"""),
    ("汇编-递归", """
函数 累加到(n) {
    如果 n <= 1 {
        返回 1
    }
    返回 n + 累加到(n - 1)
}
打印(累加到(10))
"""),
    ("汇编-嵌套调用与文本", """
函数 甲(x) {
    返回 x * 2
}
函数 乙(x) {
    返回 甲(x) + 甲(x)
}
打印("结果：", 乙(5))
"""),
]

# 汇编后端明确不支持的特性：必须给出“改用 C 后端”的提示，而不是崩掉
ASM_UNSUPPORTED = [
    ("汇编-不支持列表", """
设 名单 = [1, 2, 3]
打印(名单)
"""),
    ("汇编-不支持小数", """
设 值 = 1.5
打印(值)
"""),
    ("汇编-不支持输入", """
设 名 = 输入()
打印(名)
"""),
    ("汇编-不支持跳出", """
循环 i 从 1 到 3 {
    跳出
}
"""),
]


# —— 回归用例：顶层变量与函数共享（曾经 C 后端把顶层 设 当成 main 的局部变量）——
case("顶层变量被函数改写", """
设 总 = 0
函数 加(n) {
    全局 设 总
    总 = 总 + n
}
加(3)
加(4)
打印(总)
""", "7\n")

case("顶层列表被函数追加", """
设 表 = [1, 2]
函数 加(x) {
    全局 设 表
    追加(表, x)
}
加(3)
加(4)
打印(表)
""", "[1, 2, 3, 4]\n")

# —— 回归用例：负数取余的符号（两端必须都跟“除数”走）——
case("负余数符号", """
打印(-7 % 3)
打印(7 % -3)
打印(-7 % -3)
""", "2\n-2\n-1\n")

# —— 回归用例：空值可以被打印、可以被当条件（曾经 C 后端直接报错）——
case("空值打印与判断", """
函数 f() {
    设 x = 1
}
打印(f())
如果 f() {
    打印("有值")
} 否则 {
    打印("空")
}
""", "空\n空\n")


def compile_and_run_asm(source):
    try:
        asm_code = compile_to_asm(source)
    except ZyError as e:
        bad("汇编生成", f"{e.pretty()}")
        return None
    tmp = tempfile.mkdtemp(prefix="zyasm_")
    s_path = os.path.join(tmp, "main.s")
    exe = os.path.join(tmp, "prog")
    with open(s_path, "w", encoding="utf-8") as f:
        f.write(asm_code)
    proc = subprocess.run(["gcc", s_path, "-o", exe, "-lm", "-no-pie"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        bad("汇编与链接", proc.stderr[:2000])
        return None
    run = subprocess.run([exe], capture_output=True, text=True)
    return run.stdout


def run_asm_cases():
    for name, source in ASM_CASES:
        try:
            want, _ = run_source(source)
        except ZyError as e:
            bad(name, f"解释运行报错：\n{e.pretty()}")
            continue
        got = compile_and_run_asm(source)
        if got is None:
            continue
        check_equal(name, got, want)
    # C 后端必须能跑同一批程序（保证三条路线语义一致）
    for name, source in ASM_CASES:
        try:
            want, _ = run_source(source)
        except ZyError as e:
            bad(name + "（C 交叉验证）", f"解释运行报错：\n{e.pretty()}")
            continue
        got = compile_and_run(source)
        if got is None:
            continue
        check_equal(name + "（C 交叉验证）", got, want)
    for name, source in ASM_UNSUPPORTED:
        try:
            compile_to_asm(source)
            bad(name, "本该提示不支持")
        except ZyError as e:
            check_true(name, "C 后端" in (e.hint or "") + e.message,
                       f"提示里没有引导用 C 后端：{e.message} / {e.hint}")


def run_case(case):
    name = case["name"]
    source = case["source"]
    inputs = case.get("inputs")
    try:
        out, _ = run_source(source, inputs=inputs)
    except ZyError as e:
        bad(name, f"解释运行报错：\n{e.pretty()}")
        return
    if case["expected"] is not None:
        check_equal(name + "（解释）", out, case["expected"])
    if case["native"] and case["expected"] is not None:
        native_out = compile_and_run(source, inputs)
        if native_out is None:
            return
        check_equal(name + "（编译）", native_out, out)


def compile_and_run(source, inputs=None):
    try:
        c_code = compile_to_c(source)
    except ZyError as e:
        bad("编译生成 C", f"{e.pretty()}")
        return None
    tmp = tempfile.mkdtemp(prefix="zytest_")
    c_path = os.path.join(tmp, "main.c")
    exe = os.path.join(tmp, "prog")
    with open(c_path, "w", encoding="utf-8") as f:
        f.write(c_code)
    proc = subprocess.run(["gcc", c_path, "-O2", "-o", exe, "-lm",
                           "-finput-charset=UTF-8", "-fexec-charset=UTF-8"],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        bad("gcc 编译", proc.stderr[:2000])
        return None
    feed = ("\n".join(inputs) + "\n") if inputs else ""
    run = subprocess.run([exe], input=feed, capture_output=True, text=True)
    return run.stdout


def run_guard_cases():
    """文本/列表无限长大与编译临时目录泄漏的回归用例。"""
    from zy.interp import MAX_TEXT

    # s = s + s 倍增到超过上限要给出中文提示，而不是把内存吃满
    bomb = '设 s = "ab"\n循环 i 从 1 到 40 {\n s = s + s\n}\n打印(长度(s))'
    try:
        run_source(bomb)
    except ZyError as e:
        check_true("倍增拼接被拦下", "文本太长" in e.message, e.message)
    else:
        bad("倍增拼接被拦下", "本该报错，却跑完了")

    # 正常拼接不受影响
    out, _ = run_source('设 a = "中言 "\n设 b = "编译器"\n打印(a + b)')
    check_equal("正常拼接", out, "中言 编译器\n")

    # 上限常量存在且是正整数（防止被改成 0 或 None 之后所有程序都拼不了）
    check_true("MAX_TEXT 合理", isinstance(MAX_TEXT, int) and MAX_TEXT >= 1024 * 1024,
               str(MAX_TEXT))

    # 整数超出 64 位范围要报错，不能一边给 2^63 一边回绕成负数
    try:
        run_source('设 大 = 9223372036854775807\n打印(大 + 1)')
    except ZyError as e:
        check_true("整数上溢被拦下", "整数超出范围" in e.message, e.message)
    else:
        bad("整数上溢被拦下", "本该报错，却算出了结果")

    try:
        run_source('设 小 = -9223372036854775807 - 1\n打印(小 - 1)')
    except ZyError as e:
        check_true("整数下溢被拦下", "整数超出范围" in e.message, e.message)
    else:
        bad("整数下溢被拦下", "本该报错，却算出了结果")

    out, _ = run_source('打印(9223372036854775807)')
    check_equal("64 位上限本身能打印", out, "9223372036854775807\n")

    # 编译失败时不应该在临时目录留下 zy_* 目录
    import glob
    import tempfile
    from zy.cli import compile_c_file
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "zy_*")))
    try:
        compile_c_file("int main(){ broken", os.path.join(tempfile.gettempdir(), "zy_guard_out"))
    except ZyError:
        pass
    after = set(glob.glob(os.path.join(tempfile.gettempdir(), "zy_*")))
    check_true("编译失败不留临时目录", len(after - before) == 0, f"多出 {sorted(after - before)}")

def run_cc_lookup_cases():
    """自带编译器相关的查找逻辑：工具目录、tcc 的旗标、版本显示。"""
    import os as _os
    import tempfile
    from zy import cli

    # tcc 要带 -B 指向自己所在目录，Windows 上不带 -lm（数学函数在 msvcrt 里）
    flags = cli.cc_extra_flags("/x/工具/tcc/tcc.exe", "win")
    check_true("tcc 带 -B 旗标", any(f.startswith("-B") for f in flags), str(flags))
    check_true("tcc 在 Windows 上不加 -lm", "-lm" not in flags, str(flags))
    check_true("tcc 在 Linux 上加 -lm", "-lm" in cli.cc_extra_flags("/x/tcc", "native"))
    check_true("gcc 保留字符集旗标",
               "-fexec-charset=UTF-8" in cli.cc_extra_flags("/usr/bin/gcc", "win"))

    # 免安装版的布局：<包根>/工具/tcc/tcc.exe + <包根>/runtime/app/zy/... 要能找到
    tmp = tempfile.mkdtemp(prefix="zy_layout_")
    app = _os.path.join(tmp, "runtime", "app")
    _os.makedirs(_os.path.join(app, "zy"))
    _os.makedirs(_os.path.join(tmp, "工具", "tcc"))
    open(_os.path.join(tmp, "工具", "tcc", "tcc.exe"), "wb").close()

    old_app_dir = cli.app_dir
    cli.app_dir = lambda: app
    try:
        dirs = cli.tool_dirs()
        check_true("能找到包根目录的工具夹",
                   _os.path.join(tmp, "工具") in dirs, str(dirs))
        hit = cli.scan_tool_dir(("tcc", "tcc.exe"))
        check_true("能扫到 工具/tcc/tcc.exe",
                   hit is not None and hit.endswith("tcc.exe"), str(hit))
    finally:
        cli.app_dir = old_app_dir
        import shutil as _sh
        _sh.rmtree(tmp, ignore_errors=True)

    # 版本与名字：tcc / gcc 都要认得出来
    check_true("tcc 标成“自带 TinyCC”",
               cli.cc_label("/x/tcc.exe") == "自带 TinyCC", cli.cc_label("/x/tcc.exe"))
    check_true("空路径不炸", cli.cc_version("") == "" and cli.cc_label(None) == "未找到")



def repl_run(text):
    """把一整串输入丢进 REPL，返回（退出码, 输出）。"""
    import io

    inp = io.StringIO(text)
    out = io.StringIO()
    code = run_repl(stdin=inp, out=out)
    return code, out.getvalue()


def run_repl_cases():
    """交互式解释器：一行一跑、跨行续写、状态留存、报错不断线。"""
    code, text = repl_run("设 甲 = 3\n打印(甲 * 2)\n:退出\n")
    check_equal("repl 单行执行与变量留存", (code, "6\n" in text), (0, True))

    # 注意：中言的「从 1 到 3」是左闭右开（跟 range 一样），只出 1、2
    code, text = repl_run("循环 i 从 1 到 3 {\n打印(i)\n}\n:退出\n")
    check_equal("repl 花括号续行", (code, "1\n2\n" in text and "3\n" not in text), (0, True))

    code, text = repl_run("函数 平方(n) {\n返回 n * n\n}\n打印(平方(5))\n:退出\n")
    check_equal("repl 函数定义后立即可调用", (code, "25\n" in text), (0, True))

    code, text = repl_run("打印(未定义)\n打印(\"还活着\")\n:退出\n")
    check_equal("repl 出错不退出会话", (code, "还没有定义" in text and "还活着" in text), (0, True))

    code, text = repl_run("设 乙 = 7\n:查看\n:重置\n打印(乙)\n:退出\n")
    check_equal("repl :查看 与 :重置", (code, "乙 = 7" in text and "还没有定义" in text), (0, True))

    code, text = repl_run("打印(\"a\")\n")  # 没有 :退出，输入直接断掉
    check_equal("repl 输入结束正常收尾", (code, "a\n" in text), (2, True))

    code, text = repl_run(":不存在的命令\n:退出\n")
    check_equal("repl 未知命令有提示", (code, "不认识的命令" in text), (0, True))

    # 死循环也要能被步数上限拦住，不能把 REPL 卡死
    code, text = repl_run("循环 i 从 1 到 100000000 {\n}\n打印(\"出来了\")\n:退出\n")
    check_equal("repl 死循环被资源上限拦住", (code, "跑得太久" in text and "出来了" in text), (0, True))

def main():
    print("=== 1. 语法与语义错误提示 ===")
    for name, src, stage, contains, line in ERRORS:
        check_error(name, src, stage, contains, line)

    print("=== 2. 程序输出（解释 + 编译 双后端对比）===")
    for c in CASES:
        if c["expected"] is None:
            continue
        run_case(c)

    print("=== 3. 类型推断 ===")
    program, result = analyze("""
设 数 = 5
设 名字 = "中言"
函数 加倍(值) {
    返回 值 * 2
}
函数 打招呼(谁) {
    打印("你好，", 谁)
}
打印(加倍(数))
打招呼(名字)
""")
    check_equal("加倍 参数类型", result.sigs["加倍"].params[0], "整数")
    check_equal("加倍 返回类型", result.sigs["加倍"].ret, "整数")
    check_equal("打招呼 参数类型", result.sigs["打招呼"].params[0], "文本")

    print("=== 4. 词法与语法边角 ===")
    from zy.lexer import tokenize
    toks = tokenize("设 甲 ＝ 1。")
    kinds = [t.kind for t in toks]
    check_true("中文等号与句号", kinds[0] == "关键字" and kinds[-2] in ("换行",),
               f"实际 {kinds}")
    try:
        tokenize('打印("没有收尾)')
        bad("文本缺引号", "本该报错")
    except ZyError as e:
        check_true("文本缺引号", "收尾" in e.message, e.message)

    print("=== 5. 汇编后端（x86-64）===")
    run_asm_cases()

    print("=== 6. 资源上限（拼接/追加/临时目录）===")
    run_guard_cases()

    print("=== 7. 编译器查找（自带 tcc / 工具目录）===")
    run_cc_lookup_cases()

    print("=== 8. 极端/边界输入 ===")
    for name, src, stage, contains, line in EXTREME_ERRORS:
        check_error(name, src, stage, contains, line)
    # 深嵌套：几百层括号必须被干净地拦成“嵌套太深”，不能甩 Python 递归异常
    try:
        analyze("打印(" + "1+" * 600 + "1)")
        bad("深嵌套表达式", "本该报“嵌套太深”")
    except ZyError as e:
        check_true("深嵌套表达式", "嵌套" in e.message, e.message)

    print("=== 9. 交互式解释器（repl）===")
    run_repl_cases()

    print()
    print("=" * 52)
    print(f"通过 {PASS} 项，失败 {FAIL} 项")
    if FAILURES:
        for name, detail in FAILURES:
            print(f"  ✗ {name}: {detail}")
        return 1
    print("全部通过 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
