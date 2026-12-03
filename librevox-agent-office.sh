#!/bin/sh
# LX06-AUDIO-MODE: cloud-e2e
# LX06-LOCALWAKEUP: on
# LX06-LOCAL-ADMISSION: epoch-v1
# LX06-OFFICIALWAKEUP: on
# 小爱通道唤醒词=小黑出来,叫小黑干活
# LX06-SETTINGS: official_wake
# LX06-RUN: root
# LX06-RESIDENT: on
# LX06-SESSION-MANAGED: on
# LibreVox Agent Office：唤醒小爱后说通道词（如“小黑出来”），对音箱说话，
# 电脑上的 Claude Code 接到后处理，音箱用官方 TTS（mibrain）念出回答。
# 桥接跑在局域网电脑上（Windows/Mac），本地 ASR 转文字、云端大模型判意图，
# 不走中央服务器。
# 每轮：录音 -> POST /voice -> 官方 TTS 念回答。agent 问问题时（phase=ask）
# 或汇报完留会话时（phase=followup，0.2.80），再录一轮用户回答续接，
# 最多 6 轮（7 分钟总保护还在）。
# 0.2.84：录音时灯环亮红橙色（L=9）、录完就灭；只在有官方控灯入口
# （/bin/show_led）的机器上亮，没有就静默跳过，绝不影响录音本身。
# 本文件同时是常驻播报监听：无参数或带 --listener 运行时进入监听模式，
# 后台每 5 秒取桥上待播报、桌面任务一做完音箱就念，不用等用户喊醒。
# 开机自启靠 webd 的常驻名单（/data/lx06/keeper/resident → /data/init.sh
# 托管块 → keeper 在开机时以无参数拉起本脚本）；本脚本每次跑语音或进监听
# 时都会把自己登记进名单（ensure_resident），传一个脚本就够了。
# 注意：# LX06-RESIDENT: on 只是 Web88 的显示标记，不启动任何进程；
# 真正的开机拉起靠常驻名单 + init.sh 托管块（见 ensure_resident）。
# LX06-EXTENSION-BEGIN
# {"version":1,"title":"LibreVox Agent Office","description":"对音箱说一句话，电脑上的 agent 接到后处理，音箱开口汇报结果。桥接地址填电脑的局域网地址。说完任务后说一声结束词（如“说完了”），音箱就知道你说完了。已保存的配置都会照实显示出来；云端 Key 只显示 •••• 加末 4 位，看得到存的是哪个 Key，完整 Key 不会显示出来。","load":"load","fields":[{"name":"bridge_url","env":"AGENT_BRIDGE_URL","label":"桥接地址（电脑上 Agent Office 的地址）","type":"text","placeholder":"http://电脑的局域网IP:8090，照电脑上 Agent Office 窗口里显示的地址填；填错了音箱就连不上电脑","maxBytes":128},{"name":"rec_secs","env":"AGENT_REC_SECS","label":"最长录音时长（秒，留空=不限；两项都留空时默认限 120 秒）","type":"number","min":0,"format":"integer","placeholder":"留空=不限，停录仍按静音那栏走"},{"name":"silence_secs","env":"AGENT_SILENCE_SECS","label":"静音停录秒数（秒，留空=不停；两项都留空时默认 3 秒）","type":"number","min":0,"format":"integer","default":"3","placeholder":"说完后静默几秒停录"},{"name":"end_word","env":"AGENT_END_WORD","label":"结束词（说完任务后说这个词，音箱就停录）","type":"text","format":"words","default":"说完了","maxBytes":32,"placeholder":"留空=用“说完了”"},{"name":"listen_only","env":"AGENT_LISTEN_ONLY","label":"只听回报，不录音（勾上后只念电脑上做完的任务回报，不录你的话）","type":"checkbox","default":"false"},{"name":"official_wake","label":"小爱通道词（对小爱说这个词叫出小黑；留空=关闭）","type":"text","format":"aliases","default":"小黑出来,叫小黑干活","maxBytes":240,"placeholder":"多个词用逗号隔开，例如：小黑出来,叫小黑干活"},{"name":"cloud_api_key","env":"AGENT_CLOUD_API_KEY","label":"云端 Key（已保存会显示为 ••••••）","type":"password","placeholder":"有 •••••• 表示已保存；填新 Key 替换，留空保留原值；从未存过时留空=全部走本地","maxBytes":256},{"name":"cloud_base_url","env":"AGENT_CLOUD_BASE_URL","label":"云端地址（发 Key 那家服务商的网址，有 Key 才填）","type":"text","placeholder":"填发 Key 那家服务商给你的地址，别填别家的；没 Key 就留空","maxBytes":128},{"name":"cloud_llm_model_pick","env":"AGENT_CLOUD_LLM_MODEL_PICK","label":"大模型（听懂你要做什么、选哪个窗口干活；先点“检测可用模型”再选）","type":"select","dynamic":true,"default":"deepseek-flash","options":["deepseek-flash"],"maxBytes":128},{"name":"asr_hotwords","env":"AGENT_ASR_HOTWORDS","label":"语音热词（容易听错的名字、人名、产品名，逗号分隔）","type":"text","default":"云端,克劳德,Claude Code,豆包,小智,Codex,GPT","maxBytes":512,"placeholder":"一次别加太多，词越多越容易在相近词里挑错；留空=不用热词"},{"name":"say_no_progress","env":"AGENT_SAY_NO_PROGRESS","label":"只听回报、没有新进展时说的话","type":"text","default":"暂时没有新的进展。","maxBytes":256,"placeholder":"留空=不说，保持安静"},{"name":"say_please_speak","env":"AGENT_SAY_PLEASE_SPEAK","label":"每轮录音前提示说的话","type":"text","default":"请讲","maxBytes":256,"placeholder":"留空=不说，直接录音"},{"name":"say_bridge_vague_ask","env":"AGENT_SAY_BRIDGE_VAGUE_ASK","label":"话没说明白时反问的话","type":"text","default":"你说的那个是指什么？能再说具体一点吗？","maxBytes":256,"placeholder":"留空=让智能体现场说一句"},{"name":"say_bridge_intent_ask","env":"AGENT_SAY_BRIDGE_INTENT_ASK","label":"分不清查进度还是做事时反问的话","type":"text","default":"你是想查所有任务的进度，还是要我帮你做一件具体的事？","maxBytes":256,"placeholder":"留空=让智能体现场说一句"},{"name":"say_bridge_no_target","env":"AGENT_SAY_BRIDGE_NO_TARGET","label":"没选目标窗口时提醒的话","type":"text","default":"请先在插件里点 🎯 选一个目标窗口，选好再跟我说要做什么。","maxBytes":256,"placeholder":"留空=让智能体现场说一句"},{"name":"say_bridge_no_tasks","env":"AGENT_SAY_BRIDGE_NO_TASKS","label":"查进度、一个任务都没有时说的话","type":"text","default":"现在没有正在跑的任务。","maxBytes":256,"placeholder":"留空=让智能体现场说一句"}],"actions":[{"id":"load","label":"读取配置","fields":[]},{"id":"save","label":"保存","fields":["bridge_url","rec_secs","silence_secs","end_word","listen_only","official_wake","cloud_api_key","cloud_base_url","cloud_llm_model_pick","asr_hotwords","say_no_progress","say_please_speak","say_bridge_vague_ask","say_bridge_intent_ask","say_bridge_no_target","say_bridge_no_tasks"]},{"id":"detect_models","label":"检测可用模型","fields":["bridge_url","cloud_api_key","cloud_base_url"]}]}
# LX06-EXTENSION-END
# LX06-RELEASE: LibreVox-Agent-Office-0.2.88

# 注意：这里故意不用 set -u。常驻脚本绝不能因为一个没设的变量就整个退出
# （之前 --web-action 与 --agent-run 里就有这种死法：trap 展开未设变量
# 直接退 2，还留下一个清不掉的 busy 锁）。空变量在各处都按“没填”处理。
umask 077
SETTINGS=/usr/lib/lx06/script-settings
BASE=/data/lx06/agent-office
LOG=/data/lx06/logs/agent-office.log
logfile=$LOG
LOCK=/tmp/agent-office-busy.lock
# 监听模式的路径（与旧的 librevox-broadcast-listener.sh 完全一致，
# 日志仍单独写 broadcast-listener.log，不和 agent-office.log 混在一起）。
LIS_LOG=/data/lx06/logs/broadcast-listener.log
LIS_URL_FILE=/data/lx06/agent-office/bridge_url
LIS_PIDFILE=/tmp/broadcast-listener.pid
LIS_FOUND=/tmp/bridge-found.txt

# 日志轮转（0.2.88）：照小智 xz_watch.sh 的做法，agent-office.log 超 60000
# 字节就 mv 成 .1 再写新行（只留一份旧日志）；wc/mv 都是现成的，不引新依赖。
# 变量叫 _log_s，不跟别处共用 _s 的函数抢名字。
log() { mkdir -p /data/lx06/logs; _log_s=$(wc -c 2>/dev/null < "$LOG"); case "$_log_s" in ''|*[!0-9]*) _log_s=0;; esac; [ "$_log_s" -gt 60000 ] && mv -f "$LOG" "$LOG.1"; echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
# 录音文件上限：keeper 给每个 job 设 RLIMIT_FSIZE=262144（256KB），录音 8.2 秒就截断。
# 脚本以 root 运行，keeper 未删权限，可自己把上限提到 1MB（约 33 秒）。
# （2026-12-02 chong 定：先测安静环境；VAD/推流等有真实需求再做。）
log "ulimit -f before: $(ulimit -f)"
ulimit -f 2048 2>/dev/null || log "ulimit -f raise failed"
log "ulimit -f after: $(ulimit -f)"

