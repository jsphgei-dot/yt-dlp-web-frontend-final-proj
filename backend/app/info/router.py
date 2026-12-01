from fastapi import APIRouter, HTTPException

from app.info import service
from app.info.models import VideoInfo, is_youtube_url

router = APIRouter(prefix="/api/info", tags=["info"])
