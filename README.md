# my_marry_project_v2 — 结婚择吉历法

输入一个年份（或某个人的属相），测算结婚吉日，并导出 PDF。支持**命令行**与**前后端分离的网页**两种用法。

## 功能

### 1. 整年测算（PDF 共 13 页）

- **第 1 页**：属相吉日注意事项
  - 依次列出十二属相的大利月、忌三相、下车朝向、安床房间与坐向；
  - 附「每日吉时」表（数据来自 `jishi.xlsx`，按日支 × 时辰列出十二神，吉时高亮）。
- **第 2–13 页**：农历一月到十二月，每月一页
  - 标题为「X月为属相A、属相B的大利月」；
  - 每月吉日表 + 每月全部日期表；
  - 日期列使用农历（初一、初二 … 三十）。
  - 列：日期 / 干支历 / 周堂图 / 杨公日 / 月忌日 / 金符经 / 黄黑道 / 亥不嫁娶 / 节气月

### 2. 个人测算（PDF 共 3 页）

输入**结婚年份 + 女方属相 + 是否有兄弟**，输出：

- 该属相的择吉要点（如「2027年鼠属相大利月为六月,十二月,属相鼠的忌三相是蛇,鸡,牛,下车应面向南,在东房北间或西房南间,坐东向西」）；
- 每日吉时表；
- 该属相**两个大利月**的吉日表与全部日期表（每月一页）。

兄弟默认按「无兄弟」处理。

## 运行

```bash
pip install -r requirements.txt
```

### 命令行

```bash
python main.py            # 按提示输入年份，生成整年版 13 页 PDF
```

### Web（前后端分离）

```bash
python app.py             # 默认 http://0.0.0.0:8000
PORT=8080 python app.py   # 指定端口
```

浏览器打开 `http://localhost:8000/` 即可使用（页面已适配手机端）。

## 页面与访问权限

共三个页面，公开页与私有页 URL 不同：

| URL | 页面 | 权限 | 内容 |
|---|---|---|---|
| `/` | 公开测算页 | 无需登录 | **只有**个人测算：年份 + 女方属相 + 是否有兄弟 → 择吉要点、每日吉时、两个大利月的**吉日表**（页面直接查看，**无 PDF 下载入口**） |
| `/chat` | 对话择吉页 | 无需登录 | 自然语言对话测算，民俗释义来自知识库（无 PDF 下载入口） |
| `/daily` | 每日宜忌卡片页 | 无需登录 | 当天历法 + 七条规则 + 吉时 + 属相宜忌，可直接保存小红书卡片图 |
| `/admin` | 管理台 | **需登录** | 个人测算（额外含「所有日期」表）+ 整年测算（12 属相 + 12 个月，PDF 13 页） |
| `/admin/kb` | 知识库管理 | **需登录** | 新增/编辑/删除条目、上传知识文档（.md/.txt/.json）、导出 md |
| `/login` | 登录页 | — | 输入访问口令 |

- 公开页是给他人（如亲友）用的，**不暴露整年测算**，也不显示「所有日期」明细；PDF 下载接口（`/api/person/pdf`）**必须登录**，公开页面上不出现任何下载或管理入口。
- 未登录访问 `/admin`、`/admin/kb`、`/api/year/*`、`/api/person/pdf` 会跳转登录页 / 返回 401。
- 登录后签发带 HMAC 签名的 Cookie，默认 **7 天**免登录；管理台右上角可「退出登录」。

### 口令与配置

所有可调项（口令、端口、文件路径等）集中在配置文件里，不用改代码：

```
config.example.ini    模板，提交到仓库，含全部配置项与说明
config.ini            本地实际配置，已 gitignore；首次可从模板复制
```

取值优先级（从高到低，取第一个非空值）：

1. **环境变量** —— `ZEJI_PASSWORD`、`ZEJI_SECRET`、`ZEJI_HOST`、`ZEJI_PORT`、`ZEJI_DEBUG`、`ZEJI_JISHI_FILE`、`ZEJI_CACHE_DIR`、`ZEJI_SECRET_FILE`
2. **`config.ini`** —— 本地配置
3. **`config.example.ini`** —— 模板默认值
4. **内置默认值** —— 代码里的兜底

```bash
cp config.example.ini config.ini    # 首次使用：复制模板
# 编辑 config.ini 里的 password
```

`config.ini` 内容示例：

