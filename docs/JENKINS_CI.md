# Jenkins 自动构建部署（GitHub → 云服务器）

目标：本地 `git push` 到 GitHub 之后，云服务器上的 Jenkins 自动拉取代码、
重新打 Docker 镜像、替换运行中的容器，全程无需人工登录服务器。

> **当前在用的流水线（2026-11-29 起）**：仓库根目录 `Jenkinsfile` 已换成简化版
> ——节点标签 `yun-node`（宿主机子节点）、环境变量文件 `/home/docker/zeji/.env`、
> 部署用 `docker compose up -d --build`。阶段为：
> 拉取代码 → 准备环境文件 → 停止旧容器 → 构建并启动 → 状态检查。
> 触发靠 Jenkins 任务里勾的 GitHub Webhook（文件里**没有** `pollSCM`）。
> `deploy/*.sh` 是上一版方案（`zeji.env` / 镜像 tag / 自动回滚），保留备用，
> 当前流水线不再调用它们。

```
本机 git push  ──▶  GitHub (xxyan0604/zeji, 私有)
                        │  GitHub Webhook
                        ▼
              云服务器 Jenkins（节点 yun-node，宿主机执行）
                1. checkout scm（用 PAT 拉私有库）
                2. cp /home/docker/zeji/.env ./.env
                3. docker stop/rm zeji
                4. docker compose up -d --build   ← vendor/ 已入库，直接可构建
                5. docker compose ps + inspect 状态检查
```

---

## 0. 先选触发方式

| 方案 | 条件 | 延迟 | 推荐度 |
|---|---|---|---|
| **A. GitHub Webhook** | Jenkins 有公网 IP/域名，安全组放行 | 秒级 | ★★★★★ |
| **B. 轮询 SCM** | Jenkins 不需要被外网访问 | 最多 5 分钟 | ★★★★ |
| C. 手动点构建 | 无所谓 | — | 调试用 |

当前 `Jenkinsfile` **没有** `pollSCM`，靠第 4 节的 Webhook 触发（Jenkins 有公网 IP）。
若要用方案 B，在 `options { ... }` 后自行加一段：

```groovy
triggers { pollSCM('H/5 * * * *') }
```

---

## 0.4 推荐方案：给宿主机配一个 Jenkins 子节点

**这是容器化 Jenkins 的最佳解法**：给宿主机配一个 SSH 子节点，让检出、构建、
部署全部在宿主机层面执行。相比把 `docker.sock` 挂进 Jenkins 容器：

| | 挂 socket 进容器（0.5 节） | 宿主机 SSH 子节点（本节） |
|---|---|---|
| 容器权限 | 等同宿主机 root | 无任何特权 |
| docker CLI | 要额外挂载或容器内安装 | 宿主机原生，版本一致 |
| 路径一致性 | `--env-file` 有坑（CLI 在容器内读文件） | CLI 与文件同机，路径天然一致 |
| 额外依赖 | 无 | 宿主机需 JRE + sshd |
| 适用 | 图省事 / 一次性 | 长期使用、服务器不止你一个人用 |

### 一键准备（在宿主机上跑）

```bash
sudo bash deploy/setup_host_agent.sh            # 建账号、加 docker 组、生成 SSH 密钥
sudo bash deploy/setup_host_agent.sh --install-java   # 缺 JRE 时用这个
```

脚本最后会打印一段私钥和 Jenkins 节点表单，照着填即可。

### 三个容易填错的地方

1. **Host 不能填 `127.0.0.1`**——Jenkins 在容器里，那是容器自己。
   脚本会自动算出宿主机内网 IP；Jenkins 若用 `--network host` 才填 `127.0.0.1`。
2. **宿主机必须有 Java**，否则节点连上就断开（agent.jar 跑不起来）。
   `apt-get install -y openjdk-17-jre-headless` / `yum install -y java-17-openjdk-headless`。
3. **标签要和 Jenkinsfile 对上**：当前 `Jenkinsfile` 写死 `agent { label 'yun-node' }`，
   所以节点 Labels 必须填 `yun-node`（或把文件里的标签改成你的实际标签）。

### 验证

```bash
# Jenkins 网页 → 节点 host → 日志，出现 Agent successfully connected
# 然后在宿主机上确认工作区真的落在本地
ls /opt/jenkins-agent/workspace/zeji
```

之后 Webhook、凭据、任务配置跟方案 A/B 完全一样，不需要改。

