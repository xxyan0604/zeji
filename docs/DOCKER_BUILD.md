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

### 镜像内另外需要的东西（已全部内置在 vendor/，构建不再联网装包）

| 内容 | 说明 |
|---|---|
| 中文字体 `wqy-zenhei.ttc` + `uming.ttc` | **PDF 必需**。从 Debian 官方 deb 包提取的原始文件，构建时 COPY 到 `/usr/share/fonts/truetype/{wqy,arphic}/`，路径与 `src/pdf.py` 字体链一致。reportlab 按路径直读，不需要 fontconfig |
| 时区文件 `Asia-Shanghai` | `TZ=Asia/Shanghai` 所需 zoneinfo，同样 COPY 内置 |
| Python 依赖 wheels（14 个，约 11MB） | linux x86_64 / CPython 3.12 平台包 + 纯 Python 包，`pip install --no-index --find-links=wheels` **完全离线安装**。tyme4py 只有 sdist，已本地编成通用 wheel |

> 历史包袱说明：曾用 `apt-get install fonts-wqy-zenhei fonts-arphic-uming` 安装字体，
> 在网络受限的服务器上反复卡死（DNS 解析失败 / apt 无限等待 / 镜像源回退也失败）。
> 现在构建期唯一的外部依赖只剩**基础镜像本身**（`python:3.12-slim-bookworm`，拉取一次后即缓存）。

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

# 常规——字体与依赖已内置 vendor/，除基础镜像外不联网
docker build -t zeji:latest .

# 带上构建信息（可选）
docker build --build-arg BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
             --build-arg VCS_REF="$(git rev-parse --short HEAD)" -t zeji:latest .
```

**构建期网络说明**

| 需要联网的环节 | 说明 |
|---|---|
| 拉取基础镜像 `python:3.12-slim-bookworm` | 仅首次。之后有本地缓存（`FROM` 步骤显示 CACHED） |
| apt | **已彻底移除**。字体/时区改为 COPY 内置 |
| pip | **默认离线**（`--no-index --find-links=wheels`）。仅当 vendor/wheels 缺失时才走在线，可传 `--build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple` 加速 |

也就是说：**只要基础镜像在本地缓存过，断网也能构建成功。**

构建完成后确认镜像：

```bash
docker images zeji
# 期望约 280–400 MB（Python 基础镜像 + 内置字体 36MB + 依赖）
```

### 离线资源维护（vendor/，约 48MB，**已入库**）

`vendor/` 已纳入 git（Dockerfile 构建时 `COPY` 必需，不入库会导致云端 CI 拉下代码后
`COPY failed: file not found`）。所以 `git clone` 之后直接就能打镜像，无需额外准备。

升级依赖或字体时重新生成，并把结果提交：

```bash
python scripts/update_vendor.py            # 重建全部（字体 + wheels）
python scripts/update_vendor.py --wheels   # 只更新依赖 wheels
git add vendor && git commit -m "更新离线构建资源"   # 记得提交，否则 CI 拉不到
```

国内服务器下载不畅时可用镜像站：

```bash
DEB_MIRROR=https://mirrors.tuna.tsinghua.edu.cn/debian \
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
python scripts/update_vendor.py
```

脚本会自动下载 Debian bookworm 官方字体包并提取 `.ttc`、下载 Linux 平台 wheels
（tyme4py 只有源码包，脚本会本地编成通用 wheel），最后做一次**离线解析自检**——
全部依赖必须能在 wheels 目录里闭环，否则报错。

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
| 构建在 `FROM python:3.12-slim-bookworm` 卡住 | 唯一需要联网的环节（拉基础镜像）。等它完成，或在有网的机器 `docker pull` 后 `docker save/load` 搬过来；也可配镜像加速器 |
| `COPY vendor/... 失败: file not found` | 构建目录里没有 vendor/。正常 clone 应该带它；若是旧版本代码或被人删了，运行 `python scripts/update_vendor.py` 重建，或 `git checkout -- vendor` |
| `未找到系统中文字体`（运行期） | 内置字体缺失，理论上不会发生（构建时已 `ls` 验证）。若发生，检查 vendor/fonts 是否完整 |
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