```ini
[server]
host = 0.0.0.0
port = 8000
debug = false

[auth]
password = 你的口令          ; 留空则首次启动自动生成随机口令并打印
secret =                    ; 签名密钥，留空则自动生成存入 data/secret.json
session_days = 7
cookie_name = zeji_auth
fail_delay = 0.8

[files]
jishi_file = jishi.xlsx     ; 每日吉时数据文件（相对项目根目录）
cache_dir =                 ; PDF 缓存目录，留空用系统临时目录
```

```bash
# 也可以用环境变量临时覆盖，不必改文件
ZEJI_PASSWORD=你的口令 python app.py
```

> 忘记口令：把 `config.ini` 的 `password` 清空、或删掉 `data/secret.json`，重启会重新生成随机口令（终端打印新口令）。
> `data/` 与 `config.ini` 均已加入 `.gitignore` 与 `.dockerignore`，不会被提交或打进镜像。

## LLM 增强（DeepSeek，可选）

对话择吉支持“LLM + 规则”混合模式：**模型只负责听懂和说话，吉凶与日期永远由规则引擎计算**。
没配 Key、调用超时或模型输出与计算结果对不上时，自动退回规则话术，功能不受影响。

```ini
[llm]
enabled = true
api_key = sk-xxxx        ; 或环境变量 ZEJI_LLM_API_KEY（优先）
base_url = https://api.deepseek.com
model = deepseek-chat
timeout = 20             ; 超时秒数
extract = true           ; 模型补抽“年份/属相/是否有兄弟”中规则没抓到的字段
rephrase = true          ; 模型润色话术（日期被强制校验，不合格就退回模板）
```

安全机制：

- 抽取结果只允许合法年份与十二生肖，模型无法注入其他字段；
- 润色文本经过事实校验：出现的日期必须在大利月吉日内、年份/月份/吉日数量必须与计算结果一致，
  否则整句丢弃、退回模板（日志里记为 `guard: reject`）；
- 每次调用的 token 用量与耗时都写入访问日志。

## 访问日志

`[logs]` 配置段控制，一行一条 JSON，记录所有页面与接口访问、聊天消息摘要、槽位、
登录成败与 LLM 用量（`/api/health` 与 favicon 除外）。

```ini
[logs]
enabled = true
file = logs/access.log   ; 相对项目根目录
max_mb = 5               ; 单文件上限，写满自动切割
backup_count = 5         ; 保留历史份数（access.log.1 ~ access.log.5）
```

查看入口：**管理台右上角「访问日志」**（`/admin/logs`，需登录），支持关键字、状态码筛选与
5 秒自动刷新；接口为 `GET /api/admin/logs?limit=200&q=关键词&status=4xx`。
命令行直接看原始文件：`tail -f logs/access.log`。

注意：多 worker（`gunicorn -w 2`）部署时，轮转由各进程独立判断，极端情况下可能丢失
个别日志行；流量小可忽略，要求严格可改用 `-w 1 --threads 4` 或外部 logrotate。

## 知识库

对话择吉页回答「周堂图是什么」「迎亲有什么讲究」这类释义问题时，会从知识库检索后作答：

- 存储：`data/kb.json`（JSON），首次启动用内置的 13 条术语自动生成；
- **关键词命中**（标题/别名）直接给出条目正文；语义相近但没命中关键词时，若启用了大模型，
  会把最相关的几条作为资料交给模型组织语言（模型被约束只能依据资料回答，不编造）；
- 没有模型或没检索到时，对话照常走测算流程，不受影响；
- **知识库只解释词义，不判吉凶**——「哪天是吉日」永远由 `day.py` 的规则逐日计算；
- 内置 13 条术语是**基础释义底库**：无论知识库文件里有没有、条目是否缺失或结构异常，
  它们始终参与问答，保证「亥不嫁娶是什么」这类基础问题永远答得上来；同名条目以文件为准，
  可以在管理台改写内容，但**不能删除**。

维护入口：**管理台右上角「知识库」**（`/admin/kb`，需登录）：

- 新增 / 编辑 / 删除条目（标题、别名、正文）；内置条目带「内置」标记，只能编辑不能删除；
- 「恢复内置术语」按钮：把缺失或改坏的内置术语写回知识库文件；
- 上传知识文档：`.md` / `.txt`（`## 标题` + `别名：a、b` + 正文，可多段）或 `.json`；
  支持合并（同标题覆盖）与覆盖（整库替换）两种模式，也可直接粘贴文本导入；