---

## 0.5 备选方案：直接把 docker 能力塞进 Jenkins 容器

（如果已经按 0.4 配好宿主机子节点，这一节可以跳过。）

用 `docker run jenkins/jenkins:lts` 装的 Jenkins，默认**没有 docker 命令、连不上 docker**，
流水线会在「构建镜像」那一步直接失败。缺三样：

| 缺什么 | 后果 | 补法 |
|---|---|---|
| `/var/run/docker.sock` | 容器内没有 daemon 可连 | `-v /var/run/docker.sock:/var/run/docker.sock` |
| docker CLI | `docker: command not found` | `-v /usr/bin/docker:/usr/bin/docker` |
| docker 组 GID | `permission denied while trying to connect to the Docker daemon socket` | `--group-add <宿主机docker组GID>` |

**还有个隐蔽陷阱**：`-v` 的卷路径由 **daemon** 解析（指宿主机），但 `--env-file`
由 **CLI** 读取（指容器内）。CLI 跑在 Jenkins 容器里时：

```
-v /opt/zeji/app/data:/app/data       -> daemon 解析，读到宿主机的目录   ✓
--env-file /opt/zeji/app/zeji.env     -> CLI 读取，读的是容器内的路径     ✗
```

所以还要把 `-v /opt/zeji:/opt/zeji` 挂进去，两边路径保持一致。

### 一键处理

```bash
sudo bash deploy/jenkins_container_setup.sh            # 先诊断，打印建议命令
sudo bash deploy/jenkins_container_setup.sh --apply    # 确认后自动重建
```

脚本会沿用原有的端口映射和数据卷，只补缺失项；旧容器改名为 `jenkins-bak` 保留，
不会删数据。重建完成后自动验证：

```bash
docker exec -u jenkins jenkins docker ps    # 能列出容器就说明通了
```

### 手工等价命令

```bash
DOCKER_GID=$(getent group docker | cut -d: -f3)     # 通常是 999 或 989

docker stop jenkins && docker rename jenkins jenkins-bak

docker run -d --name jenkins --restart unless-stopped \
  --group-add $DOCKER_GID \
  -p 8080:8080 -p 50000:50000 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /usr/bin/docker:/usr/bin/docker \
  -v /opt/zeji:/opt/zeji \
  jenkins/jenkins:lts
```

> `-v jenkins_home:/var/jenkins_home` 必须和你原来那个卷名一致，否则任务和配置会丢。
> 不确定的话先 `docker inspect jenkins --format '{{range .Mounts}}{{println .Source .Destination}}{{end}}'` 看。

若挂载的二进制跑不起来（报 `docker: not found` 或缺少动态库），改成容器内安装：

```bash
docker exec -u root jenkins bash -c \
  "apt-get update && apt-get install -y docker.io"
```

> 安全提示：把 docker socket 给 Jenkins 等同于给了宿主机 root 权限，
> 只建议在自己独占的服务器上这么做。

## 1. 服务器一次性初始化

在云服务器上执行（把本仓库的 `deploy/prepare_host.sh` 传上去，或直接在服务器上
`git clone` 后运行）：

```bash
sudo bash deploy/prepare_host.sh
# 若服务器上已经有一个跑着的旧容器，把它的 data/config.ini 迁过来：
sudo MIGRATE_FROM=旧容器名 bash deploy/prepare_host.sh
```

脚本会做四件事，也可以手工做：

```bash
# ① 部署目录（数据持久化在这里，容器随便换）
sudo mkdir -p /opt/zeji/app/data /opt/zeji/app/logs /opt/zeji/vendor

# ② 运行期环境变量（口令 / API Key，绝不进 git）
sudo tee /opt/zeji/app/zeji.env >/dev/null <<'EOF'
ZEJI_PASSWORD=你的登录口令
ZEJI_LLM_API_KEY=sk-xxxxxx
ZEJI_LOG_FILE=logs/access.log
TZ=Asia/Shanghai
EOF
sudo chmod 600 /opt/zeji/app/zeji.env

# ③ 让 jenkins 用户能执行 docker
sudo usermod -aG docker jenkins
sudo systemctl restart jenkins
sudo -u jenkins docker info >/dev/null && echo "docker 权限 OK"

# ④ 检查能否访问 GitHub
timeout 25 git ls-remote https://github.com/xxyan0604/zeji.git && echo OK
```