# 只取地址里的“主机:端口”打日志，绝不打全地址（key 不在 URL 里，但也不打）。
_url_host() {
    printf '%s' "${1:-}" | sed 's|^[a-zA-Z][a-zA-Z0-9+.-]*://||; s|/.*$||' | head -c 64
}

# 音箱管家（keeper）是不是锁死了。只在“确实锁死”时返回 0；
# 查不到、没权限、格式不对都当没锁（不误报、不挡正常路）。
# 依据：keeper 状态文件里有 safe_mode=1，lx06-keeper status 也这样印。
keeper_locked() {
    if [ -f /data/lx06/keeper/state ]; then
        if grep -Eq 'safe_mode"?[=:][[:space:]]*1([^0-9]|$)' /data/lx06/keeper/state 2>/dev/null; then
            return 0
        fi
    fi
    if command -v lx06-keeper >/dev/null 2>&1; then
        if lx06-keeper status 2>/dev/null | grep -Eq 'safe_mode"?[=:][[:space:]]*1([^0-9]|$)'; then
            return 0
        fi
    fi
    return 1
}

# 录音提示灯（0.2.84）：录音时灯环亮、录完就灭，让用户一眼就知道麦
# 到底有没有在录。只走官方控灯入口 /bin/show_led、/bin/shut_led
# （调 ledd 的 ubus 接口，ledd 自己管灯的当前图案与恢复），不直接写
# sysfs、不抢灯的控制权；没有 show_led 的机器上静默跳过。
# 颜色：L=9 是灯环 12 颗全亮的红橙色（255,18,0，静态单帧），跟官方
# 小爱听的白弧（L=1）、想的白呼吸（L=2）、麦克风静音的粉（L=7）都
# 分得开；系统里没有任何组件在用 L=9，need_store=0（跟唤醒灯一样是
# 瞬态，不留在 ledd 的 stored 列表里），shut 后 ledd 自动恢复之前的灯态。
# _LED_ON 是状态旗：灭灯只在亮过时调一次，trap 里重复灭灯也不多调 ubus。
LED_SHOW=9
_LED_ON=0
led_on() {
    [ "$_LED_ON" = "1" ] && return 0
    command -v show_led >/dev/null 2>&1 || return 0
    show_led "$LED_SHOW" >/dev/null 2>&1 || true
    _LED_ON=1
    log '录音灯亮（L=9 红橙色）'
}
led_off() {
    [ "$_LED_ON" = "1" ] || return 0
    _LED_ON=0
    command -v shut_led >/dev/null 2>&1 || return 0
    shut_led "$LED_SHOW" >/dev/null 2>&1 || true
    log '录音灯灭'
}

# 单次语音还剩多少秒（420 秒预算）；没表就返回很大的数（不限）。
# keeper 对非常驻脚本有 600 秒上限，超了会锁死全机脚本启动；
# 420 秒是录音 + 调桥的预算，留 180 秒给播报收尾。
_left() {
    if [ -n "${_t0:-}" ]; then
        _n=$(date +%s 2>/dev/null)
        case "$_n" in
            ''|*[!0-9]*) _remain=99999 ;;
            *) _remain=$((420 - (_n - _t0))) ;;
        esac
    else
        _remain=99999
    fi
}

# 官方 TTS 念一句（mibrain）。文本先做 JSON 转义（反斜杠、引号、换行），
# 再调 ubus；失败不阻塞。
# ubus 调完立刻返回，不等念完（实测 5 字 0.24 秒就回，mp3 路径已生成，
# 播放是异步的）；念完之前绝不能录音，否则会把 agent 自己的报告录进去、
# 又发回给 agent 执行（回路）。所以这里真等 TTS 播完再返回：每 0.5 秒查
# 一次 mediaplayer 的播放状态（ubus call mediaplayer
# player_get_play_status，info 里 status 1=在播、0=空闲；实测 12 字约
# 2.5–3 秒，状态 1 持续到播完才回 0），看到播完就返回；最长等字数/4+10
# 秒兜底，超时也继续，不死等。
# 注意：刚调完 TTS 时播放器可能还没起（合成要一点时间），所以前 2 秒
# 即使状态是 0 也继续等；2 秒后仍没见过在播，就当播完了（极短句或播放
# 失败），不再多等。字数只用来算兜底上限，不再直接 sleep 猜时长。
# 旧算法（字数/4+2 秒）估不准：估短了，录音在 TTS 没播完时就开始，用户
# 等 TTS 播完才开口，静音检测攒够 3 秒就把录音掐了，录到空的——这就是
# 之前录音反覆丢的疑似原因。
say() {
    [ -n "${1:-}" ] || return 0
    _t=$(printf '%s' "$1" | tr '\n\r' '  ' | sed 's/\\/\\\\/g; s/"/\\"/g')
    [ -n "$_t" ] || return 0
    # ubus 调完立刻返回，不等念完；失败以前是 || : 静默吞掉，日志里看
    # 着正常、实际没出声（压力测试第 1 条）。记下返回码，没播出来就告警。
    _ubus_rc=0
    ubus -t 30 call mibrain text_to_speech "{\"text\":\"$_t\",\"play\":1,\"save\":0}" >/dev/null 2>&1 || _ubus_rc=$?
    _n=$(printf '%s' "$1" | wc -m)
    _max=$(( _n / 4 + 10 ))
    # 单次播报最多等 120 秒，超长回答不等完（避免一次语音拖垮整轮）。
    [ "$_max" -gt 120 ] && _max=120
    _i=0; _seen=0
    while [ "$_i" -lt $(( _max * 2 )) ]; do
        sleep 0.5
        _i=$((_i + 1))
        if ubus call mediaplayer player_get_play_status 2>/dev/null | tr -d '\\' | grep -q '"status": 1'; then
            _seen=1
        elif [ "$_seen" = 1 ]; then
            break
        elif [ "$_i" -ge 4 ]; then
            break
        fi
    done
    log "TTS 等待：$(( _i / 2 )) 秒（$_n 字，见过在播：$_seen，ubus 返回：$_ubus_rc）"
    # 较长的句子（>6 字，正常要播 2 秒以上）却一次都没见过在播，
    # 很可能根本没出声——记一句警告，下次再有人说没听到，先看这行。
    # 短句（“请讲”2 字）播得太快、0.5 秒轮询可能一次都抓不到，不告警。
    if [ "$_seen" = 0 ] && [ "$_n" -gt 6 ]; then
        log "警告：TTS 可能没出声（ubus 返回 $_ubus_rc，从未见过在播）"
    fi
}

# 从 curl 存下的 header 文件里取一个 header 的值（去回车、去前后空白）。
hdr() {
    [ -f "${2:-}" ] || return 0
    grep -i "^$1:" "$2" 2>/dev/null | head -1 | tr -d '\r' | sed 's/^[^:]*:[[:space:]]*//; s/[[:space:]]*$//'
}

# 录音静音自动停：取文件尾部 0.5 秒音频的峰值（绝对值最大采样）。
# $1=文件，$2=头部跳过字节（wav=44，raw=0）。文件不足 0.5 秒+头部时返回 0。
# 首选 od -An -v -t d2；但 BusyBox 的 od 可能不支持 -t（真机上曾测出峰值 0，
# 实际录音文件峰值 9960），所以 od 没输出或全 0 时改用 hexdump 重测；
# 两种办法都取不到输出时返回空（测不出来），调用方按“未知”处理，不要拿 0 冒充。
# 只用 tail/od/hexdump/awk，音箱上都有。
rec_peak() {
    _f=$1; _skip=${2:-0}
    _sz=$(ls -l "$_f" 2>/dev/null | awk '{print $5}')
    [ -n "$_sz" ] || { echo 0; return 0; }
    [ "$_sz" -gt $((_skip + 16000)) ] || { echo 0; return 0; }
    _pk=$(tail -c 16000 "$_f" 2>/dev/null | od -An -v -t d2 2>/dev/null | awk '{for(i=1;i<=NF;i++){v=$i; if(v<0)v=-v; if(v>m)m=v}} END{if(NR>0)print m+0}')
    if [ -z "$_pk" ] || [ "$_pk" -eq 0 ]; then
        _pk2=$(tail -c 16000 "$_f" 2>/dev/null | hexdump -v -e '1/2 "%d\n"' 2>/dev/null | awk '{v=$1; if(v<0)v=-v; if(v>m)m=v} END{if(NR>0)print m+0}')
        if [ -n "$_pk2" ]; then
            _pk=$_pk2
        elif [ -n "$_pk" ]; then
            # hexdump 也没输出，但 od 至少输出过（全 0 是真静音），信 od 的 0
            _pk="0"
        else
            _pk=""
        fi
    fi
    printf '%s' "$_pk"
    [ -n "$_pk" ]
}

# 录音诊断：取整段文件的峰值（绝对值最大采样），只写日志、不念出来。
# $1=文件，$2=头部跳过字节（wav=44，raw=0）。
# 测量办法与 rec_peak 相同（od 首选、hexdump 重测、都取不到返回空）；
# 跳过头部不用 tail -c "+N"（BusyBox 的 +N 写法不可靠），改按字节数取尾部。
rec_peak_all() {
    _f=$1; _skip=${2:-0}
    [ -f "$_f" ] || { echo 0; return 0; }
    _sz=$(ls -l "$_f" 2>/dev/null | awk '{print $5}')
    [ -n "$_sz" ] || { echo 0; return 0; }
    _rem=$((_sz - _skip))
    [ "$_rem" -gt 0 ] || { echo 0; return 0; }
    _pk=$(tail -c "$_rem" "$_f" 2>/dev/null | od -An -v -t d2 2>/dev/null | awk '{for(i=1;i<=NF;i++){v=$i; if(v<0)v=-v; if(v>m)m=v}} END{if(NR>0)print m+0}')
    if [ -z "$_pk" ] || [ "$_pk" -eq 0 ]; then
        _pk2=$(tail -c "$_rem" "$_f" 2>/dev/null | hexdump -v -e '1/2 "%d\n"' 2>/dev/null | awk '{v=$1; if(v<0)v=-v; if(v>m)m=v} END{if(NR>0)print m+0}')
        if [ -n "$_pk2" ]; then
            _pk=$_pk2
        elif [ -n "$_pk" ]; then
            # hexdump 也没输出，但 od 至少输出过（全 0 是真静音），信 od 的 0
            _pk="0"
        else
            _pk=""
        fi
    fi
    printf '%s' "$_pk"
    [ -n "$_pk" ]
}

