# ============================================================
# 择吉历法 Web 服务镜像
#
# 构建：docker build -t zeji:latest .
#       国内服务器若 apt 超时：docker build --build-arg APT_MIRROR=mirrors.aliyun.com -t zeji:latest .
# 运行：docker run -d --name zeji -p 8000:8000 \
#         -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" \
#         -e ZEJI_PASSWORD=你的口令 -e ZEJI_LLM_API_KEY=sk-xxx \
#         --restart unless-stopped zeji:latest
#
# 镜像内是 Debian 12（bookworm），与宿主机发行版无关，只要 Docker >= 20.10。
# ============================================================

# 固定小版本，避免 slim 浮动标签日后漂移导致构建结果不一致
FROM python:3.12-slim-bookworm

# 构建时可选：把 Debian 官方源换成指定镜像（留空则先试官方，失败后自动回退国内镜像）
ARG APT_MIRROR=""
# 构建时可选：pip 源（国内服务器建议 --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple）
ARG PIP_INDEX_URL=""
# 仅作为元信息，方便 docker inspect 查看
ARG BUILD_DATE=""
ARG VCS_REF=""

LABEL org.opencontainers.image.title="zeji" \
      org.opencontainers.image.description="择吉历法 Web 服务" \
      org.opencontainers.image.created="$BUILD_DATE" \
      org.opencontainers.image.revision="$VCS_REF"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=Asia/Shanghai \
    PORT=8000

WORKDIR /app

