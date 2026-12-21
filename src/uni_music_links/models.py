"""Typed data models returned by uni-music-links."""
from dataclasses import dataclass, field


@dataclass(slots=True)
class TrackInfo:
    """Normalized track metadata resolved from any supported streaming platform."""

    title: str
    artist: str = "Unknown Artist"
    duration_ms: int = 0
    url: str = ""
    thumbnail: str = ""
    platform: str = "generic"
    direct_yt_url: str = ""

    @property
    def duration_seconds(self) -> float:
        return self.duration_ms / 1000.0 if self.duration_ms else 0.0

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "artist": self.artist,
            "duration_ms": self.duration_ms,
            "url": self.url,
            "thumbnail": self.thumbnail,
            "platform": self.platform,
            "direct_yt_url": self.direct_yt_url,
        }


@dataclass(slots=True)
class CollectionResult:
    """Resolved track, album, or playlist payload."""

    platform: str
    kind: str
    source_url: str
    tracks: list[TrackInfo] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.tracks)