- 一键导出为 markdown，可直接改完再导回。

接口：`GET/POST /api/admin/kb`、`PUT/DELETE /api/admin/kb/<id>`、
`POST /api/admin/kb/import?mode=merge|replace`、`GET /api/admin/kb/export`（均需登录）。

## 每日宜忌卡片（小红书）

把某一天的历法信息与七条规则渲染成 **1080×1440 竖版 PNG**，适合直接发小红书：

- 日期头：公历 / 农历 / 干支历 / 本月大利月属相；
- 结论条：宜嫁娶（朱红）或不宜嫁娶（灰），不宜时直接列出未通过的理由；
- 七条规则 + 「女方有兄弟」格：周堂图、杨公日、月忌日、金符经、黄黑道、亥不嫁娶、节气月，
  逐条给「吉 / 忌」徽章；
- 当日吉时：十二时辰色块（青龙·明堂·金匮·天德·玉堂·司命为吉，绿色；其余灰）；
- 属相宜忌：本月大利月属相的忌三相、上下车朝向、安床坐帐方位；
- **黑道日破解提醒**：建星带「黑」（建/满/平/收）或「不可」（闭/破）即为黑道日，
  卡片会加一行「破解：黑道日，宜穿黄鞋、黄袜破解」。注意吉日也可能逢黑道（如「收（黑）」），
  这类日子同样提醒。

命令行出图：

```bash
python scripts/daily_card.py                       # 今天 -> output/zeji-YYYYMMDD.png
python scripts/daily_card.py --date 2026-10-12     # 指定日期
python scripts/daily_card.py --date 2026-10-12 --out card.png
python scripts/daily_card.py --date 2026-10-01 --days 31            # 连续生成一个月
python scripts/daily_card.py --date 2026-10-01 --days 31 --only-good # 只出吉日卡
```

也可在网页 `/daily` 选日期预览并一键保存，或直接取接口 `/api/daily/card?date=2026-10-12`。

> 判定逻辑与 PDF 完全一致：`src/daily.py` 只做数据聚合，吉凶仍由 `src/day.py` 计算，
> 单日结论与整月扫描结果一致（有回归测试覆盖）。
> 卡片需要中文字体（Windows 用系统黑体/宋体，Linux/Docker 用文泉驿正黑、文鼎明体）。

## 目录结构

```
app.py                Web 后端（Flask）：认证 + JSON 接口 + PDF 下载 + 托管前端
main.py               命令行入口
Dockerfile            镜像构建（含中文字体与 gunicorn）
docker-compose.yml    一键起容器
.dockerignore         构建上下文排除规则
.gitignore            忽略运行期数据
jishi.xlsx            每日吉时表数据（首页使用，可直接编辑；文件名在 config.ini 中可改）
config.example.ini    配置模板（提交到仓库，含全部可配置项与默认值）
config.ini            本地配置（口令等，已 gitignore，勿提交）
data/
  secret.json         签名密钥（首次启动自动生成，勿提交）
  kb.json             知识库（首次启动由内置术语生成，在管理台维护，勿提交）
web/
  index.html          公开页：个人测算（无需登录）
  chat.html           公开页：对话择吉（无需登录）
  daily.html          公开页：每日宜忌卡片（无需登录）
  admin.html          管理台：个人测算 + 整年测算（需登录）
  kb.html             知识库管理页（需登录）
  logs.html           访问日志查看页（需登录）
  login.html          登录页
src/
  config.py           配置加载：环境变量 > config.ini > config.example.ini > 内置默认
  zodiac.py           属相数据：大利月 / 忌三相 / 下车方向 / 安床方位
  day.py              择吉计算：杨公日 / 金符经 / 十二建星 / 周堂图 / 月忌日 / 节气月
  chat.py             对话引擎：槽位抽取 + 结果话术 + 术语/知识库问答
  kb.py               知识库：存储 / 检索 / 导入导出
  llm.py              DeepSeek 客户端：槽位补抽 / 话术润色 / 知识库问答
  pdf.py              PDF 生成：整年版 13 页 / 个人版 3 页（含中文字体查找）
  daily.py            单日数据聚合：七条规则 + 吉时 + 属相宜忌 + 黑道提醒
  card.py             每日卡片渲染：1080×1440 竖版 PNG（Pillow）
  main.py             命令行逻辑
scripts/
  daily_card.py       每日卡片命令行出图（--date/--days/--only-good）
  update_vendor.py    重建 vendor/ 离线构建资源（字体 + wheels）
```

