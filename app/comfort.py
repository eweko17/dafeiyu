from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote

from threads_api import ThreadsError, make_client

from . import state
from .news import (
    GOOGLE_NEWS,
    fetch_feed,
    load_news_config,
    now_local,
    read_state,
    state_path,
    state_tx,
    within_window,
)

log = logging.getLogger("dafeiyu.comfort")

# 只做這三種寫死條件；其他大型災難一律跳過（不確定就不發）。
EVENT_LABELS = {
    "earthquake": "地震",
    "tsunami": "海嘯",
    "typhoon": "颱風",
}
EVENT_PRIORITY = {"earthquake": 0, "tsunami": 1, "typhoon": 2}

# 固定模板：事件一句＋安慰一句。不得有數字、人名、死傷細節、原因猜測。
TEMPLATES = {
    "earthquake": (
        "最近地震有點大，希望大家都有好好站穩。這種時候先照顧好自己，慢慢來就好。",
        "剛剛那種晃法，應該很多人都被嚇到。先確認自己和身邊的人都平安，其他的等一下再說。",
    ),
    "typhoon": (
        "颱風天風雨很明顯，大家盡量待在家裡。這種天氣不用勉強出門，平安最重要。",
        "外面風雨越來越大，記得把窗戶關好。先讓自己安全，其他事情都可以慢慢來。",
    ),
    "tsunami": (
        "海邊有海嘯警報，先離岸邊遠一點。這種時候不用逞強，平安回家就好。",
        "海嘯警報發佈了，住在海邊的人先往高處移動。希望大家都能平安。",
    ),
}

EXCLUDE_WORDS = (
    "演習",
    "測試",
    "誤報",
    "解除",
    "預測",
    "預估",
    "機率",
    "可能發生",
)


def _norm_digits(text: str) -> str:
    table = str.maketrans("０１２３４５６７８９", "0123456789")
    return (text or "").translate(table)


def _classify(text: str) -> str | None:
    if "地震" in text:
        match = re.search(r"規模\s*([0-9]+(?:\.[0-9]+)?)", _norm_digits(text))
        if match and float(match.group(1)) >= 6.0:
            return "earthquake"
    if "海嘯" in text and "警報" in text:
        return "tsunami"
    if "颱風" in text and ("陸上颱風警報" in text or "登陸" in text):
        return "typhoon"
    return None


def _last_comfort_ts(config: dict[str, Any]) -> float:
    stored = read_state(state_path(config))
    values = [
        float(item.get("ts", 0) or 0) for item in stored.get("comfort", [])
    ]
    return max(values, default=0.0)