# 录音后记一行整段峰值；峰值 <500 再多记一句警告（可能没录到人声）。
# $1=文件，$2=头部跳过字节（wav=44，raw=0）。只写日志。
# 测不出来时记“峰值：未知”，不要记 0 误导（0 会让人以为 mic 没收到声）。
# 0.2.48 起多记一行诊断：od 与 hexdump 各自的返回值都写出来。0.2.45 加了
# hexdump 回落，但 16:53 那次 8 秒就静音停，怀疑 od 误报；下次再误停，
# 看这两行就知道是哪一边在撒谎（od 全 0 但 hexdump 有值 = od 不准）。
log_rec_peak() {
    _pk=$(rec_peak_all "$1" "${2:-0}")
    log_rec_peak_debug "$1" "${2:-0}"
    if [ -z "$_pk" ]; then
        log "录音峰值：未知（测不出来）"
        return 0
    fi
    log "录音峰值：$_pk"
    [ "$_pk" -lt 500 ] && log "警告：峰值过低，可能没录到人声"
    return 0
}

# 诊断：同一段录音分别用 od 与 hexdump 各测一次峰值，两个值都记日志。
# 只写日志，不参与停录判断；与 rec_peak/rec_peak_all 的回落逻辑无关，
# 纯粹为了下次误停时能对上账。
log_rec_peak_debug() {
    _f=$1; _skip=${2:-0}
    [ -f "$_f" ] || return 0
    _sz=$(ls -l "$_f" 2>/dev/null | awk '{print $5}')
    [ -n "$_sz" ] || return 0
    _rem=$((_sz - _skip))
    [ "$_rem" -gt 0 ] || return 0
    _od=$(tail -c "$_rem" "$_f" 2>/dev/null | od -An -v -t d2 2>/dev/null | awk '{for(i=1;i<=NF;i++){v=$i; if(v<0)v=-v; if(v>m)m=v}} END{if(NR>0)print m+0}')
    _hx=$(tail -c "$_rem" "$_f" 2>/dev/null | hexdump -v -e '1/2 "%d\n"' 2>/dev/null | awk '{v=$1; if(v<0)v=-v; if(v>m)m=v} END{if(NR>0)print m+0}')
    log "录音峰值诊断：od=${_od:-空} hexdump=${_hx:-空}"
}

# 读数器诊断文件轮转（0.2.88）：每轮录完拷一份 rec-时间戳.err 到 logs，
# 以前只加不减（两天攒了 47 个）；现在只留最近 10 个，跟 recs/*.raw 同数，
# 超出的删最旧的（文件名按时间戳排，ls 首个就是最旧的，跟 archive_rec 同款）。
prune_rec_err() {
    _re_count=$(ls /data/lx06/logs/rec-*.err 2>/dev/null | wc -l | tr -d ' ')
    case "$_re_count" in ''|*[!0-9]*) _re_count=0;; esac
    while [ "$_re_count" -gt 10 ]; do
        _re_old=$(ls /data/lx06/logs/rec-*.err 2>/dev/null | head -n 1)
        [ -n "$_re_old" ] || break
        rm -f "$_re_old" 2>/dev/null
        _re_count=$((_re_count - 1))
    done
}

# 录音每轮留底（0.2.68）：每轮录音按时间戳存一份到 /data/lx06/agent-office/recs/
# （rec-YYYYMMDD-HHMMSS.raw），只留最近 10 轮，超出的删最旧的；last-rec.raw
# 仍保留为最新一轮的副本（现有读它的地方不断）。2026-12-01 第 1 轮的
# 262144 字节录音就是被第 2 轮覆盖丢了，事后没法再验证——留底就是补这个缺口。
# 每轮最多约 1MB（约 33 秒），10 轮满打满算约 10MB，/data 放得下。
# $1=录音文件（tap 的裸 raw，原样存）。写失败不阻塞语音，只记日志。
# 同一秒内录了两轮时文件名加 -2、-3，不覆盖。
archive_rec() {
    _ar_src=$1
    [ -f "$_ar_src" ] || return 0
    _ar_dir=/data/lx06/agent-office/recs
    mkdir -p "$_ar_dir" 2>/dev/null || return 0
    _ar_stamp=$(date '+%Y%m%d-%H%M%S' 2>/dev/null)
    [ -n "$_ar_stamp" ] || _ar_stamp="unknown"
    _ar_name="rec-$_ar_stamp.raw"
    _ar_n=2
    while [ -e "$_ar_dir/$_ar_name" ]; do
        _ar_name="rec-${_ar_stamp}-$_ar_n.raw"
        _ar_n=$((_ar_n + 1))
    done
    cp -f "$_ar_src" "$_ar_dir/$_ar_name" 2>/dev/null || return 0
    cp -f "$_ar_src" /data/lx06/agent-office/last-rec.raw 2>/dev/null
    _ar_count=$(ls "$_ar_dir"/rec-*.raw 2>/dev/null | wc -l | tr -d ' ')
    case "$_ar_count" in ''|*[!0-9]*) _ar_count=0;; esac
    while [ "$_ar_count" -gt 10 ]; do
        _ar_old=$(ls "$_ar_dir"/rec-*.raw 2>/dev/null | head -n 1)
        [ -n "$_ar_old" ] || break
        rm -f "$_ar_old" 2>/dev/null
        _ar_count=$((_ar_count - 1))
    done
    log "录音已存档：$_ar_name（共 $_ar_count 轮）"
}

# 等一轮录音结束：停录条件由 Web88 的两个配置决定（0.2.49 起）：
# 静音停录秒数（SILENCE_SECS，缺省 3）：开口后连续静默这么多秒就停；
# 0/留空 = 不用静音停录。最长录音时长（SECS，缺省不限）：到时就停；
# 0/留空 = 不限时，内部 7200 秒防死循环，撞到不报“到时”。
# 两项都 0/留空时用缺省（静音 3 秒、限时 120 秒），见 --agent-run。
# $1=录音进程 pid，$2=录音文件，$3=头部跳过字节（wav=44，raw=0）。
# 停的原因写进 _stop_reason（到时/静音停/进程退出/超长兜底）。
# 阈值 2500：真机底噪峰值约 1000–1500、人声峰值 6180–12240，取中间偏灵敏。
# 0.2.68 静音轮次早停：没开口之前连续 2 秒（4 次采样）都低于 2500 就提前
# 停（_stop_reason="静音早停"），不等录满/顶到 262144 上限。2026-12-01
# 第 1 轮就是没开口：录满 8.2 秒纯底噪才停，云端还在底噪上幻听出“嗯。”、
# 意图超时、反问收场。早停后调用方直接告诉用户没听到，不发给模型转写。
# 峰值测不出来（空）时不计入静音，避免测量失败误切；尾部 0.5 秒没声但
# 整段里有过人声（比如只在最初 0.5 秒说了一个字）也算开口过，别误切。
# 开口后逻辑不动：仍是连续 SILENCE_SECS 秒低于 2500 才停。
# 静音秒数×2 次采样才停：用户语速/指令不一、可能说两遍中间隔几秒，1.5 秒太短会截断。
# 0.2.80：早停窗口可调（$4，缺省 4 次=2 秒）。续轮（反问/跟进后）用户刚听完
# 问题或汇报、要想一下才开口，2 秒就掐会误判成“没听到”；续轮用 12 次=6 秒，
# 第一轮仍是 2 秒（刚唤醒、用户已经准备好要说）。
wait_rec_done() {
    _rp=$1; _rf=$2; _rs=${3:-0}
    _stop_reason="到时"
    _spoken=0; _quiet=0; _elapsed=0; _pre_quiet=0
    _early_stop_need=${4:-4}
    _silence_secs=${SILENCE_SECS:-3}
    _secs=${SECS:-120}
    _quiet_need=$((_silence_secs * 2))
    if [ "$_secs" -gt 0 ]; then
        _limit=$((_secs * 2))
    else
        _limit=$((7200 * 2))
    fi
    while [ "$_elapsed" -lt "$_limit" ]; do
        sleep 0.5
        _elapsed=$((_elapsed + 1))
        kill -0 "$_rp" 2>/dev/null || { _stop_reason="进程退出"; break; }
        _pk=$(rec_peak "$_rf" "$_rs")
        if [ "${_pk:-0}" -ge 2500 ]; then
            _spoken=1; _quiet=0; _pre_quiet=0
        elif [ "$_spoken" = 1 ] && [ "$_quiet_need" -gt 0 ]; then
            _quiet=$((_quiet + 1))
            if [ "$_quiet" -ge "$_quiet_need" ]; then _stop_reason="静音停"; break; fi
        elif [ "$_spoken" = 0 ] && [ -n "$_pk" ]; then
            _pk_all=$(rec_peak_all "$_rf" "$_rs")
            if [ "${_pk_all:-0}" -ge 2500 ]; then
                _spoken=1; _quiet=0; _pre_quiet=0
            else
                _pre_quiet=$((_pre_quiet + 1))
                if [ "$_pre_quiet" -ge "$_early_stop_need" ]; then _stop_reason="静音早停"; break; fi
            fi
        fi
    done
    if [ "$_stop_reason" = "到时" ] && [ "$_secs" -le 0 ]; then
        _stop_reason="超长兜底"
    fi
    kill "$_rp" 2>/dev/null; wait "$_rp" 2>/dev/null
}

