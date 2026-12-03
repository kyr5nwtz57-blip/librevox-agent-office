#!/usr/bin/env python3
"""LibreVox Agent Office — 桌面插件（0.2.65）。

WebView2 独立桌面窗口（452x664），渲染 widget.html（白底、海军蓝 #14508C，
小仪表盘：桥状态、当前会话、按 agent 分组的会话列表、静音开关）。
不是浏览器页面，不用记地址；双击 Agent-Office.vbs 会自动打开它。

数据来自桥的 /health、/status、/sessions、/muted、/memory（http://127.0.0.1:8090），
每 2 秒刷新；静音开关调 POST /muted；启动/停止桥走下面的 js_api。
播报模型：默认全部会话都会报（做完了、等你回复、出错时进播报队列），
静音的会话不进队列；播报的排队逻辑在桥里（后台轮询线程）。

注意：窗口只在打开时读一次 widget.html。部署新版 widget.html 后，已经
打开的窗口不会自己变新（2026-12-03 的空对话框就是这么来的：窗口 17:06
打开、widget 17:49 才部署，窗口里一直是旧页面）。所以这里盯着 widget.html
的修改时间，文件一变就重载窗口，让新版界面自己出现；重载失败只写日志，
不弹框、不阻塞。

注意：跑在 venv pythonw 下（无控制台），不要往 stdout/stderr 打印，
出错只写 data/widget.log。
"""
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = DATA_DIR / "widget.log"
WIDGET_HTML = BASE / "widget.html"


def _log(msg):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def _msgbox(text):
    """跑在 pythonw 下（无控制台），出错不能只写日志：用户什么都看不到。
    尽量弹一个 Windows 提示框说清下一步；弹不出来就算了，不阻塞。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0, text, "LibreVox Agent Office", 0x30)  # MB_ICONEXCLAMATION
    except Exception:
        pass


def _mtime_changed(path, known_mtime):
    """widget.html 是否被改过（部署了新版）：返回 (changed, new_mtime)。

    文件读不到时返回 (False, known_mtime)，不把一次读失败当成改版。
    """
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return False, known_mtime
    return (known_mtime is not None and mtime != known_mtime), mtime


def _start_bridge():
    venv_pythonw = BASE / "venv" / "Scripts" / "pythonw.exe"
    py_file = BASE / "librevox_agent_office.py"
    # 先验环境：pythonw 不在说明安装目录不对（解压进了子文件夹）或
    # 安装没完成；直接 Popen 只会静默失败，插件里点“启动”也没反应。
    if not venv_pythonw.is_file():
        _log("start_bridge: venv pythonw missing: " + str(venv_pythonw))
        return False
    if not py_file.is_file():
        _log("start_bridge: bridge script missing: " + str(py_file))
        return False
    try:
        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = (subprocess.DETACHED_PROCESS
                                       | subprocess.CREATE_NEW_PROCESS_GROUP)
        subprocess.Popen([str(venv_pythonw), "-u", str(py_file)],
                         cwd=str(BASE), **kwargs)
        return True
    except Exception:
        _log(traceback.format_exc())
        return False


def _stop_bridge():
    try:
        # 杀掉 8090 上所有监听进程（不只第一个）：旧桥没退干净时会留
        # 一个僵尸占着端口，只杀第一个新桥还是起不来。
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-NetTCPConnection -LocalPort 8090 -State Listen "
             "-ErrorAction SilentlyContinue | ForEach-Object { "
             "Stop-Process -Id $_.OwningProcess -Force "
             "-ErrorAction SilentlyContinue }"],
            capture_output=True, timeout=10)
        return True
    except Exception:
        _log(traceback.format_exc())
        return False


class Api:
    """暴露给 widget.html 的 JS 调用的方法（启动/停止桥）。
    pywebview 会在后台线程调它们；这里再起一个线程，不堵住界面。
    start_bridge 返回 False 表示环境不全（插件里会提示重装），
    别永远回 True——否则启动失败用户也只看到一句“正在启动桥…”。"""

    def start_bridge(self):
        if not (BASE / "venv" / "Scripts" / "pythonw.exe").is_file():
            return False
        if not (BASE / "librevox_agent_office.py").is_file():
            return False
        threading.Thread(target=_start_bridge, daemon=True).start()
        return True

    def stop_bridge(self):
        threading.Thread(target=_stop_bridge, daemon=True).start()
        return True


def main():
    try:
        import webview
    except Exception:
        _log("pywebview import failed:\n" + traceback.format_exc())
        _msgbox("插件打不开：pywebview 没装好。\n\n请双击 Agent-Office.vbs 重新安装一次（安装日志在 data\\setup.log）。\n还不行请把 data\\widget.log 发给客服。")
        return
    if not WIDGET_HTML.is_file():
        _log("widget.html missing: " + str(WIDGET_HTML))
        _msgbox("找不到 widget.html。\n\n请确认是在安装目录根目录双击 Agent-Office.vbs，不要点子文件夹里的。")
        return
    try:
        url = WIDGET_HTML.as_uri()
        window = webview.create_window(
            "LibreVox Agent Office",
            url=url,
            js_api=Api(),
            width=452,
            height=664,
            resizable=True,
            min_size=(420, 560),
        )

        def on_closing():
            # 关窗口 = 停桥（窗口是唯一看得见的入口，关了就不留看不见的进程）。
            # 先弹一句确认；点“否”就不关。
            try:
                ok = window.create_confirmation_dialog(
                    "关闭 Agent Office",
                    "关闭窗口并停止桥？\n\n桥停了之后，音箱就连不上电脑了。\n要再用就双击 Agent-Office.vbs。")
            except Exception:
                ok = True
            if ok:
                _stop_bridge()
                return True
            return False

        window.events.closing += on_closing
        _log("widget started: " + str(WIDGET_HTML))

        def _watch_widget():
            # 盯着 widget.html 的修改时间：部署新版后已经打开的窗口要自己
            # 重载，否则用户一直看到旧页面（2026-12-03 空对话框的根因）。
            # 只在文件真的变了时重载一次；重载丢掉折叠/筛选状态，可以接受。
            # pywebview 没 load_url 的老版本会抛异常：记一笔、停掉盯梢，
            # 窗口本身不受影响（用户关掉重开仍能拿到新版）。
            try:
                known = WIDGET_HTML.stat().st_mtime
            except OSError:
                known = None
            while True:
                time.sleep(2)
                try:
                    changed, known = _mtime_changed(WIDGET_HTML, known)
                    if changed:
                        _log("widget.html changed, reloading")
                        window.load_url(url)
                except Exception:
                    _log(traceback.format_exc())
                    break

        threading.Thread(target=_watch_widget, daemon=True).start()
        # gui 默认按平台选：Windows 上就是 Edge WebView2。
        webview.start()
    except Exception:
        _log(traceback.format_exc())
        _msgbox("插件窗口打不开，可能是 WebView2 运行环境有问题。\n\n请先双击 Agent-Office.vbs 重装一次；还不行请把 data\\widget.log 发给客服。")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _log(traceback.format_exc())
