"""Spotify track, album, and playlist resolver (parallel Embed + optional OAuth2 race)."""
import asyncio
import base64
import json
import os
import re
import time
import urllib.parse

import aiohttp

SPOTIFY_LINK_RE = re.compile(
    r"(?:spotify\.com/(?:intl-[a-zA-Z-]+/)?(track|playlist|album)/|spotify:(track|playlist|album):)([a-zA-Z0-9]+)",
    re.IGNORECASE,
)
_OAUTH_TOKEN_URL = "https://accounts.spotify.com/api/token"
_API_ROOT = "https://api.spotify.com/v1"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
_NEXT_DATA_RE = re.compile(
    r'<script\s+id="__NEXT_DATA__"\s+type="application/json"[^>]*>(.*?)</script>',
    re.DOTALL,
)

_SESSION: aiohttp.ClientSession | None = None
_oauth_token: str | None = None
_oauth_expires_at: float = 0.0
_CACHE: dict[str, tuple[float, list[dict]]] = {}
_CACHE_TTL = 3600.0
_MAX_CACHE = 250


def _get_session() -> aiohttp.ClientSession:
    global _SESSION
    if _SESSION is None or _SESSION.closed:
        _SESSION = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=30, keepalive_timeout=120.0),
            timeout=aiohttp.ClientTimeout(total=6.0),
            headers=_HEADERS,
        )
    return _SESSION


async def close_spotify_session() -> None:
    """Close the persistent Spotify HTTP session cleanly."""
    global _SESSION
    if _SESSION and not _SESSION.closed:
        await _SESSION.close()
    _SESSION = None


def is_spotify_url(url: str) -> bool:
    if not url:
        return False
    raw = url.strip()
    if raw.lower().startswith("spotify:"):
        return True
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    return (parsed.hostname or "").strip().lower() == "open.spotify.com"


def is_spotify_playlist_url(url: str) -> bool:
    if not is_spotify_url(url):
        return False
    low = url.lower()
    return "playlist" in low or "album" in low or low.startswith(("spotify:playlist", "spotify:album"))


def parse_spotify_url(url: str) -> tuple[str | None, str | None]:
    if not url:
        return None, None
    clean = url.split("?")[0].strip()
    m = SPOTIFY_LINK_RE.search(clean)
    if not m:
        return None, None
    return (m.group(1) or m.group(2) or "").lower(), m.group(3)


def extract_spotify_id(url: str) -> str | None:
    _, sid = parse_spotify_url(url)
    return sid


def _store_cache(key: str, data: list[dict]) -> None:
    if len(_CACHE) >= _MAX_CACHE:
        now = time.time()
        for k in [k for k, v in _CACHE.items() if now - v[0] >= _CACHE_TTL]:
            _CACHE.pop(k, None)
        if len(_CACHE) >= _MAX_CACHE:
            _CACHE.clear()
    _CACHE[key] = (time.time(), data)


