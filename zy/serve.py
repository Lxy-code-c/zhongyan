# -*- coding: utf-8 -*-
"""中言工坊的本地服务：给图形界面提供运行、检查、编译、看代码的接口。

设计要点：
* 只用 Python 标准库，不装任何东西就能跑
* 默认只监听 127.0.0.1，别人连不上
* 构建出来的可执行文件通过一次性令牌下载，路径不外泄
"""

from __future__ import annotations

import io
import json
import os
import platform
import secrets
import shutil
import subprocess

# 单次编译的硬超时（秒）：正常单文件程序 1~3 秒就编译完，60 秒已经非常宽松
COMPILE_TIMEOUT_SEC = 60
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import builtins as zy_builtins
from .driver import VERSION, analyze
from .errors import ZyError
from .interp import Interpreter

def _base_dir():
    """源码运行时是项目根目录；被 PyInstaller 打包后是解包目录（资源在里面），
    而“构建结果”要放到 exe 旁边，用户在资源管理器里才好找。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _exe_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return _base_dir()


BASE_DIR = _base_dir()
IDE_DIR = os.path.join(BASE_DIR, "ide")
EXAMPLES_DIR = os.path.join(BASE_DIR, "examples")

DOWNLOADS = {}
_DOWNLOAD_ORDER = []
BUILD_DIR = None

# ---------- 资源与请求上限（都是给本机“自己人”用的，防的是恶意网页跨站打进来）----------
MAX_BODY = 8 * 1024 * 1024          # 请求体上限 8 MiB，再大一律 413

# 页面心跳：界面每几秒 ping 一次，用来判断“窗口还开着吗”。
# 为什么需要它：Windows 上 Edge 已经在运行时，msedge.exe --app=… 会把手柄交给
# 现有进程然后立刻退出（返回 0）。旧逻辑把“子进程退出”当成“用户关了窗口”，
# 于是把服务 shutdown 了——用户那边页面刚画出来就是 ERR_CONNECTION_REFUSED。
_HB = {"first": 0.0, "last": 0.0}
_HB_LOCK = threading.Lock()
IDLE_EXIT_SECONDS = int(os.environ.get("ZY_IDLE_EXIT", "120"))   # 这么久没有心跳就认为窗口关了（可用 ZY_IDLE_EXIT 调，测试用）
FIRST_PING_WAIT = int(os.environ.get("ZY_FIRST_PING_WAIT", "25"))  # 开窗后等这么久还没连上来就兜底换默认浏览器
MAX_OUTPUT = 8 * 1024 * 1024        # 单次运行输出上限 8 MiB，超出立即中断
MAX_CONCURRENT_JOBS = 4             # 同时进行的运行/编译任务数上限
MAX_DOWNLOADS = 20                  # 下载令牌保留个数，超出的丢最早的
_NAME_BAD = '\\/:*?"<>|'
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL"} | \
                {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}

_JOBS = threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)


class OutputTooLarge(Exception):
    """程序输出超过上限（多半是死循环里一直打印）。"""


class CappedBuffer(io.StringIO):
    """带上限的输出缓冲：超过 MAX_OUTPUT 立刻抛错，避免把内存吃光。"""

    def __init__(self, limit=MAX_OUTPUT):
        super().__init__()
        self.limit = limit

    def write(self, s):
        if self.tell() + len(s) > self.limit:
            raise OutputTooLarge()
        return super().write(s)


def safe_program_name(raw):
    """把用户在界面上起的名字变成安全的文件名（去分隔符、去保留设备名）。"""
    name = (raw or "程序").strip() or "程序"
    name = "".join(c for c in name if c not in _NAME_BAD and ord(c) >= 32)
    name = name.strip(" .")[:64] or "程序"
    if name.split(".")[0].upper() in _WIN_RESERVED:
        name = "_" + name
    return name


def remember_download(token, path):
    DOWNLOADS[token] = path
    _DOWNLOAD_ORDER.append(token)
    while len(_DOWNLOAD_ORDER) > MAX_DOWNLOADS:
        DOWNLOADS.pop(_DOWNLOAD_ORDER.pop(0), None)


def output_dir():
    """构建产物放哪：优先放在程序旁边的“构建结果”，不可写就用临时目录。"""
    global BUILD_DIR
    if BUILD_DIR:
        return BUILD_DIR
    candidates = [os.path.join(_exe_dir(), "构建结果"),
                  os.path.join(os.path.expanduser("~"), "中言构建结果")]
    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            probe = os.path.join(path, ".write_test")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
            BUILD_DIR = path
            return path
        except Exception:
            continue
    import tempfile
    BUILD_DIR = tempfile.mkdtemp(prefix="zy_build_")
    return BUILD_DIR


def find_cc():
    from .cli import find_cc as _find
    return _find("native")


def cc_extra_flags(cc, target="native"):
    from .cli import cc_extra_flags as _flags
    return _flags(cc, target)


def err_payload(e: ZyError):
    return e.to_dict()


def _bad_request(message):
    return {"ok": False, "error": {"stage": "请求", "line": 0, "col": 0,
                                   "message": message, "hint": ""}}


def _code_of(payload):
    """取代码文本；类型不对（数字/列表/空）返回 (文本, 错误)。"""
    code = payload.get("code", "")
    if code is None:
        return "", None
    if not isinstance(code, str):
        return "", _bad_request("代码必须是一段中言程序文本，不能是数字、列表或别的东西")
    return code, None


def _inputs_of(payload):
    """输入参数必须是字符串列表，否则按空处理，避免脏数据把运行搞崩。"""
    inputs = payload.get("inputs") or []
    if not isinstance(inputs, list):
        inputs = []
    return [str(x) for x in inputs]


def handle_run(payload):
    code, bad = _code_of(payload)
    if bad:
        return bad
    inputs = _inputs_of(payload)
    buf = CappedBuffer()
    t0 = time.time()
    try:
        program = analyze(code)[0]
        interp = Interpreter(program, code, inputs=inputs, out=buf, max_steps=40_000_000)
        interp.run()
    except OutputTooLarge:
        return {"ok": False, "output": buf.getvalue(),
                "error": {"stage": "运行", "line": 0, "col": 0,
                          "message": f"程序输出太多（超过 {MAX_OUTPUT // 1048576} MB），已经停下",
                          "hint": "多半是循环里一直在打印，检查一下循环条件"},
                "ms": int((time.time() - t0) * 1000)}
    except ZyError as e:
        return {"ok": False, "output": buf.getvalue(), "error": err_payload(e),
                "ms": int((time.time() - t0) * 1000)}
    except SystemExit as ex:
        return {"ok": True, "output": buf.getvalue(), "ms": int((time.time() - t0) * 1000),
                "note": f"程序以退出码 {ex.code} 结束"}
    except RecursionError:
        return {"ok": False, "output": buf.getvalue(),
                "error": {"stage": "运行", "line": 0, "col": 0,
                          "message": "函数调用层数太多（递归没有出口？）", "hint": ""},
                "ms": int((time.time() - t0) * 1000)}
    except MemoryError:
        # 拼接/追加的上限已经拦掉大部分情况，这里兜住漏网的巨大分配，
        # 免得整个 IDE 进程被系统直接杀掉、用户只看到窗口消失
        return {"ok": False, "output": buf.getvalue(),
                "error": {"stage": "运行", "line": 0, "col": 0,
                          "message": "内存不够用了，程序要占的空间太大",
                          "hint": "少用 s = s + s 这类倍增写法，列表不要一次堆几十万条"},
                "ms": int((time.time() - t0) * 1000)}
    return {"ok": True, "output": buf.getvalue(), "ms": int((time.time() - t0) * 1000)}


def _too_deep(stage="检查"):
    return {"ok": False, "error": {"stage": stage, "line": 0, "col": 0,
                                   "message": "代码嵌套层数太多（括号或表达式套得太深）",
                                   "hint": "拆成几步写，别把一整串括号叠在一起"}}


def handle_check(payload):
    code, bad = _code_of(payload)
    if bad:
        return bad
    try:
        program, result = analyze(code)
    except ZyError as e:
        return {"ok": False, "error": err_payload(e)}
    except RecursionError:
        return _too_deep("检查")
    funcs = "、".join(f"{n}({', '.join(s.params)})" for n, s in result.sigs.items())
    info = f"检查通过：{len(program.body)} 条顶层语句"
    if funcs:
        info += f" · 函数：{funcs}"
    return {"ok": True, "info": info}


def handle_emit(payload):
    code, bad = _code_of(payload)
    if bad:
        return bad
    kind = payload.get("kind", "c")
    if not isinstance(kind, str) or kind not in ("c", "asm"):
        kind = "c"
    try:
        if kind == "asm":
            from .asmgen import AsmGenerator
            program, result = analyze(code)
            text = AsmGenerator(program, result, code).generate()
        else:
            from .cgen import CCGenerator
            program, result = analyze(code)
            text = CCGenerator(program, result, code).generate()
    except ZyError as e:
        return {"ok": False, "error": err_payload(e)}
    except RecursionError:
        return _too_deep("生成")
    return {"ok": True, "text": text}


def handle_build(payload):
    code, bad = _code_of(payload)
    if bad:
        return bad
    name = payload.get("name")
    if not isinstance(name, str):
        name = "程序"
    name = safe_program_name(name)
    backend = payload.get("backend", "c")
    if not isinstance(backend, str) or backend not in ("c", "asm"):
        backend = "c"
    t0 = time.time()
    try:
        if backend == "asm":
            from .asmgen import AsmGenerator
            program, result = analyze(code)
            text = AsmGenerator(program, result, code).generate()
        else:
            from .cgen import CCGenerator
            program, result = analyze(code)
            text = CCGenerator(program, result, code).generate()
    except ZyError as e:
        return {"ok": False, "error": err_payload(e), "log": ""}
    except RecursionError:
        return dict(_too_deep("生成"), log="")

    out_dir = output_dir()
    is_win = os.name == "nt"
    exe_name = name + (".exe" if is_win else "")
    exe_path = os.path.join(out_dir, exe_name)

    cc = find_cc()
    if not cc:
        return {"ok": False, "log": "没有找到 C 编译器",
                "error": {"stage": "编译", "line": 0, "col": 0,
                          "message": "这台电脑上没有找到 C 编译器，暂时无法生成可执行文件",
                          "hint": "免安装版自带 tcc（应该在“工具/tcc”里）；也可以把 MinGW 解压到"
                                  "程序旁边的“工具”文件夹，或用 ZY_CC 指定编译器路径。"
                                  "程序“运行”按钮不依赖编译器，可以照常用。"}}

    work = os.path.join(out_dir, "_中间文件")
    os.makedirs(work, exist_ok=True)
    src = os.path.join(work, name + (".c" if backend == "c" else ".s"))
    with open(src, "w", encoding="utf-8") as f:
        f.write(text)
    cmd = [cc, src, "-O2", "-o", exe_path] + cc_extra_flags(cc, "win" if is_win else "native")
    if backend == "asm" and not is_win:
        cmd.append("-no-pie")
    try:
        # 编译一定要有上限：源码里写一个超大数组/超长初始化的 .zy，编译器能在
        # 这一步卡几分钟，请求一直挂着、线程一直被占（本机编译没有别人限制我们）。
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=COMPILE_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        return {"ok": False, "log": "",
                "error": {"stage": "编译", "line": 0, "col": 0,
                          "message": "编译超过 %d 秒，已中止" % COMPILE_TIMEOUT_SEC,
                          "hint": "程序太大或编译器卡住了；先拆小一点，或检查有没有超大数组、巨长初始化"}}
    if proc.returncode != 0:
        log = (proc.stderr or proc.stdout or "")[:4000]
        return {"ok": False, "log": log,
                "error": {"stage": "编译", "line": 0, "col": 0,
                          "message": "C 编译器报错了（这属于中言编译器的问题，请把这段日志反馈）",
                          "hint": log.splitlines()[0] if log else ""}}
    size = os.path.getsize(exe_path)
    token = secrets.token_urlsafe(12)
    remember_download(token, exe_path)
    size_text = f"{size / 1024:.0f} KB" if size < 1024 * 1024 else f"{size / 1048576:.1f} MB"
    return {"ok": True, "file": exe_name, "size": size_text,
            "ms": int((time.time() - t0) * 1000),
            "url": f"/download/{token}", "path": exe_path}


def handle_examples(_payload=None):
    items = []
    if os.path.isdir(EXAMPLES_DIR):
        for name in sorted(os.listdir(EXAMPLES_DIR)):
            if name.endswith(".zy"):
                try:
                    with open(os.path.join(EXAMPLES_DIR, name), "r", encoding="utf-8") as f:
                        items.append({"name": name, "code": f.read()})
                except OSError:
                    pass
    return {"items": items}


class Handler(BaseHTTPRequestHandler):
    server_version = "ZhongYan/" + VERSION

    def log_message(self, fmt, *args):
        pass   # 安静一点

    # ---------- 响应工具 ----------
    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, ctype="application/octet-stream", download=None):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self._not_found()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if download:
            from urllib.parse import quote
            self.send_header("Content-Disposition",
                             f"attachment; filename*=UTF-8''{quote(download)}")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            return None            # 400：长度非法
        if length > MAX_BODY:
            return None            # 413：太大了
        if not length:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        return data

    # ---------- 只认本机、只认同源：挡住随便哪个网页对 127.0.0.1 发请求 ----------
    def guard(self):
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        host = (self.headers.get("Host") or "").strip().lower()
        if host and host not in hosts:
            return False                     # 防 DNS 重绑定
        origin = (self.headers.get("Origin") or "").strip().lower()
        # Origin: null 是 sandboxed iframe / file:// 之类，一律不放行：
        # 本机页面自己发的请求一定带得到真实的 http://127.0.0.1:端口。
        if origin == "null":
            return False
        if origin and origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
            return False                     # 防别的网站跨站调用
        # 现代浏览器还会带 Sec-Fetch-Site：<img>/<link>/<form> 这类「简单请求」
        # 不带 Origin，但会老老实实写 cross-site，靠它兜住。
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs == "cross-site":
            return False
        return True

    def reject(self, code, message):
        self.send_json({"ok": False, "error": {"stage": "请求", "line": 0, "col": 0,
                                              "message": message, "hint": ""}}, code)

    def _not_found(self):
        self.send_json({"ok": False, "error": {"stage": "请求", "line": 0, "col": 0,
                                              "message": "没有这个接口", "hint": ""}}, 404)

    # ---------- 路由 ----------
    def do_GET(self):
        if not self.guard():
            return self.reject(403, "这个请求不是中言工坊自己发出的，已拒绝")
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self.send_file(os.path.join(IDE_DIR, "index.html"), "text/html; charset=utf-8")
        if path == "/app.css":
            return self.send_file(os.path.join(IDE_DIR, "app.css"), "text/css; charset=utf-8")
        if path == "/app.js":
            return self.send_file(os.path.join(IDE_DIR, "app.js"), "application/javascript; charset=utf-8")
        if path == "/api/ping":
            # probe=1 是服务自己的连通性自检，不能算“页面还开着”，否则开窗失败时
            # 兜底逻辑（换默认浏览器）永远不会触发。
            if "probe=1" not in self.path:
                touch_heartbeat()
            return self.send_json({"ok": True, "app": "zhongyan", "version": VERSION})
        if path == "/api/close":
            # 只回一句话，不关服务：GET 是最容易被跨站触发的方法
            # （一张 <img src="http://127.0.0.1:端口/api/close"> 就能发出来，
            #   而且不带 Origin）。真正关服务只认页面关闭时的 POST sendBeacon。
            self.send_json({"ok": True, "note": "关闭请用 POST /api/close"})
            return
        if path == "/api/info":
            from .cli import cc_label as _label, cc_version as _ver
            cc = find_cc() or ""
            return self.send_json({
                "version": VERSION,
                "platform": platform.platform(),
                "cc": cc,
                "cc_label": _label(cc) if cc else "",
                "cc_version": _ver(cc) if cc else "",
                "python": sys.version.split()[0],
            })
        if path == "/api/examples":
            return self.send_json(handle_examples())
        if path == "/api/builtins":
            return self.send_json({"items": zy_builtins.catalog()})
        if path.startswith("/download/"):
            token = path[len("/download/"):]
            target = DOWNLOADS.get(token)
            if not target or not os.path.exists(target):
                return self._not_found()
            return self.send_file(target, download=os.path.basename(target))
        return self._not_found()

    def do_POST(self):
        if not self.guard():
            return self.reject(403, "这个请求不是中言工坊自己发出的，已拒绝")
        path = self.path.split("?")[0]
        if path == "/api/close":
            # 页面关闭时用 sendBeacon 发到这里，服务立刻退出，不留后台进程
            try:
                self.send_json({"ok": True})
            finally:
                threading.Thread(target=_exit_soon, daemon=True).start()
            return
        payload = self.read_json()
        if payload is None:
            return self.reject(413, f"请求内容太大或格式不对（上限 {MAX_BODY // 1048576} MB）")
        routes = {
            "/api/run": handle_run,
            "/api/check": handle_check,
            "/api/build": handle_build,
            "/api/emit": handle_emit,
        }
        fn = routes.get(path)
        if not fn:
            return self._not_found()
        # 运行与编译都要占 CPU，最多同时 4 个，多了直接告诉界面“忙”
        if not _JOBS.acquire(blocking=False):
            return self.reject(503, "同时进行的任务太多，等前面那几个跑完再点")
        try:
            result = fn(payload)
        except Exception as e:      # 兜底，别让界面白屏
            import traceback
            traceback.print_exc()
            result = {"ok": False, "error": {"stage": "内部", "line": 0, "col": 0,
                                             "message": f"中言工坊内部出错：{e}", "hint": ""}}
        finally:
            _JOBS.release()
        self.send_json(result)


def pick_port(start=8721, tries=30):
    import socket
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def touch_heartbeat():
    now = time.time()
    with _HB_LOCK:
        if not _HB["first"]:
            _HB["first"] = now
        _HB["last"] = now


def heartbeat_state():
    with _HB_LOCK:
        return _HB["first"], _HB["last"]


def _exit_soon():
    time.sleep(0.3)
    os._exit(0)


def start_watchdog(url):
    """看守：页面一直在 ping 就活着；页面没了就退出；一直连不上就兜底开默认浏览器。"""
    def run():
        deadline = time.time() + FIRST_PING_WAIT
        rescued = False
        while True:
            time.sleep(1)
            first, last = heartbeat_state()
            if not first:
                if not rescued and time.time() > deadline:
                    rescued = True
                    print("页面没有连上来，改用默认浏览器打开：", url)
                    try:
                        webbrowser.open(url)
                    except Exception:
                        pass
                continue
            if time.time() - last > IDLE_EXIT_SECONDS:
                print("页面已经关掉了，服务退出。")
                os._exit(0)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _self_probe(port):
    """起服务后自己连一次，把结果写进日志。
    万一用户那边还是“拒绝连接”，这份日志能直接看出是服务没起来还是浏览器没打开。"""
    def run():
        time.sleep(0.6)
        try:
            import urllib.request
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping?probe=1", timeout=3) as r:
                body = r.read(200).decode("utf-8", "replace")
            print(f"自检通过：127.0.0.1:{port} 可达 {body}（Python {platform.python_version()} / {platform.platform()}）")
        except Exception as e:
            print(f"自检失败：127.0.0.1:{port} 连不上（{e}）")

    threading.Thread(target=run, daemon=True).start()


def wait_until_interrupt():
    """服务窗口开在浏览器里时，主线程就在这里陪着，直到用户关掉程序。"""
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def notify(win_title, text):
    """没有控制台（pythonw / 打包 exe）时，用系统弹窗告诉用户出了什么事。"""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, win_title, 0x40)
            return
        except Exception:
            pass
    print(text)


def lock_path():
    """端口记录文件按用户区分，别让同一台机器上的其他账号塞一个假文件。"""
    import tempfile
    tag = str(os.getuid()) if hasattr(os, "getuid") else \
        "".join(c for c in os.environ.get("USERNAME", "u") if c.isalnum()) or "u"
    return os.path.join(tempfile.gettempdir(), f"zhongyan-ide-{tag}.port")


def running_port():
    """上一次启动的中言工坊还活着吗？活着就把端口号返回去。"""
    path = lock_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            port = int(f.read().strip())
        if not 0 < port < 65536:
            return 0
    except Exception:
        return 0
    import socket
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.6) as s:
            s.sendall(b"GET /api/ping HTTP/1.0\r\n"
                      b"Host: 127.0.0.1:" + str(port).encode() + b"\r\n\r\n")
            data = s.recv(512)
        head, _, body = data.partition(b"\r\n\r\n")
        first_line = head.split(b"\r\n")[0]
        # 光有 200 不够，得确实是中言工坊在应答
        if b" 200 " in first_line and b"zhongyan" in body:
            return port
    except Exception:
        pass
    return 0


def main(argv=None):
    argv = list(argv or [])
    no_browser = "--no-browser" in argv

    # 已经开着一个了？那就不再起第二个，直接把那个窗口叫到前面来
    old_port = running_port()
    if old_port and not no_browser:
        url = f"http://127.0.0.1:{old_port}/"
        print(f"中言工坊已经在运行：{url}")
        proc = launch_app_window(url)
        if proc is not None and proc != "tab":
            try:
                proc.wait(timeout=8)     # 只等一小会儿，别把自己挂在这儿
            except Exception:
                pass
        return 0

    port = pick_port()
    if not port:
        notify("中言工坊", "端口都被占用了（8721 往后试了 30 个），请关掉一些程序再试。")
        return 1
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"中言工坊已启动：{url}")
    print("按 Ctrl+C 可以关闭服务。")
    try:
        with open(lock_path(), "w", encoding="utf-8") as f:
            f.write(str(port))
    except Exception:
        pass
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    _self_probe(port)

    if no_browser:
        wait_until_interrupt()
    else:
        # 1) 有 pywebview 就用原生窗口（最像桌面程序）
        webview_ok = False
        try:
            import webview  # type: ignore
            webview.create_window("中言工坊", url, width=1280, height=840,
                                  min_size=(900, 600), background_color="#0d1016")
            webview.start()
            webview_ok = True
        except Exception:
            webview_ok = False
        if not webview_ok:
            # 2) 用 Chrome / Edge 的应用窗口模式
            start_watchdog(url)
            proc = launch_app_window(url)
            if proc is None:
                # 3) 什么都没有：至少告诉用户地址，别对着空气
                notify("中言工坊已启动",
                       "没有找到 Chrome 或 Edge。\n\n"
                       "请打开浏览器，手动访问：\n" + url + "\n\n"
                       "（这个窗口可以关掉，程序会继续在后台开着）")
            elif proc != "tab":
                # 这里**不能**用“子进程退出”判断窗口关了：
                # Edge 已经开着时，--app 会交给现有进程并立刻退出（返回 0），
                # 那样我们会误以为用户关了窗口，把服务一关，用户页面就成“拒绝连接”。
                # 所以只等一小会儿（真报错了会以非 0 退出），之后交给心跳看守。
                try:
                    code = proc.wait(timeout=8)
                    if code != 0:
                        print("应用窗口没能打开（退出码 %s），改用默认浏览器。" % code)
                        try:
                            webbrowser.open(url)
                        except Exception:
                            pass
                except subprocess.TimeoutExpired:
                    pass                 # 正常：窗口进程一直挂着
            wait_until_interrupt()
    try:
        httpd.shutdown()
    except Exception:
        pass
    try:
        with open(lock_path(), "r", encoding="utf-8") as f:
            mine = f.read().strip() == str(port)
        if mine:
            os.remove(lock_path())
    except Exception:
        pass
    return 0


def launch_app_window(url):
    """尽量开一个“像桌面程序”的窗口：优先 Chrome/Edge 的 --app 模式。

    返回 Popen（关掉窗口就退出）、"tab"（交给默认浏览器）、None（什么都没开成）。
    """
    import shutil as sh
    candidates = []
    system = platform.system()
    if system == "Windows":
        for base in (os.environ.get("PROGRAMFILES", ""),
                     os.environ.get("PROGRAMFILES(X86)", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            for rel in (r"Google\Chrome\Application\chrome.exe",
                        r"Microsoft\Edge\Application\msedge.exe"):
                candidates.append(os.path.join(base, rel))
    elif system == "Darwin":
        candidates += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                       "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            path = sh.which(name)
            if path:
                candidates.append(path)
    for exe in candidates:
        if not exe:
            continue
        if not (os.path.exists(exe) or sh.which(exe)):
            continue
        try:
            return subprocess.Popen([exe, f"--app={url}", "--window-size=1280,860"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            continue
    try:
        if webbrowser.open(url):
            return "tab"
    except Exception:
        pass
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
