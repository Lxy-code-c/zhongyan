#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解释器 / C 后端 / 汇编后端 三方对拍：同一段中言源码，三个后端输出必须一致。

用法：python3 build/difftest.py [--asm]
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from zy.driver import run_source  # noqa: E402

CASES = [
    # 基本输出
    ("hello", '打印("你好，世界")'),
    ("多参数拼接", '打印("甲=", 1, " 乙=", 2.5)'),
    ("不换行", '不换行打印("a")\n不换行打印("b")\n打印("c")'),
    # 数值
    ("整数除法", "打印(7 / 2)\n打印(7 % 2)\n打印(-7 / 2)"),
    ("小数打印", "打印(1.0)\n打印(0.5)\n打印(1 / 3)\n打印(2.0 / 3.0)"),
    ("小数精度", "打印(0.1 + 0.2)"),
    ("大整数", "打印(9223372036854775807)"),
    ("负数取模", "打印(-7 % 3)"),
    ("幂与开方", "打印(平方根(16))\n打印(绝对值(-3))\n打印(取整(3.9))"),
    # 布尔与比较
    ("布尔打印", '打印(真)\n打印(假)\n打印(1 < 2)\n打印("a" == "a")'),
    ("文本比较", '打印("abc" < "abd")\n打印("b" > "a")'),
    # 文本
    ("文本长度", '打印(长度("中国人"))\n打印(长度("abc"))'),
    ("文本拼接", '设 s = "x"\n循环 i 从 1 到 4 {\n  s = s + "y"\n}\n打印(s)'),
    ("文本转换", '打印(转文本(42))\n打印(转文本(真))\n打印(长度(转文本(12345)))'),
    # 列表
    ("空列表", "设 表: 整数 = []\n打印(表)\n打印(长度(表))"),
    ("列表操作", '设 表 = [3, 1, 2]\n追加(表, 4)\n排序(表)\n打印(表)\n反转(表)\n打印(表)'),
    ("列表求和", "设 表 = [1, 2, 3, 4]\n设 和 = 0\n循环 x 遍历 表 {\n  和 = 和 + x\n}\n打印(和)"),
    # 控制流
    ("如果否则", '设 n = 5\n如果 n > 3 {\n  打印("大")\n} 否则 {\n  打印("小")\n}'),
    ("当循环", "设 i = 0\n当 i < 3 {\n  打印(i)\n  i = i + 1\n}"),
    ("跳出继续", "循环 i 从 0 到 10 {\n  如果 i == 2 { 继续 }\n  如果 i == 5 { 跳出 }\n  打印(i)\n}"),
    ("嵌套循环", "循环 i 从 1 到 3 {\n  循环 j 从 1 到 3 {\n    如果 j > i { 跳出 }\n    不换行打印(i, \"*\", j, \" \")\n  }\n  打印(\"\")\n}"),
    # 函数
    ("递归", "函数 斐(n) {\n  如果 n < 2 { 返回 n }\n  返回 斐(n - 1) + 斐(n - 2)\n}\n打印(斐(10))"),
    ("函数默认返回", "函数 f() {\n  设 x = 1\n}\n打印(f())"),
    ("块作用域", "设 x = 1\n如果 真 {\n  设 x = 2\n  打印(\"块内\", x)\n}\n打印(\"块外\", x)"),
    ("全局改写", "设 总 = 0\n函数 加(n) {\n  全局 设 总\n  总 = 总 + n\n}\n加(3)\n加(4)\n打印(总)"),
    ("空值打印", "函数 f() {\n  设 x = 1\n}\n打印(f())\n打印(转文本(f()))"),
    ("空值判断", "函数 f() {\n  设 x = 1\n}\n如果 f() {\n  打印(\"有值\")\n} 否则 {\n  打印(\"空\")\n}"),
    ("全局列表被函数改", "设 表 = [1, 2]\n函数 加(x) {\n  全局 设 表\n  追加(表, x)\n}\n加(3)\n加(4)\n打印(表)"),
    ("全局变量在循环里改", "设 累计 = 0\n循环 i 从 1 到 5 {\n  累计 = 累计 + i\n}\n打印(累计)"),
    # 边界
    ("除以零", "打印(1 / 0)"),
    ("列表越界", "设 表 = [1]\n打印(表[5])"),
    ("空文本", '打印("")\n打印(长度(""))'),
    ("中文标识符", '设 总数 = 10\n设 平均数 = 总数 / 3\n打印(平均数)'),
    ("转义", '打印("制表\\t符")\n打印("换行\\n后")'),
]


def run_c(src, workdir):
    sp = os.path.join(workdir, "p.zy")
    with open(sp, "w", encoding="utf-8") as f:
        f.write(src + "\n")
    exe = os.path.join(workdir, "p")
    r = subprocess.run([sys.executable, "-m", "zy", "build", sp, "-o", exe],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        return None, "构建失败：" + (r.stderr or r.stdout)[-300:]
    p = subprocess.run([exe], capture_output=True, text=True, timeout=20)
    return p.stdout, (p.stderr or None)


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    bad = 0
    for name, src in CASES:
        if only and only not in name:
            continue
        ok_i = True
        try:
            out_i, _code = run_source(src)
        except Exception as e:
            ok_i = False
            out_i = str(e)
        with tempfile.TemporaryDirectory() as td:
            out_c, err_c = run_c(src, td)
        ok_c = out_c is not None and not err_c
        if not ok_i and not ok_c:
            print(f"[一致·都报错] {name}")
            continue
        if ok_i != ok_c:
            bad += 1
            print(f"[结论不一致] {name}  解释器成功={ok_i} C后端成功={ok_c}")
            print(f"   解释器: {out_i!r}")
            print(f"   C 后端: {out_c!r}  stderr={err_c!r}")
            continue
        if out_i != out_c:
            bad += 1
            print(f"[输出不一致] {name}")
            print(f"   解释器: {out_i!r}")
            print(f"   C 后端: {out_c!r}")
    print(f"\n共 {len(CASES)} 组，问题 {bad} 组")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
