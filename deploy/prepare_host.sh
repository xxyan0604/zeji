#!/usr/bin/env bash
# ============================================================
# 云服务器一次性初始化（只需跑一次）
#
#   1) 建部署目录 /opt/zeji/app（data / logs / zeji.env）
#   2) 从现有容器迁移 data、config.ini（避免登录态与知识库丢失）
#   3) 把 jenkins 用户加入 docker 组，使其能执行 docker 命令
#   4) 检查 GitHub 可达性（私有仓库拉取是否顺畅）
#
# 用法：sudo bash deploy/prepare_host.sh
#       sudo bash deploy/prepare_host.sh --migrate-from zeji   # 从已有容器迁移
# ============================================================
set -uo pipefail

APP_DIR="${APP_DIR:-/opt/zeji/app}"
VENDOR_CACHE="${VENDOR_CACHE:-/opt/zeji/vendor}"
MIGRATE_FROM="${MIGRATE_FROM:-}"

echo "===== 1. 部署目录 ====="
mkdir -p "$APP_DIR/data" "$APP_DIR/logs" "$VENDOR_CACHE"
echo "   $APP_DIR/data  $APP_DIR/logs  $VENDOR_CACHE 已就绪"

echo
echo "===== 2. 从现有容器迁移数据（可选）====="
if [ -n "$MIGRATE_FROM" ] && docker inspect "$MIGRATE_FROM" >/dev/null 2>&1; then
    for f in secret.json kb.json; do
        if docker exec "$MIGRATE_FROM" test -f "/app/data/$f" 2>/dev/null; then
            docker cp "$MIGRATE_FROM:/app/data/$f" "$APP_DIR/data/$f" && \
                echo "   已迁移 data/$f"
        fi
    done
    if docker exec "$MIGRATE_FROM" test -f /app/config.ini 2>/dev/null; then
        docker cp "$MIGRATE_FROM:/app/config.ini" "$APP_DIR/config.ini" && \
            echo "   已迁移 config.ini"
    fi
    echo "   导出原容器环境变量 -> $APP_DIR/zeji.env.from-old（请人工挑需要的）"
    docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' \
        "$MIGRATE_FROM" > "$APP_DIR/zeji.env.from-old" 2>/dev/null || true
else
    echo "   跳过（未指定 --migrate-from，或容器不存在）"
fi

if [ ! -f "$APP_DIR/zeji.env" ]; then
    cat > "$APP_DIR/zeji.env" <<'EOF'
# 运行期环境变量（不要提交到 git）
ZEJI_PASSWORD=
ZEJI_LLM_API_KEY=
ZEJI_LOG_FILE=logs/access.log
TZ=Asia/Shanghai
EOF
    chmod 600 "$APP_DIR/zeji.env"
    echo "   已生成 $APP_DIR/zeji.env 模板，请填入口令与 Key"
fi

echo
echo "===== 3. Jenkins 的 docker 权限 ====="
if id jenkins >/dev/null 2>&1; then
    if id -nG jenkins | grep -qw docker; then
        echo "   jenkins 已在 docker 组"
    else
        usermod -aG docker jenkins && echo "   已把 jenkins 加入 docker 组（需重启 Jenkins 生效）"
    fi
else
    echo "   未发现 jenkins 用户（Jenkins 可能跑在容器里）。"
    echo "   容器化 Jenkins 请确认启动时挂载了："
    echo "     -v /var/run/docker.sock:/var/run/docker.sock"
    echo "   并在镜像里安装 docker CLI（apt-get install docker.io 或挂载官方二进制）"
fi
echo "   自检命令：sudo -u jenkins docker info >/dev/null && echo OK || echo FAILED"

echo
echo "===== 4. GitHub 可达性 ====="
if timeout 25 git ls-remote https://github.com/xxyan0604/zeji.git >/dev/null 2>&1; then
    echo "   直连 GitHub 正常"
else
    echo "   !! 直连 GitHub 超时/失败。国内云服务器常见，处理方式三选一："
    echo "      a) 给 git 配代理：git config --global http.proxy http://<host>:<port>"
    echo "      b) 在 Jenkins『系统配置 → HTTP Proxy』里填代理"
    echo "      c) 改用轮询 SCM（Jenkins 主动拉，仍需要能访问 GitHub）"
fi

echo
echo "===== 完成 ====="
echo "接下来：把 vendor/ 放到 $VENDOR_CACHE（从本机 scp 上去最快）："
echo "    scp -r vendor/* root@<服务器>:$VENDOR_CACHE/"
echo "或在服务器上在线生成一次（需访问 Debian 镜像站 + PyPI）："
echo "    DEB_MIRROR=https://mirrors.tuna.tsinghua.edu.cn/debian python3 scripts/update_vendor.py"
