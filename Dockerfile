# 择吉历法 Web 服务镜像
# 构建：docker build -t zeji:latest .
# 运行：docker run -d -p 8000:8000 --name zeji --restart unless-stopped zeji:latest
#
# 说明：镜像内是 Debian（不是宿主机系统），所以下面用 apt-get 而非 yum。
#   宿主机是 CentOS 7 也没关系，只要 Docker 版本 >= 20.10 即可（本项目在 26.1.4 上验证）。

# 固定 Debian 版本（bookworm = Debian 12），避免 slim 浮动标签日后漂移导致构建结果不一致
FROM python:3.12-slim-bookworm

# 可选：构建时替换 Debian apt 源为国内镜像，解决国内网络下 apt-get update 超时/失败。
#   默认留空 = 用官方源。国内服务器建议：
#     docker build --build-arg APT_MIRROR=mirrors.aliyun.com -t zeji:latest .
# 注意：这会把 Debian 官方源换成第三方镜像，存在供应链风险，仅在网络确实不通时使用。
ARG APT_MIRROR=""

# DEBIAN_FRONTEND=noninteractive 避免 apt 在无 tty 环境下卡在交互式提问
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

# 中文字体：PDF 生成必需，否则中文会渲染成方块
#   fonts-wqy-zenhei   文泉驿正黑（标题 / 表头）
#   fonts-arphic-uming 文鼎明体（正文，宋体风格）
# --fix-missing 让 apt 在个别包下载失败时重试，减少偶发网络抖动导致的 exit 100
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

# 先装依赖，利用镜像层缓存
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 应用代码（tyme4py 为纯 Python 包，无需编译工具链）
COPY app.py main.py ./
COPY src/ ./src/
COPY web/ ./web/
# 吉时数据文件
COPY jishi.xlsx ./
# 配置模板（运行时可用挂在卷里的 config.ini 或环境变量覆盖）
COPY config.example.ini ./

# PDF 运行期缓存目录 + 访问日志目录
RUN mkdir -p /tmp/zeji_pdf_cache /app/logs

# 登录口令：建议运行时用 -e ZEJI_PASSWORD=xxx 指定（优先级最高）；
# 也可挂载 config.ini，或留空由首次启动自动生成并打印到日志
# LLM：用 -e ZEJI_LLM_API_KEY=sk-xxx 传入，不要把 Key 写进镜像
ENV ZEJI_PASSWORD="" \
    ZEJI_LLM_API_KEY="" \
    ZEJI_LOG_FILE="logs/access.log"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3)"

CMD ["gunicorn", "-w", "2", "-b", "0.0.0.0:8000", "--timeout", "120", \
     "--access-logfile", "-", "app:app"]
