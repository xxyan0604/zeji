#!/usr/bin/env bash
# ============================================================
# 让「Docker 部署的 Jenkins」具备构建与部署能力
#
# 容器化的 Jenkins 默认缺三样东西，缺一个流水线就跑不通：
#   1) docker 命令      —— 官方镜像里没有 docker CLI
#   2) docker socket    —— 没有 /var/run/docker.sock 就控制不了宿主机的 daemon
#   3) docker 组 GID    —— socket 属 root:docker，容器内 jenkins 用户不在该组会
#                          permission denied（--group-add 解决）
#
# 另外还有个隐蔽陷阱：docker CLI 的 --env-file 是「客户端读文件」，
# 而 -v 卷路径是「daemon 端解析」。CLI 跑在容器里时，
#   -v /opt/zeji/app/data:/app/data     -> daemon 解析，读的是宿主机路径 ✓
#   --env-file /opt/zeji/app/zeji.env   -> CLI 读取，读的是容器内路径 ✗
# 所以必须把 /opt/zeji 也挂进 Jenkins 容器，两边路径一致才不会踩坑。
#
# 用法：
#   sudo bash deploy/jenkins_container_setup.sh            # 只诊断并打印建议命令
#   sudo bash deploy/jenkins_container_setup.sh --apply    # 自动重建（旧容器改名保留）
# ============================================================
set -uo pipefail

JENKINS_NAME="${JENKINS_NAME:-jenkins}"
APP_ROOT="/opt/zeji"

echo "==================== 诊断 Jenkins 容器 ===================="
if ! docker inspect "$JENKINS_NAME" >/dev/null 2>&1; then
    echo "!! 没找到名为 $JENKINS_NAME 的容器。"
    echo "   用 JENKINS_NAME=你的容器名 bash $0 指定，或先确认 docker ps -a"
    exit 1
fi

INSPECT() { docker inspect -f "$1" "$JENKINS_NAME" 2>/dev/null; }
MOUNTS="$(INSPECT '{{range .Mounts}}{{println .Source .Destination}}{{end}}')"

has_socket=0; has_cli=0; has_approot=0
echo "$MOUNTS" | grep -q "/var/run/docker.sock" && has_socket=1
echo "$MOUNTS" | grep -qE "/usr/bin/docker|/usr/local/bin/docker" && has_cli=1
echo "$MOUNTS" | grep -q "^$APP_ROOT $APP_ROOT$" && has_approot=1

DOCKER_GID="$(getent group docker | cut -d: -f3)"
[ -n "$DOCKER_GID" ] || echo "!! 宿主机没有 docker 组，稍后 --group-add 会失效"

printf "  docker socket 挂载 : %s\n" "$([ $has_socket = 1 ] && echo 已有 || echo 缺失)"
printf "  docker CLI    挂载 : %s\n" "$([ $has_cli = 1 ] && echo 已有 || echo 缺失)"
printf "  %-18s: %s\n" "$APP_ROOT 挂载" "$([ $has_approot = 1 ] && echo 已有 || echo 缺失)"
echo "  宿主机 docker 组 GID: ${DOCKER_GID:-未找到}"
echo "  镜像: $(INSPECT '{{.Config.Image}}')"
if [ $has_socket = 1 ] && [ $has_cli = 1 ]; then
    echo "  实测: $(docker exec -u jenkins "$JENKINS_NAME" docker ps >/dev/null 2>&1 && echo '容器内 docker 可用 ✓' || echo '容器内 docker 仍不可用（多半是组权限）')"
fi

if [ $has_socket = 1 ] && [ $has_cli = 1 ] && [ $has_approot = 1 ]; then
    echo
    echo "== 环境已就绪，无需重建 =="
    exit 0
fi

# ---------------- 拼装重建命令（沿用原来的卷与端口，只补缺失项）----------------
IMAGE="$(INSPECT '{{.Config.Image}}')"
RESTART="$(INSPECT '{{.HostConfig.RestartPolicy.Name}}')"
[ -n "$RESTART" ] && [ "$RESTART" != "no" ] && RS="--restart $RESTART" || RS=""

