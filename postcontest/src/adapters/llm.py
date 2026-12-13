"""固定三条官方 HTTPS 通道。只记录最终答复和用量，密钥、推理正文均不写盘。"""

import os
from engine.messages import packed
from contextlib import closing, contextmanager
import hashlib
import http.client
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sqlite3
import ssl
import time
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parents[2]
OUT = BASE / "results" / "三模型"
DB = OUT / "调用记录.sqlite"
TZ = timezone(timedelta(hours=8))
# 账本以整数微元计。表中费率是每百万 token 价格（元）的十倍，依次为输入、输出、缓存。
# 预算按未缓存全价和 DS 峰值预留。重跑之前需注意供应商定价日期和免费额度差异。
LIMIT = 35_000_000
MODELS = {"ds": "deepseek-flash", "glm": "glm-5.3-flash", "qwen": "qwen3.8-flash"}
RATES = {"ds": (20, 80, 0.4), "glm": (8, 28, 2.3), "qwen": (8, 27, 1)}
EFFORT = "max"


def now():
    return datetime.now(TZ)


def fingerprint(ob):
    return hashlib.sha256(packed(ob).encode()).hexdigest()


def endpoint(provider):
    key_name = {"ds": "DEEPSEEK_API_KEY", "glm": "GLM_API_KEY", "qwen": "DASHSCOPE_API_KEY"}[provider]
    key = os.environ.get(key_name, "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9._~-]{20,256}", key):
        raise ValueError("请配置 " + key_name)
    if provider == "ds":
        return "api.deepseek.com", "/chat/completions", key
    if provider == "glm":
        return "open.bigmodel.cn", "/api/paas/v4/chat/completions", key
    url = urlsplit(os.environ.get("DASHSCOPE_BASE_URL", "").strip())
    if not (
        url.scheme == "https"
        and url.netloc == url.hostname
        and not url.query
        and not url.fragment
        and url.path.rstrip("/") == "/compatible-mode/v1"
        and re.fullmatch(r"ws-[a-z0-9-]+\.cn-beijing\.maas\.aliyuncs\.com", url.hostname or "")
    ):
        raise ValueError("需设置百炼北京工作空间的 DASHSCOPE_BASE_URL")
    return url.hostname, "/compatible-mode/v1/chat/completions", key


@contextmanager
def connection():
    with closing(sqlite3.connect(DB, timeout=30)) as db, db:
        yield db


