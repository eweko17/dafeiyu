from __future__ import annotations

import json
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from filelock import FileLock

from brain import router
from threads_api import ThreadsError, make_client

from . import persona, state, textutil
from .paths import ROOT

log = logging.getLogger("dafeiyu.affiliate")

AFFILIATE_CONFIG_PATH = ROOT / "config" / "affiliate.json"
URL_RE = re.compile(r"https?://|www\.|t\.co|bit\.ly", re.IGNORECASE)
HASHTAG_RE = re.compile(r"#[^\s#]+")


def load_affiliate_config() -> dict[str, Any]:
    if not AFFILIATE_CONFIG_PATH.exists():
        log.error("找不到 %s", AFFILIATE_CONFIG_PATH)
        return {}
    try:
        data = json.loads(AFFILIATE_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.error("讀取 %s 失敗：%s", AFFILIATE_CONFIG_PATH, exc)
        return {}
    return data if isinstance(data, dict) else {}


def _now(config: dict[str, Any]) -> datetime:
    try:
        return datetime.now(ZoneInfo(str(config.get("timezone", "Asia/Taipei"))))
    except ZoneInfoNotFoundError:
        return datetime.now()


def _state_path(config: dict[str, Any]) -> Path:
    raw = str(config.get("state_file") or "state/affiliate_posted.json")
    path = Path(raw)
    return path if path.is_absolute() else ROOT / path


def _read_state(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("version", 1)
    data.setdefault("posts", [])
    return data


def _write_state(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(tmp, path)


@contextmanager
def _state_tx(path: Path) -> Iterator[dict[str, Any]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=45):
        data = _read_state(path)
        yield data
        cutoff = time.time() - 30 * 86400
        data["posts"] = [
            item
            for item in data.get("posts", [])
            if float(item.get("ts", 0) or 0) >= cutoff
        ]
        _write_state(path, data)


def _valid_products(config: dict[str, Any]) -> list[dict[str, Any]]:
    products: list[dict[str, Any]] = []
    for item in config.get("products") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        url = str(item.get("url") or "").strip()
        if name and url.startswith(("http://", "https://")):
            products.append({**item, "name": name, "url": url})
    return products


def _choose_product(
    products: list[dict[str, Any]], records: list[dict[str, Any]]
) -> dict[str, Any]:
    """輪流用不同商品；找不到上次用的就從第一個開始。"""
    last_url = ""
    for record in sorted(records, key=lambda item: item.get("ts", 0)):
        last_url = str(record.get("url") or "")
    urls = [str(product["url"]) for product in products]
    if last_url in urls:
        return products[(urls.index(last_url) + 1) % len(products)]
    return products[0]


def _generation_prompt(product: dict[str, Any], now: datetime) -> str:
    experience = str(product.get("experience") or "").strip()
    audience = str(product.get("audience") or "一般上班族").strip()
    if not experience:
        experience = "（用一般消費者的角度，講一個具體的小經驗，不要編造誇大效果）"
    return f"""現在時間：{now:%Y-%m-%d %H:%M}
你要用大肥魚的口氣，發一則 Threads 討論文，不是廣告。

商品：{product.get('name')}
你自己的使用經驗：{experience}
想跟誰分享：{audience}

規則：
- 討論式，不是廣告式：先問一個問題，或先講自己的使用經驗，再帶到商品。
- 100～380 字，繁體中文、台灣用語。
- 主文不要放任何連結或網址。
- 主文最後放 #蝦皮分潤。
- 不要用「保證」「最便宜」「必買」「醫生推薦」。
- 不要像業配、客服或新聞稿。
- 不要提政治、醫療、投資。
- 只輸出貼文本身，不要解釋、不要加引號。"""


def _validate(text: str, config: dict[str, Any]) -> str | None:
    minimum = int(config.get("min_chars", 100) or 100)
    maximum = int(config.get("max_chars", 380) or 380)
    banned = [str(x) for x in (config.get("banned_words") or [])]
    hashtag = str(config.get("hashtag") or "#蝦皮分潤")

    if not text:
        return "內容是空的"
    if textutil.is_too_short(text, minimum):
        return f"內容太短（少於 {minimum} 字）"
    if len(text) > maximum:
        return f"內容太長（超過 {maximum} 字）"
    if URL_RE.search(text):
        return "主文有連結"
    hit = textutil.contains_blocked(text, banned)
    if hit:
        return f"命中禁用詞「{hit}」"
    if hashtag not in text:
        return f"缺少 {hashtag}"
    if textutil.looks_like_refusal(text):
        return "模型在道歉或拒絕，不像大肥魚"
    if len([part for part in re.split(r"[。！？!?]+", text) if part.strip()]) < 2:
        return "至少要兩句（先問問題或講經驗，再帶到商品）"
    return None


def _generate(
    config: dict[str, Any],
    affiliate_cfg: dict[str, Any],
    secrets: dict[str, Any],
    product: dict[str, Any],
    now: datetime,
) -> tuple[str, str, str]:
    attempts = max(1, int(affiliate_cfg.get("max_attempts", 2) or 2))
    maximum = int(affiliate_cfg.get("max_chars", 380) or 380)
    hashtag = str(affiliate_cfg.get("hashtag") or "#蝦皮分潤")
    problem = ""

    for attempt in range(1, attempts + 1):
        prompt = _generation_prompt(product, now)
        if problem:
            prompt += persona.retry_note(problem)
        try:
            raw, provider = router.generate(
                persona.system_prompt(), prompt, config, secrets, prefer="groq"
            )
        except Exception as exc:  # noqa: BLE001
            return "", "", f"生成失敗：{exc}"

        text = textutil.clean(textutil.to_traditional(raw))
        text = HASHTAG_RE.sub("", text).strip()
        room = max(60, maximum - len(hashtag) - 2)
        text = textutil.fit(text, room).rstrip()
        text = f"{text}\n\n{hashtag}"
        problem = _validate(text, affiliate_cfg) or ""
        if not problem:
            return text, provider, ""

        log.warning("第 %s 次分潤文案不合格：%s", attempt, problem)

    return "", "", problem


def _record_post(
    config: dict[str, Any],
    text: str,
    post_id: str,
    provider: str,
    product: dict[str, Any],
    reply_id: str | None,
    now: datetime,
) -> None:
    with state.transaction() as fresh:
        fresh["posts"].append(
            {
                "id": post_id,
                "text": text,
                "topic": "蝦皮分潤",
                "mood": "分享好東西",
                "provider": provider,
                "ts": time.time(),
                "iso": now.isoformat(),
                "kind": "affiliate",
                "product": product.get("name"),
                "url": product.get("url"),
                "reply_id": reply_id,
            }
        )
        fresh["daily"]["posts"] = int(fresh["daily"].get("posts", 0)) + 1
        fresh["last_post_at"] = time.time()


def _mark_posted(
    config: dict[str, Any],
    product: dict[str, Any],
    post_id: str,
    reply_id: str | None,
) -> None:
    with _state_tx(_state_path(config)) as data:
        data["posts"].append(
            {
                "product": product.get("name"),
                "url": product.get("url"),
                "post_id": post_id,
                "reply_id": reply_id,
                "ts": time.time(),
            }
        )


def create_affiliate_post(
    config: dict[str, Any],
    secrets: dict[str, Any],
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    affiliate_cfg = load_affiliate_config()
    if not affiliate_cfg:
        return {"skipped": True, "reason": "affiliate_config_missing"}
    if not dry_run and not affiliate_cfg.get("enabled", False):
        return {"skipped": True, "reason": "disabled"}

    products = _valid_products(affiliate_cfg)
    if not products:
        return {"skipped": True, "reason": "no_products"}

    now = now or _now(config)
    data = state.load()
    max_per_day = int(config.get("posting", {}).get("max_per_day", 5) or 5)
    if int(data["daily"].get("posts", 0)) >= max_per_day:
        return {"skipped": True, "reason": "daily_limit"}

    records = _read_state(_state_path(affiliate_cfg)).get("posts", [])
    cooldown_days = int(affiliate_cfg.get("cooldown_days", 7) or 7)
    cutoff = now.timestamp() - cooldown_days * 86400
    if any(float(item.get("ts", 0) or 0) >= cutoff for item in records):
        return {"skipped": True, "reason": "cooldown"}

    product = _choose_product(products, records)
    text, provider, problem = _generate(
        config, affiliate_cfg, secrets, product, now
    )
    if not text:
        reason = f"生成失敗：{problem}" if problem else "生成失敗"
        return {"skipped": True, "reason": reason}

    reply_text = f"這裡看：{product['url']}\n{affiliate_cfg.get('hashtag') or '#蝦皮分潤'}"

    if dry_run:
        return {
            "dry_run": True,
            "text": text,
            "reply": reply_text,
            "provider": provider,
            "product": product,
        }

    try:
        client = make_client(config, secrets)
        post_id = client.post_text(text)
    except ThreadsError as exc:
        log.error("分潤發文失敗：%s", exc)
        return {"skipped": True, "reason": f"threads_error: {exc}"}

    reply_id: str | None = None
    try:
        reply_id = client.post_text(reply_text, reply_to_id=post_id)
    except ThreadsError as exc:
        log.warning("分潤連結回覆失敗（主文已發）：%s", exc)

    try:
        _record_post(config, text, post_id, provider, product, reply_id, now)
    except Exception as exc:  # noqa: BLE001
        log.error("寫入 memory.json 失敗：%s", exc)

    try:
        _mark_posted(affiliate_cfg, product, post_id, reply_id)
    except Exception as exc:  # noqa: BLE001
        log.error("寫入 affiliate_posted.json 失敗：%s", exc)

    log.info("已發分潤：%s（%s）", post_id, product.get("name"))
    return {
        "id": post_id,
        "text": text,
        "reply": reply_text,
        "provider": provider,
        "product": product,
        "reply_id": reply_id,
    }
