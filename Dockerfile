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

# 构建时可选：把 Debian 官方源换成国内镜像（仅在网络确实不通时使用，有供应链风险）
ARG APT_MIRROR=""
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
# ------------------------------------------------------------
RUN set -eux; \
    if [ -n "$APT_MIRROR" ]; then \
        sed -i "s|deb.debian.org|$APT_MIRROR|g; s|security.debian.org|$APT_MIRROR|g" \
            /etc/apt/sources.list.d/debian.sources 2>/dev/null \
        || sed -i "s|deb.debian.org|$APT_MIRROR|g; s|security.debian.org|$APT_MIRROR|g" \
            /etc/apt/sources.list 2>/dev/null \
        || true; \
        echo "APT_MIRROR=$APT_MIRROR 已应用"; \
    fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends --fix-missing \
        fonts-wqy-zenhei \
        fonts-arphic-uming \
        tzdata; \
    rm -rf /var/lib/apt/lists/*

# 先只装依赖，充分利用镜像层缓存（改代码不会重装依赖）
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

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
