#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 Windows 免安装版里的说明文件（UTF-8 with BOM + CRLF，记事本直接看得懂）。"""
import os
import sys

OUT = sys.argv[1]

README = """\
中言工坊 —— 中文编程学习工具   v0.9.7
================================================

【怎么用】

  双击“中言工坊.exe”，等两三秒，界面会在浏览器窗口里打开。
  没有弹窗、没有广告、不用安装、不用配置，也不会往系统里写东西。

  系统要求：64 位 Windows 8.1 / 10 / 11。
  （32 位系统、Windows 7 不支持——里面自带的 Python 3.12 不支持这些老系统。）

  如果你双击没反应，就双击“启动（备用）.bat”。
  如果浏览器里显示“127.0.0.1 拒绝连接”之类，双击“诊断模式（看报错）.bat”，
  它会留着黑窗口把启动过程打出来，方便看出卡在哪一步。

【这是什么】

  中言是一种用中文写程序的语言，这个文件夹里有一整套：

    写代码    左边选择“示例”可以先看别人怎么写
    运行      点“运行”，底下面板直接出结果
    检查      只查错不运行，报错会指出第几行第几列
    构建      把程序编译成真正的 exe，可以单独发给别人
    看代码    能看到中言翻译出来的 C 语言代码和 x86-64 汇编

  语言本身很小：变量、分支、循环、函数、列表，28 个内置函数。
  完整语法看 runtime\\app\\语言规范.md。

【报错看不懂怎么办】

  中言的报错是中文的，还会画出出错的源码片段：

    第 3 行第 5 列：变量“总合”没有定义
      > 3 |   总合 = 总合 + 分数
                      ^
    提示：是不是想写“总和”？中言区分每一个字。

【构建 exe：不用另装任何东西】

  这一版自带了一个 C 编译器（TinyCC 0.9.27，在 工具\\tcc 里，2 MB）。
  也就是说：双击打开，点“构建 exe”，就能直接拿到一个能单独运行的 exe，
  不需要装 Visual Studio、不需要装 MinGW、不需要联网。

  想用更快的编译器（可选）：把 winlibs 的 mingw64 解压进“工具”文件夹，
  中言工坊会优先用它（路径像 工具\\mingw64\\bin\\gcc.exe）。
  不弄也完全没关系，自带的那个已经够用。

【目录说明】

  中言工坊.exe          启动器（239 KB，图标里那个橙色的“中”）
  启动（备用）.bat       exe 被拦截时的备用启动方式
  runtime\\pythonw.exe   自带的 Python 3.12（绿色版，不装进系统）
  runtime\\app\\          中言的编译器、界面、示例、文档都在这里
  工具\\tcc\\             自带的 C 编译器（TinyCC 0.9.27，构建 exe 用）

【常见问题】

  Q：杀毒软件报警？
  A：启动器是自己编译的一个很小的 Windows 程序，只做一件事：
     把同目录下的 pythonw.exe 拉起来。如果被拦，用“启动（备用）.bat”。

  Q：360 提示“未知程序”？
  A：同上，选“允许”即可。程序不联网，只在本机 127.0.0.1 上开一个端口
     给界面用。

  Q：能带走吗？
  A：整个文件夹拷到 U 盘、另一台 Windows 电脑上都能直接双击运行。

  Q：双击后浏览器说“127.0.0.1 拒绝连接”，或者窗口里一片空白？
  A：这是 0.9.5 的一个毛病，0.9.6 已经修好了：以前 Edge 已经开着的时候，
     启动窗口那一步会立刻返回，程序误以为你关了窗口，就把后台服务关了，
     于是页面刚出来就变成“拒绝连接”。现在程序靠页面心跳判断你是否还开着，
     页面 25 秒还没连上会自动改用默认浏览器再开一次。
     如果你用的已经是 0.9.6 还遇到，双击“诊断模式（看报错）.bat”，
     再看同目录的 中言工坊.log，里面有一行“自检通过/失败”能直接说明问题。

  Q：端口被占用？
  A：中言工坊会自己从 8721 往后找空端口，不会冲突。

  Q：想彻底卸载？
  A：删掉这个文件夹就干净了。它不在注册表、AppData 里留任何东西
     （只有“构建”出来的 exe 会放在本目录的“构建结果”里）。

中言项目 · MIT License
"""

BAT = """\
@echo off
rem ZhongYan Studio - fallback launcher
rem Runs the bundled pythonw.exe on runtime\\app\\zhongyan.py (no console window).
start "" "%~dp0runtime\\pythonw.exe" "%~dp0runtime\\app\\zhongyan.py"
exit
"""

TOOLS = """\
这里已经装好了 C 编译器
================================================

  工具\\tcc\\tcc.exe 就是自带的编译器（TinyCC 0.9.27，官方发行版）。

  正常情况下你什么都不用做：中言工坊启动时会自动找到它，
  点“构建 exe”就能把 .zy 程序变成能单独运行的 exe。

  想换成更快的编译器（可选）：
    1. 打开 https://winlibs.com  下载 Win64 的 Release 版（zip，100~150 MB）
    2. 解压，把里面的 mingw64 文件夹整个放进“工具”文件夹
    3. 放好后的样子：工具\\mingw64\\bin\\gcc.exe
  中言工坊会优先用 MinGW（编出来的 exe 更小更快），找不到才用自带的 tcc。

  关于自带编译器：
    TinyCC 0.9.27，按 LGPL-2.1 分发，许可证见 工具\\tcc\\COPYING。
    这里放的是官方原版、未改动。源码：https://download.savannah.gnu.org/releases/tinycc/
"""

def write(name, text, bom=True):
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path) or OUT, exist_ok=True)
    # .bat 不能带 BOM，否则 cmd 会把第一行当成命令名的一部分报错
    enc = "utf-8-sig" if bom else "utf-8"
    with open(path, "w", encoding=enc, newline="\r\n") as f:
        f.write(text)
    return path


DIAG = """\
@echo off
chcp 65001 >nul
title 中言工坊 诊断模式
echo 正在启动中言工坊……（这个窗口别关，关了程序就退出了）
echo.
"%~dp0runtime\\python.exe" "%~dp0runtime\\app\\zhongyan.py"
echo.
echo 程序已退出。上面这些文字，连同本目录的 中言工坊.log 一起发给我，就能定位问题。
pause
"""


def main():
    for name, text, bom in (("说明.txt", README, True),
                            ("启动（备用）.bat", BAT, False),
                            ("诊断模式（看报错）.bat", DIAG, False),
                            (os.path.join("工具", "放编译器到这里.txt"), TOOLS, True)):
        print("写入", write(name, text, bom))


if __name__ == "__main__":
    main()
