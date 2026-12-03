#!/usr/bin/env python3
"""LibreVox Agent Office — 语音桥接（局域网版）.版本号只写 VERSION 一处.

链路（全在同一局域网，没有中央服务器；ASR 只走本地 qwen3；
意图走云端大模型）：
  音箱（DB-C 脚本 librevox-agent-office.sh，唤醒词/通道词触发）
    │ 录一段话（tap，processed-mic-read）
    │ POST /voice
    ▼
  电脑（Mac/Windows，librevox_agent_office.py，端口 8090）
    │ ASR：只走本地 qwen3-0.6B（0.2.78 换代，CrispASR CLI，631MB，
    │ 纯 CPU；热词 --context 短表，真人录音 16/17，X-ASR 只有
    │ 11.5–13.5/17）。固定链路、不加兜底：qwen3 失败（模型/程序
    │ 缺失、超时、空结果）就明确报错，不换别的 ASR 来糊弄；X-ASR
    │ 是已淘汰的方案（0.2.78 起彻底不用、删干净，不留作兜底）；
    │ 云端 ASR 备用也拿掉，云端模型只做意图判断、不做转写
    │ （0.2.68 曾“本地为主、云端为辅”，2026-12-03 改定）。
    │ 云端服务商 181 个模型里只有 2 个能听语音，大部分客户的 key
    │ 里没有能听的模型，纯云端会让大部分客户用不了语音，所以本
    │ 地是交付必须项。本地 Zipformer 已删（0.2.57：连简单任务都
    │ 听劈）。本地识别失败时 /voice 直接报错（检查本地模型）。
    │ agent：harness 适配器（默认 Claude Code CLI；可选 CodeBuddy / Qwen / Kimi）
    │ personal agent（0.2.75）：小黑是私人语音助理，简洁直接、不说书呆子话；
    │       桥在 data/memory.json 里存最近对话与任务上下文，每轮带进大模型
    │       prompt；大模型每轮决定派给 harness 还是直接回一句话（不派的直接回）。
    │       0.2.76：追问直到明确（最多连问 2 次，问清楚先确认再派发）、
    │       汇报完留会话（phase=followup，问“还有什么要做的吗？”、不用重新唤醒）。
    │ 状态：读各 harness 自己的会话文件（~/.claude、~/.qwen 等），
    │       按 magpie-agent-office（MIT）的 readers.mjs 规则推 phase
    │ 回包：纯文字（音箱用官方 TTS mibrain 自己念，桥不再合成语音）
    ▼
  音箱官方 TTS 念出回答；agent 问问题时，音箱念出问题、再录用户回答续接。

状态（phase）：
  thinking 思考中 / tool 执行中（工具调用没回结果） / ask 问问题（需要你）
  done 做完了 / error 错误 / aborted 中断。
  检测规则见 read_claude_session / read_codebuddy_session /
  read_qwen_session / read_kimi_session，
  照搬 magpie-agent-office 的 Claude / Gemini / Kimi reader；
  CodeBuddy 家族（codebuddy/workbuddy/qoder）是自有格式，见
  read_codebuddy_session（2026-11-30 真机核实，不是 Claude 格式）。

Harness（薄适配器，每种一个；桥不写死模型、不查 key、不替客户选）：
  下达（can_dispatch）与播报（can_broadcast）是两回事，分开标：
  能接语音下达的才走 /voice；没有 CLI/serve 下达接口的桌面 app
  （如 WorkBuddy）只播报：会话文件照常读、状态变化照常进播报，
  /voice 点到它时明确回“只播报、不能接语音任务”，不静默换一个。
  claude    Claude Code：claude -p --resume <会话>，一次性 CLI（默认首测）
  codebuddy CodeBuddy Code：codebuddy -p --output-format stream-json -y
            --resume <会话>，一次性 CLI；会话文件是 CodeBuddy 自有格式
            （message/function_call/function_call_result/reasoning）
  workbuddy WorkBuddy：桌面 app，无 CLI，只播报；会话文件是 CodeBuddy
            自有格式（2026-11-30 真机核实）
  qoder     Qoder：会话文件按 CodeBuddy 自有格式读（与 WorkBuddy 同格式
            推断，未真机核实）；CLI 下达未核实，暂只播报
  qwen      Qwen Code：守护进程 qwen serve --no-web（默认 127.0.0.1:4170），
            POST /session + /prompt，SSE 等 turn_complete
  kimi      Kimi Code：kimi -p --output-format stream-json --session <会话>，
            一次性 CLI；接口已留，CLI 形式未在真机验证
  codex     Codex：只播报，会话文件 ~/.codex/sessions/YYYY/MM/DD/*.jsonl
  dsh       DeepSeek Harness：只播报，会话文件是 zstd 压缩的
            session.v4.jsonl.zstd（需 zstandard 模块或 zstd 命令行）
  gemini    Gemini CLI：只播报，会话文件 ~/.gemini/tmp/<项目>/chats/
            session-*.jsonl（与 Qwen 同格式，同一 geminiEvents reader）
  pi        Pi：只播报，会话文件 ~/.pi/agent/sessions/<目录>/<时间>_<id>.jsonl
  copilot   GitHub Copilot CLI：只播报，会话文件
            ~/.copilot/session-state/<会话>/events.jsonl
  grok      Grok Build：只播报，会话文件 ~/.grok/sessions/<项目>/<会话>/
            updates.jsonl + summary.json
  opencode  opencode：接口已留（magpie 里没有它的 reader），serve 下达
            与 reader 都还没接，暂不可用
  选哪个由用户定：环境变量 AGENT_HARNESS，或每次 /voice 传 harness 字段。
  各 harness 的 key/端点只从其自身 settings/环境透传，桥不存 key。
  reader 全部照搬 magpie-agent-office（MIT）的 readers.mjs，
  新 harness 一律 verified=False（接口已接、未在真机验证）。

语音串行（防 TTS 踩踏）：
  语音回覆那条路一次只跑一轮（_voice_lock）：ASR + agent 调用全程加锁，
  第二句语音要等上一轮结束才进，超时（CLAUDE_TIMEOUT）则回“正忙，稍后再试”。
  播报队列 /pending 本来就是串行的（监听一次取一条）；刚由语音回覆念过
  的那一轮，播报不再重复报一次（_voice_spoken 去重）。

接口：
  POST /voice        收裸 PCM（S16_LE 16kHz 单声道；也兼容 WAV），返回纯文字回答（body），状态放 header：
                     X-Agent-Phase / X-Session-Id / X-Agent-Step / X-Cost-Usd
                     / X-Agent-Harness。表单可带 harness（用哪个 agent）与
                     session_id（续接哪句会话，pin 住不串到别的窗口）。
                     agent 问问题时 phase=ask，音箱念出问题后可再录一轮续接。
  GET  /status       当前会话的状态（JSON）：phase、step、pending_ask、reply、
                     session_id、harness、cost。
  GET  /session      当前语音会话号（JSON）。
  POST /session/reset  忘掉当前会话号，下次语音开新会话（JSON）。
  POST /enqueue      {"text": "..."} → 排队一条待播报消息。
  GET  /pending      列出并清空待播报消息（JSON）。
  GET  /pending/one 取一条待播报消息（纯文字；空时 204）。音箱轮询用。
  GET  /health       状态：各 harness 是否可用、当前会话、phase、pending 数。
  GET  /harness     各 harness 的可用情况（名字/模式/是否可用/备注），
                     每项标 can_dispatch（能接语音下达）/ can_broadcast
                     （能读会话报进度）/ verified（是否真机验证过）。
  GET  /sessions     本机所有 harness 会话的状态（最近 48 小时，桌面插件用），
                     每条带 agent（claude/codebuddy/workbuddy/qoder/qwen/
                     kimi/codex/dsh/gemini/pi/copilot/grok）与 muted。
  GET  /muted       已静音的会话号列表（JSON）。
  POST /muted       {"session_id": "...", "muted": true/false} 静音/恢复一个会话。
  播报：后台每 2 秒扫一次会话，会话进入 done/ask/error 时（且未静音），
        往 _pending 排一条短播报，音箱轮询 /pending/one 逐条念出；
        默认全部会话都会报，静音的除外；每次状态变化只报一次。
  桌面插件 agent_office_widget.py（WebView2 独立窗口）：桥在不在跑、
  当前会话、所有会话状态，每 2 秒刷新；双击 Agent-Office.vbs 会自动打开它。

会话：MVP 只有 1 个语音会话（存在 session.json，桥重启也不丢），
长期按设备拆分（device_id -> session_id）。

环境变量：
  AGENT_HARNESS       默认用哪个 harness（默认 claude；codebuddy/qwen/kimi/
                          workbuddy/qoder/qodercn/codex/dsh/gemini/pi/
                          copilot/grok/opencode/agy/cursor/goose/droid/
                          mcode）。
  CLAUDE_BIN              claude 可执行文件路径（默认从 PATH 找）。
  CODEBUDDY_BIN           codebuddy 可执行文件路径（默认从 PATH 找）。
  WORKBUDDY_BIN           workbuddy 可执行文件路径（默认从 PATH 找；
                          桌面 app 无 CLI 时不用设，只播报）。
  QODER_BIN / QODERCN_BIN qoder / qodercn 可执行文件路径（默认从 PATH 找）。
  CODEX_BIN / DSH_BIN / GEMINI_BIN / PI_BIN / COPILOT_BIN / GROK_BIN
  AGY_BIN / OPENCODE_BIN / CURSOR_BIN / GOOSE_BIN / DROID_BIN / MCODE_BIN
                          各 harness 的 CLI 路径（默认从 PATH 找）。
  KIMI_BIN                kimi 可执行文件路径（默认从 PATH 找）。
  QWEN_SERVE_URL          Qwen 守护进程地址（默认 http://127.0.0.1:4170）。
  OPENCODE_SERVE_URL      保留（0.2.59 起 opencode 走 CLI，不再用 serve）。
  QWEN_SERVER_TOKEN       Qwen daemon 的 bearer token（daemon 起了 --token 时
                          才需要；只从用户自己的环境读，桥不存）。
  CLAUDE_PERMISSION_MODE  权限模式（默认 acceptEdits；想全放行用
                          dangerously-skip-permissions，风险自负）。
  CLAUDE_ALLOWED_TOOLS    预先放行的工具（默认 Bash,Read,Edit,Write,Glob,Grep,
                          TodoWrite）。-p 模式下没放行的工具会被拒绝，不会挂起。
  CLAUDE_MAX_TURNS        每轮最多几回合（默认 20）。
  CLAUDE_TIMEOUT          每轮最长几秒（默认 300）。
  CLAUDE_SYSTEM_PROMPT    追加的 system prompt（默认语音指令；设空禁用）。
                          需 Claude Code 支持 --append-system-prompt（2.x 都有）。
  SPEAK_MAX_CHARS         念出的回答最多几字（默认 600，超了截断）。
"""
import atexit
import base64
import calendar
import io
import json
import logging
import os
import queue
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, Response

app = Flask(__name__)
# 音频上传上限 10MB（一句语音 16kHz 单声道约 32KB/秒，10MB 够说 5 分钟；
# 没上限时一个超大请求能把桥的内存吃光、整个进程被系统杀掉，之后
# 所有接口都停摆，只能 SSH 重启——客户修不了，必须在桥里挡住）。
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SESSION_FILE = DATA_DIR / "session.json"
LOG_FILE = DATA_DIR / "agent-office.log"


# 0.2.79：Windows 上起 console 子进程不弹黑终端窗口。
# 桥跑在 pythonw（无控制台）；从它起一个 console 程序（crispasr、
# taskkill、tasklist、zstd、cursor --version……）时，不加
# CREATE_NO_WINDOW，Windows 会给子进程新建一个控制台窗口——每轮
# 语音闪一个黑窗口，没目标窗口时 ask 续轮还反覆闪。所有
# subprocess.run/Popen 起 console 程序的地方一律带上它（POSIX 上
# 是空 dict，不传 creationflags）。_run_cli 与 llama-server 起 Popen
# 时本来就有 CREATE_NO_WINDOW，不用改。
_NO_WINDOW = ({"creationflags": subprocess.CREATE_NO_WINDOW}
              if os.name == "nt" else {})


def _version():
    try:
        return (BASE / "VERSION").read_text(encoding="utf-8").strip()
    except Exception:
        return "0.2.16"


__version__ = _version()


def setup_logging():
    """日志同时写文件（agent-office.log，隐藏运行时排错用）和控制台。"""
    log = logging.getLogger("agent-office")
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
    # 日志轮转（5MB 一份、留 3 份）：以前是无限追加的单个文件，
    # 客户电脑上跑几个月会越长越大、最后占满磁盘——那只能 SSH 上去清，
    # 客户自己修不了。轮转后旧日志自动丢，不用任何人管。
    from logging.handlers import RotatingFileHandler
    fh = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024,
                             backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    log.addHandler(sh)
    log.propagate = False
    # Flask/Werkzeug 的日志也写进同一个文件
    for name in ("werkzeug",):
        w = logging.getLogger(name)
        w.addHandler(fh)
        w.setLevel(logging.INFO)
    return log


log = setup_logging()


def lan_ip():
    """本机局域网 IP（用于启动日志和 /health，不发任何数据）。"""
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return ""
    finally:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

# ---- 配置 ----
def _resolve_claude_bin():
    """定调 agent 用的可执行文件。
    Windows 上 shutil.which("claude") 返回的是 claude.cmd（批处理）：
    Python 的 subprocess 直接跑 .cmd 时，里边 node 子进程的 stdout 接不到
    管道里（stdout 永远是空的，JSON 结果丢了，回复永远是空的）。
    claude.cmd 实际调的是它同目录下
    node_modules/@anthropic-ai/claude-code/bin/claude.exe（真 exe），
    直接调那个 exe 就绕开了批处理，管道输出正常。
    用户显式设 CLAUDE_BIN 时用用户给的，不改。"""
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    c = shutil.which("claude")
    if c and os.name == "nt" and c.lower().endswith(".cmd"):
        exe = (Path(c).parent / "node_modules" / "@anthropic-ai"
               / "claude-code" / "bin" / "claude.exe")
        if exe.exists():
            return str(exe)
    return c or "claude"


CLAUDE_BIN = _resolve_claude_bin()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "").strip()

# ---- Harness 注册表（薄适配器，每种一个） ----
# 选哪个 harness 由用户定（AGENT_HARNESS 环境变量，或每次 /voice 传 harness
# 字段），桥不替客户选；默认 claude（首测已通）。verified=False 的是
# “接口已接、未在真机验证”，/harness 里会原样标出来，不冒充已测通。
AGENT_HARNESS = os.environ.get("AGENT_HARNESS", "claude").strip().lower() or "claude"
QWEN_SERVE_URL = os.environ.get("QWEN_SERVE_URL", "http://127.0.0.1:4170").strip().rstrip("/") or "http://127.0.0.1:4170"
OPENCODE_SERVE_URL = os.environ.get("OPENCODE_SERVE_URL", "http://127.0.0.1:4096").strip().rstrip("/") or "http://127.0.0.1:4096"


def _resolve_cli_bin(env_name, cmd):
    """通用 CLI 定位：环境变量优先，否则 PATH。
    Windows 上 .cmd 由 _run_cli 的 .bat + 文件重定向兜底（与 claude 的真 exe
    定位不同：CodeBuddy/Kimi 的 npm 包内 exe 路径未核实，不硬编；真机上
    若 .cmd 走不通，把 CODEBUDDY_BIN/KIMI_BIN 指到真 exe 即可）。"""
    if os.environ.get(env_name):
        return os.environ[env_name]
    return shutil.which(cmd) or cmd


def _config_dir(env_name, *default_parts):
    """某 harness 的配置根目录：它自己的官方环境变量优先（如 CODEX_HOME、
    QODER_CONFIG_DIR、MINIMAX_DATA_DIR），没设就用 ~/.<default_parts>。
    只在导入时算一次；用户改了变量要重启桥。"""
    v = os.environ.get(env_name, "").strip() if env_name else ""
    if v:
        return Path(v)
    return Path.home().joinpath(*default_parts)


# Windows %APPDATA%（Linux/macOS 上不存在，迭代时自动跳过）。
_WIN_APPDATA = Path(os.environ.get("APPDATA") or
                    Path.home() / "AppData" / "Roaming")