# ------------------------------------------------------------
# 中文字体：PDF 生成必需，缺失会直接报错「未找到系统中文字体」
#   fonts-wqy-zenhei  -> /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc  （黑体，标题/表头）
#   fonts-arphic-uming-> /usr/share/fonts/truetype/arphic/uming.ttc    （宋体，正文/表格）
# 这两个路径与 src/pdf.py 里的字体回退链一一对应，不要随意换包名。
#
# 网络相关（这步是唯一会联网下载系统包的步骤，之前卡在这里 13 分钟）：
#   - 所有 apt 操作都带 10s 超时 + 最多重试 2 次，拉不动就快速报错，不再无限等待
#   - 官方源不通时自动依次回退国内镜像，无需手工传 --build-arg
#   - 想直接指定源：docker build --build-arg APT_MIRROR=mirrors.aliyun.com -t zeji:latest .
# ------------------------------------------------------------
RUN set -eux; \
    # 0) DNS 兜底：容器内 DNS 解析不通（常见：宿主机 resolv.conf 指向内网/被墙 DNS）
    #    时改用公共 DNS。/etc/resolv.conf 是 docker 的 bind mount，改动只在本层有效，
    #    所以每层用到网络的地方都要单独处理一次。
    if ! python -c "import socket;socket.gethostbyname('deb.debian.org')" 2>/dev/null; then \
        printf 'nameserver 223.5.5.5\nnameserver 114.114.114.114\nnameserver 8.8.8.8\n' \
            > /etc/resolv.conf; \
        echo "== 容器 DNS 不可用，已改用公共 DNS（223.5.5.5 / 114.114.114.114）=="; \
    fi; \
    APT_O="-o Acquire::http::Timeout=10 -o Acquire::https::Timeout=10 -o Acquire::Retries=2"; \
    switch_mirror() { \
        if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
            sed -i "s|deb.debian.org|$1|g; s|security.debian.org|$1|g" \
                /etc/apt/sources.list.d/debian.sources; \
        elif [ -f /etc/apt/sources.list ]; then \
            sed -i "s|deb.debian.org|$1|g; s|security.debian.org|$1|g" \
                /etc/apt/sources.list; \
        else \
            echo "未找到 apt 源配置文件"; exit 1; \
        fi; \
    }; \
    # 1) apt-get update 会「假成功」：索引全没拉到，却只给 W: 警告并返回 0，
    #    导致后面 install 才报 Unable to locate package。所以必须同时看退出码和日志。
    apt_update() { \
        apt-get $APT_O update > /tmp/apt-update.log 2>&1; \
        rc=$?; \
        cat /tmp/apt-update.log; \
        [ "$rc" -eq 0 ] || return 1; \
        if grep -q "Failed to fetch\|Temporary failure\|Unable to connect" /tmp/apt-update.log; then \
            return 1; \
        fi; \
        return 0; \
    }; \
    if [ -n "$APT_MIRROR" ]; then \
        switch_mirror "$APT_MIRROR"; \
        echo "已使用指定镜像源：$APT_MIRROR"; \
    fi; \
    if ! apt_update; then \
        echo "== 官方 apt 源不可用，自动回退国内镜像 =="; \
        OK=0; \
        for M in mirrors.aliyun.com mirrors.tencent.com mirrors.163.com mirrors.tuna.tsinghua.edu.cn; do \
            echo "-- 尝试 $M --"; \
            switch_mirror "$M"; \
            if apt_update; then OK=1; break; fi; \
        done; \
        if [ "$OK" != "1" ]; then \
            echo "错误：所有 apt 源均不可用。"; \
            echo "  a) 先验证容器出网/DNS：docker run --rm python:3.12-slim-bookworm python -c \"import socket;print(socket.gethostbyname('mirrors.aliyun.com'))\""; \
            echo "  b) 若失败，在宿主机 /etc/docker/daemon.json 写入 {\"dns\":[\"223.5.5.5\",\"114.114.114.114\"]} 后 systemctl restart docker"; \
            echo "  c) 或临时用宿主机网络构建：docker build --network=host ..."; \
            exit 1; \
        fi; \
    fi; \
    apt-get $APT_O install -y --no-install-recommends \
        fonts-wqy-zenhei \
        fonts-arphic-uming \
        tzdata; \
    rm -rf /var/lib/apt/lists/*; \
    # 2) 字体必须真实存在，否则 PDF 生成时才报「未找到系统中文字体」，为时已晚
    ls -l /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc \
          /usr/share/fonts/truetype/arphic/uming.ttc

# 先只装依赖，充分利用镜像层缓存（改代码不会重装依赖）
# pip 同样带超时与重试；国内服务器可传 --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
COPY requirements.txt ./
RUN set -eux; \
    # 与上面 apt 那层同理：resolv.conf 是 bind mount，本层要单独兜底 DNS
    if ! python -c "import socket;socket.gethostbyname('pypi.org')" 2>/dev/null; then \
        printf 'nameserver 223.5.5.5\nnameserver 114.114.114.114\nnameserver 8.8.8.8\n' \
            > /etc/resolv.conf; \
        echo "== 容器 DNS 不可用，已改用公共 DNS（223.5.5.5 / 114.114.114.114）=="; \
    fi; \
    pip install --no-cache-dir --timeout 30 --retries 3 \
        ${PIP_INDEX_URL:+-i "$PIP_INDEX_URL"} \
        -r requirements.txt

# ------------------------------------------------------------
# 应用代码：只复制运行必需的文件，其余靠 .dockerignore 排除
# ------------------------------------------------------------
COPY app.py main.py ./
COPY src/ ./src/
COPY web/ ./web/
COPY jishi.xlsx ./
COPY config.example.ini ./

# 运行期目录
#   /app/data  签名密钥 secret.json + 知识库 kb.json（建议挂卷持久化）
#   /app/logs  访问日志（建议挂卷持久化）
#   /tmp/zeji_pdf_cache  PDF 缓存（临时，无需持久化）
RUN mkdir -p /app/data /app/logs /tmp/zeji_pdf_cache

# ------------------------------------------------------------
# 运行期配置：全部用环境变量注入，不要把口令 / API Key 打进镜像
#   ZEJI_PASSWORD      登录口令（留空则首次启动自动生成并打印到日志）
#   ZEJI_LLM_API_KEY   DeepSeek Key（留空则自动降级为纯规则引擎，功能不受影响）
#   ZEJI_LOG_FILE      日志文件路径（相对 /app）
#   ZEJI_LOG_MAX_MB    单文件上限，写满自动轮转
#   ZEJI_LOG_BACKUP_COUNT  保留历史份数
# ------------------------------------------------------------
ENV ZEJI_PASSWORD="" \
    ZEJI_LLM_API_KEY="" \
    ZEJI_LOG_FILE="logs/access.log"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3)"

# ------------------------------------------------------------
# gunicorn 参数说明（这几个不是随便写的，改之前先看注释）
#   --preload          在 master 进程里加载应用再 fork。
#                      必须保留：否则每个 worker 各自生成一份 SECRET_KEY，
#                      会出现「登录后随机被踢回登录页」。
#   --worker-class gthread --threads 4
#                      聊天会调用 DeepSeek，单次可能阻塞数秒；纯 sync worker
#                      会被长请求占满。线程模型让等待 LLM 时不挡住其他请求。
#   --timeout 120      给整年 PDF（13 页）留出生成时间，短了会被 worker 杀掉。
# 若只想要最简单可靠、并发极低的部署，可换成：--workers 2 --preload（不要 gthread）
# ------------------------------------------------------------
CMD ["gunicorn", \
     "--bind", "0.0.0.0:8000", \
     "--worker-class", "gthread", \
     "--workers", "2", \
     "--threads", "4", \
     "--preload", \
     "--timeout", "120", \
     "--graceful-timeout", "30", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "app:app"]