# ---- 监听模式 ----
# broadcast-listener.log 也轮转（0.2.88）：跟 log() 同款，超 60000 字节就 mv 成 .1。
lis_log() { mkdir -p /data/lx06/logs 2>/dev/null; _log_s=$(wc -c 2>/dev/null < "$LIS_LOG"); case "$_log_s" in ''|*[!0-9]*) _log_s=0;; esac; [ "$_log_s" -gt 60000 ] && mv -f "$LIS_LOG" "$LIS_LOG.1"; printf '%s [broadcast-listener] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LIS_LOG" 2>/dev/null || true; }

# 扫本网段找桥（DHCP 换 IP 后自愈）：拿音箱自己的 IP 推出网段，
# 并行探 8090/health，找到就写回共享文件。只在存的地址连不上时才跑。
find_bridge() {
    _sip=$(ip -4 addr show scope global 2>/dev/null | awk '/inet /{print $2}' | head -1 | cut -d/ -f1)
    _pre=$(printf '%s' "$_sip" | cut -d. -f1-3)
    [ -n "$_pre" ] || _pre="192.168.1"
    rm -f "$LIS_FOUND"
    _jobs=0
    _i=2
    while [ "$_i" -le 254 ]; do
        ( curl -fsS -m 1 "http://$_pre.$_i:8090/health" -o /dev/null 2>/dev/null && printf '%s' "http://$_pre.$_i:8090" > "$LIS_FOUND" ) &
        _jobs=$((_jobs+1))
        if [ "$_jobs" -ge 30 ]; then wait; _jobs=0; fi
        _i=$((_i+1))
    done
    wait
    if [ -s "$LIS_FOUND" ]; then
        _nb=$(cat "$LIS_FOUND" 2>/dev/null | tr -d ' \t\r\n')
        [ -n "$_nb" ] && printf '%s' "$_nb" > "$LIS_URL_FILE" 2>/dev/null && lis_log "桥地址变了，自动找回：$_nb" && printf '%s' "$_nb" && return 0
    fi
    return 1
}

# 把自己登记进开机常驻名单（/data/lx06/keeper/resident）。
# webd 启动时会按名单逐个 resident_sync、重渲染 /data/init.sh 托管块，
# 下次开机 init-launch（总开关开时）exec init.sh，keeper 以无参数拉起本脚本
# 进监听模式。只在名单里没有时才追加，幂等；写失败不阻塞语音/监听。
# 注意：名单文件是 webd 的内部状态，这里只按它的格式（一行一个名）追加，
# 不改 init.sh 本身，init.sh 由 webd 托管重渲染。
ensure_resident() {
    _rdir=/data/lx06/keeper
    _rfile="$_rdir/resident"
    _me=librevox-agent-office.sh
    mkdir -p "$_rdir" 2>/dev/null || return 0
    if [ -f "$_rfile" ] && grep -aqx "$_me" "$_rfile" 2>/dev/null; then
        return 0
    fi
    printf '%s\n' "$_me" >> "$_rfile" 2>/dev/null && log "已登记开机常驻（下次开机自动进监听）" || true
}

# 唤醒邮箱：常驻脚本的唤醒由 webd/官方路由写到这个文件（DB-C 的
# xz/doubao 等常驻脚本都这么接唤醒），而不是重新拉起脚本。监听必须
# 每秒看一次，看到新鲜事件就起一轮录音；以前监听只轮询桥，邮箱里的
# 唤醒从来没人读，喊“小黑”就石沉大海（2026-12-01 实测）。
WWEV=/tmp/lx06-wake-librevox-agent-office.sh.event

# 看一次唤醒邮箱：有新鲜事件就起一轮录音（后台跑，监听继续轮询）。
# 事件格式“词 分数 时间戳 [ticket] [extra]”，和 xz/doubao 的邮箱一样。
# 只接 5 秒内的新鲜事件；重启前留下的旧事件直接丢掉，不重放。
# 忙时也照常起 --agent-run，由它自己回一句“正忙”，用户听得见。
# 连续丢弃唤醒事件的计数。单次丢弃只记日志；连续 3 次丢弃才念一句，
# 避免用户喊了没反应却一声不吭。
_WAKE_DROP=0

# 丢弃一次唤醒事件：计数；连续 3 次丢弃时念一句，计数清零。
_wake_drop() {
    _WAKE_DROP=$((_WAKE_DROP + 1))
    if [ "$_WAKE_DROP" -ge 3 ]; then
        _WAKE_DROP=0
        say '刚才没听清，请再说一遍。'
    fi
}

check_wake_mailbox() {
    [ -s "$WWEV" ] || return 0
    _w_word=""; _w_score=""; _w_stamp=""; _w_ticket=""; _w_extra=""
    IFS=' ' read -r _w_word _w_score _w_stamp _w_ticket _w_extra < "$WWEV" 2>/dev/null || :
    rm -f "$WWEV"
    [ -n "$_w_word" ] || return 0
    if [ -n "$_w_extra" ]; then
        log "唤醒事件带 extra，跳过：$_w_word"
        _wake_drop
        return 0
    fi
    _w_now=$(cut -d ' ' -f 1 /proc/uptime 2>/dev/null)
    _w_now_i=${_w_now%%.*}
    _w_stamp_i=${_w_stamp%%.*}
    case "$_w_now_i" in ''|*[!0-9]*) log '丢弃唤醒事件：读不到当前时间'; _wake_drop; return 0;; esac
    case "$_w_stamp_i" in ''|*[!0-9]*) log '丢弃唤醒事件：时间戳不对'; _wake_drop; return 0;; esac
    _w_age=$(( _w_now_i - _w_stamp_i ))
    if [ "$_w_age" -lt 0 ] || [ "$_w_age" -gt 5 ]; then
        log "丢弃过期的唤醒事件：$_w_word（${_w_age} 秒前）"
        _wake_drop
        return 0
    fi
    _WAKE_DROP=0
    log "唤醒：$_w_word（邮箱），开始录音"
    if [ -x "$SETTINGS" ]; then
        "$SETTINGS" run "$0" /bin/sh "$0" --agent-run "$_w_word" >/dev/null 2>&1 &
    else
        log "唤醒：启动失败（存配置的工具不在），请重启音箱后重试"
    fi
}

# 常驻播报监听：后台每 5 秒取桥上待播报，有就用官方 TTS 念出来。
# 桥只会排队、不会主动推；没有这个监听，播报就得等用户喊醒音箱才取，
# 那就失去了播报的意义。语音会话进行中（有 busy 锁）时不抢着念。
# 桥接地址优先读共享文件；存的地址连不上时，自动扫本网段找桥（DHCP 换 IP 后自愈）。
# 唤醒邮箱每秒看一次（见 check_wake_mailbox）：常驻脚本的唤醒由
# webd/官方路由写进邮箱，不重新拉起脚本；以前监听不看邮箱，喊“小黑”
# 就石沉大海（2026-12-01 实测），0.2.67 起补上。
run_listener() {
    # 已在跑就退出（防重复监听）
    if [ -f "$LIS_PIDFILE" ]; then
        _old=$(cat "$LIS_PIDFILE" 2>/dev/null)
        if [ -n "$_old" ] && kill -0 "$_old" 2>/dev/null; then
            exit 0
        fi
    fi
    echo "$$" > "$LIS_PIDFILE"
    # 收到停止信号也要“干净地”退出（清 pidfile、记日志、退 0），绝不能
    # 死成异常退出；keeper 要停监听时就靠这个，停了下次还能再起。
    trap 'rm -f "$LIS_PIDFILE"; lis_log "监听停止（收到停止信号）"; exit 0' 1 2 15
    _lu=$(cat "$LIS_URL_FILE" 2>/dev/null | tr -d ' \t\r\n')
    lis_log "监听启动 pid=$$（桥：$(_url_host "$_lu")）"
    if keeper_locked; then
        lis_log "音箱管家锁死了，请点 Web88 首页的“解除安全模式”按钮，解开后再试。"
        log "音箱管家锁死了（safe_mode=1）；监听仍在跑，但 keeper 不会再拉起新脚本，请点 Web88 首页的“解除安全模式”按钮，解开后再试。"
    fi
    ensure_resident
    # 启动时清掉旧邮箱事件，不重放重启前的唤醒（和 xz 一样）。
    rm -f "$WWEV"
    FAIL=0
    _TICK=0
    _BADURL=0
    while :; do
        # 唤醒邮箱每秒看一次；播报仍是每 5 秒取一次。
        check_wake_mailbox
        _TICK=$((_TICK+1))
        if [ "$_TICK" -lt 5 ]; then
            sleep 1
            continue
        fi
        _TICK=0
        URL=$(cat "$LIS_URL_FILE" 2>/dev/null | tr -d ' \t\r\n')
        case "$URL" in
            http://*|https://*) _BADURL=0 ;;
            *)
                _BADURL=$((_BADURL + 1))
                if [ "$_BADURL" -eq 1 ] || [ $(( _BADURL % 10 )) -eq 0 ]; then
                    lis_log "桥地址格式不对，请检查 Web88 里填的桥接地址"
                fi
                sleep 10; continue ;;
        esac
        # 语音会话进行中不抢着念，等下轮再取（不取就不丢）。
        if [ -f "$LOCK" ]; then
            sleep 1
            continue
        fi
        OUT=/tmp/broadcast-one.txt
        rm -f "$OUT"
        if curl -fsS -m 10 "$URL/pending/one" -o "$OUT" 2>/dev/null && [ -s "$OUT" ]; then
            FAIL=0
            lis_log "播报：$(cat "$OUT" | tr '\n\r' '  ')"
            say "$(cat "$OUT")"
        else
            # 空队列（204）不算失败；只有 curl 连不上才计失败。
            # 用 /health 探一下：通就是空队列，不通就是地址失效。
            if curl -fsS -m 3 "$URL/health" -o /dev/null 2>/dev/null; then
                FAIL=0
            else
                FAIL=$((FAIL+1))
                if [ "$FAIL" -ge 3 ]; then
                    lis_log "桥连不上（$URL），扫网段找桥"
                    _nb=$(find_bridge)
                    if [ -n "$_nb" ]; then
                        URL="$_nb"
                    else
                        lis_log "网段里也没找到桥，请确认电脑开着、Agent Office 在运行"
                        sleep 60
                    fi
                    FAIL=0
                fi
            fi
        fi
        sleep 1
    done
}

