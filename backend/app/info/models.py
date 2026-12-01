from urllib.parse import urlparse

from pydantic import BaseModel, field_validator

ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}


def is_youtube_url(url: str) -> bool:
    return urlparse(url).hostname in ALLOWED_HOSTS


class VideoInfo(BaseModel):
    url: str
    title: str | None = None
    uploader: str | None = None
    duration: int | None = None
    thumbnail: str | None = None

    @field_validator("url")
    @classmethod
    def must_be_youtube(cls, value: str) -> str:
        if not is_youtube_url(value):
            raise ValueError("Only YouTube URLs are supported")
        return value
