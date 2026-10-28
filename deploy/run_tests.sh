#!/usr/bin/env bash
# ============================================================
# 构建前跑单元测试（可选阶段）
#
# 服务器的系统 Python 通常没装项目依赖，这里用独立 venv：
#   /opt/zeji/venv  首次自动创建，之后复用（装依赖只要几秒）
# 依赖安装优先走 vendor/wheels 离线安装，装不上再走 PyPI 镜像。
# 如果环境实在装不上，只警告不阻断部署——测试不该成为发布的阻塞点。
#
# 用法：bash deploy/run_tests.sh
# ============================================================
set -uo pipefail

VENV="${CI_VENV:-/opt/zeji/venv}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"

PY=""
if [ -x "$VENV/bin/python" ]; then
    PY="$VENV/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    echo "== 未找到 $VENV，尝试创建 =="
    # 注意：venv 建出来后必须确认 bin/python 真的存在（Linux 路径），
    # 否则（Windows / 异常环境）直接降级跳过，不要硬用。
    if python3 -m venv "$VENV" 2>/dev/null && [ -x "$VENV/bin/python" ]; then
        PY="$VENV/bin/python"
        "$PY" -m pip install -q --disable-pip-version-check --upgrade pip \
            || true
        if [ -n "$(ls vendor/wheels/*.whl 2>/dev/null)" ]; then
            echo "   离线安装依赖（vendor/wheels）"
            "$PY" -m pip install -q --disable-pip-version-check \
                --no-index --find-links vendor/wheels -r requirements.txt || \
            PIP_INDEX_URL="$PIP_INDEX_URL" "$PY" -m pip install -q \
                --disable-pip-version-check -r requirements.txt || true
        else
            PIP_INDEX_URL="$PIP_INDEX_URL" "$PY" -m pip install -q \
                --disable-pip-version-check -r requirements.txt || true
        fi
    fi
fi

if [ -z "$PY" ] || ! "$PY" -c "import flask, tyme4py" 2>/dev/null; then
    echo "!! 依赖不可用，跳过单元测试（不影响部署）"
    exit 0
fi

echo "== 单元测试（$PY）=="
if "$PY" -m unittest discover -s tests -v 2>&1 | tail -25; then
    echo "== 测试通过 =="
else
    echo "!! 测试失败：已中止本次部署"
    exit 1
fi