**如果 Jenkins 跑在 Docker 容器里**（很常见），`usermod` 没用，需要它启动时挂上
docker socket 并自带 docker CLI：

```bash
docker run -d --name jenkins -p 8080:8080 -p 50000:50000 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /opt/zeji:/opt/zeji \
  jenkins/jenkins:lts
# 进容器装 CLI：
docker exec -u root jenkins bash -c \
  "apt-get update && apt-get install -y docker.io && usermod -aG docker jenkins"
```

---

## 2. vendor/ 离线构建资源（已入库，一般不用管）

`Dockerfile` 里有：

```dockerfile
COPY vendor/fonts/wqy-zenhei.ttc /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc
COPY vendor/wheels/ ./wheels/
```

源路径不存在时 `docker build` 会直接报
`COPY failed: file not found in build context`。

**vendor/ 现在已经纳入 git**（48MB：2 个中文字体 + 14 个 Linux wheels），
正常 `git clone` 就自带，Jenkins 拉下来即可构建，不需要任何额外准备。

如果仍然报这个错，说明拉到的代码里没有 vendor，按顺序排查：

```bash
# ① 服务器上的工作区是不是旧代码（在 Jenkins 工作区里看）
ls vendor/wheels | wc -l        # 应为 14

# ② 缺了就从服务器缓存补（deploy/ensure_vendor.sh 会自动做这件事）
bash deploy/ensure_vendor.sh

# ③ 缓存也没有就在服务器上在线生成（需访问 Debian 镜像站 + PyPI）
DEB_MIRROR=https://mirrors.tuna.tsinghua.edu.cn/debian \
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
python3 scripts/update_vendor.py

# ④ 或者从本机直接传
scp -r vendor/* root@<服务器IP>:/opt/zeji/vendor/
```

> 升级依赖后记得 `git add vendor && git commit`，否则 CI 拉到的还是旧的 wheels。

---

## 3. 坑 2：GitHub 访问

仓库是**私有**的，Jenkins 需要凭据；国内云服务器直连 GitHub 又经常超时。

**凭据**：GitHub → Settings → Developer settings → Personal access tokens →
Fine-grained（或 classic 勾选 `repo`）→ 生成后保存。
Jenkins → Manage Jenkins → Credentials → System → Global credentials →
Add Credentials → *Username with password*：
- Username：`xxyan0604`
- Password：**token**（不是账号密码）
- ID：`zeji-github`

**网络**（可选，直连不通时）：

```bash
# 服务器配代理（Jenkins 与其 git 都走它）
git config --global http.proxy  http://<代理host>:<port>
git config --global https.proxy http://<代理host>:<port>
# 或在 Jenkins：Manage Jenkins → System → HTTP Proxy 里填
```

> 注意：`ghproxy` 之类的加速只对**公开**仓库有效，私有库拿不到，只能走代理或直连。
> 若实在拉不动，可把仓库改成公开（本仓库已排除 config.ini / data/，不含敏感信息）。

---

## 4. 方案 A：配置 GitHub Webhook

### 4.1 Jenkins 侧

1. 插件：Manage Jenkins → Plugins 安装 **GitHub Integration Plugin**
   （或至少 Git + Pipeline，通常默认已有）。
2. Manage Jenkins → System → **Jenkins Location** → Jenkins URL 填成
   真实可访问的地址，例如 `http://1.2.3.4:8080/`（用域名更好）。
3. 新建任务 → **Pipeline** → 名称 `zeji`：
   - Build Triggers：勾选 **GitHub hook trigger for GITScm polling**
   - Pipeline → Definition：**Pipeline script from SCM**
     - SCM：Git
     - Repository URL：`https://github.com/xxyan0604/zeji.git`
     - Credentials：选上面建的 `zeji-github`
     - Branch Specifier：`*/master`
     - Script Path：`Jenkinsfile`

### 4.2 GitHub 侧

Jenkins 有公网 IP 的话，Payload URL 直接写 `http://<公网IP>:8080/github-webhook/`。
先确认端口确实映射出来了：

```bash
docker ps --filter name=jenkins --format '{{.Ports}}'   # 应看到 0.0.0.0:8080->8080/tcp
curl -sS -o /dev/null -w "%{http_code}\n" http://<公网IP>:8080/github-webhook/   # 405/403 都算通了
```

仓库 → Settings → Webhooks → Add webhook：

