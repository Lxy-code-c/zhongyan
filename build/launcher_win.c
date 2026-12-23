/* 中言工坊 Windows 启动器
 *
 * 作用：双击 中言工坊.exe 时，悄悄把同目录下 runtime\pythonw.exe 拉起来跑
 *       runtime\应用\zhongyan.py。用户机器上不需要装 Python。
 *
 * 编译（在没有 Windows 的机器上交叉编译）：
 *   zig cc -target x86_64-windows-gnu -O2 -Wl,--subsystem,windows launcher_win.c -o 中言工坊.exe -luser32
 */

#include <windows.h>

#define APP_SUBDIR   L"runtime"
#define PY_NAME      L"pythonw.exe"
#define SCRIPT_DIR   L"app"
#define SCRIPT_NAME  L"zhongyan.py"

static void die(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"中言工坊", MB_ICONERROR | MB_OK);
    ExitProcess(1);
}

/* 把 base + sep + tail 拼到 out（out 容量 cap 个 wchar） */
static void join(wchar_t *out, int cap, const wchar_t *base, const wchar_t *tail) {
    int i = 0, j = 0;
    while (base[i] && i < cap - 1) { out[i] = base[i]; i++; }
    if (i > 0 && out[i - 1] != L'\\' && i < cap - 1) { out[i++] = L'\\'; }
    while (tail[j] && i < cap - 1) { out[i++] = tail[j++]; }
    out[i] = 0;
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR cmdline, int show) {
    wchar_t exe[MAX_PATH * 2];
    wchar_t dir[MAX_PATH * 2];
    wchar_t py[MAX_PATH * 2];
    wchar_t script[MAX_PATH * 2];
    wchar_t workdir[MAX_PATH * 2];
    wchar_t cmd[MAX_PATH * 8];
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    int i, last;

    (void)hInst; (void)hPrev; (void)show;

    if (GetModuleFileNameW(NULL, exe, MAX_PATH * 2) == 0)
        die(L"读不到自己的位置，启动失败。");

    /* 取所在目录（去掉 \中言工坊.exe） */
    for (i = 0; exe[i]; i++) dir[i] = exe[i];
    dir[i] = 0;
    last = -1;
    for (i = 0; dir[i]; i++) if (dir[i] == L'\\') last = i;
    if (last > 0) dir[last] = 0;

    join(py, MAX_PATH * 2, dir, APP_SUBDIR L"\\" PY_NAME);
    join(script, MAX_PATH * 2, dir, APP_SUBDIR L"\\" SCRIPT_DIR L"\\" SCRIPT_NAME);
    join(workdir, MAX_PATH * 2, dir, APP_SUBDIR L"\\" SCRIPT_DIR);

    if (GetFileAttributesW(py) == INVALID_FILE_ATTRIBUTES)
        die(L"找不到 runtime\\pythonw.exe。\n\n"
            L"请把整个“中言工坊”文件夹解压出来再双击，不要在压缩包里直接运行。");
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES)
        die(L"找不到 runtime\\应用\\zhongyan.py。\n\n程序文件不完整，请重新解压一次。");

    /* 命令行： "pythonw.exe" "zhongyan.py"  —— 以后要透传参数，加在这里 */
    {
        int n = 0;
        cmd[n++] = L'"';
        for (i = 0; py[i]; i++) cmd[n++] = py[i];
        cmd[n++] = L'"';
        cmd[n++] = L' ';
        cmd[n++] = L'"';
        for (i = 0; script[i]; i++) cmd[n++] = script[i];
        cmd[n++] = L'"';
        cmd[n] = 0;
    }

    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE,
                        CREATE_NO_WINDOW, NULL, workdir, &si, &pi)) {
        die(L"启动失败：无法运行 runtime\\pythonw.exe。\n\n"
            L"可能是杀毒软件拦住了，或者文件夹权限不对。\n"
            L"也可以试试同目录下的“启动（备用）.bat”。");
    }

    /* 拉起就退出，别在任务管理器里留一个多余进程 */
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
