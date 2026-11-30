#!/usr/bin/env python3
"""LibreVox Agent Office — 桌面插件（0.2.17）。

WebView2 独立桌面窗口（452x664），渲染 widget.html（白底、海军蓝 #14508C，
小仪表盘：桥状态、当前会话、按 agent 分组的会话列表、静音开关）。
不是浏览器页面，不用记地址；双击 Agent-Office.vbs 会自动打开它。

数据来自桥的 /health、/status、/sessions、/muted（http://127.0.0.1:8090），
每 2 秒刷新；静音开关调 POST /muted；启动/停止桥走下面的 js_api。
播报模型：默认全部会话都会报（做完了、等你回复、出错时进播报队列），
静音的会话不进队列；播报的排队逻辑在桥里（后台轮询线程）。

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


def _start_bridge():
    venv_pythonw = BASE / "venv" / "Scripts" / "pythonw.exe"
    py_file = BASE / "librevox_agent_office.py"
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
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "$p = Get-NetTCPConnection -LocalPort 8090 -State Listen "
             "-ErrorAction SilentlyContinue | Select-Object -First 1 "
             "-ExpandProperty OwningProcess; "
             "if ($p) { Stop-Process -Id $p -Force }"],
            capture_output=True, timeout=10)
        return True
    except Exception:
        _log(traceback.format_exc())
        return False


class Api:
    """暴露给 widget.html 的 JS 调用的方法（启动/停止桥）。
    pywebview 会在后台线程调它们；这里再起一个线程，不堵住界面。"""

    def start_bridge(self):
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
        return
    if not WIDGET_HTML.is_file():
        _log("widget.html missing: " + str(WIDGET_HTML))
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
        # gui 默认按平台选：Windows 上就是 Edge WebView2。
        webview.start()
    except Exception:
        _log(traceback.format_exc())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _log(traceback.format_exc())
