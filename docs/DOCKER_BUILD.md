# Docker 镜像构建说明

本文说明**打镜像到底需要哪些文件**、哪些必须排除，以及完整的构建 / 运行 / 排查步骤。

> 已做过的验证：把下面「需要复制」的 21 个文件单独复制到一个空目录，
> 用 `python -c "import app"` 实跑，页面 `/`、`/chat`、`/login`、`/api/health` 全部 200，
> 测算结果与在线版一致，PDF（整年版 13 页）正常生成，知识库自动播种 13 条。
> 即：**清单是完整的，没有漏文件。**

---

## 一、镜像里需要的文件（21 个，共约 256 KB）

| 文件 | 为什么必须 |
|---|---|
| `app.py` | Flask 应用入口，gunicorn 加载的就是它 |
| `main.py` | 命令行入口（容器内可选，但便于排障） |
| `src/__init__.py` | 包声明 |
| `src/config.py` | 配置加载（环境变量 > config.ini > 模板） |
| `src/day.py` | 择吉核心算法 |
| `src/zodiac.py` | 属相 / 大利月数据 |
| `src/pdf.py` | PDF 生成 |
| `src/chat.py` | 对话引擎 |
| `src/llm.py` | DeepSeek 客户端（未配 Key 自动降级） |
| `src/kb.py` | 知识库存储与检索 |
| `src/access_log.py` | 访问日志与轮转 |
| `src/main.py` | 命令行逻辑 |
| `web/index.html` | 公开测算页 |
| `web/chat.html` | 对话择吉页 |
| `web/admin.html` | 管理台 |
| `web/login.html` | 登录页 |
| `web/logs.html` | 访问日志页 |
| `web/kb.html` | 知识库管理页 |
| `jishi.xlsx` | **每日吉时数据**。`src/pdf.py` 在导入时就读它，缺失会直接启动失败 |
| `config.example.ini` | 配置模板，没有 `config.ini` 时作为兜底 |
| `requirements.txt` | 依赖清单，单独一层以便缓存 |

### 镜像内另外需要安装的东西

| 内容 | 说明 |
|---|---|
| 中文字体 `fonts-wqy-zenhei` + `fonts-arphic-uming` | **PDF 必需**。对应 `src/pdf.py` 里的 `/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc` 和 `/usr/share/fonts/truetype/arphic/uming.ttc`。缺了会报「未找到系统中文字体」 |
| `tzdata` | 时区，影响日志时间戳 |
| Python 依赖 | reportlab / tyme4py / openpyxl / flask / gunicorn，全是纯 Python，无需编译工具链 |

---

## 二、必须排除的文件（已在 `.dockerignore` 里）

| 排除项 | 原因 |
|---|---|
| `config.ini` | **含 DeepSeek API Key 和口令**，绝对不能进镜像 |
| `data/` | 含 `secret.json`（密钥 + 口令）与知识库，属于运行期数据 |
| `.env` | 同上 |
| `logs/` | 运行期产物 |
| `tests/`、`docs/`、`deploy/` | 运行不需要 |
| `start.bat`、`*.png`、`*.pdf` | 开发 / 调试产物 |
| `.git`、`.workbuddy`、`__pycache__` | 无用且体积大 |

---

## 三、运行期自动生成的目录

这三个**不需要**打进镜像，容器启动时 `app.py` 会自动创建（Dockerfile 里也预先建好了）：

```
/app/data/          secret.json（密钥/口令）、kb.json（知识库，首次启动播种 13 条术语）
/app/logs/          access.log（按 5MB 轮转 × 5 份）
/tmp/zeji_pdf_cache/ PDF 缓存（可随时清空）
```

其中 `/app/data` 和 `/app/logs` **强烈建议挂卷**，否则容器重建后登录态失效、知识库和日志全丢。

---

## 四、构建

```bash
cd 项目根目录

# 常规（官方源不通会自动回退国内镜像，无需干预）
docker build -t zeji:latest .

# 明确指定 apt / pip 镜像（网络差时更快更稳）
docker build --build-arg APT_MIRROR=mirrors.aliyun.com \
             --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
             -t zeji:latest .

# 带上构建信息（可选）
docker build --build-arg BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
             --build-arg VCS_REF="$(git rev-parse --short HEAD)" -t zeji:latest .
```

**关于网络（这一步是唯一联网下载系统包的地方）**

| 现象 | 原因 | 处理 |
|---|---|---|
| 日志出现 `Temporary failure resolving 'deb.debian.org'` | **容器 DNS 解析失败**（不是镜像源问题）——换任何镜像域名都一样解析不到 | 见下方「容器 DNS 不通」 |
| `apt-get update` 明明打满了 `Ign/Err/W:` 却继续往下走 | apt 的"假成功"：索引没拉到但只给 W: 警告、返回 0，最后 install 才报 `Unable to locate package`。Dockerfile 已改为同时检查退出码与日志，识别后会自动走镜像回退 | 无需处理，已内置 |
| `所有 apt 源均不可用` | 出网被完全限制 / DNS 异常 | 按报错里给出的 a/b/c 三步排查 |
| `pip` 下载卡住 | PyPI 慢 | 传 `--build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple` |

**容器 DNS 不通（国内服务器最常见）**

构建容器里解析不了任何域名时，Dockerfile 会自动把 `/etc/resolv.conf` 改成公共 DNS（223.5.5.5 / 114.114.114.114）再继续，多数情况能直接救回来。若仍失败，按顺序排查：