# 端口：容器端口 -> 宿主机端口
PORTS=""
while read -r line; do
    [ -n "$line" ] || continue
    cport="${line%%/*}"; hport="$(INSPECT "{{(index (index .NetworkSettings.Ports \"$line\") 0).HostPort}}")"
    [ -n "$hport" ] && PORTS="$PORTS -p $hport:$cport"
done < <(INSPECT '{{range $p,$v := .NetworkSettings.Ports}}{{println $p}}{{end}}')

# 卷：保留原有挂载（跳过 socket / docker 二进制，稍后统一重新加）
VOLS=""
while read -r src dst; do
    [ -n "$src" ] || continue
    case "$dst" in
        /var/run/docker.sock|/usr/bin/docker|/usr/local/bin/docker) continue ;;
    esac
    case "$src" in /var/run/docker.sock|*/bin/docker) continue ;; esac
    VOLS="$VOLS -v $src:$dst"
done < <(echo "$MOUNTS")

DOCKER_BIN="$(realpath "$(command -v docker)" 2>/dev/null || echo /usr/bin/docker)"

NEW_CMD="docker run -d --name $JENKINS_NAME $RS \\
  --group-add ${DOCKER_GID:-$(getent group docker | cut -d: -f3)} \\
  -v /var/run/docker.sock:/var/run/docker.sock \\
  -v $DOCKER_BIN:/usr/bin/docker \\
  -v $APP_ROOT:$APP_ROOT \\"
[ -n "$PORTS" ] && NEW_CMD="$NEW_CMD
  $PORTS \\"
[ -n "$VOLS" ] && NEW_CMD="$NEW_CMD
  $VOLS \\"
NEW_CMD="$NEW_CMD
  $IMAGE"

echo
echo "==================== 建议的重建命令 ===================="
echo "$NEW_CMD"
echo
echo "说明：会保留原有端口映射与数据卷，只补上 socket / docker CLI / $APP_ROOT。"

if [ "${1:-}" != "--apply" ]; then
    echo
    echo "确认无误后加 --apply 自动执行（旧容器会改名为 ${JENKINS_NAME}-bak 保留，不会删）。"
    exit 0
fi

echo
echo "==================== 执行重建 ===================="
mkdir -p "$APP_ROOT/app" "$APP_ROOT/vendor"
echo "> 停止并重命名旧容器 -> ${JENKINS_NAME}-bak"
docker stop "$JENKINS_NAME" >/dev/null
docker rename "$JENKINS_NAME" "${JENKINS_NAME}-bak" || {
    echo "!! 重命名失败（可能已存在同名备份），先手动处理"; exit 1; }

echo "> 启动新容器"
eval "$NEW_CMD" || { echo "!! 启动失败，回滚：docker rename ${JENKINS_NAME}-bak $JENKINS_NAME && docker start $JENKINS_NAME"; exit 1; }

echo "> 等待 Jenkins 启动…"
for i in $(seq 1 30); do
    docker exec -u jenkins "$JENKINS_NAME" docker ps >/dev/null 2>&1 && break
    sleep 3
done

echo "> 验证（容器内 jenkins 用户执行 docker）"
if docker exec -u jenkins "$JENKINS_NAME" docker ps >/dev/null 2>&1; then
    echo "   ✓ 容器内的 Jenkins 已经能操作宿主机 docker"
    docker exec -u jenkins "$JENKINS_NAME" docker images --format '   {{.Repository}}:{{.Tag}}' | head -5
else
    echo "   ✗ 仍然失败，看日志：docker logs $JENKINS_NAME；"
    echo "     若报 'docker: not found' 说明挂载的二进制不可执行，改用容器内安装："
    echo "     docker exec -u root $JENKINS_NAME bash -c 'apt-get update && apt-get install -y docker.io'"
fi

echo
echo "==================== 下一步 ===================="
echo "1) 把 /opt/zeji/app/zeji.env 填好（口令 / API Key）"
echo "2) 从本机传离线构建资源：scp -r vendor/* root@<服务器IP>:$APP_ROOT/vendor/"
echo "3) Jenkins 网页里建 Pipeline 任务，Webhook 填 http://<公网IP>:8080/github-webhook/"
echo "   （安全组放行 8080；Jenkins Location 里的 Jenkins URL 也要写成公网地址）"
