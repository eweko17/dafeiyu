from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from filelock import FileLock

from brain import router
from threads_api import ThreadsError, make_client

from . import persona, state, textutil
from .paths import ROOT

log = logging.getLogger("dafeiyu.news")

NEWS_CONFIG_PATH = ROOT / "config" / "news.json"
GOOGLE_NEWS = (
    "https://news.google.com/rss/search?q={query}"
    "&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
)
UA = "Mozilla/5.0 (compatible; dafeiyu-news/1.0)"


# --------------------------------------------------------------------------- 設定


def load_news_config() -> dict[str, Any]:
    if not NEWS_CONFIG_PATH.exists():
        log.error("找不到 %s", NEWS_CONFIG_PATH)
        return {}
    try:
        data = json.loads(NEWS_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.error("讀取 %s 失敗：%s", NEWS_CONFIG_PATH, exc)
        return {}
    return data if isinstance(data, dict) else {}


def now_local(config: dict[str, Any]) -> datetime:
    try:
        return datetime.now(ZoneInfo(str(config.get("timezone", "Asia/Taipei"))))
    except ZoneInfoNotFoundError:
        return datetime.now()


def state_path(config: dict[str, Any]) -> Path:
    raw = str(config.get("state_file") or "state/news_posted.json")
    path = Path(raw)
    return path if path.is_absolute() else ROOT / path


# --------------------------------------------------------------------------- 狀態檔


def read_state(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("version", 1)
    data.setdefault("news", [])
    data.setdefault("comfort", [])
    return data


def _write_state(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(tmp, path)


def _prune_state(data: dict[str, Any]) -> None:
    now = time.time()
    data["news"] = [
        item
        for item in data.get("news", [])
        if float(item.get("ts", 0) or 0) >= now - 30 * 86400
    ]
    data["comfort"] = [
        item
        for item in data.get("comfort", [])
        if float(item.get("ts", 0) or 0) >= now - 30 * 86400
    ]


@contextmanager
def state_tx(path: Path) -> Iterator[dict[str, Any]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=45):
        data = read_state(path)
        yield data
        _prune_state(data)
        _write_state(path, data)


# --------------------------------------------------------------------------- RSS


def strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(text or ""))).strip()


def parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(str(raw))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _clean_title(title: str, source: str) -> str:
    text = (title or "").strip()
    if not source:
        return text
    for separator in (" - ", " | ", "－"):
        suffix = f"{separator}{source}"
        if text.endswith(suffix):
            return text[: -len(suffix)].strip()
    return text


def _norm_title(title: str) -> str:
    text = re.sub(r"\s+", "", title or "")
    return re.sub(r"[「」『』（）()【】\[\]！!？?，,。.、：:；;…·|｜\-—–_/]", "", text)


def title_hash(title: str) -> str:
    return hashlib.sha1(_norm_title(title).encode("utf-8")).hexdigest()[:16]


def fetch_feed(
    url: str,
    *,
    source_name: str = "",
    category: str = "",
    strict: bool = False,
    timeout: int = 20,
) -> list[dict[str, Any]]:
    response = requests.get(url, timeout=timeout, headers={"User-Agent": UA})
    response.raise_for_status()
    root = ET.fromstring(response.content)

    items: list[dict[str, Any]] = []
    for node in root.iter("item"):
        raw_title = strip_html(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        desc = strip_html(node.findtext("description") or "")
        published = parse_date(node.findtext("pubDate"))
        source_node = node.find("source")
        source = strip_html(source_node.text if source_node is not None else "")
        source = source or source_name
        title = _clean_title(raw_title, source)
        if not title or not link:
            continue
        items.append(
            {
                "title": title,
                "raw_title": raw_title,
                "url": link,
                "source": source,
                "category": category,
                "desc": desc,
                "published": published.isoformat() if published else "",
                "published_dt": published,
                "ts": published.timestamp() if published else 0.0,
                "hash": title_hash(title),
                "strict": strict,
            }
        )
    return items


def within_window(item: dict[str, Any], now: datetime, hours: int) -> bool:
    published = item.get("published_dt")
    if not isinstance(published, datetime):
        return False
    age = (now - published).total_seconds()
    # 允許一點時區／排程誤差，但未來太多的先跳過。
    return -3600 <= age <= hours * 3600


def _matches_allowlist(item: dict[str, Any], allowlist: list[str]) -> bool:
    text = f"{item.get('title', '')} {item.get('desc', '')}".lower()
    for word in allowlist:
        needle = str(word).strip().lower()
        if not needle:
            continue
        if re.fullmatch(r"[a-z0-9+#.]+", needle):
            # 英文短詞（AI、App、3C）要整字比對，不然 "Taiwan" 會命中 "ai"。
            if re.search(
                rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", text
            ):
                return True
        elif needle in text:
            return True
    return False


def _interleave(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """每個分類輪流取一則，避免同一個分類把候選名單塞滿。"""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        buckets.setdefault(str(item.get("category") or "其他"), []).append(item)

    result: list[dict[str, Any]] = []
    while len(result) < limit and any(buckets.values()):
        for key in list(buckets):
            if not buckets[key]:
                continue
            result.append(buckets[key].pop(0))
            if len(result) >= limit:
                break
    return result


def collect_candidates(config: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    window = int(config.get("window_hours", 24) or 24)
    dedupe_days = int(config.get("dedupe_days", 7) or 7)
    limit = int(config.get("max_candidates", 15) or 15)
    allowlist = [str(x) for x in (config.get("allowlist") or [])]
    blocklist = [str(x) for x in (config.get("blocklist") or [])]
    source_blocklist = [
        str(x).strip().lower()
        for x in (config.get("source_blocklist") or [])
        if str(x).strip()
    ]

    data = read_state(state_path(config))
    cutoff = now.timestamp() - dedupe_days * 86400
    posted = {
        str(item.get("hash"))
        for item in data.get("news", [])
        if float(item.get("ts", 0) or 0) >= cutoff
    }

    items: list[dict[str, Any]] = []
    sources = config.get("sources") or {}

    for group in sources.get("google_news") or []:
        query = str(group.get("query") or "").strip()
        if not query:
            continue
        url = GOOGLE_NEWS.format(query=quote(query))
        try:
            items.extend(
                fetch_feed(
                    url,
                    category=str(group.get("category") or ""),
                    strict=False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("讀取 Google News（%s）失敗：%s", query, exc)

    for feed in sources.get("fallback") or []:
        url = str(feed.get("url") or "").strip()
        if not url:
            continue
        try:
            items.extend(
                fetch_feed(
                    url,
                    source_name=str(feed.get("name") or ""),
                    category=str(feed.get("category") or ""),
                    strict=bool(feed.get("strict", True)),
                )
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("讀取備援 feed（%s）失敗：%s", url, exc)

    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for item in items:
        if not within_window(item, now, window):
            continue
        source_name = str(item.get("source") or "").lower()
        if any(word in source_name for word in source_blocklist):
            continue
        text = f"{item.get('title', '')} {item.get('desc', '')}"
        if textutil.contains_blocked(text, blocklist):
            continue
        if item.get("strict") and not _matches_allowlist(item, allowlist):
            continue
        key = str(item.get("hash") or "")
        if not key or key in posted or key in seen:
            continue
        seen.add(key)
        candidates.append(item)

    candidates.sort(key=lambda item: float(item.get("ts", 0) or 0), reverse=True)
    return _interleave(candidates, limit)


# --------------------------------------------------------------------------- 選題與文案


def _selection_prompt(
    candidates: list[dict[str, Any]], now: datetime, retry: bool = False
) -> str:
    lines = []
    for index, item in enumerate(candidates, start=1):
        lines.append(
            f"{index}. [{item.get('category')}] {item.get('title')}"
            f"（{item.get('source')}）"
        )
    note = "上一次沒有回傳有效編號，這次只回傳一個數字。\n" if retry else ""
    return f"""現在時間：{now:%Y-%m-%d %H:%M}
你要幫大肥魚挑一則最適合發 Threads 討論文的新聞。

大肥魚是一隻懶散、貪吃、傲嬌的藍鯨女僕；適合美食／生活、科技／3C、運動、寵物／動物、遊戲／動漫。
不要挑政治、災難、死亡、車禍、犯罪、戰爭、詐騙、投資、醫療偏方。

候選新聞：
{chr(10).join(lines)}

{note}只回傳上面其中一個編號（例如：3），不要回傳標題、來源或任何解釋。"""


def pick_candidate(
    config: dict[str, Any],
    secrets: dict[str, Any],
    candidates: list[dict[str, Any]],
    now: datetime,
) -> tuple[int | None, str, str]:
    system = "你只負責選新聞。只輸出一個數字，不要解釋、不要加其他文字。"
    last_problem = ""
    for attempt in range(2):
        prompt = _selection_prompt(candidates, now, retry=attempt > 0)
        try:
            raw, provider = router.generate(
                system, prompt, config, secrets, prefer="groq"
            )
        except Exception as exc:  # noqa: BLE001
            return None, "", f"選題失敗：{exc}"

        match = re.search(r"\d+", raw or "")
        if not match:
            last_problem = "模型沒有回傳編號"
            log.warning("第 %s 次選題失敗：%s", attempt + 1, last_problem)
            continue

        index = int(match.group()) - 1
        if 0 <= index < len(candidates):
            return index, provider, ""
        last_problem = f"編號超出範圍：{index + 1}"
        log.warning("第 %s 次選題失敗：%s", attempt + 1, last_problem)

    return None, "", last_problem


def _generation_prompt(candidate: dict[str, Any], now: datetime) -> str:
    return f"""現在時間：{now:%Y-%m-%d %H:%M}
你要用大肥魚的口氣，發一則 Threads 時事討論文。

新聞標題：{candidate.get('title')}
新聞來源：{candidate.get('source')}
新聞摘要：{str(candidate.get('desc') or '')[:500]}

規則：
- 第一句先寫大肥魚自己的反應（驚訝、吐槽、想吃、想玩都可以），第二句才講新聞本身。
- 用自己的話講，不要照抄標題，不要像新聞稿。
- 100～380 字，繁體中文、台灣用語。
- 主文不要放任何連結或網址。
- 最多一個 hashtag，也可以不要。
- 不要寫「身為 AI」「根據資料」「根據報導」「記者」「報導指出」。
- 不要提到政治、選舉、兩岸、災難、死亡、車禍、犯罪、戰爭、詐騙、投資。
- 數字只能用新聞裡真的出現的數字；不確定就不要寫數字。
- 不要像客服、心靈雞湯或新聞稿。
- 只輸出貼文本身，不要解釋、不要加引號。"""


NEWSY_PHRASES = (
    "根據報導",
    "根據統計",
    "報導指出",
    "記者",
    "新聞稿",
    "呼籲",
    "提醒民眾",
    "相關單位",
    "專家建議",
    "引發熱議",
    "掀起討論",
    "網友紛紛",
)

URL_RE = re.compile(r"https?://|www\.|t\.co|bit\.ly", re.IGNORECASE)
HASHTAG_RE = re.compile(r"#[^\s#]+")


def _norm_digits(text: str) -> str:
    table = str.maketrans("０１２３４５６７８９", "0123456789")
    text = (text or "").translate(table)
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def _count_sentences(text: str) -> int:
    return len([part for part in re.split(r"[。！？!?]+", text or "") if part.strip()])


def _copies_title(text: str, title: str) -> bool:
    title_norm = _norm_title(title)
    text_norm = _norm_title(text)
    return len(title_norm) >= 12 and title_norm in text_norm


def validate_news_text(
    text: str, candidate: dict[str, Any], config: dict[str, Any]
) -> str | None:
    minimum = int(config.get("min_chars", 100) or 100)
    maximum = int(config.get("max_chars", 380) or 380)
    blocklist = [str(x) for x in (config.get("blocklist") or [])]

    if not text:
        return "內容是空的"
    if textutil.is_too_short(text, minimum):
        return f"內容太短（少於 {minimum} 字）"
    if len(text) > maximum:
        return f"內容太長（超過 {maximum} 字）"
    if URL_RE.search(text):
        return "主文有連結"
    if len(HASHTAG_RE.findall(text)) > 1:
        return "hashtag 太多"
    hit = textutil.contains_blocked(text, blocklist)
    if hit:
        return f"命中禁用詞「{hit}」"
    if textutil.looks_like_refusal(text):
        return "模型在道歉或拒絕，不像大肥魚"
    if _count_sentences(text) < 2:
        return "至少要兩句（第一句反應、第二句新聞）"
    if _copies_title(text, str(candidate.get("title") or "")):
        return "照抄新聞標題"
    for phrase in NEWSY_PHRASES:
        if phrase in text:
            return f"太像新聞稿（出現「{phrase}」）"

    source_text = _norm_digits(
        f"{candidate.get('title', '')} {candidate.get('desc', '')}"
    )
    for number in re.findall(r"\d+(?:\.\d+)?", _norm_digits(text)):
        if number not in source_text:
            return f"數字「{number}」不在原始新聞裡"
    return None


def _generate_for_candidate(
    config: dict[str, Any],
    news_cfg: dict[str, Any],
    secrets: dict[str, Any],
    candidate: dict[str, Any],
    now: datetime,
) -> tuple[str, str, str]:
    attempts = max(1, int(news_cfg.get("max_attempts", 2) or 2))
    maximum = int(news_cfg.get("max_chars", 380) or 380)
    problem = ""

    for attempt in range(1, attempts + 1):
        prompt = _generation_prompt(candidate, now)
        if problem:
            prompt += persona.retry_note(problem)
        try:
            raw, provider = router.generate(
                persona.system_prompt(), prompt, config, secrets, prefer="groq"
            )
        except Exception as exc:  # noqa: BLE001
            return "", "", f"生成失敗：{exc}"

        text = textutil.clean(textutil.to_traditional(raw))
        text = textutil.limit_hashtags(text, 1)
        problem = validate_news_text(text, candidate, news_cfg) or ""
        if not problem:
            return text, provider, ""

        log.warning("第 %s 次文案不合格：%s", attempt, problem)
        if problem.startswith("內容太長"):
            trimmed = textutil.fit(text, maximum)
            if not validate_news_text(trimmed, candidate, news_cfg):
                return trimmed, provider, ""

    return "", "", problem


# --------------------------------------------------------------------------- 發文


def _record_post(
    config: dict[str, Any],
    text: str,
    post_id: str,
    provider: str,
    candidate: dict[str, Any],
    reply_id: str | None,
    now: datetime,
) -> None:
    with state.transaction() as fresh:
        fresh["posts"].append(
            {
                "id": post_id,
                "text": text,
                "topic": f"時事：{candidate.get('category')}",
                "mood": "看新聞",
                "provider": provider,
                "ts": time.time(),
                "iso": now.isoformat(),
                "kind": "news",
                "source": candidate.get("source"),
                "url": candidate.get("url"),
                "reply_id": reply_id,
            }
        )
        fresh["daily"]["posts"] = int(fresh["daily"].get("posts", 0)) + 1
        fresh["last_post_at"] = time.time()


def _mark_posted(
    config: dict[str, Any],
    candidate: dict[str, Any],
    post_id: str,
    reply_id: str | None,
) -> None:
    path = state_path(config)
    with state_tx(path) as data:
        data["news"].append(
            {
                "hash": candidate.get("hash"),
                "title": candidate.get("title"),
                "url": candidate.get("url"),
                "source": candidate.get("source"),
                "category": candidate.get("category"),
                "post_id": post_id,
                "reply_id": reply_id,
                "ts": time.time(),
            }
        )


def create_news_post(
    config: dict[str, Any],
    secrets: dict[str, Any],
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    news_cfg = load_news_config()
    if not news_cfg:
        return {"skipped": True, "reason": "news_config_missing"}
    if not dry_run and not news_cfg.get("enabled", False):
        return {"skipped": True, "reason": "disabled"}

    now = now or now_local(config)
    data = state.load()
    max_per_day = int(config.get("posting", {}).get("max_per_day", 5) or 5)
    if int(data["daily"].get("posts", 0)) >= max_per_day:
        return {"skipped": True, "reason": "daily_limit"}

    candidates = collect_candidates(news_cfg, now)
    if not candidates:
        return {"skipped": True, "reason": "no_news"}

    log.info("找到 %s 則候選新聞", len(candidates))
    chosen: dict[str, Any] | None = None
    text = ""
    provider = ""
    problem = ""
    tried: set[int] = set()

    for _ in range(max(1, int(news_cfg.get("max_pick_attempts", 2) or 2))):
        index, pick_provider, pick_problem = pick_candidate(
            config, secrets, candidates, now
        )
        if index is None:
            problem = pick_problem
            continue
        if index in tried:
            index = next(
                (i for i in range(len(candidates)) if i not in tried), None
            )
            if index is None:
                break
        tried.add(index)
        candidate = candidates[index]
        log.info(
            "選中第 %s 則：%s（%s）",
            index + 1,
            candidate.get("title"),
            candidate.get("source"),
        )
        text, provider, problem = _generate_for_candidate(
            config, news_cfg, secrets, candidate, now
        )
        if text:
            chosen = candidate
            provider = provider or pick_provider
            break
        log.warning("這則跳過：%s", problem)
        chosen = None

    if not chosen or not text:
        reason = f"生成失敗：{problem}" if problem else "no_news"
        return {"skipped": True, "reason": reason}

    if dry_run:
        return {
            "dry_run": True,
            "text": text,
            "provider": provider,
            "candidate": chosen,
            "candidate_count": len(candidates),
        }

    try:
        client = make_client(config, secrets)
        post_id = client.post_text(text)
    except ThreadsError as exc:
        log.error("時事發文失敗：%s", exc)
        return {"skipped": True, "reason": f"threads_error: {exc}"}

    reply_text = f"來源：{chosen.get('source')}\n{chosen.get('url')}"
    reply_id: str | None = None
    try:
        reply_id = client.post_text(reply_text, reply_to_id=post_id)
    except ThreadsError as exc:
        log.warning("來源回覆失敗（主文已發）：%s", exc)

    try:
        _record_post(config, text, post_id, provider, chosen, reply_id, now)
    except Exception as exc:  # noqa: BLE001
        log.error("寫入 memory.json 失敗：%s", exc)

    try:
        _mark_posted(news_cfg, chosen, post_id, reply_id)
    except Exception as exc:  # noqa: BLE001
        log.error("寫入 news_posted.json 失敗：%s", exc)

    log.info("已發時事：%s（%s）", post_id, chosen.get("title"))
    return {
        "id": post_id,
        "text": text,
        "provider": provider,
        "candidate": chosen,
        "reply_id": reply_id,
    }
