from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiohttp


VK_API_URL = "https://api.vk.com/method/wall.get"
VK_API_VERSION = "5.199"

_VK_MENTION_RE = re.compile(r"\[((?:id|club)\d+)\|([^\]]+)\]")
_VK_LINK_RE = re.compile(r"\[(https?://[^|\]]+)\|([^\]]+)\]")


@dataclass(frozen=True)
class VkPost:
    post_id: int
    owner_id: int
    date: int
    text: str
    url: str
    image_url: str | None = None
    is_pinned: bool = False


def normalize_vk_text(text: str) -> str:
    cleaned = _VK_LINK_RE.sub(r"[\2](\1)", text)
    cleaned = _VK_MENTION_RE.sub(r"[\2](https://vk.com/\1)", cleaned)
    return cleaned.strip()


def extract_best_image(attachments: list[dict[str, Any]]) -> str | None:
    for att in attachments:
        att_type = att.get("type")
        if att_type == "photo":
            photo = att.get("photo") or {}
            orig = photo.get("orig_photo") or {}
            if orig.get("url"):
                return str(orig["url"])
            sizes = photo.get("sizes") or []
            if sizes:
                best = max(sizes, key=lambda s: int(s.get("width", 0)) * int(s.get("height", 0)))
                if best.get("url"):
                    return str(best["url"])
        elif att_type == "video":
            video = att.get("video") or {}
            images = video.get("image") or []
            if images:
                best = max(images, key=lambda s: int(s.get("width", 0)) * int(s.get("height", 0)))
                if best.get("url"):
                    return str(best["url"])
        elif att_type == "link":
            link = att.get("link") or {}
            photo = link.get("photo") or {}
            sizes = photo.get("sizes") or []
            if sizes:
                best = max(sizes, key=lambda s: int(s.get("width", 0)) * int(s.get("height", 0)))
                if best.get("url"):
                    return str(best["url"])
    return None


def parse_vk_post(item: dict[str, Any]) -> VkPost:
    post_id = int(item["id"])
    owner_id = int(item["owner_id"])
    date = int(item["date"])
    text = normalize_vk_text(item.get("text", "") or "")
    attachments: list[dict[str, Any]] = list(item.get("attachments") or [])

    copy_history = item.get("copy_history") or []
    if copy_history and (not text or not attachments):
        origin = copy_history[0]
        if not text:
            text = normalize_vk_text(origin.get("text", "") or "")
        if not attachments:
            attachments = list(origin.get("attachments") or [])

    return VkPost(
        post_id=post_id,
        owner_id=owner_id,
        date=date,
        text=text,
        url=f"https://vk.com/wall{owner_id}_{post_id}",
        image_url=extract_best_image(attachments),
        is_pinned=bool(item.get("is_pinned", 0)),
    )


async def fetch_vk_posts(
    domain: str,
    token: str,
    *,
    count: int = 5,
    timeout: float = 10.0,
) -> list[VkPost]:
    params = {
        "domain": domain,
        "count": str(count),
        "access_token": token,
        "v": VK_API_VERSION,
    }
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    async with aiohttp.ClientSession(timeout=client_timeout) as session, session.get(
        VK_API_URL, params=params
    ) as resp:
        resp.raise_for_status()
        payload = await resp.json()

    if "error" in payload:
        err = payload["error"]
        raise RuntimeError(f"VK API error {err.get('error_code')}: {err.get('error_msg')}")

    items = payload.get("response", {}).get("items", [])
    return [parse_vk_post(item) for item in items]


def load_last_vk_post_id(state_path: Path) -> int | None:
    if not state_path.exists():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        val = data.get("last_post_id")
        return int(val) if val is not None else None
    except (OSError, ValueError, TypeError):
        return None


def save_last_vk_post_id(state_path: Path, post_id: int) -> None:
    state_path.write_text(
        json.dumps({"last_post_id": post_id}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
