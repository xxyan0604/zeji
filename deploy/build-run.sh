#!/usr/bin/env bash
# =============================================================================
# CentOS 7 一键构建并启动（Docker 26.x 验证通过）
# 用法：
#   bash build-run.sh                                     # 构建并用随机口令启动
#   ZEJI_PASSWORD=你的口令 bash build-run.sh               # 构建并指定登录口令
#   APT_MIRROR=mirrors.aliyun.com bash build-run.sh        # apt 源换国内镜像（网络不通时用）
# =============================================================================
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"

IMAGE="zeji:latest"
NAME="zeji"
PORT="${PORT:-8000}"
PASSWORD="${ZEJI_PASSWORD:-}"
APT_MIRROR="${APT_MIRROR:-}"

echo "==> 项目目录：$HERE"
echo "==> 检查 Docker"
if ! command -v docker >/dev/null 2>&1; then
    echo "!! 未安装 docker，请先安装 Docker CE" >&2
    exit 1
fi
docker version --format '    Engine {{.Server.Version}}'

echo
if [ -n "$APT_MIRROR" ]; then
    echo "==> 构建镜像 $IMAGE（APT 源 → $APT_MIRROR）"
    docker build --build-arg "APT_MIRROR=$APT_MIRROR" -t "$IMAGE" .
else
    echo "==> 构建镜像 $IMAGE（官方 APT 源；若 apt 超时请改用 APT_MIRROR=mirrors.aliyun.com）"
    docker build -t "$IMAGE" .
fi

echo
echo "==> 移除同名旧容器（若有）"
docker rm -f "$NAME" >/dev/null 2>&1 || true

echo
echo "==> 启动容器"
mkdir -p "$HERE/data"
ARGS=(
    -d
    --name "$NAME"
    -p "${PORT}:8000"
    --restart unless-stopped
    -e "TZ=Asia/Shanghai"
    -v "$HERE/data:/app/data"
)
if [ -n "$PASSWORD" ]; then
    ARGS+=(-e "ZEJI_PASSWORD=$PASSWORD")
fi
docker run "${ARGS[@]}" "$IMAGE"

echo
echo "==> 等待健康检查"
for i in $(seq 1 30); do
    CODE=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:${PORT}/api/health" 2>/dev/null || echo "000")
    if [ "$CODE" = "200" ]; then
        echo "    /api/health → 200 ✅"
        break
    fi
    sleep 1
    if [ "$i" = "30" ]; then
        echo "    健康检查超时，查看日志：docker logs $NAME"
    fi
done

echo
echo "==> 完成"
echo "    公 开 页：http://<服务器IP>:${PORT}/"
echo "    管理后台：http://<服务器IP>:${PORT}/admin"
if [ -z "$PASSWORD" ]; then
    echo
    echo "    未指定口令，从日志里取（首次启动自动生成）："
    echo "      docker logs $NAME 2>&1 | grep -A1 '访问口令'"
fi
echo
echo "    记得在云服务器安全组放行 ${PORT} 端口。"
