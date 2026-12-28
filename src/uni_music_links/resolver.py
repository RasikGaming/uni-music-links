"""High-level async resolver unifying Spotify, Amazon Music, Apple, Deezer, JioSaavn, Tidal, and Odesli."""
import asyncio

from .models import CollectionResult, TrackInfo
from .spotify import close_spotify_session, is_spotify_url, parse_spotify_url, resolve_spotify_link
from .universal import (
    close_universal_session,
    _extract_host,
    _host_matches,
    expand_url,
    is_amazon_music_url,
    is_native_audio_url,
    is_shortlink,
    is_universal_music_url,
    is_url,
    is_yt_playlist_url,
    resolve_odesli_track,
    resolve_universal_link,
)


def is_supported_music_url(url: str) -> bool:
    """Return True if url is a recognized streaming platform link or short share link."""
    return is_url(url) and (is_shortlink(url) or is_spotify_url(url) or is_universal_music_url(url) or is_yt_playlist_url(url))


def _detect_platform(url: str) -> str:
    if is_spotify_url(url):
        return "spotify"
    host = _extract_host(url)
    if is_amazon_music_url(url):
        return "amazon_music"
    if _host_matches(host, ("music.apple.com", "itunes.apple.com")):
        return "apple_music"
    if _host_matches(host, ("deezer.com",)):
        return "deezer"
    if _host_matches(host, ("tidal.com",)):
        return "tidal"
    if _host_matches(host, ("jiosaavn.com", "saavn.com")):
        return "jiosaavn"
    if _host_matches(host, ("gaana.com",)):
        return "gaana"
    if _host_matches(host, ("wynk.in",)):
        return "wynk"
    if is_yt_playlist_url(url):
        return "youtube"
    if is_native_audio_url(url):
        return "native"
    return "generic"


def _infer_kind(url: str, count: int) -> str:
    low = url.lower()
    if "playlist" in low or "user-playlists" in low:
        return "playlist"
    if "/album/" in low or "/albums/" in low:
        return "album" if count != 1 or "?i=" not in low else "track"
    return "playlist" if count > 1 else "track"


async def resolve_link(
    url: str,
    *,
    max_tracks: int = 100,
    user_country: str = "US",
    spotify_client_id: str | None = None,
    spotify_client_secret: str | None = None,
) -> CollectionResult:
    """Resolve any supported music URL into a normalized CollectionResult."""
    raw = (url or "").strip()
    if not raw or not is_url(raw):
        return CollectionResult(platform="unknown", kind="track", source_url=raw, tracks=[])

    expanded = await expand_url(raw) if is_shortlink(raw) else raw
    platform = _detect_platform(expanded)

    if is_spotify_url(expanded):
        kind, _sid = parse_spotify_url(expanded)
        if kind == "track":
            od, sp_list = await asyncio.gather(
                resolve_odesli_track(expanded, user_country=user_country),
                resolve_spotify_link(expanded, max_tracks=1, client_id=spotify_client_id, client_secret=spotify_client_secret),
            )
            meta = sp_list[0] if sp_list else (od or {})
            if not meta:
                return CollectionResult(platform="spotify", kind="track", source_url=expanded, tracks=[])
            return CollectionResult(
                platform="spotify",
                kind="track",
                source_url=expanded,
                tracks=[TrackInfo(
                    title=meta.get("title", "Unknown Title"),
                    artist=meta.get("artist", "Unknown Artist"),
                    duration_ms=int(meta.get("duration_ms") or 0),
                    url=meta.get("url") or expanded,
                    thumbnail=meta.get("thumbnail") or ((od or {}).get("thumbnail") or ""),
                    platform="spotify",
                    direct_yt_url=(od or {}).get("direct_yt_url", ""),
                )],
            )
        rows = await resolve_spotify_link(expanded, max_tracks=max_tracks, client_id=spotify_client_id, client_secret=spotify_client_secret)
        return CollectionResult(
            platform="spotify",
            kind=kind or _infer_kind(expanded, len(rows)),
            source_url=expanded,
            tracks=[TrackInfo(title=r["title"], artist=r["artist"], duration_ms=int(r.get("duration_ms") or 0), url=r.get("url") or expanded, thumbnail=r.get("thumbnail", ""), platform="spotify") for r in rows if r.get("title")],
        )

    if is_yt_playlist_url(expanded):
        return CollectionResult(platform="youtube", kind="playlist", source_url=expanded, tracks=[])

    if is_universal_music_url(expanded):
        rows = await resolve_universal_link(expanded, max_tracks=max_tracks, user_country=user_country)
        return CollectionResult(
            platform=platform,
            kind=_infer_kind(expanded, len(rows)),
            source_url=expanded,
            tracks=[TrackInfo(
                title=r["title"],
                artist=r.get("artist") or "Unknown Artist",
                duration_ms=int(r.get("duration_ms") or 0),
                url=r.get("url") or expanded,
                thumbnail=r.get("thumbnail", ""),
                platform=platform,
                direct_yt_url=r.get("direct_yt_url", ""),
            ) for r in rows if r.get("title")],
        )

    return CollectionResult(platform=platform, kind="track", source_url=expanded, tracks=[])


async def close_sessions() -> None:
    """Close all persistent HTTP sessions opened by uni-music-links."""
    await close_spotify_session()
    await close_universal_session()
