#!/usr/bin/env bash
# =============================================================================
# 诊断 docker build 中 apt-get 失败（exit 100）
# 用法：bash deploy/diagnose-apt.sh
# 作用：只读诊断，不改系统。
# =============================================================================
set -u
echo "=============================================================="
echo " docker build apt-get 失败诊断（exit 100）"
echo "=============================================================="

echo
echo "[1/6] 宿主机系统"
cat /etc/redhat-release 2>/dev/null || cat /etc/os-release 2>/dev/null | head -3

echo
echo "[2/6] 宿主机能否解析/访问外网（容器网络的 DNS 基础）"
for host in deb.debian.org security.debian.org registry-1.docker.io; do
    if getent hosts "$host" >/dev/null 2>&1; then
        echo "  [ OK ] DNS 解析 $host → $(getent hosts "$host" | awk '{print $1}' | head -1)"
    else
        echo "  [FAIL] 无法解析 $host（DNS 问题）"
    fi
done

echo
echo "[3/6] 宿主机 Docker 的 DNS 配置"
if [ -f /etc/docker/daemon.json ]; then
    echo "  /etc/docker/daemon.json:"
    sed 's/^/    /' /etc/docker/daemon.json
    if grep -q '"dns"' /etc/docker/daemon.json; then
        echo "  → 已配置容器 DNS"
    else
        echo "  → 未配置 dns，容器可能沿用宿主机 resolv.conf（CentOS 7 常见：只有内网 DNS）"
    fi
else
    echo "  [WARN] 无 /etc/docker/daemon.json"
fi
echo "  宿主机 /etc/resolv.conf:"
grep -E '^\s*nameserver' /etc/resolv.conf 2>/dev/null | sed 's/^/    /'

echo
echo "[4/6] 直接测试容器内网络（用 alpine 拉取 + ping）"
if docker run --rm alpine:3.19 sh -c 'cat /etc/resolv.conf; echo "---"; nslookup deb.debian.org 2>/dev/null || getent hosts deb.debian.org' 2>&1 | head -20; then
    echo "  → 上面是容器内 DNS 结果"
else
    echo "  [WARN] alpine 测试失败（可能拉不到镜像，本身也是网络问题）"
fi

echo
echo "[5/6] 测试容器内能否访问 Debian 源（关键，模拟 apt-get update）"
docker run --rm debian:12-slim sh -c '
    echo "--- 容器内 resolv.conf ---"
    cat /etc/resolv.conf
    echo "--- 尝试访问 deb.debian.org ---"
    if command -v curl >/dev/null 2>&1; then
        curl -sS -m 10 -o /dev/null -w "HTTP %{http_code}\n" http://deb.debian.org/debian/ || echo "curl 失败"
    else
        echo "(debian:12-slim 无 curl，改用 apt-get update 测试)"
    fi
' 2>&1 | head -30

echo
echo "[6/6] 实测 python:3.12-slim-bookworm 里跑 apt-get update"
docker run --rm python:3.12-slim-bookworm sh -c 'apt-get update' 2>&1 | tail -25

echo
echo "=============================================================="
echo " 诊断结束。对照上面的输出："
echo "  - [2]/[3] 显示 DNS 解析失败 → 是宿主机 DNS 问题，用方案 A"
echo "  - [4]/[5] 容器内访问超时但宿主机正常 → Docker DNS 问题，用方案 A"
echo "  - [6] 报 'GPG error' / 'not valid yet' / 'EXPKEYSIG' → 用方案 B"
echo "  - [6] 报 'Temporary failure resolving' → 用方案 A"
echo "  - 全都正常但构建仍失败 → 用方案 C（换国内完整镜像源）"
echo "=============================================================="