async def _get_oauth_token(
    session: aiohttp.ClientSession,
    client_id: str | None = None,
    client_secret: str | None = None,
) -> str | None:
    global _oauth_token, _oauth_expires_at
    if _oauth_token and time.time() < _oauth_expires_at:
        return _oauth_token
    cid = (client_id or os.environ.get("SPOTIFY_CLIENT_ID") or os.environ.get("SPOTIPY_CLIENT_ID") or "").strip()
    csec = (client_secret or os.environ.get("SPOTIFY_CLIENT_SECRET") or os.environ.get("SPOTIPY_CLIENT_SECRET") or "").strip()
    if not cid or not csec:
        return None
    auth = base64.b64encode(f"{cid}:{csec}".encode()).decode("ascii")
    try:
        async with session.post(
            _OAUTH_TOKEN_URL,
            headers={"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "client_credentials"},
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            tok = data.get("access_token")
            if tok:
                _oauth_expires_at = time.time() + max(60, int(data.get("expires_in", 3600)) - 60)
                _oauth_token = tok
                return tok
    except Exception:
        pass
    return None


def _normalize_api_track(obj: dict, fallback_thumb: str = "") -> dict:
    if not isinstance(obj, dict):
        return {}
    title = (obj.get("name") or "").strip()
    artists = obj.get("artists") or []
    artist = artists[0].get("name", "").strip() if artists else "Unknown Artist"
    images = obj.get("images") or (obj.get("album") or {}).get("images") or []
    thumb = images[0].get("url", fallback_thumb) if images and isinstance(images, list) else fallback_thumb
    return {
        "title": title,
        "artist": artist,
        "duration_ms": int(obj.get("duration_ms") or 0),
        "thumbnail": thumb,
        "url": (obj.get("external_urls") or {}).get("spotify", ""),
        "direct_yt_url": "",
    }


async def _resolve_via_api(
    session: aiohttp.ClientSession,
    entity_type: str,
    spotify_id: str,
    max_tracks: int,
    client_id: str | None = None,
    client_secret: str | None = None,
) -> list[dict]:
    token = await _get_oauth_token(session, client_id=client_id, client_secret=client_secret)
    if not token:
        return []
    hdrs = {**_HEADERS, "Authorization": f"Bearer {token}"}
    try:
        if entity_type == "track":
            async with session.get(f"{_API_ROOT}/tracks/{spotify_id}", headers=hdrs) as r:
                if r.status != 200:
                    return []
                meta = _normalize_api_track(await r.json())
                return [meta] if meta.get("title") else []
        if entity_type == "playlist":
            async with session.get(f"{_API_ROOT}/playlists/{spotify_id}/tracks?limit={min(100, max_tracks)}", headers=hdrs) as r:
                if r.status != 200:
                    return []
                data = await r.json()
            out = []
            for item in data.get("items") or []:
                t_obj = (item or {}).get("track")
                if t_obj and t_obj.get("id"):
                    meta = _normalize_api_track(t_obj)
                    if meta.get("title"):
                        out.append(meta)
            return out[:max_tracks]
        if entity_type == "album":
            async with session.get(f"{_API_ROOT}/albums/{spotify_id}", headers=hdrs) as r:
                if r.status != 200:
                    return []
                data = await r.json()
            imgs = data.get("images") or []
            a_thumb = imgs[0].get("url", "") if imgs else ""
            out = []
            for item in (data.get("tracks") or {}).get("items") or []:
                meta = _normalize_api_track(item, fallback_thumb=a_thumb)
                if meta.get("title"):
                    out.append(meta)
            return out[:max_tracks]
    except Exception:
        pass
    return []


async def _resolve_via_embed(
    session: aiohttp.ClientSession, entity_type: str, spotify_id: str, max_tracks: int
) -> list[dict]:
    try:
        async with session.get(f"https://open.spotify.com/embed/{entity_type}/{spotify_id}", headers=_HEADERS) as r:
            if r.status != 200:
                return []
            html_text = await r.text()
        m = _NEXT_DATA_RE.search(html_text)
        if not m:
            return []
        payload = json.loads(m.group(1))
        entity = payload.get("props", {}).get("pageProps", {}).get("state", {}).get("data", {}).get("entity", {})
        if not entity:
            return []
        cover = ""
        vis = entity.get("visualIdentity", {}).get("image", [])
        if vis and isinstance(vis, list):
            cover = vis[-1].get("url", "")
        if not cover:
            srcs = entity.get("coverArt", {}).get("sources", [])
            if srcs and isinstance(srcs, list):
                cover = srcs[-1].get("url", "")
        if entity_type == "track":
            title = (entity.get("title") or entity.get("name") or "").strip()
            artists = entity.get("artists") or []
            artist = (artists[0].get("name", "") if artists else entity.get("subtitle", "")).replace("\xa0", " ").strip()
            if not title:
                return []
            return [{
                "title": title,
                "artist": artist or "Unknown Artist",
                "duration_ms": int(entity.get("duration") or entity.get("duration_ms") or 0),
                "thumbnail": cover,
                "url": f"https://open.spotify.com/track/{spotify_id}",
                "direct_yt_url": "",
            }]
        out = []
        for item in (entity.get("trackList") or [])[:max_tracks]:
            if not isinstance(item, dict):
                continue
            title = (item.get("title") or "").strip()
            if not title:
                continue
            artist = (item.get("subtitle") or "").replace("\xa0", " ").strip() or "Unknown Artist"
            uri = item.get("uri", "")
            tid = uri.split(":")[-1] if ":" in uri else ""
            out.append({
                "title": title,
                "artist": artist,
                "duration_ms": int(item.get("duration") or 0),
                "thumbnail": cover if entity_type == "album" else "",
                "url": f"https://open.spotify.com/track/{tid}" if tid else f"https://open.spotify.com/{entity_type}/{spotify_id}",
                "direct_yt_url": "",
            })
        return out
    except Exception:
        return []


async def resolve_spotify_link(
    url: str,
    *,
    max_tracks: int = 100,
    client_id: str | None = None,
    client_secret: str | None = None,
) -> list[dict]:
    """Resolve Spotify track, album, or playlist URLs by racing Embed and optional OAuth2 API."""
    entity_type, spotify_id = parse_spotify_url(url)
    if not entity_type or not spotify_id:
        return []
    key = f"{entity_type}:{spotify_id}"
    cached = _CACHE.get(key)
    if cached and (time.time() - cached[0] < _CACHE_TTL):
        return [dict(item) for item in cached[1][:max_tracks]]
    session = _get_session()
    embed_task = asyncio.create_task(_resolve_via_embed(session, entity_type, spotify_id, max_tracks))
    api_task = asyncio.create_task(_resolve_via_api(session, entity_type, spotify_id, max_tracks, client_id, client_secret))
    done, pending = await asyncio.wait({embed_task, api_task}, return_when=asyncio.FIRST_COMPLETED)
    for task in done:
        try:
            res = task.result()
            if res:
                for p in pending:
                    p.cancel()
                _store_cache(key, res)
                return res
        except Exception:
            pass
    for p in pending:
        try:
            res = await p
            if res:
                _store_cache(key, res)
                return res
        except Exception:
            pass
    return []
