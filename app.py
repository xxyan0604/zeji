"""择吉历法 Web 后端（前后端分离）。

页面：
    /           公开页（无需登录）—— 只做「个人测算」
    /admin      私有页（需登录）—— 个人测算 + 整年测算
    /login      登录页

启动：
    python app.py                    # 读取 config.ini
    PORT=80 python app.py            # 环境变量优先
生产环境建议用 gunicorn：
    gunicorn -w 2 -b 0.0.0.0:8000 app:app

配置：
    优先级  环境变量 > config.ini > config.example.ini > 内置默认值
    口令    可写在 config.ini 的 [auth] password；留空则首次启动自动生成
"""
import configparser
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, g, jsonify, make_response, redirect, request,
                   send_file, send_from_directory)

from src import access_log
from src import config as appconf
from src import day, pdf, zodiac
from src import chat as chat_engine
from src import llm as llm_mod

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")

# 读取配置（环境变量优先）
CONF = appconf.load_config(BASE_DIR)

SECRET_FILE = CONF["secret_file"]
CACHE_DIR = CONF["cache_dir"]
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(os.path.dirname(SECRET_FILE), exist_ok=True)

MIN_YEAR, MAX_YEAR = 1900, 2100
COOKIE_NAME = CONF["cookie_name"]
SESSION_DAYS = CONF["session_days"]
FAIL_DELAY = CONF["fail_delay"]

app = Flask(__name__, static_folder=None)
app.config["DEBUG"] = CONF["debug"]

# 生成 PDF 时串行化，避免并发写同一文件 / 重复注册字体
_pdf_lock = threading.Lock()

# LLM 增强层：没配 Key 或调用失败时自动退回规则引擎
LLM = llm_mod.build_client(CONF)

# 访问日志（JSONL，按大小轮转）
ACCESS_LOG = None
if CONF["log_enabled"]:
    ACCESS_LOG = access_log.create_logger(
        CONF["log_file"],
        max_bytes=CONF["log_max_bytes"],
        backup_count=CONF["log_backup_count"],
    )
    if ACCESS_LOG is None:
        print(f"警告：访问日志初始化失败，已跳过。请检查目录权限：{CONF['log_file']}")

print(f"LLM：{'已启用 ' + CONF['llm_model'] if LLM else '未启用（规则引擎）'}")
print(f"日志：{CONF['log_file']}（{CONF['log_max_bytes'] // 1024 // 1024}MB × "
      f"{CONF['log_backup_count']} 份）" if ACCESS_LOG else "日志：未启用")


@app.before_request
def _begin_request():
    g._t0 = time.perf_counter()
    g._log = {}


@app.after_request
def _finish_request(resp):
    """记录一次访问；健康检查和 favicon 不记，避免刷屏。"""
    if ACCESS_LOG is None:
        return resp
    if request.path in ("/api/health", "/favicon.ico"):
        return resp

    query = ""
    if request.query_string:
        pairs = []
        for key, value in request.args.items(multi=True):
            if any(word in key.lower() for word in ("token", "key", "password", "secret")):
                value = "***"
            pairs.append(f"{key}={value}")
        query = "&".join(pairs)[:300]

    entry = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ip": request.remote_addr or "",
        "method": request.method,
        "path": request.path,
        "query": query,
        "status": resp.status_code,
        "ms": int((time.perf_counter() - getattr(g, "_t0", time.perf_counter())) * 1000),
        "auth": _is_authed(),
        "ua": (request.headers.get("User-Agent") or "")[:160],
    }
    entry.update(getattr(g, "_log", None) or {})
    access_log.write(ACCESS_LOG, entry)
    return resp


# ==================== 认证 ====================