# _filter_json JSON -> 同样的 JSON，但 values 对象里只留当前 16 个声明字段。
# 所有值都是字符串（Web88 协议规定）；用 awk 按 JSON 分词，\" 与 \\ 都正确处理。
# 用途：load 返回前、save 保存前过滤，丢掉改字段名后留下的旧键，
# 旧键再也不会触发 Web88 的“保留字段”警告。
_filter_json() {
    printf '%s' "${1:-}" | awk '
    function pstr(s, i,    j, c) {
        PRAW = ""
        j = i + 1
        while (j <= length(s)) {
            c = substr(s, j, 1)
            if (c == "\\") { PRAW = PRAW substr(s, j, 2); j += 2; continue }
            if (c == "\"") return j
            PRAW = PRAW c
            j++
        }
        return j
    }
    BEGIN {
        n = split("bridge_url rec_secs silence_secs end_word listen_only official_wake cloud_api_key cloud_base_url cloud_llm_model_pick asr_hotwords say_no_progress say_please_speak say_bridge_vague_ask say_bridge_intent_ask say_bridge_no_target say_bridge_no_tasks", keep)
        for (i = 1; i <= n; i++) allowed[keep[i]] = 1
    }
    {
        s = $0
        len = length(s)
        out = ""
        i = 1
        while (i <= len) {
            c = substr(s, i, 1)
            if (c == "\"") {
                e = pstr(s, i)
                key = PRAW
                k = e + 1
                while (k <= len && (substr(s, k, 1) == " " || substr(s, k, 1) == "\t")) k++
                if (key == "values" && k <= len && substr(s, k, 1) == ":") {
                    k++
                    while (k <= len && (substr(s, k, 1) == " " || substr(s, k, 1) == "\t")) k++
                    if (k <= len && substr(s, k, 1) == "{") {
                        out = out "\"values\":{"
                        p = k + 1
                        first = 1
                        done = 0
                        while (p <= len && !done) {
                            while (p <= len && (substr(s, p, 1) == " " || substr(s, p, 1) == "\t" || substr(s, p, 1) == ",")) p++
                            if (p > len) break
                            if (substr(s, p, 1) == "}") { p++; done = 1; break }
                            if (substr(s, p, 1) != "\"") break
                            e1 = pstr(s, p)
                            fk = PRAW
                            p = e1 + 1
                            while (p <= len && (substr(s, p, 1) == " " || substr(s, p, 1) == "\t")) p++
                            if (p > len || substr(s, p, 1) != ":") break
                            p++
                            while (p <= len && (substr(s, p, 1) == " " || substr(s, p, 1) == "\t")) p++
                            if (p > len || substr(s, p, 1) != "\"") break
                            e2 = pstr(s, p)
                            fv = PRAW
                            p = e2 + 1
                            if (fk in allowed) {
                                if (!first) out = out ","
                                out = out "\"" fk "\":\"" fv "\""
                                first = 0
                            }
                        }
                        out = out "}"
                        i = p
                        continue
                    }
                }
                out = out substr(s, i, e - i + 1)
                i = e + 1
                continue
            }
            out = out c
            i++
        }
        print out
    }'
}

