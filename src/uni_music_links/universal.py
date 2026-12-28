"""Universal music link resolver (Amazon Music /embed/, Apple, Deezer, JioSaavn, Gaana, Wynk, Tidal, Odesli)."""
import html
import json
import re
import time
import urllib.parse
from html.parser import HTMLParser

import aiohttp

try:
    from curl_cffi.requests import AsyncSession as CurlAsyncSession
except ImportError:
    CurlAsyncSession = None

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
_ODESLI_API = "https://api.song.link/v1-alpha.1/links"
_DEEZER_API = "https://api.deezer.com"
_ITUNES_API = "https://itunes.apple.com/lookup"

_SHORTLINK_DOMAINS = (
    "spotify.link", "spoti.fi", "link.tospotify.com",
    "deezer.page.link", "dzr.page.link",
    "apple.co", "amzn.to", "on.soundcloud.com", "snd.sc",
    "song.link", "odesli.co", "album.link",
    "bit.ly", "tinyurl.com", "t.co", "open.wynk.in", "shz.am",
)
_NATIVE_AUDIO_DOMAINS = (
    "youtube.com", "youtu.be", "music.youtube.com",
    "soundcloud.com", "bandcamp.com", "mixcloud.com",
    "twitch.tv", "vimeo.com", "dailymotion.com", "bilibili.com",
)
_UNIVERSAL_MUSIC_DOMAINS = (
    "music.apple.com", "itunes.apple.com", "deezer.com",
    "tidal.com", "listen.tidal.com", "music.amazon.",
    "jiosaavn.com", "saavn.com", "gaana.com", "wynk.in",
    "hungama.com", "pandora.com", "napster.com", "audiomack.com",
    "anghami.com", "boomplay.com", "qobuz.com", "music.yandex.",
    "shazam.com", "song.link", "odesli.co", "album.link",
)

_SESSION: aiohttp.ClientSession | None = None
_CACHE: dict[str, tuple[float, list[dict]]] = {}
_CACHE_TTL = 3600.0
_MAX_CACHE = 250


def _get_session() -> aiohttp.ClientSession:
    global _SESSION
    if _SESSION is None or _SESSION.closed:
        _SESSION = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=30, keepalive_timeout=120.0),
            timeout=aiohttp.ClientTimeout(total=8.0),
            headers=_HEADERS,
        )
    return _SESSION


async def close_universal_session() -> None:
    """Close the persistent universal HTTP session cleanly."""
    global _SESSION
    if _SESSION and not _SESSION.closed:
        await _SESSION.close()
    _SESSION = None


_AMAZON_MUSIC_HOST_RE = re.compile(r"^music\.amazon\.(?:[a-z]{2,3}|co\.[a-z]{2}|com\.[a-z]{2})$", re.IGNORECASE)
_YANDEX_MUSIC_HOST_RE = re.compile(r"^music\.yandex\.(?:[a-z]{2,3}|com\.[a-z]{2})$", re.IGNORECASE)


def _extract_host(url: str) -> str:
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        return ""
    return (parsed.hostname or "").strip().lower()


def _host_matches(host: str, domains: tuple[str, ...] | list[str]) -> bool:
    if not host:
        return False
    for d in domains:
        dl = d.lower()
        if dl == "music.amazon.":
            if _AMAZON_MUSIC_HOST_RE.match(host):
                return True
        elif dl == "music.yandex.":
            if _YANDEX_MUSIC_HOST_RE.match(host):
                return True
        elif host == dl or host.endswith("." + dl):
            return True
    return False


def is_amazon_music_url(url: str) -> bool:
    return bool(_AMAZON_MUSIC_HOST_RE.match(_extract_host(url)))


def is_url(text: str) -> bool:
    return (text or "").strip().lower().startswith(("http://", "https://"))


def is_shortlink(url: str) -> bool:
    return _host_matches(_extract_host(url), _SHORTLINK_DOMAINS)


def is_native_audio_url(url: str) -> bool:
    low = (url or "").lower()
    if low.split("?")[0].endswith((".mp3", ".flac", ".wav", ".ogg", ".m4a", ".opus", ".aac")):
        return True
    return _host_matches(_extract_host(url), _NATIVE_AUDIO_DOMAINS)


