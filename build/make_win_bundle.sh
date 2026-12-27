#!/usr/bin/env bash
# 打 Windows 免安装版（在 Linux 上交叉编译，全程不需要 Windows 机器）
#
# 前置：
#   1. 一个 zig 可执行文件（用来交叉编译启动器）——用 ZIG 环境变量指向它
#   2. python-3.12.x-embed-amd64.zip —— 用 PYEMBED 环境变量指向它
#   3. 官方 TinyCC win64 包 —— 用 TCCWIN 环境变量指向含 tcc.exe 的目录
#      （没有就先跑 ./build/fetch_tcc.sh 自动下载）
# 用法：
#   ZIG=/path/to/zig PYEMBED=/tmp/py-embed.zip TCCWIN=/tmp/tcc-win64/tcc ./build/make_win_bundle.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
ZIG="${ZIG:-zig}"
PYEMBED="${PYEMBED:?请设置 PYEMBED 指向 python-3.12.x-embed-amd64.zip}"
# 版本号不再手写：直接读 zy/driver.py 里的 VERSION，避免改了代码忘了改这里
VER="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$ROOT/zy/driver.py" | head -1)"
[ -n "$VER" ] || { echo "读不到 zy/driver.py 里的 VERSION"; exit 1; }

# 自带 C 编译器：官方 TinyCC win64 包（没有就自动下载）
TCCWIN="${TCCWIN:-/tmp/tcc-win64/tcc}"
if [ ! -f "$TCCWIN/tcc.exe" ]; then
    echo "→ 没找到自带编译器，先下载官方 TinyCC"
    "$HERE/fetch_tcc.sh" /tmp/tcc-win64 >/dev/null
    TCCWIN=/tmp/tcc-win64/tcc
fi
NAME="中言工坊-${VER}-Windows免安装版"
OUT="$ROOT/dist/$NAME"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "== 1/6 交叉编译启动器（图标 + 版本信息一起打进去）=="
# 版本资源跟着 zy/driver.py 的 VERSION 走，不再手改 app.rc：
# 0.9.6~0.9.8 就是漏了这一步，右键看 exe 属性一直显示 0.9.7。
RC="$WORK/app.rc"
sed -e "s/^ FILEVERSION .*/ FILEVERSION ${VER//./,},0/" \
    -e "s/^ PRODUCTVERSION .*/ PRODUCTVERSION ${VER//./,},0/" \
    -e "s/\"FileVersion\", \"[^\"]*\"/\"FileVersion\", \"$VER\"/" \
    -e "s/\"ProductVersion\", \"[^\"]*\"/\"ProductVersion\", \"$VER\"/" \
    "$HERE/app.rc" > "$RC"
# 图标用相对路径引用，所以把 ico 一起放进 $WORK（rc 文件里写绝对路径会被 zig rc
# 按本地代码页解码，路径里有中文就找不到文件）
cp "$HERE/app.ico" "$WORK/app.ico"
# 注意 -- ：zig 会把以 / 开头的参数当成 Windows 风格选项，
# 绝对路径不隔一个 -- 就会被吃成选项，rc 直接打 Usage 退出
"$ZIG" rc -- "$RC" "$WORK/app.res"
"$ZIG" cc -target x86_64-windows-gnu -O2 -Wl,--subsystem,windows \
    "$HERE/launcher_win.c" "$WORK/app.res" -o "$WORK/中言工坊.exe"

echo "== 2/6 准备嵌入式 Python =="
mkdir -p "$WORK/py"
( cd "$WORK/py" && unzip -q "$PYEMBED" )
# 把 app 目录写进 ._pth，保证 import zy 一定找得到
printf 'python312.zip\n.\napp\n\n# Uncomment to run site.main() automatically\n#import site\n' \
    > "$WORK/py/python312._pth"

echo "== 3/6 组装目录（含自带 C 编译器）=="
rm -rf "$OUT"
mkdir -p "$OUT/runtime/app" "$OUT/工具"
cp "$WORK/中言工坊.exe" "$OUT/中言工坊.exe"
cp -r "$WORK/py/." "$OUT/runtime/"
cp -r "$ROOT/zy" "$ROOT/ide" "$ROOT/examples" "$ROOT/tests" "$OUT/runtime/app/"
mkdir -p "$OUT/工具/tcc"
cp "$TCCWIN/tcc.exe" "$TCCWIN/COPYING" "$OUT/工具/tcc/" 2>/dev/null || cp "$TCCWIN/tcc.exe" "$OUT/工具/tcc/"
cp -r "$TCCWIN/include" "$TCCWIN/lib" "$OUT/工具/tcc/"
cp "$ROOT/zhongyan.py" "$ROOT/README.md" "$ROOT/语言规范.md" "$OUT/runtime/app/"
find "$OUT/runtime/app" -name "__pycache__" -type d -prune -exec rm -rf {} +

echo "== 4/6 写说明与备用启动 =="
python3 "$HERE/gen_bundle_text.py" "$OUT"

echo "== 5/6 打包 =="
cd "$ROOT/dist"
rm -f "$NAME.zip"
zip -qr "$NAME.zip" "$NAME"

echo "== 6/6 完成 =="
du -sh "$OUT" "$NAME.zip"
