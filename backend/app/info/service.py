import yt_dlp

from app.info.models import VideoInfo


class LookupFailed(Exception):
    pass


def fetch_info(url: str) -> VideoInfo:
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True}) as ytdl:
            data = ytdl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as error:
        raise LookupFailed(str(error)) from error

    duration = data.get("duration")
    return VideoInfo(
        url=url,
        title=data.get("title"),
        uploader=data.get("uploader"),
        duration=int(duration) if duration else None,
        thumbnail=data.get("thumbnail"),
    )
