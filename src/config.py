"""配置加载。

优先级（从高到低）：
    1. 环境变量       ZEJI_PASSWORD / ZEJI_SECRET / ZEJI_HOST / ZEJI_PORT
                      ZEJI_JISHI_FILE / ZEJI_CACHE_DIR / ZEJI_SECRET_FILE
    2. config.ini     本地配置（不要提交到代码仓库）
    3. config.example.ini  随代码分发的默认配置
    4. 内置默认值

所有相对路径都相对项目根目录解析。
"""
import configparser
import os
import tempfile

CONFIG_FILES = ("config.ini", "config.example.ini")

DEFAULTS = {
    "host": "0.0.0.0",
    "port": "8000",
    "debug": "false",
    "password": "",
    "secret": "",
    "session_days": "7",
    "cookie_name": "zeji_auth",
    "fail_delay": "0.8",
    "jishi_file": "jishi.xlsx",
    "cache_dir": "",
    "secret_file": "data/secret.json",
    "kb_file": "data/kb.json",
    # LLM（DeepSeek，OpenAI 兼容接口）
    "llm_enabled": "true",
    "llm_api_key": "",
    "llm_base_url": "https://api.deepseek.com",
    "llm_model": "deepseek-chat",
    "llm_timeout": "20",
    "llm_max_tokens": "700",
    "llm_extract": "true",
    "llm_rephrase": "true",
    "llm_kb": "true",
    # 访问日志
    "log_enabled": "true",
    "log_file": "logs/access.log",
    "log_max_mb": "5",
    "log_backup_count": "5",
}


def _to_bool(text, default=False):
    if text is None:
        return default
    return str(text).strip().lower() in ("1", "true", "yes", "on", "是")


def _to_float(text, default):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def _to_int(text, default):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def _abspath(base_dir, value, default):
    value = (value or default).strip()
    if not value:
        return ""
    if not os.path.isabs(value):
        value = os.path.join(base_dir, value)
    return os.path.abspath(value)


def _read_ini(base_dir):
    """按优先级读取配置文件，返回 (parser, 实际使用的文件名)。"""
    parser = configparser.ConfigParser()
    parser.read_dict({
        "server": {
            "host": DEFAULTS["host"],
            "port": DEFAULTS["port"],
            "debug": DEFAULTS["debug"],
        },
        "auth": {
            "password": DEFAULTS["password"],
            "secret": DEFAULTS["secret"],
            "session_days": DEFAULTS["session_days"],
            "cookie_name": DEFAULTS["cookie_name"],
            "fail_delay": DEFAULTS["fail_delay"],
        },
        "files": {
            "jishi_file": DEFAULTS["jishi_file"],
            "cache_dir": DEFAULTS["cache_dir"],
            "kb_file": DEFAULTS["kb_file"],
        },
        "llm": {
            "enabled": DEFAULTS["llm_enabled"],
            "api_key": DEFAULTS["llm_api_key"],
            "base_url": DEFAULTS["llm_base_url"],
            "model": DEFAULTS["llm_model"],
            "timeout": DEFAULTS["llm_timeout"],
            "max_tokens": DEFAULTS["llm_max_tokens"],
            "extract": DEFAULTS["llm_extract"],
            "rephrase": DEFAULTS["llm_rephrase"],
            "kb": DEFAULTS["llm_kb"],
        },
        "logs": {
            "enabled": DEFAULTS["log_enabled"],
            "file": DEFAULTS["log_file"],
            "max_mb": DEFAULTS["log_max_mb"],
            "backup_count": DEFAULTS["log_backup_count"],
        },
    })

    used = None
    for name in reversed(CONFIG_FILES):      # 先读默认，再被本地覆盖
        path = os.path.join(base_dir, name)
        if os.path.exists(path):
            try:
                parser.read(path, encoding="utf-8")
                used = path
            except Exception:
                continue
    if used is None:
        used = os.path.join(base_dir, CONFIG_FILES[-1])
    return parser, used


