#!/usr/bin/env bash
# 取官方 TinyCC 0.9.27 win64 预编译包（约 490 KB 压缩 / 2.0 MB 解开）
#
# 为什么用官方预编译包、而不是自己交叉编译：
#   自己交叉编译 tcc 只能编出 tcc.exe，缺 crt 与 libtcc1.a（那些要靠跑 tcc.exe 生成），
#   在 Linux 上又没法跑 Windows 程序验证。官方包里编译器、头文件、库全齐，
#   而且——比我们编出来的更可信。
#
# 用法：
#   ./build/fetch_tcc.sh [目标目录]      # 默认 /tmp/tcc-win64
# 产物：<目标目录>/tcc/{tcc.exe,include,lib,COPYING}
set -euo pipefail

DEST="${1:-/tmp/tcc-win64}"
URLS=(
  "https://download.savannah.gnu.org/releases/tinycc/tcc-0.9.27-win64-bin.zip"
  "https://savannah.gnu.org/download/tinycc/tcc-0.9.27-win64-bin.zip"
)
COPYING_URL="https://raw.githubusercontent.com/TinyCC/tinycc/mob/COPYING"

mkdir -p "$DEST"
ZIP="$DEST/tcc-win64.zip"

if [ ! -s "$ZIP" ] || [ "$(stat -c%s "$ZIP")" -lt 100000 ]; then
  ok=0
  for u in "${URLS[@]}"; do
    echo "→ 下载 $u"
    for n in 1 2 3; do
      if curl -fsSL --max-time 180 --retry 2 -o "$ZIP" "$u" && [ "$(stat -c%s "$ZIP")" -gt 100000 ]; then
        ok=1; break
      fi
      echo "  第 $n 次失败，重试…"; sleep 3
    done
    [ "$ok" = 1 ] && break
  done
  [ "$ok" = 1 ] || { echo "✗ 下载失败：检查网络后重跑" >&2; exit 1; }
fi

rm -rf "$DEST/tcc"
( cd "$DEST" && unzip -q -o tcc-win64.zip )

# 只留运行编译器必需的：tcc.exe + 头文件 + 库；去掉文档、示例、i386 版、动态库
rm -rf "$DEST/tcc/doc" "$DEST/tcc/examples" "$DEST/tcc/libtcc.dll" "$DEST/tcc/i386-win32-tcc.exe"
[ -f "$DEST/tcc/COPYING" ] || curl -fsSL --max-time 60 -o "$DEST/tcc/COPYING" "$COPYING_URL" || true

echo "✓ 就绪：$DEST/tcc"
du -sh "$DEST/tcc"
ls "$DEST/tcc"
