"""uni-music-links - zero-key async music link resolver."""
from .models import CollectionResult, TrackInfo
from .resolver import close_sessions, is_supported_music_url, resolve_link
from .spotify import (
    close_spotify_session,
    extract_spotify_id,
    is_spotify_playlist_url,
    is_spotify_url,
    parse_spotify_url,
    resolve_spotify_link,
)
from .universal import (
    _AmazonEmbedParser,
    close_universal_session,
    expand_url,
    is_native_audio_url,
    is_shortlink,
    is_universal_music_url,
    is_url,
    is_yt_playlist_url,
    resolve_odesli_track,
    resolve_universal_link,
)

__version__ = "0.1.0"
__all__ = [
    "__version__",
    "TrackInfo",
    "CollectionResult",
    "resolve_link",
    "close_sessions",
    "is_supported_music_url",
    "is_spotify_url",
    "is_spotify_playlist_url",
    "parse_spotify_url",
    "extract_spotify_id",
    "resolve_spotify_link",
    "close_spotify_session",
    "is_url",
    "is_shortlink",
    "is_native_audio_url",
    "is_universal_music_url",
    "is_yt_playlist_url",
    "expand_url",
    "resolve_odesli_track",
    "resolve_universal_link",
    "close_universal_session",
    "_AmazonEmbedParser",
]