def init():
    OUT.mkdir(exist_ok=True, parents=True)
    with connection() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS calls(
            seq INTEGER PRIMARY KEY, model TEXT, fingerprint TEXT, phase TEXT, sample TEXT,
            started TEXT, status TEXT, reserved INTEGER, charged INTEGER, usage TEXT,
            seconds REAL, response TEXT, returned_model TEXT, trace_id TEXT, error TEXT)""")
        con.execute("CREATE INDEX IF NOT EXISTS cache ON calls(fingerprint,status)")


def payload(provider, messages, cap=8192):
    if not 0 < cap <= 32768 or len(packed(messages).encode()) > 30000:
        raise ValueError("超出单次请求范围")
    body = dict(
        model=MODELS[provider], messages=messages, reasoning_effort=EFFORT, max_tokens=cap, stream=False
    )
    if provider == "qwen":
        body["enable_thinking"] = True
    else:
        body["thinking"] = {"type": "enabled"}
    return body


def cost(provider, tokens, stamp, *, bound=False):
    i, o, h = RATES[provider]
    p, c = tokens["prompt_tokens"], tokens["completion_tokens"]
    hit = 0 if bound else min(p, max(0, tokens.get("cache_hit", 0)))
    # 工作日、优惠、套餐与免费额度不用于预算担保。实测 DS 在周日按空闲价估计。
    factor = (
        0.5
        if not bound
        and provider == "ds"
        and (stamp.weekday() >= 5 or stamp.hour not in (9, 10, 11, 14, 15, 16, 17))
        else 1
    )
    return int(((p - hit) * i + c * o + hit * h) * factor / 10 + 0.999999)


def reserve(provider, body, phase, sample, stamp, ceiling):
    fp = fingerprint(body)
    upper = cost(
        provider,
        dict(
            prompt_tokens=len(packed(body).encode()) + 512, completion_tokens=body["max_tokens"] + 128
        ),
        stamp,
        bound=True,
    )
    with connection() as con:
        con.execute("BEGIN IMMEDIATE")
        prev = con.execute(
            "SELECT seq,status FROM calls WHERE fingerprint=? ORDER BY seq DESC LIMIT 1", (fp,)
        ).fetchone()
        if prev and prev[1] in ("ok", "pending", "truncated", "empty"):
            return None, prev[1], prev[0]
        spent = con.execute(
            "SELECT coalesce(sum(charged),0) FROM calls WHERE model=?", (provider,)
        ).fetchone()[0]
        if spent + upper > min(LIMIT, ceiling):
            return None, "budget", None
        seq = con.execute(
            """INSERT INTO calls(model,fingerprint,phase,sample,started,status,reserved,charged)
                           VALUES(?,?,?,?,?,'pending',?,?)""",
            (provider, fp, phase, sample, stamp.isoformat(), upper, upper),
        ).lastrowid
        return seq, "pending", upper


def short_code(value):
    val = str(value)
    return val if re.fullmatch("[A-Za-z0-9.:_-]{1,55}", val) and "sk-" not in val else "unlisted"


def request(provider, messages, phase, sample, cap=8192, ceiling=LIMIT):
    body = payload(provider, messages, cap)
    stamp = now()
    host, path, key = endpoint(provider)
    seq, status, upper = reserve(provider, body, phase, sample, stamp, ceiling)
    if not seq:
        return status
    start = time.monotonic()
    usage, answer, error, version, trace = {}, "", "", "", ""
    charged = upper
    conn = http.client.HTTPSConnection(host, timeout=720, context=ssl.create_default_context())
    try:
        conn.request(
            "POST",
            path,
            body=packed(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + key,
                "Accept": "application/json",
                "User-Agent": "report-benchmark/1",
            },
        )
        res = conn.getresponse()
        raw = res.read(4_000_000)
        if res.status != 200:
            status = "http_" + str(res.status)
            try:
                data = json.loads(raw)
                msg = data.get("error", data)
                error = short_code(msg.get("code", msg.get("type", "unknown")))
                # 仅输出已知的错误类别，不保留响应中的账号、密钥或资源标识。
                for needle in (
                    "reasoning_effort",
                    "max_tokens",
                    "enable_thinking",
                    "thinking",
                    "quota",
                    "AccessDenied",
                    "ModelNotFound",
                    "insufficient",
                    "balance",
                    "rate_limit",
                    "并发",
                    "余额",
                ):
                    if needle.lower() in str(msg).lower():
                        error += ":" + needle
            except Exception:
                error = "non_json"
            if res.status in (400, 401, 402, 403, 404, 422, 429):
                charged = 0
        else:
            data = json.loads(raw)
            item = data["choices"][0]
            final = item["message"].get("content") or ""
            if not isinstance(final, str) or key in final or re.search(r"sk-[A-Za-z0-9_-]{20,}", final):
                raise ValueError("答复不符合要求")
            answer = final.strip()
            version = short_code(data.get("model", "unknown"))
            trace = fingerprint(str(data.get("id", "")))[:16]
            status = (
                "truncated" if item.get("finish_reason") == "length" else ("ok" if answer else "empty")
            )
            u = data.get("usage") or {}
            if "prompt_tokens" in u and "completion_tokens" in u:
                usage = dict(
                    prompt_tokens=int(u["prompt_tokens"]),
                    completion_tokens=int(u["completion_tokens"]),
                    cache_hit=int(
                        u.get("prompt_cache_hit_tokens")
                        or (u.get("prompt_tokens_details") or {}).get("cached_tokens")
                        or 0
                    ),
                    reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                )
                if usage["prompt_tokens"] > 0 and usage["completion_tokens"] > 0:
                    usage["estimate_micro"] = cost(provider, usage, stamp)
                    charged = cost(provider, usage, stamp, bound=True)
    except Exception as exc:
        status = "network" if isinstance(exc, OSError) else "bad_response"
        error = type(exc).__name__ + "-" + str(getattr(exc, "errno", ""))
        if isinstance(exc, (ConnectionRefusedError, ssl.SSLCertVerificationError, PermissionError)):
            charged = 0
    finally:
        conn.close()
    elapsed = round(time.monotonic() - start, 3)
    with connection() as con:
        con.execute(
            """UPDATE calls SET status=?,charged=?,usage=?,seconds=?,response=?,returned_model=?,
                       trace_id=?,error=? WHERE seq=?""",
            (status, charged, packed(usage), elapsed, answer, version, trace, error, seq),
        )
    if phase == "probe" or status not in ("ok",):
        print(provider, phase, sample, status, error, version, elapsed, usage, flush=True)
    return status


def records():
    with connection() as con:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute("SELECT * FROM calls ORDER BY seq")]


def lookup(cache, send=False):
    def get(model, phase, key, messages, cap):
        fp = fingerprint(payload(model, messages, cap))
        if fp not in cache and send:
            state = request(model, messages, phase, key, cap)
            if state == "budget":
                return dict(status="budget", seq=None)
            cache.update({r["fingerprint"]: r for r in records() if r["fingerprint"] == fp})
        return cache.get(fp)

    return get
