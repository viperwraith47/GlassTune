# GlassTune

A bring-your-own-key YouTube player with an Ink Wash glass UI.

## Two ways to run

### 1. Static (no install) — most features work
Serve the folder over http and open it:

```bash
python3 -m http.server 8080
# then visit http://localhost:8080
```

Works: search, playback, playlists, import, local login, profile pic,
Smart Radio, Sleep Timer, Voice Search, PWA install.

> Don't open `index.html` as a `file://` — YouTube's player blocks that
> (error 153). Always use a local server.

### 2. Full backend — adds the features HTML can't do alone
Run the included Python server (standard library only, no `pip install`):

```bash
python3 server.py           # serves the app + API on http://localhost:8080
python3 server.py 9000      # custom port
```

This unlocks:

| Feature | Why it needs a server |
|---|---|
| **Cross-device sync** | Your queue, playlists, settings and photo are stored server-side and follow you on any device where you log in. |
| **Synced lyrics & karaoke** | Time-synced (LRC) lyrics from LRCLIB, fetched server-side. Open a track → tap the lyrics icon in Now Playing: the active line highlights and auto-scrolls, and you can tap any line to jump there. Falls back to plain text when no synced version exists. |
| **Collaborative queues** | Host a room, share the 6-char code; guests' queues follow the host in real time. |

Account data is saved to `data/accounts.json`. Collaborative rooms are
in-memory (cleared when the server restarts).

## Credits
Crafted by [ViperWraith@47](https://github.com/viperwraith47).
