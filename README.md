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

A self hosted web UI for yt-dlp. Paste a Source Link, check how each Item will be tagged and named, then watch the Queue and History. See `CONTEXT.md` for the terms and `docs/adr` for the design decisions.

### Run with Docker

```sh
mkdir -p downloads data && docker compose up -d --build
```

This starts the app on `127.0.0.1:8000` and a [bgutil PO token provider](https://github.com/Brainicism/bgutil-ytdlp-pot-provider) beside it. yt-dlp asks the provider for a YouTube PO token whenever the client it uses needs one. Files land in `./downloads` owned by your user (UID and GID default to 1000), and History lives in `./data`. The volumes carry the `:Z` label that SELinux hosts such as Fedora need.

To run the app container alone, start the provider with `docker run -d --init -p 127.0.0.1:4416:4416 brainicism/bgutil-ytdlp-pot-provider:2.0.2` and set `POT_PROVIDER_URL` if it is not on `http://127.0.0.1:4416`.

There is no login, so keep it on a private network such as Tailscale.

### Develop

```sh
cd backend && uv run pytest && POT_PROVIDER_URL=http://127.0.0.1:4416 DOWNLOAD_ROOT=../downloads DATA_DIR=../data uv run webytdlp
cd frontend && npm install && npm test && npm run dev
```

The Vite dev server proxies `/api` to the backend on port 8000. `npm run build` writes `frontend/dist`, which the backend serves when it exists.
