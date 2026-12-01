# Submission

### Final Project Proposal

Team Members:

1. Joseph Geiger
2. Kristian Krattiger

Application Name: Web Yt-dlp

Application Description: Feature rich self hostable web ui for downloading youtube videos and music with controls for metadata parsing and formatting

### Major Features:

1. Download videos off youtube
2. Download music off youtube
3. Modify metadata
4. Select metadata to embed into music files
5. Queue and folder on host machine selection

### Planned pages/screens

1. Link input
2. File format chooser and metadata manipulator
3. Download progress page

## Web yt-dlp

A self hosted web UI for yt-dlp. Paste a link, pick audio or video and how the tags and folders should look, then watch the Queue and History. The whole app is four files: `server.py`, `index.html`, `app.js` and `style.css`.

### Run

```sh
npm start
```

This serves the app on `127.0.0.1:8000`. It needs Node 22 or newer, uv, git and ffmpeg. The first run also clones and builds the [bgutil PO token script](https://github.com/Brainicism/bgutil-ytdlp-pot-provider) into `~/bgutil-ytdlp-pot-provider`, which yt-dlp then runs with Node whenever YouTube needs a PO token.

Audio lands in `downloads/Music` and video in `downloads/Videos`. Set `DOWNLOAD_ROOT` to save somewhere else, for example `DOWNLOAD_ROOT=$HOME npm start` for `~/Music` and `~/Videos`. History is kept in `history.sqlite3`.

To send a link from somewhere else, open `http://127.0.0.1:8000/?url=<link>` and the link box is filled in for you.

There is no login, so keep it on a private network such as Tailscale.
