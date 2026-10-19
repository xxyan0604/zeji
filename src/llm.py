"""DeepSeek 客户端（OpenAI 兼容 /chat/completions）。

只承担三件事：
  1. 从自然语言中抽取槽位（年份 / 属相 / 是否有兄弟）；
  2. 把规则引擎算好的事实改写成更自然的话术；
  3. 依据传入的知识库片段回答民俗释义问题（片段由 src/kb.py 检索得到）。

本模块不判断吉凶、不生成日期。任何异常都会抛出 LLMError，由调用方降级到规则引擎。
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

ZODIACS = ["鼠", "牛", "虎", "兔", "龙", "蛇", "马", "羊", "猴", "鸡", "狗", "猪"]
MIN_YEAR, MAX_YEAR = 1900, 2100

_EXTRACT_SYSTEM = (
    "你是择吉助手的字段抽取模块。只从用户这句话里抽取三项信息：结婚年份、女方属相、"
    "女方是否有兄弟。严格输出一个 JSON 对象，不要解释，不要 markdown 代码块。字段格式："
    '{"year": 四位整数或null, "zodiac": "鼠/牛/虎/兔/龙/蛇/马/羊/猴/鸡/狗/猪"或null, '
    '"brother": true或false或null}。'
    "规则：1) year 必须是结婚或办婚礼的年份，出生年份、年龄、当前年份都不算；"
    "2) 属相只能是十二生肖之一，用户只给年龄或出生年份时不要猜属相；"
    "3) 只有明确提到有哥哥、弟弟、兄弟时才填 true，明确说没有兄弟或独生女才填 false，"
    "其余情况填 null；4) 不确定一律填 null，禁止编造。"
)

_REPHRASE_SYSTEM = (
    "你是中文口语化改写器。把给定的事实改写成自然、简洁、像真人助手的回答。"
    "硬性要求：只能使用事实中出现的年份、月份、日期、属相、方位和房间，不得新增或修改"
    "任何日期和数字；不得添加事实中没有的吉日、规则解释或民俗说法；必须保留事实中列出的"
    "所有吉日；不用 markdown、不用列表符号、不用引号包裹；不超过 180 字；直接输出正文。"
)

_KB_SYSTEM = (
    "你是婚嫁择吉助手的知识问答员。只能依据下面给出的「知识库资料」回答用户问题。"
    "硬性要求：1) 不得引入资料之外的说法、数字或日期；2) 资料里没有的内容，直接说明"
    "「知识库里暂时没有这条，我可以先帮你测算吉日」，不要编造；3) 涉及「哪天是吉日」"
    "「我该选哪天」时，说明吉日要按女方属相和年份逐日计算，并请用户先提供信息；"
    "4) 语气平和，说明这是传统民俗参考、不构成决策建议；"
    "5) 不用 markdown，不超过 220 字，直接输出正文。"
)


class LLMError(Exception):
    """模型调用或输出解析失败（调用方应降级）。"""


def _loads_json(text):
    """容忍 ```json 代码块与前后多余文字。"""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except ValueError:
            pass
    raise LLMError("模型返回的不是合法 JSON")


def _clean_slots(obj):
    slots = {}
    if not isinstance(obj, dict):
        return slots

    year = obj.get("year")
    if isinstance(year, int) and MIN_YEAR <= year <= MAX_YEAR:
        slots["year"] = year

    zodiac = obj.get("zodiac")
    if isinstance(zodiac, str):
        zodiac = zodiac.strip()
        if zodiac in ZODIACS:
            slots["zodiac"] = zodiac

    brother = obj.get("brother")
    if isinstance(brother, bool):
        slots["brother"] = brother

    return slots


class DeepSeekClient:
    def __init__(self, api_key, base_url="https://api.deepseek.com",
                 model="deepseek-chat", timeout=20, max_tokens=700):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or "https://api.deepseek.com").rstrip("/")
        self.model = model or "deepseek-chat"
        self.timeout = max(3, int(timeout or 20))
        self.max_tokens = max(64, int(max_tokens or 700))

    @property
    def enabled(self):
        return bool(self.api_key)

    def describe(self):
        return {"model": self.model, "base_url": self.base_url, "enabled": self.enabled}

    # ---------- 底层调用 ----------

    def _endpoint(self):
        if self.base_url.endswith("/v1"):
            return self.base_url + "/chat/completions"
        return self.base_url + "/chat/completions"

    def _chat(self, messages, temperature=0.2, max_tokens=None, json_mode=False):
        if not self.enabled:
            raise LLMError("未配置 API Key")

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": int(max_tokens or self.max_tokens),
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self._endpoint(),
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )

        start = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            raise LLMError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
        except Exception as exc:                      # 超时、DNS、连接失败
            raise LLMError(f"调用失败: {type(exc).__name__}: {exc}") from exc

        latency_ms = int((time.time() - start) * 1000)
        try:
            data = json.loads(raw)
            content = data["choices"][0]["message"]["content"]
        except Exception as exc:
            raise LLMError("模型响应结构异常") from exc

        usage = data.get("usage") or {}
        return {
            "content": content or "",
            "usage": {
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            },
            "latency_ms": latency_ms,
        }

    # ---------- 业务能力 ----------

    def extract_slots(self, message):
        """返回 {"slots": {...}, "usage": {...}, "latency_ms": int}。"""
        result = self._chat(
            [
                {"role": "system", "content": _EXTRACT_SYSTEM},
                {"role": "user", "content": message},
            ],
            temperature=0,
            max_tokens=200,
            json_mode=True,
        )
        slots = _clean_slots(_loads_json(result["content"]))
        return {"slots": slots, "usage": result["usage"], "latency_ms": result["latency_ms"]}

    def rephrase(self, facts, allowed_days, allowed_months):
        """把事实改写成口语；不做事实校验（由调用方 guard）。"""
        user = (
            "事实：\n" + facts.strip() + "\n\n"
            "可提及的吉日：" + "、".join(allowed_days) + "\n"
            "可提及的月份：" + "、".join(allowed_months) + "\n"
            "请改写。"
        )
        result = self._chat(
            [
                {"role": "system", "content": _REPHRASE_SYSTEM},
                {"role": "user", "content": user},
            ],
            temperature=0.3,
            max_tokens=400,
        )
        text = (result["content"] or "").strip()
        if not text:
            raise LLMError("模型返回空文本")
        return {"text": text, "usage": result["usage"], "latency_ms": result["latency_ms"]}

    def answer(self, question, snippets):
        """基于知识库片段作答（轻量 RAG）。

        snippets: [{"title": "...", "text": "..."}]
        只负责组织语言，事实来源仍是传入的片段；由调用方决定是否采用。
        """
        if not snippets:
            raise LLMError("没有可用的知识库片段")

        blocks = []
        for index, item in enumerate(snippets[:5], 1):
            blocks.append(f"[{index}] {item.get('title', '')}\n{item.get('text', '')}")
        user = ("知识库资料：\n" + "\n\n".join(blocks) + f"\n\n用户问题：{question}")

        result = self._chat(
            [
                {"role": "system", "content": _KB_SYSTEM},
                {"role": "user", "content": user},
            ],
            temperature=0.3,
            max_tokens=500,
        )
        text = (result["content"] or "").strip()
        if not text:
            raise LLMError("模型返回空文本")
        if len(text) > 900:
            text = text[:900].rstrip() + "…"
        return {"text": text, "usage": result["usage"], "latency_ms": result["latency_ms"]}


def build_client(conf):
    """按配置创建客户端；未启用或没有 Key 时返回 None。"""
    if not conf.get("llm_enabled"):
        return None
    key = (conf.get("llm_api_key") or "").strip()
    if not key:
        return None
    return DeepSeekClient(
        api_key=key,
        base_url=conf.get("llm_base_url"),
        model=conf.get("llm_model"),
        timeout=conf.get("llm_timeout"),
        max_tokens=conf.get("llm_max_tokens"),
    )