## API

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/health` | 公开 | 健康检查 |
| GET | `/api/jishi` | 公开 | 每日吉时表 |
| GET | `/api/daily?date=YYYY-MM-DD` | 公开 | 当天（缺省今天）择吉数据：七条规则、吉时、属相宜忌、黑道提醒 |
| GET | `/api/daily/card?date=YYYY-MM-DD` | 公开 | 当天的小红书卡片 PNG（1080×1440，带缓存） |
| POST | `/api/login` | 公开 | 提交 `{"password": "..."}`，成功后写 Cookie |
| POST | `/api/logout` | 公开 | 清除登录 Cookie |
| GET | `/api/person?year=&zodiac=&brother=` | 公开 | 个人数据（属相要点 + 两个大利月） |
| GET | `/api/person/pdf?year=&zodiac=&brother=` | **需登录** | 下载个人版 PDF（3 页）；未登录返回 401 |
| GET | `/api/year/<year>` | **需登录** | 整年数据（12 属相要点 + 12 个月） |
| GET | `/api/year/<year>/pdf` | **需登录** | 下载整年版 PDF（13 页） |

- `zodiac`：十二生肖之一，如 `鼠`
- `brother`：`1/true/是` 表示有兄弟，缺省为无兄弟
- `year`：1900–2100
- 需要登录的接口未带有效 Cookie 时返回 401

生成的 PDF 按参数缓存在系统临时目录（`zeji_pdf_cache`），重复请求直接命中缓存。

## 部署到云服务器

### 方式 A：Docker 镜像（推荐）

镜像已内置中文字体、Python 依赖与 gunicorn，服务器上无需再配环境。

> 完整的镜像文件清单（哪些文件进镜像、哪些必须排除）与构建排障见
> **[docs/DOCKER_BUILD.md](docs/DOCKER_BUILD.md)**。

> **宿主机系统无关紧要**：镜像内部是 Debian 12（`python:3.12-slim-bookworm`），
> 所以 Dockerfile 里用 `apt-get` 而不是 `yum`。宿主机是 **CentOS 7** 也能正常构建，
> 只要求 Docker 版本 **>= 20.10**（本项目在 Docker **26.1.4** 上验证通过）。
> CentOS 7 环境请先跑 `${项目目录}/deploy/centos7-check.sh` 自查。

**1) 构建镜像**

```bash
docker build -t zeji:latest .
```

**2) 运行**

```bash
docker run -d --name zeji -p 8000:8000 --restart unless-stopped \
  -e ZEJI_PASSWORD=你的口令 \
  -e ZEJI_LLM_API_KEY=sk-你的DeepSeekKey \
  -v "$PWD/data:/app/data" \
  -v "$PWD/logs:/app/logs" \
  zeji:latest
```

访问 `http://服务器IP:8000/`（记得在云服务器安全组放行 8000 端口）。

> 不传 `ZEJI_LLM_API_KEY` 也能正常跑，对话会自动降级为规则引擎（话术固定，但日期依然准确）。

> `-e ZEJI_PASSWORD` 指定登录口令（优先级最高，覆盖镜像内配置）；`-v "$PWD/data:/app/data"`
> 把签名密钥持久化到宿主机，容器重建后登录态不变。
> 若不指定 `ZEJI_PASSWORD` 且镜像内 `config.ini` 口令为空，会随机生成并打印在容器日志里：
> `docker logs zeji | grep 访问口令`。
> 也可以在构建前把口令写进 `config.ini`，用 `COPY config.ini ./` 打进镜像（见下）——但更推荐用环境变量或挂载卷。

**3) 或用 docker compose**

```bash
export ZEJI_PASSWORD=你的口令        # 或在 .env 里写 ZEJI_PASSWORD=...
docker compose up -d --build
```

**4) 本机构建、再传到服务器运行**

```bash
docker save -o zeji.tar zeji:latest              # 本机导出镜像
scp zeji.tar root@服务器IP:/root/                 # 上传
ssh root@服务器IP "docker load -i /root/zeji.tar" # 服务器导入
docker run -d --name zeji -p 8000:8000 --restart unless-stopped \
  -e ZEJI_PASSWORD=你的口令 -v /root/zeji-data:/app/data zeji:latest
```

**镜像说明**

