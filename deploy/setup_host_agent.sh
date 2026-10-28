#!/usr/bin/env bash
# ============================================================
# 在宿主机上准备一个 Jenkins「SSH 子节点」，让构建跑在宿主机层面
#
# 相比把 docker.sock 挂进 Jenkins 容器，这个方案的好处：
#   · Jenkins 容器不需要任何特权（不暴露 docker socket）
#   · docker CLI、git、python 都是宿主机原生的，构建上下文路径天然一致
#   · --env-file / -v 都在同一套文件系统里，没有「容器内找不着文件」的坑
#
# 脚本做宿主机侧的准备，最后打印 Jenkins 网页里要填的表单。
#
# 用法：
#   sudo bash deploy/setup_host_agent.sh                 # 准备并打印配置清单
#   sudo bash deploy/setup_host_agent.sh --install-java  # 顺带自动装 JRE
# ============================================================
set -uo pipefail

AGENT_USER="${AGENT_USER:-jenkins}"
AGENT_HOME="${AGENT_HOME:-/opt/jenkins-agent}"
APP_ROOT="${APP_ROOT:-/opt/zeji}"
INSTALL_JAVA=0
[ "${1:-}" = "--install-java" ] && INSTALL_JAVA=1

if [ "$(uname -s)" != "Linux" ]; then
    echo "本脚本要在云服务器的 Linux 宿主机上执行（需要 useradd / sshd / docker 组）。"
    exit 1
fi

echo "==================== 1. 宿主机地址（Jenkins 容器要连它）===================="
# 关键：Jenkins 在容器里时，127.0.0.1 是容器自己，必须填宿主机的地址。
HOST_ADDR=""
DOCKER0="$(ip -4 addr show docker0 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1)"
LAN_IP="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"
NET_MODE=""
if docker inspect jenkins >/dev/null 2>&1; then
    NET_MODE="$(docker inspect -f '{{.HostConfig.NetworkMode}}' jenkins)"
fi

case "$NET_MODE" in
    host)   HOST_ADDR="127.0.0.1";   echo "  Jenkins 用了 --network host，直接填 127.0.0.1" ;;
    *)      HOST_ADDR="${LAN_IP:-$DOCKER0}"
            echo "  推荐填内网 IP：$HOST_ADDR（同机容器可达，不依赖网桥细节）"
            [ -n "$DOCKER0" ] && echo "  备选 docker0 网桥地址：$DOCKER0"
            echo "  备选 host.docker.internal（需重建容器时加 "
            echo "       --add-host=host.docker.internal:host-gateway）" ;;
esac
echo "  Jenkins 容器网络模式：${NET_MODE:-（未找到 jenkins 容器）}"

echo
echo "==================== 2. 子节点账号与权限 ===================="
if ! id "$AGENT_USER" >/dev/null 2>&1; then
    useradd -m -d "$AGENT_HOME" -s /bin/bash "$AGENT_USER" && echo "  已创建用户 $AGENT_USER"
else
    echo "  用户 $AGENT_USER 已存在，复用"
    [ -d "$AGENT_HOME" ] || mkdir -p "$AGENT_HOME"
fi

getent group docker >/dev/null 2>&1 || { echo "  !! 宿主机没有 docker 组，先装好 docker"; exit 1; }
if id -nG "$AGENT_USER" | grep -qw docker; then
    echo "  $AGENT_USER 已在 docker 组"
else
    usermod -aG docker "$AGENT_USER" && echo "  已把 $AGENT_USER 加入 docker 组（SSH 重新登录即生效）"
fi

mkdir -p "$APP_ROOT/app/data" "$APP_ROOT/app/logs" "$APP_ROOT/vendor"
chown -R "$AGENT_USER":"$AGENT_USER" "$AGENT_HOME" "$APP_ROOT"
echo "  已把 $AGENT_HOME 与 $APP_ROOT 归属给 $AGENT_USER"

echo
echo "==================== 3. 依赖检查 ===================="
need_java=1
if command -v java >/dev/null 2>&1; then
    echo "  java: $(java -version 2>&1 | head -1)"
    need_java=0
else
    echo "  java: 缺失（Jenkins 子节点必须有 JRE 才能跑 agent.jar）"
fi
for c in git docker python3; do
    if command -v $c >/dev/null 2>&1; then echo "  $c: $(command -v $c)"; else echo "  $c: 缺失"; fi
done
systemctl is-active --quiet sshd 2>/dev/null && echo "  sshd: 运行中" || \
    echo "  sshd: 未运行或没装（systemctl status sshd 检查一下）"

if [ "$need_java" = "1" ]; then
    if [ "$INSTALL_JAVA" = "1" ]; then
        echo "  > 自动安装 JRE…"
        if command -v apt-get >/dev/null 2>&1; then
            apt-get update -qq && apt-get install -y -qq openjdk-17-jre-headless
        elif command -v yum >/dev/null 2>&1; then
            yum install -y java-17-openjdk-headless
        fi
    else
        echo "  > 请手动安装（或加 --install-java 让我装）："
        echo "      Debian/Ubuntu: apt-get install -y openjdk-17-jre-headless"
        echo "      CentOS/RHEL  : yum install -y java-17-openjdk-headless"
    fi
fi

echo
echo "==================== 4. SSH 密钥 ===================="
sudo -u "$AGENT_USER" mkdir -p "$AGENT_HOME/.ssh" && chmod 700 "$AGENT_HOME/.ssh"
KEY="$AGENT_HOME/.ssh/id_ed25519"
if [ ! -f "$KEY" ]; then
    sudo -u "$AGENT_USER" ssh-keygen -t ed25519 -f "$KEY" -N '' -C 'jenkins-agent' >/dev/null
    echo "  已生成密钥对"
else
    echo "  复用已有密钥 $KEY"
fi
touch "$AGENT_HOME/.ssh/authorized_keys"
grep -qF "$(cat "$KEY.pub")" "$AGENT_HOME/.ssh/authorized_keys" 2>/dev/null || \
    cat "$KEY.pub" >> "$AGENT_HOME/.ssh/authorized_keys"
chmod 600 "$AGENT_HOME/.ssh/authorized_keys"
chown -R "$AGENT_USER":"$AGENT_USER" "$AGENT_HOME/.ssh"
echo "  公钥已写入 authorized_keys"

echo
echo "==================== 5. 到 Jenkins 网页填这些 ===================="
cat <<TIP
Manage Jenkins → Nodes → New Node（固定节点）

  名称(Name)              : host
  远程工作目录(Remote root): $AGENT_HOME
  标签(Labels)            : host          ← Jenkinsfile 里的 AGENT_LABEL 要和它一致
  用法(Usage)             : 只允许绑定到该节点的任务
  启动方式(Launch method) : Launch agents via SSH
     Host                 : $HOST_ADDR
     Credentials          : 新建 SSH Username with private key
                            用户名: $AGENT_USER
                            私钥  : 直接粘贴下面那一段（含首尾行）
     Host Key Verification: Non verifying Verification Strategy（图省事）
                            或 Known hosts file（更安全）

TIP
echo "----- 私钥开始（整段复制到 Jenkins 凭据的 Private Key 里）-----"
cat "$KEY"
echo "----- 私钥结束 -----"
echo
echo "保存后点节点 → 日志，看到 Agent successfully connected 即成功。"
echo "然后 Jenkinsfile 里 AGENT_LABEL 填 host："
echo "    agent { label \"\${params.AGENT_LABEL}\" }   // 参数默认值 host"
