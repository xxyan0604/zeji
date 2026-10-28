# -*- coding: utf-8 -*-
"""重建 vendor/ 离线构建资源（字体 + Linux wheels）。

用途：镜像构建已改为「零外网」——中文字体与全部 Python 依赖都从 vendor/ 内置。
vendor/ 是二进制不入库，换机器或升级依赖时运行本脚本即可重建：

    python scripts/update_vendor.py            # 重建全部
    python scripts/update_vendor.py --wheels   # 只更新依赖 wheels

产物：
    vendor/fonts/wqy-zenhei.ttc      黑体（Debian bookworm fonts-wqy-zenhei）
    vendor/fonts/uming.ttc           宋体（Debian bookworm fonts-arphic-uming）
    vendor/zoneinfo/Asia-Shanghai    时区文件（TZ=Asia/Shanghai）
    vendor/wheels/*.whl              linux x86_64 / CPython 3.12 全量依赖

依赖：pip（随 Python 自带）；字体提取需要 zstandard（自动 pip 安装到当前环境）。
"""
import argparse
import io
import lzma
import os
import subprocess
import sys
import tarfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, "vendor")

# Debian bookworm（与 Dockerfile 基础镜像 python:3.12-slim-bookworm 一致）
# 源站可用环境变量 DEB_MIRROR 覆盖（国内服务器直连 deb.debian.org 常超时）：
#   DEB_MIRROR=https://mirrors.tuna.tsinghua.edu.cn/debian python scripts/update_vendor.py
#   DEB_MIRROR=https://mirrors.aliyun.com/debian        python scripts/update_vendor.py
# 注意：镜像站的 pool/ 目录结构与官方一致，只换域名即可。
DEB_MIRROR = os.environ.get("DEB_MIRROR", "http://deb.debian.org/debian").rstrip("/")

