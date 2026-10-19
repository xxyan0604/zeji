# ============================================================
# 择吉历法 Web 服务镜像
#
# 构建：docker build -t zeji:latest .
#       （构建不再依赖 apt/pypi 网络：字体与依赖包全部内置在 vendor/）
# 运行：docker run -d --name zeji -p 8000:8000 \
#         -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" \
#         -e ZEJI_PASSWORD=你的口令 -e ZEJI_LLM_API_KEY=sk-xxx \
#         --restart unless-stopped zeji:latest
#
# 镜像内是 Debian 12（bookworm），与宿主机发行版无关，只要 Docker >= 20.10。
# ============================================================

# 固定小版本，避免 slim 浮动标签日后漂移导致构建结果不一致
FROM python:3.12-slim-bookworm

# 构建时可选：pip 源（仅在 vendor/wheels 缺失、走在线兜底时才用到）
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
# 中文字体：直接从构建上下文内置，不走 apt。
# 曾经通过 apt 安装 fonts-wqy-zenhei / fonts-arphic-uming，但在网络受限的
# 服务器上 apt 会卡死（Temporary failure resolving / 无限等待）。
# 现在字体来自 Debian 官方 deb 包中提取的原始文件：
#   wqy-zenhei.ttc -> /usr/share/fonts/truetype/wqy/   （黑体，标题/表头）
#   uming.ttc      -> /usr/share/fonts/truetype/arphic/（宋体，正文/表格）
# 路径与 src/pdf.py 的字体回退链一一对应，reportlab 按路径直接读取，
# 不需要 fontconfig，也不需要 dpkg 注册。
# 时区文件同理内置（容器 TZ=Asia/Shanghai 所需的 zoneinfo）。
# ------------------------------------------------------------
COPY vendor/fonts/wqy-zenhei.ttc /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc
COPY vendor/fonts/uming.ttc /usr/share/fonts/truetype/arphic/uming.ttc
COPY vendor/zoneinfo/Asia-Shanghai /usr/share/zoneinfo/Asia/Shanghai
RUN set -eux; \
    ls -l /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc \
          /usr/share/fonts/truetype/arphic/uming.ttc \
          /usr/share/zoneinfo/Asia/Shanghai

# ------------------------------------------------------------
# Python 依赖：优先用内置 wheels 离线安装（零外网）；
# 仅当 vendor/wheels 不存在时才走在线（带 DNS 兜底与超时）。
# wheels 为 linux x86_64 / CPython 3.12 平台包 + 通用纯 Python 包，
# 升级依赖时在本机重新执行（见 docs/DOCKER_BUILD.md「离线依赖维护」）。
# ------------------------------------------------------------
COPY requirements.txt ./
COPY vendor/wheels/ ./wheels/
RUN set -eux; \
    if ls wheels/*.whl >/dev/null 2>&1; then \
        pip install --no-cache-dir --no-index --find-links=wheels \
            -r requirements.txt; \
    else \
        echo "== 未找到内置 wheels，走在线安装 =="; \
        if ! python -c "import socket;socket.gethostbyname('pypi.org')" 2>/dev/null; then \
            printf 'nameserver 223.5.5.5\nnameserver 114.114.114.114\nnameserver 8.8.8.8\n' \
                > /etc/resolv.conf; \
            echo "== 容器 DNS 不可用，已改用公共 DNS =="; \
        fi; \
        pip install --no-cache-dir --timeout 30 --retries 3 \
            ${PIP_INDEX_URL:+-i "$PIP_INDEX_URL"} \
            -r requirements.txt; \
    fi; \
    python -c "import flask, gunicorn, openpyxl, reportlab, tyme4py; \
        print('依赖自检 OK:', flask.__version__, reportlab.Version, tyme4py.__version__ if hasattr(tyme4py,'__version__') else 'ok')"; \
    rm -rf wheels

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
