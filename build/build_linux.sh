#!/usr/bin/env bash
# 中言工坊 Linux 打包脚本：生成一个单文件可执行程序
set -e
cd "$(dirname "$0")/.."

echo "============================================"
echo "  中言工坊  Linux 打包"
echo "============================================"

PY=${PYTHON:-python3}
command -v "$PY" >/dev/null 2>&1 || { echo "没有找到 python3，请先安装"; exit 1; }

echo "[1/3] 安装 / 更新 PyInstaller ..."
"$PY" -m pip install --upgrade pyinstaller

echo "[2/3] 开始打包 ..."
"$PY" -m PyInstaller --noconfirm --clean --onefile \
  --name zhongyan \
  --add-data "ide:ide" \
  --add-data "examples:examples" \
  --paths "." \
  zhongyan.py

echo "[3/3] 收尾 ..."
cp -f dist/zhongyan ./zhongyan
chmod +x ./zhongyan
echo
echo "完成！运行：$(pwd)/zhongyan"