# can_dispatch：能接语音下达（有 CLI --resume 或 serve 下达接口）；
# can_broadcast：能读会话文件报进度（只播报的 harness 也能报）。
# dispatch_blocked：不能下达时的原因（/voice 原样回给音箱念出来）。
HARNESS_DEFS = {
    "claude": {
        "label": "Claude Code", "mode": "cli", "reader": "claude",
        "bin_env": "CLAUDE_BIN", "bin": CLAUDE_BIN,
        "roots": [Path.home() / ".claude" / "projects"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": True,
        "note": "默认首测；claude -p --resume <会话>，一次性调用",
        "install_hint": "Claude Code（npm 全局 @anthropic-ai/claude-code）",
    },
    "codebuddy": {
        "label": "CodeBuddy Code", "mode": "cli", "reader": "codebuddy",
        "bin_env": "CODEBUDDY_BIN",
        "bin": _resolve_cli_bin("CODEBUDDY_BIN", "codebuddy"),
        "roots": [Path.home() / ".codebuddy" / "projects"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "一次性 CLI：codebuddy -p --output-format stream-json -y --resume <会话>；会话文件是 CodeBuddy 自有格式（message/function_call/function_call_result/reasoning），不是 Claude 格式——2026-11-30 真机核实，CLI 本身未在真机验证",
        "install_hint": "npm install -g @tencent-ai/codebuddy-code",
    },
    "workbuddy": {
        "label": "WorkBuddy", "mode": "cli", "reader": "codebuddy",
        "bin_env": "WORKBUDDY_BIN",
        "bin": _resolve_cli_bin("WORKBUDDY_BIN", "workbuddy"),
        "roots": [Path.home() / ".workbuddy" / "projects"],
        "can_dispatch": False, "can_broadcast": True,
        "dispatch_blocked": "它没有接语音任务的功能",
        "verified": True,
        "note": "用户在用的桌面 agent；只播报：会话文件是 CodeBuddy 自有格式（~/.workbuddy/projects/*/*.jsonl，2026-11-30 真机核实：实测文件读出 done/标题/回覆，播报进队）",
        "install_hint": "WorkBuddy 桌面端（无 CLI，只播报）",
    },
    "qoder": {
        "label": "Qoder", "mode": "cli", "reader": "claude",
        "bin_env": "QODER_BIN",
        "bin": _resolve_cli_bin("QODER_BIN", "qoder"),
        "roots": [_config_dir("QODER_CONFIG_DIR", ".qoder") / "projects"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：qoder -p -o stream-json --session-id <会话> <任务>（-p 是布尔 flag，任务是位置参数；续会话用 -r 或 --session-id；绝不传 --no-session-persistence）；会话行是 Claude Code 形态（type/sessionId/uuid/message），按 claude 读",
        "install_hint": "curl -fsSL https://qoder.com/install | bash，或 npm install -g @qoder-ai/qodercli",
    },
    "qwen": {
        "label": "Qwen Code", "mode": "serve", "reader": "gemini",
        "bin_env": "", "bin": "",
        "serve_url": QWEN_SERVE_URL,
        "roots": [Path.home() / ".qwen" / "projects"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "守护进程：qwen serve --no-web，默认 http://127.0.0.1:4170；POST /session + /prompt，SSE 等 turn_complete",
        "install_hint": "先在电脑上跑 qwen serve --no-web",
    },
    "kimi": {
        "label": "Kimi Code", "mode": "cli", "reader": "kimi",
        "bin_env": "KIMI_BIN",
        "bin": _resolve_cli_bin("KIMI_BIN", "kimi"),
        "roots": [Path.home() / ".kimi-code" / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "接口已留：kimi -p --output-format stream-json --session <会话>；CLI 形式未在真机验证",
        "install_hint": "Kimi Code CLI 安装方式待真机核实",
    },
    "codex": {
        "label": "Codex", "mode": "cli", "reader": "codex",
        "bin_env": "CODEX_BIN",
        "bin": _resolve_cli_bin("CODEX_BIN", "codex"),
        "roots": [_config_dir("CODEX_HOME", ".codex") / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：codex exec [--json] resume <id> <任务>，--sandbox workspace-write --skip-git-repo-check；会话 ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl",
        "install_hint": "npm install -g @openai/codex",
    },
    "dsh": {
        "label": "DeepSeek Harness", "mode": "cli", "reader": "dsh",
        "bin_env": "DSH_BIN",
        "bin": _resolve_cli_bin("DSH_BIN", "dsh"),
        "roots": [_config_dir("DSH_HOME", ".dsh") / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：dsh --profile headless --json --session-id <id> <任务>（flags 必须放任务之前；--json 在 0.1.5-rc.2 上不存在，须按实装 --help 做版本 gating；deepseek exec 是第三方仓库入口，不用）；会话是 zstd 压缩的 session.v4.jsonl.zstd；开发者预览、命令形态随版本变",
        "install_hint": "npm install -g @deepseek-ai/dsh",
    },
    "gemini": {
        "label": "Gemini CLI", "mode": "cli", "reader": "gemini",
        "bin_env": "GEMINI_BIN",
        "bin": _resolve_cli_bin("GEMINI_BIN", "gemini"),
        "roots": [Path.home() / ".gemini" / "tmp"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：gemini -p <任务> --output-format stream-json --approval-mode yolo --resume <id>（-p 是带值选项，任务必须紧跟在 -p 后面；--yolo 已废弃，改 --approval-mode yolo）；只面向 Code Assist 授权/付费 API/Vertex，个人免费层 2026-06-18 已迁往 agy",
        "install_hint": "npm install -g @google/gemini-cli",
    },
    "pi": {
        "label": "Pi", "mode": "cli", "reader": "pi",
        "bin_env": "PI_BIN",
        "bin": _resolve_cli_bin("PI_BIN", "pi"),
        "roots": [_config_dir("PI_CODING_AGENT_DIR", ".pi") / "agent" / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：pi -p --mode json --session-id <id> <任务>（-p 是布尔 flag，任务是位置参数；无头续会话用 --session-id，禁用 --resume，那是交互选择器）；会话 ~/.pi/agent/sessions/<目录>/<时间>_<id>.jsonl；正主仓库 earendil-works/pi",
        "install_hint": "curl -fsSL https://pi.dev/install.sh | sh",
    },
    "copilot": {
        "label": "GitHub Copilot CLI", "mode": "cli", "reader": "copilot",
        "bin_env": "COPILOT_BIN",
        "bin": _resolve_cli_bin("COPILOT_BIN", "copilot"),
        "roots": [_config_dir("COPILOT_HOME", ".copilot") / "session-state"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：copilot -p <任务> --output-format json --allow-all-tools --resume=<id>（-p 是带值选项，任务必须紧跟在 -p 后面；--resume 建议用等号形式；>= v1.0.28 才可靠输出 JSONL 是第三方说法，未在官方找到依据）；会话 ~/.copilot/session-state/<会话>/events.jsonl",
        "install_hint": "npm install -g @github/copilot",
    },
    "grok": {
        "label": "Grok Build", "mode": "cli", "reader": "grok",
        "bin_env": "GROK_BIN",
        "bin": _resolve_cli_bin("GROK_BIN", "grok"),
        "roots": [_config_dir("GROK_HOME", ".grok") / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：grok -p <任务> --output-format streaming-json --no-auto-update -r <id>（-p 是带值选项，任务必须紧跟在 -p 后面；续会话只用 -r，-s 只建新会话、不可依赖它续会话，官方两处说法冲突）；会话 ~/.grok/sessions/<项目>/<会话>/updates.jsonl",
        "install_hint": "npm install -g @xai-official/grok",
    },
    "opencode": {
        "label": "OpenCode", "mode": "cli", "reader": "opencode",
        "bin_env": "OPENCODE_BIN",
        "bin": _resolve_cli_bin("OPENCODE_BIN", "opencode"),
        "roots": [Path.home() / ".local" / "share" / "opencode",
                  _WIN_APPDATA / "opencode"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：opencode run <任务> --format json -s <会话>；会话是 SQLite opencode.db（session_v2/session_message，旧版 session/message/part），只读打开；macOS 也是 ~/.local/share/opencode（不是 Library/Application Support）；--format json 无终结 result 事件，靠拼接 text 事件、step_finish 判回合结束",
        "install_hint": "官方安装脚本 https://opencode.ai/install",
    },
    "qodercn": {
        "label": "Qoder CN", "mode": "cli", "reader": "claude",
        "bin_env": "QODERCN_BIN",
        "bin": _resolve_cli_bin("QODERCN_BIN", "qodercn"),
        "roots": [_config_dir("QODERCN_CONFIG_DIR", ".qoder-cn") / "projects"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：qodercn -p -o json -r <会话> <任务>（-p 是布尔 flag，任务是位置参数；绝不传 --no-session-persistence）；CN 版配置变量是 QODERCN_CONFIG_DIR（QODER_CONFIG_DIR 是国际版的），与国际版 qoder 分开，不要混用；会话行是 Claude Code 形态，按 claude 读",
        "install_hint": "curl -fsSL https://static.qoder.com.cn/qoder-cli-cn/install.sh | bash",
    },
    "agy": {
        "label": "Antigravity CLI", "mode": "cli", "reader": None,
        "bin_env": "AGY_BIN",
        "bin": _resolve_cli_bin("AGY_BIN", "agy"),
        "roots": [],
        "can_dispatch": True, "can_broadcast": False,
        "verified": False,
        "note": "0.2.59 只派发不播报：agy -p <任务> --output-format json --dangerously-skip-permissions --print-timeout 15m --add-dir <项目>（-p 是带值选项，任务必须紧跟在 -p 后面，任何 flag 都不能插在 -p 与任务之间；续聊用 --conversation <id>，没有 --resume）；会话是 SQLite + protobuf，播报需真机验证",
        "install_hint": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    },
    "cursor": {
        "label": "Cursor agent", "mode": "cli", "reader": "cursor",
        "bin_env": "CURSOR_BIN",
        "bin": _resolve_cli_bin("CURSOR_BIN", "cursor-agent"),
        "roots": [Path.home() / ".cursor" / "projects"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：agent -p <任务> --output-format stream-json --force --trust --workspace <项目>（2026-01-08 起主名是 agent，cursor-agent 是向后兼容别名；-p 是布尔 flag，任务是位置参数；--trust 与 --workspace 是无头必需；续聊 --resume <id>，同一 --workspace）；会话 ~/.cursor/projects/<项目>/agent-transcripts/<id>/<id>.jsonl（resume 只认 transcript 与 store.db 两者俱全的会话）",
        "install_hint": "curl https://cursor.com/install -fsS | bash",
    },
    "goose": {
        "label": "Goose", "mode": "cli", "reader": "goose",
        "bin_env": "GOOSE_BIN",
        "bin": _resolve_cli_bin("GOOSE_BIN", "goose"),
        "roots": [Path.home() / ".local" / "share" / "goose" / "sessions",
                  _WIN_APPDATA / "Block" / "goose" / "data" / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：GOOSE_MODE=auto goose run -t <任务> --output-format stream-json（-t 是带值选项，任务紧跟在 -t 后面，没有 -p；续会话必须加 -r：goose run -r --session-id <id> -t <任务>；流里没有 session_id，事后查库取；绝不传 --no-session）；会话是 SQLite sessions.db（sessions/messages/usage_ledger，threads 不是现行表）",
        "install_hint": "curl -fsSL https://github.com/block/goose/releases/download/stable/download_cli.sh | bash",
    },
    "droid": {
        "label": "Factory Droid", "mode": "cli", "reader": "droid",
        "bin_env": "DROID_BIN",
        "bin": _resolve_cli_bin("DROID_BIN", "droid"),
        "roots": [Path.home() / ".factory" / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：droid exec <任务> -s <会话> -o json --auto medium --cwd <项目>（--auto 必加，默认是只读 spec 模式；--cwd 显式给项目目录）；会话 ~/.factory/sessions/<项目>/<id>.jsonl，sidecar 在同目录 <id>.settings.json",
        "install_hint": "curl -fsSL https://app.factory.ai/cli | sh",
    },
    "mcode": {
        "label": "MiniMax Code", "mode": "cli", "reader": "mcode",
        "bin_env": "MCODE_BIN",
        "bin": _resolve_cli_bin("MCODE_BIN", "mcode"),
        "roots": [_config_dir("MINIMAX_DATA_DIR", ".minimax") / "v2" / "sessions"],
        "can_dispatch": True, "can_broadcast": True,
        "verified": False,
        "note": "0.2.59 可派发：mcode exec --output-format json --session <id> <任务>（没有 -p）；会话按日期分片 ~/.minimax/v2/sessions/YYYY/MM/DD/<时间>-session_<id>/messages.jsonl",
        "install_hint": "curl -fsSL https://filecdn.minimax.chat/public/install.sh | bash",
    },
}

if AGENT_HARNESS not in HARNESS_DEFS:
    AGENT_HARNESS = "claude"


def harness_available(name):
    """某 harness 现在能不能用。
    能下达的（can_dispatch）：CLI 看 binary 在不在 PATH，serve 看 daemon 通不通。
    只播报的（can_broadcast）：会话目录在不在（有会话文件就能报进度）。
    两样都没有的（如 opencode）：False。"""
    hdef = HARNESS_DEFS.get(name)
    if not hdef:
        return False
    if hdef.get("can_dispatch"):
        if hdef["mode"] == "serve":
            if name == "qwen":
                return _qwen_daemon_up()
            return False
        b = hdef.get("bin") or ""
        if not b:
            return False
        if os.path.sep in b or (os.name == "nt" and ":" in b):
            return os.path.isfile(b) and os.access(b, os.X_OK)
        return shutil.which(b) is not None
    if hdef.get("can_broadcast"):
        return any(r.is_dir() for r in hdef.get("roots", []))
    return False
CLAUDE_PERMISSION_MODE = os.environ.get("CLAUDE_PERMISSION_MODE", "acceptEdits")
CLAUDE_ALLOWED_TOOLS = os.environ.get(
    "CLAUDE_ALLOWED_TOOLS", "Bash,Read,Edit,Write,Glob,Grep,TodoWrite")
CLAUDE_MAX_TURNS = os.environ.get("CLAUDE_MAX_TURNS", "20")
def _env_int(name, default):
    """环境变量读整数：值写坏了（比如 CLAUDE_TIMEOUT=abc）也不能让桥
    启动就炸——客户只会看到桥起不来、所有接口都停，只能 SSH 改配置。
    读坏了就用缺省值，记一行日志。没设就是缺省值，不记日志。"""
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        v = int(raw)
    except Exception:
        log.info(f"[agent-office] env {name} invalid, using default {default}")
        return default
    if v <= 0:
        return default
    return v


CLAUDE_TIMEOUT = _env_int("CLAUDE_TIMEOUT", 300)
SPEAK_MAX_CHARS = _env_int("SPEAK_MAX_CHARS", 600)

VOICE_SYSTEM_PROMPT = os.environ.get(
    "CLAUDE_SYSTEM_PROMPT",
    "You are being spoken to through a smart speaker. Reply concisely in "
    "Chinese, in plain spoken sentences. Avoid markdown tables, code blocks "
    "and long lists; the user hears your reply read aloud. If you need to ask "
    "the user something, write the question plainly in your reply text; do not "
    "use the AskUserQuestion tool. Keep replies short enough to be spoken.")

# ---- 会话（MVP：单个语音会话，持久化到 session.json） ----
# session.json 记 {harness, session_id}（当前语音会话属于哪个 harness）；
# claude_session_id 是旧格式，harness==claude 时与 session_id 同步，
# 老插件/老脚本只认它也能继续工作。
_session_lock = threading.RLock()
_session = {"claude_session_id": None, "harness": "claude", "session_id": None}
TARGET_FILE = DATA_DIR / "target.json"
_target = {"session_id": None, "project": None}


def _load_target():
    try:
        d = json.loads(TARGET_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("session_id"):
            _target["session_id"] = d["session_id"]
            _target["project"] = d.get("project")
    except Exception:
        pass


def _save_target():
    try:
        TARGET_FILE.write_text(
            json.dumps({"session_id": _target.get("session_id"),
                        "project": _target.get("project")},
                       ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _get_target():
    return _target.get("session_id")


def _resolve_target_from(sessions):
    """纯函数：给一份会话列表，算出语音真正要续接的那个号。
    目标项目里最新更新的那条（同一窗口重跑会产生新 session，旧的变
    aborted；死盯旧 session_id 就会续接到已死的会话上）。没设目标
    或项目里已无会话时，回落到存下的 session_id。
    拆成纯函数是为了断掉 0.2.29 的互相递归：list_all_sessions 每条
    都调 _resolve_target()，后者又回调 list_all_sessions()，一次
    /sessions 要扫 4000 多次、栈深顶到 990，全靠 5 秒缓存才没炸。"""
    proj = _target.get("project")
    if not proj and _target.get("session_id"):
        for s in sessions:
            if s.get("session_id") == _target.get("session_id"):
                proj = s.get("project")
                _target["project"] = proj
                break
    if not proj:
        return _target.get("session_id")
    cands = [s for s in sessions if s.get("project") == proj]
    if not cands:
        return _target.get("session_id")
    active = [s for s in cands if s.get("phase") in ("thinking", "tool")]
    asking = [s for s in cands if s.get("phase") == "ask"]
    pool = active or asking or cands
    pool.sort(key=lambda s: s.get("updated") or 0, reverse=True)
    return pool[0]["session_id"]


def _resolve_target(harness=None):
    """语音真正要续接的会话号。harness 给了就只在该 harness 的会话里挑。"""
    try:
        sessions = list_all_sessions()
    except Exception:
        return _target.get("session_id")
    if harness:
        sessions = [s for s in sessions if s.get("agent") == harness]
    try:
        return _resolve_target_from(sessions)
    except Exception:
        return _target.get("session_id")


_load_target()


def _load_session():
    try:
        data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if data.get("claude_session_id"):
                _session["claude_session_id"] = data["claude_session_id"]
            h = (data.get("harness") or "").strip().lower()
            if h in HARNESS_DEFS:
                _session["harness"] = h
            sid = data.get("session_id") or ""
            if sid:
                _session["session_id"] = sid
            elif _session["harness"] == "claude" and _session["claude_session_id"]:
                _session["session_id"] = _session["claude_session_id"]
    except Exception:
        pass


def _save_session():
    try:
        payload = {"claude_session_id": _session.get("claude_session_id"),
                   "harness": _session.get("harness") or "claude",
                   "session_id": _session.get("session_id")}
        SESSION_FILE.write_text(json.dumps(payload, ensure_ascii=False),
                                encoding="utf-8")
    except Exception:
        pass


def _current_voice():
    """当前语音会话：(harness, session_id)。"""
    with _session_lock:
        h = _session.get("harness") or "claude"
        sid = _session.get("session_id") or _session.get("claude_session_id")
    return h, sid


def _voice_session_id(harness):
    """某 harness 的固定语音会话号（没存过就 None）。"""
    h, sid = _current_voice()
    return sid if h == harness else None


def _save_voice_session(harness, sid):
    """记下刚跑完的语音会话（harness + 号），下轮接着它。"""
    if not sid:
        return
    with _session_lock:
        _session["harness"] = harness
        _session["session_id"] = sid
        if harness == "claude":
            _session["claude_session_id"] = sid
    _save_session()


_load_session()

# ---- Personal agent 记忆（0.2.75，0.2.76 加连问计数/跟进） ----
# 小黑不再是“说一句、派一个任务”的固定流程：桥在本地 data/memory.json
# 里存最近的对话轮次与任务上下文，每轮把相关历史带进大模型 prompt，
# 让“刚才那个任务怎么样了？”这类跟进能自然接上。只记任务和对话
# （用户说的话、桥的回覆、派给了哪个 harness、哪个会话、什么状态），
# 不记 key、不记 token、不记任何配置；文件在用户自己电脑上，不出局域网。
# 主动提醒先不做（以后再加），记忆只做“记得上文”。
MEMORY_FILE = DATA_DIR / "memory.json"
_MEMORY_LOCK = threading.Lock()
_MEMORY_MAX_ROUNDS = 10  # 只留最近 10 轮，文件很小、prompt 不撑爆
_MEMORY_TEXT_CAP = 200  # 每句最多存 200 字，超了截断
_memory = {"rounds": []}


def _load_memory():
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("rounds"), list):
            with _MEMORY_LOCK:
                _memory["rounds"] = [
                    r for r in data["rounds"][-_MEMORY_MAX_ROUNDS:]
                    if isinstance(r, dict) and r.get("user")]
    except Exception:
        pass


def _save_memory():
    """把记忆写到磁盘（原子写：先写 tmp 再 replace，桥中途崩了也不留半截文件）。
    失败只记一行，不让语音断掉。"""
    try:
        with _MEMORY_LOCK:
            payload = {"rounds": list(_memory.get("rounds") or [])}
        tmp = MEMORY_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(MEMORY_FILE)
        return True
    except Exception as e:
        log.warning(f"[agent-office] save memory failed: {e}")
        return False


def _memory_add(user, action, reply, harness=None, session_id=None,
                phase=None):
    """记一轮对话：用户说了什么、桥做了什么（dispatch/reply/progress/
    ask/error）、回覆了什么、派给了哪个 harness 的哪个会话、什么状态。
    只在 voice() 里调（已串行加锁），再加自己的锁防别的线程撞上。
    user/reply 各截到 200 字；只留最近 10 轮。绝不抛异常。"""
    try:
        u = (user or "").strip()
        if not u:
            return
        r = (reply or "").strip()
        item = {"ts": int(time.time()),
                "user": u[:_MEMORY_TEXT_CAP],
                "action": (action or "").strip() or "reply",
                "harness": (harness or "").strip() or "",
                "session_id": (session_id or "").strip() or "",
                "reply": r[:_MEMORY_TEXT_CAP],
                "phase": (phase or "").strip() or ""}
        with _MEMORY_LOCK:
            rounds = _memory.get("rounds") or []
            rounds.append(item)
            _memory["rounds"] = rounds[-_MEMORY_MAX_ROUNDS:]
        _save_memory()
    except Exception:
        pass


def _memory_history_text(max_rounds=6):
    """最近几轮对话拼成 prompt 用的文本（时间从早到晚）。
    派发过的轮次带 harness 名（回覆里已有“Claude Code：”前缀），
    这样大模型看得出上一轮是派了活、还是直接回的话。没有记忆回空串。"""
    try:
        with _MEMORY_LOCK:
            rounds = list(_memory.get("rounds") or [])[-max_rounds:]
    except Exception:
        rounds = []
    if not rounds:
        return ""
    lines = []
    for r in rounds:
        u = (r.get("user") or "").strip()
        rep = (r.get("reply") or "").strip()
        if not u:
            continue
        lines.append(f"用户：{u}")
        if rep:
            lines.append(f"小黑：{rep}")
    return "\n".join(lines)


_load_memory()

# ---- 静音表（哪些会话不播报进度，持久化到 muted.json） ----
MUTED_FILE = DATA_DIR / "muted.json"
_muted_lock = threading.Lock()
_muted = set()


def _load_muted():
    try:
        data = json.loads(MUTED_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            with _muted_lock:
                _muted.update(str(x) for x in data)
    except Exception:
        pass


def _save_muted():
    try:
        with _muted_lock:
            ids = sorted(_muted)
        MUTED_FILE.write_text(json.dumps(ids, ensure_ascii=False),
                              encoding="utf-8")
    except Exception:
        pass


def _is_muted(session_id):
    with _muted_lock:
        return session_id in _muted


_load_muted()

# ---- 待播报消息（音箱轮询） ----
_pending = queue.Queue()
# RLock（不是 Lock）：放/取 + 写盘是复合操作，同一线程要连着拿两次
# （外层拿一次，里面的 _pending_put_capped/_save_pending 再拿一次），
# 普通 Lock 会自己锁死自己。锁顺序固定是 _pending_lock 在外、
# 队列 mutex 在内，任何地方都不反过来，不死锁。
_pending_lock = threading.RLock()
PENDING_FILE = DATA_DIR / "pending.json"


def _save_pending():
    """把待播报队列写到磁盘（原子写），桥重起后不丢。
    返回 True=写上了，False=没写上。以前失败是静默 pass：内存里有、
    磁盘上没有，桥一重启这条播报就丢了，谁都不知道。快照要拿队列
    自己的 mutex——直接 list(_pending.queue) 时若另一线程正在改队，
    可能拿到半截快照甚至抛错。快照 + 写文件全程拿着 _pending_lock：
    以前只拿锁拍快照、松开锁再写文件，两次写盘交错时后写的旧快照
    会盖掉先写的新快照，磁盘比内存旧、重启丢最新的几条（40 线程
    并发入队实测复现）。文件很小（最多 10 条小 dict），拿锁写盘不卡人。"""
    try:
        with _pending_lock:
            with _pending.mutex:
                msgs = list(_pending.queue)
            tmp = PENDING_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(msgs, ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(PENDING_FILE)
        return True
    except Exception as e:
        log.warning(f"[agent-office] save pending failed: {e}")
        return False


def _load_pending():
    """桥启动时把磁盘上的待播报读回来。
    0.2.72 起队列项是 dict（text/sid/phase）；旧版纯文本也认，
    转成 sid/phase 为空的 dict（没会话号就当没回声，照常播）。"""
    try:
        msgs = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
        if isinstance(msgs, list):
            # 磁盘上的旧队列可能很长（以前没上限）：只留最后 10 条，
            # 免得桥一重启就把一堆过时播报全念一遍。
            for m in msgs[-10:]:
                if isinstance(m, dict) and isinstance(m.get("text"), str) and m["text"]:
                    _pending.put({"text": m["text"], "sid": m.get("sid") or "",
                                  "phase": m.get("phase") or ""})
                elif isinstance(m, str) and m:
                    _pending.put({"text": m, "sid": "", "phase": ""})
    except Exception:
        pass


_load_pending()

# 本地 ASR 已换代（0.2.68，用户定）：Zipformer small CTC 中文 int8
# 连简单任务都听劈（“进度”→“进动”、“任务”→“的路”），0.2.57 已删；
# 0.2.68 起本地改用 X-ASR Q4_K GGUF（93MB，Apache-2.0）+ CrispASR CLI，
# Linux/Windows 真机 6 句全对、真录音“所有任务”与云端一字不差，
# 当时是本地为主、云端为辅（见 _local_asr）。models/zipformer-ctc-small-zh/
# 与 sherpa-onnx 依赖已一并删掉。
# 0.2.78 起本地改用 qwen3-0.6B（见 _local_asr）：X-ASR 专名认不出
# （“Claude Code”→“靠在空”、“云端”→“名单”），qwen3 + --context
# 短热词表真人录音 16/17；X-ASR 已淘汰，彻底不用、不留作兜底。


# ================= 状态机：读 Claude Code 会话文件 =================
# 照搬 magpie-agent-office（MIT）lib/readers.mjs 的 Claude reader。
# 会话文件：~/.claude/projects/<目录>/<session_id>.jsonl，一行一条消息。
#   tool_use 没回结果            -> tool（执行中）
#   工具名命中 ASK_TOOLS         -> ask（问问题，需要你）
#   stop_reason end_turn         -> done（做完了）
#   isApiErrorMessage            -> error
#   用户消息以 [Request interrupted 开头 -> aborted
#   否则                          -> thinking（思考中）
ASK_TOOLS = re.compile(
    r"^(?:askuserquestion|ask_?user(?:_?question)?|request_?user_?input|"
    r"ask_?followup_?question|ask_?human|exitplanmode|exit_plan_mode|"
    r"user_?input|ask_user_question)$", re.IGNORECASE)


def _base(p):
    """magpie 的 base()：取路径的最后一段（目录名），/ 与 \\ 都认。"""
    s = str(p or "").replace("\\", "/").rstrip("/")
    return s.rsplit("/", 1)[-1] if s else ""


def _text_of(content):
    """Claude 消息 content（str 或 block 列表）→ 纯文本。"""
    if isinstance(content, str):
        return content
    parts = []
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(str(b.get("text") or ""))
    return "\n".join(parts)


def _find_session_file(session_id):
    """按 session_id 找会话文件，找不到返回 None。"""
    root = Path.home() / ".claude" / "projects"
    if not session_id or not root.is_dir():
        return None
    try:
        hits = list(root.rglob(f"{session_id}.jsonl"))
    except Exception:
        return None
    return hits[0] if hits else None


def _find_session_file_for(harness, session_id):
    """按 harness + 会话号找会话文件，找不到返回 None。
    claude / codebuddy / workbuddy / qoder：<root>/*/<id>.jsonl（布局同上；
    codebuddy/workbuddy/qoder 是 CodeBuddy 自有格式，见 read_codebuddy_session）；
    qwen/gemini：<root>/*/chats/<id>.jsonl（gemini 是 session-<id>.jsonl，
    也可能是整份 JSON 文档 session-<id>.json）；
    kimi：<root>/*/<id>/agents/*/wire.jsonl；
    codex：<root>/YYYY/MM/DD/rollout-…-<id>.jsonl；
    dsh：<root>/<目录>/<id>/session.v4.jsonl.zstd；
    pi：<root>/<目录>/<时间>_<id>.jsonl；
    copilot：<root>/<id>/events.jsonl；
    grok：<root>/<项目>/<id>/updates.jsonl；
    qodercn：<root>/<项目>/<id>.jsonl（与 qoder 同布局）；
    cursor：<root>/<项目>/agent-transcripts/<id>/<id>.jsonl；
    droid：<root>/<projectKey>/<id>.jsonl（旧版扁平 <root>/<id>.jsonl）；
    mcode：<root>/YYYY/MM/DD/<时间>-session_<id>/messages.jsonl，
    按 manifest.json 里的真实 id 找（目录名里的 id 是 base64url 编码）；
    opencode/goose：会话在 SQLite 库里，返回库文件路径（须库里确有该会话）。"""
    if not session_id:
        return None
    hdef = HARNESS_DEFS.get(harness)
    if not hdef:
        return None
    reader = hdef.get("reader")
    for root in hdef["roots"]:
        if not root.is_dir():
            continue
        try:
            if reader == "kimi":
                for wire in root.glob(f"*/{session_id}/agents/*/wire.jsonl"):
                    return wire
            elif reader == "dsh":
                for p in root.rglob("session.v4.jsonl.zstd"):
                    if p.parent.name == session_id:
                        return p
            elif reader == "copilot":
                cand = root / session_id / "events.jsonl"
                if cand.is_file():
                    return cand
            elif reader == "grok":
                for p in root.glob(f"*/{session_id}/updates.jsonl"):
                    return p
            elif reader == "gemini":
                hits = list(root.rglob(f"{session_id}.jsonl"))
                if hits:
                    return hits[0]
                hits = list(root.rglob(f"{session_id}.json"))
                if hits:
                    return hits[0]
            elif reader == "cursor":
                for p in root.glob(f"*/agent-transcripts/{session_id}/{session_id}.jsonl"):
                    return p
            elif reader == "droid":
                hits = list(root.rglob(f"{session_id}.jsonl"))
                if hits:
                    return hits[0]
            elif reader == "mcode":
                for p in root.glob("*/*/*/*/messages.jsonl"):
                    if _mcode_sid_from_dir(p.parent) == session_id:
                        return p
            elif reader in ("opencode", "goose"):
                if harness == "opencode":
                    db = root / "opencode.db"
                else:
                    db = root / "sessions.db"
                if db.is_file() and _sqlite_session_exists(harness, session_id, db):
                    return db
            else:
                hits = list(root.rglob(f"{session_id}.jsonl"))
                if hits:
                    return hits[0]
        except Exception:
            continue
    return None


def _tail_lines(path, max_bytes=262144, max_lines=400):
    """读文件尾部若干行（会话文件可能很大，只看尾部就够推状态）。"""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            f.seek(max(0, size - max_bytes))
            raw = f.read()
        text = raw.decode("utf-8", errors="replace")
        lines = text.splitlines()
        # 第一行可能被截断，丢掉
        if size > max_bytes and lines:
            lines = lines[1:]
        return lines[-max_lines:]
    except Exception:
        return []


def _claude_ts(text):
    """Claude 会话 .jsonl 行的 timestamp（ISO 8601，如 2026-11-30T11:15:19.123Z）
    → epoch 秒。解析失败回 0（调用方回落到文件 mtime）。"""
    if not text or not isinstance(text, str):
        return 0
    try:
        s = text.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return int(datetime.fromisoformat(s).timestamp())
    except Exception:
        return 0


def read_claude_session(session_id, path=None):
    """读一个 Claude 会话的状态。返回 dict：
    phase / step / step_name / pending_ask / reply / error / updated。
    0.2.77：多回 state_updated（最后一条决定状态的消息的时间戳）。
    以前 updated 只用文件 mtime，cost-state 等写入会把 mtime 刷得很新，
    3 天前的 error 也会被当成“60 分钟内出问题”报出来（2026-11-30 的
    magpie 旧错就是这么报出来的）。state_updated 让进度小结按错误
    真正发生的时间算，不再按文件最后写入时间算。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": ""}
    path = path or _find_session_file(session_id)
    if path is None:
        return out
    pending = {}  # tool_use id -> {"name":, "line":}
    last_ts = 0  # 最后一条决定状态的消息的时间戳（epoch 秒）
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        m = d.get("message")
        if not isinstance(m, dict):
            continue
        _ts = _claude_ts(d.get("timestamp"))
        if _ts:
            last_ts = _ts
        dtype = d.get("type")
        # --- 用户消息 ---
        if dtype == "user" and m.get("role") == "user":
            content = m.get("content")
            results = 0
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        tid = str(b.get("tool_use_id") or "")
                        pending.pop(tid, None)
                        results += 1
                if results:
                    if not pending and out["phase"] in ("tool", "ask"):
                        out["phase"] = "thinking"
                    continue
                txt = _text_of(content)
                if txt.strip().startswith("[Request interrupted"):
                    out["phase"] = "aborted"
                    pending.clear()
                    continue
                if not d.get("isMeta"):
                    out["phase"] = "thinking"
                    pending.clear()
            else:
                if isinstance(content, str) and content.strip().startswith(
                        "[Request interrupted"):
                    out["phase"] = "aborted"
                    pending.clear()
                    continue
                if not d.get("isMeta"):
                    out["phase"] = "thinking"
                    pending.clear()
            continue
        # --- assistant 消息 ---
        if dtype == "assistant" and m.get("role") == "assistant":
            blocks = m.get("content") if isinstance(m.get("content"), list) else []
            txt = "\n".join(str(b.get("text") or "") for b in blocks
                            if isinstance(b, dict) and b.get("type") == "text").strip()
            if txt:
                out["reply"] = txt[:500]
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    name = str(b.get("name") or "")
                    tid = str(b.get("id") or name)
                    pending[tid] = {"name": name, "input": b.get("input") or {}}
                    out["step"] = name
                    out["step_name"] = name
                    out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
                    if ASK_TOOLS.match(name):
                        # 把问题文本取出来，音箱直接念
                        qs = (b.get("input") or {}).get("questions") or []
                        qtext = ""
                        if qs and isinstance(qs[0], dict):
                            qtext = str(qs[0].get("question") or "")
                        out["pending_ask"] = qtext[:500]
            if d.get("isApiErrorMessage"):
                out["phase"] = "error"
                out["error"] = txt[:160]
                pending.clear()
            elif m.get("stop_reason") in ("end_turn", "stop_sequence"):
                out["phase"] = "done"
                pending.clear()
            elif not any(isinstance(b, dict) and b.get("type") == "tool_use"
                         for b in blocks) and out["phase"] != "tool":
                out["phase"] = "thinking"
    if out["phase"] == "ask" and not out["pending_ask"]:
        # 问问题但没取到问题文本时，用最后的回复顶上
        out["pending_ask"] = out["reply"]
    if last_ts:
        out["state_updated"] = last_ts
    return out


# ================= CodeBuddy 家族 reader =================
# 2026-11-30 真机核实：WorkBuddy 的会话文件不是 Claude Code 格式，是
# CodeBuddy 自有格式（~/.workbuddy/projects/<项目>/<id>.jsonl）。
# 记录类型：session-meta / message（user/assistant）/ file-history-snapshot /
# ai-title / reasoning / function_call / function_call_result。
#   message role=user            -> 新一轮，thinking
#   reasoning                    -> thinking（有工具没回来时不覆盖 tool）
#   function_call 没回结果       -> tool；名字命中 ASK_TOOLS -> ask
#   function_call_result         -> 结算；status completed -> thinking
#   message role=assistant，status completed -> done
#   status error/failed          -> error；cancelled/aborted -> aborted；
#   awaiting_input/waiting       -> ask
#   最后一条是 function_call_result 且 status 不是 completed、文件又
#     60 秒没再写了 -> 按 output 文本定 error/aborted（“cancel”算中断，
#     其余算出错）；文件还新鲜时不认——agent 可能正在重试，报“出错了”会误报
#   其它未见过的 status 一律不认作 done（宁可报 thinking，不谎报做完）
_CODEBUDDY_USER_QUERY_RE = re.compile(
    r"<user_query>(.*?)</user_query>", re.DOTALL | re.IGNORECASE)


def _codebuddy_text(content):
    """CodeBuddy 消息 content（str 或 block 列表）→ 纯文本。
    block 类型：input_text（用户）、output_text（assistant 回覆）、text。"""
    if isinstance(content, str):
        return content
    parts = []
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") in (
                    "input_text", "output_text", "text"):
                parts.append(str(b.get("text") or ""))
    return "\n".join(parts)


def _codebuddy_user_query(txt):
    """用户消息里的 <user_query>...</user_query>（WorkBuddy 把真正的用户
    请求包在这里，前面 11KB 都是 system-reminder 上下文）。"""
    m = _CODEBUDDY_USER_QUERY_RE.search(txt or "")
    if not m:
        return ""
    return re.sub(r"\s+", " ", m.group(1)).strip()


def _codebuddy_clean_user_text(txt):
    """去掉 CodeBuddy 用户消息里的 system-reminder 块与尖括号标签，
    剩下的当标题兜底（没有 <user_query> 也没有 ai-title 时用）。"""
    s = txt or ""
    # <system-reminder ...> ... </system-reminder>，可能跨行（WorkBuddy
    # 把 11KB 上下文包在这里；注意是尖括号标签，不是方括号）
    s = re.sub(r"<system-reminder.*?</system-reminder>", " ", s,
               flags=re.DOTALL | re.IGNORECASE)
    s = re.sub(r"<[^>]{1,80}>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _find_codebuddy_file(session_id):
    """在 CodeBuddy 家族三个目录里找会话文件（codebuddy/workbuddy/qoder
    共用这一个 reader，文件布局都是 <root>/*/<id>.jsonl）。"""
    if not session_id:
        return None
    for root in (Path.home() / ".codebuddy" / "projects",
                 Path.home() / ".workbuddy" / "projects",
                 Path.home() / ".qoder" / "projects"):
        if not root.is_dir():
            continue
        try:
            hits = list(root.rglob(f"{session_id}.jsonl"))
        except Exception:
            continue
        if hits:
            return hits[0]
    return None


def read_codebuddy_session(session_id, path=None):
    """读一个 CodeBuddy 家族会话的状态。返回 dict（与 read_claude_session
    同形）。不要用 claude reader 读它——格式不一样，读出来全是空。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_codebuddy_file(session_id)
    if path is None:
        return out
    pending = {}  # callId -> 工具名
    last_kind = None
    last_result = None  # (status, output_text) of last function_call_result
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        dtype = d.get("type")
        # --- 用户消息：新一轮 ---
        if dtype == "message" and d.get("role") == "user":
            last_kind = "user"
            txt = _codebuddy_text(d.get("content"))
            if txt.strip().startswith("[Request interrupted"):
                out["phase"] = "aborted"
                pending.clear()
                continue
            out["phase"] = "thinking"
            pending.clear()
            continue
        # --- 推理：思考中（有工具没回来时不覆盖 tool） ---
        if dtype == "reasoning":
            last_kind = "reasoning"
            if not pending:
                out["phase"] = "thinking"
            continue
        # --- 工具调用 ---
        if dtype == "function_call":
            last_kind = "call"
            name = str(d.get("name") or "")
            cid = str(d.get("callId") or d.get("id") or name)
            pending[cid] = name
            out["step"] = name
            out["step_name"] = name
            if ASK_TOOLS.match(name):
                out["phase"] = "ask"
                args = d.get("arguments") or {}
                q = ""
                if isinstance(args, dict):
                    qs = args.get("questions") or []
                    if qs and isinstance(qs[0], dict):
                        q = str(qs[0].get("question") or "")
                    if not q:
                        q = str(args.get("question") or "")
                out["pending_ask"] = q[:500]
            else:
                out["phase"] = "tool"
            continue
        # --- 工具结果：结算 ---
        if dtype == "function_call_result":
            last_kind = "result"
            cid = str(d.get("callId") or "")
            pending.pop(cid, None)
            st = str(d.get("status") or "").lower()
            output = d.get("output")
            if isinstance(output, dict):
                otext = str(output.get("text") or "")
            elif isinstance(output, str):
                otext = output
            else:
                otext = _codebuddy_text(output)
            last_result = (st, otext)
            if not pending and out["phase"] in ("tool", "ask"):
                out["phase"] = "thinking"
            continue
        # --- assistant 消息：回覆 / 做完 / 出错 ---
        if dtype == "message" and d.get("role") == "assistant":
            last_kind = "assistant"
            txt = _codebuddy_text(d.get("content")).strip()
            if txt:
                out["reply"] = txt[:500]
            st = str(d.get("status") or "").lower()
            if st == "completed":
                out["phase"] = "done"
                pending.clear()
            elif st in ("error", "failed"):
                out["phase"] = "error"
                out["error"] = txt[:160] or "出错了"
                pending.clear()
            elif st in ("cancelled", "aborted"):
                out["phase"] = "aborted"
                pending.clear()
            elif st in ("awaiting_input", "waiting", "awaiting_user_input"):
                out["phase"] = "ask"
                out["pending_ask"] = txt[:500]
            elif not pending and out["phase"] != "tool":
                out["phase"] = "thinking"
            continue
        # session-meta / file-history-snapshot / ai-title：不管
    # 末尾停在一条没完成的工具结果上，且文件已经 60 秒没再写了（这轮真的
    # 结束了），才按 output 文本定 error/aborted。
    if last_kind == "result" and last_result is not None:
        try:
            settled = (time.time() - path.stat().st_mtime) > 60
        except Exception:
            settled = True
        if settled:
            st, otext = last_result
            if st in ("error", "failed"):
                out["phase"] = "error"
                out["error"] = otext[:160] or "工具出错了"
            elif st in ("cancelled", "aborted"):
                out["phase"] = "aborted"
            elif st == "incomplete":
                if "cancel" in otext.lower():
                    out["phase"] = "aborted"
                else:
                    out["phase"] = "error"
                    out["error"] = otext[:160] or "工具没跑完"
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def _gemini_record(out, pending, d):
    """geminiEvents（magpie）的一条记录：user / gemini|model|assistant /
    error / info。Qwen 与 Gemini CLI 共用这个 reader。
    user 消息：内容里含 functionResponse 的是工具结果回包，不算新一轮；
    assistant/model/gemini 消息带 toolCalls，各 call 按 status：
    awaiting_approval -> ask（等确认），scheduled/executing/validating
    -> tool，结算了的不占 pending；只有已结算的 call -> thinking，
    无 call 的 model 消息 -> done；type error -> error；
    type info 含 cancel -> aborted。返回更新后的 pending。"""
    if not isinstance(d, dict):
        return pending
    dtype = d.get("type")
    if dtype == "user":
        content = d.get("content")
        try:
            blob = json.dumps(content, ensure_ascii=False, default=str)
        except Exception:
            blob = ""
        if "functionResponse" in blob:
            return pending  # 工具结果回包，不算新一轮
        txt = content if isinstance(content, str) else _text_of(content)
        if (txt or "").strip():
            out["phase"] = "thinking"
            pending = {}
        return pending
    if dtype in ("gemini", "model", "assistant"):
        content = d.get("content")
        txt = content if isinstance(content, str) else _text_of(content)
        if (txt or "").strip():
            out["reply"] = txt.strip()[:500]
        calls = d.get("toolCalls") or []
        pending = {}
        awaiting = False
        for c in calls:
            if not isinstance(c, dict):
                continue
            name = str(c.get("name") or "")
            cid = str(c.get("id") or name)
            st = str(c.get("status") or "").lower()
            if name:
                out["step"] = name
                out["step_name"] = name
            if st == "awaiting_approval":
                awaiting = True
                out["pending_ask"] = f"要运行 {name} 吗？" if name else "等你确认"
            elif st in ("scheduled", "executing", "validating"):
                pending[cid] = name
        if awaiting:
            out["phase"] = "ask"
        elif pending:
            out["phase"] = "tool"
        elif calls:
            out["phase"] = "thinking"
        else:
            out["phase"] = "done"
        return pending
    if dtype == "error":
        out["phase"] = "error"
        out["error"] = str(d.get("content") or "")[:160]
        return {}
    if dtype == "info" and "cancel" in str(d.get("content") or "").lower():
        out["phase"] = "aborted"
        return {}
    return pending


def read_qwen_session(session_id, path=None):
    """读一个 Qwen Code 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.qwen/projects/<项目>/chats/<id>.jsonl。
    照搬 magpie-agent-office 的 geminiEvents（Qwen 与 Gemini CLI 同格式），
    见 _gemini_record。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": ""}
    path = path or _find_session_file_for("qwen", session_id)
    if path is None:
        return out
    pending = {}
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        pending = _gemini_record(out, pending, d)
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def read_gemini_session(session_id, path=None):
    """读一个 Gemini CLI 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.gemini/tmp/<项目>/chats/session-*.jsonl，也可能是一整份
    JSON 文档（{sessionId, messages: [...]}，见 magpie readGemini）。
    事件逻辑与 Qwen 完全一样（同一 geminiEvents），见 _gemini_record。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": ""}
    path = path or _find_session_file_for("gemini", session_id)
    if path is None:
        return out
    pending = {}
    if path.suffix == ".json":
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            doc = None
        if isinstance(doc, dict) and isinstance(doc.get("messages"), list):
            for m in doc["messages"]:
                pending = _gemini_record(out, pending, m)
            if out["phase"] == "ask" and not out["pending_ask"]:
                out["pending_ask"] = out["reply"]
            return out
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if isinstance(d, dict) and isinstance(d.get("messages"), list):
            for m in d["messages"]:
                pending = _gemini_record(out, pending, m)
        else:
            pending = _gemini_record(out, pending, d)
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def read_kimi_session(session_id, path=None):
    """读一个 Kimi Code 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.kimi-code/sessions/<项目>/<会话>/agents/<agent>/wire.jsonl。
    照搬 magpie-agent-office 的 kimiEvents：
    turn.prompt / agent.turn.started -> thinking；
    interaction.request kind=question -> ask，kind=approval -> ask（等确认，
    桥没有单独的 approval phase，统一按“需要你”报）；
    interaction.resolved -> 回到 tool/thinking；
    turn.ended / agent.turn.ended：cancelled/interrupted/max-tokens -> aborted，
    error/failed -> error，其余 -> done；
    context.append_loop_event：tool.call -> tool，tool.result -> 结算，
    content.part text -> reply。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_session_file_for("kimi", session_id)
    if path is None:
        return out
    pending = {}
    approvals = {}
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        dtype = d.get("type")
        e = d.get("event") or {}
        if dtype == "profile.bind":
            # magpie kimiEvents：profile.bind 定模型与 cwd（项目名）。
            env = d.get("environmentDisclosure") or {}
            if env.get("cwd"):
                out["project"] = _base(env["cwd"])
            continue
        if dtype == "turn.prompt":
            out["phase"] = "thinking"
            out["reply"] = ""
            pending.clear()
            approvals.clear()
            continue
        if dtype == "agent.turn.started":
            out["phase"] = "thinking"
            out["reply"] = ""
            out["error"] = ""
            pending.clear()
            approvals.clear()
            continue
        if dtype == "llm.request":
            if out["phase"] not in ("tool", "ask"):
                out["phase"] = "thinking"
            continue
        if dtype == "interaction.request":
            kind = d.get("kind")
            rid = str(d.get("id") or "")
            approvals[rid] = "ask"
            out["step"] = "Question" if kind == "question" else "Approval"
            out["step_name"] = out["step"]
            out["phase"] = "ask"
            if kind != "question":
                out["pending_ask"] = "等你确认是否可以执行"
            continue
        if dtype == "interaction.resolved":
            approvals.pop(str(d.get("id") or ""), None)
            out["phase"] = "tool" if pending else "thinking"
            continue
        if dtype in ("turn.cancel", "prompt.aborted"):
            out["phase"] = "aborted"
            pending.clear()
            approvals.clear()
            continue
        if dtype in ("turn.ended", "agent.turn.ended"):
            reason = str(d.get("reason") or d.get("outcome") or "").lower()
            err = d.get("error")
            err = (err.get("message") if isinstance(err, dict) else err) or ""
            pending.clear()
            approvals.clear()
            if reason in ("cancelled", "canceled", "aborted", "interrupted",
                          "max-tokens", "max_tokens"):
                out["phase"] = "aborted"
            elif reason in ("error", "failed", "failure"):
                out["phase"] = "error"
                out["error"] = str(err or "Turn failed")[:160]
            else:
                out["phase"] = "done"
            continue
        if dtype == "forked":
            out["phase"] = "thinking"
            out["reply"] = ""
            pending.clear()
            approvals.clear()
            continue
        if dtype == "context.append_loop_event":
            etype = e.get("type")
            if etype == "step.begin":
                if not approvals:
                    out["phase"] = "tool" if pending else "thinking"
                continue
            if etype == "tool.call":
                cid = str(e.get("toolCallId") or "")
                pending[cid] = str(e.get("name") or "")
                if e.get("name"):
                    out["step"] = str(e["name"])
                    out["step_name"] = str(e["name"])
                if not approvals:
                    out["phase"] = "tool"
                continue
            if etype == "tool.result":
                pending.pop(str(e.get("toolCallId") or ""), None)
                if not approvals:
                    out["phase"] = "tool" if pending else "thinking"
                continue
            if etype == "content.part":
                part = e.get("part") or {}
                if part.get("type") == "text" and part.get("text"):
                    out["reply"] = str(part["text"]).strip()[:500]
                    if out["phase"] not in ("tool", "ask"):
                        out["phase"] = "thinking"
                elif part.get("type") == "think":
                    if out["phase"] not in ("tool", "ask"):
                        out["phase"] = "thinking"
                continue
            continue
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def _append_chunk(text, chunk, max_n):
    """magpie 的 appendChunk：拼一段流式文本，空白归一、去头留尾、截断。
    每次 trim 会把 ["hello ", "world"] 拼成 "helloworld"，所以只 trim 头。"""
    t = re.sub(r"\s+", " ", (text or "") + str(chunk or "")).lstrip()
    return t[:max_n + 2]


def _clip(s, n):
    """magpie 的 clip：空白归一，超长截断加 …。"""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:n - 1].rstrip() + "…" if len(s) > n else s


def read_pi_session(session_id, path=None):
    """读一个 Pi 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.pi/agent/sessions/<目录>/<时间>_<id>.jsonl。
    照搬 magpie-agent-office 的 piEvents：session 定 cwd；message 里
    user -> 新一轮（thinking），toolResult -> 结算，assistant 的文本
    -> reply、toolCall -> tool，stopReason stop/length -> done，
    aborted -> aborted，error -> error。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_session_file_for("pi", session_id)
    if path is None:
        return out
    pending = {}
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        dtype = d.get("type")
        if dtype == "session":
            if d.get("cwd"):
                out["project"] = _base(d["cwd"])
            continue
        m = d.get("message")
        if dtype != "message" or not isinstance(m, dict):
            continue
        role = m.get("role")
        if role == "user":
            txt = _text_of(m.get("content"))
            if txt.strip():
                out["phase"] = "thinking"
                out["reply"] = ""
                out["error"] = ""
                pending.clear()
            continue
        if role == "toolResult":
            pending.pop(str(m.get("toolCallId") or ""), None)
            if not pending and out["phase"] in ("tool", "ask"):
                out["phase"] = "thinking"
            continue
        if role == "assistant":
            parts = m.get("content") if isinstance(m.get("content"), list) else []
            txt = "\n".join(str(p.get("text") or "") for p in parts
                            if isinstance(p, dict) and p.get("type") == "text").strip()
            if txt:
                out["reply"] = txt[:500]
            for p in parts:
                if isinstance(p, dict) and p.get("type") == "toolCall":
                    cid = str(p.get("id") or "")
                    name = str(p.get("name") or "")
                    pending[cid] = name
                    out["step"] = name
                    out["step_name"] = name
                    out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
            stop = m.get("stopReason")
            if stop in ("stop", "length"):
                out["phase"] = "done"
                pending.clear()
            elif stop == "aborted":
                out["phase"] = "aborted"
                pending.clear()
            elif stop == "error":
                out["phase"] = "error"
                out["error"] = str(m.get("errorMessage") or "")[:160]
                pending.clear()
            continue
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def _copilot_text(value, depth=0):
    """magpie 的 extractCopilotText：从 Copilot 事件的 content/message 里
    抠纯文本（字符串、数组、{text}、{content}、{message}，最多 4 层）。"""
    if value is None or depth > 4:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_copilot_text(v, depth + 1) for v in value)
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        if isinstance(value.get("content"), str):
            return value["content"]
        if isinstance(value.get("content"), list):
            return _copilot_text(value["content"], depth + 1)
        if isinstance(value.get("message"), str):
            return value["message"]
    return ""


def read_copilot_session(session_id, path=None):
    """读一个 GitHub Copilot CLI 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.copilot/session-state/<会话>/events.jsonl。
    照搬 magpie-agent-office 的 copilotEvents（事件形状参考
    whatsmyagentdoing 的 Copilot parser，MIT）：session.start 定 cwd；
    user.message -> 新一轮；assistant.message -> reply；tool.execution_start
    -> tool，_complete -> 结算，_error -> error；session.end -> done，
    session.error -> error。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_session_file_for("copilot", session_id)
    if path is None:
        return out
    pending = {}
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        data = d.get("data") or d
        dtype = d.get("type")
        if dtype == "session.start":
            ctx = data.get("context") or {}
            cwd = ctx.get("cwd") or ctx.get("gitRoot") or ""
            if cwd:
                out["project"] = _base(cwd)
            continue
        if dtype == "user.message":
            txt = _copilot_text(data.get("content") if data.get("content") is not None
                                else data.get("transformedContent") if data.get("transformedContent") is not None
                                else data.get("prompt"))
            if txt.strip():
                out["phase"] = "thinking"
                out["reply"] = ""
                out["error"] = ""
                pending.clear()
            continue
        if dtype == "assistant.message":
            txt = _copilot_text(data.get("content") if data.get("content") is not None
                                else data.get("message"))
            if txt.strip():
                out["reply"] = txt.strip()[:500]
            if out["phase"] not in ("tool", "ask"):
                out["phase"] = "thinking"
            continue
        if dtype == "tool.execution_start":
            name = str(data.get("toolName") or data.get("tool_name") or "tool")
            cid = str(data.get("toolCallId") or data.get("callId") or data.get("id") or "")
            pending[cid] = name
            out["step"] = name
            out["step_name"] = name
            out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
            continue
        if dtype == "tool.execution_complete":
            cid = str(data.get("toolCallId") or data.get("callId") or data.get("id") or "")
            pending.pop(cid, None)
            if not pending and out["phase"] in ("tool", "ask"):
                out["phase"] = "thinking"
            continue
        if dtype == "tool.execution_error":
            out["phase"] = "error"
            out["error"] = str(data.get("message") or "Tool error")[:160]
            continue
        if dtype == "session.end":
            out["phase"] = "done"
            pending.clear()
            continue
        if dtype == "session.error":
            out["phase"] = "error"
            out["error"] = str(data.get("message") or data.get("error") or "")[:160]
            continue
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def read_grok_session(session_id, path=None):
    """读一个 Grok Build 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.grok/sessions/<项目>/<会话>/updates.jsonl，另有 summary.json
    （cwd/标题/模型）。每行是 {timestamp（秒）, params: {update:
    {sessionUpdate, ...}}}，chunk 类型参考 whatsmyagentdoing 的 Grok reader。
    照搬 magpie-agent-office 的 grokEvents：user_message_chunk -> 新一轮，
    agent_message_chunk -> reply（流式累加），tool_call/tool_call_update
    -> tool（completed/complete/failed -> 结算），turn_completed 按
    stop_reason：rate_limit -> error，max_tokens/refusal/cancelled/
    interrupted/aborted -> aborted，error/failed -> error，其余 -> done。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_session_file_for("grok", session_id)
    if path is None:
        return out
    try:
        meta = json.loads((path.parent / "summary.json").read_text(encoding="utf-8"))
        cwd = (meta.get("info") or {}).get("cwd") or ""
        if cwd:
            out["project"] = _base(cwd)
    except Exception:
        pass
    pending = {}
    previous = ""
    user_buf = ""
    user_turn = None
    user_prompted = False
    reply_stream = None
    reply_buf = ""

    def _complete_tool(call_id, title):
        if call_id in pending:
            if title:
                pending[call_id] = title
            pending.pop(call_id, None)
        if not pending and out["phase"] == "tool":
            out["phase"] = "thinking"

    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        p = d.get("params") or {}
        e = p.get("update") or {}
        utype = e.get("sessionUpdate")
        tm = p.get("_meta") or {}
        start = tm.get("turnStartMs")
        if utype == "user_message_chunk":
            if previous != utype or (isinstance(start, (int, float))
                                     and start != user_turn):
                reply_stream = None
                reply_buf = ""
                user_buf = ""
                user_prompted = False
                user_turn = start
            user_buf = _append_chunk(
                user_buf, (e.get("content") or {}).get("text"), 500)
            if not user_prompted and user_buf.strip():
                user_prompted = True
                out["phase"] = "thinking"
                out["reply"] = ""
                out["error"] = ""
                pending.clear()
            if out["phase"] not in ("tool", "ask"):
                out["phase"] = "thinking"
        elif utype == "agent_thought_chunk":
            if out["phase"] not in ("tool", "ask"):
                out["phase"] = "thinking"
        elif utype == "agent_message_chunk":
            stream_start = tm.get("streamStartMs")
            if (stream_start is not None and stream_start != reply_stream) or \
                    (stream_start is None and previous != utype):
                reply_stream = stream_start
                reply_buf = ""
            reply_buf = _append_chunk(
                reply_buf, (e.get("content") or {}).get("text"), 500)
            if reply_buf:
                out["reply"] = reply_buf[:500]
            if out["phase"] not in ("tool", "ask"):
                out["phase"] = "thinking"
        elif utype in ("tool_call", "tool_call_update"):
            call_id = str(e.get("toolCallId") or e.get("id") or "")
            title = (e.get("title")
                     or ((e.get("_meta") or {}).get("x.ai/tool") or {}).get("name")
                     or ((tm.get("updateParams") or {}).get("title")) or "")
            status = str(e.get("status")
                         or (tm.get("updateParams") or {}).get("status") or "").lower()
            if status in ("completed", "complete", "failed"):
                _complete_tool(call_id, title)
            elif call_id:
                if call_id in pending:
                    if title:
                        pending[call_id] = title
                        out["step"] = title
                        out["step_name"] = title
                else:
                    pending[call_id] = title or "Tool"
                    out["step"] = title or "Tool"
                    out["step_name"] = title or "Tool"
                if out["phase"] not in ("ask",):
                    out["phase"] = "tool"
        elif utype == "turn_completed":
            pending.clear()
            reason = str(e.get("stop_reason") or "").lower()
            if reason == "rate_limit":
                out["phase"] = "error"
                out["error"] = "Rate limited"
            elif reason in ("max_tokens", "refusal", "cancelled", "canceled",
                            "interrupted", "aborted"):
                out["phase"] = "aborted"
            elif reason in ("error", "failed"):
                out["phase"] = "error"
                out["error"] = "Turn failed"
            else:
                out["phase"] = "done"
        elif utype == "retry_state":
            if out["phase"] not in ("tool", "ask"):
                out["phase"] = "thinking"
        if utype:
            previous = utype
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def read_codex_session(session_id, path=None):
    """读一个 Codex 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.codex/sessions/YYYY/MM/DD/rollout-…-<thread>.jsonl。
    照搬 magpie-agent-office 的 codexEvents：
    session_meta / turn_context 定 cwd 与模型；event_msg 里 task_started ->
    thinking，user_message / item_completed(UserMessage) -> 新一轮，
    exec_approval_request / apply_patch_approval_request /
    request_permissions -> ask（等确认，桥没有单独的 approval phase，
    统一按“需要你”报），request_user_input -> ask，agent_message -> reply，
    task_complete -> done，turn_aborted -> aborted，error -> error；
    response_item 里 function_call / custom_tool_call / local_shell_call ->
    tool，对应 _output -> 结算，message -> reply，reasoning -> thinking。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_session_file_for("codex", session_id)
    if path is None:
        return out
    pending = {}
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        dtype = d.get("type")
        p = d.get("payload") or {}
        if dtype == "session_meta":
            if p.get("id") or p.get("session_id"):
                pass  # 桥不追踪 started/updated（取文件 mtime）
            if p.get("cwd"):
                out["project"] = _base(p["cwd"])
            continue
        if dtype == "turn_context":
            if p.get("cwd"):
                out["project"] = _base(p["cwd"])
            continue
        if dtype == "event_msg":
            etype = p.get("type")
            if etype == "task_started":
                out["phase"] = "thinking"
                out["error"] = ""
                pending.clear()
            elif etype == "user_message":
                txt = p.get("message") or ""
                if str(txt).strip():
                    out["phase"] = "thinking"
                    out["reply"] = ""
                    out["error"] = ""
                    pending.clear()
            elif etype == "item_completed":
                item = p.get("item") or {}
                if item.get("type") == "UserMessage":
                    txt = _text_of(item.get("content"))
                    if txt.strip():
                        out["phase"] = "thinking"
                        out["reply"] = ""
                        out["error"] = ""
                        pending.clear()
            elif etype in ("exec_approval_request",
                           "apply_patch_approval_request",
                           "request_permissions"):
                out["phase"] = "ask"
                cmd = p.get("command") or ""
                if etype == "exec_approval_request":
                    out["step_name"] = "shell"
                    out["step"] = ("shell · " + str(cmd))[:90] if cmd else "shell"
                elif etype == "apply_patch_approval_request":
                    out["step_name"] = "apply_patch"
                    out["step"] = "apply_patch"
                else:
                    out["step_name"] = "request_permissions"
                    out["step"] = "request_permissions"
                out["pending_ask"] = (f"要运行 {cmd} 吗？" if cmd
                                      else "等你确认是否可以执行")
            elif etype == "request_user_input":
                out["phase"] = "ask"
            elif etype == "agent_message":
                msg = p.get("message") or ""
                if str(msg).strip():
                    out["reply"] = str(msg).strip()[:500]
            elif etype == "task_complete":
                out["phase"] = "done"
                pending.clear()
                last = p.get("last_agent_message") or ""
                if str(last).strip():
                    out["reply"] = str(last).strip()[:500]
            elif etype == "turn_aborted":
                out["phase"] = "aborted"
                pending.clear()
            elif etype == "error":
                out["phase"] = "error"
                out["error"] = str(p.get("message") or "")[:160]
                pending.clear()
            continue
        if dtype == "response_item":
            rtype = p.get("type")
            if rtype == "function_call":
                cid = str(p.get("call_id") or "")
                name = str(p.get("name") or "")
                pending[cid] = name
                out["step"] = name
                out["step_name"] = name
                out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
            elif rtype == "custom_tool_call":
                cid = str(p.get("call_id") or "")
                name = str(p.get("name") or "")
                pending[cid] = name
                out["step"] = name
                out["step_name"] = name
                out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
            elif rtype == "local_shell_call":
                cid = str(p.get("call_id") or "")
                action = p.get("action") or {}
                cmd = action.get("command") or ""
                pending[cid] = "shell"
                out["step"] = ("shell · " + str(cmd))[:90] if cmd else "shell"
                out["step_name"] = "shell"
                out["phase"] = "tool"
            elif rtype in ("function_call_output", "custom_tool_call_output",
                           "local_shell_call_output"):
                pending.pop(str(p.get("call_id") or ""), None)
                if not pending and out["phase"] in ("tool", "ask"):
                    out["phase"] = "thinking"
            elif rtype == "message":
                if p.get("role") == "assistant":
                    txt = _text_of(p.get("content")).strip()
                    if txt:
                        out["reply"] = txt[:500]
            elif rtype == "reasoning":
                if out["phase"] not in ("tool", "ask") and out["phase"] != "done":
                    out["phase"] = "thinking"
            continue
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def _read_dsh_text(path):
    """读 DSH 的会话文件（zstd 压缩的 session.v4.jsonl.zstd），返回解压后的文本。
    优先用 zstandard 模块（requirements.txt 已加），没有就调 zstd 命令行，
    都没有返回 ""（reader 回空状态，不报错、不炸桥）。"""
    try:
        import zstandard
        dctx = zstandard.ZstdDecompressor()
        with open(path, "rb") as f:
            return dctx.stream_reader(f).read().decode("utf-8", errors="replace")
    except ImportError:
        pass
    except Exception:
        return ""
    try:
        proc = subprocess.run(["zstd", "-dc", str(path)],
                              capture_output=True, timeout=30, **_NO_WINDOW)
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", errors="replace")
    except Exception:
        pass
    return ""


def _dsh_events(records):
    """DSH 的状态机（纯函数，magpie dshEvents 的事件循环，不碰文件）：
    session 定 cwd；session/title 定标题（标题由 _session_title 另取，
    这里不返回）；turn/start -> thinking；tool/call -> tool；
    approval/asked -> ask（等确认）；approval/decided -> 回到 tool/thinking；
    tool/result -> 结算；assistant/message -> reply；turn/end 按
    reason.kind：aborted -> aborted，error -> error，其余 -> done。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    pending = {}
    for d in records:
        if not isinstance(d, dict):
            continue
        dtype = d.get("type")
        x = d.get("data") or {}
        if dtype == "session":
            if d.get("cwd"):
                out["project"] = _base(d["cwd"])
            continue
        if dtype == "working-directory/change":
            cwd = x.get("cwd") or x.get("to") or ""
            if cwd:
                out["project"] = _base(cwd)
            continue
        if dtype == "user/message":
            src = x.get("source") or {}
            if src.get("kind") == "user":
                txt = _text_of(x.get("content"))
                if txt.strip():
                    out["phase"] = "thinking"
                    out["reply"] = ""
                    out["error"] = ""
                    pending.clear()
            continue
        if dtype == "turn/start":
            out["phase"] = "thinking"
            out["error"] = ""
            pending.clear()
            continue
        if dtype == "tool/call":
            cid = str(x.get("callId") or "")
            name = str(x.get("name") or "")
            pending[cid] = name
            out["step"] = name
            out["step_name"] = name
            out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
            continue
        if dtype == "approval/asked":
            out["phase"] = "ask"
            out["pending_ask"] = "等你确认是否可以执行"
            continue
        if dtype == "approval/decided":
            if out["phase"] == "ask":
                out["phase"] = "tool" if pending else "thinking"
            continue
        if dtype == "tool/result":
            msg = x.get("message") or {}
            src = msg.get("source") or {}
            tid = str(msg.get("toolCallId") or src.get("callId") or "")
            pending.pop(tid, None)
            if not pending and out["phase"] in ("tool", "ask"):
                out["phase"] = "thinking"
            continue
        if dtype == "assistant/message":
            msg = x.get("message") or {}
            content = msg.get("content")
            txt = ""
            if isinstance(content, list):
                txt = "\n".join(str(b.get("text") or "") for b in content
                                if isinstance(b, dict) and b.get("type") == "text").strip()
            if txt:
                out["reply"] = txt[:500]
            continue
        if dtype == "turn/end":
            reason = x.get("reason") or {}
            kind = str(reason.get("kind") or "")
            pending.clear()
            if kind == "aborted":
                out["phase"] = "aborted"
            elif kind == "error":
                out["phase"] = "error"
                err = reason.get("error") or {}
                out["error"] = str(err.get("message") if isinstance(err, dict)
                                   else err or "")[:160]
            else:
                out["phase"] = "done"
            continue
    if out["phase"] == "ask" and not out["pending_ask"]:
        out["pending_ask"] = out["reply"]
    return out


def read_dsh_session(session_id, path=None):
    """读一个 DeepSeek Harness 会话的状态。返回 dict（与 read_claude_session 同形）。
    会话文件：~/.dsh/sessions/<目录>/<会话>/session.v4.jsonl.zstd，
    整份解压后取最后 400 条事件跑 _dsh_events。解压不了（本机没有
    zstandard 模块也没有 zstd 命令行）时回空状态，不报错。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    path = path or _find_session_file_for("dsh", session_id)
    if path is None:
        return out
    text = _read_dsh_text(path)
    if not text:
        return out
    records = []
    for line in text.splitlines()[-400:]:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            records.append(json.loads(line))
        except Exception:
            continue
    return _dsh_events(records)


# ---- 0.2.59 SQLite 型 harness 的读库工具 ----
# 权威来源：research/storage-schemas-2026-11-30.md（OpenCode 2.2.5/2.3.0
# 与 Goose 1.57.0/schema v17 源码直读；Cursor/Droid/mcode 为第三方实测）。
# 五个存储都没有统一的 status 字段，“进行中/已完成/出错/等用户”全靠
# 最后一条记录的形态推断（见各 reader 注释）；凡标“推断”的都未经真机验证。


def _sqlite_connect(db_path):
    """只读打开一个 SQLite 库（mode=ro，不写、不建 WAL、不改库）。
    返回 connection，调用方负责 close。"""
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def _table_columns(con, table):
    """某表的列名集合（PRAGMA table_info）。读库时按实有列容错，
    旧库缺列不报错（Goose v18 相对 v17 有增量列，OpenCode 有实验表）。"""
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    except Exception:
        return set()


def _goose_ts(text):
    """Goose sessions.updated_at（UTC 文本 YYYY-MM-DD HH:MM:SS）→ epoch 秒。"""
    if not text:
        return 0
    try:
        dt = datetime.strptime(str(text).strip(), "%Y-%m-%d %H:%M:%S")
        return calendar.timegm(dt.timetuple())
    except Exception:
        return 0


def _opencode_list_sessions(db):
    """opencode.db 里的会话：[(session_id, project, updated_ts)]。
    v2 优先（session_v2），没有 v2 表时回落 v1（session）。
    time_* 是毫秒 epoch，统一换算成秒。"""
    rows = []
    try:
        con = _sqlite_connect(db)
        try:
            tables = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            table = None
            if "session_v2" in tables:
                table = "session_v2"
            elif "session" in tables:
                table = "session"
            if table is None:
                return []
            cols = _table_columns(con, table)
            if "id" not in cols:
                return []
            sel = ["id"]
            sel.append("directory" if "directory" in cols else "''")
            if "time_updated" in cols:
                sel.append("time_updated")
            elif "time_created" in cols:
                sel.append("time_created")
            else:
                sel.append("0")
            for sid, directory, ts in con.execute(
                    f"SELECT {', '.join(sel)} FROM {table}"):
                proj = _base(directory) if directory else ""
                rows.append((str(sid), proj, (ts or 0) / 1000.0))
        finally:
            con.close()
    except Exception:
        return []
    return rows


def _goose_list_sessions(db):
    """sessions.db 里的会话：[(session_id, project, updated_ts)]。
    updated_at 是 UTC 文本，解析失败时回落到该会话最新一条消息的时间。"""
    rows = []
    try:
        con = _sqlite_connect(db)
        try:
            tables = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "sessions" not in tables:
                return []
            cols = _table_columns(con, "sessions")
            if "id" not in cols:
                return []
            sel = ["id"]
            sel.append("working_dir" if "working_dir" in cols else "''")
            sel.append("updated_at" if "updated_at" in cols else "NULL")
            has_messages = "messages" in tables
            for sid, wd, ua in con.execute(
                    f"SELECT {', '.join(sel)} FROM sessions"):
                proj = _base(wd) if wd else ""
                ts = _goose_ts(ua)
                if ts <= 0 and has_messages:
                    try:
                        r = con.execute(
                            "SELECT MAX(created_timestamp) FROM messages "
                            "WHERE session_id = ?", (sid,)).fetchone()
                        if r and r[0]:
                            ts = r[0] / 1000.0
                    except Exception:
                        pass
                rows.append((str(sid), proj, ts))
        finally:
            con.close()
    except Exception:
        return []
    return rows


def _sqlite_session_exists(harness, session_id, db):
    """库里是否确有该会话（_find_session_file_for 用）。"""
    try:
        con = _sqlite_connect(db)
        try:
            tables = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if harness == "opencode":
                table = "session_v2" if "session_v2" in tables else \
                    ("session" if "session" in tables else None)
                if table is None:
                    return False
                row = con.execute(
                    f"SELECT 1 FROM {table} WHERE id = ? LIMIT 1",
                    (session_id,)).fetchone()
                return row is not None
            if harness == "goose":
                if "sessions" not in tables:
                    return False
                row = con.execute(
                    "SELECT 1 FROM sessions WHERE id = ? LIMIT 1",
                    (session_id,)).fetchone()
                return row is not None
        finally:
            con.close()
    except Exception:
        return False
    return False


def _goose_text_blocks(content_json):
    """Goose messages.content_json（JSON 数组）→ 纯文本（只取 text 块）。"""
    try:
        arr = json.loads(content_json) if isinstance(content_json, str) else []
    except Exception:
        return ""
    parts = []
    if isinstance(arr, list):
        for b in arr:
            if isinstance(b, dict) and b.get("type") == "text":
                t = b.get("text")
                if t:
                    parts.append(str(t))
    return "".join(parts)


def _sqlite_session_title(agent, session_id, path):
    """opencode/goose：库里第一条用户消息的文本当标题。"""
    try:
        con = _sqlite_connect(path)
        try:
            tables = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if agent == "opencode":
                if "session_message" in tables:
                    row = con.execute(
                        "SELECT data FROM session_message "
                        "WHERE session_id = ? AND type = 'user' "
                        "ORDER BY seq ASC LIMIT 1",
                        (session_id,)).fetchone()
                    if row:
                        try:
                            d = json.loads(row[0])
                            if isinstance(d, dict) and d.get("text"):
                                return str(d["text"]).strip()
                        except Exception:
                            pass
                if "message" in tables:
                    # v1 回落：message.data 的 text，或 part 的 text 块。
                    row = con.execute(
                        "SELECT data FROM message WHERE session_id = ? "
                        "ORDER BY time_created ASC LIMIT 1",
                        (session_id,)).fetchone()
                    if row:
                        try:
                            d = json.loads(row[0])
                            if isinstance(d, dict) and d.get("text"):
                                return str(d["text"]).strip()
                        except Exception:
                            pass
                    if "part" in tables:
                        row = con.execute(
                            "SELECT data FROM part WHERE session_id = ? "
                            "ORDER BY time_created ASC LIMIT 1",
                            (session_id,)).fetchone()
                        if row:
                            try:
                                d = json.loads(row[0])
                                if isinstance(d, dict) and d.get("type") == "text" \
                                        and d.get("text"):
                                    return str(d["text"]).strip()
                            except Exception:
                                pass
            elif agent == "goose":
                if "messages" in tables:
                    row = con.execute(
                        "SELECT content_json FROM messages "
                        "WHERE session_id = ? AND role = 'user' "
                        "ORDER BY id ASC LIMIT 1",
                        (session_id,)).fetchone()
                    if row:
                        return _goose_text_blocks(row[0]).strip()
        finally:
            con.close()
    except Exception:
        return ""
    return ""


def _opencode_state_from_rows(out, rows):
    """v2 session_message 行 [(type, seq, data_json)]（按 seq 升序）→ 状态。
    idle 行（outcome）是 turn 的权威边界；assistant 行的 data.finish /
    data.time.completed 缺失 = 还在跑；tool 块 state.status streaming /
    running = 工具执行中。"""
    for typ, _seq, data_json in rows:
        try:
            data = json.loads(data_json) if isinstance(data_json, str) else {}
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        if typ == "user":
            t = str(data.get("text") or "").strip()
            if t:
                out["phase"] = "thinking"
                out["step"] = ""
                out["step_name"] = ""
        elif typ == "assistant":
            tool_name = ""
            tool_err = ""
            for b in (data.get("content") or []):
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool":
                    st = b.get("state") or {}
                    status = st.get("status")
                    if status in ("streaming", "running"):
                        tool_name = str(b.get("name") or "")
                    elif status == "error":
                        tool_err = str((st.get("error") or {}).get("message") or "")
            texts = [str(b.get("text") or "") for b in (data.get("content") or [])
                     if isinstance(b, dict) and b.get("type") == "text"]
            if texts:
                out["reply"] = "\n".join(texts)[:500]
            if tool_err:
                out["phase"] = "error"
                out["error"] = tool_err[:200]
            elif tool_name:
                out["phase"] = "tool"
                out["step"] = tool_name
                out["step_name"] = tool_name
            elif data.get("error"):
                out["phase"] = "error"
                out["error"] = str((data.get("error") or {}).get("message")
                                   or data.get("error"))[:200]
            elif data.get("finish") == "error":
                out["phase"] = "error"
                out["error"] = "opencode 运行出错。"
            elif data.get("finish") or (data.get("time") or {}).get("completed"):
                out["phase"] = "done"
            else:
                out["phase"] = "thinking"
        elif typ == "idle":
            outcome = data.get("outcome")
            if outcome == "succeeded":
                out["phase"] = "done"
            elif outcome == "failed":
                out["phase"] = "error"
                err = data.get("error") or {}
                out["error"] = str(err.get("message") or "opencode 运行出错。")[:200]
            elif outcome == "interrupted":
                out["phase"] = "aborted"
        # 其余类型（synthetic/system/shell/skill/compaction/…）忽略。
    return out


def _opencode_v1_state(out, con, session_id):
    """v1 回落：message（role）+ part（type=text/tool/step-finish）。"""
    try:
        msgs = con.execute(
            "SELECT id, data FROM message WHERE session_id = ? "
            "ORDER BY time_created ASC", (session_id,)).fetchall()
    except Exception:
        return out
    for mid, data_json in msgs[-50:]:
        try:
            data = json.loads(data_json) if isinstance(data_json, str) else {}
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        role = data.get("role")
        if role == "user":
            out["phase"] = "thinking"
            continue
        if role != "assistant":
            continue
        try:
            parts = con.execute(
                "SELECT data FROM part WHERE message_id = ? "
                "ORDER BY time_created ASC", (mid,)).fetchall()
        except Exception:
            parts = []
        tool_name = ""
        tool_err = ""
        texts = []
        finished = False
        for (pdata,) in parts:
            try:
                p = json.loads(pdata) if isinstance(pdata, str) else {}
            except Exception:
                continue
            if not isinstance(p, dict):
                continue
            ptype = p.get("type")
            if ptype == "text" and p.get("text"):
                texts.append(str(p["text"]))
            elif ptype == "tool":
                st = p.get("state") or {}
                if st.get("status") in ("pending", "running"):
                    tool_name = str(p.get("tool") or p.get("name") or "")
                elif st.get("status") == "error":
                    tool_err = str((st.get("error") or {}).get("message") or "")
            elif ptype == "step-finish":
                finished = True
        if texts:
            out["reply"] = "\n".join(texts)[:500]
        if tool_err:
            out["phase"] = "error"
            out["error"] = tool_err[:200]
        elif tool_name:
            out["phase"] = "tool"
            out["step"] = tool_name
            out["step_name"] = tool_name
        elif data.get("error") or data.get("finish") == "error":
            out["phase"] = "error"
            out["error"] = str((data.get("error") or {}).get("message")
                               or "opencode 运行出错。")[:200]
        elif finished or data.get("finish") or \
                (data.get("time") or {}).get("completed"):
            out["phase"] = "done"
        else:
            out["phase"] = "thinking"
    return out


def read_opencode_session(session_id, path=None):
    """读一个 OpenCode 会话。v2：session_v2 + session_message（seq 排序）；
    某会话在 session_message 有行就读 v2，否则回落 v1（message + part）。
    只读打开 opencode.db。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    if path is None:
        path = _find_session_file_for("opencode", session_id)
    if not path:
        return out
    try:
        con = _sqlite_connect(path)
    except Exception:
        return out
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "session_v2" in tables:
            row = con.execute(
                "SELECT directory FROM session_v2 WHERE id = ?",
                (session_id,)).fetchone()
            if row and row[0]:
                out["project"] = _base(row[0])
                out["cwd"] = row[0]
            if "session_message" in tables:
                cols = _table_columns(con, "session_message")
                if "data" in cols and "session_id" in cols:
                    rows = con.execute(
                        "SELECT type, seq, data FROM session_message "
                        "WHERE session_id = ? ORDER BY seq ASC",
                        (session_id,)).fetchall()
                    if rows:
                        return _opencode_state_from_rows(out, rows[-200:])
        if "session" in tables:
            row = con.execute(
                "SELECT directory FROM session WHERE id = ?",
                (session_id,)).fetchone()
            if row and row[0]:
                out["project"] = _base(row[0])
                out["cwd"] = row[0]
            return _opencode_v1_state(out, con, session_id)
        return out
    except Exception:
        return out
    finally:
        try:
            con.close()
        except Exception:
            pass


def read_goose_session(session_id, path=None):
    """读一个 Goose 会话。sessions + messages（content_json 是 JSON 数组）。
    没有状态字段，靠最后一条消息推断：无配对 toolResponse 的 toolRequest
    → tool；actionRequired（等批准）→ ask；error 块 → error；否则 done。
    threads / thread_messages 只存在于旧迁移库、没有任何代码写入，不读。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    if path is None:
        path = _find_session_file_for("goose", session_id)
    if not path:
        return out
    try:
        con = _sqlite_connect(path)
    except Exception:
        return out
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "sessions" not in tables or "messages" not in tables:
            return out
        row = con.execute(
            "SELECT working_dir FROM sessions WHERE id = ?",
            (session_id,)).fetchone()
        if row and row[0]:
            out["project"] = _base(row[0])
            out["cwd"] = row[0]
        cols = _table_columns(con, "messages")
        if "content_json" not in cols or "role" not in cols:
            return out
        rows = con.execute(
            "SELECT role, content_json FROM messages "
            "WHERE session_id = ? ORDER BY id ASC",
            (session_id,)).fetchall()
        pending_tools = {}  # toolRequest id -> 工具名
        for role, content_json in rows[-200:]:
            try:
                blocks = json.loads(content_json) \
                    if isinstance(content_json, str) else []
            except Exception:
                continue
            if not isinstance(blocks, list):
                continue
            if role == "user":
                answered = False
                has_text = False
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "actionRequired":
                        data = b.get("data") or {}
                        if data.get("actionType") == "toolConfirmationResponse":
                            answered = True
                    if b.get("type") == "text" and b.get("text"):
                        has_text = True
                if has_text or answered:
                    out["phase"] = "thinking"
                    out["step"] = ""
                    out["step_name"] = ""
                    out["pending_ask"] = ""
                continue
            if role != "assistant":
                continue
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                btype = b.get("type")
                if btype == "text" and b.get("text"):
                    out["reply"] = str(b["text"])[:500]
                    out["phase"] = "done"
                elif btype == "toolRequest":
                    tid = str(b.get("id") or "")
                    tc = b.get("toolCall") or {}
                    val = tc.get("value") or {}
                    name = str(val.get("name") or "")
                    if tid:
                        pending_tools[tid] = name
                    out["phase"] = "tool"
                    out["step"] = name
                    out["step_name"] = name
                elif btype == "toolResponse":
                    tid = str(b.get("id") or "")
                    pending_tools.pop(tid, None)
                    tr = b.get("toolResult") or {}
                    if tr.get("status") == "error":
                        out["phase"] = "error"
                        out["error"] = str(tr.get("error")
                                           or "goose 工具执行出错。")[:200]
                    elif not pending_tools and out["phase"] == "tool":
                        out["phase"] = "thinking"
                elif btype == "actionRequired":
                    data = b.get("data") or {}
                    if data.get("actionType") == "toolConfirmation":
                        out["phase"] = "ask"
                        out["step"] = str(data.get("toolName") or "")
                        out["step_name"] = out["step"]
                        out["pending_ask"] = str(data.get("prompt") or "")[:500]
                elif btype == "error":
                    out["phase"] = "error"
                    out["error"] = str(b.get("message") or "goose 运行出错。")[:200]
        if pending_tools and out["phase"] not in ("ask", "error"):
            out["phase"] = "tool"
            name = next(iter(pending_tools.values()), "")
            out["step"] = name
            out["step_name"] = name
        return out
    except Exception:
        return out
    finally:
        try:
            con.close()
        except Exception:
            pass


def _cursor_user_text(content):
    """Cursor user 文本：去掉 <timestamp>/<user_query>/<user_info> 信封。
    有 <user_query> 时取它，否则去掉所有 <...> 标签。"""
    t = _text_of(content)
    if not t:
        return ""
    m = re.search(r"<user_query>(.*?)</user_query>", t, re.S)
    if m:
        return m.group(1).strip()
    return re.sub(r"<[^>]+>", "", t).strip()


def read_cursor_session(session_id, path=None):
    """读一个 Cursor 会话 transcript。每行只有 {role, message}；
    user 文本包在 <timestamp>/<user_query> 信封里；新版每轮末尾有
    turn_ended 行（旧版没有，须兼容）；工具输出不写入此文件。
    工作目录只能从 Shell 工具的 working_directory 捡（transcript 本身
    不记 cwd）。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    if path is None:
        path = _find_session_file_for("cursor", session_id)
    if not path:
        return out
    try:
        out["project"] = path.parent.parent.parent.name
    except Exception:
        pass
    last_tool = ""
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if d.get("type") == "turn_ended":
            if d.get("status") == "success":
                out["phase"] = "done"
            elif d.get("status") == "error":
                out["phase"] = "error"
                out["error"] = str(d.get("error") or "cursor 运行出错。")[:200]
            continue
        role = d.get("role")
        m = d.get("message") or {}
        content = m.get("content") if isinstance(m, dict) else None
        if role == "user":
            if _cursor_user_text(content):
                out["phase"] = "thinking"
                out["step"] = ""
                out["step_name"] = ""
            continue
        if role != "assistant":
            continue
        if isinstance(content, list):
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    out["reply"] = str(b["text"])[:500]
                    out["phase"] = "done"
                elif b.get("type") == "tool_use":
                    name = str(b.get("name") or "")
                    last_tool = name
                    out["phase"] = "tool"
                    out["step"] = name
                    out["step_name"] = name
                    inp = b.get("input") or {}
                    wd = inp.get("working_directory") \
                        if isinstance(inp, dict) else None
                    if wd and not out.get("cwd"):
                        out["cwd"] = str(wd)
    if out["phase"] == "tool" and last_tool:
        out["step"] = last_tool
        out["step_name"] = last_tool
    return out


def _droid_is_real_user(m):
    """Droid 的 user 消息里混着注入文本与纯工具结果，不算用户提问。
    真提问：有 text 块，且不以 system-reminder / <local-command /
    [Request interrupted 开头，且 visibility 不在 llm_only/user_only。"""
    if m.get("visibility") in ("llm_only", "user_only"):
        return False
    content = m.get("content")
    if isinstance(content, str):
        t = content.strip()
        return bool(t) and not t.startswith(
            ("[Request interrupted", "<local-command",
             "[escaped: system-reminder"))
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                t = str(b.get("text") or "").strip()
                if t and not t.startswith(
                        ("[Request interrupted", "<local-command",
                         "[escaped: system-reminder")):
                    return True
    return False


def read_droid_session(session_id, path=None):
    """读一个 Factory Droid 会话。行类型：session_start（头，含 cwd）、
    message（Claude 形态）、agent_turn_outcome（turn 边界，内部字段未知，
    只认位置）、session_end（会话关闭）。agent_turn_outcome /
    todo_state / compaction_state 的内部字段不要按猜测解析。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    if path is None:
        path = _find_session_file_for("droid", session_id)
    if not path:
        return out
    pending = {}  # tool_use id -> 工具名
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        typ = d.get("type")
        if typ == "session_start":
            cwd = d.get("cwd") or ""
            if cwd:
                out["project"] = _base(cwd)
                out["cwd"] = cwd
            continue
        if typ == "session_end":
            out["phase"] = "done"
            continue
        if typ == "agent_turn_outcome":
            if out["phase"] not in ("tool", "error"):
                out["phase"] = "done"
            continue
        if typ != "message":
            continue
        m = d.get("message") or {}
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content")
        if role == "user":
            if _droid_is_real_user(m):
                out["phase"] = "thinking"
                out["step"] = ""
                out["step_name"] = ""
                pending.clear()
            elif isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        pending.pop(str(b.get("tool_use_id") or ""), None)
                if not pending and out["phase"] == "tool":
                    out["phase"] = "thinking"
            continue
        if role != "assistant":
            continue
        blocks = content if isinstance(content, list) else []
        txt = _text_of(blocks)
        if txt.strip():
            out["reply"] = txt.strip()[:500]
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                name = str(b.get("name") or "")
                tid = str(b.get("id") or name)
                pending[tid] = name
                out["step"] = name
                out["step_name"] = name
                out["phase"] = "ask" if ASK_TOOLS.match(name) else "tool"
            elif b.get("type") == "tool_result":
                pending.pop(str(b.get("tool_use_id") or ""), None)
        if not pending and out["phase"] == "tool" and txt.strip():
            out["phase"] = "done"
    if pending and out["phase"] not in ("ask", "error"):
        out["phase"] = "tool"
        name = next(iter(pending.values()), "")
        out["step"] = name
        out["step_name"] = name
    return out


def _mcode_user_text(m):
    """MiniMax 用户原话：genuineUserQueryText 优先，否则 text 块拼接后
    去掉系统块（system-reminder / background-task-finished / Cron）。"""
    t = str(m.get("genuineUserQueryText") or "").strip()
    if t:
        return t
    t = _text_of(m.get("content"))
    if not t:
        return ""
    lines = []
    for ln in t.splitlines():
        s = ln.strip()
        if s.startswith(("[System CronTask", "[Cron Report")):
            continue
        if "[escaped: system-reminder" in s or \
                "<background-task-finished>" in s:
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def read_mcode_session(session_id, path=None):
    """读一个 MiniMax 会话 messages.jsonl。每行
    {message_id, turn_id, message:{role, content[], timestamp}}；
    role 有 user / assistant / toolResult；工具结果是独立的 toolResult 行
    （toolCallId 配对）。只有 messages.jsonl 的会话才读，旧版只有
    ledger.jsonl 的跳过（其事件须整段替换历史，桥不读）。"""
    out = {"phase": "", "step": "", "step_name": "", "pending_ask": "",
           "reply": "", "error": "", "project": ""}
    if path is None:
        path = _find_session_file_for("mcode", session_id)
    if not path:
        return out
    if path.name == "ledger.jsonl":
        return out
    pending = {}  # toolCall id -> 工具名
    for line in _tail_lines(path):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        m = d.get("message") or {}
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content") or []
        if role == "user":
            if _mcode_user_text(m):
                out["phase"] = "thinking"
                out["step"] = ""
                out["step_name"] = ""
                pending.clear()
            continue
        if role == "toolResult":
            tid = str(m.get("toolCallId") or d.get("toolCallId") or "")
            pending.pop(tid, None)
            if not pending and out["phase"] == "tool":
                out["phase"] = "thinking"
            continue
        if role != "assistant":
            continue
        tool_name = ""
        texts = []
        if isinstance(content, list):
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    texts.append(str(b["text"]))
                elif b.get("type") == "toolCall":
                    name = str(b.get("name") or "")
                    tid = str(b.get("id") or name)
                    pending[tid] = name
                    tool_name = name
        if texts:
            out["reply"] = "\n".join(texts)[:500]
        if tool_name:
            out["phase"] = "tool"
            out["step"] = tool_name
            out["step_name"] = tool_name
        elif texts:
            out["phase"] = "done"
    if pending and out["phase"] not in ("error",):
        out["phase"] = "tool"
        name = next(iter(pending.values()), "")
        out["step"] = name
        out["step_name"] = name
    return out


def read_session(harness, session_id, path=None):
    """按 harness 读会话状态。harness 不认识时按 Claude 格式读。
    注意：read_claude_session 默认只在 ~/.claude/projects 里找文件，
    codebuddy/workbuddy/qoder 的文件在各自的目录里，所以这里先按 harness
    把路径找出来再传进去（否则那些会话永远读不到、phase 回落 done）。
    绝不抛异常：会话文件是各家 agent 写的，损坏/截断/格式变化都可能
    让某个 reader 炸掉；这里炸掉会连累整张会话列表（list_all_sessions
    每条都调它）和正在跑的语音（_ask_cli 尾部读状态）——一个坏文件
    不能拖垮整台桥。读坏了回空状态、记一行日志。"""
    try:
        return _read_session_inner(harness, session_id, path)
    except Exception:
        log.exception("[agent-office] read_session failed for "
                      f"{harness} {session_id}")
        return {"phase": "", "step": "", "step_name": "", "pending_ask": "",
                "reply": "", "error": ""}


def _read_session_inner(harness, session_id, path=None):
    hdef = HARNESS_DEFS.get(harness)
    reader = (hdef or {}).get("reader")
    if reader is None:
        return {"phase": "", "step": "", "step_name": "", "pending_ask": "",
                "reply": "", "error": ""}
    if path is None:
        path = _find_session_file_for(harness, session_id)
    if reader == "claude":
        return read_claude_session(session_id, path)
    if reader == "codebuddy":
        return read_codebuddy_session(session_id, path)
    if reader == "gemini":
        if harness == "qwen":
            return read_qwen_session(session_id, path)
        return read_gemini_session(session_id, path)
    if reader == "kimi":
        return read_kimi_session(session_id, path)
    if reader == "codex":
        return read_codex_session(session_id, path)
    if reader == "dsh":
        return read_dsh_session(session_id, path)
    if reader == "pi":
        return read_pi_session(session_id, path)
    if reader == "copilot":
        return read_copilot_session(session_id, path)
    if reader == "grok":
        return read_grok_session(session_id, path)
    if reader == "opencode":
        return read_opencode_session(session_id, path)
    if reader == "goose":
        return read_goose_session(session_id, path)
    if reader == "cursor":
        return read_cursor_session(session_id, path)
    if reader == "droid":
        return read_droid_session(session_id, path)
    if reader == "mcode":
        return read_mcode_session(session_id, path)
    return read_claude_session(session_id, path)


def _harness_for_session(session_id):
    """某会话号属于哪个 harness（按会话文件反查，查不到返回 None）。"""
    try:
        for s in list_all_sessions():
            if s.get("session_id") == session_id:
                return s.get("agent")
    except Exception:
        pass
    return None


def _session_file_exists(harness, session_id):
    return _find_session_file_for(harness, session_id) is not None


def _session_title(path, agent="claude", session_id=None):
    """读会话文件的第一条用户消息当标题。绝不抛异常：标题只是列表里的
    一行字，读坏了回空串就行，不能让 list_all_sessions 整张表都炸掉。"""
    try:
        return _session_title_inner(path, agent, session_id)
    except Exception:
        log.exception("[agent-office] session title failed")
        return ""


def _session_title_inner(path, agent="claude", session_id=None):
    """读会话文件的第一条用户消息当标题（只读文件头部，截断取 32KB）。
    各家标题的来源不同：Kimi 从同会话的 state.json 取，没有再读第一条
    turn.prompt；Grok 从 summary.json 取；Codex 取 thread_name（没有取
    第一条 user_message）；DSH 取 session/title；Pi 取 session_info 的
    name / title_change；Copilot 取 user.message 的文本；Gemini 若是整份
    JSON 文档，从 messages 里取第一条 user；Claude 家族取第一条 user 消息；
    opencode/goose 会话在 SQLite 库里，按 session_id 查库里第一条用户消息；
    mcode 从 messages.jsonl 取第一条 role=user；cursor/droid 兼容多种
    JSONL 形态，取第一条用户消息。"""
    if agent in ("opencode", "goose") and session_id:
        try:
            t = _sqlite_session_title(agent, session_id, path)
            if t:
                return t[:80]
        except Exception:
            pass
        return ""
    if agent == "kimi":
        try:
            state_path = path.parent.parent.parent / "state.json"
            st = json.loads(state_path.read_text(encoding="utf-8"))
            title = (st.get("title") or st.get("customTitle") or "").strip()
            if title:
                return title[:80]
        except Exception:
            pass
    if agent == "grok":
        try:
            meta = json.loads((path.parent / "summary.json").read_text(encoding="utf-8"))
            title = (meta.get("generated_title") or meta.get("session_summary")
                     or meta.get("title") or "").strip()
            if title:
                return title[:80]
        except Exception:
            pass
    if agent == "dsh":
        # DSH 的会话文件是 zstd 压缩的，先整份解压再扫（标题在 session/title 里）。
        text = _read_dsh_text(path)
    else:
        try:
            with open(path, "rb") as f:
                raw = f.read(32768)
        except Exception:
            return ""
        text = raw.decode("utf-8", errors="replace")
    if agent == "gemini":
        # 整份 JSON 文档：{sessionId, messages: [...]}
        try:
            doc = json.loads(text)
            if isinstance(doc, dict) and isinstance(doc.get("messages"), list):
                for m in doc["messages"]:
                    if isinstance(m, dict) and m.get("type") == "user":
                        t = (m.get("content") if isinstance(m.get("content"), str)
                             else _text_of(m.get("content"))).strip().replace("\n", " ")
                        if t:
                            return t[:80]
        except Exception:
            pass
    first_user = ""
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if agent == "kimi":
            if d.get("type") == "turn.prompt":
                t = _text_of(d.get("input")).strip().replace("\n", " ")
                if t:
                    return t[:80]
            continue
        if agent == "codex":
            p = d.get("payload") or {}
            if d.get("type") == "event_msg" and p.get("type") == "thread_name_updated":
                t = str(p.get("thread_name") or "").strip()
                if t:
                    return t[:80]
            if d.get("type") == "event_msg" and p.get("type") == "user_message":
                t = str(p.get("message") or "").strip().replace("\n", " ")
                if t and not first_user:
                    first_user = t[:80]
            if d.get("type") == "event_msg" and p.get("type") == "item_completed":
                item = p.get("item") or {}
                if item.get("type") == "UserMessage" and not first_user:
                    t = _text_of(item.get("content")).strip().replace("\n", " ")
                    if t:
                        first_user = t[:80]
            continue
        if agent == "dsh":
            x = d.get("data") or {}
            if d.get("type") == "session/title":
                t = str(x.get("title") or "").strip()
                if t:
                    return t[:80]
            if d.get("type") == "user/message":
                src = x.get("source") or {}
                if src.get("kind") == "user" and not first_user:
                    t = _text_of(x.get("content")).strip().replace("\n", " ")
                    if t:
                        first_user = t[:80]
            continue
        if agent == "pi":
            if d.get("type") == "session_info" and d.get("name"):
                return str(d["name"]).strip()[:80]
            if d.get("type") == "title_change" and d.get("title"):
                return str(d["title"]).strip()[:80]
            m = d.get("message") or {}
            if d.get("type") == "message" and m.get("role") == "user" and not first_user:
                t = _text_of(m.get("content")).strip().replace("\n", " ")
                if t:
                    first_user = t[:80]
            continue
        if agent == "copilot":
            if d.get("type") == "user.message":
                data = d.get("data") or d
                t = _copilot_text(data.get("content") if data.get("content") is not None
                                  else data.get("transformedContent") if data.get("transformedContent") is not None
                                  else data.get("prompt")).strip().replace("\n", " ")
                if t:
                    return t[:80]
            continue
        if agent == "grok":
            e = (d.get("params") or {}).get("update") or {}
            if e.get("sessionUpdate") == "user_message_chunk" and not first_user:
                t = str((e.get("content") or {}).get("text") or "").strip().replace("\n", " ")
                if t:
                    first_user = t[:80]
            continue
        if agent == "mcode":
            # messages.jsonl：每行 {message_id, turn_id, message:{role,
            # content[], timestamp}}；用户原话优先取 genuineUserQueryText。
            m = d.get("message") or {}
            if isinstance(m, dict) and m.get("role") == "user" and not first_user:
                t = _mcode_user_text(m).strip().replace("\n", " ")
                if t:
                    first_user = t[:80]
            continue
        if agent == "cursor":
            # 每行只有 {role, message}；role 在顶层，user 文本包在信封里。
            if d.get("role") == "user" and not first_user:
                m = d.get("message") or {}
                content = m.get("content") if isinstance(m, dict) else None
                t = _cursor_user_text(content).strip().replace("\n", " ")
                if t:
                    first_user = t[:80]
            continue
        if agent == "droid":
            # 行类型 message，消息体在 message.role/content；注入文本与纯
            # 工具结果不算用户提问。
            if d.get("type") != "message":
                continue
            m = d.get("message") or {}
            if isinstance(m, dict) and m.get("role") == "user" \
                    and _droid_is_real_user(m) and not first_user:
                t = _text_of(m.get("content")).strip().replace("\n", " ")
                if t:
                    first_user = t[:80]
            continue
        if agent in ("codebuddy", "workbuddy"):
            # CodeBuddy 家族标题：ai-title 最干净（就是任务本身）；没有就取
            # 用户消息里的 <user_query>（真正的请求在最后，前面全是
            # system-reminder 上下文）；再没有就清掉 system-reminder 块取
            # 剩下的用户原文。ai-title 在文件里通常在用户消息之后，先记下
            # first_user 继续扫，扫到 ai-title 再直接返回。
            if d.get("type") == "ai-title":
                t = str(d.get("aiTitle") or "").strip()
                if t:
                    return t[:80]
            if d.get("type") == "message" and d.get("role") == "user" and not first_user:
                txt = _codebuddy_text(d.get("content")).strip()
                q = _codebuddy_user_query(txt)
                if q:
                    first_user = q[:80]
                else:
                    cleaned = _codebuddy_clean_user_text(txt)
                    if cleaned:
                        first_user = cleaned[:80]
            continue
        if d.get("type") != "user":
            continue
        m = d.get("message") or {}
        content = m.get("content") if isinstance(m, dict) else None
        if content is None:
            content = d.get("content")
        t = _text_of(content).strip().replace("\n", " ")
        if t and "functionResponse" not in t:
            return t[:80]
    return first_user


def _mcode_sid_from_dir(sess_dir):
    """MiniMax 会话目录的真实会话号。目录名是 <时间戳>-session_<id>，
    但那里的 id 是 base64url 编码，不是 CLI 用的真实 id；真实 id 以同
    目录 manifest.json 为准。读不到 manifest 时回落到目录名里的 id。"""
    try:
        m = json.loads((Path(sess_dir) / "manifest.json")
                       .read_text(encoding="utf-8"))
        if isinstance(m, dict):
            for k in ("sessionId", "session_id", "id"):
                v = m.get(k)
                if v:
                    return str(v)
    except Exception:
        pass
    name = Path(sess_dir).name
    if "-session_" in name:
        return name.split("-session_", 1)[1]
    return name


def _sqlite_db_paths(harness):
    """某 SQLite 型 harness 的库文件路径（opencode/goose）。
    只返回存在的文件；读库时一律只读打开，不写、不建 WAL。
    opencode 的库名默认 opencode.db，非标准渠道用 opencode-<channel>.db，
    都认（opencode.db 优先）。"""
    hdef = HARNESS_DEFS.get(harness) or {}
    out = []
    for root in hdef.get("roots", []):
        if harness == "opencode":
            cands = [root / "opencode.db"] + sorted(root.glob("opencode-*.db"))
        elif harness == "goose":
            cands = [root / "sessions.db"]
        else:
            continue
        for cand in cands:
            try:
                if cand.is_file() and cand not in out:
                    out.append(cand)
            except Exception:
                continue
    return out


def _iter_sqlite_sessions():
    """SQLite 型 harness（opencode/goose）：从库里枚举会话。
    返回 (harness, db_path, session_id, project, updated_ts)。
    文件型 harness 不走这里，见 _iter_harness_files。"""
    for harness in ("opencode", "goose"):
        hdef = HARNESS_DEFS.get(harness) or {}
        if not hdef.get("can_broadcast"):
            continue
        for db in _sqlite_db_paths(harness):
            try:
                if harness == "opencode":
                    rows = _opencode_list_sessions(db)
                else:
                    rows = _goose_list_sessions(db)
            except Exception:
                continue
            for sid, proj, updated in rows:
                yield harness, db, str(sid), proj or "", updated or 0


def _iter_harness_files():
    """各 harness 的会话文件：(harness, path, session_id, project)。
    claude：<root>/*/<id>.jsonl；codebuddy/workbuddy/qoder：布局同上，
    但文件是 CodeBuddy 自有格式（codebuddy reader），不是 Claude 格式；
    qwen：<root>/<项目>/chats/<id>.jsonl；gemini：<root>/<项目>/chats/
    session-<id>.jsonl（也可能是整份 JSON 文档 session-<id>.json）；
    kimi：<root>/<项目>/<会话>/agents/<agent>/wire.jsonl；
    codex：<root>/YYYY/MM/DD/rollout-…-<id>.jsonl（项目名由 reader 从
    session_meta 的 cwd 取，迭代时先留空）；
    dsh：<root>/<目录>/<会话>/session.v4.jsonl.zstd；
    pi：<root>/<目录>/<时间>_<id>.jsonl；
    copilot：<root>/<会话>/events.jsonl（项目名由 reader 从 session.start
    的 context 取，迭代时先留空）；
    grok：<root>/<项目>/<会话>/updates.jsonl；
    qodercn：<root>/<项目>/<id>.jsonl（与 qoder 同布局，根目录不同）；
    cursor：<root>/<项目>/agent-transcripts/<id>/<id>.jsonl；
    droid：<root>/<projectKey>/<id>.jsonl（旧版扁平 <root>/<id>.jsonl）；
    mcode：<root>/YYYY/MM/DD/<时间>-session_<id>/messages.jsonl
    （旧版 ledger.jsonl；目录名里的 id 是 base64url 编码，真实 id
    以同目录 manifest.json 为准，见 _mcode_sid_from_dir）；
    opencode/goose：会话在 SQLite 库里，不在文件上，不在这里枚举，
    见 _iter_sqlite_sessions。
    注意：CodeBuddy 若实际写进 ~/.claude/projects（与 Claude 共用目录），
    它的会话会在 claude 那边出现一次（布局一样，但文件是 CodeBuddy 格式，
    claude reader 读不懂、phase 为空，只 agent 标签是 claude）。"""
    for name, hdef in HARNESS_DEFS.items():
        reader = hdef["reader"]
        if reader is None:
            continue
        if reader in ("opencode", "goose"):
            # SQLite 型：会话在库里，不在文件上，见 _iter_sqlite_sessions。
            continue
        for root in hdef["roots"]:
            if not root.is_dir():
                continue
            try:
                if reader == "kimi":
                    for wire in root.glob("*/*/agents/*/wire.jsonl"):
                        sess_dir = wire.parent.parent.parent
                        proj_dir = wire.parent.parent.parent.parent
                        yield name, wire, sess_dir.name, proj_dir.name
                elif reader == "gemini":
                    for p in list(root.glob("*/chats/*.jsonl")) + \
                            list(root.glob("*/chats/*.json")):
                        yield name, p, p.stem, p.parent.parent.name
                elif reader == "codex":
                    for p in root.glob("*/*/*/*.jsonl"):
                        yield name, p, p.stem, ""
                elif reader == "dsh":
                    for p in root.rglob("session.v4.jsonl.zstd"):
                        yield name, p, p.parent.name, p.parent.parent.name
                elif reader == "pi":
                    for p in root.rglob("*.jsonl"):
                        yield name, p, p.stem, p.parent.name
                elif reader == "copilot":
                    for p in root.glob("*/events.jsonl"):
                        yield name, p, p.parent.name, ""
                elif reader == "grok":
                    for p in root.glob("*/*/updates.jsonl"):
                        yield name, p, p.parent.name, p.parent.parent.name
                elif reader == "cursor":
                    # resume 只认 transcript 与 store.db 两者俱全的会话；
                    # 本机若完全不用 store.db（旧版），不过滤。
                    chats_dir = root.parent / "chats"
                    store_db_in_use = False
                    if chats_dir.is_dir():
                        try:
                            store_db_in_use = bool(
                                next(chats_dir.glob("*/*/store.db"), None))
                        except Exception:
                            store_db_in_use = False
                    for p in root.glob("*/agent-transcripts/*/*.jsonl"):
                        sid = p.stem
                        if store_db_in_use:
                            try:
                                if not list(chats_dir.glob(f"*/{sid}/store.db")):
                                    continue
                            except Exception:
                                pass
                        yield name, p, sid, p.parent.parent.parent.name
                elif reader == "mcode":
                    # 只读 messages.jsonl；旧版只有 ledger.jsonl 的会话跳过
                    # （其事件须整段替换历史，桥不读）。
                    for p in root.glob("*/*/*/*/messages.jsonl"):
                        yield name, p, _mcode_sid_from_dir(p.parent), ""
                else:
                    for p in root.rglob("*.jsonl"):
                        yield name, p, p.stem, p.parent.name
            except Exception:
                continue


_sessions_cache = {"at": 0.0, "key": None, "data": []}


def list_all_sessions(hours=48, limit=20):
    """列出本机所有 harness 的会话（magpie-agent-office 的做法：读各 harness
    的会话文件，只列最近 hours 小时内有活动的，最多 limit 个，按最近活动排序）。
    每个：session_id / agent / project（目录名）/ title / phase / step / updated。
    10 分钟没动静还显示 thinking/tool 的会话，进程早不在了（测试跑崩、
    窗口中途关掉都会这样），不算“在跑”，改记 aborted，免得一直占着
    “进行中”。
    目标（is_target）整轮只算一次：先建好条目，再用 _resolve_target_from
    一次算清（0.2.29 是每条都回调 _resolve_target()，互相递归，一次
    /sessions 扫 4000 多次、栈深顶到 990）。"""
    # 5 秒缓存：同一参数短时间内直接复用，播报轮询与 /sessions 共用。
    import time as _time
    now = _time.time()
    key = (hours, limit)
    if (key == _sessions_cache.get("key")
            and now - _sessions_cache.get("at", 0) < 5.0):
        return list(_sessions_cache.get("data") or [])
    cutoff = now - hours * 3600
    STALE_SECONDS = 600  # 10 分钟没写入 = 不在跑了
    _, current = _current_voice()
    files = []
    seen = set()
    for name, path, sid, proj in _iter_harness_files():
        if sid in seen:
            continue
        seen.add(sid)
        try:
            mtime = path.stat().st_mtime
        except Exception:
            continue
        if mtime < cutoff:
            continue
        files.append((mtime, name, path, sid, proj))
    # SQLite 型 harness（opencode/goose）：会话在库里，单独枚举，
    # 各自带更新时间（不用库文件的 mtime，那是全库共用的）。
    for name, path, sid, proj, updated in _iter_sqlite_sessions():
        if sid in seen:
            continue
        seen.add(sid)
        if updated < cutoff:
            continue
        files.append((updated, name, path, sid, proj))
    files.sort(key=lambda x: x[0], reverse=True)
    out = []
    for mtime, name, path, sid, proj in files:
        state = read_session(name, sid, path)
        phase = state.get("phase", "")
        if phase in ("thinking", "tool") and (now - mtime) > STALE_SECONDS:
            phase = "aborted"
        # 项目名：reader 从会话文件里读到的 cwd 更准（codex/copilot/dsh 等
        # 的迭代路径里没有项目目录），有就用 reader 的，没有用目录名。
        proj = state.get("project") or proj
        # 0.2.77：updated 优先用 reader 给的 state_updated（最后一条决定
        # 状态的消息的时间），没有才用文件 mtime。文件 mtime 会被 cost-state
        # 等写入刷得很新，旧 error 会被误报成最近出问题。
        _upd = state.get("state_updated") or 0
        try:
            _upd = int(_upd)
        except Exception:
            _upd = 0
        out.append({"session_id": sid,
                    "agent": name,
                    "project": proj,
                    "title": _session_title(path, name, sid),
                    "phase": phase,
                    "step": state.get("step", ""),
                    "reply": (state.get("reply") or "")[:200],
                    "updated": _upd or int(mtime),
                    "is_current": sid == current,
                    "is_target": False,
                    # 能否设为语音目标：只有能接语音下达的 harness 才可以。
                    # 下达的 harness 都会把任务写回自己的会话（claude 已实测；
                    # codebuddy/qwen/kimi 2026-11-30 已从源码/官方文档核实回写
                    # 机制），只播报的 harness 接不到任务、也就没有回写，
                    # 设了目标只会误点、任务到时被回绝。插件据此决定是否显示 🎯。
                    "can_target": bool(HARNESS_DEFS.get(name, {})
                                       .get("can_dispatch", False)),
                    "muted": _is_muted(sid)})
        if len(out) >= limit:
            break
    target_sid = _resolve_target_from(out)
    for e in out:
        e["is_target"] = e["session_id"] == target_sid
    _sessions_cache["at"] = __import__("time").time()
    _sessions_cache["key"] = (hours, limit)
    _sessions_cache["data"] = list(out)
    return out


# ================= 播报：全部会话的进度，默认都报，静音除外 =================
# 后台每 2 秒扫一次 list_all_sessions()，记下每个会话的上次 phase；
# 会话进入 done / ask / error（且上次不是这个 phase）时，如果未静音，
# 往 _pending 排一条短播报，音箱轮询 /pending/one 逐条念出。
# 第一次扫只记基线、不播报（免得桥一重启就把所有已做完的会话报一遍）。
BROADCAST_PHASES = ("done", "ask", "error", "aborted")
_broadcast_lock = threading.Lock()
_broadcast_phase = {}  # session_id -> 上次 phase
_broadcast_started = False

# 刚由语音回覆念过的那一轮：session_id -> (phase, 时间)。
# 语音回覆本身已经把结果念出来了，播报再报一次“做完了”就是重复、
# 两条 TTS 顶同一件事。播报扫到它时跳过一次（60 秒内有效）。
_voice_spoken = {}
_voice_spoken_lock = threading.Lock()


def _note_voice_spoken(session_id, phase):
    """记下刚由语音回覆念过的一轮（供播报去重）。"""
    if not session_id or not phase:
        return
    now = time.time()
    with _voice_spoken_lock:
        _voice_spoken[session_id] = (phase, now)
        for sid in [k for k, (_, t) in _voice_spoken.items()
                    if now - t > 120]:
            _voice_spoken.pop(sid, None)


def _is_voice_echo(session_id, phase):
    """这条播报是不是刚由语音回覆念过的那一轮（是就跳过，不重复念）。"""
    with _voice_spoken_lock:
        rec = _voice_spoken.get(session_id)
    if not rec:
        return False
    old_phase, t = rec
    return old_phase == phase and (time.time() - t) < 60


def _truncate_word_boundary(text, limit, ellipsis="…"):
    """截断到 limit 字，不把 ASCII 单词/数字拦腰切断。
    中文按字断没问题；若截断点正好落在一段 ASCII 字母/数字中间，
    优先扩到词尾（多加不多于 4 字），否则退到词首。"""
    if len(text) <= limit:
        return text
    if limit <= 0:
        return ellipsis

    def _is_ascii_word(ch):
        return ch.isascii() and ch.isalnum()

    if limit < len(text) and _is_ascii_word(text[limit - 1]) \
            and _is_ascii_word(text[limit]):
        start = limit - 1
        while start > 0 and _is_ascii_word(text[start - 1]):
            start -= 1
        end = limit
        while end < len(text) and _is_ascii_word(text[end]):
            end += 1
        if end - limit <= 4:
            cut = end
        elif start > 0:
            cut = start
        else:
            cut = limit
    else:
        cut = limit
    return text[:cut].rstrip(" -") + ellipsis


def _is_urgent_broadcast(item):
    """这条已排队的播报是不是 ask/error（要用户动手的那种）。
    播报文本是 _broadcast_report 拼的：ask 一定含“等你回复”，
    error 一定以“出错了”结尾；done/aborted 不是。
    队列项是 dict（0.2.72 起，带 text/sid/phase）；旧格式纯文本也认。"""
    text = item.get("text", "") if isinstance(item, dict) else item
    if not isinstance(text, str):
        return False
    if "等你回复" in text:
        return True
    return text.endswith("出错了")


def _pending_put_capped(item, urgent):
    """往队列里放一条播报，满 10 条先丢最旧的。返回丢没丢旧的。
    检查上限和放入是原子的（同一把锁里做完）：以前是先 qsize 再
    put，两线程同时进能超上限；现在并发下也不会超 10 条。
    urgent（ask/error）插到已排队的 done/aborted 前面，ask/error
    之间保持先进先出；不 urgent 的排队尾。
    item 是 dict：{"text": 播报文本, "sid": 会话号, "phase": 状态}。"""
    dropped = False
    with _pending_lock:
        with _pending.mutex:
            q = _pending.queue
            while len(q) >= 10:
                q.popleft()
                dropped = True
            if not urgent:
                q.append(item)
            else:
                idx = len(q)
                for i, m in enumerate(q):
                    if not _is_urgent_broadcast(m):
                        idx = i
                        break
                q.insert(idx, item)
            _pending.not_empty.notify()
    return dropped


def _enqueue_broadcast(text, urgent, session_id=None, phase=None):
    """往 _pending 排一条播报（上限 10 条，满了丢最旧的——播报是
    进行时，旧的没念完就过时了，丢旧的比堵住新的对）。
    丢了旧的会记一行日志，调用方（广播轮询）不再自己先清队列。
    队列项带 sid/phase：取用时（/pending、/pending/one）查
    _is_voice_echo，agent 刚用语音念过的同一轮直接丢掉，不重复念。"""
    item = {"text": text, "sid": session_id or "", "phase": phase or ""}
    if _pending_put_capped(item, urgent):
        log.info("[agent-office] broadcast queue full, dropped oldest")


def _first_sentence(text, limit=30):
    """取一段文字的首句（播报/进度里只念一句）：先压空白、去 markdown
    残留，再按句末标点（。！？）或换行切第一句；没有句末标点就直接截断。
    截断不断 ASCII 词（沿用 _truncate_word_boundary）。"""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    t = re.sub(r"^#{1,6}\s*", "", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    if not t:
        return ""
    m = re.search(r"[。！？\n]", t)
    if m and m.start() > 0:
        t = t[:m.start() + 1]
    return _truncate_word_boundary(t, limit)


def _session_latest_user(path, agent="claude", session_id=None):
    """读会话文件里最新一轮的用户原话（只读文件尾部 256KB）。
    Claude 格式：最后一条 type=user、role=user、带文字内容的消息
    （纯工具结果、[Request interrupted]、isMeta 不算）；
    CodeBuddy 家族：最后一条 role=user 的 message（<user_query> 优先）；
    Kimi：最后一条 turn.prompt。其它格式（DSH 压缩、SQLite 库、Gemini
    整份文档）这里不认，回空串、调用方再用 agent 回复顶上。
    绝不抛异常：拿不到就回空串。"""
    if not path or agent in ("dsh", "opencode", "goose", "gemini"):
        return ""
    try:
        lines = _tail_lines(Path(path))
    except Exception:
        return ""
    for line in reversed(lines):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if agent == "kimi":
            if d.get("type") == "turn.prompt":
                t = _text_of(d.get("input")).strip()
                if t:
                    return re.sub(r"\s+", " ", t)[:80]
            continue
        if agent in ("codebuddy", "workbuddy"):
            if d.get("type") == "message" and d.get("role") == "user":
                txt = _codebuddy_text(d.get("content")).strip()
                q = _codebuddy_user_query(txt)
                t = q or _codebuddy_clean_user_text(txt)
                if t:
                    return re.sub(r"\s+", " ", t)[:80]
            continue
        # 其余 JSONL 家：Claude 格式（type=user + message.role=user）。
        if d.get("type") != "user":
            continue
        m = d.get("message") or {}
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        if d.get("isMeta"):
            continue
        content = m.get("content")
        if isinstance(content, list) and not any(
                isinstance(b, dict) and b.get("type") == "text"
                for b in content):
            continue  # 纯工具结果，不是用户说话
        t = _text_of(content).strip()
        if not t or t.startswith("[Request interrupted"):
            continue
        if "functionResponse" in t:
            continue
        return re.sub(r"\s+", " ", t)[:80]
    return ""


def _latest_task_text(session):
    """最新一轮的任务（一句短话，供播报与进度小结用）。
    0.2.69：不再取会话标题（第一句用户提示）——同一会话多轮时标题
    永远是第一轮的任务，播报会把旧任务念好几遍（0.2.68 重测第 4 节）。
    取法按 phase 分：
      ask → agent 正在问的问题（pending_ask，没有就用最新回复）；
      done/error/aborted → agent 最新回复的首句（结果本身）；
      正在跑（thinking/tool）→ 最新一轮的用户原话（还没回覆，
      只能说任务本身）。
    上面都没拿到时用最新用户原话兜底；再没有就回空串——宁可播报只说
    “做完了”不带任务，也不报一个旧的、错的任务。
    session 是 list_all_sessions 的条目（带 reply）；会话文件读不到
    时也只用条目里的 reply，不抛异常。"""
    phase = (session.get("phase") or "").strip()
    agent = (session.get("agent") or "claude").strip() or "claude"
    sid = session.get("session_id")
    reply = (session.get("reply") or "").strip()
    if phase == "ask":
        try:
            state = read_session(agent, sid) if sid else {}
        except Exception:
            state = {}
        q = ((state or {}).get("pending_ask") or "").strip()
        if q:
            return _first_sentence(q, 60)
        r = ((state or {}).get("reply") or "").strip() or reply
        if r:
            return _first_sentence(r, 60)
    elif phase in ("done", "error", "aborted"):
        if reply:
            return _first_sentence(reply, 30)
    # thinking/tool，或上面没拿到回复：最新用户原话。
    try:
        path = _find_session_file_for(agent, sid) if sid else None
        if path is not None:
            t = _session_latest_user(path, agent, sid)
            if t:
                return _first_sentence(t, 30)
    except Exception:
        pass
    if reply:
        return _first_sentence(reply, 30)
    return ""


def _broadcast_report(session):
    """一次状态变化对应的一条短播报（纯文字，音箱直接念）。
    带上 harness 名 + 项目名 + 最新一轮的任务，不再只报状态，
    一听就知道是哪个 harness、哪个窗口、刚干了什么活：
    WorkBuddy 的【项目】最新任务…做完了。harness 未知时回退到老格式。
    0.2.69：任务取最新一轮（_latest_task_text：ask 取正在问的问题，
    done 取 agent 最新回复的首句，正在跑取最新用户原话），不再取
    会话标题——标题是会话第一句，多轮会话播报会一直说第一轮的任务。"""
    # 项目名取目录名的最后一段（D--Downloads-LibreVox-Agent-Office
    # -> LibreVox-Agent-Office），比一串路径好认。
    proj = (session.get("project") or "").strip()
    if "--" in proj:
        proj = proj.rsplit("--", 1)[-1]
    proj = proj or "一个窗口"
    task = _latest_task_text(session)
    # harness 友好名（WorkBuddy、Claude Code……），未知/缺失时不加前缀。
    label = ""
    hdef = HARNESS_DEFS.get((session.get("agent") or "").strip())
    if hdef:
        label = (hdef.get("label") or "").strip()
    prefix = f"{label} 的" if label else ""
    phase = session.get("phase", "")
    if phase == "done":
        return f"{prefix}【{proj}】{task}做完了" if task else f"{prefix}【{proj}】做完了"
    if phase == "ask":
        head = f"{prefix}【{proj}】等你回复"
        return head + (f"：{task}" if task else "")
    if phase == "error":
        return f"{prefix}【{proj}】{task}出错了" if task else f"{prefix}【{proj}】出错了"
    if phase == "aborted":
        return f"{prefix}【{proj}】{task}中断了" if task else f"{prefix}【{proj}】中断了"
    return ""


# ================= 语音查多窗口进度（0.2.35） =================
# 以前查进度是把问题丢给单个目标 agent，它只知道自己那个窗口。
# 现在桥在 /voice 里先认一句是不是在问进度：是就直接用
# list_all_sessions 组一个多窗口小结当回覆（音箱念出来），
# 不是就照旧发给目标 agent 下达任务。
# 防误判是关键：拿不准默认走下达（漏判只是回到老样子；
# 误判会打断一个真任务，让它变成一句播报小结）。
_PROGRESS_QUERY_MAX_LEN = 24
_PROGRESS_QUERY_RES = tuple(re.compile(p) for p in (
    r"任务进度",                    # 查任务进度 / 任务进度怎么样
    r"进度(怎么样|如何|怎样|呢|啊|吗|还好)?$",
    r"查进度|看进度|问进度|报进度|汇报进度",
    r"任务(都|全|现在|目前)?(做完了|完成了|做完|完成)(了|吗|没)?",
    r"(有哪些|有什么|现在|目前|还有)(什么|哪些)?任务",
    r"任务(在跑|在做|进行中|状态|怎么样|如何|怎样)",
    r"(正在跑|在跑|进行中|在做)的任务",  # “查一下现在正在跑的任务”——“正在跑”在“任务”前面修饰，不是“任务在跑”
    r"(查|看|问|说|报|汇报|告诉我).{0,4}任务",
    r"(还有|有)(几|多|多少)(个)?任务",
    r"多少(个)?任务",
    r"^任务$|^进度$",
    r"[进進]度",                    # 兜底：ASR 听劈成“請論物進度”或繁体“進度”也算（真任务已被标记先排除）
    r"做完(了|吗|没)?$",           # 兜底：ASR 把“任务做完了吗”听劈只剩“做完”也算查进度
    r"^(查|问|看|说|报|汇报|告诉我)?做完",  # “做完了吗”“查做完了没”之类
))
# 真任务的标记（命中就走下达，优先于进度短语）：
# “怎么做/怎么导出”是问做法；“帮我做/写/改”是让 agent 干活；
# “进度表”是提到一张表（要对表干活）；“写一个/做一个”是造东西。
# 注意“帮我查/帮我看”不算标记——“帮我查一下任务进度”就是问进度。
_TASK_MARKER_RES = tuple(re.compile(p) for p in (
    r"怎么(做|写|实现|弄|用|导出|导入|改|查|安装|配置|设置|打开|下载|上传)",
    r"如何(做|写|实现|弄|用)",
    r"帮我(做|写|改|弄)",
    r"(写|做|建|创|新)(一个|一份|个)",
    r"教我|给我(讲|做|写|改)",
    r"进度表",
    r"新建|创建|删除",
    r"(实现|修改|改|修|加).{0,6}(功能|代码|文件|脚本|一下)",
    r"同步|整理一下|汇总一下|导出|更新一下",
    r"(写|保存|记录)到",
))


def _is_progress_query(text):
    """这句语音是不是在问多窗口任务进度（是就桥自己报小结）。
    规则：先排除真任务的标记，再看是否命中进度短语，且文本要短；
    拿不准默认 False（走下达）。"""
    t = (text or "").strip().strip("。？！、，,?!")
    if not t or len(t) > _PROGRESS_QUERY_MAX_LEN:
        return False
    for rx in _TASK_MARKER_RES:
        if rx.search(t):
            return False
    for rx in _PROGRESS_QUERY_RES:
        if rx.search(t):
            return True
    return False


def _has_task_marker(text):
    """文本是否命中明确的任务标记（命中就是真任务，不用再问 LLM）。"""
    t = (text or "").strip().strip("。？！、，,?!")
    if not t:
        return False
    return any(rx.search(t) for rx in _TASK_MARKER_RES)


# 自我纠正标志（0.2.70）：用户说到一半改口（“不对”“不是”“反正”）
# 时，句首的动词可能不是最终意图——B07/B12/B22 三句“顺序乱”就是
# 这么被任务标记短路误判成指令的（Windows 桥通路 200 句验证，
# 2026-12-01：独立脚本轮 100% → 接进桥后 98.5%，丢的 3 句全是它）。
# 带纠正标志的句不走任务标记短路，进意图块（规则 → 本地 Qwen3）
# 由模型定是反问还是指令。误伤代价不对称：误进意图块最多多一次
# 模型调用（约 0.5 秒），误短路则直接做错事。
_SELF_CORRECTION_RES = tuple(re.compile(p) for p in (
    r"不对",
    r"不是",
    r"反正",
))


def _has_self_correction(text):
    """文本是否带自我纠正标志（说到一半改口、含糊带过）。"""
    t = (text or "").strip()
    if not t:
        return False
    return any(rx.search(t) for rx in _SELF_CORRECTION_RES)


# --- BEGIN RULEFIRST (规则前置：含糊动作直接反问，0.2.70，2026-12-01) ---
# 背景：200 句测试证实 Qwen3-1.7B 在含糊句上不反问、直接猜成指令
# （缺信息 16 个错里 13 个判指令、0 个反问），反问兜底没起作用。
# 所以桥先用规则拦一类句：动作动词 + 没指明的东西 -> 直接反问，
# 不调模型。离线模拟（200 句）：首次 94.0%、有效 94.5%，清楚句误伤 0。
# 关键是分清两种带“那个”的句：
#   问进度/状态的（“那个任务做完了吗？”）是查询，放行；
#   让你做事、对象没指明的（“帮我弄一下那个”）才拦。
# 问句优先：只要句里有问句标志，就放行给模型，规则不拦。
# 注意“什么”在 A15“我也说不清是什么东西”里出现，但 A15 模型本来就判对，
# 规则漏它不亏；“怎么”在“怎么做”是任务标记，但规则只拦动作+没指明对象，
# “怎么做”没有没指明的对象，不会误拦。
_VAGUE_QUESTION_RES = tuple(re.compile(p) for p in (
    r"[吗呢？?]",
    r"多少|几个|几点|第几|哪些|哪个|哪|什么|怎么样|怎么|有没有|了没有",
    r"完了吗|好了吗|空了吗|响了没有|改好了没有|写完了吗|做完了吗|跑完了吗",
    r"出结果|有结果|到哪|进行到|还在不在|在不在|是不是|能不能|行不行|可不可以|是否",
))

# 没指明的东西（按长短排，长的先匹配）。
# “那个/这个”后面跟具体名词时不算没指明（“D 盘里的那个表格文件”是具体对象），
# 所以这组后面用否定前瞻挡掉具体名词；“那个文件”这种裸“那个+通用名词”由
# 句首型 P2b 另行处理（“那个文件，你帮我改一下”句首、无修饰语才是没指明）。
# 注意整组必须包在 (?:...) 里：直接拼进 P1a/P1b/P2 时，里面的 | 不能
# 漏到外层去（2026-12-01 调试教训：漏包导致“这个”单独出现就命中，
# 误伤 C18/C43 两句清楚指令）。
_VAGUE_OBJ = (
    r"(?:(?:刚才|上次|昨天|前天|刚刚).{0,4}那个"
    r"|(?:那个东西|这个东西|这东西|那东西|那个事|这个事|这事|那事|那份东西|这份东西"
    r"|那个谁|那个人|这个人|刚才那个|上次那个|昨天那个|前天那个|那个|这个|那份|这份)"
    r"(?!(?:表格|文件|照片|邮件|录音|文档|视频|提醒|任务|脚本|代码|文章|消息|闹钟"
    r"|文件夹|壁纸|计划|清单|会议|名字|电话|水电费|周报|模板|翻译|总结|搜索|备份|天气"
    r"|音乐|歌|菜|药|快递|孩子))"
    r"|[这那](?![\u4e00-\u9fa5a-zA-Z])"
    r"|它(?![\u4e00-\u9fa5a-zA-Z]))"
)

# 动作动词：只放缺信息句里实际出现的 + 近义词。不放 打开/新建/记/提醒/订/设/
# 写/做（清楚指令常用，误拦代价大）。
_VAGUE_VERB = r"(?:弄|搞|处理|收拾|整理|改|删|发|拿|放|联系|备份|搞定|弄好|看看|看一下|查一下|翻一下)"

_VAGUE_ACTION_RES = tuple(re.compile(p) for p in (
    # P1a：帮我型，动词在前、对象在后（“帮我弄一下那个”“帮我看一下刚才那个”）。
    r"(?:帮我|让我|你帮我).{0,10}?" + _VAGUE_VERB + r".{0,8}?" + _VAGUE_OBJ,
    # P1b：把型，对象在前、动词在后（“把那个搞好”“帮我把那份东西整理一下”）。
    r"把.{0,2}?" + _VAGUE_OBJ + r".{0,6}?" + _VAGUE_VERB,
    # P2：对象在前、帮我在后（“那个事……你帮我看看呗”“上次那个东西，你帮我看一下”）。
    _VAGUE_OBJ + r".{0,16}?(?:帮我|你帮我).{0,6}?" + _VAGUE_VERB,
    # P2b：句首就是没指明的东西，后面跟帮我+动词
    # （“那个文件，你帮我改一下”“上次那个，你帮我再弄好一点”“这事，你帮我处理一下”。
    # 句首无修饰语的“那个文件”才是没指明；“D 盘里的那个表格文件”不在句首，不拦）。
    r"^(?:那个文件|这个文件|那个|这个|那份|这份|这事|那个事|上次那个|刚才那个|昨天那个|那个人|那个谁)"
    r".{0,12}?(?:帮我|你帮我).{0,6}?" + _VAGUE_VERB,
    # P3：帮我+动词、后面根本没提对象（“让 Claude Code 再帮我弄一下”）。
    r"(?:帮我|你帮我|让我).{0,4}?(?:弄|搞|处理|收拾|整理|搞定|弄好)(?:一下)?[。？！，、…\s]*$",
    # P4：明说说不清（“帮我看看这个，我也说不清是什么东西”）。
    r"说不清|说不清楚|不知道是(?:什么|啥)",
))


def _is_vague_action(text):
    """这句是不是“动作动词 + 没指明的东西”（是就直接反问，不调模型）。
    先过问句关：有问句标志就放行；再看动作+没指明对象。
    拿不准默认 False（放行给模型/正则，宁可漏拦、不误拦）。"""
    t = (text or "").strip().strip("。？！、，,?!")
    if not t:
        return False
    for rx in _VAGUE_QUESTION_RES:
        if rx.search(t):
            return False
    return any(rx.search(t) for rx in _VAGUE_ACTION_RES)
# --- END RULEFIRST ---


# --- BEGIN IMPERATIVE (测试脚本按此标记从桥文件提取) ---
# 祈使看/查/数（“帮我看看”“帮我查一下”“让我看看”“你帮我数一下”）。
# 注意“检查一下”里的“查”不能算：(?<!检) 挡掉“检查一下”；
# “搜索一下”“找一下”“打开”“跑一下”不在表里（查天气/搜餐馆/跑代码是真任务）。
_IMP_LOOK_RES = tuple(re.compile(p) for p in (
    # 帮我/让我/你帮我 + 看/查/数（后缀 一下/一眼/查 可有可无）。
    r"(?:帮我|让我|你帮我)(?:看|(?<!检)查|数)(?:一下|一眼|查)?",
    # 问一下 X（“问一下 Qwen，它手头那个活干完了吗？”）。
    r"问一下",
    # 让/叫 + X + 查一下/看看/帮我看看（“让 Claude Code 查一下……”
    # “叫 code 查一下进度”“让 code 看看那个任务做完了没有”）。
    # X 最多 20 字，不跨逗号/句号，防跨句。
    r"(?:让|叫)[^，。！？]{0,20}?(?:(?<!检)查一下|看看|帮我看看)",
))

# 进度/状态/数量词：问自己活儿的完成、状态、数量。
# 只列这些，不列裸“有没有”（“有没有 bug”“有没有报错”是要动手查的真任务），
# 不列天气/餐馆/药店这类外部信息。
_PROGRESS_WORDS = (
    r"(?:做完了没有|做完了吗|完成了吗|完成了没有|完成情况"
    r"|改完了没有|改好了没有|写完了没有|写完了吗|存好了没有|建好了没有|建好了吗|跑完了吗|干完了吗"
    r"|怎么样了|什么状态|什么情况"
    r"|进行到|跑到哪一步|进行到哪一步|到哪"
    r"|还有什么没做完|还有什么没做|都干了什么|都完成了哪些|完成了哪些事"
    r"|进度"
    r"|响了没有|还在不在|在不在"
    r"|出结果|有结果"
    r"|改到第几版"
    r"|有几个|有多少|多少个|新建了几个|一共有多少个)"
)
_PROGRESS_RES = re.compile(_PROGRESS_WORDS)

# 数量问句（不用祈使前缀）：“现在有几个任务在跑？”“今天新建了几个文件？”
# 排除祈使新建（“新建一个文件夹”是要做事，不是问数；“新建了几个”带“了”才是问数）。
_QUANTITY_RES = re.compile(r"(?:有几个|有多少|多少个|新建了几个|一共有多少个)")
_QUANTITY_EXCLUDE_RES = re.compile(r"新建一个|建一个|做一个|写一个|创建一个")


def _is_imperative_progress_query(text):
    """这句是不是“祈使句式 + 进度类词”的查询（是就直接判查询，不调模型）。
    两条路：P-A 祈使看/查/数 + 进度词；P-B 数量问句。
    拿不准默认 False（放行给模型，宁可漏拦、不误拦）。"""
    t = (text or "").strip().strip("。？！、，,?!")
    if not t:
        return False
    # P-A：祈使看/查/数 + 进度词
    if any(rx.search(t) for rx in _IMP_LOOK_RES) and _PROGRESS_RES.search(t):
        return True
    # P-B：数量问句（排除祈使新建）
    if _QUANTITY_RES.search(t) and not _QUANTITY_EXCLUDE_RES.search(t):
        return True
    return False
# --- END IMPERATIVE ---


_LLM_INTENT_TIMEOUT = 10  # LLM 意图分类超时（秒）


def _classify_intent_llm(text):
    """轻量 LLM 意图分类（兜底）：正则认不出的含糊短句，问一句大模型。
    只让模型回一个词 progress（查多窗口任务进度）或 task（执行一个任务）。
    取不到、调用失败、超时都返回 None（调用方按正则结果走下达）。
    走 magpie 网关（Anthropic 兼容 /v1/messages），base URL / token /
    模型都沿用用户自己的 Claude Code 配置（claude_env），桥不存 key、
    不写死模型；max_tokens 只要 10，不需要深度思考。"""
    t = (text or "").strip()
    if not t:
        return None
    try:
        env = claude_env()
    except Exception:
        return None
    base = (env.get("ANTHROPIC_BASE_URL") or "").strip().rstrip("/")
    token = (env.get("ANTHROPIC_AUTH_TOKEN") or "").strip()
    if not base or not token:
        return None
    model = (env.get("ANTHROPIC_SMALL_FAST_MODEL")
             or env.get("ANTHROPIC_DEFAULT_HAIKU_MODEL")
             or env.get("ANTHROPIC_DEFAULT_SONNET_MODEL")
             or "claude-haiku-4-5")
    prompt = ("用户刚对音箱说了一句话，语音识别可能听劈了。只回一个词，"
              "不要解释：progress（他在问多窗口任务进度）或 task（他在让 "
              "agent 执行一个任务）。\n用户说：" + t)
    body = {"model": model, "max_tokens": 10,
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        base + "/v1/messages",
        data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"content-type": "application/json",
                 "x-api-key": token,
                 "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=_LLM_INTENT_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    try:
        reply = ""
        for part in (data.get("content") or []):
            if isinstance(part, dict) and part.get("type") == "text":
                reply += part.get("text") or ""
        first = (reply.strip().lower().split() or [""])[0]
    except Exception:
        return None
    if "progress" in first:
        return "progress"
    if "task" in first:
        return "task"
    return None


# ================= 通用云端意图（0.2.43，用户自填 key）=================
# magpie 网关只在用户自己电脑上有，发不出去；改成桥上 data/cloud_asr.json
# 里用户自己填一个 OpenAI 兼容接口的 key，客户自由选服务商，桥不绑定
# 任何模型。2026-12-03 起云端不再做语音识别（转写只走本地 qwen3，
# 固定链路；云端 ASR 备用已拿掉，见 _local_asr）：云端只做意图判断
# 和一词分类，不启动深度思考。没 key 时意图走本地 Qwen3 + 正则。
# 0.2.45：base_url 必填（和 key 同一家服务商的地址），不填就是没配云端，
# 绝不静默回落到 OpenAI 默认地址——拿 Gemini 的 key 去调 OpenAI 不可能
# 通过，默认地址只会误导用户。云端失败时记原因（401/404/超时），不再静默。
# 0.2.50：Whisper 已否决——Whisper 不是主流模型，没有服务商特别提供；
# 云端语音识别改走通用大模型的 chat completions 音频输入（input_audio），
# 只做逐字转写（temperature 0，不推理、不解释）。2026-11-30 真机验证：
# gpt-4o-mini 不接受音频输入（400），qwen3.8-omni-flash 可转写且准确。
CLOUD_ASR_FILE = DATA_DIR / "cloud_asr.json"
_CLOUD_ASR_DEFAULT_MODEL = "qwen3.8-omni-flash"
# 0.2.65：已知能听语音的模型名单（curated list）。
# 0.2.62/0.2.63 的做法是逐个发 0.1 秒静音去“试”模型能不能听，
# 结果在 a6api.vip 上翻车：唯一能听的 qwen3.8-omni-flash 试的时候
# 超时（10 秒没回），被判成不能听，181 个模型测出 0 个。静音试听
# 本来就不靠谱（静音可能被服务商拒收、慢回），还白白花 token。
# 所以改成只认名单：这些模型是确认过能用 OpenAI 兼容接口的
# /chat/completions + input_audio 接音频输入的。检测时只调服务商
# /models（免费列表调用，不花 token），把名单里有的挑出来，不再
# 发任何音频去试。名单里没有的模型用户照样能在 Web88 下拉里选
# ——真说话时桥直接拿它去转写，能不能听那时见分晓，检测不拦路。
# 注意：Whisper 不在这张表里，它走 /audio/transcriptions 接口，
# 不是 chat completions 的 input_audio。
_CLOUD_KNOWN_AUDIO_MODELS = (
    "qwen3.8-omni-flash",   # 缺省模型，a6api.vip 上真机验证过能转写
    "qwen2.5-omni-7b",
    "qwen2.5-omni-3b",
    "qwen-omni-turbo",
    "qwen2-audio-instruct",
    "gpt-4o",               # 注意：gpt-4o-mini 不接受音频输入，别加
    "gpt-4o-audio-preview",
    "gpt-4o-mini-audio-preview",
    "gemini-2.5-flash-native-audio-preview-12-2025",
    "glm-4-voice",
)


# ================= 本地 ASR（只走 qwen3，固定链路）=================
# 0.2.78 换代：模型 qwen3-0.6B Q4_K GGUF（631MB，Apache-2.0），
# CrispASR CLI 跑在纯 CPU 上。0.2.68–0.2.77 用的 X-ASR Q4_K
# （93MB）专名认不出（“Claude Code”→“靠在空”、“云端”→“名单”），
# 且不支持热词（--hotwords/--prompt/--context 三组对照与基线一字
# 不差，见 HOTWORDS-FINDINGS-2026-12-03.md）。qwen3 支持 --context
# 热词：短表 7 词（云端、克劳德、Claude Code、豆包、小智、Codex、
# GPT）真人录音 16/17，X-ASR 只有 11.5–13.5/17；热词表必须精选短表，
# 全表 65 词反而坏事（错成 CodeBuddy），见 QWEN3-TEST-2026-12-03.md。
# Python wheel（pip install crispasr）不能用：它的 CrispASR 类只认
# Whisper 模型，加载本 GGUF 直接报 bad magic；能用的路是 CLI 二进制：
#   crispasr --backend qwen3 -m <模型> -f <wav> -l zh --context "<热词>"
# 转写结果只打到 stdout（最后一行非空行就是文本），日志走 stderr。
# 短轮次 2.5–3 秒/轮（约 4 倍实时），60 秒超时内无压力。
# 长音频风险：一次说超 ~15–30 秒会 failed to allocate kv buffer、
# 出空结果（但退出码是 0），桥按“输出为空”判失败、明确报错，
# 这条不能丢。X-ASR 是已淘汰的方案，彻底不用、不留作兜底；
# 云端 ASR 备用也拿掉，云端模型只做意图判断、不做转写。
# 路径不写死：缺省是安装目录下的 models/qwen3-asr-0.6b-q4_k.gguf 与
# bin/crispasr（Windows 上 crispasr.exe）；data/local_asr.json 可覆盖
# {"model": ..., "binary": ..., "timeout": ...}，相对路径按安装目录
# 算；环境变量 AGENT_LOCAL_ASR_MODEL / AGENT_LOCAL_ASR_BIN 优先于
# 配置文件（排错时临时指一下，不用改文件）。后端固定 qwen3，
# 不读配置。模型名、key、端点一律不写死。
# 热词表：data/asr_hotwords.json（{"hotwords": [...]}），Web88 里
# “语音热词”一栏可改，音箱随 /voice 表单发来、桥存盘下次就用；
# 没配就用缺省短表 7 词；表单留空 = 不用热词。模型/程序缺失时只
# 记一行原因、明确报错，不崩、不换别的 ASR；打包时记得把模型与
# 二进制拷进 models/ 与 bin/。
LOCAL_ASR_FILE = DATA_DIR / "local_asr.json"
_LOCAL_ASR_TIMEOUT = 60  # 本地 ASR 单次调用超时（秒），超时算失败、明确报错
_LOCAL_ASR_MODEL_NAME = "qwen3-asr-0.6b-q4_k.gguf"
_LOCAL_ASR_BACKEND = "qwen3"  # 固定后端，只走 qwen3；X-ASR 已淘汰，不留作兜底
_LOCAL_ASR_BIN_NAME = "crispasr.exe" if os.name == "nt" else "crispasr"
_ASR_HOTWORDS_FILE = DATA_DIR / "asr_hotwords.json"
# 实测有效的缺省短表（2026-12-03，qwen3 + --context，16/17）：
# 全表 65 词反而坏事，别往缺省里加。用户在 Web88 里自己改。
_ASR_HOTWORDS_DEFAULT = ["云端", "克劳德", "Claude Code", "豆包",
                         "小智", "Codex", "GPT"]
_LAST_FORM_HOTWORDS = None  # 最近一次 /voice 表单发来的热词（内存）


def _resolve_local_asr_path(p, default):
    """本地 ASR 的模型/程序路径：空值用缺省；相对路径按安装目录（BASE）
    算；绝对路径原样用。只做路径拼接，不检查文件在不在（在不在由
    _local_asr 统一判、统一记原因）。"""
    p = (p or "").strip()
    if not p:
        return str(default)
    pp = Path(p)
    if pp.is_absolute():
        return str(pp)
    return str(BASE / pp)


def _load_local_asr():
    """读本地 ASR 配置：data/local_asr.json（没有文件就全用缺省，
    不报错）。返回 {"model": ..., "binary": ..., "timeout": ...,
    "backend": ...}，backend 恒为 qwen3（固定链路，不读配置）。
    timeout 写坏了（不是正数）回缺省 60 秒，不让桥起不来。
    绝不在日志里打任何 key（这里本来也没有 key）。"""
    cfg = {}
    try:
        raw = json.loads(LOCAL_ASR_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cfg = raw
    except Exception:
        cfg = {}
    model = os.environ.get("AGENT_LOCAL_ASR_MODEL", "").strip() \
        or (cfg.get("model") if isinstance(cfg.get("model"), str) else "") \
        or ""
    binary = os.environ.get("AGENT_LOCAL_ASR_BIN", "").strip() \
        or (cfg.get("binary") if isinstance(cfg.get("binary"), str) else "") \
        or ""
    # 后端固定 qwen3（X-ASR 已淘汰）：配置/环境变量里就算写了别的
    # 后端也一律按 qwen3 走，不静默换后端。
    backend = _LOCAL_ASR_BACKEND
    # 显式配了 model（环境变量/配置文件）就用配的。
    _default_model = _LOCAL_ASR_MODEL_NAME
    model = _resolve_local_asr_path(
        model, BASE / "models" / _default_model)
    binary = _resolve_local_asr_path(
        binary, BASE / "bin" / _LOCAL_ASR_BIN_NAME)
    try:
        timeout = int(cfg.get("timeout", _LOCAL_ASR_TIMEOUT))
    except Exception:
        timeout = _LOCAL_ASR_TIMEOUT
    if timeout <= 0:
        timeout = _LOCAL_ASR_TIMEOUT
    return {"model": model, "binary": binary, "timeout": timeout,
            "backend": backend}


def _parse_asr_hotwords(value):
    """解析热词文本：逗号分隔，也认中文逗号 、和换行。去前后空白、
    去空项、去重（保序）。返回 list[str]。空值/坏值返回 []。"""
    if not isinstance(value, str):
        return []
    parts = []
    for chunk in value.replace("，", ",").replace("、", ",") \
            .replace("\n", ",").split(","):
        w = chunk.strip()
        if w and w not in parts:
            parts.append(w)
    return parts


def _asr_hotwords(form=None):
    """取本轮要用的热词表（list[str]）。
    优先级：/voice 表单 asr_hotwords（Web88 里用户改的）>
    内存里的上一次表单值 > data/asr_hotwords.json >
    缺省短表 7 词。表单发来了就存盘（变了才写），下次转写就用新的，
    不用重启桥。表单留空 = 不用热词（空表也存盘，明确覆盖缺省）。
    表单没发这个字段（旧脚本）就按文件/缺省走。文件读坏了回缺省，
    不让桥起不来。"""
    global _LAST_FORM_HOTWORDS
    if form is not None and "asr_hotwords" in form:
        words = _parse_asr_hotwords(form.get("asr_hotwords") or "")
        _LAST_FORM_HOTWORDS = words
        try:
            old = None
            try:
                raw = json.loads(_ASR_HOTWORDS_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(raw.get("hotwords"), list):
                    old = [w for w in raw["hotwords"]
                           if isinstance(w, str) and w.strip()]
            except Exception:
                old = None
            if old != words:
                _ASR_HOTWORDS_FILE.write_text(
                    json.dumps({"hotwords": words}, ensure_ascii=False,
                               indent=2),
                    encoding="utf-8")
        except Exception:
            pass
        return list(words)
    if _LAST_FORM_HOTWORDS is not None:
        return list(_LAST_FORM_HOTWORDS)
    try:
        raw = json.loads(_ASR_HOTWORDS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("hotwords"), list):
            words = [w for w in raw["hotwords"]
                     if isinstance(w, str) and w.strip()]
            # 文件里明确存了空表 = 用户留空不用热词，别回缺省。
            return words
    except Exception:
        pass
    return list(_ASR_HOTWORDS_DEFAULT)


def _run_crispasr(binary, backend, model, wav_path, timeout, context=None):
    """调一次 CrispASR CLI。返回 (text_or_None, reason_or_None)。
    空结果也算失败：长音频 KV 分配失败时退出码是 0、但无文本输出，
    必须按空判失败、明确报错（见 QWEN3-TEST-2026-12-03.md §5）。
    context 只在 qwen3 后端加（--context 热词）。"""
    argv = [binary, "--backend", backend, "-m", model,
            "-f", str(wav_path), "-l", "zh"]
    if backend == "qwen3" and context:
        argv += ["--context", context]
    try:
        # 必须显式指定编码：Windows 上 Python 默认编码是 GBK，
        # CrispASR 输出 UTF-8 中文，text=True 不写 encoding 会用 GBK 解，
        # 遇到中文就报 UnicodeDecodeError、stdout 变 None，桥误判成
        # “空结果”（2026-12-01 0.2.68 真机踩坑）。errors="replace"
        # 兜底：万一有非法字节也只替换、不抛异常。
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", **_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return None, f"本地识别超时（超过{timeout}秒）"
    except Exception:
        return None, "本地识别程序起不来，请重启电脑上的 Agent Office 再试"
    if proc.returncode != 0:
        return None, "本地识别失败，请重启电脑上的 Agent Office 再试"
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines()
             if ln.strip()]
    text = lines[-1] if lines else ""
    if not text:
        return None, "本地识别没有听清"
    return text, None


def _local_asr(wav_path, cfg=None, hotwords=None):
    """本地 ASR：调 CrispASR CLI 转写一段 WAV。
    返回 (text_or_None, reason_or_None)：成功时 reason 是 None；
    失败时 text 是 None，reason 是一句大白话原因（调用方记日志、
    明确报错时用）。失败都算“本地不可用”，不抛异常：
    程序/模型缺失、超时、退出码非 0、空结果各是一句原因。
    缺省后端 qwen3（0.2.78）：热词经 --context 注入（hotwords 为空
    就不加）。固定链路、不加兜底：qwen3 失败直接回失败原因，
    调用方明确报错，不换别的 ASR；X-ASR 已淘汰，云端 ASR 备用
    也拿掉。
    wav_path 必须是 WAV 文件（裸 PCM 请先用 _pcm_to_wav_bytes 包好）。
    每次调用都是一个短命子进程（转完就退出、内存释放），不常驻。"""
    if cfg is None:
        cfg = _load_local_asr()
    binary = cfg.get("binary") or ""
    model = cfg.get("model") or ""
    # 后端固定 qwen3：配置里写了别的也一律按 qwen3 走。
    backend = _LOCAL_ASR_BACKEND
    try:
        timeout = int(cfg.get("timeout") or _LOCAL_ASR_TIMEOUT)
    except Exception:
        timeout = _LOCAL_ASR_TIMEOUT
    if timeout <= 0:
        timeout = _LOCAL_ASR_TIMEOUT
    if not binary or not Path(binary).is_file():
        # 缺省路径下没有，也看看 PATH 里有没有装好的 crispasr。
        found = shutil.which("crispasr") if binary else None
        if found:
            binary = found
        else:
            return None, "本地识别程序不见了，请在电脑上重装 Agent Office 再试"
    if not wav_path or not Path(wav_path).is_file():
        return None, "没收到声音"
    context = None
    if backend == "qwen3" and hotwords:
        context = ("Terms that may appear in the audio: "
                   + ", ".join(hotwords)
                   + ". Use these exact spellings.")
    if model and Path(model).is_file():
        text, reason = _run_crispasr(binary, backend, model, wav_path,
                                     timeout, context)
        if text:
            return text, None
    else:
        reason = "本地识别模型不见了，请在电脑上重装 Agent Office 再试"
    return None, reason


# ================= 本地意图模型 Qwen3-1.7B（0.2.70）=================
# 意图分类的本地模型：Qwen3-1.7B-Instruct Q4_K_M（1.03GB，Apache-2.0），
# llama-server 常驻跑在纯 CPU 上（-ngl 0）。意图走规则 → 本地 Qwen3 →
# 云端兜底。200 句验证（research/intent-model-qwen3-imperative-
# 2026-12-01.md）：规则 1+2 + Qwen3 16 例 few-shot，有效 100%、
# 首次 99.5%。模型只认“查询/指令/反问”三个词，其他输出算不可用。
# 思考模式必须关：user 末尾加 " /no_think"，否则 Qwen3 默认开思考、
# token 全花在思考上、输出空串（2026-12-01 实测教训）。
# 路径不写死：缺省是安装目录下的 models/Qwen3-1.7B-Q4_K_M.gguf 与
# bin/llama-server（Windows 上 llama-server.exe）；data/local_llm.json
# 可覆盖 {"model": ..., "binary": ..., "port": ..., "threads": ...}，
# 相对路径按安装目录算；环境变量 AGENT_LOCAL_LLM_MODEL /
# AGENT_LOCAL_LLM_BIN / AGENT_LOCAL_LLM_PORT 优先于配置文件。
# 模型/程序缺失时只记一行原因、不起 server、不影响桥启动；意图调用
# 失败时记原因、静默走云端兜底，不让语音断掉。
# 生命周期：桥启动时后台线程起 server（不堵 8090），健康检查用
# urllib 查 /health（不要用 PowerShell Invoke-WebRequest，经 SSH 会
# 一直报 DOWN，见 2026-12-01 踩坑）；桥退出时 atexit/信号处理停
# server。插件停桥是 Stop-Process -Force 只杀 8090 监听进程，桥来
# 不及跑清理——下次桥启动时先看端口：已在跑的健康 server 就复用
# （不起第二个），端口被占但不健康就按 pid 文件杀旧进程再起新的。
LOCAL_LLM_FILE = DATA_DIR / "local_llm.json"
_LOCAL_LLM_PORT = 8899  # 意图模型端口，别跟桥的 8090 冲突
_LOCAL_LLM_MODEL_NAME = "Qwen3-1.7B-Q4_K_M.gguf"
_LOCAL_LLM_BIN_NAME = "llama-server.exe" if os.name == "nt" else "llama-server"
_LOCAL_LLM_TIMEOUT = 10  # 单次意图调用超时（秒），超时算不可用、走云端
_LOCAL_LLM_START_TIMEOUT = 60  # 等 server 健康的最长秒数
_LOCAL_LLM_PID_FILE = DATA_DIR / "llm-server.pid"

# 16 例 few-shot 边界例子（与 test_qwen3_fewshot_boundary2.py 逐字相同，
# 200 句验证用的就是这份）。只一句任务说明 + 16 个例子，无规则、无定义。
_CLS_SYSTEM_FS_BOUNDARY2 = (
    "你是语音助手的意图分类器。把用户说的话分成三类，只输出一个词：查询、指令、反问。\n"
    "例子：\n"
    "“那个报告写完了吗？”→查询\n"
    "“帮我把那个处理一下”→反问\n"
    "“上次那个会，纪要发出来了吗？”→查询\n"
    "“帮我把那个收拾一下”→反问\n"
    "“我昨天交代的那个事，现在怎么样了？”→查询\n"
    "“这东西，你帮我收拾一下”→反问\n"
    "“那个文件夹里的东西都备份好了吗？”→查询\n"
    "“帮我把这个挪到那边”→反问\n"
    "“让 Kimi 查一下，那个备份跑完了没有？”→查询\n"
    "“让 Kimi 帮我弄一下那个”→反问\n"
    "“让 CodeBuddy 看看，它那个活干完了吗？”→查询\n"
    "“用 Codex 把那个搞好”→反问\n"
    "“帮我把这份文件打印两份”→指令\n"
    "“提醒我明天早上七点起床”→指令\n"
    "“嗯……那个……算了，等会儿再说”→反问\n"
    "“哎，我刚才想说什么来着……忘了”→反问\n"
    "只输出“查询”或“指令”或“反问”其中一个词，不要解释，不要加标点。"
)

_LLM_SERVER_PROC = None  # 本桥起的 llama-server 子进程（Popen 对象或 None）
_LLM_SERVER_LOCK = threading.Lock()


def _load_local_llm():
    """读本地意图模型配置：data/local_llm.json（没有文件就全用缺省，
    不报错）。返回 {"model","binary","port","threads","timeout"}。
    port/threads 写坏了回缺省，不让桥起不来。"""
    cfg = {}
    try:
        raw = json.loads(LOCAL_LLM_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cfg = raw
    except Exception:
        cfg = {}
    model = os.environ.get("AGENT_LOCAL_LLM_MODEL", "").strip() \
        or (cfg.get("model") if isinstance(cfg.get("model"), str) else "") \
        or ""
    binary = os.environ.get("AGENT_LOCAL_LLM_BIN", "").strip() \
        or (cfg.get("binary") if isinstance(cfg.get("binary"), str) else "") \
        or ""
    model = _resolve_local_asr_path(
        model, BASE / "models" / _LOCAL_LLM_MODEL_NAME)
    binary = _resolve_local_asr_path(
        binary, BASE / "bin" / _LOCAL_LLM_BIN_NAME)
    try:
        port = int(os.environ.get("AGENT_LOCAL_LLM_PORT", "").strip()
                   or cfg.get("port", _LOCAL_LLM_PORT))
    except Exception:
        port = _LOCAL_LLM_PORT
    if port <= 0 or port > 65535:
        port = _LOCAL_LLM_PORT
    try:
        threads = int(cfg.get("threads", 0) or 0)
    except Exception:
        threads = 0
    if threads <= 0:
        threads = os.cpu_count() or 4
    try:
        timeout = int(cfg.get("timeout", _LOCAL_LLM_TIMEOUT))
    except Exception:
        timeout = _LOCAL_LLM_TIMEOUT
    if timeout <= 0:
        timeout = _LOCAL_LLM_TIMEOUT
    return {"model": model, "binary": binary, "port": port,
            "threads": threads, "timeout": timeout}


def _llm_server_url(cfg=None):
    """意图 server 的 base URL（本机回环，不走局域网）。"""
    if cfg is None:
        cfg = _load_local_llm()
    try:
        port = int(cfg.get("port") or _LOCAL_LLM_PORT)
    except Exception:
        port = _LOCAL_LLM_PORT
    return f"http://127.0.0.1:{port}"


def _llm_server_health(cfg=None, timeout=2):
    """意图 server 活着没：GET /health，回 {"status":"ok"} 才算活。
    用 urllib（不要用 PowerShell Invoke-WebRequest，经 SSH 会误报
    DOWN）。任何异常都算不活，不抛异常。"""
    try:
        base = _llm_server_url(cfg)
    except Exception:
        return False
    try:
        req = urllib.request.Request(base + "/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            try:
                data = json.loads(
                    resp.read().decode("utf-8", errors="replace"))
            except Exception:
                return True  # 200 就算活，body 看不懂也不拦
            return (data.get("status") or "").strip().lower() == "ok"
    except Exception:
        return False


def _llm_server_pid_alive(pid):
    """pid 文件里的旧 server 进程还在不在（启动时清残留用）。"""
    try:
        pid = int(pid)
    except Exception:
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace",
                **_NO_WINDOW).stdout or ""
            return str(pid) in out
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _llm_server_kill_pid(pid):
    """按 pid 杀一个旧 server（启动时清残留用）。杀不掉也不报错。"""
    try:
        pid = int(pid)
    except Exception:
        return
    if pid <= 0:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           capture_output=True, timeout=10, **_NO_WINDOW)
        else:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                return
            time.sleep(1)
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
    except Exception:
        pass


def _llm_server_start(cfg=None, wait=True):
    """起 llama-server（常驻意图模型）。返回 True/False：
    - 模型/程序缺失：记一行原因、返回 False，不影响桥启动。
    - 端口上已有健康的 server：复用，不起第二个，返回 True。
    - 端口被占但不健康：按 pid 文件杀旧进程再起新的。
    wait=True 时等健康检查最多 _LOCAL_LLM_START_TIMEOUT 秒；等不到
    就杀掉刚起的进程、返回 False。wait=False 只拉起进程、不等。
    重复调用不会起第二个（proc 还活着或端口已健康时直接返回 True）。"""
    global _LLM_SERVER_PROC
    if cfg is None:
        cfg = _load_local_llm()
    model = cfg.get("model") or ""
    binary = cfg.get("binary") or ""
    try:
        port = int(cfg.get("port") or _LOCAL_LLM_PORT)
    except Exception:
        port = _LOCAL_LLM_PORT
    try:
        threads = int(cfg.get("threads") or (os.cpu_count() or 4))
    except Exception:
        threads = os.cpu_count() or 4
    if not binary or not Path(binary).is_file():
        found = shutil.which("llama-server") if binary else None
        if found:
            binary = found
        else:
            log.info("[agent-office] local llm: server binary missing, "
                     "intent falls back to cloud")
            return False
    if not model or not Path(model).is_file():
        log.info("[agent-office] local llm: model missing, "
                 "intent falls back to cloud")
        return False
    with _LLM_SERVER_LOCK:
        proc = _LLM_SERVER_PROC
        if proc is not None and proc.poll() is None:
            return True
        _LLM_SERVER_PROC = None
    if _llm_server_health(cfg):
        log.info("[agent-office] local llm: server already running, reuse")
        return True
    # 端口被占但不健康：按 pid 文件杀旧进程（上次桥被强杀留下的）。
    try:
        old_pid = _LOCAL_LLM_PID_FILE.read_text(
            encoding="utf-8").strip()
    except Exception:
        old_pid = ""
    if old_pid and _llm_server_pid_alive(old_pid):
        log.info(f"[agent-office] local llm: killing stale server "
                 f"pid={old_pid}")
        _llm_server_kill_pid(old_pid)
        time.sleep(1)
    try:
        _log_fh = open(DATA_DIR / "llm-server.log", "ab")
    except Exception:
        _log_fh = subprocess.DEVNULL
    cmd = [binary, "-m", model, "--port", str(port),
           "-t", str(threads), "-c", "2048", "--temp", "0", "-ngl", "0"]
    try:
        kwargs = {"stdin": subprocess.DEVNULL,
                  "stdout": _log_fh, "stderr": _log_fh}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        proc = subprocess.Popen(cmd, **kwargs)
    except Exception as e:
        log.info(f"[agent-office] local llm: server failed to start "
                 f"({e.__class__.__name__})")
        return False
    finally:
        try:
            if _log_fh is not subprocess.DEVNULL:
                _log_fh.close()
        except Exception:
            pass
    with _LLM_SERVER_LOCK:
        _LLM_SERVER_PROC = proc
    try:
        _LOCAL_LLM_PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    except Exception:
        pass
    if not wait:
        return True
    deadline = time.time() + _LOCAL_LLM_START_TIMEOUT
    while time.time() < deadline:
        if proc.poll() is not None:
            log.info("[agent-office] local llm: server exited during "
                     f"startup (code {proc.returncode})")
            with _LLM_SERVER_LOCK:
                _LLM_SERVER_PROC = None
            return False
        if _llm_server_health(cfg):
            log.info(f"[agent-office] local llm: server up on port "
                     f"{port} (pid {proc.pid})")
            return True
        time.sleep(1)
    log.info("[agent-office] local llm: server health timeout, stopping it")
    _llm_server_stop()
    return False


def _llm_server_start_async(cfg=None):
    """后台线程起 server（桥启动时调，不堵 8090）。"""
    def _run():
        try:
            _llm_server_start(cfg)
        except Exception:
            log.exception("[agent-office] local llm: async start failed")
    t = threading.Thread(target=_run, daemon=True,
                         name="llm-server-start")
    t.start()
    return t


def _llm_server_stop():
    """停 llama-server（桥退出时调）。先停本桥起的子进程，再清 pid
    文件；pid 文件里的旧进程还活着也一并停。杀不掉也不报错、不影响
    桥退出。"""
    global _LLM_SERVER_PROC
    with _LLM_SERVER_LOCK:
        proc = _LLM_SERVER_PROC
        _LLM_SERVER_PROC = None
    if proc is not None:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait()
                    except Exception:
                        pass
        except Exception:
            pass
    try:
        old_pid = _LOCAL_LLM_PID_FILE.read_text(
            encoding="utf-8").strip()
    except Exception:
        old_pid = ""
    if old_pid:
        try:
            _LOCAL_LLM_PID_FILE.unlink()
        except Exception:
            pass
        if _llm_server_pid_alive(old_pid):
            _llm_server_kill_pid(old_pid)
    log.info("[agent-office] local llm: server stopped")


def _local_qwen3_intent(text, cfg=None):
    """本地意图分类（Qwen3-1.7B，llama-server 常驻）。
    返回 (intent, fail_reason)：
    - intent：progress（模型回“查询”）/task（“指令”）/ask（“反问”）/None。
    - fail_reason：本地不可用（server 没起来、超时、回包解析失败）时
      是一句大白话原因；模型回了但不是三类之一时是 None（只是拿不准，
      不是失败）。调用方记原因、走云端兜底。绝不抛异常。
    思考模式必须关：user 末尾加 " /no_think"。"""
    t = (text or "").strip()
    if not t:
        return None, None
    if cfg is None:
        cfg = _load_local_llm()
    try:
        timeout = int(cfg.get("timeout") or _LOCAL_LLM_TIMEOUT)
    except Exception:
        timeout = _LOCAL_LLM_TIMEOUT
    if timeout <= 0:
        timeout = _LOCAL_LLM_TIMEOUT
    body = {"messages": [
                {"role": "system", "content": _CLS_SYSTEM_FS_BOUNDARY2},
                {"role": "user", "content": t + " /no_think"}],
            "temperature": 0, "max_tokens": 16, "stream": False}
    try:
        req = urllib.request.Request(
            _llm_server_url(cfg) + "/v1/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        _reason = "本地意图模型没启动，请重启电脑上的 Agent Office 再试"
        log.info(f"[agent-office] local intent unavailable: "
                 f"{_reason} ({e.__class__.__name__})")
        return None, _reason
    try:
        data = json.loads(raw)
        reply = (data["choices"][0]["message"]["content"] or "")
    except Exception:
        _reason = "本地意图模型回了看不懂的内容，请重启电脑上的 Agent Office 再试"
        log.info(f"[agent-office] local intent unavailable: {_reason}")
        return None, _reason
    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.S).strip()
    first = (reply.split() or [""])[0].strip("。？！、，,?!")
    if first == "查询":
        return "progress", None
    if first == "指令":
        return "task", None
    if first == "反问":
        return "ask", None
    log.info(f"[agent-office] local intent unavailable: "
             f"unknown reply {reply[:20]!r}")
    return None, None


_SAY_SYSTEM = ("你是一句语音助手回覆的撰写者。只输出一句话自然口语，"
               "不要解释，不要加前后缀。")


def _clean_say(text):
    """模型现场说的话只取第一句、去掉多余空白；拿不到有效句子回 None。"""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    t = (t or "").strip().split("\n")[0].strip()
    if not t:
        return None
    # 只取第一句：在最早出现的句末标点处截断（不按 。？！固定顺序）。
    _cut = len(t)
    for sep in ("。", "？", "！"):
        _i = t.find(sep)
        if 0 <= _i < _cut:
            _cut = _i + 1
    t = t[:_cut].strip()
    if not t or len(t) > 120:
        return None
    return t


def _local_llm_say(scene, cfg=None):
    """本地 Qwen3 现场说一句话：按场景生成一句自然口语（留空规则用）。
    失败（server 没起来、超时、空输出、啰嗦截不断）回 None，调用方走
    云端兜底。绝不抛异常。思考模式必须关：user 末尾加 " /no_think"。
    提示词与 _local_qwen3_intent 同一台 server、同一套超时。"""
    t = (scene or "").strip()
    if not t:
        return None
    if cfg is None:
        cfg = _load_local_llm()
    try:
        timeout = int(cfg.get("timeout") or _LOCAL_LLM_TIMEOUT)
    except Exception:
        timeout = _LOCAL_LLM_TIMEOUT
    if timeout <= 0:
        timeout = _LOCAL_LLM_TIMEOUT
    body = {"messages": [
                {"role": "system", "content": _SAY_SYSTEM},
                {"role": "user",
                 "content": f"用一句自然口语告诉用户：{t}。 /no_think"}],
            "temperature": 0.7, "max_tokens": 48, "stream": False}
    try:
        req = urllib.request.Request(
            _llm_server_url(cfg) + "/v1/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        log.info(f"[agent-office] local say unavailable: "
                 f"{e.__class__.__name__}")
        return None
    try:
        data = json.loads(raw)
        reply = (data["choices"][0]["message"]["content"] or "")
    except Exception:
        log.info("[agent-office] local say unavailable: 回包解析失败")
        return None
    said = _clean_say(reply)
    if said is None:
        log.info("[agent-office] local say unavailable: 空输出或太啰嗦")
    return said


# 最近一次 /voice 请求里 Web88 表单发来的云端配置（key+base_url），只记
# 内存，不落盘、不写日志。GET /cloud_models 用它拉取服务商的模型列表；
# 没有它时才回落到读 data/cloud_asr.json。桥重启后清空。
_LAST_FORM_CLOUD_CFG = None


def _cloud_fail_reason(exc, kind="asr"):
    """云端调用失败的原因（一句大白话，写日志和回给用户都用它）。
    只说哪一类问题、去哪检查，不带状态码、不带英文原文、不带引号、
    不换行（音箱脚本用 sed 取 error 字段，换行/引号会把它切坏）。
    401/403 是 key 不对、404 是地址或模型不对、400 是模型不接受这
    种请求、超时和连不上分开说。kind="intent" 是意图分类调用：400
    改说模型名不对（意图只发文字，不做语音识别）。绝不打响应体
    （可能含 key 回显），绝不打 api_key。"""
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (401, 403):
            return "云端 Key 不对，请检查 Web88 里填的云端 Key"
        if exc.code == 404:
            return "云端地址或模型不对，请检查 Web88 里填的云端地址和模型名"
        if exc.code == 400:
            if kind == "intent":
                return "云端模型不对，请检查 Web88 里填的模型名"
            return "云端识别用的模型不接受语音，请检查云端地址是不是填错了服务商，或留空云端 Key 只用本地识别"
        if exc.code == 429:
            return "服务商太忙，请稍后再试"
        if exc.code >= 500:
            return "服务商现在有问题，请稍后再试"
        return "服务商返回错误，请检查 Web88 里填的云端 Key 和云端地址"
    if isinstance(exc, urllib.error.URLError):
        _reason = exc.reason
        if isinstance(_reason, (TimeoutError, socket.timeout)):
            return "服务商超时，请稍后再试"
        if isinstance(_reason, str) and "timed out" in _reason.lower():
            return "服务商超时，请稍后再试"
        return "连不上服务商地址，请检查 Web88 里填的云端地址"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "服务商超时，请稍后再试"
    if isinstance(exc, (ConnectionError, OSError)):
        return "连不上服务商地址，请检查 Web88 里填的云端地址"
    if isinstance(exc, ValueError):
        # 比如 base_url 没写 http 开头，urllib 拼不出地址
        return "云端地址不对，请检查 Web88 里填的云端地址"
    return "服务商返回错误，请检查 Web88 里填的云端 Key 和云端地址"


def _load_cloud_asr():
    """读 data/cloud_asr.json（用户自填的通用云端 key；2026-12-03 起
    只做意图判断，不做转写）。
    字段：api_key（必填）、base_url（必填，和 key 同一家服务商的地址）、
    asr_model（缺省 qwen3.8-omni-flash）。意图模型优先读 intent_model，
    没有再退到 asr_model。文件不存在、JSON 坏了、api_key 为空、base_url 为空，
    都当未配置（返回 None），桥回落到本地。每次 /voice 请求重读一次，
    换 key 不用重启桥。绝不在日志里打 api_key，只记已配置/未配置
    这种状态。"""
    try:
        cfg = json.loads(CLOUD_ASR_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(cfg, dict):
        return None
    api_key = cfg.get("api_key")
    if api_key is not None and not isinstance(api_key, str):
        api_key = str(api_key)
    api_key = (api_key or "").strip()
    if not api_key:
        return None
    base_url = cfg.get("base_url")
    if base_url is not None and not isinstance(base_url, str):
        base_url = str(base_url)
    base_url = (base_url or "").strip().rstrip("/")
    if not base_url:
        return None
    # 0.2.77：云端识别模型固定 qwen3.8-omni-flash，文件里的 asr_model
    # 不再读（插件 UI 的识别模型下拉已去掉；一个值只留桥上缺省这一个来源）。
    asr_model = _CLOUD_ASR_DEFAULT_MODEL
    intent_model = cfg.get("intent_model")
    if intent_model is not None and not isinstance(intent_model, str):
        intent_model = str(intent_model)
    intent_model = (intent_model or "").strip() or asr_model
    # 意图模型优先读 intent_model，没有再退到 asr_model。
    return {"api_key": api_key, "base_url": base_url,
            "asr_model": asr_model, "intent_model": intent_model}


def _saved_asr_model():
    """读 data/cloud_asr.json 里的 asr_model（插件 UI 的模型检测功能保存的
    用户选择）。有就返回它，没有返回 None。只读 asr_model 字段，不要求
    文件里有 key（key 可以只在 Web88 表单里，每次随 /voice 请求发来）。"""
    try:
        cfg = json.loads(CLOUD_ASR_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(cfg, dict):
        return None
    m = cfg.get("asr_model")
    if m is not None and not isinstance(m, str):
        m = str(m)
    m = (m or "").strip()
    return m or None


def _saved_intent_model():
    """从 data/cloud_asr.json 读 intent_model（用户在 Web88 选的大模型），
    有就返回，没有返回 None（调用方再退到 asr_model）。"""
    try:
        cfg = json.loads(CLOUD_ASR_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(cfg, dict):
        return None
    m = cfg.get("intent_model")
    if m is not None and not isinstance(m, str):
        m = str(m)
    m = (m or "").strip()
    return m or None


def _pcm_to_wav_bytes(pcm_bytes):
    """把裸 S16_LE 16kHz 单声道 PCM 包成 WAV（云端大模型音频输入要带格式的文件）。
    只用标准库 wave，写一个最小 WAV 头。"""
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm_bytes)
    return buf.getvalue()


def _api_url(base, path):
    """拼 OpenAI 兼容接口 URL：base_url 可能已带 /v1（如
    https://api.openai.com/v1），也可能没带（如 https://host），
    两种都要拼对，不出现 /v1/v1。"""
    b = (base or "").rstrip("/")
    if b.endswith("/v1"):
        return b + path
    return b + "/v1" + path


def _cloud_intent(text, cfg=None):
    """通用云端意图分类：问小模型一句，只回一个词 progress 或 task。
    只做一词分类，不启动深度思考。
    返回 (intent, config_err)：intent 是 "progress"/"task"/None；
    config_err 只在云端调用失败且是配置类原因（401/403/404/400，
    Key/地址/模型不对）时才是一句大白话原因，其他失败（超时、
    服务商 500、回包解析失败、模型回的不是 progress/task）时是
    None——调用方只念配置类原因，其余走本地兜底或反问。
    cfg 不传时自己读一次配置；绝不记 api_key 到日志。"""
    t = (text or "").strip()
    if not t:
        return None, None
    if cfg is None:
        cfg = _load_cloud_asr()
    if cfg is None:
        return None, None
    prompt = ("用户刚对音箱说了一句话，语音识别可能听劈了。只回一个词，"
              "不要解释：progress（他在问多窗口任务进度）或 task（他在让 "
              "agent 执行一个任务）。\n用户说：" + t)
    body = {"model": cfg["intent_model"], "max_tokens": 10, "temperature": 0,
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        _api_url(cfg["base_url"], "/chat/completions"),
        data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"content-type": "application/json",
                 "Authorization": "Bearer " + cfg["api_key"]})
    try:
        with urllib.request.urlopen(req, timeout=_LLM_INTENT_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        _reason = _cloud_fail_reason(e, kind="intent")
        log.info(f"[agent-office] cloud intent failed: {_reason}")
        if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 400):
            return None, _reason
        return None, None
    try:
        data = json.loads(raw)
        reply = (data["choices"][0]["message"]["content"] or "")
        first = (reply.strip().lower().split() or [""])[0]
    except Exception:
        log.info("[agent-office] cloud intent failed: 回包解析失败")
        return None, None
    if "progress" in first:
        return "progress", None
    if "task" in first:
        return "task", None
    return None, None


def _cloud_say(scene, cfg=None):
    """云端现场说一句话：留空规则的第二档（本地 Qwen3 不可用时）。
    用 _cloud_intent 同一台服务商、同一个意图模型，只说一句自然口语。
    失败/超时/取不到回 None，调用方回缺省句。绝不记 api_key 到日志。"""
    t = (scene or "").strip()
    if not t:
        return None
    if cfg is None:
        cfg = _load_cloud_asr()
    if cfg is None:
        return None
    body = {"model": cfg["intent_model"], "max_tokens": 60,
            "temperature": 0.7,
            "messages": [{"role": "system", "content": _SAY_SYSTEM},
                         {"role": "user",
                          "content": f"用一句自然口语告诉用户：{t}。"}]}
    req = urllib.request.Request(
        _api_url(cfg["base_url"], "/chat/completions"),
        data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"content-type": "application/json",
                 "Authorization": "Bearer " + cfg["api_key"]})
    try:
        with urllib.request.urlopen(req, timeout=_LLM_INTENT_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        log.info(f"[agent-office] cloud say failed: "
                 f"{_cloud_fail_reason(e)}")
        return None
    try:
        data = json.loads(raw)
        reply = (data["choices"][0]["message"]["content"] or "")
    except Exception:
        log.info("[agent-office] cloud say failed: 回包解析失败")
        return None
    said = _clean_say(reply)
    if said is None:
        log.info("[agent-office] cloud say failed: 空输出或太啰嗦")
    return said


# ================= Personal agent 决策（0.2.75，0.2.76 加追问/确认/跟进） =================
# 小黑的人设与每轮决策：带记忆 + 人设，问大模型一句——这句话是派给
# harness 干活（dispatch）、问所有任务进度（progress）、直接回一句话
# 就行（reply），还是听不清要反问（ask）。只输出一个 JSON 对象。
# 云端优先（_cloud_agent_decide，走用户在 Web88 里选的意图模型，
# 模型不写死）；云端不可用/解析失败时走本地 Qwen3 同一套 JSON 决策
# （_local_agent_decide，无 key 兜底）；都失败才走旧的一词意图链
# （_cloud_intent → _local_qwen3_intent → _classify_intent_llm），
# 行为与 0.2.74 完全一致。决策失败绝不报错、绝不断语音。
_PA_SYSTEM = (
    "你是小黑，主人的私人语音助理。说话简洁直接，像个靠谱的助手："
    "不说书呆子话，不背书，不啰嗦，不解释，不加前后缀。"
    "你记得最近的对话和任务，能接上文。\n"
    "下面是最近几轮对话，和主人刚说的一句话。判断这句话该做什么，"
    "只输出一个 JSON 对象，不要解释：\n"
    "{\"action\": \"dispatch\", \"confirm\": \"\"}：主人让 agent 干一件具体的事"
    "（写代码、查资料、改文件、办事），要派给 harness。如果主人刚回答了你"
    "上一轮的追问，confirm 填一句简短的确认（比如“明白了，我去做”）；"
    "否则 confirm 留空。\n"
    "{\"action\": \"progress\", \"reply\": \"\"}：主人在问所有任务的进度、"
    "状态、做完没有。\n"
    "{\"action\": \"reply\", \"reply\": \"一句话\"}：闲聊、打招呼、确认、感谢，"
    "或者问一句你能直接回的话，不用派给 harness。reply 填一句自然口语，"
    "不超过 60 字，简洁直接。主人说没了、不用了、没事了，就是对话结束，"
    "直接回一句简短的话（如“好的”），不要再问。\n"
    "{\"action\": \"ask\", \"reply\": \"一句话问题\"}：信息不全、没法派发，"
    "先问一个最关键的问题。reply 填一句自然口语的问题（不超过 60 字）："
    "只问缺的那一点，结合主人已经说过的话，不要重复问已经问过的问题。"
    "最多连问 2 次；问过 2 次还不明确，就不要再问了。"
)


def _parse_agent_decision(raw):
    """解析大模型的 JSON 决策。返回 (action, reply, confirm)：
    action 是 dispatch/progress/reply/ask 之一；reply 是 reply/ask 时
    的一句话（直接回话 / 追问的问题，_clean_say 过，只取第一句）；
    confirm 只在 dispatch 时有（追问后才明确的简短确认，_clean_say
    过），其余为空串。解析不出、动作不在四个里、reply/ask 该有却没
    有，都回 (None, None, None)，调用方走旧的一词意图链。绝不抛异常。"""
    if not raw:
        return None, None, None
    try:
        s = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S).strip()
        i = s.find("{")
        j = s.rfind("}")
        if i < 0 or j < 0 or j <= i:
            return None, None, None
        data = json.loads(s[i:j + 1])
    except Exception:
        return None, None, None
    if not isinstance(data, dict):
        return None, None, None
    action = (data.get("action") or "").strip().lower()
    if action not in ("dispatch", "progress", "reply", "ask"):
        return None, None, None
    if action in ("reply", "ask"):
        rep = data.get("reply")
        if rep is not None and not isinstance(rep, str):
            rep = str(rep)
        said = _clean_say(rep or "")
        if not said:
            return None, None, None
        return action, said, ""
    if action == "dispatch":
        conf = data.get("confirm")
        # confirm 不是字符串（如数字）就是模型写坏了，直接丢掉、不硬转：
        # 转成 "123" 再念出来比不确认更糟。
        if not isinstance(conf, str):
            conf = ""
        said = _clean_say(conf or "") or ""
        return "dispatch", "", said
    return action, "", ""


def _agent_decide_user_text(text):
    """决策调用的 user 消息：最近对话 + 主人刚说的话。没有记忆时只剩后一句。"""
    history = _memory_history_text()
    if history:
        return "[最近对话]\n" + history + "\n主人刚说：" + (text or "").strip()
    return "主人刚说：" + (text or "").strip()


def _cloud_agent_decide(text, cfg=None):
    """云端 personal agent 决策：带记忆 + 人设，问意图模型一句。
    返回 (action, reply, confirm)；失败、超时、回包解析失败、决策解析
    不出，都回 (None, None, None)，调用方走旧链。绝不记 api_key 到日志。"""
    t = (text or "").strip()
    if not t:
        return None, None, None
    if cfg is None:
        cfg = _load_cloud_asr()
    if cfg is None:
        return None, None, None
    body = {"model": cfg["intent_model"], "max_tokens": 120, "temperature": 0,
            "messages": [{"role": "system", "content": _PA_SYSTEM},
                         {"role": "user",
                          "content": _agent_decide_user_text(t)}]}
    req = urllib.request.Request(
        _api_url(cfg["base_url"], "/chat/completions"),
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"content-type": "application/json",
                 "Authorization": "Bearer " + cfg["api_key"]})
    try:
        with urllib.request.urlopen(req, timeout=_LLM_INTENT_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        log.info(f"[agent-office] cloud agent decide failed: "
                 f"{_cloud_fail_reason(e, kind='intent')}")
        return None, None, None
    try:
        data = json.loads(raw)
        reply = (data["choices"][0]["message"]["content"] or "")
    except Exception:
        log.info("[agent-office] cloud agent decide failed: 回包解析失败")
        return None, None, None
    action, said, confirm = _parse_agent_decision(reply)
    if action is None:
        log.info("[agent-office] cloud agent decide failed: "
                 f"看不懂的决策 {reply[:60]!r}")
    return action, said, confirm


def _local_agent_decide(text, cfg=None):
    """本地 Qwen3 personal agent 决策（无 key 兜底）：同一套 JSON 决策
    + 人设 + 记忆。返回 (action, reply, confirm)；失败回
    (None, None, None)，调用方走旧的一词意图。思考模式必须关：
    user 末尾加 " /no_think"。"""
    t = (text or "").strip()
    if not t:
        return None, None, None
    if cfg is None:
        cfg = _load_local_llm()
    try:
        timeout = int(cfg.get("timeout") or _LOCAL_LLM_TIMEOUT)
    except Exception:
        timeout = _LOCAL_LLM_TIMEOUT
    if timeout <= 0:
        timeout = _LOCAL_LLM_TIMEOUT
    body = {"messages": [
                {"role": "system", "content": _PA_SYSTEM},
                {"role": "user",
                 "content": _agent_decide_user_text(t) + " /no_think"}],
            "temperature": 0, "max_tokens": 120, "stream": False}
    try:
        req = urllib.request.Request(
            _llm_server_url(cfg) + "/v1/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        log.info("[agent-office] local agent decide unavailable: "
                 f"{e.__class__.__name__}")
        return None, None, None
    try:
        data = json.loads(raw)
        reply = (data["choices"][0]["message"]["content"] or "")
    except Exception:
        log.info("[agent-office] local agent decide unavailable: 回包解析失败")
        return None, None, None
    action, said, confirm = _parse_agent_decision(reply)
    if action is None:
        log.info("[agent-office] local agent decide unavailable: "
                 f"看不懂的决策 {reply[:60]!r}")
    return action, said, confirm


def _consecutive_asks():
    """最近连续几轮是 ask（追问次数），用于“最多连问 2 次”的上限。
    派发/直接回话/进度都会打断连续计数。绝不抛异常。"""
    try:
        with _MEMORY_LOCK:
            rounds = list(_memory.get("rounds") or [])
    except Exception:
        rounds = []
    n = 0
    for r in reversed(rounds):
        if (r.get("action") or "") == "ask":
            n += 1
        else:
            break
    return n


def _last_memory_action():
    """最近一轮记忆里的动作（dispatch/reply/progress/ask/error），
    用于判断“这轮是不是在回答上一轮的追问”。没有记忆回空串。"""
    try:
        with _MEMORY_LOCK:
            rounds = _memory.get("rounds") or []
        if rounds:
            return (rounds[-1].get("action") or "").strip()
    except Exception:
        pass
    return ""


def _followup_line(cloud_cfg=None):
    """汇报完留会话的跟进问句：先让模型现说一句自然的（本地 Qwen3 →
    云端），都说不出来就用缺省“还有什么要做的吗？”。绝不抛异常、
    绝不断语音。只在派发成功后调一次。"""
    scene = "汇报完一件任务，问主人还有什么要做的"
    said = None
    try:
        said = _local_llm_say(scene)
    except Exception:
        said = None
    if not said and cloud_cfg is not None:
        try:
            said = _cloud_say(scene, cloud_cfg)
        except Exception:
            said = None
    return said or "还有什么要做的吗？"


_PROGRESS_RECENT_SECONDS = 3600  # 刚做完/出问题了只算 60 分钟内的
_PROGRESS_MAX_TOTAL = 5
_PROGRESS_MAX_PER_GROUP = 3


def _progress_summary(sessions=None, no_tasks_text=None):
    """多窗口任务进度小结（语音查进度时念的），按组分开：
    正在跑 → 等你回复 → 刚做完（60 分钟内）→ 出问题了（60 分钟内）。
    每组先报个数，再逐条“{harness} 的【{项目}】{任务}”；
    最多 5 条、每组最多 3 条，超了补一句“还有 X 个”。
    一个都没有时回“现在没有正在跑的任务。”
    0.2.69：{任务}是最新一轮（_latest_task_text），不是会话标题。"""
    import time as _time
    if sessions is None:
        try:
            sessions = list_all_sessions()
        except Exception as e:
            # 会话列表读失败不是“没有任务”，是查不到：直接回失败，
            # 别把空列表当成“没有正在跑的任务”念给用户（假成功）。
            log.info("[agent-office] progress summary failed: "
                     f"list_all_sessions {e.__class__.__name__}")
            return "查不到任务进度，请确认电脑上的 Agent Office 还在运行，稍后再问一次。"
    now = _time.time()
    groups = {"running": [], "ask": [], "done": [], "error": []}
    for s in sessions or []:
        phase = (s.get("phase") or "").strip()
        if phase in ("thinking", "tool"):
            groups["running"].append(s)
        elif phase == "ask":
            groups["ask"].append(s)
        elif phase == "done":
            if now - int(s.get("updated") or 0) <= _PROGRESS_RECENT_SECONDS:
                groups["done"].append(s)
        elif phase in ("error", "aborted"):
            if now - int(s.get("updated") or 0) <= _PROGRESS_RECENT_SECONDS:
                groups["error"].append(s)
    total = sum(len(v) for v in groups.values())
    # 进度查询记会话数（0.2.68）：列了几个会话、各状态各几个都记一行，
    # 以后核对“没有正在跑的任务”是不是真查出来的，就看这一行。
    # 注意：done/error 只算 60 分钟内的；总数是列出来的会话数（不只
    # 是这四组——太旧的会话不在四组里，但也算在“列了几个”里）。
    # list_all_sessions 本身不记这一行：播报后台每 2 秒调它一次，记了
    # 就是每 5 秒一行日志，太吵；进度查询只走 _progress_summary。
    log.info(f"[agent-office] progress summary: 列出 "
             f"{len(sessions or [])} 个会话，正在跑 "
             f"{len(groups['running'])} 个，等回复 "
             f"{len(groups['ask'])} 个，刚做完 "
             f"{len(groups['done'])} 个，出问题 "
             f"{len(groups['error'])} 个")
    if total == 0:
        _nt = no_tasks_text
        if callable(_nt):
            try:
                _nt = _nt()
            except Exception:
                _nt = None
        _nt = (_nt or "现在没有正在跑的任务。").strip()
        return _nt or "现在没有正在跑的任务。"

    def _item(s):
        proj = (s.get("project") or "").strip()
        if "--" in proj:
            proj = proj.rsplit("--", 1)[-1]
        proj = proj or "一个窗口"
        # 0.2.69：任务取最新一轮（_latest_task_text），不再取会话标题
        # （标题是第一句，多轮会话里进度小结会一直说第一轮的任务）。
        task = _latest_task_text(s)
        label = ""
        hdef = HARNESS_DEFS.get((s.get("agent") or "").strip())
        if hdef:
            label = (hdef.get("label") or "").strip()
        prefix = f"{label} 的" if label else ""
        return f"{prefix}【{proj}】{task}" if task else f"{prefix}【{proj}】"

    labels = {"running": "正在跑的有", "ask": "等你回复的有",
              "done": "刚做完的有", "error": "出问题了的有"}
    parts = []
    shown = 0
    for key in ("running", "ask", "done", "error"):
        items = groups[key]
        if not items:
            continue
        take = items[:max(0, min(_PROGRESS_MAX_PER_GROUP,
                                 _PROGRESS_MAX_TOTAL - shown))]
        if not take:
            break
        parts.append(f"{labels[key]}{len(items)}个："
                     + "；".join(_item(s) for s in take) + "。")
        shown += len(take)
        if shown >= _PROGRESS_MAX_TOTAL:
            break
    rest = total - shown
    if rest > 0:
        parts.append(f"还有{rest}个。")
    return "".join(parts)


def _broadcast_tick():
    """扫一轮会话，状态变化进 done/ask/error 且未静音的，排一条播报。
    返回本轮排了几条（测试用）。"""
    try:
        sessions = list_all_sessions()
    except Exception:
        return 0
    enqueued = 0
    global _broadcast_started
    with _broadcast_lock:
        first = not _broadcast_started
        _broadcast_started = True
        seen = set()
        for s in sessions:
            sid = s.get("session_id")
            if not sid:
                continue
            seen.add(sid)
            prev = _broadcast_phase.get(sid)
            cur = s.get("phase", "")
            _broadcast_phase[sid] = cur
            # 首次整轮 + 新出现/重现的会话只记基线、不播报：
            # 只有“亲眼见过它在别的 phase”才算一次真正的变化，避免重复报。
            # 中断只对正在跑的活有效：已经做完/出错的会话后来变 aborted
            # （关窗口后文件里多了中断标记），不补“中断了”，那是噪音。
            if cur == "aborted" and prev not in ("thinking", "tool", "ask"):
                _broadcast_phase[sid] = cur
                continue
            if _is_voice_echo(sid, cur):
                continue
            if first or prev is None or prev == cur or cur not in BROADCAST_PHASES:
                continue
            if _is_muted(sid):
                continue
            text = _broadcast_report(s)
            if text:
                # 队列上限 10 条由 _enqueue_broadcast 内部保证（满了丢最旧的），
                # 这里不再自己清队列。_save_pending 写不上时只记一行警告：
                # 这条还在内存里，音箱下次轮询（5 秒内）照常能取到，
                # 只有桥在取之前重启才会丢——窗口很小，记日志不断播报。
                # ask/error 要用户动手，插到已排队的 done/aborted 前面先念；
                # done/aborted 照旧排队尾。放 + 写盘同一把锁里做完，
                # 免得和并发入队的写盘交错、磁盘落后内存。
                with _pending_lock:
                    _enqueue_broadcast(text, cur in ("ask", "error"), sid, cur)
                    _save_pending()
                log.info(f"[agent-office] broadcast: {text!r}")
                enqueued += 1
        # 不再出现的会话，忘掉它的 phase（下次出现当新会话记基线）
        for sid in list(_broadcast_phase):
            if sid not in seen:
                _broadcast_phase.pop(sid, None)
    return enqueued


def _broadcast_loop():
    while True:
        try:
            _broadcast_tick()
        except Exception:
            log.exception("[agent-office] broadcast tick failed")
        time.sleep(5.0)


def start_broadcast_thread():
    t = threading.Thread(target=_broadcast_loop, daemon=True,
                         name="broadcast-poller")
    t.start()
    return t


# ================= 回复整理（念出来用的文字） =================
def speak_text(text):
    """把 agent 的回答整理成适合念的短文字：去 markdown、压空白、截断。"""
    t = text or ""
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"__([^_]+)__", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"^\s*[-*]\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > SPEAK_MAX_CHARS:
        cut = t[:SPEAK_MAX_CHARS]
        # 尽量在句号处截断
        for sep in ("。", "！", "？", ".", "!", "?"):
            i = cut.rfind(sep)
            if i > SPEAK_MAX_CHARS // 2:
                cut = cut[:i + 1]
                break
        t = cut + "……内容较长，已省略。"
    return t


def _prefix_harness_name(reply, harness):
    """语音回覆前面带上 harness 友好名（0.2.69）：用户一听就知道是哪个
    agent、哪个窗口干的活，没指定目标时尤其重要。
    格式“Claude Code：已创建……”；回复本身已带 harness 名时不再重复加；
    harness 不认识时原样返回，不编一个名字。"""
    hdef = HARNESS_DEFS.get((harness or "").strip())
    if not hdef:
        return reply or ""
    label = (hdef.get("label") or "").strip()
    t = (reply or "").strip()
    if not label or not t:
        return reply or ""
    if t.startswith(label):
        return t
    return f"{label}：{t}"


# ================= Harness 适配器：Claude / CodeBuddy / Qwen / Kimi =================
def _settings_env(subdir):
    """读某 harness 自己的 settings.json 的 env，原样透传给它的子进程。
    与 claude_env 同理：各 harness 的中转/模型配置写在它自己的 settings 里
    （ANTHROPIC_BASE_URL、token、模型名等）。桥只读出来传给子进程，
    不存 key、不改配置。读不到就只用当前进程环境，不报错。
    进程里已有的同名变量优先（显式设置更优先）。"""
    env = dict(os.environ)
    try:
        cfg = json.loads((Path.home() / subdir / "settings.json")
                         .read_text(encoding="utf-8"))
        extra = cfg.get("env") or {}
        for k, v in extra.items():
            if k not in env:
                if isinstance(v, bool):
                    env[k] = "true" if v else "false"
                else:
                    env[k] = str(v)
    except Exception:
        pass
    return env


def claude_env():
    """Claude Code 子进程的环境变量：沿用 Claude Code 自己的配置，不另要 key。
    Claude Code 的中转（proxy）配置写在 ~/.claude/settings.json 的 env 里
    （ANTHROPIC_BASE_URL、ANTHROPIC_AUTH_TOKEN、模型名等）。桥用 SSH 或双击
    启动时，进程环境里没有这些变量，claude 就会去连默认的 Anthropic API，
    那里没有 group/never-stuck 这种中转路由组名，就会报“模型不存在”。
    这里把 settings.json 的 env 读出来传给 claude 子进程。读不到就只用
    当前进程环境，不报错。进程里已有的同名变量优先（显式设置更优先）。"""
    return _settings_env(".claude")


def codebuddy_env():
    """CodeBuddy 子进程的环境变量：读它自己的 ~/.codebuddy/settings.json。"""
    return _settings_env(".codebuddy")


def kimi_env():
    """Kimi 子进程的环境变量：读它自己的 ~/.kimi-code/settings.json（有才读）。"""
    return _settings_env(".kimi-code")


# ---- 模型：桥不指定、不写死、不去查 —— 由用户自己的 Claude Code 决定 ----
# claude -p 不传 --model 时：新会话用 settings.json 的默认模型；
# --resume 续会话时用那个会话原来的模型。
# 用户在界面里换模型、以后换 harness、换模型名，桥都不用改，也不会断链。
# 如果 settings.json 的默认模型本身已失效（比如旧路由组名被中转删了），
# 报错会原样返回，提示用户在自己 Claude Code 设置里改默认模型——
# 那是用户自己的配置，桥不替他选、不替他改。
# CLAUDE_MODEL 环境变量保留作“用户想强制指定时”才用的显式覆盖，
# 不设置就完全不传 --model。


def _quote_cmd_arg(arg):
    """给 cmd/.bat 用的引号：含空格/特殊字符才加双引号，内层双引号翻倍。"""
    if not arg or any(c in arg for c in ' \t"<>|&^'):
        return '"' + arg.replace('"', '""') + '"'
    return arg


def _kill_process_tree(proc, tag="claude"):
    """杀掉 proc 连同它拉起的整棵进程树，返回 True=确认死了。
    Windows：taskkill /T /F 连子树一起杀（0.2.55 的做法）；POSIX：
    整组杀（_run_cli 用 start_new_session 起新进程组，组里全是这轮
    的子孙）。杀完等 10 秒、再确认一次；没死就再补一次，还活着就
    如实记一行错误——以前是没确认就记“已杀整棵进程树”，孤儿还活着、
    越积越多还占着电脑，用户只能在任务管理器里一个个找。"""
    if proc is None:
        return True
    try:
        if os.name == "nt":
            try:
                subprocess.run(["taskkill", "/T", "/F", "/PID",
                                str(proc.pid)],
                               capture_output=True, timeout=15,
                               **_NO_WINDOW)
            except Exception:
                pass
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        if proc.poll() is None:
            # 还活着：再补一次，然后认账（不谎报已杀掉）。
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID",
                                    str(proc.pid)],
                                   capture_output=True, timeout=15,
                                   **_NO_WINDOW)
                else:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        dead = proc.poll() is not None
        if not dead:
            log.error("[agent-office] %s 没杀掉残留进程（pid=%s），"
                      "请在电脑上手动结束它", tag, proc.pid)
        return dead
    except Exception:
        return proc.poll() is not None


def _run_cli(argv, env, tag="claude"):
    """跑一次 harness 的一次性 CLI，返回 (returncode, stdout_text, stderr_text)。
    Windows 上这类 CLI 是 Node 打包的 exe：Python 的 subprocess 直接接管道
    读不到它的 stdout（stdout 永远是空的）；而把整条命令当字符串传给
    cmd /c 时，cmd 的引号处理又会把命令拆坏（报“文件名语法不正确”）。
    最稳的办法是把命令写进一个临时 .bat（CRLF + chcp 65001，中文才不会乱），
    再跑这个 .bat、输出重定向到文件、读文件。非 Windows 照常走管道。
    tag 区分不同 harness 的临时文件（run-<tag>.bat），免得串了。
    超时（CLAUDE_TIMEOUT）一定抛 TimeoutExpired，调用方回“超时请再试一次”；
    超时时整棵进程树都要杀掉（_kill_process_tree），一个孤儿都不能留，
    否则下次语音越来越慢、电脑越来越卡。"""
    if os.name == "nt":
        out_path = DATA_DIR / f"{tag}-out.json"
        err_path = DATA_DIR / f"{tag}-err.txt"
        bat_path = DATA_DIR / f"run-{tag}.bat"
        cmdline = " ".join(_quote_cmd_arg(a) for a in argv)
        cmdline += ' > "' + str(out_path) + '" 2> "' + str(err_path) + '"'
        bat_text = "@echo off\r\nchcp 65001 >nul\r\n" + cmdline + "\r\n"
        try:
            bat_path.write_bytes(bat_text.encode("utf-8"))
        except Exception:
            pass
        try:
            # CREATE_NO_WINDOW：.bat 经 cmd 跑，不加会在桌面弹出一个黑终端窗口。
            # 不用 subprocess.run：它超时只杀直接子进程（cmd/.bat），不杀
            # .bat 拉起的 claude.exe/node.exe 孙进程——每次超时留一个孤儿，
            # 越积越多（11 个 claude.exe 就是这么来的）。改用 Popen +
            # communicate，超时后 taskkill /T 连整棵树一起杀。
            # 编码显式指定 UTF-8（同 _local_asr 的教训）：.bat 把命令输出
            # 重定向到文件、管道本应是空的，但万一有字节进来，Windows
            # 默认 GBK 解码会抛 UnicodeDecodeError。
            proc = subprocess.Popen(
                [str(bat_path)], stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, env=env,
                encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                proc.communicate(timeout=CLAUDE_TIMEOUT)
            except subprocess.TimeoutExpired:
                killed = _kill_process_tree(proc, tag)
                log.warning("[agent-office] %s 超时（%s 秒），进程树%s（pid=%s）",
                            tag, CLAUDE_TIMEOUT,
                            "已杀掉" if killed else "没杀掉", proc.pid)
                raise
            rc = proc.returncode
        finally:
            try:
                bat_path.unlink(missing_ok=True)
            except Exception:
                pass
        try:
            stdout_text = out_path.read_text(encoding="utf-8",
                                             errors="replace")
        except Exception:
            stdout_text = ""
        try:
            stderr_text = err_path.read_text(encoding="utf-8",
                                             errors="replace")
        except Exception:
            stderr_text = ""
        for p in (out_path, err_path):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
        return rc, stdout_text, stderr_text
    # POSIX：Popen + 新进程组；超时杀整组。原来是 subprocess.run，
    # 它的 timeout 只杀直接子进程，CLI 拉起的孙进程会变孤儿一直跑、
    # 一直占电脑（实测：sleep 60 的孙进程超时后还活着）。
    # 编码显式指定 UTF-8（同 _local_asr 的教训）：agent 输出里万一有
    # 非 UTF-8 字节，communicate() 用默认编码解会抛 UnicodeDecodeError，
    # 整个派发就崩了；errors="replace" 只替换、不抛异常。
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env,
                            encoding="utf-8", errors="replace",
                            start_new_session=True)
    try:
        out, err = proc.communicate(timeout=CLAUDE_TIMEOUT)
    except subprocess.TimeoutExpired:
        killed = _kill_process_tree(proc, tag)
        log.warning("[agent-office] %s 超时（%s 秒），进程树%s（pid=%s）",
                    tag, CLAUDE_TIMEOUT,
                    "已杀掉" if killed else "没杀掉", proc.pid)
        raise
    return proc.returncode, (out or ""), (err or "")


def _parse_stream_json(stdout_text):
    """解析 stream-json 输出（CodeBuddy/Kimi 一次性 CLI）：
    逐行找 type=result 的帧，取 result/session_id；第一帧常带 session_id；
    整段只有一个 JSON 对象时也认。返回 (result, session_id, is_error, err)。"""
    result, sid, is_error, err = "", None, False, ""
    lines = (stdout_text or "").splitlines()
    for ln in lines:
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            d = json.loads(ln)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if d.get("session_id") and not sid:
            sid = str(d["session_id"])
        if d.get("type") == "result":
            r = d.get("result")
            result = r if isinstance(r, str) else (
                json.dumps(r, ensure_ascii=False) if r is not None else "")
            is_error = bool(d.get("is_error"))
            if is_error:
                err = result
            if d.get("session_id"):
                sid = str(d["session_id"])
    if not result and not sid and (stdout_text or "").strip().startswith("{"):
        # 整段只有一个 JSON 对象
        try:
            d = json.loads(stdout_text)
            if isinstance(d, dict):
                r = d.get("result") or ""
                result = r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
                sid = d.get("session_id")
                is_error = bool(d.get("is_error"))
        except Exception:
            pass
    return result, sid, is_error, err


# ---- 0.2.59 通用派发（表驱动）：14 家新 harness ----
# 派发形态的权威来源是 2026-11-30 的三份复核报告
# （research/reverify-part-A/B/C/D-2026-11-30.md），不是调研初稿。
# 关键分歧点：-p 是布尔 flag 还是带值选项，决定 prompt 在 argv 里的位置：
#   布尔（prompt 是位置参数，放最后）：pi、qoder、qodercn、cursor；
#   带值（prompt 必须紧跟在 -p 后面）：gemini、copilot、grok、agy；
#   位置参数（子命令后）：codex（exec）、dsh（headless）、opencode（run）、
#     droid（exec）、mcode（exec）；带值 -t：goose（run -t）。
# 绝不能把 14 家写成同一种 "-p <prompt>" 模板：对布尔型会把 prompt 当成
# -p 的值吃掉，对带值型把 flag 插在 -p 与 prompt 之间会把 flag 吃成 prompt。
_GENERIC_HARNESSES = ("codex", "gemini", "copilot", "grok", "pi", "dsh",
                      "qoder", "qodercn", "opencode", "cursor", "goose",
                      "droid", "mcode", "agy")


def _resolve_bin_multi(env_name, *names):
    """多候选二进制定位：环境变量优先，否则按顺序取 PATH 里第一个。
    用于 qoder（qoder -> qodercli）与 cursor（agent -> cursor-agent）。"""
    if os.environ.get(env_name):
        return os.environ[env_name]
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return names[0]


def _resolve_cursor_bin():
    """Cursor 二进制：2026-01-08 起主名是 agent，cursor-agent 是向后兼容
    别名。裸 agent 可能撞 Grok Build 的 TUI（~/.grok/bin/agent），所以对
    agent 做 --version 校验，输出里含 cursor 才认，否则回落 cursor-agent。"""
    if os.environ.get("CURSOR_BIN"):
        return os.environ["CURSOR_BIN"]
    agent = shutil.which("agent")
    if agent:
        try:
            r = subprocess.run([agent, "--version"], capture_output=True,
                               text=True, timeout=10,
                               encoding="utf-8", errors="replace",
                               **_NO_WINDOW)
            out = (r.stdout or "") + (r.stderr or "")
            if "cursor" in out.lower():
                return agent
        except Exception:
            pass
    ca = shutil.which("cursor-agent")
    if ca:
        return ca
    return agent or "cursor-agent"


def _resolve_generic_bin(harness, hdef):
    """通用派发的二进制定位：qoder 与 cursor 有多候选/校验，其余走
    HARNESS_DEFS 里已算好的 bin。"""
    if harness == "qoder":
        return _resolve_bin_multi("QODER_BIN", "qoder", "qodercli")
    if harness == "cursor":
        return _resolve_cursor_bin()
    return hdef.get("bin") or hdef.get("bin_env") or harness


_dsh_json_cache = {"checked": False, "supports": False}


def _dsh_supports_json():
    """DSH 版本 gating：--json 只在部分版本可用（已发布 0.1.5-rc.2 的
    launcher 报 unknown option '--json'，须 >= 0.1.6-alpha.2；且 --json /
    --session-id 是隐藏 flag，--help 不显示）。查一次实装
    dsh headless --help，缓存结果；查不到默认不用 --json，走纯文本解析。"""
    if _dsh_json_cache.get("checked"):
        return _dsh_json_cache.get("supports", False)
    _dsh_json_cache["checked"] = True
    bin_path = HARNESS_DEFS.get("dsh", {}).get("bin") or "dsh"
    for argv in ([bin_path, "headless", "--help"], [bin_path, "--help"]):
        try:
            rc, out, err = _run_cli(argv, dict(os.environ), tag="dsh-help")
            if rc == 0 and "--json" in ((out or "") + (err or "")):
                _dsh_json_cache["supports"] = True
                return True
        except Exception:
            continue
    return False


def _voice_cwd(harness, sid):
    """语音派发用的工作目录：目标会话文件里记的绝对 cwd（reader 从会话
    文件读出，见 read_session 的 "cwd"）。没有就返回 None，调用方按家
    决定回落：agy/cursor 用桥进程 cwd，droid 省略 --cwd。"""
    if not sid:
        return None
    try:
        st = read_session(harness, sid)
        cwd = (st or {}).get("cwd") or ""
        if cwd and os.path.isabs(cwd):
            return cwd
    except Exception:
        pass
    return None


def _generic_argv(harness, bin_path, text, sid, cwd):
    """按家拼 argv（见文件头注释的 -p 分歧点）。返回 (argv, env)。
    env 为 None 时用当前进程环境；goose 要显式加 GOOSE_MODE=auto。"""
    env = None
    if harness == "codex":
        argv = [bin_path, "exec"]
        if sid:
            argv += ["resume", sid]
        argv += ["--json", "--sandbox", "workspace-write",
                 "--skip-git-repo-check", text]
    elif harness == "gemini":
        # -p 是带值选项：prompt 必须紧跟在 -p 后面，--resume 放 -p 之前。
        argv = [bin_path]
        if sid:
            argv += ["--resume", sid]
        argv += ["-p", text, "--output-format", "stream-json",
                 "--approval-mode", "yolo"]
    elif harness == "copilot":
        # -p 是带值选项；--resume 建议用等号形式（空格形式在个别版本无效）。
        argv = [bin_path, "-p", text, "--output-format", "json",
                "--allow-all-tools"]
        if sid:
            argv += ["--resume=" + sid]
    elif harness == "grok":
        # -p（--single）是带值选项；续会话只用 -r，-s 只建新会话不可续。
        argv = [bin_path]
        if sid:
            argv += ["-r", sid]
        argv += ["-p", text, "--output-format", "streaming-json",
                 "--no-auto-update", "--always-approve"]
    elif harness == "pi":
        # -p 是布尔 flag，prompt 是位置参数放最后；禁用 --resume（交互选择器）。
        argv = [bin_path, "-p", "--mode", "json"]
        if sid:
            argv += ["--session-id", sid]
        argv.append(text)
    elif harness == "dsh":
        # task 是位置参数，flags 必须放 task 之前（launcher 在第一个未知
        # token 后把其余全交给 app，写在 task 后面的 --json 会被当成任务文本）。
        argv = [bin_path, "headless"]
        if _dsh_supports_json():
            argv.append("--json")
        if sid:
            argv += ["--session-id", sid]
        argv.append(text)
    elif harness == "qoder":
        # -p 是布尔 flag，prompt 是位置参数放最后；续会话用 -r（官方示例）。
        # 无头默认需确认的操作自动拒绝，加 --permission-mode accept_edits。
        argv = [bin_path, "-p", "-o", "stream-json",
                "--permission-mode", "accept_edits"]
        if sid:
            argv += ["-r", sid]
        argv.append(text)
    elif harness == "qodercn":
        # 与 qoder 同形；-o json 取单对象 .result + .session_id（第三方实测，
        # CN 版须真机核对）。绝不传 --no-session-persistence（断写回）。
        argv = [bin_path, "-p", "-o", "json",
                "--permission-mode", "accept_edits"]
        if sid:
            argv += ["-r", sid]
        argv.append(text)
    elif harness == "opencode":
        # run 子命令，prompt 是位置参数；无该 flag 时 run 默认自动拒绝全部
        # 权限请求，须加 --dangerously-skip-permissions。
        argv = [bin_path, "run", text, "--format", "json",
                "--dangerously-skip-permissions"]
        if sid:
            argv += ["-s", sid]
    elif harness == "cursor":
        # -p 是布尔 flag，prompt 是位置参数放最后；--trust 与 --workspace
        # 是无头必需（续会话必须用创建时同一个 --workspace）。
        argv = [bin_path, "-p", "--output-format", "stream-json",
                "--force", "--trust", "--workspace", cwd or os.getcwd()]
        if sid:
            argv += ["--resume", sid]
        argv.append(text)
    elif harness == "goose":
        # 没有 -p；-t（--text）是带值选项；--session-id 必须配 --resume。
        argv = [bin_path, "run"]
        if sid:
            argv += ["-r", "--session-id", sid]
        argv += ["-t", text, "--output-format", "stream-json"]
        env = dict(os.environ)
        env["GOOSE_MODE"] = "auto"
    elif harness == "droid":
        # exec 子命令，prompt 是位置参数；--auto 必加（默认是只读 spec 模式）。
        argv = [bin_path, "exec", text, "-o", "json", "--auto", "medium"]
        if sid:
            argv += ["-s", sid]
        if cwd:
            argv += ["--cwd", cwd]
    elif harness == "mcode":
        # 没有 -p；exec 子命令，prompt 是位置参数；续会话只能用 --session
        # （--resume 是顶层 TUI 的隐藏兼容别名，exec 不接受）。
        argv = [bin_path, "exec", "--output-format", "json"]
        if sid:
            argv += ["--session", sid]
        argv.append(text)
    elif harness == "agy":
        # -p 是带值选项：prompt 必须紧跟在 -p 后面，任何 flag 都不能插在
        # -p 与 prompt 之间；续聊用 --conversation（没有 --resume）。
        argv = [bin_path, "--output-format", "json",
                "--dangerously-skip-permissions",
                "--print-timeout", "15m",
                "--add-dir", cwd or os.getcwd()]
        if sid:
            argv += ["--conversation", sid]
        argv += ["-p", text]
    else:
        raise ValueError(f"未知 harness: {harness}")
    return argv, env


def _json_lines(text):
    """逐行解析 JSON/JSONL 输出，只产出 dict 行（跳过非 JSON 行与坏行）。"""
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            d = json.loads(ln)
        except Exception:
            continue
        if isinstance(d, dict):
            yield d


def _content_texts(content):
    """从 message.content[] 里取 type==text 的文本（各家共用）。"""
    out = []
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                t = b.get("text")
                if t:
                    out.append(str(t))
    return out


def _generic_parse(harness, stdout_text, stderr_text, rc, sid):
    """按家解析输出。返回 (result, new_sid, is_error, err, cost)。
    cost 只有 codex/opencode 在事件里带费用字段时才有，其余为 None。"""
    out = stdout_text or ""
    err_text = (stderr_text or "").strip()
    if harness == "codex":
        result, new_sid, is_error, err, cost = "", sid, False, "", None
        for d in _json_lines(out):
            if d.get("type") == "thread.started" and d.get("thread_id"):
                new_sid = str(d["thread_id"])
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
            if d.get("type") == "item.completed":
                item = d.get("item") or {}
                if item.get("type") == "agent_message":
                    result = str(item.get("text") or "")
            c = d.get("total_cost_usd")
            if c is not None:
                cost = c
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "codex 运行出错。"
        return result, new_sid, is_error, err, cost
    if harness == "gemini":
        result, new_sid, is_error, err = "", sid, False, ""
        parts = []
        for d in _json_lines(out):
            if d.get("type") == "init" and d.get("session_id"):
                new_sid = str(d["session_id"])
            if d.get("type") == "message" and d.get("role") == "assistant":
                c = d.get("content")
                if c:
                    parts.append(str(c))
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        if not parts and not new_sid and out.strip().startswith("{"):
            # -o json 单对象回落：顶层 .response + .session_id。
            try:
                d = json.loads(out)
                if isinstance(d, dict):
                    parts.append(str(d.get("response") or ""))
                    if d.get("session_id"):
                        new_sid = str(d["session_id"])
                    if d.get("error"):
                        is_error = True
                        err = str(d.get("error"))
            except Exception:
                pass
        result = "".join(parts)
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "gemini 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "copilot":
        result, new_sid, is_error, err = "", sid, False, ""
        for d in _json_lines(out):
            if d.get("type") == "assistant.message":
                data = d.get("data") or {}
                if data.get("content"):
                    result = str(data["content"])
            if d.get("type") == "result":
                if d.get("sessionId"):
                    new_sid = str(d["sessionId"])
                if d.get("exitCode") not in (None, 0):
                    is_error = True
                    err = f"copilot 退出码 {d.get('exitCode')}。"
                if d.get("is_error") or d.get("isError"):
                    is_error = True
            if d.get("type") == "error":
                is_error = True
                err = str((d.get("data") or {}).get("message") or d.get("message") or "")
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "copilot 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "grok":
        result, new_sid, is_error, err = "", sid, False, ""
        parts = []
        for d in _json_lines(out):
            if d.get("type") == "text":
                data = d.get("data")
                if data:
                    parts.append(str(data))
            if d.get("type") == "end" and d.get("sessionId"):
                new_sid = str(d["sessionId"])
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        if not parts and out.strip().startswith("{"):
            # --output-format json 单对象回落：顶层 .text + .sessionId。
            try:
                d = json.loads(out)
                if isinstance(d, dict):
                    if d.get("text"):
                        parts.append(str(d["text"]))
                    if d.get("sessionId"):
                        new_sid = str(d["sessionId"])
            except Exception:
                pass
        result = "".join(parts)
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "grok 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "pi":
        result, new_sid, is_error, err = "", sid, False, ""
        for d in _json_lines(out):
            if d.get("type") == "session" and d.get("id"):
                new_sid = str(d["id"])
            if d.get("type") == "message_end":
                m = d.get("message") or {}
                texts = _content_texts(m.get("content"))
                if texts:
                    result = "".join(texts)
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "pi 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "dsh":
        if not _dsh_supports_json():
            # 老版本无 --json：纯文本输出当最终回答，会话号只能沿用请求的 sid。
            result = out.strip()
            is_error = (rc != 0)
            err = err_text[:200] if is_error else ""
            return result, sid, is_error, err, None
        result, new_sid, is_error, err = "", sid, False, ""
        parts = []
        done = False
        for d in _json_lines(out):
            if d.get("type") == "session" and d.get("sessionId"):
                new_sid = str(d["sessionId"])
            if d.get("type") == "text":
                t = d.get("text") or d.get("content") or d.get("data")
                if t:
                    parts.append(str(t))
            if d.get("type") == "final":
                if d.get("sessionId"):
                    new_sid = str(d["sessionId"])
                reason = (d.get("reason") or {}).get("kind")
                if reason is not None:
                    done = (reason == "completed")
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        result = "".join(parts)
        if rc != 0 or (done is False and not result):
            is_error = True
            err = err or err_text[:200] or "dsh 运行出错。"
        return result, new_sid, is_error, err, None
    if harness in ("qoder", "qodercn"):
        result, new_sid, is_error, err = "", sid, False, ""
        # qodercn 用 -o json（单对象），先试单对象，再按 stream-json 解析。
        if harness == "qodercn" and out.strip().startswith("{"):
            try:
                d = json.loads(out)
                if isinstance(d, dict) and ("result" in d or "session_id" in d):
                    r = d.get("result")
                    result = r if isinstance(r, str) else (
                        json.dumps(r, ensure_ascii=False) if r is not None else "")
                    if d.get("session_id"):
                        new_sid = str(d["session_id"])
                    if d.get("is_error") or d.get("isError"):
                        is_error = True
                        err = result or "qodercn 运行出错。"
                    if rc == 0 and result:
                        return result, new_sid, is_error, err, None
            except Exception:
                pass
        for d in _json_lines(out):
            if d.get("session_id") and not new_sid:
                new_sid = str(d["session_id"])
            if d.get("type") == "result":
                r = d.get("result")
                if isinstance(r, str) and r:
                    result = r
                elif r is not None:
                    result = json.dumps(r, ensure_ascii=False)
                if d.get("is_error") or d.get("isError"):
                    is_error = True
                    err = result or "qoder 运行出错。"
            if d.get("type") == "assistant":
                m = d.get("message") or {}
                texts = _content_texts(m.get("content"))
                if texts and not result:
                    result = "".join(texts)
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "qoder 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "opencode":
        result, new_sid, is_error, err, cost = "", sid, False, "", None
        parts = []
        for d in _json_lines(out):
            if d.get("sessionID") and not new_sid:
                new_sid = str(d["sessionID"])
            if d.get("type") == "text":
                part = d.get("part") or {}
                # 只取已终结的文本块（part.time.end 已设），未终结的是增量。
                t = part.get("time") or {}
                if t.get("end") and part.get("text"):
                    parts.append(str(part["text"]))
            if d.get("type") == "step_finish":
                part = d.get("part") or {}
                if part.get("cost") is not None:
                    cost = part.get("cost")
            if d.get("type") == "error":
                is_error = True
                err = str((d.get("error") or {}).get("message") or d.get("message") or "")
        result = "".join(parts)
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "opencode 运行出错。"
        return result, new_sid, is_error, err, cost
    if harness == "cursor":
        result, new_sid, is_error, err = "", sid, False, ""
        for d in _json_lines(out):
            if d.get("session_id") and not new_sid:
                new_sid = str(d["session_id"])
            if d.get("type") == "result":
                r = d.get("result")
                if isinstance(r, str):
                    result = r
                elif r is not None:
                    result = json.dumps(r, ensure_ascii=False)
                if d.get("is_error") or d.get("isError"):
                    is_error = True
                    err = result or "cursor 运行出错。"
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        if not result and out.strip().startswith("{"):
            # -o json 单对象回落。
            try:
                d = json.loads(out)
                if isinstance(d, dict):
                    r = d.get("result")
                    if isinstance(r, str):
                        result = r
                    if d.get("session_id"):
                        new_sid = str(d["session_id"])
                    if d.get("is_error") or d.get("isError"):
                        is_error = True
            except Exception:
                pass
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "cursor 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "goose":
        result, new_sid, is_error, err = "", sid, False, ""
        parts = []
        done = False
        for d in _json_lines(out):
            if d.get("type") == "message":
                m = d.get("message") or {}
                if m.get("role") == "assistant":
                    parts.extend(_content_texts(m.get("content")))
            if d.get("type") == "complete":
                done = True
            if d.get("type") == "error":
                is_error = True
                err = str(d.get("message") or d.get("error") or "")
        result = "".join(parts)
        # 流里没有 session_id：续会话沿用请求的 sid；新会话由 _ask_cli
        # 事后查 sessions.db 补（_goose_latest_session_id）。
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "goose 运行出错。"
        return result, sid, is_error, err, None
    if harness == "droid":
        result, new_sid, is_error, err = "", sid, False, ""
        try:
            d = json.loads(out)
            if isinstance(d, dict):
                r = d.get("result")
                result = r if isinstance(r, str) else (
                    json.dumps(r, ensure_ascii=False) if r is not None else "")
                if d.get("session_id"):
                    new_sid = str(d["session_id"])
                if d.get("is_error") or d.get("isError") or \
                        d.get("subtype") not in (None, "success"):
                    is_error = True
                    err = result or str(d.get("subtype") or "droid 运行出错。")
        except Exception:
            if out.strip():
                result = out.strip()
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "droid 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "mcode":
        result, new_sid, is_error, err = "", sid, False, ""
        try:
            d = json.loads(out)
            if isinstance(d, dict):
                if d.get("status") and d.get("status") != "succeeded":
                    is_error = True
                    err = str(d.get("error") or d.get("message") or
                              f"mcode 未完成（status={d.get('status')}）。")
                else:
                    o = d.get("output")
                    result = o if isinstance(o, str) else (
                        json.dumps(o, ensure_ascii=False) if o is not None else "")
                if d.get("sessionId"):
                    new_sid = str(d["sessionId"])
        except Exception:
            # --output-format stream-json 回落：终态 exec.completed 的
            # result 即 ExecResult。
            for d in _json_lines(out):
                if d.get("type") == "exec.completed":
                    r = d.get("result") or {}
                    o = r.get("output")
                    if isinstance(o, str):
                        result = o
                    if r.get("sessionId"):
                        new_sid = str(r["sessionId"])
                elif d.get("sessionId") and not new_sid:
                    new_sid = str(d["sessionId"])
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "mcode 运行出错。"
        return result, new_sid, is_error, err, None
    if harness == "agy":
        result, new_sid, is_error, err = "", sid, False, ""
        try:
            d = json.loads(out)
            if isinstance(d, dict):
                r = d.get("response")
                result = r if isinstance(r, str) else (
                    json.dumps(r, ensure_ascii=False) if r is not None else "")
                if d.get("conversation_id"):
                    new_sid = str(d["conversation_id"])
                if d.get("status") and d.get("status") != "SUCCESS":
                    is_error = True
                    err = str(d.get("error") or d.get("status") or
                              "agy 运行出错。")
        except Exception:
            # --output-format stream-json 回落：终结 result 事件的
            # .result.response / .result.conversation_id。
            for d in _json_lines(out):
                if d.get("type") == "result":
                    r = d.get("result") or {}
                    resp = r.get("response")
                    if isinstance(resp, str):
                        result = resp
                    if r.get("conversation_id"):
                        new_sid = str(r["conversation_id"])
                if d.get("conversation_id") and not new_sid:
                    new_sid = str(d["conversation_id"])
        if rc != 0 and not result:
            is_error = True
            err = err or err_text[:200] or "agy 运行出错。"
        return result, new_sid, is_error, err, None
    raise ValueError(f"未知 harness: {harness}")


def _goose_latest_session_id(cwd):
    """Goose 新会话的会话号补查：stream-json 流里没有 session_id，派发后
    查 sessions.db 里该 working_dir 的最新一行。查不到返回 None。"""
    if not cwd:
        return None
    for db in _sqlite_db_paths("goose"):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                # sessions 表的主键列就是 id（session_id 只在 messages 表里）。
                row = con.execute(
                    "SELECT id FROM sessions "
                    "WHERE working_dir = ? ORDER BY rowid DESC LIMIT 1",
                    (cwd,)).fetchone()
                if row:
                    return str(row[0])
            finally:
                con.close()
        except Exception:
            continue
    return None


def _agent_plain_error(err, harness=None):
    """agent 报错的第一句提炼出来念给用户：报错原文常是英文、文件路径、
    堆栈或状态码，用户在音箱上听不懂；只念第一句，第一句里还带路径/
    堆栈时只念前 40 字。harness 是 agent 的显示名（有就念出来）。
    err 里不含 key（它是 agent 的 stderr/结果文本），记日志只截前 200 字。"""
    raw = (err or "").strip()
    if raw:
        log.info(f"[agent-office] agent error detail: {raw[:200]}")
    first = (raw.split("\n")[0] or "").strip()
    if "/" in first or "\\" in first or "Traceback" in first:
        first = first[:40].strip()
    first = first[:80]
    if not first:
        return "agent 运行出错了，请再说一遍。"
    name = f"{harness}报错：" if harness else "agent 报错："
    return f"{name}{first}，请再说一遍。"


def _ask_cli(harness, text, sid):
    """一次性 CLI（一轮一个进程）：Claude / CodeBuddy / Kimi，以及 0.2.59
    的 14 家通用派发（见 _generic_argv/_generic_parse）。
    返回 dict：ok / reply / session_id / harness / phase / step / cost_usd / error。"""
    hdef = HARNESS_DEFS[harness]
    bin_path = hdef.get("bin") or ""
    label = hdef["label"]
    if not harness_available(harness):
        # 装没装好、装在哪是电脑上的事，用户在 Web88 里修不了：
        # 细因（缺哪个程序、怎么装）只记日志，念给用户的只有一句话。
        log.info(f"[agent-office] harness {harness} unavailable: "
                 f"{bin_path or hdef.get('bin_env')} / {hdef.get('install_hint')}")
        return {"ok": False, "harness": harness,
                "error": f"{label}在电脑上没装好，"
                         f"请在电脑上装好{label}再试"
                         f"（{hdef.get('install_hint')}）"}
    if harness in _GENERIC_HARNESSES:
        # 0.2.59 通用派发：argv 与解析按家走 _generic_argv/_generic_parse。
        bin_path = _resolve_generic_bin(harness, hdef)
        cwd = _voice_cwd(harness, sid)
        argv, _env = _generic_argv(harness, bin_path, text, sid, cwd)
        try:
            rc, stdout_text, stderr_text = _run_cli(argv, _env, tag=harness)
        except FileNotFoundError:
            log.info(f"[agent-office] harness {harness} binary missing: {label}")
            return {"ok": False, "harness": harness,
                    "error": f"电脑上找不到{label}，请在电脑上装好{label}再试。"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "harness": harness,
                    "error": f"agent 超时了（超过 {CLAUDE_TIMEOUT} 秒），请再试一次。"}
        except Exception as e:
            log.exception("[agent-office] agent call failed")
            return {"ok": False, "harness": harness,
                    "error": f"桥这边出了问题（{e.__class__.__name__}），"
                             "请重启电脑上的 Agent Office 再试。"}
        try:
            result, new_sid, is_error, err, cost = _generic_parse(
                harness, stdout_text, stderr_text, rc, sid)
        except Exception:
            log.exception("[agent-office] generic parse failed")
            return {"ok": False, "harness": harness,
                    "error": "agent 返回的内容解析失败，请再试一次。"}
        denials = []
        if harness == "goose" and not new_sid:
            # goose 的流里没有 session_id：新会话派发后查库补。
            new_sid = _goose_latest_session_id(cwd) or ""
        if rc != 0 or is_error:
            err = (err or "").strip()
            if not err:
                err = (stderr_text or "").strip()[:200] or "agent 运行出错。"
            return {"ok": False, "harness": harness,
                    "error": _agent_plain_error(err, label)}
        result = (result or "").strip()
    else:
        if harness == "claude":
            argv = [bin_path, "-p", "--output-format", "json",
                    "--permission-mode", CLAUDE_PERMISSION_MODE,
                    "--allowedTools", CLAUDE_ALLOWED_TOOLS,
                    "--max-turns", CLAUDE_MAX_TURNS]
            _env = claude_env()
            # 只在用户显式设了 CLAUDE_MODEL 时才传 --model；不设就不传，
            # 让 claude 用它自己的默认（新会话）或会话原有模型（--resume）。
            if CLAUDE_MODEL:
                argv += ["--model", CLAUDE_MODEL]
            if VOICE_SYSTEM_PROMPT:
                argv += ["--append-system-prompt", VOICE_SYSTEM_PROMPT]
        elif harness == "codebuddy":
            # CodeBuddy 文档的一次性形式：-y 是工具操作必需的（等价于放行权限）。
            # --append-system-prompt 按 Claude 同款 CLI 表面照搬（fork 关系），
            # 真机上若报未知参数再拿掉（错误会原样返回）。
            argv = [bin_path, "-p", "--output-format", "stream-json", "-y"]
            _env = codebuddy_env()
            if VOICE_SYSTEM_PROMPT:
                argv += ["--append-system-prompt", VOICE_SYSTEM_PROMPT]
        else:  # kimi：接口已留，CLI 形式未在真机验证
            argv = [bin_path, "-p", "--output-format", "stream-json"]
            _env = kimi_env()
        if sid:
            argv += ["--resume", sid] if harness in ("claude", "codebuddy") \
                else ["--session", sid]
        argv.append(text)
        try:
            rc, stdout_text, stderr_text = _run_cli(argv, _env, tag=harness)
        except FileNotFoundError:
            log.info(f"[agent-office] harness {harness} binary missing: {label}")
            return {"ok": False, "harness": harness,
                    "error": f"电脑上找不到{label}，请在电脑上装好{label}再试。"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "harness": harness,
                    "error": f"agent 超时了（超过 {CLAUDE_TIMEOUT} 秒），请再试一次。"}
        except Exception as e:
            log.exception("[agent-office] agent call failed")
            return {"ok": False, "harness": harness,
                    "error": f"桥这边出了问题（{e.__class__.__name__}），"
                             "请重启电脑上的 Agent Office 再试。"}
        if harness == "claude":
            raw = (stdout_text or "").strip()
            try:
                data = json.loads(raw) if raw else {}
            except Exception:
                return {"ok": False, "harness": harness,
                        "error": "agent 返回的内容解析失败，请再试一次。"}
            if rc != 0 or data.get("is_error"):
                err = (data.get("result") or "").strip()
                if not err:
                    err = (stderr_text or "").strip()[:200] or "agent 运行出错。"
                return {"ok": False, "harness": harness,
                        "error": _agent_plain_error(err, label)}
            result = (data.get("result") or "").strip()
            new_sid = data.get("session_id") or sid
            cost = data.get("total_cost_usd")
            denials = data.get("permission_denials") or []
        else:
            result, new_sid, is_error, err = _parse_stream_json(stdout_text)
            new_sid = new_sid or sid
            if rc != 0 or is_error:
                err = (err or "").strip()
                if not err:
                    err = (stderr_text or "").strip()[:200] or "agent 运行出错。"
                return {"ok": False, "harness": harness,
                        "error": _agent_plain_error(err, label)}
            result = (result or "").strip()
            cost = None
            denials = []
    if new_sid:
        _save_voice_session(harness, new_sid)
    # 读会话文件，确认最终状态（有没有挂起的提问）
    state = read_session(harness, new_sid) if new_sid else {}
    phase = state.get("phase") or "done"
    step = state.get("step") or ""
    pending_ask = state.get("pending_ask") or ""
    if phase == "ask" and pending_ask:
        reply = pending_ask
    else:
        reply = result
    if not (reply or "").strip():
        # CLI 退出 0 但一句回话都没给：以前照样回 ok:true + 空回复，
        # 音箱一声不吭，用户以为成了、其实什么都没做——这是误导。
        # 空回复就是没做成，明确报错、让用户再说一遍。
        log.info(f"[agent-office] agent empty reply: {harness}")
        return {"ok": False, "harness": harness,
                "error": "agent 这一轮没回文字，请再说一遍。"}
    return {"ok": True, "reply": speak_text(reply), "full": result,
            "session_id": new_sid, "harness": harness, "phase": phase,
            "step": step, "cost_usd": cost, "denials": denials}


# ---- Qwen daemon（qwen serve --no-web，REST + SSE） ----
# 合同来源：Qwen Code 官方 daemon REST API 参考（2026-11-30 核实）：
#   POST /session {"sessionScope": "thread"} -> {"sessionId"}；
#   POST /session/:id/resume 恢复已存会话；
#   POST /session/:id/prompt {"prompt": [{"type": "text", "text": ...}]}
#     -> 202 {"promptId", "lastEventId"}；
#   GET /session/:id/events（SSE）按 promptId 等 turn_complete / turn_error，
#   turn_complete.data.stopReason：end_turn / max_tokens / max_turn_requests /
#   refusal / cancelled；turn_error 的 data 一定带 message；
#   GET /session/:id/transcript 取最后一段 agent 回话；
#   GET /session/:id/status 看 isWaitingForPermission / isWaitingForUserQuestion。
#   daemon 起了 --token / QWEN_SERVER_TOKEN 时，除 /health 外都要带
#   Authorization: Bearer <token>（只从用户自己的环境读，桥不存）。
_qwen_daemon_cache = {"at": 0.0, "up": False}


def _qwen_headers():
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    tok = os.environ.get("QWEN_SERVER_TOKEN", "").strip()
    if tok:
        h["Authorization"] = "Bearer " + tok
    return h


def _qwen_http(method, path, body=None, timeout=10):
    """调一次 Qwen daemon。返回 (status, json_or_None, raw_text)。
    连不上（daemon 没起）时抛 ConnectionError，调用方转成中文提示。"""
    url = QWEN_SERVE_URL.rstrip("/") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers=_qwen_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw) if raw.strip() else None, raw
            except Exception:
                return resp.status, None, raw
    except urllib.error.HTTPError as e:
        raw = ""
        try:
            raw = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        try:
            return e.code, json.loads(raw) if raw.strip() else None, raw
        except Exception:
            return e.code, None, raw
    except (urllib.error.URLError, ConnectionError, OSError) as e:
        raise ConnectionError(f"连不上 Qwen 守护进程 {QWEN_SERVE_URL}：{e}")


def _qwen_daemon_up():
    """daemon 是否在跑（GET /health，10 秒缓存，免得 /health 每次都探）。"""
    now = time.time()
    if now - _qwen_daemon_cache["at"] < 10.0:
        return _qwen_daemon_cache["up"]
    up = False
    try:
        status, _, _ = _qwen_http("GET", "/health", timeout=2)
        up = status == 200
    except Exception:
        up = False
    _qwen_daemon_cache["at"] = now
    _qwen_daemon_cache["up"] = up
    return up


def _qwen_wait_turn(sid, prompt_id, last_event_id):
    """订阅 SSE，等这一轮的 turn_complete / turn_error。
    返回 (text, outcome)：outcome 是 complete / error / aborted / timeout /
    waiting（daemon 在等确认或等用户回答，turn 挂起了）。
    等 SSE 的空闲里每 5 秒看一眼 live 状态，免得等确认时干等到超时。
    text 是事件里顺带攒下的 agent 文字（transcript 拿不到时顶上）。"""
    url = QWEN_SERVE_URL.rstrip("/") + f"/session/{sid}/events"
    headers = dict(_qwen_headers())
    headers["Accept"] = "text/event-stream"
    headers["Last-Event-ID"] = str(last_event_id or 0)
    deadline = time.time() + CLAUDE_TIMEOUT
    acc = []
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        resp = urllib.request.urlopen(req, timeout=5)
    except (urllib.error.URLError, ConnectionError, OSError) as e:
        raise ConnectionError(f"连不上 Qwen 守护进程 {QWEN_SERVE_URL}：{e}")
    try:
        while True:
            if time.time() > deadline:
                return "", "timeout"
            try:
                raw = resp.readline()
            except (socket.timeout, TimeoutError):
                # 5 秒没新事件：看一眼是不是在等确认/等回答
                try:
                    st, sdata, _ = _qwen_http(
                        "GET", f"/session/{sid}/status", timeout=3)
                    if st == 200 and isinstance(sdata, dict):
                        if sdata.get("isWaitingForPermission") or \
                                sdata.get("isWaitingForUserQuestion"):
                            return "", "waiting"
                except Exception:
                    pass
                continue
            except Exception:
                return "", "error"
            if not raw:
                return "", "error"
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                d = json.loads(line[5:].strip())
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            data = d.get("data") if isinstance(d.get("data"), dict) else {}
            pid = d.get("promptId") or data.get("promptId")
            etype = d.get("type") or d.get("event")
            if etype in ("session_closed", "session_died"):
                return "", "error"
            if pid and pid != prompt_id:
                continue
            if etype == "turn_complete":
                stop = str(data.get("stopReason") or "").lower()
                if stop == "cancelled":
                    return "", "aborted"
                return "\n".join(acc), "complete"
            if etype == "turn_error":
                msg = str(data.get("message") or "Qwen 这一轮出错了")
                return msg, "error"
            # 其它事件：顺带攒 agent 文字（transcript 为主，这里只作后备）
            for key in ("text", "content"):
                v = data.get(key)
                if isinstance(v, str) and v.strip():
                    acc.append(v)
    finally:
        try:
            resp.close()
        except Exception:
            pass


def _qwen_transcript_reply(sid):
    """从 transcript 取最后一段 agent 回话（拿不到返回 ''）。"""
    try:
        status, data, _ = _qwen_http("GET", f"/session/{sid}/transcript",
                                     timeout=15)
    except Exception:
        return ""
    if status != 200 or data is None:
        return ""
    msgs = None
    if isinstance(data, list):
        msgs = data
    elif isinstance(data, dict):
        for key in ("messages", "transcript", "history", "entries"):
            if isinstance(data.get(key), list):
                msgs = data[key]
                break
    if not msgs:
        return ""
    for m in reversed(msgs):
        if not isinstance(m, dict):
            continue
        role = str(m.get("role") or m.get("type") or "").lower()
        if role not in ("assistant", "model", "gemini"):
            continue
        content = m.get("content")
        txt = content if isinstance(content, str) else _text_of(content)
        if (txt or "").strip():
            return txt.strip()
    return ""


def _ask_qwen(text, sid):
    """Qwen daemon 一轮：resume/create 会话 -> prompt -> SSE 等 turn_complete
    -> transcript/会话文件取回话。返回 dict（与 _ask_cli 同形）。"""
    if not _qwen_daemon_up():
        return {"ok": False, "harness": "qwen",
                "error": "Qwen 在电脑上没启动，语音任务接不了，请重启电脑上的 Agent Office 再试。"}
    try:
        if sid:
            status, _, _ = _qwen_http("POST", f"/session/{sid}/resume",
                                      body={}, timeout=15)
            if status == 404:
                sid = None
            elif status != 200:
                log.info(f"[agent-office] qwen resume failed: status {status}")
                return {"ok": False, "harness": "qwen",
                        "error": "Qwen 恢复会话失败，请再试一次。"}
        if not sid:
            status, data, _ = _qwen_http(
                "POST", "/session", body={"sessionScope": "thread"}, timeout=60)
            if status != 200 or not isinstance(data, dict) or not data.get("sessionId"):
                log.info(f"[agent-office] qwen create session failed: status {status}")
                return {"ok": False, "harness": "qwen",
                        "error": "Qwen 建会话失败，请再试一次，如果一直不行，请重启电脑上的 Agent Office。"}
            sid = data["sessionId"]
        status, data, _ = _qwen_http(
            "POST", f"/session/{sid}/prompt",
            body={"prompt": [{"type": "text", "text": text}]}, timeout=30)
        if status != 202 or not isinstance(data, dict) or not data.get("promptId"):
            if isinstance(data, dict):
                _derr = str(data.get("error") or data.get("message") or "")
                if _derr:
                    log.info(f"[agent-office] qwen prompt rejected: {_derr[:200]}")
            log.info(f"[agent-office] qwen prompt failed: status {status}")
            return {"ok": False, "harness": "qwen",
                    "error": "Qwen 没接下这句，请再试一次。"}
        prompt_id = data["promptId"]
        sse_text, outcome = _qwen_wait_turn(sid, prompt_id,
                                            data.get("lastEventId", 0))
        if outcome == "timeout":
            return {"ok": False, "harness": "qwen", "session_id": sid,
                    "error": f"Qwen 超时了（超过 {CLAUDE_TIMEOUT} 秒），请再试一次。"}
        if outcome == "aborted":
            return {"ok": False, "harness": "qwen", "session_id": sid,
                    "error": "Qwen 这一轮被取消了，请再试一次。"}
        if outcome == "error":
            if sse_text:
                log.info(f"[agent-office] qwen turn error: {sse_text[:200]}")
            return {"ok": False, "harness": "qwen", "session_id": sid,
                    "error": "Qwen 这一轮出错了，请再试一次。"}
        reply = (_qwen_transcript_reply(sid)
                 or (read_qwen_session(sid).get("reply") or "")
                 or (sse_text or "").strip())
        if outcome == "waiting":
            # turn 挂起了（等确认或等用户回答）：把拿到的文字当问题念出来，
            # 用户在电脑上确认，或语音回一句，下一轮再 prompt。
            # 注意：权限确认本身（POST /session/:id/permission/:requestId）
            # v1 不走语音，用户在电脑上点确认。
            phase = "ask"
            pending_ask = reply or "Qwen 在等你确认，请在电脑上看一下"
            _save_voice_session("qwen", sid)
            return {"ok": True, "reply": speak_text(pending_ask),
                    "full": reply, "session_id": sid, "harness": "qwen",
                    "phase": phase, "step": "",
                    "cost_usd": None, "denials": []}
        if not reply.strip():
            return {"ok": False, "harness": "qwen", "session_id": sid,
                    "error": "Qwen 这一轮没回文字，请再试一次。"}
        _save_voice_session("qwen", sid)
        state = read_qwen_session(sid)
        phase = state.get("phase") or "done"
        step = state.get("step") or ""
        pending_ask = state.get("pending_ask") or ""
        if phase == "ask" and pending_ask:
            speak_reply = pending_ask
        else:
            speak_reply = reply
        return {"ok": True, "reply": speak_text(speak_reply), "full": reply,
                "session_id": sid, "harness": "qwen", "phase": phase,
                "step": step, "cost_usd": None, "denials": []}
    except ConnectionError:
        return {"ok": False, "harness": "qwen",
                "error": "Qwen 在电脑上没启动，语音任务接不了，请重启电脑上的 Agent Office 再试。"}
    except Exception as e:
        log.exception("[agent-office] qwen call failed")
        return {"ok": False, "harness": "qwen",
                "error": f"桥这边出了问题（{e.__class__.__name__}），"
                         "请重启电脑上的 Agent Office 再试。"}


def ask_agent(text, harness=None, session_id=None):
    """调一次 agent（一轮语音），返回 dict：
    ok / reply / session_id / harness / phase / step / cost_usd / error。
    harness：不传用 AGENT_HARNESS（默认 claude）；传了不认识的直接报错，
    不静默换一个（免得用户以为在用 A、实际跑的是 B）。
    session_id：显式 pin 住的会话号（语音上一轮回来的号），优先于目标
    项目解析；pin 的号属于哪个 harness，就用哪个 harness。"""
    h = (harness or "").strip().lower() if harness is not None else None
    if h is not None and h not in HARNESS_DEFS:
        return {"ok": False,
                "error": f"不认识的 harness：{harness}，可用的是："
                         f"{'、'.join(HARNESS_DEFS)}。"}
    if h is None:
        h = AGENT_HARNESS
    sid = (session_id or "").strip() or None
    if not sid:
        with _session_lock:
            # 插件里点定的目标窗口优先（解析到该项目里最新会话，跟得上重跑）；
            # 没点目标才用固定语音会话。
            sid = _resolve_target(h) or _voice_session_id(h)
    # 认 sid 的 harness：pin 住的号、或目标解析出的号，都可能属于别的
    # harness（比如用户点定的目标窗口是 WorkBuddy）。认出来就改走那个
    # harness——能下达就下达，不能下达就明确回绝（WorkBuddy 只播报），
    # 不要拿别的 harness 的号去 --resume 当前 harness（只会报
    # No conversation found）。认不出来且文件不存在，才是死号，回落
    # 固定语音会话。
    if sid:
        found = _harness_for_session(sid)
        if found:
            h = found
        elif not _session_file_exists(h, sid):
            sid = _voice_session_id(h)
    hdef = HARNESS_DEFS[h]
    if not hdef.get("can_dispatch"):
        # 只播报的 harness（桌面 app、无 CLI 下达接口，或 CLI 形式未核实）：
        # 明确回绝，不静默换成另一个 harness（免得用户以为在用 A、实际跑的是 B）。
        # 它的会话进度照常会通过音箱播报（can_broadcast）。
        reason = hdef.get("dispatch_blocked") or "语音下达还没接"
        return {"ok": False, "harness": h,
                "error": f"{hdef['label']}只播报、不能接语音任务：{reason}。"
                         f"它跑的活照常会在音箱上播报进度。"}
    if h == "qwen":
        return _ask_qwen(text, sid)
    return _ask_cli(h, text, sid)


def ask_claude(text):
    """调一次 Claude Code（-p --resume），返回 dict：
    ok / reply / session_id / phase / step / cost_usd / error。
    旧入口，包一层 ask_agent（harness=claude），老测试与老调用点不用改。"""
    return ask_agent(text, harness="claude")



# ================= 接口 =================
def decode_wav(path):
    """用标准库 wave + numpy 把 WAV 读成 16kHz 单声道 float32 数组。
    只用标准库解码，不依赖 PyAV、不走任何第三方音频解码。
    兼容 raw PCM：音箱侧 processed-mic-read 输出的是裸 S16_LE 16kHz 单声道
    （无 WAV 头），没有 RIFF 标记时直接按裸 PCM 解。"""
    import numpy as np
    with open(path, "rb") as f:
        head = f.read(4)
    if head != b"RIFF":
        # 裸 PCM：S16_LE 16kHz 单声道（processed-mic-read 的输出格式）
        with open(path, "rb") as f:
            frames = f.read()
        return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    import wave
    with wave.open(path, "rb") as w:
        nch = w.getnchannels()
        sw = w.getsampwidth()
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    if sw == 2:
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        audio = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sw == 1:
        audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"unsupported sample width {sw}")
    if nch > 1:
        audio = audio.reshape(-1, nch).mean(axis=1)
    if rate != 16000:
        n = int(round(len(audio) * 16000 / rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n),
                          np.arange(len(audio)), audio).astype(np.float32)
    return audio


@app.after_request
def _cors(resp):
    """桌面插件（WebView2，file:// 打开 widget.html）要跨域调桥的接口。
    只加响应头，不改任何接口的行为；curl 与音箱脚本不受影响。"""
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.errorhandler(404)
def _http_404(e):
    # 音箱脚本调错了路径时也给一句能看懂的 JSON，别回 HTML 404 页面。
    return jsonify({"ok": False,
                    "error": "桥上没有这个接口，请检查 Web88 里填的桥地址"}), 404


@app.errorhandler(405)
def _http_405(e):
    return jsonify({"ok": False,
                    "error": "这个接口的调用方式不对，请重启电脑上的 Agent Office 再试，仍不行请检查桥地址。"}), 405


@app.errorhandler(413)
def _http_413(e):
    # 上传超限（Flask 默认会回 HTML 413）：给一句 JSON，用户就知道
    # 是这句说得太长了，短一点再说就行。
    return jsonify({"ok": False,
                    "error": "这段语音太长了，请说短一点再试一次"}), 413


@app.errorhandler(500)
def _http_500(e):
    # 任何没接住的异常都落到这里：记一行日志，回 JSON，不回 Flask
    # 默认的 HTML 500——音箱脚本的 curl 拿到 HTML 解析不了，
    # 动作就永远卡在“正在启动…”。
    log.exception("[agent-office] unhandled error")
    return jsonify({"ok": False,
                    "error": f"桥这边出了问题（{e.__class__.__name__}），"
                             "请重启电脑上的 Agent Office 再试。"}), 500


# ---- 语音串行锁：语音回覆那条路一次只跑一轮 ----
# ASR（共用模型）+ agent 调用全程加锁，第二句语音要等上一轮结束才进；
# 锁被占着时只等 3 秒就回“正忙，稍后再试”——等满 300 秒再回等于让
# 用户傻等（压力测试第 3 条），音箱侧 curl 也会先超时。上一轮真跑满
# 300 秒超时的，_run_cli 超时杀树时会把锁所在的那轮一起收掉。
# 播报那条路本来就是串行的（/pending 一次取一条），不走这把锁。
_voice_lock = threading.Lock()


# 没指定目标窗口时念的提醒（0.2.69，chong 2026-12-01 定）：
# 不执行，只让用户去插件里点 🎯 选一个目标窗口，选了再执行。
_NO_TARGET_REMINDER = ("请先在插件里点 🎯 选一个目标窗口，"
                       "选好再跟我说要做什么。")


# 固定应答词可自定义（0.2.71，2026-12-01 chong 定只做 6 句对话体验类）：
# 桥侧 4 句（缺信息反问、意图不清反问、没目标提醒、无任务时）由音箱脚本
# 随 /voice 表单发来（say_* 字段）；脚本侧 2 句（“请讲”、无新进展）在
# 脚本 extension JSON 里。报错/系统类 10 句继续写死，不给字段。
# 三态（2026-12-01 留空规则）：字段没传（老脚本 0.2.69 不发）→ 缺省句；
# 传了有值 → 用户填的固定词；传了空（Web88 里清空保存）→ None = 留空，
# 调用方现场生成自然语言（本地 Qwen3 → 云端 → 缺省，绝不断语音）。
# 缺省与 0.2.70 完全一致；JSON error 字段里的同款文案不是念给用户听
# 的，不走这里、不改。
_VOICE_PHRASE_DEFAULTS = {
    "say_vague_ask": "你说的那个是指什么？能再说具体一点吗？",
    "say_intent_ask": "你是想查所有任务的进度，还是要我帮你做一件具体的事？",
    "say_no_target": _NO_TARGET_REMINDER,
    "say_no_tasks": "现在没有正在跑的任务。",
}


# 留空时现场生成自然语言的场景（一句大白话，告诉模型“跟用户说什么事”）。
_VOICE_PHRASE_SCENES = {
    "say_vague_ask": "没听清用户指的是什么，请用户再说具体一点",
    "say_intent_ask": "分不清用户是想查所有任务的进度、还是要做一件具体的事，请用户确认一下",
    "say_no_target": "用户还没选目标窗口，请用户先在插件里点目标按钮选一个窗口，再说要做什么",
    "say_no_tasks": "现在没有正在跑的任务",
}


def _voice_phrases(form):
    """从 /voice 表单取自定义应答词，三态：没传 → 缺省句；有值 → 固定词；
    传了空/只有空白 → None（留空，现场生成自然语言）。

    form 可能是 Flask 的 ImmutableMultiDict；任何取值异常都按没传处理，
    桥绝不能因为缺字段就报错。"""
    out = {}
    for _k, _d in _VOICE_PHRASE_DEFAULTS.items():
        try:
            _present = _k in form
        except Exception:
            _present = False
        if not _present:
            out[_k] = _d
            continue
        try:
            _v = (form.get(_k) or "").strip()
        except Exception:
            _v = ""
        out[_k] = _v or None
    return out


def _resolve_voice_phrase(key, phrases, cloud_cfg=None):
    """解析一句应答词：填了就用填的；留空（None）就现场生成自然语言
    （本地 Qwen3 → 云端 → 缺省句）；生成失败回缺省。绝不抛异常、
    绝不断语音。"""
    v = None
    try:
        v = phrases.get(key)
    except Exception:
        v = None
    if v:
        return v
    default = _VOICE_PHRASE_DEFAULTS[key]
    scene = _VOICE_PHRASE_SCENES[key]
    said = None
    try:
        said = _local_llm_say(scene)
    except Exception:
        said = None
    if said:
        return said
    if cloud_cfg:
        try:
            said = _cloud_say(scene, cloud_cfg)
        except Exception:
            said = None
    return said or default


def _has_voice_target(harness=None, pin_sid=None):
    """语音有没有可跟进的目标窗口：插件里点定的目标（target.json，
    含项目跟进解析）或本次请求显式 pin 住的会话号。
    注意：固定语音会话（session.json）不算目标——没点 🎯 时不能再
    默认走它，否则任务会落在用户没选过的窗口里。
    进度查询不走这个门（/voice 里进度分支在调它之前就回了）。"""
    if (pin_sid or "").strip():
        return True
    try:
        return bool(_resolve_target(harness))
    except Exception:
        return bool(_get_target())


@app.route("/voice", methods=["POST"])
def voice():
    """收 WAV → ASR → agent → 纯文字回答（body）+ 状态（header）。
    表单可带 harness（用哪个 agent，默认 AGENT_HARNESS）与 session_id
    （续接哪句会话，pin 住不串到别的窗口）。自定义应答词也随表单来
    （say_* 字段，0.2.71，桥侧 4 句）：先取出来；没传回缺省，传空走
    自然语言（_resolve_voice_phrase）。热词也随表单来（asr_hotwords
    字段，0.2.78，Web88“语音热词”一栏）：没传用文件/缺省短表，传空
    不用热词。"""
    phrases = _voice_phrases(request.form)
    # 热词（0.2.78）：Web88 里用户改的，随表单发来、桥存盘
    # data/asr_hotwords.json，下次转写就用新的，不用重启桥。
    hotwords = _asr_hotwords(request.form)
    cloud_cfg = None
    if "audio" not in request.files:
        return jsonify({"ok": False, "error": "没有收到音频，请再说一遍"}), 400
    f = request.files["audio"]
    try:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        f.save(tmp.name)
        tmp.close()
    except Exception as e:
        log.exception("[agent-office] voice: 保存音频失败")
        return jsonify({"ok": False,
                        "error": f"桥这边出了问题（{e.__class__.__name__}），"
                                 "请重启电脑上的 Agent Office 再试。"}), 500
    if not _voice_lock.acquire(timeout=3):
        os.unlink(tmp.name)
        log.info("[agent-office] voice busy: 上一轮还没结束")
        resp = Response("音箱正忙，上一轮还没结束，稍后再试一次。",
                        content_type="text/plain; charset=utf-8")
        resp.headers["X-Agent-Phase"] = "error"
        return resp
    try:
        # ASR：云端 key 优先随 /voice 请求发来（Web88 里配好，音箱脚本
        # 每次随音频一起 POST，不用再翻电脑上的文件）；表单没有 key 时
        # 再回落到读 data/cloud_asr.json（0.2.43 的文件方式保留作兼容）。
        # 语音识别模型用插件 UI 里用户选的（data/cloud_asr.json 的
        # asr_model，没选就用缺省 qwen3.8-omni-flash）；意图模型仍随表单
        # 发来。绝不在日志里打 key。配置每次请求重读/重算，换 key、换模型
        # 都不用重启桥。0.2.50：Whisper 已否决，云端识别改走通用大模型。
        # 0.2.45：base_url 必填（和 key 同一家服务商的地址）；只填 key
        # 不填地址 = 没配云端，绝不静默用 OpenAI 默认地址。0.2.68：
        # 云端没配也不直接报错了，先走本地，本地也不行才报错。
        _form_key = (request.form.get("cloud_api_key") or "").strip()
        _asr_error = None
        if _form_key:
            _form_base = (request.form.get("cloud_base_url") or "").strip().rstrip("/")
            if not _form_base:
                cloud_cfg = None
                _asr_error = "云端地址没填，请在 Web88 里填云端地址"
                log.info("[agent-office] cloud cfg: no base_url, "
                         "cloud disabled")
            else:
                global _LAST_FORM_CLOUD_CFG
                # 0.2.77：云端识别模型固定 qwen3.8-omni-flash，不占配置位、
                # 不再从表单或保存值里读（脚本 0.2.81 起不再发 cloud_asr_model，
                # 插件 UI 的识别模型下拉也已去掉；一个值只留桥上缺省这一个来源）。
                # 意图模型随表单发来（Web88 大模型下拉），没有就读保存值、
                # 再退到识别模型。表单的 key/地址记进 _LAST_FORM_CLOUD_CFG，
                # 方便 /cloud_models 用同一份 key。绝不在日志里打 key。
                _form_llm = (request.form.get("cloud_intent_model") or "").strip()
                _LAST_FORM_CLOUD_CFG = {"api_key": _form_key,
                                        "base_url": _form_base}
                if _form_llm:
                    _LAST_FORM_CLOUD_CFG["intent_model"] = _form_llm
                _asr = _CLOUD_ASR_DEFAULT_MODEL
                _llm = _form_llm or _saved_intent_model() or _asr
                cloud_cfg = {"api_key": _form_key, "base_url": _form_base,
                             "asr_model": _asr,
                             "intent_model": _llm}
                log.info("[agent-office] cloud cfg: from Web88 form")
        else:
            cloud_cfg = _load_cloud_asr()
        # ASR：只走本地 qwen3（固定链路，不加兜底；chong 2026-12-03
        # 定：淘汰的 X-ASR / 云端 ASR 备用都不再回来）。先走本地
        # qwen3（_local_asr，CrispASR CLI，热词 --context）：本地
        # 成功就用本地结果；本地失败或不可用（模型/程序缺失、超时、
        # 空结果）就明确报错，不换别的 ASR。裸 PCM 先包成 WAV 再给
        # 本地（crispasr 只要 WAV）。
        text = None
        _local_reason = None
        with open(tmp.name, "rb") as _af:
            _ab = _af.read()
        _fmt = "wav" if _ab[:4] == b"RIFF" else "raw"
        _wav_for_local = tmp.name
        _tmp_wav = None
        if _fmt == "raw":
            try:
                _tmp_wav = tempfile.NamedTemporaryFile(
                    suffix=".wav", delete=False)
                _tmp_wav.write(_pcm_to_wav_bytes(_ab))
                _tmp_wav.close()
                _wav_for_local = _tmp_wav.name
            except Exception:
                _wav_for_local = None
        if _wav_for_local:
            text, _local_reason = _local_asr(_wav_for_local,
                                             hotwords=hotwords)
            if text:
                log.info(f"[agent-office] local ASR: {text!r}")
            elif _local_reason:
                log.info(f"[agent-office] local ASR failed: {_local_reason}")
        if _tmp_wav is not None:
            try:
                os.unlink(_tmp_wav.name)
            except Exception:
                pass
        if not text:
            # 本地没听出来：直接报本地失败的原因，让用户知道卡在哪；
            # 不走云端 ASR（已拿掉），云端模型只做意图判断。
            if _local_reason:
                _msg = f"本地识别失败（{_local_reason}）"
            else:
                _msg = "没听清，请再说一遍"
            resp = Response(_msg, content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "error"
            return resp
        # 结束词：用户说完任务后说一声（如“说完了”），音箱就知道说完了。
        # ASR 听到的文本里，结束词及之后的内容都不要（那是收尾，不是任务）。
        # 结束词由音箱脚本随音频一起发来（end_word 表单字段），默认“说完了”。
        end_word = (request.form.get("end_word") or "说完了").strip()
        if end_word and end_word in text:
            text = text.split(end_word, 1)[0].strip()
            log.info(f"[agent-office] 结束词 {end_word!r}，截后任务：{text!r}")
        if not text:
            body = "我没听清，你再说一遍。"
            resp = Response(body, content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "done"
            return resp
        # 进度查询：桥直接报多窗口小结，不发给 agent（agent 只知道
        # 自己那个窗口）。下达任务照旧走 ask_agent，一字不改。
        if _is_progress_query(text):
            summary = _progress_summary(
                no_tasks_text=lambda: _resolve_voice_phrase(
                    "say_no_tasks", phrases, cloud_cfg))
            log.info(f"[agent-office] progress query: {summary!r}")
            _memory_add(text, "progress", summary, None, None, "done")
            resp = Response(summary, content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "done"
            return resp
        # 规则前置：含糊动作直接反问（0.2.70）——“动作动词 + 没指明的
        # 东西”（如“帮我弄一下那个”）不调模型、不派发，直接问用户
        # 那个是指什么。只在第一轮问：第二轮仍含糊就放行走正常流程，
        # 避免反复反问死循环（与下面 LLM 拿不准只问一次的规矩一致）。
        # 位置必须在任务标记派发之前：_has_task_marker 会把“帮我弄”
        # 当成真任务直接下达，规则要先一步拦下来。
        try:
            _round0 = int((request.form.get("round") or "1").strip() or "1")
        except ValueError:
            _round0 = 1
        if _round0 <= 1 and _is_vague_action(text):
            log.info(f"[agent-office] rule-first vague action, ask back: {text!r}")
            _vague_ask = _resolve_voice_phrase(
                "say_vague_ask", phrases, cloud_cfg)
            _memory_add(text, "ask", _vague_ask, None, None, "ask")
            resp = Response(_vague_ask,
                            content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "ask"
            resp.headers["X-Agent-Step"] = ""
            return resp
        # 规则前置 2：祈使式问句直接判查询（0.2.70）——“帮我看看/查一下/
        # 让 X 查一下 + 进度类词”（如“帮我看看今天上午都完成了哪些事”）
        # 问的是自己活儿的进度/状态/数量，直接报多窗口小结，不调模型、
        # 不派发。查天气/搜餐馆/检查 bug 这类真任务不在进度词表里，规则
        # 不拦，放行走正常流程。位置在含糊动作规则之后：既没指明对象又
        # 问进度的句（如“帮我看一下那个做完了没有”），规则 1 先拦成反问。
        # 不限轮次：返回的是小结（done），不是反问，不会死循环（与
        # _is_progress_query 同理）。
        if _is_imperative_progress_query(text):
            summary = _progress_summary(
                no_tasks_text=lambda: _resolve_voice_phrase(
                    "say_no_tasks", phrases, cloud_cfg))
            log.info(f"[agent-office] imperative progress query: {summary!r}")
            _memory_add(text, "progress", summary, None, None, "done")
            resp = Response(summary, content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "done"
            return resp
        # 正则没命中、无任务标记：不管文本多长都问 LLM 兜底（0.2.50：
        # 24 字上限已拿掉——Whisper 听错的文本往往很长，带幻觉词、截断句，
        # 以前长文本直接下达，正好撞上盲目派发的路）。LLM 只认意图，不干活；
        # 判 progress 就报小结，判 task 就照旧走 ask_agent。
        # 已配通用云端 key 时走 _cloud_intent；未配时仍走 magpie 的
        # _classify_intent_llm（只在用户自己电脑上能用）。
        # 0.2.46：LLM 也拿不准（返回 None）时不再靠猜改走 ask_agent，
        # 而是直接开口反问，让用户自己确认（查所有任务进度 vs 给单窗口
        # 下具体任务），走连续对话。只问一次：round 由音箱脚本随请求发来
        # （ROUND 机制，phase=ask 即续轮）；第二轮仍拿不准就直接走
        # ask_agent，不再反问，避免死循环。桥是无状态的，第二轮的判断
        # 只看本轮文本。0.2.50：反问不设字数上限，长文本拿不准也反问。
        # 自我纠正例外（0.2.70）：带“不对/不是/反正”的句不走任务
        # 标记短路——句首动词可能已被用户自己改掉，进意图块由模型定。
        # 0.2.76：回答上一轮追问时也走大模型决策（上一轮是 ask 就算
        # 文本带任务标记也先判断——答清楚了没有，模型说了算），不然
        # 追问的回答带个“帮我”就直接硬派，信息不全也派不出去。
        _prev_was_ask = _last_memory_action() == "ask"
        _dispatch_confirm = ""
        if (not _has_task_marker(text) or _has_self_correction(text)
                or _prev_was_ask):
            # Personal agent 决策（0.2.75）：带记忆 + 人设，先问大模型
            # “派给 harness 还是直接回话”。云端优先（_cloud_agent_decide），
            # 云端失败/解析不出时走本地 Qwen3 同一套 JSON 决策；都失败
            # 才走旧的一词意图链（_cloud_intent → _local_qwen3_intent →
            # _classify_intent_llm，0.2.74 原逻辑，一字不动）。
            # 决策出 reply/progress 就直接回，不再往下走派发。
            # 0.2.76：决策出 ask 就直接问大模型现想的问题（带上下文，
            # 只问缺的那一点），最多连问 2 次；第 3 次还不明确就直接
            # 回一句、结束，不硬派。决策出 dispatch 且上一轮是追问时，
            # 派发前先带一句确认（“明白了，我去做”）。
            _cloud_intent_err = None
            _local_intent_err = None
            _decision = None
            _decision_reply = ""
            _decision_confirm = ""
            _decision_src = None
            if cloud_cfg is not None:
                _decision, _decision_reply, _decision_confirm = (
                    _cloud_agent_decide(text, cloud_cfg))
                _decision_src = "cloud-agent"
                if _decision is None:
                    _decision, _decision_reply, _decision_confirm = (
                        _local_agent_decide(text))
                    _decision_src = "local-agent"
            else:
                _decision, _decision_reply, _decision_confirm = (
                    _local_agent_decide(text))
                _decision_src = "local-agent"
            if _decision is not None:
                log.info(f"[agent-office] agent decide: {_decision!r} "
                         f"({_decision_src}) for {text!r}")
            if _decision == "reply":
                _memory_add(text, "reply", _decision_reply,
                            None, None, "done")
                resp = Response(_decision_reply,
                                content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "done"
                return resp
            if _decision == "progress":
                summary = _progress_summary(
                    no_tasks_text=lambda: _resolve_voice_phrase(
                        "say_no_tasks", phrases, cloud_cfg))
                log.info(f"[agent-office] progress query (agent decide): "
                         f"{summary!r}")
                _memory_add(text, "progress", summary, None, None, "done")
                resp = Response(summary, content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "done"
                return resp
            if _decision == "ask":
                if _consecutive_asks() >= 2:
                    # 连问 2 次还不明确：不再问、不硬派，直接回一句结束。
                    _stuck = "我还是没太明白，你换个说法再跟我说。"
                    log.info("[agent-office] ask twice, still unclear: "
                             f"give up politely for {text!r}")
                    _memory_add(text, "reply", _stuck, None, None, "done")
                    resp = Response(_stuck,
                                    content_type="text/plain; charset=utf-8")
                    resp.headers["X-Agent-Phase"] = "done"
                    return resp
                _q = _decision_reply or _resolve_voice_phrase(
                    "say_intent_ask", phrases, cloud_cfg)
                log.info(f"[agent-office] agent ask back: {_q!r} "
                         f"for {text!r}")
                _memory_add(text, "ask", _q, None, None, "ask")
                resp = Response(_q, content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "ask"
                resp.headers["X-Agent-Step"] = ""
                return resp
            if _decision == "dispatch":
                intent = "task"
                # 追问后才明确的派发才带确认；首轮直接派发不用确认。
                if _prev_was_ask and _decision_confirm:
                    _dispatch_confirm = _decision_confirm
            else:
                # 决策没出来：走旧的一词意图链（原逻辑不动）。
                if cloud_cfg is not None:
                    intent, _cloud_intent_err = _cloud_intent(text, cloud_cfg)
                    _intent_src = "cloud"
                    if intent is None:
                        intent, _local_intent_err = _local_qwen3_intent(text)
                        _intent_src = "local-qwen3"
                        if _local_intent_err:
                            log.info("[agent-office] local intent failed: "
                                     f"{_local_intent_err}")
                else:
                    intent, _local_intent_err = _local_qwen3_intent(text)
                    _intent_src = "local-qwen3"
                    if _local_intent_err:
                        log.info("[agent-office] local intent failed: "
                                 f"{_local_intent_err}")
                    if intent is None:
                        intent = _classify_intent_llm(text)
                        _intent_src = "magpie"
                log.info(f"[agent-office] intent: {intent!r} "
                         f"({_intent_src}) for {text!r}")
            if intent == "progress":
                summary = _progress_summary(
                    no_tasks_text=lambda: _resolve_voice_phrase(
                    "say_no_tasks", phrases, cloud_cfg))
                log.info(f"[agent-office] progress query (llm): {summary!r}")
                _memory_add(text, "progress", summary, None, None, "done")
                resp = Response(summary, content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "done"
                return resp
            try:
                _round = int((request.form.get("round") or "1").strip() or "1")
            except ValueError:
                _round = 1
            if _round >= 2 and any(k in text for k in
                                   ("进度", "進度", "查", "多少", "做完")):
                # 第二轮回答反问时：含 进度/查/多少/做完 就判查进度报小结。
                summary = _progress_summary(
                    no_tasks_text=lambda: _resolve_voice_phrase(
                    "say_no_tasks", phrases, cloud_cfg))
                log.info(f"[agent-office] progress query (round 2): {summary!r}")
                _memory_add(text, "progress", summary, None, None, "done")
                resp = Response(summary, content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "done"
                return resp
            if intent in (None, "ask") and _round <= 1:
                # 云端意图调用失败且是配置类原因（Key/地址/模型不对）：
                # 直接念原因，不再反问——反问只会让用户白跑多轮。
                if intent is None and _cloud_intent_err:
                    log.info("[agent-office] intent config error, "
                             f"speak reason: {_cloud_intent_err!r}")
                    _memory_add(text, "error", _cloud_intent_err,
                                None, None, "error")
                    resp = Response(_cloud_intent_err,
                                    content_type="text/plain; charset=utf-8")
                    resp.headers["X-Agent-Phase"] = "error"
                    return resp
                _ask = _resolve_voice_phrase(
                    "say_intent_ask", phrases, cloud_cfg)
                log.info(f"[agent-office] intent unclear, ask back: {text!r}")
                _memory_add(text, "ask", _ask, None, None, "ask")
                resp = Response(_ask, content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "ask"
                resp.headers["X-Agent-Step"] = ""
                return resp
        harness = (request.form.get("harness") or "").strip().lower() or None
        pin_sid = (request.form.get("session_id") or "").strip() or None
        # _round 上面只在“无任务标记才走决策”的分支里算过：带任务标记
        # 的句会跳过那个分支，这里再算一次（同一表单字段），免得
        # _round 没绑定就走到下面的上限判断（0.2.79 台架抓到的 bug）。
        try:
            _round = int((request.form.get("round") or "1").strip() or "1")
        except ValueError:
            _round = 1
        # 没指定目标窗口，先提醒、不执行（0.2.69）：没点 🎯 就不再默认
        # 走 Claude Code 固定语音会话。进度查询在上面已经回了，不受影响；
        # 意图反问也不执行，同样不受影响——只拦真正要派发任务的指令。
        # 0.2.79：没目标时原来回 phase=ask，脚本就再录一轮续问，最多
        # 6 轮——用户不点目标就反覆问同一句，每轮还各闪一次终端窗口
        # （ASR 子进程）。目标得用户去插件里点，说话重试变不出来，
        # 所以只问两轮：第 3 轮起明确告知、回 phase=done 结束本轮，
        # 不再续问、不再弹窗口。选好目标再叫我，是新的一轮。
        if not _has_voice_target(harness, pin_sid):
            if _round >= 3:
                log.info("[agent-office] voice no target: "
                         "asked twice, give up clearly")
                _no_target_final = ("还是没有选目标窗口。请先在插件里点 "
                                    "🎯 选一个目标窗口，选好再叫我。")
                _memory_add(text, "reply", _no_target_final,
                            None, None, "done")
                resp = Response(_no_target_final,
                                content_type="text/plain; charset=utf-8")
                resp.headers["X-Agent-Phase"] = "done"
                resp.headers["X-Agent-Step"] = ""
                return resp
            log.info("[agent-office] voice no target: remind to pick one")
            _no_target = _resolve_voice_phrase(
                "say_no_target", phrases, cloud_cfg)
            _memory_add(text, "ask", _no_target, None, None, "ask")
            resp = Response(_no_target,
                            content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "ask"
            resp.headers["X-Agent-Step"] = ""
            return resp
        try:
            r = ask_agent(text, harness=harness, session_id=pin_sid)
        except Exception as e:
            log.exception("[agent-office] agent call failed")
            _agent_err = (f"桥这边出了问题（{e.__class__.__name__}），"
                          "请重启电脑上的 Agent Office 再试。")
            _memory_add(text, "error", _agent_err,
                        harness, pin_sid, "error")
            resp = Response(_agent_err,
                            content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "error"
            return resp
        if not r["ok"]:
            log.info(f"[agent-office] agent error: {r['error']!r}")
            # 报错也带上是谁出的错（0.2.69）：用户一听就知道是哪个
            # harness 没接住，不用再猜。报错本身已带 harness 名时不重复加。
            err_spoken = _prefix_harness_name(r["error"], r.get("harness"))
            _memory_add(text, "error", err_spoken, r.get("harness"),
                        r.get("session_id"), "error")
            resp = Response(err_spoken, content_type="text/plain; charset=utf-8")
            resp.headers["X-Agent-Phase"] = "error"
            if r.get("session_id"):
                resp.headers["X-Session-Id"] = r["session_id"]
            if r.get("harness"):
                resp.headers["X-Agent-Harness"] = r["harness"]
            return resp
        log.info(f"[agent-office] agent harness={r.get('harness')} "
                 f"phase={r['phase']} step={r['step']!r} "
                 f"cost={r.get('cost_usd')} reply={r['reply']!r}")
        _note_voice_spoken(r["session_id"], r["phase"])
        # 语音回覆带上 harness 名（0.2.69）：“Claude Code：已创建……”，
        # 用户一听就知道是谁干的活。agent 自己的自然回覆一字不改，
        # 只在前面加名字——确认 + 结果仍由 agent 现想现说，桥不再插
        # 任何固定应答词。
        spoken = _prefix_harness_name(r["reply"], r.get("harness"))
        # 0.2.76：追问后才明确的派发，先带一句确认再报结果
        # （“明白了，我去做。Claude Code：已创建……”）。
        if _dispatch_confirm:
            spoken = _dispatch_confirm + " " + spoken
        # 0.2.76：汇报完留会话——harness 做完了（phase=done）才跟进，
        # 问一句“还有什么要做的吗？”、回 phase=followup，脚本再录一轮，
        # 用户接话不用重新唤醒；harness 还在问（phase=ask）时不跟进，
        # 按原来的 ask 走。去重仍按 harness 自己的 phase 记（上面那行），
        # 不受 followup 影响。
        _resp_phase = r["phase"]
        if r["phase"] == "done":
            spoken = spoken + " " + _followup_line(cloud_cfg)
            _resp_phase = "followup"
        _memory_add(text, "dispatch", spoken, r.get("harness"),
                    r.get("session_id"), _resp_phase)
        resp = Response(spoken, content_type="text/plain; charset=utf-8")
        resp.headers["X-Agent-Phase"] = _resp_phase
        resp.headers["X-Session-Id"] = r["session_id"] or ""
        resp.headers["X-Agent-Step"] = r["step"] or ""
        resp.headers["X-Agent-Harness"] = r.get("harness") or ""
        if r.get("cost_usd") is not None:
            resp.headers["X-Cost-Usd"] = str(r["cost_usd"])
        return resp
    except Exception as e:
        # 兜底：/voice 里任何没接住的异常（进度小结、意图分类、会话
        # 解析……）都回一句纯文字 + error 状态，不让 Flask 回 HTML 500
        # ——音箱脚本的 curl 拿到 HTML 就解析不了，动作直接卡死。
        log.exception("[agent-office] voice failed")
        resp = Response(f"桥这边出了问题（{e.__class__.__name__}），"
                        "请重启电脑上的 Agent Office 再试。",
                        content_type="text/plain; charset=utf-8")
        resp.headers["X-Agent-Phase"] = "error"
        return resp
    finally:
        # 锁一定要放掉（不放下一句语音永远报“正忙”），删临时文件失败
        # 也不能把异常抛出来盖掉正常回覆。
        try:
            _voice_lock.release()
        except Exception:
            pass
        try:
            os.unlink(tmp.name)
        except Exception:
            pass


@app.route("/status", methods=["GET"])
def status():
    """当前会话的状态（JSON），供轮询/排错。"""
    h, sid = _current_voice()
    sid = _get_target() or sid
    if sid:
        h = _harness_for_session(sid) or h
    state = read_session(h, sid) if sid else {}
    return jsonify({"ok": True, "session_id": sid, "harness": h,
                    "target_session_id": _get_target(),
                    "phase": state.get("phase", ""),
                    "step": state.get("step", ""),
                    "pending_ask": state.get("pending_ask", ""),
                    "reply": state.get("reply", ""),
                    "error": state.get("error", ""),
                    "pending": _pending.qsize(),
                    "claude_bin": CLAUDE_BIN})


@app.route("/target", methods=["GET", "POST"])
def target():
    """语音目标窗口：插件里点定。GET 查当前目标，POST {"session_id": ...}
    设目标（空串/缺失 = 清掉，语音回落到固定会话）。"""
    if request.method == "GET":
        return jsonify({"ok": True, "session_id": _get_target()})
    body = request.get_json(silent=True) or {}
    sid = (body.get("session_id") or "").strip() or None
    # 先校验再落盘：拒绝的请求不能把内存里的目标也改掉。
    project = None
    if sid:
        try:
            for s in list_all_sessions():
                if s.get("session_id") == sid:
                    project = s.get("project")
                    # 只能播报的 harness 接不到语音任务、也不会回写，
                    # 设为目标只会让用户误点、任务到时被回绝——直接拒绝。
                    # 插件已按 can_target 隐藏 🎯，这里是防直接调接口的兜底。
                    # 认不出 harness 的 sid 不拦（保持旧行为，下达时再判）。
                    hdef = HARNESS_DEFS.get(s.get("agent") or "")
                    if hdef and not hdef.get("can_dispatch"):
                        return jsonify({"ok": False,
                                        "error": f"{hdef.get('label', s.get('agent'))}只能播报、不能接语音任务，不能设为语音目标。"}), 400
                    break
        except Exception:
            pass
    _target["session_id"] = sid
    _target["project"] = project
    _save_target()
    return jsonify({"ok": True, "session_id": sid,
                    "project": _target.get("project")})


@app.route("/session", methods=["GET"])
def get_session():
    h, sid = _current_voice()
    return jsonify({"ok": True, "session_id": sid, "harness": h})


@app.route("/session/reset", methods=["POST"])
def reset_session():
    """忘掉当前会话号，下次语音开新会话。"""
    with _session_lock:
        _session["claude_session_id"] = None
        _session["session_id"] = None
    _save_session()
    return jsonify({"ok": True, "session_id": None})


@app.route("/enqueue", methods=["POST"])
def enqueue():
    """排队一条待播报消息：POST {"text": "..."}。"""
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"ok": False, "error": "内容是空的，请重新再试一次"}), 400
    # 队列上限 10 条：满了丢最旧的——但不能静默丢：回包里写明
    # dropped_oldest，让调用方知道旧的那条没了；persisted 写明磁盘
    # 写上没有，没写上时这条只在内存里，桥重启会丢。
    # 放 + 写盘同一把锁里做完：不然并发入队时写盘会交错、磁盘落后内存。
    with _pending_lock:
        dropped = _pending_put_capped({"text": text, "sid": "", "phase": ""}, False)
        persisted = _save_pending()
    return jsonify({"ok": True, "queued": _pending.qsize(),
                    "dropped_oldest": dropped, "persisted": persisted})


@app.route("/pending", methods=["GET"])
def pending():
    """列出并清空待播报消息（JSON）。取 + 写盘同一把锁里做完，
    免得并发写盘交错、磁盘里又出现已取走的消息（重启会重念）。
    agent 刚用语音念过的同一轮（_is_voice_echo）直接丢掉，不返回：
    同一任务语音回覆念过就不再播报，只有没 agent 播报的才报进度。"""
    with _pending_lock:
        msgs = []
        drained = False
        while True:
            try:
                item = _pending.get_nowait()
            except queue.Empty:
                break
            drained = True
            text = item.get("text", "") if isinstance(item, dict) else item
            sid = item.get("sid", "") if isinstance(item, dict) else ""
            phase = item.get("phase", "") if isinstance(item, dict) else ""
            if sid and _is_voice_echo(sid, phase):
                continue
            if isinstance(text, str) and text:
                msgs.append(text)
        if drained:
            _save_pending()
    return jsonify({"ok": True, "messages": msgs})


@app.route("/pending/one", methods=["GET"])
def pending_one():
    """取一条待播报消息（纯文字；空时 204）。音箱轮询用，拿到后自己念。
    取走即删：先从内存队里拿出来，再把新队列写盘——写盘失败时必须把
    这条放回队首、回 503 让音箱下轮再取。以前是取完不管写盘成败：
    写盘失败时磁盘文件里还留着这条，桥一重启就重念一遍（重复播报）。
    取 + 写盘同一把锁里做完：不然并发写盘会把已取走的消息又写回去。
    agent 刚用语音念过的同一轮（_is_voice_echo）直接丢掉、取下一条，
    不返回：同一任务语音回覆念过就不再播报，只有没 agent 播报的才报进度。"""
    with _pending_lock:
        text = None
        item = None
        while True:
            try:
                item = _pending.get_nowait()
            except queue.Empty:
                break
            sid = item.get("sid", "") if isinstance(item, dict) else ""
            phase = item.get("phase", "") if isinstance(item, dict) else ""
            t = item.get("text", "") if isinstance(item, dict) else item
            if sid and _is_voice_echo(sid, phase):
                log.info(f"[agent-office] drop voice echo broadcast: {t!r}")
                continue
            text = t
            break
        if text is None:
            # 队空了（或只剩回声，已丢掉）：写盘，别让磁盘里的回声
            # 桥一重启又复活重念。
            _save_pending()
            return "", 204
        if not isinstance(text, str) or not text:
            _save_pending()
            return "", 204
        if not _save_pending():
            # 磁盘还是旧的（含这条）：放回队首，下轮再取，不丢、不重复。
            try:
                with _pending.mutex:
                    _pending.queue.appendleft(item)
                    _pending.not_empty.notify()
            except Exception:
                pass
            return jsonify({"ok": False,
                            "error": "播报暂时取不出来，稍后会自动再取。"}), 503
    log.info(f"[agent-office] proactive: {text!r}")
    return Response(text, content_type="text/plain; charset=utf-8")


@app.route("/sessions", methods=["GET"])
def sessions():
    """本机所有 Claude 会话的状态（仪表盘用）：最近 48 小时有活动的，
    每 2 秒刷新。"""
    return jsonify({"ok": True, "sessions": list_all_sessions()})


@app.route("/memory", methods=["GET"])
def memory():
    """最近语音对话轮次（插件 Personal Agent 对话框用）：只读，
    直接回内存里最近 10 轮（用户说了什么、桥回了什么、派给哪个
    harness、什么状态）。不记 key、不记配置、不写盘。"""
    try:
        with _MEMORY_LOCK:
            rounds = [dict(r) for r in (_memory.get("rounds") or [])]
    except Exception:
        rounds = []
    return jsonify({"ok": True, "rounds": rounds})


@app.route("/muted", methods=["GET"])
def get_muted():
    """已静音的会话号列表。"""
    with _muted_lock:
        ids = sorted(_muted)
    return jsonify({"ok": True, "muted": ids})


@app.route("/muted", methods=["POST"])
def set_muted():
    """静音/恢复一个会话：{"session_id": "...", "muted": true/false}。"""
    body = request.get_json(silent=True) or {}
    sid = str(body.get("session_id") or "").strip()
    if not sid:
        return jsonify({"ok": False, "error": "没有收到会话号，请重新再试一次"}), 400
    muted = bool(body.get("muted"))
    with _muted_lock:
        if muted:
            _muted.add(sid)
        else:
            _muted.discard(sid)
        ids = sorted(_muted)
    _save_muted()
    return jsonify({"ok": True, "muted": ids})


@app.route("/health", methods=["GET"])
def health():
    h, sid = _current_voice()
    state = read_session(h, sid) if sid else {}
    return jsonify({"ok": True, "version": __version__,
                    "lan_ip": lan_ip(),
                    "claude": shutil.which("claude") is not None,
                    "harness": h,
                    "harnesses": {name: harness_available(name)
                                  for name in HARNESS_DEFS},
                    "session_id": sid, "phase": state.get("phase", ""),
                    "pending": _pending.qsize()})


@app.route("/harness", methods=["GET"])
def harness():
    """各 harness 的可用情况（插件/排错用）：名字、模式、是否可用、备注。
    每项标 can_dispatch（能接语音下达）/ can_broadcast（能读会话报进度）
    / verified（是否真机验证过）。只播报的 harness 也在表里（下达会被
    明确回绝，不静默换一个）。
    选哪个 harness 由用户定（环境变量 AGENT_HARNESS 或每次 /voice 传
    harness 字段），桥不替客户选。verified=False 是“接口已接、未在真机验证”。"""
    items = []
    for name, hdef in HARNESS_DEFS.items():
        items.append({"name": name, "label": hdef["label"],
                      "mode": hdef["mode"],
                      "available": harness_available(name),
                      "can_dispatch": bool(hdef.get("can_dispatch")),
                      "can_broadcast": bool(hdef.get("can_broadcast")),
                      "bin": hdef.get("bin") or "",
                      "serve_url": hdef.get("serve_url") or "",
                      "roots": [str(r) for r in hdef.get("roots", [])],
                      "note": hdef.get("note") or "",
                      "verified": bool(hdef.get("verified"))})
    return jsonify({"ok": True, "default": AGENT_HARNESS, "harnesses": items})


_CLOUD_MODELS_TIMEOUT = 15  # 调服务商 /models 列表的超时（秒）：列表调用
# 应该几秒就回，15 秒还没回就是服务商有问题，不让脚本的动作一直等。
_CLOUD_NO_AUDIO_MODELS_ERROR = (
    "这家服务商没有能听语音的模型，云端识别用不了（固定 qwen3.8-omni-flash）；"
    "意图判断仍可用下拉里的模型。想用云端识别，请换一家服务商地址，再点一次检测。")


@app.route("/cloud_models", methods=["GET"])
def cloud_models():
    """拉取服务商的模型列表，挑出其中能听语音的（0.2.65 改法：
    插件 UI 与音箱 Web88 的“检测可用模型”按钮都调它，key 和地址
    用请求头 X-Cloud-Api-Key / X-Cloud-Base-Url 传，不放 URL 里，
    免得进日志）：优先用请求头里的 key+base_url（并记进
    _LAST_FORM_CLOUD_CFG，下次不用再传）；没有就用最近一次 /voice
    请求里 Web88 表单发来的（内存），再没有就用 data/cloud_asr.json
    里的。只调一次服务商 /models 拿列表（免费，不花 token），再把
    _CLOUD_KNOWN_AUDIO_MODELS 名单里有的挑出来放进 audio_models——
    绝不发音频去试（0.2.62 的静音探测已删：它在 a6api.vip 上把唯一
    能听的 qwen3.8-omni-flash 测超时了，181 个测出 0 个）。安全网：
    用户已保存的模型与缺省模型即使不在名单里，只要服务商列表里有，
    也列进 audio_models。名单外的模型用户仍可在 Web88 下拉里选，
    真说话时桥直接拿它转写，检测不拦路。同时保留 models 全列表、
    default、saved。绝不返回 key。失败返回空列表与原因。"""
    global _LAST_FORM_CLOUD_CFG
    try:
        return _cloud_models_impl()
    except Exception as e:
        # 兜底：这里任何没接住的异常都回 JSON，不让 Flask 回 HTML 500
        # ——音箱脚本的 curl 拿到 HTML 就解析不了，动作直接卡死。
        log.exception("[agent-office] cloud_models failed")
        return jsonify({"ok": False, "models": [], "audio_models": [],
                        "details": {},
                        "default": _CLOUD_ASR_DEFAULT_MODEL,
                        "saved": _saved_asr_model(),
                        "error": f"桥这边出了问题（{e.__class__.__name__}），"
                                 "请重启电脑上的 Agent Office 再试。"})


def _cloud_models_impl():
    """GET /cloud_models 的本体（拆出来是为了让外层 try/except 兜底；
    绝不发音频去试，检测全程只调一次服务商 /models，不调
    /chat/completions，不花 token）。"""
    global _LAST_FORM_CLOUD_CFG
    _hdr_key = (request.headers.get("X-Cloud-Api-Key") or "").strip()
    _hdr_base = (request.headers.get("X-Cloud-Base-Url") or "").strip().rstrip("/")
    if bool(_hdr_key) != bool(_hdr_base):
        # 只填了一半：不能拿旧的 key 配新的地址（或反过来）去调，
        # 那样只会报一个让人摸不着头脑的 key 不对。
        _err = "云端 Key 或地址只填了一半，请在 Web88 里把云端 Key 和云端地址都填好"
        log.info(f"[agent-office] cloud models failed: {_err}")
        return jsonify({"ok": False, "models": [], "audio_models": [],
                        "details": {},
                        "default": _CLOUD_ASR_DEFAULT_MODEL,
                        "saved": _saved_asr_model(), "error": _err})
    if _hdr_key and _hdr_base:
        _LAST_FORM_CLOUD_CFG = {"api_key": _hdr_key, "base_url": _hdr_base}
        cfg = _LAST_FORM_CLOUD_CFG
    else:
        cfg = _LAST_FORM_CLOUD_CFG or _load_cloud_asr()
    saved = _saved_asr_model()
    if cfg is None:
        return jsonify({"ok": False, "models": [], "audio_models": [],
                        "details": {},
                        "default": _CLOUD_ASR_DEFAULT_MODEL,
                        "saved": saved,
                        "error": "未配云端 key：请先在 Web88 里填云端 Key "
                                 "和云端地址"})
    req = urllib.request.Request(
        _api_url(cfg["base_url"], "/models"),
        headers={"Authorization": "Bearer " + cfg["api_key"]})
    try:
        with urllib.request.urlopen(
                req, timeout=_CLOUD_MODELS_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("provider returned non-object")
        _rows = data.get("data")
        if _rows is not None and not isinstance(_rows, list):
            raise ValueError("provider data is not a list")
    except Exception as e:
        # 401/404/超时/连不上各是一句大白话（见 _cloud_fail_reason）；
        # 服务商回了 HTML/空串/看不懂的 JSON 时是解析失败，也单独说。
        if isinstance(e, (ValueError, json.JSONDecodeError)):
            err = "服务商返回的内容看不懂，请检查 Web88 里填的云端地址"
        else:
            err = _cloud_fail_reason(e)
        log.info(f"[agent-office] cloud models failed: {err}")
        return jsonify({"ok": False, "models": [], "audio_models": [],
                        "details": {},
                        "default": _CLOUD_ASR_DEFAULT_MODEL,
                        "saved": saved, "error": err})
    ids = []
    for m in data.get("data") or []:
        if isinstance(m, dict) and m.get("id"):
            ids.append(str(m["id"]))
    # 只做名单交集，不发音频：按名单顺序挑出服务商列表里有的
    # （名字不区分大小写、精确匹配，返回服务商原样写的名字）。
    _by_lower = {}
    for _m in ids:
        _by_lower.setdefault(_m.lower(), _m)
    audio_models = []
    details = {}
    for _known in _CLOUD_KNOWN_AUDIO_MODELS:
        _hit = _by_lower.get(_known.lower())
        if _hit and _hit not in audio_models:
            audio_models.append(_hit)
            details[_hit] = "在已知支持语音的名单里"
    # 安全网：用户已保存的模型与缺省模型即使不在名单里，只要
    # 服务商列表里有，也列出来（可能就是用户验证过能听的）。
    for _extra, _note in (
            (saved, "已保存的模型，在服务商列表里"),
            (_CLOUD_ASR_DEFAULT_MODEL, "默认模型，在服务商列表里")):
        if _extra:
            _hit = _by_lower.get(str(_extra).lower())
            if _hit and _hit not in audio_models:
                audio_models.append(_hit)
                details[_hit] = _note
    llm_models = [m for m in ids if m not in audio_models]
    log.info(f"[agent-office] cloud models: {len(ids)} listed, "
             f"{len(audio_models)} support audio")
    if not audio_models:
        # 列表拉到了，但里面没有名单上的能听模型：error 必须是一句
        # 完整的大白话（不能只写“未检测到”，用户不知道下一步干什么），
        # models 全列表照常返回，方便用户在下拉里选。
        return jsonify({"ok": False, "models": ids,
                        "audio_models": [], "llm_models": llm_models,
                        "details": details,
                        "default": _CLOUD_ASR_DEFAULT_MODEL,
                        "saved": saved, "saved_intent_model": _saved_intent_model(),
                        "error": _CLOUD_NO_AUDIO_MODELS_ERROR})
    return jsonify({"ok": True, "models": ids,
                    "audio_models": audio_models, "llm_models": llm_models,
                    "details": details,
                    "default": _CLOUD_ASR_DEFAULT_MODEL,
                    "saved": saved, "saved_intent_model": _saved_intent_model(),
                    "error": ""})


@app.route("/cloud_model", methods=["POST"])
def cloud_model():
    """保存用户在插件 UI 里选的云端语音识别模型到 data/cloud_asr.json
    的 asr_model 字段（保留文件里已有的 key/base_url，
    没有文件就新建一个只含 asr_model 的）。下次 /voice 请求就用它，
    不用重启桥。只存模型名，不存 key。"""
    data = request.get_json(silent=True) or {}
    model = (data.get("asr_model") or "").strip()
    llm = (data.get("intent_model") or data.get("llm_model") or "").strip()
    if not model and not llm:
        return jsonify({"ok": False, "error": "没有收到模型名，请重新选一次"}), 400
    try:
        cfg = json.loads(CLOUD_ASR_FILE.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    if model:
        cfg["asr_model"] = model
    if llm:
        cfg["intent_model"] = llm
    try:
        CLOUD_ASR_FILE.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2),
            encoding="utf-8")
    except Exception:
        log.exception("[agent-office] cloud model save failed")
        return jsonify({"ok": False, "error": "保存失败，电脑磁盘写不进配置，请检查电脑磁盘空间，仍不行请重启电脑上的 Agent Office。"}), 500
    log.info(f"[agent-office] cloud model saved: asr={model!r} llm={llm!r}")
    return jsonify({"ok": True, "asr_model": model, "intent_model": llm})


if __name__ == "__main__":
    ip = lan_ip()
    log.info(f"[agent-office] LibreVox Agent Office {__version__} 启动，"
             f"桥接地址 http://{ip or '本机IP'}:8090")
    start_broadcast_thread()
    # 本地意图模型：后台起 llama-server，不堵 8090（0.2.70）。
    # 模型/程序缺失时只记一行原因、不起 server，桥照常启动。
    try:
        atexit.register(_llm_server_stop)
    except Exception:
        pass
    try:
        def _sig_stop(signum, frame):
            _llm_server_stop()
            raise SystemExit(0)
        signal.signal(signal.SIGINT, _sig_stop)
        signal.signal(signal.SIGTERM, _sig_stop)
    except Exception:
        pass
    _llm_server_start_async()
    from waitress import serve
    # 线程数 8（默认只有 4）：/cloud_models 一次最多等 15 秒，4 个线程
    # 全被慢请求占住时，第 5 个请求要排队等；8 个够检测、语音、播报
    # 轮询同时跑，又不至于线程太多把内存吃光。
    serve(app, host="0.0.0.0", port=8090, threads=8)
