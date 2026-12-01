#!/bin/bash

# 获取资源目录与配置目录
RESOURCE_DIR="${1:-$(cd "$(dirname "$0")" && pwd)}"
CONFIG_DIR="${2:-$HOME/Library/Application Support/XieXieVPN}"
CONFIG_FILE="$CONFIG_DIR/config.json"
CLOSE_SCRIPT="$RESOURCE_DIR/close.sh"
if [ ! -f "$CLOSE_SCRIPT" ]; then
    CLOSE_SCRIPT="$(cd "$(dirname "$0")" && pwd)/close.sh"
fi

# 兼容开发环境及 PyInstaller v5/v6 .app 目录结构 (Frameworks / Resources / MacOS)
# 优先复用主程序准备好的无隔离可执行 sing-box 路径
SINGBOX_BIN=""
if [ -n "${XIEXIE_SINGBOX_BIN:-}" ] && [ -f "$XIEXIE_SINGBOX_BIN" ] && [ -x "$XIEXIE_SINGBOX_BIN" ]; then
    SINGBOX_BIN="$XIEXIE_SINGBOX_BIN"
else
    for candidate in \
        "$RESOURCE_DIR/sing-box" \
        "$(cd "$RESOURCE_DIR/.." 2>/dev/null && pwd)/Frameworks/sing-box" \
        "$(cd "$RESOURCE_DIR/.." 2>/dev/null && pwd)/Resources/sing-box" \
        "$(cd "$RESOURCE_DIR/.." 2>/dev/null && pwd)/MacOS/sing-box"; do
        if [ -f "$candidate" ]; then
            SINGBOX_BIN="$candidate"
            break
        fi
    done
fi

mkdir -p "$CONFIG_DIR"

# 仅停止本客户端旧的代理进程，避免误杀用户自有其他核心
pkill -TERM -f "sing-box run -c $CONFIG_FILE" 2>/dev/null || true
pkill -TERM -f "sing-box run -c.*XieXieVPN/config.json" 2>/dev/null || true
sleep 0.2
pkill -9 -f "sing-box run -c $CONFIG_FILE" 2>/dev/null || true
pkill -9 -f "sing-box run -c.*XieXieVPN/config.json" 2>/dev/null || true

# 确保规则集文件在配置目录中可用
for srs in geoip-cn.srs geosite-cn.srs; do
    for srs_dir in "$RESOURCE_DIR" "$(cd "$RESOURCE_DIR/.." 2>/dev/null && pwd)/Resources" "$(cd "$RESOURCE_DIR/.." 2>/dev/null && pwd)/Frameworks"; do
        if [ -f "$srs_dir/$srs" ] && [ ! -f "$CONFIG_DIR/$srs" ]; then
            cp -f "$srs_dir/$srs" "$CONFIG_DIR/$srs" 2>/dev/null || true
            break
        fi
    done
done

# 启动前先校验二进制与配置文件，失败不触碰系统代理
if [ -z "$SINGBOX_BIN" ] || [ ! -f "$SINGBOX_BIN" ] || [ ! -f "$CONFIG_FILE" ]; then
    echo "Error: sing-box binary or config.json not found ($SINGBOX_BIN / $CONFIG_FILE)" >&2
    exit 1
fi

