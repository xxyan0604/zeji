#!/usr/bin/env bash
# =============================================================================
# CentOS 7 部署环境自查脚本
# 用法：bash centos7-check.sh
# 作用：只读检查，不改动系统。逐项告诉你构建镜像前是否还有坑。
# =============================================================================
set -u

pass() { printf "  \033[32m[ OK ]\033[0m %s\n" "$1"; }
warn() { printf "  \033[33m[WARN]\033[0m %s\n" "$1"; }
fail() { printf "  \033[31m[FAIL]\033[0m %s\n" "$1"; }
info() { printf "  \033[36m[INFO]\033[0m %s\n" "$1"; }

echo "=============================================================="
echo " CentOS 7 部署环境自查"
echo "=============================================================="

# ---------- 1. 系统版本 ----------
echo
echo "[1/7] 操作系统"
if [ -f /etc/redhat-release ]; then
    info "$(cat /etc/redhat-release)"
fi
info "内核：$(uname -r)"

# ---------- 2. Docker 是否存在及版本 ----------
echo
echo "[2/7] Docker"
if ! command -v docker >/dev/null 2>&1; then
    fail "未安装 docker，请先安装 Docker CE（见下方提示）"
    DOCKER_OK=0
else
    DOCKER_OK=1
    DV=$(docker version --format '{{.Server.Version}}' 2>/dev/null || echo "")
    if [ -z "$DV" ]; then
        fail "docker 命令存在但无法连接守护进程（daemon 没启动？权限不足？）"
        info "试试：systemctl status docker"
        DOCKER_OK=0
    else
        info "Docker Engine 版本：$DV"
        MAJOR=${DV%%.*}
        if [ "$MAJOR" -ge 20 ] 2>/dev/null; then
            pass "版本 >= 20.10，支持本项目的 Dockerfile 全部语法"
        elif [ "$MAJOR" -ge 17 ] 2>/dev/null; then
            warn "版本 $DV 偏旧，建议升级到 24+（拉新基础镜像可能报 manifest unknown）"
        else
            fail "版本 $DV 过旧（CentOS 自带源），必须升级，否则无法拉取 python:3.12 镜像"
        fi
    fi
fi

# ---------- 3. 守护进程运行状态 ----------
echo
echo "[3/7] Docker 守护进程"
if systemctl is-active --quiet docker 2>/dev/null; then
    pass "docker 服务运行中"
    if systemctl is-enabled --quiet docker 2>/dev/null; then
        pass "已设置开机自启"
    else
        warn "未设置开机自启，建议：systemctl enable docker"
    fi
else
    fail "docker 服务未运行，执行：systemctl start docker"
fi

# ---------- 4. 镜像加速器 ----------
echo
echo "[4/7] 镜像加速器（国内服务器强烈建议配置）"
DAEMON_JSON=/etc/docker/daemon.json
if [ -f "$DAEMON_JSON" ]; then
    if grep -q "registry-mirrors" "$DAEMON_JSON"; then
        pass "已配置 registry-mirrors"
        info "内容：$(tr -d '\n' < "$DAEMON_JSON" | head -c 300)"
    else
        warn "daemon.json 存在但未配置镜像加速，国内拉镜像会很慢"
        MIRROR_NEED=1
    fi
else
    warn "无 /etc/docker/daemon.json，国内拉镜像会很慢"
    MIRROR_NEED=1
fi
if [ "${MIRROR_NEED:-0}" = "1" ]; then
    info "建议写入："
    info '  { "registry-mirrors": ["https://docker.m.daocloud.io", "https://dockerproxy.com"] }'
    info "然后：systemctl daemon-reload && systemctl restart docker"
fi

# ---------- 5. 磁盘空间 ----------
echo
echo "[5/7] 磁盘空间（镜像约 300-400MB，构建期峰值约 1GB）"
AVAIL_KB=$(df -Pk /var/lib 2>/dev/null | awk 'NR==2{print $4}')
if [ -n "${AVAIL_KB:-}" ]; then
    AVAIL_GB=$((AVAIL_KB / 1024 / 1024))
    info "/var/lib 可用：${AVAIL_GB} GB"
    if [ "$AVAIL_GB" -ge 3 ] 2>/dev/null; then
        pass "空间充足"
    elif [ "$AVAIL_GB" -ge 1 ] 2>/dev/null; then
        warn "空间偏紧，建议清理：docker system prune -a"
    else
        fail "空间不足，请先释放磁盘"
    fi
fi

# ---------- 6. 网络连通性 ----------
echo
echo "[6/7] 镜像仓库连通性"
if curl -s -m 8 -o /dev/null -w "%{http_code}" https://registry-1.docker.io/v2/ 2>/dev/null | grep -qE "200|401"; then
    pass "可访问 Docker Hub"
else
    warn "访问 Docker Hub 超时（国内常见），务必配置镜像加速器，或用 docker save/load 方式导入"
fi

# ---------- 7. 项目文件完整性 ----------
echo
echo "[7/7] 项目文件"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
NEED="Dockerfile requirements.txt app.py jishi.xlsx src/pdf.py web/index.html"
MISSING=0
for f in $NEED; do
    if [ -f "$HERE/$f" ]; then
        pass "$f"
    else
        fail "缺少 $f"
        MISSING=1
    fi
done
if [ "$MISSING" = "0" ]; then
    info "项目根目录：$HERE"
fi

echo
echo "=============================================================="
echo " 自查结束。若上面全是 OK/INFO，可直接执行："
echo "   cd $HERE && docker build -t zeji:latest ."
echo "=============================================================="
