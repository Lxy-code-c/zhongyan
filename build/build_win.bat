@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

echo ============================================
echo   中言工坊  Windows 打包（生成单个 exe）
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 goto nopython

echo [1/3] 安装 / 更新 PyInstaller ...
python -m pip install --upgrade pyinstaller
if errorlevel 1 goto fail

echo [2/3] 开始打包（第一次会慢一点，要一两分钟）...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name 中言工坊 ^
  --add-data "ide;ide" ^
  --add-data "examples;examples" ^
  --paths "." ^
  zhongyan.py
if errorlevel 1 goto fail

echo [3/3] 收尾 ...
if exist "dist\中言工坊.exe" copy /y "dist\中言工坊.exe" "中言工坊.exe" >nul
if exist "中言工坊.exe" (
  echo.
  echo 完成！可执行文件在： %CD%\中言工坊.exe
  echo 双击它就能打开中言工坊（不需要再装 Python）。
) else (
  echo 打包似乎没成功，请把上面的报错信息发给我。
)
echo.
pause
exit /b 0

:nopython
echo.
echo 没有找到 Python。请先安装 Python 3.8 以上版本：
echo    https://www.python.org/downloads/
echo 安装时记得勾选 "Add python.exe to PATH"。
echo.
pause
exit /b 1

:fail
echo.
echo 打包失败，请把上面的报错信息发给我。
echo.
pause
exit /b 1