- 基础镜像 `python:3.12-slim-bookworm`（Debian 12，**固定版本**避免浮动标签漂移），整体约 300 MB。
- 已装中文字体：`fonts-wqy-zenhei`（标题/表头）+ `fonts-arphic-uming`（正文）。
  两者缺省时 PDF 中文会变方块，因此**不要**从 Dockerfile 中删除字体安装那一步。
- `tyme4py` 是纯 Python 包（无 C/Rust 扩展），所以镜像里不需要编译器。
- 应用以 gunicorn 启动：`-w 2 -b 0.0.0.0:8000 `，容器名 `zeji`，已配健康检查（`/api/health`）。
- 生成的 PDF 缓存在容器内 `/tmp/zeji_pdf_cache`，容器重启即清空，属正常行为。
- **签名密钥文件在 `/app/data/secret.json`** —— 请挂载卷持久化，否则容器重建会导致已登录用户掉线。

### 在 CentOS 7 上部署

宿主机是 CentOS 7 时**不需要**改 Dockerfile（镜像内是 Debian，与宿主无关），
但仍要注意以下几点：

**① 先自查**

```bash
cd my_marry_project_v2
bash deploy/centos7-check.sh
```

脚本会只读检查：Docker 版本、守护进程状态、镜像加速器、磁盘、仓库连通性、项目文件完整性。

**② Docker 版本要求 >= 20.10**

CentOS 7 的 `yum` 默认源里是 `docker-1.13`（2017 年），**拉不动 `python:3.12` 镜像**（报 `manifest unknown`）。
若自查显示版本过旧，装官方 Docker CE：

```bash
# 卸载旧版（若装过）
sudo yum remove -y docker docker-client docker-common container-selinux

# 装 Docker CE 官方源（CentOS 7）
sudo yum install -y yum-utils
sudo yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
sudo yum install -y docker-ce docker-ce-cli containerd.io

sudo systemctl enable --now docker
docker version    # 应显示 24.x / 26.x
```

**③ 配镜像加速器（国内服务器强烈建议）**

CentOS 7 上拉 Docker Hub 常常超时：

```bash
sudo mkdir -p /etc/docker
sudo tee /etc/docker/daemon.json >/dev/null <<'EOF'
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://dockerproxy.com"
  ]
}
EOF
sudo systemctl daemon-reload
sudo systemctl restart docker
```

**④ CentOS 7 已 EOL（2024-06-30），`yum` 源失效**

只影响你在**宿主机上** `yum install` 软件，不影响 `docker build`。
如果宿主机还要装东西，需切换 vault 归档源：

```bash
sudo sed -i 's|^mirrorlist=|#mirrorlist=|g' /etc/yum.repos.d/CentOS-*.repo
sudo sed -i 's|^#baseurl=http://mirror.centos.org|baseurl=http://vault.centos.org|g' /etc/yum.repos.d/CentOS-*.repo
sudo yum clean all && sudo yum makecache
```

**⑤ 一键构建并启动**

```bash
ZEJI_PASSWORD=你的口令 bash deploy/build-run.sh
```

脚本会构建镜像 → 启动容器 → 等健康检查通过 → 打印访问地址。
若不传 `ZEJI_PASSWORD`，口令会随机生成并打印在容器日志里。

### 方式 B：直接在服务器上跑

**1. 安装依赖与中文字体**

```bash
pip install -r requirements.txt
# Ubuntu/Debian：PDF 生成需要中文字体
sudo apt-get install -y fonts-wqy-zenhei fonts-arphic-uming
```

> Linux 上若无中文字体，PDF 中文会显示为方块。`src/pdf.py` 已内置常见字体路径回退（文泉驿正黑 / 文鼎明体 / Noto），也可自行在 `_SANS_PATHS` / `_SERIF_PATHS` 中补充。

**2. 用 gunicorn 启动**

```bash
gunicorn -w 2 -b 0.0.0.0:8000 app:app
```

**3. systemd 常驻（可选）**