def _load_auth():
    """确定口令与签名密钥：配置优先，缺失则生成并持久化。"""
    password = CONF["password"]
    secret = CONF["secret"]

    if os.path.exists(SECRET_FILE):
        try:
            with open(SECRET_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            secret = secret or data.get("secret")
            password = password or data.get("password")
        except Exception:
            pass

    generated = False
    if not secret:
        secret = secrets.token_hex(32)
        generated = True
    if not password:
        password = secrets.token_urlsafe(9)
        generated = True

    if generated:
        try:
            with open(SECRET_FILE, "w", encoding="utf-8") as f:
                json.dump({"secret": secret, "password": password},
                          f, ensure_ascii=False, indent=2)
        except OSError:
            pass
        if not CONF["password"] and password:
            print("=" * 58)
            print(f"  已生成访问口令（请妥善保存）：{password}")
            print(f"  可写入 {CONF['config_file']} 的 [auth] password 覆盖")
            print("=" * 58)

    return secret, password


SECRET_KEY, ACCESS_PASSWORD = _load_auth()


def _sign(expires_at):
    msg = f"zeji|{expires_at}".encode("utf-8")
    return hmac.new(SECRET_KEY.encode("utf-8"), msg, "sha256").hexdigest()


def _make_token():
    exp = int(time.time()) + SESSION_DAYS * 86400
    return f"{exp}.{_sign(exp)}"


def _token_valid(token):
    if not token or "." not in token:
        return False
    exp_str, sig = token.rsplit(".", 1)
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    if exp < time.time():
        return False
    return hmac.compare_digest(sig, _sign(exp))


def _is_authed():
    return _token_valid(request.cookies.get(COOKIE_NAME))


def login_required(view):
    """私有页面 / 接口的守卫，未登录则跳转登录页。"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not _is_authed():
            if request.path.startswith("/api/"):
                return jsonify({"error": "未登录或登录已过期"}), 401
            return redirect(f"/login?next={request.path}")
        return view(*args, **kwargs)
    return wrapper


# ==================== 参数校验 ====================

def _parse_year(value):
    try:
        year = int(value)
    except (TypeError, ValueError):
        abort(400, description="年份必须是整数")
    if not (MIN_YEAR <= year <= MAX_YEAR):
        abort(400, description=f"年份需在 {MIN_YEAR}~{MAX_YEAR} 之间")
    return year


def _parse_zodiac(value):
    if value is None:
        abort(400, description="缺少属相参数 zodiac")
    value = value.strip()
    if value not in zodiac.ZODIAC_ORDER:
        abort(400, description="属相不合法，应为十二生肖之一")
    return value


def _parse_brother(value):
    """是否有兄弟；默认 False（无兄弟）。"""
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "yes", "y", "是", "有")


# ==================== 数据组装 ====================

def _month_payload(year, month, brother):
    auspicious, all_rows = day.month_days(year, month, brother)
    return {
        "month": month,
        "month_name": zodiac.MONTH_NAMES[month],
        "zodiacs": zodiac.zodiacs_of_month(month),
        "auspicious": auspicious,
        "all": all_rows,
    }


def _common_payload():
    return {
        "headers": day.HEADERS,
        "good_stars": sorted(pdf.GOOD_STARS),
        "nine_stars_xiong": day.NINE_STARS_XIONG,
        "jishi": pdf.jishi_data(),
    }


# ==================== 页面 ====================

def _page(filename):
    return send_from_directory(WEB_DIR, filename)


@app.get("/")
def page_public():
    """公开页：只做个人测算。"""
    return _page("index.html")


@app.get("/admin")
def page_admin():
    """私有页：个人测算 + 整年测算，需登录。"""
    if not _is_authed():
        return redirect("/login?next=/admin")
    return _page("admin.html")


@app.get("/admin/logs")
def page_logs():
    """访问日志查看页（需登录）。"""
    if not _is_authed():
        return redirect("/login?next=/admin/logs")
    return _page("logs.html")


@app.get("/login")
def page_login():
    if _is_authed():
        return redirect("/admin")
    return _page("login.html")


@app.get("/chat")
def page_chat():
    """对话择吉页（公开，无需登录）。"""
    return _page("chat.html")


@app.post("/api/login")
def api_login():
    data = request.get_json(silent=True) or request.form
    password = str(data.get("password", ""))
    if not password:
        g._log.update({"event": "login", "ok": False, "error": "empty"})
        return jsonify({"error": "请输入访问口令"}), 400
    if not hmac.compare_digest(password, ACCESS_PASSWORD):
        g._log.update({"event": "login", "ok": False, "error": "bad_password"})
        time.sleep(0.8)          # 轻微延时，缓解暴力尝试
        return jsonify({"error": "口令不正确"}), 401

    g._log.update({"event": "login", "ok": True})
    resp = make_response(jsonify({"ok": True}))
    resp.set_cookie(COOKIE_NAME, _make_token(), max_age=SESSION_DAYS * 86400,
                    httponly=True, samesite="Lax", path="/")
    return resp


@app.post("/api/logout")
def api_logout():
    g._log.update({"event": "logout"})
    resp = make_response(jsonify({"ok": True}))
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


# ==================== API：每日吉时 ====================

@app.get("/api/jishi")
def api_jishi():
    return jsonify(pdf.jishi_data())


@app.get("/api/health")
def api_health():
    return jsonify({"status": "ok", "llm": bool(LLM), "log": ACCESS_LOG is not None})


@app.get("/api/admin/logs")
@login_required
def api_admin_logs():
    """读取访问日志（当前文件 + 轮转文件），供管理台展示。"""
    if ACCESS_LOG is None:
        return jsonify({"error": "日志未启用"}), 503

    try:
        limit = int(request.args.get("limit", 200))
    except (TypeError, ValueError):
        limit = 200
    limit = min(max(limit, 1), 500)

    keyword = (request.args.get("q") or "").strip()[:100]
    path_prefix = (request.args.get("path") or "").strip()[:80]
    status = re.sub(r"[^0-9x]", "", (request.args.get("status") or "").lower())[:3]

    entries = access_log.read_entries(
        CONF["log_file"],
        backup_count=CONF["log_backup_count"],
        limit=limit,
        keyword=keyword,
        path_prefix=path_prefix,
        status=status,
    )

    return jsonify({
        "count": len(entries),
        "entries": entries,
        "now": datetime.now().astimezone().isoformat(timespec="seconds"),
        "settings": {
            "enabled": CONF["log_enabled"],
            "file": CONF["log_file"],
            "max_mb": round(CONF["log_max_bytes"] / 1024 / 1024, 2),
            "backup_count": CONF["log_backup_count"],
        },
        "files": access_log.describe(CONF["log_file"], CONF["log_backup_count"]),
        "llm": {
            "enabled": bool(LLM),
            "model": CONF["llm_model"],
            "base_url": CONF["llm_base_url"],
        },
    })


# ==================== API：整年测算（私有） ====================

@app.get("/api/year/<int:year>")
@login_required
def api_year(year):
    year = _parse_year(year)
    payload = {"year": year, "mode": "year", **_common_payload()}
    payload["zodiacs"] = [
        {"zodiac": z, "line": zodiac.zodiac_line(year, z)}
        for z in zodiac.ZODIAC_ORDER
    ]
    payload["months"] = [_month_payload(year, m, False) for m in range(1, 13)]
    return jsonify(payload)


@app.get("/api/year/<int:year>/pdf")
@login_required
def api_year_pdf(year):
    year = _parse_year(year)
    path = _pdf_path(f"year_{year}")
    _ensure_pdf(path, lambda p: pdf.build_pdf(year, brother=False, output_path=p))
    return _send_pdf(path, f"{year}年择吉历法数据表格.pdf")


# ==================== API：对话择吉（公开） ====================

@app.post("/api/chat")
def api_chat():
    """无状态对话接口：前端回传 slots，服务端只做解析与计算。"""
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    if not isinstance(message, str):
        abort(400, description="message 必须是字符串")
    if len(message) > 500:
        message = message[:500]

    slots = data.get("slots")
    if slots is not None and not isinstance(slots, dict):
        abort(400, description="slots 必须是对象")

    # 每次请求新建引擎，保证“明年/今年”按当天日期解析
    engine = chat_engine.ChatEngine(
        llm=LLM,
        use_llm_extract=CONF["llm_extract"],
        use_llm_rephrase=CONF["llm_rephrase"],
    )
    payload = engine.respond(message, slots or {})

    g._log.update({
        "event": "chat",
        "msg": message[:120],
        "slots": payload.get("slots"),
        "llm": engine.last_meta,
        "llm_on": bool(LLM),
    })
    return jsonify(payload)


# ==================== API：个人测算（公开 + 私有均可用） ====================

@app.get("/api/person")
def api_person():
    year = _parse_year(request.args.get("year"))
    zodiac_name = _parse_zodiac(request.args.get("zodiac"))
    brother = _parse_brother(request.args.get("brother"))

    payload = {
        "year": year, "mode": "person",
        "zodiac": zodiac_name, "brother": brother,
        "line": zodiac.zodiac_line(year, zodiac_name),
        **_common_payload(),
    }
    payload["months"] = [
        _month_payload(year, m, brother)
        for m in zodiac.daliyue_months(zodiac_name)
    ]
    return jsonify(payload)


@app.get("/api/person/pdf")
def api_person_pdf():
    year = _parse_year(request.args.get("year"))
    zodiac_name = _parse_zodiac(request.args.get("zodiac"))
    brother = _parse_brother(request.args.get("brother"))

    key = f"person_{year}_{_safe(zodiac_name)}_{int(brother)}"
    path = _pdf_path(key)
    _ensure_pdf(path, lambda p: pdf.build_person_pdf(
        year, zodiac_name, brother=brother, output_path=p))
    return _send_pdf(path, f"{year}年{zodiac_name}属相择吉历法数据表格.pdf")


# ==================== PDF 工具 ====================

def _safe(text):
    return re.sub(r"[^\w\u4e00-\u9fff-]", "", str(text))


def _pdf_path(key):
    return os.path.join(CACHE_DIR, f"{key}.pdf")


def _ensure_pdf(path, builder):
    """带缓存的 PDF 生成。builder(path) 负责写出文件。"""
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    with _pdf_lock:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return
        tmp = path + ".tmp"
        builder(tmp)
        os.replace(tmp, path)


def _send_pdf(path, download_name):
    resp = send_file(path, mimetype="application/pdf",
                     as_attachment=True, download_name=download_name)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(400)
def _bad_request(e):
    return jsonify({"error": str(getattr(e, "description", e))}), 400


@app.errorhandler(404)
def _not_found(e):
    return jsonify({"error": "接口或资源不存在"}), 404


if __name__ == "__main__":
    app.run(host=CONF["host"], port=CONF["port"], debug=CONF["debug"])