def is_universal_music_url(url: str) -> bool:
    if not is_url(url):
        return False
    return (not is_native_audio_url(url)) and _host_matches(_extract_host(url), _UNIVERSAL_MUSIC_DOMAINS)


def is_yt_playlist_url(url: str) -> bool:
    host = _extract_host(url)
    if not _host_matches(host, ("youtube.com", "youtu.be", "music.youtube.com")):
        return False
    parsed = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(parsed.query)
    list_id = (qs.get("list") or [""])[0]
    if not list_id or list_id.startswith("RD"):
        return False
    return "/playlist" in parsed.path.lower() or _host_matches(host, ("music.youtube.com",)) or not qs.get("v")


async def expand_url(url: str, timeout: float = 5.0) -> str:
    """Expand short music share links (spotify.link, apple.co, amzn.to, etc.)."""
    if not is_url(url) or not is_shortlink(url):
        return url
    try:
        async with _get_session().get(url, allow_redirects=True, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            final_url = str(resp.url)
            if final_url.startswith("http"):
                return final_url
    except Exception:
        pass
    return url


async def _fetch_html_smart(url: str) -> str:
    try:
        async with _get_session().get(url, headers=_HEADERS, timeout=aiohttp.ClientTimeout(total=7.0)) as resp:
            if resp.status == 200:
                txt = await resp.text(errors="ignore")
                if len(txt) > 2500:
                    return txt
    except Exception:
        pass
    if CurlAsyncSession is not None:
        try:
            async with CurlAsyncSession(impersonate="chrome", timeout=9) as cs:
                r = await cs.get(url, allow_redirects=True)
                if r.status_code == 200:
                    return r.text
        except Exception:
            pass
    return ""


class _AmazonEmbedParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tracks: list[dict] = []
        self.cover_art = ""
        self._in_title_div = False
        self._in_artist_div = False
        self._in_title_a = False
        self._in_artist_a = False
        self._cur_title: list[str] = []
        self._cur_artist: list[str] = []
        self._cur_asin = ""

    def handle_starttag(self, tag, attrs):
        amap = dict(attrs)
        cls = amap.get("class") or ""
        if tag == "img" and not self.cover_art:
            src = amap.get("src") or ""
            if "media-amazon.com/images" in src and any(k in cls.lower() for k in ("album", "art", "cover", "image")):
                self.cover_art = src
        if tag == "div":
            if "trackListTitle" in cls or "trackTitle" in cls:
                self._in_title_div, self._cur_title, self._cur_asin = True, [], ""
            elif "trackListArtist" in cls or "trackArtist" in cls:
                self._in_artist_div, self._cur_artist = True, []
        elif tag == "a":
            if self._in_title_div:
                self._in_title_a = True
                m = re.search(r"trackAsin=([A-Z0-9]{10})", html.unescape(amap.get("href") or ""), re.IGNORECASE)
                if m:
                    self._cur_asin = m.group(1)
            elif self._in_artist_div:
                self._in_artist_a = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._in_title_a = self._in_artist_a = False
        elif tag == "div":
            if self._in_title_div:
                self._in_title_div = False
            elif self._in_artist_div:
                self._in_artist_div = False
                title = html.unescape("".join(self._cur_title)).strip()
                artist = html.unescape("".join(self._cur_artist)).strip() or "Unknown Artist"
                if title:
                    self.tracks.append({"title": title, "artist": artist, "asin": self._cur_asin})
                self._cur_title, self._cur_artist = [], []

    def handle_data(self, data):
        if (self._in_title_a or (self._in_title_div and not self._cur_title)) and data.strip():
            self._cur_title.append(data)
        elif (self._in_artist_a or (self._in_artist_div and not self._cur_artist)) and data.strip():
            self._cur_artist.append(data)


def _store_cache(key: str, data: list[dict]) -> None:
    if len(_CACHE) >= _MAX_CACHE:
        now = time.time()
        for k in [k for k, v in _CACHE.items() if now - v[0] >= _CACHE_TTL]:
            _CACHE.pop(k, None)
        if len(_CACHE) >= _MAX_CACHE:
            _CACHE.clear()
    _CACHE[key] = (time.time(), data)


def _parse_iso_duration_ms(iso_str: str) -> int:
    if not iso_str or not isinstance(iso_str, str):
        return 0
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", iso_str.upper())
    if not m:
        return 0
    return int((int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)) * 1000)


