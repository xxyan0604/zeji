#!/usr/bin/env bash
# ============================================================
# 用新镜像替换运行中的容器（带健康检查 + 自动回滚）
#
# 前置：镜像已在本机构建好（zeji:<tag>、zeji:latest）
# 环境变量：
#   APP_DIR=/opt/zeji/app        部署目录（data/ logs/ config.ini zeji.env 都在这）
#   IMAGE_NAME=zeji  IMAGE_TAG=<git短sha>
#   CONTAINER_NAME=zeji  HOST_PORT=8000
#
# 目录约定（重要，数据不能丢）：
#   $APP_DIR/data       登录密钥 secret.json + 知识库 kb.json
#   $APP_DIR/logs       访问日志
#   $APP_DIR/config.ini 可选，含 LLM Key（不存在则只用环境变量）
#   $APP_DIR/zeji.env   运行期环境变量（口令 / Key）
#
# 用法：IMAGE_TAG=abc1234 bash deploy/deploy.sh
# ============================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/zeji/app}"
IMAGE_NAME="${IMAGE_NAME:-zeji}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
CONTAINER_NAME="${CONTAINER_NAME:-zeji}"
HOST_PORT="${HOST_PORT:-8000}"
IMAGE="${IMAGE_NAME}:${IMAGE_TAG}"

echo "== 部署 ${IMAGE} =="

# ---- 1. 目录与环境变量文件 ----
mkdir -p "$APP_DIR/data" "$APP_DIR/logs"
ENV_FILE="$APP_DIR/zeji.env"
if [ ! -f "$ENV_FILE" ] && [ -f /.dockerenv ]; then
    # --env-file 是 docker CLI 读的（不是 daemon），CLI 跑在 Jenkins 容器里时
    # 读的是容器内路径；卷路径才是 daemon 解析的宿主机路径。两者不要混为一谈。
    echo "!! 在容器内执行，却找不到 $ENV_FILE"
    echo "   卷路径由 daemon 解析（指向宿主机），但 --env-file 由 CLI 读取（指向容器内）。"
    echo "   请给 Jenkins 容器补挂载：-v ${APP_ROOT:-/opt/zeji}:${APP_ROOT:-/opt/zeji}"
    echo "   （可用 bash deploy/jenkins_container_setup.sh 自动处理）"
    exit 1
fi
if [ ! -f "$ENV_FILE" ]; then
    echo "> 未找到 $ENV_FILE，生成模板（首次部署请填好口令后再构建）"
    cat > "$ENV_FILE" <<'EOF'
# 运行期环境变量（不要提交到 git；docker run --env-file 读取）
# 登录口令；留空则首次启动自动生成并打印到容器日志
ZEJI_PASSWORD=
# DeepSeek Key；留空则自动降级为纯规则引擎，功能不受影响
ZEJI_LLM_API_KEY=
ZEJI_LOG_FILE=logs/access.log
TZ=Asia/Shanghai
EOF
    chmod 600 "$ENV_FILE"
fi

# ---- 2. 记住当前版本，供回滚 ----
if docker image inspect "${IMAGE_NAME}:latest" >/dev/null 2>&1; then
    docker tag "${IMAGE_NAME}:latest" "${IMAGE_NAME}:previous" 2>/dev/null || true
fi

# ---- 3. 组装运行参数 ----
RUN_ARGS=(--restart unless-stopped
          --env-file "$ENV_FILE"
          -p "${HOST_PORT}:8000"
          -v "${APP_DIR}/data:/app/data"
          -v "${APP_DIR}/logs:/app/logs")
if [ -f "$APP_DIR/config.ini" ]; then
    RUN_ARGS+=(-v "${APP_DIR}/config.ini:/app/config.ini:ro")
fi

# ---- 4. 换容器 ----
echo "> 停止并移除旧容器 ${CONTAINER_NAME}"
docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true

echo "> 启动新容器"
docker run -d --name "$CONTAINER_NAME" "${RUN_ARGS[@]}" "$IMAGE" >/dev/null

# ---- 5. 健康检查（容器内自检，不依赖宿主机 curl）----
ok=0
for i in $(seq 1 30); do
    if docker exec "$CONTAINER_NAME" python -c \
        "import urllib.request,sys;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3)" \
        >/dev/null 2>&1; then
        ok=1
        break
    fi
    sleep 2
done

if [ "$ok" = "1" ]; then
    echo "> 健康检查通过（第 $i 次探测）"
else
    echo "!! 新容器 60 秒内未通过健康检查，回滚到上一个版本"
    docker logs --tail 40 "$CONTAINER_NAME" 2>&1 || true
    docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
    if docker image inspect "${IMAGE_NAME}:previous" >/dev/null 2>&1; then
        docker tag "${IMAGE_NAME}:previous" "${IMAGE_NAME}:latest"
        docker run -d --name "$CONTAINER_NAME" "${RUN_ARGS[@]}" \
            "${IMAGE_NAME}:latest" >/dev/null
        echo "> 已回滚并重启旧版本"
    else
        echo "!! 没有可回滚的旧版本，请手动排查"
    fi
    exit 1
fi

# ---- 6. 清理悬空镜像，保留 latest / previous / 当前 tag ----
docker image prune -f >/dev/null 2>&1 || true

echo "== 部署完成 =="
docker ps --filter "name=${CONTAINER_NAME}" --format \
    "容器 {{.Names}} | 镜像 {{.Image}} | 状态 {{.Status}} | 端口 {{.Ports}}"
