#!/bin/bash

CONFIG_DIR="${2:-$HOME/Library/Application Support/XieXieVPN}"
CONFIG_FILE="$CONFIG_DIR/config.json"

# 仅终止本客户端的 sing-box 进程，避免误杀用户自有代理核心
pkill -TERM -f "sing-box run -c $CONFIG_FILE" 2>/dev/null || true
pkill -TERM -f "sing-box run -c.*XieXieVPN/config.json" 2>/dev/null || true
sleep 0.2
pkill -9 -f "sing-box run -c $CONFIG_FILE" 2>/dev/null || true
pkill -9 -f "sing-box run -c.*XieXieVPN/config.json" 2>/dev/null || true

is_our_proxy() {
    local info="$1"
    local port="$2"
    echo "$info" | grep -q "^Enabled: Yes$" \
        && echo "$info" | grep -q "^Server: 127\.0\.0\.1$" \
        && echo "$info" | grep -q "^Port: ${port}$"
}

# 仅关闭指向本客户端端口 (127.0.0.1:1080 / 10808) 的系统代理，不误伤用户自有代理
while IFS= read -r service; do
    [[ -z "$service" || "$service" == \** ]] && continue
    web_info=$(networksetup -getwebproxy "$service" 2>/dev/null || true)
    if is_our_proxy "$web_info" "1080"; then
        networksetup -setwebproxystate "$service" off 2>/dev/null || true
    fi
    sec_info=$(networksetup -getsecurewebproxy "$service" 2>/dev/null || true)
    if is_our_proxy "$sec_info" "1080"; then
        networksetup -setsecurewebproxystate "$service" off 2>/dev/null || true
    fi
    socks_info=$(networksetup -getsocksfirewallproxy "$service" 2>/dev/null || true)
    if is_our_proxy "$socks_info" "10808"; then
        networksetup -setsocksfirewallproxystate "$service" off 2>/dev/null || true
    fi
done < <(networksetup -listallnetworkservices 2>/dev/null | tail -n +2)

exit 0