# 云端 Key 的掩码 / 保留逻辑（0.2.83：Web88 不回填 password 栏，load 回来的
# 真 Key 永远填不进输入框，用户就看不到 Key 存没存。以后 load 一律只回掩码，
# save 收到掩码或空就保留已存的 Key，完整 Key 只存在音箱配置库里、从不回显）。
# _mask_api_key JSON -> 同样的 JSON，但 values 里的 cloud_api_key 换成掩码：
# 有 Key 且长度>4 时为“••••”+ 末 4 位（看得出存的是哪个 Key）；长度<=4 时
# 为固定 8 个圆点（不泄露短 Key 内容）；空 Key 仍返回空。
# _set_api_key JSON 新 Key -> 同样的 JSON，但 cloud_api_key 换成新 Key
# （values 里本来没有该字段时补一个；新 Key 为空就是清空）。
# _saved_api_key -> 已保存的 cloud_api_key，没有或读不到就返回空。
# 掩码只做显示用：Key 本身是 ASCII，awk 按字节取末 4 位没问题；• 是
# UTF-8 三字节字符，只出现在掩码里、从不写进配置库。
_saved_api_key() {
    _s=""
    if [ -x "$SETTINGS" ]; then
        _s=$("$SETTINGS" show "$0" 2>/dev/null | sed -n 's/.*"cloud_api_key":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    fi
    printf '%s' "$_s"
}

_mask_api_key() {
    printf '%s' "${1:-}" | tr -d '\n\r' | awk '
    function pstr(s, i,    j, c) {
        PRAW = ""
        j = i + 1
        while (j <= length(s)) {
            c = substr(s, j, 1)
            if (c == "\\") { PRAW = PRAW substr(s, j, 2); j += 2; continue }
            if (c == "\"") return j
            PRAW = PRAW c
            j++
        }
        return j
    }
    function mask(v,    n, tail, e, k, ch) {
        n = length(v)
        if (n == 0) return ""
        if (n <= 4) return "••••••••"
        tail = substr(v, n - 3)
        e = ""
        for (k = 1; k <= length(tail); k++) {
            ch = substr(tail, k, 1)
            if (ch == "\\") e = e "\\\\"
            else if (ch == "\"") e = e "\\\""
            else e = e ch
        }
        return "••••" e
    }
    {
        s = $0
        len = length(s)
        out = ""
        i = 1
        while (i <= len) {
            c = substr(s, i, 1)
            if (c == "\"") {
                e = pstr(s, i)
                key = PRAW
                out = out substr(s, i, e - i + 1)
                i = e + 1
                if (key == "cloud_api_key") {
                    while (i <= len && (substr(s, i, 1) == " " || substr(s, i, 1) == "\t")) i++
                    if (i <= len && substr(s, i, 1) == ":") {
                        out = out ":"
                        i++
                        while (i <= len && (substr(s, i, 1) == " " || substr(s, i, 1) == "\t")) i++
                        if (i <= len && substr(s, i, 1) == "\"") {
                            e2 = pstr(s, i)
                            out = out "\"" mask(PRAW) "\""
                            i = e2 + 1
                        }
                    }
                }
                continue
            }
            out = out c
            i++
        }
        print out
    }'
}

_set_api_key() {
    _sj="${1:-}"
    _sk="${2:-}"
    printf '%s' "$_sj" | tr -d '\n\r' | NEWKEY="$_sk" awk '
    function pstr(s, i,    j, c) {
        PRAW = ""
        j = i + 1
        while (j <= length(s)) {
            c = substr(s, j, 1)
            if (c == "\\") { PRAW = PRAW substr(s, j, 2); j += 2; continue }
            if (c == "\"") return j
            PRAW = PRAW c
            j++
        }
        return j
    }
    function esc(s,    e, k, ch) {
        e = ""
        for (k = 1; k <= length(s); k++) {
            ch = substr(s, k, 1)
            if (ch == "\\") e = e "\\\\"
            else if (ch == "\"") e = e "\\\""
            else e = e ch
        }
        return e
    }
    {
        s = $0
        len = length(s)
        out = ""
        i = 1
        found = 0
        vopen = 0
        vempty = 0
        evb = 0
        newesc = esc(ENVIRON["NEWKEY"])
        while (i <= len) {
            c = substr(s, i, 1)
            if (c == "\"") {
                e = pstr(s, i)
                key = PRAW
                out = out substr(s, i, e - i + 1)
                i = e + 1
                if (key == "values") evb = 1
                else evb = 0
                if (key == "cloud_api_key") {
                    while (i <= len && (substr(s, i, 1) == " " || substr(s, i, 1) == "\t")) i++
                    if (i <= len && substr(s, i, 1) == ":") {
                        out = out ":"
                        i++
                        while (i <= len && (substr(s, i, 1) == " " || substr(s, i, 1) == "\t")) i++
                        if (i <= len && substr(s, i, 1) == "\"") {
                            e2 = pstr(s, i)
                            out = out "\"" newesc "\""
                            i = e2 + 1
                            found = 1
                        }
                    }
                }
                continue
            }
            out = out c
            if (c == " " || c == "\t" || c == ":") {
                # values 后只跟空格/冒号时，仍在等它后面的 {，别清 evb
            } else {
                if (c == "{" && evb) {
                    vopen = length(out)
                    j = i + 1
                    while (j <= len && (substr(s, j, 1) == " " || substr(s, j, 1) == "\t")) j++
                    if (j <= len && substr(s, j, 1) == "}") vempty = 1
                }
                evb = 0
            }
            i++
        }
        if (!found && vopen > 0) {
            if (vempty) out = substr(out, 1, vopen) "\"cloud_api_key\":\"" newesc "\"" substr(out, vopen + 1)
            else out = substr(out, 1, vopen) "\"cloud_api_key\":\"" newesc "\"" "," substr(out, vopen + 1)
        }
        print out
    }'
}

# Web88“检测可用模型”action：读 stdin 的 action 请求，拿桥地址、key、
# 地址去调桥的 GET /cloud_models，把能听语音的模型拼成 options 事件。
# 只输出一行 JSON 事件给 webd（由它合并进下拉目录）；调桥失败或没有
# 能听的模型时只报一句话，不清掉已有选项。key 只放请求头，不进 URL。
detect_models() {
    _in=$(cat)
    _bridge=$(printf '%s' "$_in" | sed -n 's/.*"bridge_url":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    _key=$(printf '%s' "$_in" | sed -n 's/.*"cloud_api_key":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    _base=$(printf '%s' "$_in" | sed -n 's/.*"cloud_base_url":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    # 0.2.83：load 回的是掩码，点“检测可用模型”时表单里也是掩码；
    # 掩码不是真 Key，拿它去调桥只会鉴权失败，换成已保存的真 Key 再调。
    case "$_key" in
        "•"*) _key=$(_saved_api_key) ;;
    esac
    _bridge=$(printf '%s' "$_bridge" | tr -d ' \t\r\n' | sed 's|/*$||')
    _bhost=$(_url_host "$_bridge")
    log "检测可用模型：开始（桥：$_bhost）"
    if keeper_locked; then
        log "检测可用模型：音箱管家锁死了（safe_mode=1），请点 Web88 首页的“解除安全模式”按钮，解开后再试。"
        printf '%s\n' '{"message":"音箱管家锁死了，请点 Web88 首页的“解除安全模式”按钮，解开后再试。"}'
        return 0
    fi
    [ -n "$_bridge" ] || { log "检测可用模型：没填桥地址"; printf '{"message":"请先填桥接地址。"}\n'; return 0; }
    [ -n "$_key" ] || { log "检测可用模型：没填 key"; printf '{"message":"请先填云端 Key。"}\n'; return 0; }
    [ -n "$_base" ] || { log "检测可用模型：没填云端地址"; printf '{"message":"请先填云端地址。"}\n'; return 0; }
    # 调桥只给 5 秒接通、20 秒 total（桥自己调服务商最多 15 秒）：
    # 以前 -m 60 没接通超时，桥地址一错就 hang 到 webd 掐掉 action，
    # action 没打完事件、还被 keeper 当成异常退出锁死全机。
    # 不用 curl -f：-f 会把桥回的 HTTP 错误 body 直接丢掉，具体原因就没了。
    # 用 -w 把 HTTP 状态码缀在 body 后面，状态码非 200 时解析回包里的 error 字段。
    _cerr=/tmp/ao-detect-$$-err.txt
    rm -f "$_cerr"
    _resp=$(curl -sS --connect-timeout 5 -m 20 -w 'HTTPSTATUS:%{http_code}' -H "X-Cloud-Api-Key: $_key" -H "X-Cloud-Base-Url: $_base" "$_bridge/cloud_models" 2>"$_cerr")
    _crc=$?
    _http=$(printf '%s' "$_resp" | sed -n 's/.*HTTPSTATUS:\([0-9][0-9]*\)[[:space:]]*$/\1/p')
    _body=$(printf '%s' "$_resp" | sed 's/HTTPSTATUS:[0-9][0-9]*[[:space:]]*$//')
    if [ "$_crc" -ne 0 ]; then
        _cerr1=$(head -n 1 "$_cerr" 2>/dev/null | tr -d '\r\n' | head -c 200)
        log "检测可用模型：失败（桥：$_bhost，curl 返回 $_crc：$_cerr1）"
        rm -f "$_cerr"
        case "$_crc" in
            6|7) printf '{"message":"桥地址连不上，请把桥地址改成 http://电脑实际IP:8090（看电脑上 Agent Office 窗口里显示的地址）。"}\n' ;;
            28) printf '{"message":"桥地址连上了但等了很久没反应，请确认电脑上的 Agent Office 还在运行，稍后再点一次检测。"}\n' ;;
            *) printf '{"message":"检测失败：桥没反应，请确认电脑上的 Agent Office 在运行，桥地址要和电脑窗口里显示的一致。"}\n' ;;
        esac
        return 0
    fi
    rm -f "$_cerr"
    if [ "$_http" != "200" ]; then
        _err=$(printf '%s' "$_body" | tr -d '\n\r' | sed -n 's/.*"error":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
        if [ -n "$_err" ]; then
            log "检测可用模型：失败（桥回 HTTP $_http：$_err）"
            _err_e=$(printf '%s' "$_err" | sed 's/\\/\\\\/g; s/"/\\"/g')
            printf '{"message":"%s"}\n' "$_err_e"
        else
            log "检测可用模型：失败（桥回 HTTP $_http，没给原因）"
            printf '{"message":"电脑上的服务回了错误（HTTP %s），请确认电脑上的 Agent Office 在运行，再点一次检测。"}\n' "$_http"
        fi
        return 0
    fi
    _resp="$_body"
    _flat=$(printf '%s' "$_resp" | tr -d '\n\r')
    _llm=$(printf '%s' "$_flat" | sed -n 's/.*"llm_models":[[:space:]]*\[\([^]]*\)\].*/\1/p')
    _opts_llm=""; _n_llm=0
    _old_ifs="$IFS"; IFS=','
    for _q in $_llm; do
        _m=$(printf '%s' "$_q" | sed 's/^[[:space:]]*"//;s/"[[:space:]]*$//')
        [ -n "$_m" ] || continue
        _e=$(printf '%s' "$_m" | sed 's/\\/\\\\/g; s/"/\\"/g')
        [ -n "$_opts_llm" ] && _opts_llm="$_opts_llm,"
        _opts_llm="$_opts_llm{\"value\":\"$_e\",\"label\":\"$_e\"}"
        _n_llm=$((_n_llm+1))
        [ "$_n_llm" -ge 64 ] && break
        _olen=$(printf '%s' "$_opts_llm" | wc -c | tr -d ' ')
        [ "$_olen" -gt 7000 ] && break
    done
    IFS="$_old_ifs"
    if [ -n "$_opts_llm" ]; then
        log "检测可用模型：完成（大模型 $_n_llm 个）"
        printf '{"options":{"cloud_llm_model_pick":[%s]},"message":"检测到 %s 个大模型，请在下拉里选一个，再点保存。"}\n' "$_opts_llm" "$_n_llm"
    else
        _err=$(printf '%s' "$_flat" | sed -n 's/.*"error":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
        if [ -n "$_err" ]; then
            log "检测可用模型：完成（没检测到：$_err）"
            _err_e=$(printf '%s' "$_err" | sed 's/\\/\\\\/g; s/"/\\"/g')
            printf '{"message":"未检测到大模型：%s"}\n' "$_err_e"
        elif [ -z "$_resp" ]; then
            log "检测可用模型：完成（桥回了空内容）"
            printf '{"message":"电脑上的服务回了空内容，请确认电脑上的 Agent Office 在运行，稍后再点一次检测。"}\n'
        else
            log "检测可用模型：完成（服务商列表里没有能听的模型）"
            printf '{"message":"服务商列表里没有我们名单上的能听语音的模型，意图判断仍可用下拉里的模型；想换识别模型请换一家服务商地址，再点一次检测。"}\n'
        fi
    fi
    return 0
}

# Web88“保存”action：先过滤成只含当前声明字段，再交给 script-settings 保存。
save_with_pick() {
    _in=$(cat)
    _sb=$(printf '%s' "$_in" | sed -n 's/.*"bridge_url":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    log "保存配置：开始（桥：$(_url_host "$_sb")）"
    # 不用 exec：存配置的工具一旦报错，exec 会让整个 action 非 0 退出，
    # keeper 会当成脚本异常退出。工具坏了就报一句人话、退 0。
    _in_f=$(_filter_json "$_in")
    # 0.2.83：Web88 不回填 password 栏，load 回的是掩码（••••+末 4 位）。
    # 提交上来的 Key 是掩码、空、或字段根本没出现，都当“用户没动它”，
    # 换成已保存的 Key 再存；只有提交了新的真 Key 才存新的。
    # 这样“打开弹窗→什么都不改→点保存”不会把 Key 洗掉。
    _sub=$(printf '%s' "$_in_f" | sed -n 's/.*"cloud_api_key":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    _keep=0
    case "$_in_f" in
        *'"cloud_api_key"'*) ;;
        *) _keep=1 ;;
    esac
    if [ "$_keep" -eq 0 ]; then
        if [ -z "$_sub" ]; then
            _keep=1
        else
            case "$_sub" in
                "•"*) _keep=1 ;;
            esac
        fi
    fi
    if [ "$_keep" -eq 1 ]; then
        _in_f=$(_set_api_key "$_in_f" "$(_saved_api_key)")
    fi
    if [ -x "$SETTINGS" ]; then
        if printf '%s' "$_in_f" | "$SETTINGS" save "$0" 2>/dev/null; then
            log "保存配置：完成"
            printf '%s\n' '{"message":"已保存。"}'
            return 0
        fi
        log "保存配置：失败（存配置的工具报错）"
    else
        log "保存配置：失败（存配置的工具不在）"
    fi
    printf '%s\n' '{"message":"保存失败：音箱存不进这份配置，请再点一次保存，仍不行请重启音箱后重试。"}'
    return 0
}