```bash
# 1) 先确认容器到底能不能解析域名
docker run --rm python:3.12-slim-bookworm \
  python -c "import socket;print(socket.gethostbyname('mirrors.aliyun.com'))"

# 2) 失败 → 给 docker daemon 配置公共 DNS（根本修复）
#    写入 /etc/docker/daemon.json（没有就新建）：
#      {"dns": ["223.5.5.5", "114.114.114.114", "8.8.8.8"]}
systemctl restart docker

# 3) 或者临时用宿主机网络构建（Linux 服务器）
docker build --network=host -t zeji:latest .
```

回退顺序内置为：`mirrors.aliyun.com` → `mirrors.tencent.com` → `mirrors.163.com` → `mirrors.tuna.tsinghua.edu.cn`。

构建完成后确认镜像：

```bash
docker images zeji
# 期望约 250–350 MB（主要是 Python 基础镜像 + 中文字体）
```

---

## 五、运行

### 方式一：`docker run`

```bash
docker run -d --name zeji \
  -p 8000:8000 \
  -v "$(pwd)/data:/app/data" \
  -v "$(pwd)/logs:/app/logs" \
  -e ZEJI_PASSWORD="你的口令" \
  -e ZEJI_LLM_API_KEY="sk-你的Key" \
  --restart unless-stopped \
  zeji:latest
```

### 方式二：`docker compose`（推荐）

```bash
cp .env.example .env      # 填 ZEJI_PASSWORD 与 ZEJI_LLM_API_KEY
docker compose up -d --build
```

### 环境变量一览

| 变量 | 默认 | 说明 |
|---|---|---|
| `ZEJI_PASSWORD` | 空 | 管理台口令。留空则首次启动**自动生成并打印到日志**（`docker logs zeji` 可见） |
| `ZEJI_LLM_API_KEY` | 空 | DeepSeek Key。**留空也能正常跑**，只是对话用规则引擎、话术较固定 |
| `ZEJI_LOG_FILE` | `logs/access.log` | 日志路径（相对 `/app`） |
| `ZEJI_LOG_MAX_MB` | 5 | 单文件上限，写满自动轮转 |
| `ZEJI_LOG_BACKUP_COUNT` | 5 | 保留历史份数 |
| `PORT` | 8000 | 仅作元信息；gunicorn 固定监听 8000，改外部端口用 `-p 宿主:8000` |

> 启动时若看到「可写入 config.example.ini 的 [auth] password 覆盖」这句提示，
> **在容器里请忽略它**——容器重建会丢。正确做法是用 `-e ZEJI_PASSWORD=`。

---

## 六、启动后验收

```bash
docker logs -f zeji          # 看启动信息：口令、LLM 状态、知识库、日志配置
docker ps                    # 健康检查通过前 STATUS 会是 (health: starting)
curl http://127.0.0.1:8000/api/health
```

`/api/health` 应返回：

```json
{"status":"ok","llm":true,"log":true,"kb":true}
```

- `llm:false` → 没传 Key，自动降级为规则引擎，功能仍可用
- `kb:true` → 知识库文件已生成（首次启动自动播种 13 条术语）

然后访问：

| 地址 | 说明 |
|---|---|
| `http://服务器IP:8000/` | 公开测算页 |
| `http://服务器IP:8000/chat` | 对话择吉 |
| `http://服务器IP:8000/admin` | 管理台（需口令） |
| `http://服务器IP:8000/admin/logs` | 访问日志 |
| `http://服务器IP:8000/admin/kb` | 知识库管理 |

---

## 七、常见故障排查

| 现象 | 原因 / 处理 |
|---|---|
| `未找到系统中文字体` | 字体包没装上。确认 Dockerfile 里 `fonts-wqy-zenhei`、`fonts-arphic-uming` 安装成功；国内网络用 `--build-arg APT_MIRROR=mirrors.aliyun.com` |
| `apt-get update` 超时（exit 100） | 同上，换 apt 镜像源。现在会先超时后自动回退，不会无限卡住 |
| `Unable to locate package fonts-wqy-zenhei` | 容器 DNS 或出网不通导致索引没拉到（apt 会"假成功"）。Dockerfile 已能识别并自动切镜像；仍失败说明容器完全无法解析域名，见上一节「容器 DNS 不通」 |
| 构建卡住不动，最后报 `Canceled: context canceled` | 是自己按了 Ctrl+C。根因是 apt/pip 拉不动，见上一节「关于网络」 |
| 登录后随机被踢回登录页 | 启动命令缺 `--preload`，两个 worker 各生成了一份密钥。Dockerfile 已带，勿删 |
| 聊天很卡 / 第二个请求排队 | 已改用 gthread（2 worker × 4 线程）。若仍不够，把 `--threads` 调大 |
| 整年 PDF 下载超时 | `--timeout 120` 已放宽；生成整年 13 页本身要几秒 |
| 容器重建后要重新登录 / 知识库没了 | `/app/data`、`/app/logs` 没挂卷 |
| 挂载目录报 Permission denied | 镜像内以 root 运行；确保宿主机 `data/`、`logs/` 目录存在且可写 |
| 端口被占用 | 改宿主端口：`-p 8080:8000`，容器内仍是 8000 |

---

## 八、更新代码后重新部署

```bash
docker compose up -d --build     # 或 docker build -t zeji:latest . && docker restart zeji
```

`data/`、`logs/` 挂了卷，重建容器**不会**丢失口令、知识库和日志。