async def _resolve_amazon_music(url: str, max_tracks: int) -> list[dict]:
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc or "music.amazon.com"
    wanted_asin = (urllib.parse.parse_qs(parsed.query).get("trackAsin") or [""])[0].strip()
    m = re.search(r"/(?:user-playlists|playlists|albums|tracks|embed)/([A-Za-z0-9_-]+)", parsed.path, re.IGNORECASE)
    if not m:
        return []
    embed_url = f"https://{host}/embed/{m.group(1)}"
    page_html = ""
    if CurlAsyncSession is not None:
        try:
            async with CurlAsyncSession(impersonate="chrome", timeout=10) as cs:
                r = await cs.get(embed_url, allow_redirects=True)
                if r.status_code == 200:
                    page_html = r.text
        except Exception:
            pass
    if not page_html:
        page_html = await _fetch_html_smart(embed_url)
    if not page_html:
        return []
    parser = _AmazonEmbedParser()
    parser.feed(page_html)
    cover = parser.cover_art
    if not cover:
        mi = re.search(r"https://m\.media-amazon\.com/images/I/[A-Za-z0-9_+%-]+\.(?:jpg|jpeg|png|webp)", page_html)
        if mi:
            cover = mi.group(0)
    raw = parser.tracks
    if wanted_asin and raw:
        filt = [t for t in raw if t.get("asin", "").upper() == wanted_asin.upper()]
        if filt:
            raw = filt
    return [{"title": t["title"], "artist": t["artist"], "duration_ms": 0, "thumbnail": cover, "url": url, "direct_yt_url": ""} for t in raw[:max_tracks]]


