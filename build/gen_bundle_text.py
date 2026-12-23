#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 Windows 免安装版里的说明文件（UTF-8 with BOM + CRLF，记事本直接看得懂）。"""
import os
import sys

OUT = sys.argv[1]

README = """\
中言工坊 —— 中文编程学习工具   v0.9.1
================================================

【怎么用】

  双击“中言工坊.exe”，等两三秒，界面会在浏览器窗口里打开。
  没有弹窗、没有广告、不用安装、不用配置，也不会往系统里写东西。

  系统要求：64 位 Windows 8.1 / 10 / 11。
  （32 位系统、Windows 7 不支持——里面自带的 Python 3.12 不支持这些老系统。）

  如果你双击没反应，就双击“启动（备用）.bat”。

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

【构建 exe 需要 C 编译器】

  “运行”和“检查”跟在什么电脑上都能用，但要把程序编译成 exe，
  需要一个 C 编译器。想用的话：

    1. 打开 https://winlibs.com  下载最新的 Win64 版本（Release，zip 包）
    2. 解压，把里面的 mingw64 文件夹整个放进本目录的“工具”文件夹
       放好后路径应该像这样：工具\\mingw64\\bin\\gcc.exe
    3. 重新打开中言工坊，就能点“构建”了

  不放编译器也完全不影响学习和运行程序，只是不能导出 exe。

【目录说明】

  中言工坊.exe          启动器（239 KB，图标里那个橙色的“中”）
  启动（备用）.bat       exe 被拦截时的备用启动方式
  runtime\\pythonw.exe   自带的 Python 3.12（绿色版，不装进系统）
  runtime\\app\\          中言的编译器、界面、示例、文档都在这里
  工具\\                 放 C 编译器的地方（默认是空的）

【常见问题】

  Q：杀毒软件报警？
  A：启动器是自己编译的一个很小的 Windows 程序，只做一件事：
     把同目录下的 pythonw.exe 拉起来。如果被拦，用“启动（备用）.bat”。

  Q：360 提示“未知程序”？
  A：同上，选“允许”即可。程序不联网，只在本机 127.0.0.1 上开一个端口
     给界面用。

  Q：能带走吗？
  A：整个文件夹拷到 U 盘、另一台 Windows 电脑上都能直接双击运行。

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
把 C 编译器放这里（可选）
================================================

想把中言程序编译成 exe，需要一个 C 编译器。Windows 上最省事的是 winlibs 版 MinGW-w64：

  1. 打开 https://winlibs.com
  2. 下载 “Win64” 的 Release 版本（zip，大约 100~150 MB）
  3. 解压，把里面的 mingw64 文件夹整个复制到本文件夹里

放好之后，目录结构应该是：

  工具\\mingw64\\bin\\gcc.exe
  工具\\mingw64\\bin\\x86_64-w64-mingw32-gcc.exe

中言工坊启动时会自动找到它，不用填任何路径、不用改环境变量。

（不放也能用，只是“构建 exe”按钮会提示找不到编译器。）
"""


def write(name, text, bom=True):
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path) or OUT, exist_ok=True)
    # .bat 不能带 BOM，否则 cmd 会把第一行当成命令名的一部分报错
    enc = "utf-8-sig" if bom else "utf-8"
    with open(path, "w", encoding=enc, newline="\r\n") as f:
        f.write(text)
    return path


def main():
    for name, text, bom in (("说明.txt", README, True),
                            ("启动（备用）.bat", BAT, False),
                            (os.path.join("工具", "放编译器到这里.txt"), TOOLS, True)):
        print("写入", write(name, text, bom))


if __name__ == "__main__":
    main()