| 项 | 值 |
|---|---|
| Payload URL | `http://<服务器IP>:8080/github-webhook/`（结尾斜杠必须有） |
| Content type | `application/json` |
| Secret | 建议填一串随机字符串（与 Jenkins 高级选项里的 Secret 保持一致） |
| Which events | 只勾 **Just the push event** |
| Active | ✔ |

### 4.3 放行端口

云服务器安全组 / 防火墙放行 **8080**（或只对你办公网 IP 放行）。
不想直接暴露 Jenkins 的话，用 Nginx 只转发 webhook 这一个路径：

```nginx
server {
    listen 80;
    server_name jenkins.example.com;

    # 只暴露 webhook 端点，其余一律 404
    location = /github-webhook/ {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
    location / { return 404; }
}
```

（有域名的话再套一层 Let's Encrypt 证书，GitHub 也支持 HTTPS 回调。）

---

## 5. 方案 B：不用公网，改轮询（当前文件未启用）

在 `Jenkinsfile` 的 `options { ... }` 后加：

```groovy
triggers { pollSCM('H/5 * * * *') }
```

Jenkins 就会每 5 分钟检查一次远端是否有新提交，有就自动构建，
**不需要公网 IP、不需要开端口**。改频率把 `H/5` 换成 `H/2` 即可。

---

## 6. 验证

```bash
# 本机
git commit -am "测试 CI" && git push

# 服务器上看日志
docker logs -f jenkins            # Jenkins 容器化部署时
# 或 Jenkins 网页 → zeji 任务 → Console Output
```

应该看到：`拉取代码 → 准备环境文件 → 停止旧容器 → 构建并启动 → 状态检查`，
最后打印容器状态。然后：

```bash
docker ps --filter name=zeji
docker logs --tail 20 zeji
curl http://127.0.0.1:8000/api/health
```

---

## 7. 回滚

**自动**：`deploy.sh` 在启动新容器后做 30 次 × 2 秒健康检查，不通过就自动
`docker tag zeji:previous zeji:latest` 并重启旧版本，构建标记失败。

**手动**：

```bash
docker rm -f zeji
docker tag zeji:previous zeji:latest
docker run -d --name zeji --restart unless-stopped \
  --env-file /opt/zeji/app/zeji.env -p 8000:8000 \
  -v /opt/zeji/app/data:/app/data \
  -v /opt/zeji/app/logs:/app/logs \
  zeji:latest
```

---

## 8. 排障表

| 现象 | 原因 | 处理 |
|---|---|---|
| `COPY vendor/...: no such file or directory` | vendor 没准备好 | 跑 `deploy/ensure_vendor.sh`，或按第 2 节 scp 一份到 `/opt/zeji/vendor` |
| `Permission denied while trying to connect to the Docker daemon socket` | jenkins 用户不在 docker 组 | `usermod -aG docker jenkins` + 重启 Jenkins；容器化 Jenkins 要挂 `/var/run/docker.sock` |
| `Failed to connect to github.com` / 拉取超时 | 国内网络 | 配 git 代理或 Jenkins HTTP Proxy（第 3 节） |
| `Authentication failed` 拉取仓库 | PAT 无 repo 权限或已过期 | 重新生成 PAT 并更新 Jenkins 凭据 |
| Webhook 一直 404 / 超时 | 端口未放行、Jenkins URL 配错、少了结尾斜杠 | 检查安全组 8080、Jenkins Location、Payload URL 结尾 `/` |
| Webhook 200 但不触发构建 | 没勾 GitHub hook trigger，或分支不匹配 | 勾上触发器；确认 push 的是 `master` |
| 构建成功但页面还是旧的 | 浏览器/镜像层缓存 | 确认 `docker ps` 的镜像 tag 是新的，`docker logs` 看启动时间 |
| 登录后老被踢回登录页 | 两个 worker 各自生成了 SECRET_KEY | Dockerfile 已用 `--preload`；不要改掉这个参数 |
| `zeji.env` 里口令为空 | 首次启动会自动生成并打印到日志 | `docker logs zeji | grep -i 口令` |

---

## 9. 安全提醒

- `/opt/zeji/app/zeji.env` 与 `config.ini` 含登录口令和 DeepSeek Key，
  权限设 `600`，且永远不要提交到 git（已在 `.gitignore` 中）。
- 容器只映射 `8000`，Jenkins 的 `8080`/`50000` 不要对全网开放。
- GitHub PAT 只给 `repo` 只读范围，够用即可；泄露可随时 revoke。