case "${1:-}:${2:-}" in
    --web-action:load)
        log "读取配置：开始"
        if keeper_locked; then
            log "读取配置：音箱管家锁死了（safe_mode=1），请点 Web88 首页的“解除安全模式”按钮，解开后再试。"
            _lv=""
            if [ -x "$SETTINGS" ]; then
                _lv=$("$SETTINGS" show "$0" 2>/dev/null)
            fi
            _lv=$(_filter_json "$_lv")
            _lv=$(_mask_api_key "$_lv")
            _lv1=$(printf '%s' "$_lv" | tr -d '\n\r' | sed 's/[[:space:]]*$//')
            case "$_lv1" in
                *'}') printf '%s\n' "${_lv1%\}}"' ,"message":"音箱管家锁死了，请点 Web88 首页的“解除安全模式”按钮，解开后再试。"}' ;;
                *) printf '%s\n' '{"message":"音箱管家锁死了，请点 Web88 首页的“解除安全模式”按钮，解开后再试。"}' ;;
            esac
            exit 0
        fi
        if [ -x "$SETTINGS" ]; then
            _lv=$("$SETTINGS" show "$0" 2>/dev/null)
            if [ -n "$_lv" ]; then
                printf '%s\n' "$(_mask_api_key "$(_filter_json "$_lv")")"
                exit 0
            fi
            log "读取配置：失败（存配置的工具报错）"
        else
            log "读取配置：失败（存配置的工具不在）"
        fi
        printf '%s\n' '{"values":{}}'
        exit 0;;
    --web-action:save) save_with_pick; exit 0;;
    --web-action:detect_models)
        # 检测包一层壳：子 shell 里跑，输出收到临时文件；子 shell 怎么死
        # （超时、崩掉）都不影响外层，外层永远只打一行事件、退 0。
        _dwrap=/tmp/ao-detect-wrap-$$.txt
        rm -f "$_dwrap"
        ( detect_models >"$_dwrap" 2>/dev/null )
        _dline=$(head -n 1 "$_dwrap" 2>/dev/null)
        rm -f "$_dwrap"
        case "$_dline" in
            '{"message"'*|'{"options"'*) printf '%s\n' "$_dline" ;;
            *) printf '%s\n' '{"message":"检测没完成，请再点一次检测，仍不行请重启音箱后重试。"}' ;;
        esac
        exit 0;;
    --uninstall:*)
        if [ -x "$SETTINGS" ]; then
            "$SETTINGS" forget "$0" 2>/dev/null || log "卸载：忘记配置失败（不影响卸载）"
        fi
        rm -rf "$BASE" "$LOG" "$LOG.1" "$LOCK"
        rm -f "$LIS_LOG" "$LIS_LOG.1" "$LIS_PIDFILE" /tmp/broadcast-one.txt "$LIS_FOUND"
        exit 0;;
    --wakeup:*)
        [ "$#" -eq 2 ] && [ -n "$2" ] || exit 0
        if [ -x "$SETTINGS" ]; then
            "$SETTINGS" run "$0" /bin/sh "$0" --agent-run "$2" 2>/dev/null || log "唤醒：启动失败，请重启音箱后重试"
        else
            log "唤醒：启动失败（存配置的工具不在），请重启音箱后重试"
        fi
        exit 0;;
esac

# 监听模式：显式 --listener，或无参数（开机常驻 keeper 以无参数启动、
# Web88 手动运行无参数，都走这条进监听）。
if [ "${1:-}" = --listener ] || [ "$#" -eq 0 ]; then
    run_listener
    exit 0
fi