# 如果 sing-box 位于只读 AppTranslocation 挂载、无执行权限或仍带 quarantine 隔离标记，则复制到可写配置目录执行
NEEDS_STAGE=0
case "$SINGBOX_BIN" in
    */AppTranslocation/*) NEEDS_STAGE=1 ;;
esac
if [ ! -x "$SINGBOX_BIN" ]; then
    chmod +x "$SINGBOX_BIN" 2>/dev/null || NEEDS_STAGE=1
    [ ! -x "$SINGBOX_BIN" ] && NEEDS_STAGE=1
fi
if [ "$NEEDS_STAGE" -eq 0 ] && xattr -p com.apple.quarantine "$SINGBOX_BIN" >/dev/null 2>&1; then
    xattr -d com.apple.quarantine "$SINGBOX_BIN" 2>/dev/null || NEEDS_STAGE=1
    xattr -p com.apple.quarantine "$SINGBOX_BIN" >/dev/null 2>&1 && NEEDS_STAGE=1
fi
if [ "$NEEDS_STAGE" -eq 1 ]; then
    STAGED_BIN="$CONFIG_DIR/sing-box"
    SRC_SIZE=$(stat -f%z "$SINGBOX_BIN" 2>/dev/null || echo 0)
    DST_SIZE=$(stat -f%z "$STAGED_BIN" 2>/dev/null || echo -1)
    if [ ! -x "$STAGED_BIN" ] || [ "$SRC_SIZE" != "$DST_SIZE" ] || xattr -p com.apple.quarantine "$STAGED_BIN" >/dev/null 2>&1; then
        TMP_BIN="$CONFIG_DIR/sing-box.tmp.$$"
        if cat "$SINGBOX_BIN" > "$TMP_BIN" && chmod +x "$TMP_BIN"; then
            xattr -d com.apple.quarantine "$TMP_BIN" 2>/dev/null || true
            mv -f "$TMP_BIN" "$STAGED_BIN"
        else
            rm -f "$TMP_BIN" 2>/dev/null || true
        fi
    fi
    SINGBOX_BIN="$STAGED_BIN"
fi

is_port_ready() {
    if command -v nc >/dev/null 2>&1; then
        nc -z -w 1 127.0.0.1 1080 >/dev/null 2>&1
        return $?
    fi
    python3 -c "import socket; s=socket.create_connection(('127.0.0.1', 1080), 0.3); s.close()" >/dev/null 2>&1
}

# 第一步：先启动 sing-box，并探测本地 127.0.0.1:1080 监听就绪
cd "$CONFIG_DIR" || exit 1
nohup "$SINGBOX_BIN" run -c "$CONFIG_FILE" > "$CONFIG_DIR/sing-box.log" 2>&1 &
SB_PID=$!

READY=0
for _ in $(seq 1 80); do
    if ! kill -0 "$SB_PID" 2>/dev/null; then
        break
    fi
    if is_port_ready; then
        sleep 0.1
        if kill -0 "$SB_PID" 2>/dev/null; then
            READY=1
            break
        fi
        break
    fi
    sleep 0.1
done

if [ "$READY" -ne 1 ]; then
    kill -9 "$SB_PID" 2>/dev/null || true
    echo "sing-box failed to start or local port 1080 not ready:" >&2
    tail -n 20 "$CONFIG_DIR/sing-box.log" >&2 2>/dev/null || true
    exit 1
fi

# 第二步：确认内核就绪后再开启系统代理，设置阶段遇中断或失败必回滚 close.sh
PROXY_TOUCHED=0
rollback_on_failure() {
    kill -9 "$SB_PID" 2>/dev/null || true
    if [ "$PROXY_TOUCHED" -eq 1 ] && [ -f "$CLOSE_SCRIPT" ]; then
        /bin/bash "$CLOSE_SCRIPT" "$RESOURCE_DIR" "$CONFIG_DIR" >/dev/null 2>&1 || true
    fi
}
trap 'rollback_on_failure; exit 1' INT TERM

configure_proxy_for_service() {
    local svc="$1"
    PROXY_TOUCHED=1
    networksetup -setwebproxy "$svc" 127.0.0.1 1080 2>/dev/null || return 1
    networksetup -setsecurewebproxy "$svc" 127.0.0.1 1080 2>/dev/null || return 1
    networksetup -setsocksfirewallproxy "$svc" 127.0.0.1 10808 2>/dev/null || return 1
    networksetup -setproxybypassdomains "$svc" 127.0.0.1 localhost 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12 "*.local" 2>/dev/null || true
    networksetup -setwebproxystate "$svc" on 2>/dev/null || return 1
    networksetup -setsecurewebproxystate "$svc" on 2>/dev/null || return 1
    networksetup -setsocksfirewallproxystate "$svc" on 2>/dev/null || return 1
    return 0
}

APPLIED_COUNT=0
while IFS= read -r service; do
    [[ -z "$service" || "$service" == \** ]] && continue
    info=$(networksetup -getinfo "$service" 2>/dev/null || true)
    if echo "$info" | grep -qE "IP address: [0-9]+\.[0-9]+\.[0-9]+\.[0-9]+"; then
        if configure_proxy_for_service "$service"; then
            APPLIED_COUNT=$((APPLIED_COUNT + 1))
        fi
    fi
done < <(networksetup -listallnetworkservices 2>/dev/null | tail -n +2)

# 如果没有检测到带 IP 的服务，回退设置所有非禁用网络接口
if [ "$APPLIED_COUNT" -eq 0 ]; then
    while IFS= read -r service; do
        [[ -z "$service" || "$service" == \** ]] && continue
        if configure_proxy_for_service "$service"; then
            APPLIED_COUNT=$((APPLIED_COUNT + 1))
        fi
    done < <(networksetup -listallnetworkservices 2>/dev/null | tail -n +2)
fi

# 最终复查：若代理未成功配置或 sing-box 在配置期间异常退出，立即回滚清理
if [ "$APPLIED_COUNT" -eq 0 ] || ! kill -0 "$SB_PID" 2>/dev/null; then
    echo "Error: failed to apply system proxy or sing-box exited unexpectedly" >&2
    tail -n 20 "$CONFIG_DIR/sing-box.log" >&2 2>/dev/null || true
    rollback_on_failure
    exit 1
fi

trap - INT TERM
exit 0