async def resolve_odesli_track(url: str, user_country: str = "US", timeout: float = 2.5) -> dict | None:
    """Resolve a single track URL to canonical metadata and direct YouTube/YouTube Music URL via Odesli."""
    try:
        ep = f"{_ODESLI_API}?url={urllib.parse.quote(url, safe='')}&userCountry={urllib.parse.quote(user_country)}"
        async with _get_session().get(ep, headers={**_HEADERS, "Accept": "application/json"}, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
        links = data.get("linksByPlatform") or {}
        entities = data.get("entitiesByUniqueId") or {}
        direct_url = (links.get("youtubeMusic") or {}).get("url") or (links.get("youtube") or {}).get("url") or (links.get("soundcloud") or {}).get("url") or ""
        if direct_url and "music.youtube.com/watch" in direct_url:
            direct_url = direct_url.replace("music.youtube.com/watch", "www.youtube.com/watch")
        meta = entities.get(data.get("entityUniqueId", "")) or {}
        for uid, ent in entities.items():
            if uid.startswith(("SPOTIFY_SONG", "ITUNES_SONG", "DEEZER_SONG")) and ent.get("title") and ent.get("artistName"):
                meta = ent
                break
        title = (meta.get("title") or "").strip()
        if not title and not direct_url:
            return None
        return {
            "title": title or "Unknown Title",
            "artist": (meta.get("artistName") or "").strip() or "Unknown Artist",
            "duration_ms": 0,
            "thumbnail": meta.get("thumbnailUrl") or "",
            "url": url,
            "direct_yt_url": direct_url,
        }
    except Exception:
        return None


async def _resolve_deezer(url: str, max_tracks: int, user_country: str = "US") -> list[dict]:
    m = re.search(r"deezer\.com/(?:[a-z]{2}/)?(track|album|playlist)/(\d+)", url, re.IGNORECASE)
    if not m:
        return []
    kind, obj_id = m.group(1).lower(), m.group(2)
    try:
        async with _get_session().get(f"{_DEEZER_API}/{kind}/{obj_id}") as resp:
            if resp.status != 200:
                return []
            data = await resp.json()
        if "error" in data:
            return []
        if kind == "track":
            odesli = await resolve_odesli_track(url, user_country=user_country)
            return [{
                "title": data.get("title", ""),
                "artist": (data.get("artist") or {}).get("name", "Unknown Artist"),
                "duration_ms": int(data.get("duration") or 0) * 1000,
                "thumbnail": (data.get("album") or {}).get("cover_big", ""),
                "url": data.get("link") or url,
                "direct_yt_url": (odesli or {}).get("direct_yt_url", ""),
            }]
        cover = data.get("cover_big") or data.get("picture_big") or ""
        return [
            {
                "title": it["title"].strip(),
                "artist": (it.get("artist") or {}).get("name", "Unknown Artist"),
                "duration_ms": int(it.get("duration") or 0) * 1000,
                "thumbnail": (it.get("album") or {}).get("cover_big") or cover,
                "url": it.get("link") or url,
                "direct_yt_url": "",
            }
            for it in ((data.get("tracks") or {}).get("data") or [])[:max_tracks]
            if (it.get("title") or "").strip()
        ]
    except Exception:
        return []


async def _resolve_apple_music(url: str, max_tracks: int, user_country: str = "US") -> list[dict]:
    parsed = urllib.parse.urlparse(url)
    sid_param = (urllib.parse.parse_qs(parsed.query).get("i") or [""])[0]
    if sid_param or "/song/" in parsed.path.lower():
        odesli = await resolve_odesli_track(url, user_country=user_country)
        if odesli and (odesli.get("direct_yt_url") or odesli.get("title")):
            return [odesli]
        m_sid = re.search(r"/(\d+)(?:\?|$)", url)
        sid = sid_param or (m_sid.group(1) if m_sid else "")
        if sid:
            try:
                async with _get_session().get(f"{_ITUNES_API}?id={sid}&entity=song") as r:
                    if r.status == 200:
                        data = await r.json(content_type=None)
                        for row in data.get("results") or []:
                            if row.get("wrapperType") == "track" and row.get("trackName"):
                                return [{
                                    "title": row["trackName"],
                                    "artist": row.get("artistName", "Unknown Artist"),
                                    "duration_ms": int(row.get("trackTimeMillis") or 0),
                                    "thumbnail": (row.get("artworkUrl100") or "").replace("100x100", "600x600"),
                                    "url": row.get("trackViewUrl") or url,
                                    "direct_yt_url": "",
                                }]
            except Exception:
                pass
    if "/album/" in parsed.path.lower():
        m_id = re.search(r"/(\d+)(?:\?|$)", url)
        if m_id:
            try:
                async with _get_session().get(f"{_ITUNES_API}?id={m_id.group(1)}&entity=song") as r:
                    if r.status == 200:
                        data = await r.json(content_type=None)
                        out = [
                            {
                                "title": row["trackName"],
                                "artist": row.get("artistName", "Unknown Artist"),
                                "duration_ms": int(row.get("trackTimeMillis") or 0),
                                "thumbnail": (row.get("artworkUrl100") or "").replace("100x100", "600x600"),
                                "url": row.get("trackViewUrl") or url,
                                "direct_yt_url": "",
                            }
                            for row in (data.get("results") or [])
                            if row.get("wrapperType") == "track" and row.get("trackName")
                        ]
                        if out:
                            return out[:max_tracks]
            except Exception:
                pass
    return await _resolve_generic_html(url, max_tracks)


async def _resolve_generic_html(url: str, max_tracks: int) -> list[dict]:
    page_html = await _fetch_html_smart(url)
    if not page_html:
        return []
    m_img = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.IGNORECASE)
    og_img = html.unescape(m_img.group(1)).strip() if m_img else ""
    for raw_ld in re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page_html, re.DOTALL | re.IGNORECASE):
        try:
            obj = json.loads(raw_ld.strip())
        except Exception:
            continue
        for node in (obj if isinstance(obj, list) else [obj]):
            if not isinstance(node, dict):
                continue
            track_arr = node.get("track")
            if isinstance(track_arr, dict):
                track_arr = track_arr.get("itemListElement") or [track_arr]
            if isinstance(track_arr, list) and track_arr:
                out = []
                for item in track_arr[:max_tracks]:
                    rec = item.get("item") if isinstance(item, dict) and isinstance(item.get("item"), dict) else item
                    if not isinstance(rec, dict) or not rec.get("name"):
                        continue
                    ba = rec.get("byArtist")
                    art = ba.get("name", "") if isinstance(ba, dict) else (ba[0].get("name", "") if isinstance(ba, list) and ba and isinstance(ba[0], dict) else "")
                    out.append({"title": html.unescape(str(rec["name"])).strip(), "artist": html.unescape(str(art)).strip() or "Unknown Artist", "duration_ms": _parse_iso_duration_ms(rec.get("duration", "")), "thumbnail": og_img, "url": rec.get("url") or url, "direct_yt_url": ""})
                if out:
                    return out
            if "musicrecording" in str(node.get("@type") or "").lower() and node.get("name"):
                ba = node.get("byArtist")
                art = ba.get("name", "") if isinstance(ba, dict) else (ba[0].get("name", "") if isinstance(ba, list) and ba and isinstance(ba[0], dict) else "")
                return [{"title": html.unescape(str(node["name"])).strip(), "artist": html.unescape(str(art)).strip() or "Unknown Artist", "duration_ms": _parse_iso_duration_ms(node.get("duration", "")), "thumbnail": og_img, "url": url, "direct_yt_url": ""}]
    m_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.IGNORECASE) or re.search(r"<title[^>]*>(.*?)</title>", page_html, re.IGNORECASE | re.DOTALL)
    if m_title:
        clean_t = re.sub(r"\s*(?:\||-|\u2013|\u2014|on)\s*(?:JioSaavn|Saavn|Gaana(?:\.com)?|Wynk(?:\s*Music)?|Apple\s*Music|Amazon\s*Music|TIDAL|Deezer|Shazam|Hungama|Qobuz|Pandora|Audiomack|Anghami|Boomplay|Listen\s+Online|MP3\s+Song).*$", "", html.unescape(m_title.group(1)).strip(), flags=re.IGNORECASE).strip()
        artist = ""
        m_desc = re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.IGNORECASE)
        if m_desc:
            m_by = re.search(r"\bby\s+([^|\.,\n]+)", html.unescape(m_desc.group(1)), re.IGNORECASE)
            if m_by:
                artist = m_by.group(1).strip()
        if not artist and " - " in clean_t:
            clean_t, artist = [p.strip() for p in clean_t.split(" - ", 1)]
        if clean_t and clean_t.lower() not in ("amazon music", "apple music", "jiosaavn", "gaana"):
            return [{"title": clean_t, "artist": artist or "Unknown Artist", "duration_ms": 0, "thumbnail": og_img, "url": url, "direct_yt_url": ""}]
    return []