def load_config(base_dir):
    """读取配置，返回扁平化 dict。"""
    parser, used_file = _read_ini(base_dir)

    def get(section, option):
        return parser.get(section, option, fallback="").strip()

    default_cache = os.path.join(tempfile.gettempdir(), "zeji_pdf_cache")

    return {
        # server
        "host": os.environ.get("ZEJI_HOST") or get("server", "host") or DEFAULTS["host"],
        "port": _to_int(os.environ.get("ZEJI_PORT") or get("server", "port"),
                        int(DEFAULTS["port"])),
        "debug": _to_bool(os.environ.get("ZEJI_DEBUG") or get("server", "debug")),
        # auth
        "password": os.environ.get("ZEJI_PASSWORD") or get("auth", "password"),
        "secret": os.environ.get("ZEJI_SECRET") or get("auth", "secret"),
        "session_days": _to_int(get("auth", "session_days"),
                                int(DEFAULTS["session_days"])),
        "cookie_name": get("auth", "cookie_name") or DEFAULTS["cookie_name"],
        "fail_delay": _to_float(get("auth", "fail_delay"),
                                float(DEFAULTS["fail_delay"])),
        # files
        "jishi_file": _abspath(base_dir,
                               os.environ.get("ZEJI_JISHI_FILE")
                               or get("files", "jishi_file"),
                               DEFAULTS["jishi_file"]),
        "cache_dir": _abspath(base_dir,
                              os.environ.get("ZEJI_CACHE_DIR")
                              or get("files", "cache_dir"),
                              DEFAULTS["cache_dir"]) or default_cache,
        "secret_file": _abspath(base_dir,
                                os.environ.get("ZEJI_SECRET_FILE"),
                                DEFAULTS["secret_file"]),
        "kb_file": _abspath(base_dir,
                            os.environ.get("ZEJI_KB_FILE") or get("files", "kb_file"),
                            DEFAULTS["kb_file"]),
        # llm
        "llm_enabled": _to_bool(os.environ.get("ZEJI_LLM_ENABLED")
                                or get("llm", "enabled"), True),
        "llm_api_key": os.environ.get("ZEJI_LLM_API_KEY") or get("llm", "api_key"),
        "llm_base_url": (os.environ.get("ZEJI_LLM_BASE_URL")
                         or get("llm", "base_url")
                         or DEFAULTS["llm_base_url"]).rstrip("/"),
        "llm_model": (os.environ.get("ZEJI_LLM_MODEL")
                      or get("llm", "model")
                      or DEFAULTS["llm_model"]),
        "llm_timeout": _to_int(os.environ.get("ZEJI_LLM_TIMEOUT")
                               or get("llm", "timeout"),
                               int(DEFAULTS["llm_timeout"])),
        "llm_max_tokens": _to_int(os.environ.get("ZEJI_LLM_MAX_TOKENS")
                                  or get("llm", "max_tokens"),
                                  int(DEFAULTS["llm_max_tokens"])),
        "llm_extract": _to_bool(os.environ.get("ZEJI_LLM_EXTRACT")
                                or get("llm", "extract"), True),
        "llm_rephrase": _to_bool(os.environ.get("ZEJI_LLM_REPHRASE")
                                 or get("llm", "rephrase"), True),
        "llm_kb": _to_bool(os.environ.get("ZEJI_LLM_KB") or get("llm", "kb"), True),
        # logs
        "log_enabled": _to_bool(os.environ.get("ZEJI_LOG_ENABLED")
                                or get("logs", "enabled"), True),
        "log_file": _abspath(base_dir,
                             os.environ.get("ZEJI_LOG_FILE") or get("logs", "file"),
                             DEFAULTS["log_file"]),
        "log_max_bytes": max(1024, int(_to_float(
            os.environ.get("ZEJI_LOG_MAX_MB") or get("logs", "max_mb"),
            float(DEFAULTS["log_max_mb"])) * 1024 * 1024)),
        "log_backup_count": _to_int(os.environ.get("ZEJI_LOG_BACKUP_COUNT")
                                    or get("logs", "backup_count"),
                                    int(DEFAULTS["log_backup_count"])),
        "config_file": used_file,
    }


def jishi_path(base_dir):
    """每日吉时数据文件的绝对路径（供 pdf.py 使用）。

    优先级：ZEJI_JISHI_FILE 环境变量 > config.ini / config.example.ini 的
    [files] jishi_file > 内置默认 jishi.xlsx。
    """
    parser, _ = _read_ini(base_dir)
    value = (os.environ.get("ZEJI_JISHI_FILE")
             or parser.get("files", "jishi_file", fallback="").strip()
             or DEFAULTS["jishi_file"])
    return _abspath(base_dir, value, DEFAULTS["jishi_file"])
