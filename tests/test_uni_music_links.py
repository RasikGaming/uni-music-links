"""Offline unit tests for uni-music-links."""
from uni_music_links import (
    CollectionResult,
    TrackInfo,
    _AmazonEmbedParser,
    extract_spotify_id,
    is_native_audio_url,
    is_shortlink,
    is_spotify_playlist_url,
    is_spotify_url,
    is_supported_music_url,
    is_universal_music_url,
    is_yt_playlist_url,
    parse_spotify_url,
)
from uni_music_links.universal import _parse_iso_duration_ms


def test_spotify_parsing():
    u = "https://open.spotify.com/intl-en/track/0VjIjW4GlUZAMYd2vXMi3b?si=abc"
    assert is_spotify_url(u) is True
    assert is_spotify_playlist_url(u) is False
    assert parse_spotify_url(u) == ("track", "0VjIjW4GlUZAMYd2vXMi3b")
    assert extract_spotify_id("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M") == "37i9dQZF1DXcBWIGoYBM5M"
    assert is_spotify_playlist_url("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M") is True


def test_platform_detectors():
    assert is_shortlink("https://spotify.link/abc123") is True
    assert is_shortlink("https://music.amazon.in/user-playlists/xyz") is False
    assert is_universal_music_url("https://music.amazon.in/user-playlists/xyz") is True
    assert is_universal_music_url("https://www.youtube.com/watch?v=abc") is False
    assert is_native_audio_url("https://cdn.example.com/song.flac?sig=1") is True
    assert is_yt_playlist_url("https://www.youtube.com/playlist?list=PL12345") is True
    assert is_yt_playlist_url("https://www.youtube.com/watch?v=abc&list=RDabc") is False
    assert is_supported_music_url("https://music.apple.com/us/album/x/1?i=2") is True
    assert is_supported_music_url("just a search query") is False


def test_amazon_embed_parser():
    sample = (
        '<img class="albumArt" src="https://m.media-amazon.com/images/I/abc.jpg" />'
        '<div class="trackListTitle"><a href="?trackAsin=B0HM59VG7W">Flower In A Hurricane</a></div>'
        '<div class="trackListArtist"><a>Justice</a></div>'
        '<div class="trackListTitle"><a href="?trackAsin=B012345678">Starboy</a></div>'
        '<div class="trackListArtist"><a>The Weeknd</a></div>'
    )
    p = _AmazonEmbedParser()
    p.feed(sample)
    assert len(p.tracks) == 2
    assert p.tracks[0]["title"] == "Flower In A Hurricane"
    assert p.tracks[0]["artist"] == "Justice"
    assert p.tracks[0]["asin"] == "B0HM59VG7W"
    assert p.cover_art.endswith("abc.jpg")


def test_models_and_iso_duration():
    assert _parse_iso_duration_ms("PT3M45S") == 225000
    t = TrackInfo(title="Starboy", artist="The Weeknd", duration_ms=230000, platform="deezer")
    c = CollectionResult(platform="deezer", kind="track", source_url="https://deezer.com/track/1", tracks=[t])
    assert len(c) == 1 and t.duration_seconds == 230.0 and t.to_dict()["title"] == "Starboy"


def test_strict_url_host_matching():
    assert is_spotify_url("https://evil.com/?q=open.spotify.com") is False
    assert is_spotify_url("https://open.spotify.com.evil.com/track/123") is False
    assert is_spotify_url("javascript://open.spotify.com/track/123") is False
    assert is_universal_music_url("https://evil.com/?q=deezer.com/track/1") is False
    assert is_universal_music_url("https://evil-deezer.com/track/1") is False
    assert is_universal_music_url("https://evil.com/?q=music.amazon.in/albums/x") is False
    assert is_universal_music_url("https://music.amazon.in.evil.com/albums/x") is False
    assert is_yt_playlist_url("https://evil.com/?q=youtube.com/playlist?list=PL123") is False
    assert is_yt_playlist_url("https://evil-youtube.com/playlist?list=PL123") is False
    assert is_shortlink("https://evil.com/?q=spotify.link/abc") is False
    assert is_native_audio_url("https://evil.com/?q=youtube.com/watch?v=1") is False
    from uni_music_links.resolver import _detect_platform
    assert _detect_platform("https://evil.com/?q=music.apple.com") == "generic"
    assert _detect_platform("https://music.apple.com/us/album/x/1") == "apple_music"
    assert _detect_platform("https://music.amazon.co.uk/albums/B012345678") == "amazon_music"
