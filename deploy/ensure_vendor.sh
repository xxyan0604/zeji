#!/usr/bin/env bash
# ============================================================
# 准备离线构建资源 vendor/
#
# 背景：vendor/（中文字体 + Linux wheels，约 38MB）被 .gitignore 排除，
#       不会进 GitHub。而 Dockerfile 里有
#           COPY vendor/fonts/wqy-zenhei.ttc ...
#           COPY vendor/wheels/ ./wheels/
#       vendor 缺失时 docker build 会直接失败（COPY 源不存在）。
#       所以在云端构建前必须先把它补齐，取用顺序：
#         1) 工作区里已有 vendor/      -> 直接用
#         2) 服务器缓存 $VENDOR_CACHE  -> 复制过来（推荐，秒级）
#         3) 都没有                     -> 在线生成（需访问 Debian 镜像站与 PyPI）
#
# 用法：VENDOR_CACHE=/opt/zeji/vendor bash deploy/ensure_vendor.sh
#       REBUILD_VENDOR=1 ... 强制走第 3 步
# ============================================================
set -euo pipefail

VENDOR_CACHE="${VENDOR_CACHE:-/opt/zeji/vendor}"
DEB_MIRROR="${DEB_MIRROR:-https://mirrors.tuna.tsinghua.edu.cn/debian}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
export PIP_INDEX_URL

echo "== 检查离线构建资源 vendor/ =="

vendor_ok() {
    [ -f vendor/fonts/wqy-zenhei.ttc ] &&
    [ -f vendor/fonts/uming.ttc ] &&
    [ -f vendor/zoneinfo/Asia-Shanghai ] &&
    [ -n "$(ls vendor/wheels/*.whl 2>/dev/null)" ]
}

if [ "${REBUILD_VENDOR:-0}" != "1" ] && vendor_ok; then
    echo "   工作区已存在完整 vendor/，跳过"
    exit 0
fi

if [ "${REBUILD_VENDOR:-0}" != "1" ] && [ -d "$VENDOR_CACHE" ] && \
   [ -n "$(ls "$VENDOR_CACHE"/wheels/*.whl 2>/dev/null)" ] && \
   [ -f "$VENDOR_CACHE/fonts/wqy-zenhei.ttc" ]; then
    echo "   从服务器缓存复制：$VENDOR_CACHE -> vendor/"
    mkdir -p vendor
    cp -r "$VENDOR_CACHE"/. vendor/
    vendor_ok || { echo "缓存不完整，改为在线生成"; rm -rf vendor; }
fi

if ! vendor_ok; then
    echo "== 在线生成 vendor/（首次构建或缓存缺失时才会发生）=="
    echo "   Debian 镜像：$DEB_MIRROR"
    echo "   PyPI 镜像  ：$PIP_INDEX_URL"
    : "${PYTHON:=python3}"
    # 字体提取需要 reportlab / zstandard；在线安装一次即可
    "$PYTHON" -m pip install -q --disable-pip-version-check reportlab zstandard \
        || echo "（依赖安装失败，继续尝试，脚本内部会自行处理）"
    DEB_MIRROR="$DEB_MIRROR" "$PYTHON" scripts/update_vendor.py

    echo "   回填服务器缓存：$VENDOR_CACHE"
    mkdir -p "$VENDOR_CACHE"
    cp -r vendor/. "$VENDOR_CACHE"/
fi

# 最终自检：缺任何一个文件都要在这里 fail，别等到 docker build 才报错
missing=0
for f in vendor/fonts/wqy-zenhei.ttc vendor/fonts/uming.ttc \
         vendor/zoneinfo/Asia-Shanghai; do
    [ -f "$f" ] || { echo "缺少 $f"; missing=1; }
done
n=$(ls vendor/wheels/*.whl 2>/dev/null | wc -l)
[ "$n" -gt 0 ] || { echo "缺少 vendor/wheels/*.whl"; missing=1; }
[ "$missing" = "0" ] || { echo "vendor/ 准备失败"; exit 1; }

echo "== vendor/ 就绪：wheels $n 个 =="
