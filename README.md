# uni-music-links

**Zero-key async Python resolver for music links across major streaming platforms.** Built for Discord music bots (`discord.py`, `hikari`, `py-cord`, `wavelink`), Telegram bots, and audio APIs — **zero framework dependencies**.

[![PyPI](https://img.shields.io/pypi/v/uni-music-links.svg?cacheSeconds=300&v=1)](https://pypi.org/project/uni-music-links/)
[![CI](https://github.com/RasikGaming/uni-music-links/actions/workflows/ci.yml/badge.svg)](https://github.com/RasikGaming/uni-music-links/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](pyproject.toml)

## Supported Platforms
| Platform | Tracks | Albums | Playlists | API Key Needed? |
| :--- | :---: | :---: | :---: | :---: |
| **Spotify** *(+ `spotify.link` / `spoti.fi`)* | Yes | Yes | Yes | No (optional OAuth boost) |
| **Amazon Music** *(`/embed/` parser)* | Yes | Yes | Yes (incl. user playlists) | No (`[amazon]` extra recommended) |
| **Apple Music** *(iTunes Lookup + JSON-LD)* | Yes | Yes | Yes | No |
| **Deezer** *(Official Public API)* | Yes | Yes | Yes | No |
| **JioSaavn / Gaana / Wynk / Hungama** | Yes | Yes | Best-effort | No |
| **Tidal / Pandora / Audiomack / Shazam / Odesli** | Yes | Best-effort | Best-effort | No |
| **YouTube / YT Music Playlist Detector** | Helper | - | Detection | No |

## Install
~~~bash
pip install uni-music-links
pip install "uni-music-links[amazon]"   # adds curl-cffi for Amazon Music / Cloudflare HTML
~~~

## Quickstart
~~~python
import asyncio
from uni_music_links import close_sessions, resolve_link

async def main():
    try:
        res = await resolve_link("https://www.deezer.com/track/3135556")
        print(res.platform, res.kind)
        for track in res.tracks:
            print(track.title, "-", track.artist, track.duration_ms, track.direct_yt_url)
    finally:
        await close_sessions()

asyncio.run(main())
~~~

## License
MIT - free for open-source and commercial projects. Extracted from [SoundDeck](https://github.com/RasikGaming/sounddeck).