async def resolve_universal_link(url: str, *, max_tracks: int = 100, user_country: str = "US") -> list[dict]:
    """Resolve Amazon Music, Apple Music, Deezer, JioSaavn, Gaana, Wynk, Tidal, Shazam, or generic music URLs."""
    key = f"{url.strip()}|{user_country}"
    cached = _CACHE.get(key)
    if cached and (time.time() - cached[0] < _CACHE_TTL):
        return [dict(x) for x in cached[1][:max_tracks]]
    low = url.lower()
    host = _extract_host(url)
    if is_amazon_music_url(url):
        res = await _resolve_amazon_music(url, max_tracks)
    elif _host_matches(host, ("deezer.com",)):
        res = await _resolve_deezer(url, max_tracks, user_country=user_country)
    elif _host_matches(host, ("music.apple.com", "itunes.apple.com")):
        res = await _resolve_apple_music(url, max_tracks, user_country=user_country)
    else:
        res = []
        if not any(k in low for k in ("/playlist", "/album", "/featured", "/user-playlists")):
            od = await resolve_odesli_track(url, user_country=user_country)
            if od and (od.get("direct_yt_url") or od.get("title")):
                res = [od]
        if not res:
            res = await _resolve_generic_html(url, max_tracks)
    if res:
        _store_cache(key, res)
    return res