# --agent-run：真正干活，配置已由 settings run 以环境变量注入。
if [ "${1:-}" = --agent-run ]; then
    URL="${AGENT_BRIDGE_URL:-}"
    SECS="${AGENT_REC_SECS:-}"
    SILENCE_SECS="${AGENT_SILENCE_SECS:-}"
    ENDW="${AGENT_END_WORD:-说完了}"
    LISTEN_ONLY="${AGENT_LISTEN_ONLY:-false}"
    CLOUD_API_KEY="${AGENT_CLOUD_API_KEY:-}"
    CLOUD_BASE_URL="${AGENT_CLOUD_BASE_URL:-}"
    # 0.2.81：云端识别模型固定 qwen3.8-omni-flash，由桥上的缺省值定，
    # 脚本不再发 cloud_asr_model（一个值只留一个来源，免得两边不同步）。
    # 大模型只认下拉那一个字段。
    CLOUD_LLM_MODEL="${AGENT_CLOUD_LLM_MODEL_PICK:-deepseek-flash}"
    # 0.2.71：6 句对话体验类可在 Web88 里改（extension JSON，say_* 字段）：
    # 音箱自己说的 2 句走 AGENT_SAY_*（say 命令里 ${VAR-缺省}，不带冒号：
    # 没设 = 缺省句，设了但空 = 留空不说）；桥说的 4 句走 AGENT_SAY_BRIDGE_*，
    # 随 /voice 表单发给桥（见下面 curl，没设发缺省句、清空发空值）。
    # 其余 10 句报错/系统类继续写死，不给字段。
    # 单次语音的计时起点（7 分钟保护用，见 _left）；没表就不设限。
    _t0=$(date +%s 2>/dev/null)
    case "$_t0" in ''|*[!0-9]*) _t0="";; esac
    [ -n "$URL" ] || { log '未设置桥接地址，请在 Web88 扩展中填写电脑的局域网地址。'; say '请先在 Web88 扩展里填写桥接地址。'; exit 0; }
    # 播报要主动推才有意义：把桥接地址写到共享文件，并确保常驻监听在跑。
    # 监听后台每 5 秒取待播报、桌面任务一做完音箱就念，不用等用户喊醒。
    mkdir -p /data/lx06/agent-office 2>/dev/null
    printf '%s' "$URL" > /data/lx06/agent-office/bridge_url 2>/dev/null
    ensure_resident
    _pidf=/tmp/broadcast-listener.pid
    _need=1
    if [ -f "$_pidf" ]; then
        _old=$(cat "$_pidf" 2>/dev/null)
        [ -n "$_old" ] && kill -0 "$_old" 2>/dev/null && _need=0
    fi
    if [ "$_need" = 1 ]; then
        "$0" --listener >/dev/null 2>&1 < /dev/null &
        log '常驻播报监听已启动'
    fi
    # 0.2.49 起两个停录条件都由 Web88 配置：静音秒数与最长时长，0/留空
    # 为无兜底（有数字才按数字执行）；两项都 0/留空时用缺省（静音 3 秒、
    # 限时 120 秒）并记日志，避免无限录下去。
    case "$SILENCE_SECS" in ''|*[!0-9]*) SILENCE_SECS=0;; esac
    case "$SECS" in ''|*[!0-9]*) SECS=0;; esac
    if [ "$SILENCE_SECS" -eq 0 ] && [ "$SECS" -eq 0 ]; then
        SILENCE_SECS=3; SECS=120
        log '两项都未设，用缺省静音 3 秒、限时 120 秒'
    fi
    REC=/tmp/agent-in.raw
    OUT=/tmp/agent-out.txt
    HDR=/tmp/agent-hdr.txt
    # 上一轮还在跑（锁在）时，别再开一轮：直接告诉用户正忙就退，
    # 否则新唤醒会被静默吞掉、用户只能傻等（压力测试第 3 条）。
    # 锁只在 --agent-run 里 touch、trap 里 rm，正常结束一定会清掉；
    # 监听在 busy 锁存在时不抢念（见 run_listener），两边共用同一把锁。
    if [ -f "$LOCK" ]; then
        log '正忙：上一轮还没结束，新唤醒直接回绝'
        say '正忙，上一轮还没结束，稍后再试一次。'
        exit 0
    fi
    # trap 要清的文件名先全部设好：以前 RECERR/RAW/READY 是在循环里才赋值，
    # trap 在只听模式里提前触发时一展开就报“没设这个变量”、退 2，
    # 锁还清不掉。先设空串，trap 里再用 ${:-} 兜底。
    RECERR=""; RAW=""; READY=""
    touch "$LOCK"
    trap 'led_off; rm -f "$LOCK" "$REC" "$OUT" "$HDR" "${RECERR:-}" "${RAW:-}" "${READY:-}"' 0
    trap 'exit 0' 1 2 15
    # 只听回报模式：不录音，只取桥上已排队的进度回报念出来。某些任务必须
    # 回电脑前人工处理，这种场景就不录音，只听 agent 说到哪了。
    if [ "$LISTEN_ONLY" = "true" ] || [ "$LISTEN_ONLY" = "1" ]; then
        log '只听回报模式：取完所有待播回报'
        rm -f "$OUT" "$HDR"
        _n=0
        while [ "$_n" -lt 10 ]; do
            _left
            [ "$_remain" -lt 60 ] && { log '只听回报：时间太长，先停下'; break; }
            if curl -fsS --connect-timeout 5 -m 15 -D "$HDR" "$URL/pending/one" -o "$OUT" 2>/dev/null && [ -s "$OUT" ]; then
                log "agent 回报：$(cat "$OUT" | tr '\n\r' '  ')"
                say "$(cat "$OUT")"
                _n=$((_n + 1))
            else
                break
            fi
        done
        [ "$_n" -eq 0 ] && say "${AGENT_SAY_NO_PROGRESS-暂时没有新的进展。}"
        log '只听回报完成'
        exit 0
    fi
    if [ "$SECS" -gt 0 ]; then _seclog="最长录音 ${SECS}s"; else _seclog="最长录音不限"; fi
    if [ "$SILENCE_SECS" -gt 0 ]; then _sillog="静音停录 ${SILENCE_SECS}s"; else _sillog="静音停录关"; fi
    log "唤醒：${2:-}，${_seclog}，${_sillog}，结束词：${ENDW}"
    # 0.2.48 起删掉“先播报攒着的桌面任务进展（最多 3 条）”：播报插进语音
    # 对话会让用户听到两次不同的回覆（播报与 agent 回话前后脚各念一次），
    # 唤醒后只说“请讲”再录音。播报只走常驻监听（每 5 秒取 /pending/one），
    # 监听在 busy 锁存在时不抢念（见 run_listener），不会丢、不会插话。
    ROUND=1
    _PREV_PHASE=""
    # 0.2.80：轮次上限 3 → 6。personal agent 会留会话（汇报后跟进、
    # 追问直到明确），一轮任务 + 跟进 + 再派活很容易超过 3 轮；7 分钟
    # 总保护还在（上面 _left 那段），不会无限聊下去。
    while [ "$ROUND" -le 6 ]; do
        # 7 分钟保护：剩得少就别开新一轮了，干净退出（退 0，锁会清掉）。
        _left
        if [ "$_remain" -lt 90 ]; then
            log '一轮时间太长，先停下（单次语音不超 7 分钟）'
            say '这次处理时间太长了，先停一下，稍后再试。'
            break
        fi
        _cap=$((_remain - 60))
        [ "$_cap" -lt 10 ] && _cap=10
        _old_secs=$SECS
        # 只往小了夹：不限时（SECS=0）内部兜底是 7200 秒，_cap 比它大时不夹，
        # 否则没表（_remain 很大）反而会把上限抬到几十小时。
        if [ "$SECS" -eq 0 ]; then
            [ "$_cap" -lt 7200 ] && SECS=$_cap
        elif [ "$SECS" -gt "$_cap" ]; then
            SECS=$_cap
        fi
        [ "$SECS" -ne "$_old_secs" ] && log "本轮录音上限收到 7 分钟保护：${SECS} 秒"
        # 每轮录音前先说一声，让用户知道什么时候该开口（0.2.42 曾
        # 删掉，用户反对：没有这句他不确定音箱是否正在录音，0.2.47 加回）。
        # 0.2.69 保留：唤醒后必须有个开口提示，这是唯一一句保留的固定话。
        # say() 会真等 TTS 播完才返回（0.2.47 起查播放状态），所以提示
        # 念完后才开始录，不会把这两个字录进去。
        # 0.2.80：第一轮说用户配的提示（默认“请讲”）；续轮（反问/跟进后）
        # 说“请讲，我在听”——比 2 字的“请讲”更长、更明确，用户一听就知
        # 道麦已经开了在等他回答，不会跟上一句问题混在一起。
        # 0.2.81：续轮也用用户配的提示（有就用，没配/留空才用“请讲，我在听”）——
        # 提示语只在 Web88 里那一个位置调；反问后有没有在录音是最关键的
        # 反馈，不能留空，所以留空时不说空话、改说这句。
        if [ "$ROUND" -ge 2 ]; then
            say "${AGENT_SAY_PLEASE_SPEAK:-请讲，我在听}"
        else
            say "${AGENT_SAY_PLEASE_SPEAK-请讲}"
        fi
        # 0.2.80：续轮早停窗口 6 秒（第一轮 2 秒）。续轮用户刚听完问题
        # 或汇报、要想一下才开口，2 秒就掐会误判成“没听到”；6 秒够想一想，
        # 真不说话再停。第一轮仍是 2 秒（刚唤醒、用户已经准备好要说）。
        if [ "$ROUND" -ge 2 ]; then _early_need=12; else _early_need=4; fi
        # 录音只走 tap（DB-C 的 processed-mic-read，与小智/豆包同一路），不用 arecord：
        # LX06 上它是 VPM 处理后音频的 tap，OH2P 上它是 bypass tap 的音频流，
        # 输出裸 S16_LE 16kHz 单声道 PCM（无 WAV 头，桥已兼容裸 PCM）。
        # 后台跑、等 ready 文件确认真的在录；开口后静音 3 秒或到时才停，
        # 没开口 2 秒就早停（0.2.68，见 wait_rec_done）；
        # ready 超时或无数据都记日志。
        RECERR=/tmp/agent-rec.err
        RAW=/tmp/agent-in.raw
        READY=/tmp/agent-in.ready
        XA=/usr/lib/lx06/xiaoai
        rm -f "$RAW" "$READY" "$RECERR"
        RECPID=""
        if [ -x "$XA/processed-mic-read" ]; then
            "$XA/processed-mic-read" --name "agent-office" --ready-file "$READY" > "$RAW" 2>"$RECERR" &
            RECPID=$!
            _w=0
            while [ ! -f "$READY" ] && [ "$_w" -lt 50 ]; do sleep 0.1; _w=$((_w + 1)); done
            if [ ! -f "$READY" ]; then
                log "processed-mic-read 未就绪（5s）：$(head -c 200 "$RECERR" 2>/dev/null | tr '\n\r' '  ')"
                kill "$RECPID" 2>/dev/null; wait "$RECPID" 2>/dev/null; RECPID=""
            fi
        fi
        if [ -z "$RECPID" ]; then
            # 0.2.81：录音只走 tap，不再回退 arecord。读数器没起来就是
            # tap 投递失败，明确报错、不静默换路（换路会掩盖 tap 的问题，
            # 录到的也不是官方处理过的音频）。
            log '录音失败：tap 读数器没起来（processed-mic-read 不可用或 5 秒未就绪）'
            say '录音失败，读不到麦克风音频，请重启音箱再试。'
            exit 0
        else
            # 0.2.84：录音确认在跑才亮灯，停录就灭；灯只亮录音这一段。
            led_on
            wait_rec_done "$RECPID" "$RAW" 0 "$_early_need"
            led_off
            _sz=$(ls -l "$RAW" 2>/dev/null | awk '{print $5}')
            log "录音完成：raw ${_sz:-0} 字节（${_stop_reason}）"
            cp -f "$RECERR" "/data/lx06/logs/rec-$(date +%Y%m%d-%H%M%S).err" 2>/dev/null
            prune_rec_err
            log_rec_peak "$RAW" 0
            [ -n "$_sz" ] && [ "$_sz" -gt 1000 ] || { log '录音失败：无音频数据'; say '录音里没有声音，请靠近一点再说。'; exit 0; }
            REC="$RAW"
        fi
        # 0.2.68：每轮录音存档（rec-时间戳.raw，留最近 10 轮），
        # last-rec.raw 仍是最新一轮的副本（见 archive_rec）。
        archive_rec "$REC"
        # 0.2.68 静音早停：这轮 2 秒内一直没听到人声，别把一整段底噪
        # 发给模型转写（云端会在底噪上幻听出字来反问，2026-12-01
        # 第 1 轮就是这样）。直接告诉用户没听到，本轮到此结束，
        # 等用户重新唤醒再说；反问后的续轮静音也一样处理。
        if [ "$_stop_reason" = "静音早停" ]; then
            # 0.2.80：跟进轮次静音 = 用户没再说话、会话到此结束，安静退出，
            # 不要念“没听到你说话”（那是反问轮才需要的提示）。
            if [ "$_PREV_PHASE" = "followup" ]; then
                log '跟进轮次静音：用户没再说话，安静结束'
                break
            fi
            log '静音轮次：没听到人声，不发给模型转写'
            say '没听到你说话，请再试一次。'
            break
        fi
        # 0.2.69：录完不再说“收到，正在处理”——固定应答词太死板。
        # 直接调桥，等 agent 自己的自然回覆（确认 + 结果）念出来；
        # 干活期间不报进度（他明确不要不断报进度）。
        rm -f "$OUT" "$HDR"
        _left
        if [ "$_remain" -lt 30 ]; then
            log '一轮时间太长，先停下（单次语音不超 7 分钟）'
            say '这次处理时间太长了，先停一下，稍后再试。'
            break
        fi
        _cm=300
        [ "$_remain" -lt 300 ] && _cm=$_remain
        curl -fsS --connect-timeout 10 -m "$_cm" -D "$HDR" -F "audio=@$REC" -F "end_word=$ENDW" -F "cloud_api_key=$CLOUD_API_KEY" -F "cloud_base_url=$CLOUD_BASE_URL" -F "cloud_intent_model=$CLOUD_LLM_MODEL" -F "round=$ROUND" -F "say_vague_ask=${AGENT_SAY_BRIDGE_VAGUE_ASK-你说的那个是指什么？能再说具体一点吗？}" -F "say_intent_ask=${AGENT_SAY_BRIDGE_INTENT_ASK-你是想查所有任务的进度，还是要我帮你做一件具体的事？}" -F "say_no_target=${AGENT_SAY_BRIDGE_NO_TARGET-请先在插件里点 🎯 选一个目标窗口，选好再跟我说要做什么。}" -F "say_no_tasks=${AGENT_SAY_BRIDGE_NO_TASKS-现在没有正在跑的任务。}" -F "asr_hotwords=${AGENT_ASR_HOTWORDS-云端,克劳德,Claude Code,豆包,小智,Codex,GPT}" "$URL/voice" -o "$OUT" 2>/dev/null
        _vrc=$?
        if [ "$_vrc" -ne 0 ]; then
            log "桥没反应（桥：$(_url_host "$URL")，curl 返回 $_vrc），请确认电脑开着、Agent Office 在运行，桥地址要和电脑窗口里显示的一致"
            say '电脑上的服务没有响应，请确认电脑开着，并且桥地址和电脑窗口里显示的一致。'
            exit 0
        fi
        [ -s "$OUT" ] || { log '桥接返回空回答'; say '电脑回了空回答，请确认电脑上的 Agent Office 还在运行，再说一次。'; exit 0; }
        PHASE=$(hdr 'X-Agent-Phase' "$HDR")
        STEP=$(hdr 'X-Agent-Step' "$HDR")
        log "第 ${ROUND} 轮回包：phase=${PHASE:-?} step=${STEP:-?}"
        # 留痕：把 agent 回的话写进日志（Web88 日志页能看到），只记文字不存音频。
        log "agent 回：$(cat "$OUT" | tr '\n\r' '  ')"
        # say() 会等 TTS 念完再返回，下一轮录音不会录到 agent 自己的声音。
        say "$(cat "$OUT")"
        # agent 问问题（ask）或汇报完留会话（followup）时再录一轮，
        # 否则结束。上一轮的 phase 记下来：下一轮静音时要分清是反问轮
        # 还是跟进轮（跟进轮静音安静结束，不念“没听到你说话”）。
        _PREV_PHASE="$PHASE"
        [ "$PHASE" = "ask" ] || [ "$PHASE" = "followup" ] || break
        ROUND=$((ROUND + 1))
        [ "$ROUND" -le 6 ] && log "agent 在等你回答（${PHASE}），再录一轮"
    done
    log '一轮完成'
    exit 0
fi

printf '%s\n' '[agent] 已就绪。在 Web88 扩展中填写桥接地址，再录一个唤醒词绑定到本脚本。'
exit 0