def _collect_events(
    config: dict[str, Any], comfort_cfg: dict[str, Any], now: datetime
) -> list[dict[str, Any]]:
    min_hours, max_hours = comfort_cfg.get("delay_hours") or [12, 48]
    min_hours = float(min_hours)
    max_hours = float(max_hours)
    min_sources = int(comfort_cfg.get("min_sources", 2) or 2)

    sources = config.get("sources") or {}
    source_blocklist = [
        str(x).strip().lower()
        for x in (config.get("source_blocklist") or [])
        if str(x).strip()
    ]
    items: list[dict[str, Any]] = []

    for query in (comfort_cfg.get("queries") or {}).values():
        query = str(query or "").strip()
        if not query:
            continue
        try:
            items.extend(
                fetch_feed(
                    GOOGLE_NEWS.format(query=quote(query)),
                    category="安慰文",
                    strict=False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("讀取安慰文新聞（%s）失敗：%s", query, exc)

    for feed in sources.get("fallback") or []:
        url = str(feed.get("url") or "").strip()
        if not url:
            continue
        try:
            items.extend(
                fetch_feed(
                    url,
                    source_name=str(feed.get("name") or ""),
                    category="安慰文",
                    strict=False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("讀取安慰文備援 feed（%s）失敗：%s", url, exc)

    qualifying: dict[str, list[dict[str, Any]]] = {}
    seen: set[str] = set()
    for item in items:
        if not within_window(item, now, int(max_hours)):
            continue
        source_name = str(item.get("source") or "").lower()
        if any(word in source_name for word in source_blocklist):
            continue
        published = item.get("published_dt")
        if not isinstance(published, datetime):
            continue
        age_hours = (now - published).total_seconds() / 3600
        if not (min_hours <= age_hours <= max_hours):
            continue

        text = f"{item.get('title', '')} {item.get('desc', '')}"
        if any(word in text for word in EXCLUDE_WORDS):
            continue
        kind = _classify(text)
        if not kind:
            continue
        key = f"{kind}|{item.get('hash')}"
        if key in seen:
            continue
        seen.add(key)
        qualifying.setdefault(kind, []).append(item)

    events: list[dict[str, Any]] = []
    for kind, group in qualifying.items():
        names = {str(item.get("source") or "").strip() for item in group}
        names.discard("")
        if len(names) < min_sources:
            continue
        event_time = min(item["published_dt"] for item in group)
        events.append(
            {
                "type": kind,
                "label": EVENT_LABELS.get(kind, kind),
                "sources": sorted(names),
                "event_time": event_time,
                "items": group,
            }
        )

    events.sort(
        key=lambda event: (
            EVENT_PRIORITY.get(str(event["type"]), 99),
            -len(event["sources"]),
        )
    )
    return events


def check(config: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    news_cfg = load_news_config()
    comfort_cfg = news_cfg.get("comfort") or {}
    if not comfort_cfg.get("enabled", True):
        return {"ok": False, "summary": "安慰文功能關閉"}

    now = now or now_local(config)
    skip_days = {str(day).lower() for day in (comfort_cfg.get("skip_weekdays") or [])}
    weekday = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[now.weekday()]
    if weekday in skip_days:
        return {"ok": False, "summary": "今天是週六，安慰文跳過"}

    cooldown_hours = float(comfort_cfg.get("cooldown_hours", 24) or 24)
    last_ts = _last_comfort_ts(news_cfg)
    if last_ts and now.timestamp() - last_ts < cooldown_hours * 3600:
        remain = cooldown_hours - (now.timestamp() - last_ts) / 3600
        return {"ok": False, "summary": f"安慰文冷卻中（剩約 {remain:.1f} 小時）"}

    events = _collect_events(news_cfg, comfort_cfg, now)
    if not events:
        return {"ok": False, "summary": "沒有符合條件的大事"}

    event = events[0]
    templates = TEMPLATES.get(str(event["type"]), ())
    if not templates:
        return {"ok": False, "summary": f"沒有 {event['type']} 的模板"}
    text = templates[int(now.timestamp()) % len(templates)]
    return {
        "ok": True,
        "would_post": True,
        "type": event["type"],
        "label": event["label"],
        "text": text,
        "sources": event["sources"],
        "event_time": event["event_time"].isoformat(),
        "summary": f"符合{event['label']}條件（{len(event['sources'])} 家來源）",
    }


def _record_post(
    config: dict[str, Any],
    text: str,
    post_id: str,
    result: dict[str, Any],
    now: datetime,
) -> None:
    with state.transaction() as fresh:
        fresh["posts"].append(
            {
                "id": post_id,
                "text": text,
                "topic": f"安慰文：{result.get('label')}",
                "mood": "有點擔心",
                "provider": "",
                "ts": time.time(),
                "iso": now.isoformat(),
                "kind": "comfort",
                "event_type": result.get("type"),
                "sources": result.get("sources"),
            }
        )
        fresh["daily"]["posts"] = int(fresh["daily"].get("posts", 0)) + 1
        fresh["last_post_at"] = time.time()


def _mark_posted(
    config: dict[str, Any], post_id: str, result: dict[str, Any]
) -> None:
    with state_tx(state_path(config)) as data:
        data["comfort"].append(
            {
                "type": result.get("type"),
                "label": result.get("label"),
                "sources": result.get("sources"),
                "event_time": result.get("event_time"),
                "post_id": post_id,
                "ts": time.time(),
            }
        )


def maybe_post(
    config: dict[str, Any],
    secrets: dict[str, Any],
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or now_local(config)
    result = check(config, now=now)
    if not result.get("ok"):
        return {"posted": False, "reason": result.get("summary")}

    if dry_run:
        return {
            "posted": False,
            "dry_run": True,
            "type": result.get("type"),
            "text": result.get("text"),
            "summary": result.get("summary"),
        }

    data = state.load()
    max_per_day = int(config.get("posting", {}).get("max_per_day", 5) or 5)
    if int(data["daily"].get("posts", 0)) >= max_per_day:
        return {"posted": False, "reason": "daily_limit"}

    text = str(result.get("text") or "")
    try:
        client = make_client(config, secrets)
        post_id = client.post_text(text)
    except ThreadsError as exc:
        log.error("安慰文發文失敗：%s", exc)
        return {"posted": False, "reason": f"threads_error: {exc}"}

    try:
        _record_post(config, text, post_id, result, now)
    except Exception as exc:  # noqa: BLE001
        log.error("寫入 memory.json 失敗：%s", exc)

    try:
        _mark_posted(config, post_id, result)
    except Exception as exc:  # noqa: BLE001
        log.error("寫入 news_posted.json 失敗：%s", exc)

    log.info("已發安慰文：%s（%s）", post_id, result.get("label"))
    return {
        "posted": True,
        "id": post_id,
        "type": result.get("type"),
        "text": text,
        "summary": result.get("summary"),
    }