```ini
[Unit]
Description=zeji web
After=network.target

[Service]
WorkingDirectory=/opt/my_marry_project_v2
ExecStart=/usr/bin/gunicorn -w 2 -b 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

**4. Nginx 反向代理（可选）**

```nginx
server {
    listen 80;
    server_name your.domain.com;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

> 若在服务器上使用 HTTPS，请确保反代不会剥离下载响应头，PDF 接口返回的 `Content-Disposition` 已带 UTF-8 中文文件名。

### 部署所需文件

镜像构建只需要以下文件（其余如参考案例 PDF、旧版 `my_marry_project/`、`.venv` 都可不上传，`.dockerignore` 已自动排除）：

```
Dockerfile                镜像构建文件
docker-compose.yml        一键起容器（可选）
deploy/centos7-check.sh   CentOS 7 环境自查（可选）
deploy/build-run.sh       一键构建并启动（可选）
requirements.txt          依赖清单
app.py                    后端入口
main.py                   命令行入口
config.example.ini        配置模板（可选，作为镜像内默认值）
src/                      __init__.py / config.py / zodiac.py / day.py / pdf.py / main.py
web/index.html            公开页：个人测算
web/admin.html            管理台：个人测算 + 整年测算
web/login.html            登录页
jishi.xlsx                吉时数据（必需）
```

> `config.ini` 与 `data/`（口令 / 密钥）**不要**打进镜像，运行时用环境变量或挂载卷提供。
> `deploy/*.sh` 只在宿主机上执行（BuildKit 默认不会用到的目录会被忽略，`.dockerignore` 也已排除）。

### 方式 C：Jenkins 自动构建（push 即发布）

配好之后，本机 `git push` → 云服务器 Jenkins 自动拉代码、打镜像、换容器，
健康检查失败还会自动回滚上一个版本。完整步骤见 **[docs/JENKINS_CI.md](docs/JENKINS_CI.md)**。

仓库内已提供：

```
Jenkinsfile                流水线：检出 → 单测 → 补 vendor → 构建 → 部署
deploy/prepare_host.sh     服务器一次性初始化（目录 / 权限 / 迁移旧容器数据）
deploy/setup_host_agent.sh 宿主机 SSH 子节点一键准备（推荐，构建跑在宿主机层面）
deploy/jenkins_container_setup.sh  备选：把 docker 能力塞进 Jenkins 容器
deploy/ensure_vendor.sh    保底：vendor/ 缺失时自动补齐（正常不需要）
deploy/run_tests.sh        构建前单元测试（依赖装不上时自动跳过，不阻断）
deploy/deploy.sh           换容器 + 健康检查 + 失败自动回滚
```

最小可用流程：

```bash
# 1) 服务器（只需一次）
sudo bash deploy/prepare_host.sh            # 建 /opt/zeji/app、jenkins 加入 docker 组
vi /opt/zeji/app/zeji.env                   # 填 ZEJI_PASSWORD / ZEJI_LLM_API_KEY
# vendor/（中文字体 + 离线 wheels，48MB）已入库，clone 下来就有，无需另传

# 1.5) Jenkins 是 Docker 部署的：推荐给宿主机配一个子节点，构建全在宿主机跑
sudo bash deploy/setup_host_agent.sh            # 建账号/加 docker 组/生成密钥，打印节点表单
#      照着打印的内容在 Jenkins → Nodes 里建节点（标签 host），私钥直接粘贴
#      备选（不建子节点）：sudo bash deploy/jenkins_container_setup.sh --apply

# 2) GitHub：生成勾选 repo 的 PAT，配到 Jenkins 凭据（ID: zeji-github）

# 3) Jenkins：新建 Pipeline 任务，SCM 指向本仓库，Script Path = Jenkinsfile
#    - 有公网 IP：勾 GitHub hook trigger + 仓库 Webhook 指向
#      http://<IP>:8080/github-webhook/（安全组放行 8080）
#    - 无公网 IP：什么都不配，Jenkinsfile 里的 pollSCM 每 5 分钟自动检查

# 4) 本机
git push        # 之后全自动
```

> 两个前提别漏：① `vendor/` 已入库（48MB），若构建报
> `COPY failed: ... vendor/fonts/wqy-zenhei.ttc`，说明拉到的代码缺 vendor，
> 用 `bash deploy/ensure_vendor.sh` 补齐；② Jenkins 需要 docker 权限
> （子节点方案：把 agent 账号加入 docker 组；容器化方案：挂 `/var/run/docker.sock`）。

## 择吉判定规则

某日同时满足以下条件才算「吉日」：

- 周堂图不为凶（与「有无兄弟」有关）；
- 非杨公忌日；
- 非月忌日（初五、十四、廿三）；
- 金符经九星非凶星（妖星 / 或星 / 禾刀 / 卜木 / 角巳 / 立早）；
- 十二建星不为「破（不可）」「闭（不可）」；
- 非亥日（亥不嫁娶）；
- 当日节气月与所在农历月一致。