DEBS = {
    "fonts-wqy-zenhei_0.9.45-9_all.deb":
        f"{DEB_MIRROR}/pool/main/f/fonts-wqy-zenhei/",
    "fonts-arphic-uming_0.2.20080216.2-11_all.deb":
        f"{DEB_MIRROR}/pool/main/f/fonts-arphic-uming/",
    "tzdata_2026b-0+deb12u1_all.deb":
        f"{DEB_MIRROR}/pool/main/t/tzdata/",
}
WANT = {
    "fonts-wqy-zenhei_0.9.45-9_all.deb":
        [("usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "fonts/wqy-zenhei.ttc")],
    "fonts-arphic-uming_0.2.20080216.2-11_all.deb":
        [("usr/share/fonts/truetype/arphic/uming.ttc", "fonts/uming.ttc")],
    "tzdata_2026b-0+deb12u1_all.deb":
        [("usr/share/zoneinfo/Asia/Shanghai", "zoneinfo/Asia-Shanghai")],
}
WHEEL_PKGS = ["reportlab", "openpyxl", "flask", "gunicorn"]   # 平台 wheels 走 PyPI
SDIST_PKGS = ["tyme4py"]                                     # 只有 sdist，本地编通用 wheel
PY = sys.executable


def download(url, dest, retries=6):
    """带断点续传的下载（deb.debian.org 在国内链路上经常只传一半）。"""
    for i in range(1, retries + 1):
        req = urllib.request.Request(url)
        start = os.path.getsize(dest) if os.path.exists(dest) else 0
        if start:
            req.add_header("Range", f"bytes={start}-")
        try:
            with urllib.request.urlopen(req, timeout=90) as r, open(dest, "ab") as f:
                total = r.headers.get("Content-Length")
                total = int(total) + start if total else None
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
            size = os.path.getsize(dest)
            print(f"  下载完成 {os.path.basename(dest)} ({size} bytes)")
            return size
        except Exception as e:
            print(f"  第 {i} 次下载中断（{e}），续传重试…")
    raise SystemExit(f"下载失败：{url}")


def extract_deb(deb_path, wanted):
    """deb -> ar -> data.tar(.zst/.xz) -> 提取指定文件到 vendor/。"""
    try:
        import zstandard
    except ImportError:
        subprocess.check_call([PY, "-m", "pip", "install", "-q", "zstandard"])
        import zstandard

    data = open(deb_path, "rb").read()
    assert data[:8] == b"!<arch>\n", f"{deb_path} 不是有效的 deb"
    pos, members = 8, {}
    while pos + 60 <= len(data):
        hdr = data[pos:pos + 60]
        name = hdr[:16].decode(errors="replace").rstrip().rstrip("/")
        size = int(hdr[48:58].decode().strip())
        members[name] = data[pos + 60:pos + 60 + size]
        pos += 60 + size + (size % 2)

    payload = comp = None
    for n in ("data.tar.zst", "data.tar.xz", "data.tar.gz", "data.tar"):
        if n in members:
            payload, comp = members[n], n
            break
    assert payload, f"{deb_path} 中找不到 data.tar"
    if comp.endswith(".zst"):
        payload = zstandard.ZstdDecompressor().decompress(
            payload, max_output_size=300 * 1024 * 1024)
    elif comp.endswith(".xz"):
        payload = lzma.decompress(payload)

    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as tar:
        names = {m.name.lstrip("./"): m for m in tar.getmembers()}
        for src, rel_out in wanted:
            assert src in names, f"{deb_path} 中没有 {src}"
            out = os.path.join(VENDOR, rel_out)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with tar.extractfile(names[src]) as f, open(out, "wb") as w:
                w.write(f.read())
            print(f"  提取 {src} -> vendor/{rel_out} ({os.path.getsize(out)} bytes)")


def update_fonts():
    print("== 下载并提取字体 / 时区（Debian bookworm）==")
    tmp = os.path.join(VENDOR, ".debs")
    os.makedirs(tmp, exist_ok=True)
    for name, base in DEBS.items():
        dest = os.path.join(tmp, name)
        if not os.path.exists(dest) or os.path.getsize(dest) == 0:
            download(base + name, dest)
        extract_deb(dest, WANT[name])
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)

    # 校验字体可被 reportlab 打开（与容器内 pdf.py 用法一致）
    from reportlab.pdfbase.ttfonts import TTFont
    for p in ("wqy-zenhei.ttc", "uming.ttc"):
        path = os.path.join(VENDOR, "fonts", p)
        TTFont("T", path, subfontIndex=0)
        print(f"  reportlab 校验通过：{p}")


def update_wheels():
    print("== 下载 Linux x86_64 / CPython 3.12 依赖 wheels ==")
    wheels = os.path.join(VENDOR, "wheels")
    os.makedirs(wheels, exist_ok=True)
    for f in os.listdir(wheels):
        os.remove(os.path.join(wheels, f))

    # 只有 sdist 的包（纯 Python）：先下 sdist 再本地编通用 wheel
    for pkg in SDIST_PKGS:
        subprocess.check_call([PY, "-m", "pip", "download", "-q", "--no-deps",
                               "-d", wheels, pkg])
        sdists = [f for f in os.listdir(wheels) if f.endswith(".tar.gz")]
        for s in sdists:
            subprocess.check_call([PY, "-m", "pip", "wheel", "-q", "--no-deps",
                                   "-w", wheels, os.path.join(wheels, s)])
            os.remove(os.path.join(wheels, s))

    subprocess.check_call([
        PY, "-m", "pip", "download", "-q", "--only-binary=:all:",
        "--platform", "manylinux2014_x86_64", "--python-version", "3.12",
        "-d", wheels, *WHEEL_PKGS,
    ])

    # 离线解析自检：全部依赖必须能在 wheels 里闭环
    check = os.path.join(VENDOR, ".check")
    subprocess.check_call([
        PY, "-m", "pip", "download", "-q", "--no-index",
        "--find-links", wheels, "--only-binary=:all:",
        "--platform", "manylinux2014_x86_64", "--python-version", "3.12",
        "-d", check, *WHEEL_PKGS, *SDIST_PKGS,
    ])
    for root, _, files in os.walk(check, topdown=False):
        for f in files:
            os.remove(os.path.join(root, f))
        os.rmdir(root)
    n = len([f for f in os.listdir(wheels) if f.endswith(".whl")])
    print(f"  wheels 就绪：{n} 个，离线解析自检通过")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wheels", action="store_true", help="只更新依赖 wheels")
    args = ap.parse_args()
    os.makedirs(VENDOR, exist_ok=True)
    if not args.wheels:
        update_fonts()
    update_wheels()
    print("\nvendor/ 重建完成。")


if __name__ == "__main__":
    main()
