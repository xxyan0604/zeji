#!/usr/bin/env bash
# =============================================================================
# 修复 docker build 时 apt-get 失败（exit 100）—— 常见原因一键修
# 用法：sudo bash deploy/fix-docker-dns.sh
# 作用：配置 Docker 守护进程 DNS + 镜像加速器（会重启 docker）。
# =============================================================================
set -euo pipefail

if [ "$(id -u)" != "0" ]; then
    echo "!! 需要 root，请用：sudo bash $0" >&2
    exit 1
fi

DAEMON_JSON=/etc/docker/daemon.json

echo "==> 备份现有配置（若有）"
if [ -f "$DAEMON_JSON" ]; then
    cp -a "$DAEMON_JSON" "${DAEMON_JSON}.bak.$(date +%s)"
    echo "    已备份到 ${DAEMON_JSON}.bak.*"
fi

echo "==> 写入 /etc/docker/daemon.json"
mkdir -p /etc/docker
cat > "$DAEMON_JSON" <<'EOF'
{
  "dns": ["223.5.5.5", "119.29.29.29", "8.8.8.8"],
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://dockerproxy.com"
  ],
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
EOF
cat "$DAEMON_JSON"

echo
echo "==> 重启 Docker"
systemctl daemon-reload
systemctl restart docker
sleep 2

echo
echo "==> 验证：容器内 DNS 解析"
if docker run --rm alpine:3.19 sh -c 'nslookup deb.debian.org >/dev/null 2>&1 && echo "解析成功 ✅" || echo "解析失败 ❌"'; then
    :
fi

echo
echo "==> 验证：容器内 apt-get update"
docker run --rm debian:12-slim sh -c 'apt-get update' 2>&1 | tail -8

echo
echo "==> 完成。现在重新构建："
echo "    cd $(pwd) && docker build -t zeji:latest ."
