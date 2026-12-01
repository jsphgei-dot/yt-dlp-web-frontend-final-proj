from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    import yt_dlp
except ImportError:  # pragma: no cover
    yt_dlp = None  # type: ignore[assignment]

try:
    from download_manager import QueueManager, extract_video_info
except ImportError:
    from backend.download_manager import QueueManager, extract_video_info

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


class QueueCreateRequest(BaseModel):
    url: str
    media_type: Literal["video", "audio"] = "video"
    title: str | None = None
    uploader: str | None = None
    duration: int | float | None = None
    thumbnail: str | None = None


class SettingsUpdateRequest(BaseModel):
    downloads_dir: str


def create_app(queue_manager: QueueManager | None = None) -> FastAPI:
    holder: dict[str, QueueManager | None] = {"manager": queue_manager}

    def get_manager() -> QueueManager:
        if holder["manager"] is None:
            holder["manager"] = QueueManager()
            app.state.queue_manager = holder["manager"]
        return holder["manager"]

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        mgr = get_manager()
        try:
            yield
        finally:
            if queue_manager is None:
                mgr.shutdown()

    app = FastAPI(title="Web yt-dlp", lifespan=lifespan)
    app.state.queue_manager = queue_manager

    @app.get("/api/info")
    def info(url: str):
        try:
            return extract_video_info(url)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error))
        except RuntimeError as error:
            raise HTTPException(status_code=500, detail=str(error))
        except Exception as error:
            if yt_dlp is not None and isinstance(error, yt_dlp.utils.DownloadError):
                raise HTTPException(status_code=422, detail=str(error))
            raise

    @app.get("/api/queue")
    def get_queue():
        return get_manager().get_queue_state()

    @app.post("/api/queue", status_code=201)
    def add_to_queue(payload: QueueCreateRequest):
        metadata = {
            "title": payload.title,
            "uploader": payload.uploader,
            "duration": payload.duration,
            "thumbnail": payload.thumbnail,
        }
        try:
            item = get_manager().enqueue(
                url=payload.url,
                media_type=payload.media_type,
                metadata=metadata,
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error))
        return {"item": item, "queue": get_manager().get_queue_state()}

    @app.post("/api/queue/pause")
    def pause_queue():
        return get_manager().pause_all()

    @app.post("/api/queue/resume")
    def resume_queue():
        return get_manager().resume_all()

    @app.post("/api/queue/cancel")
    def cancel_queue():
        return get_manager().cancel_all()

    @app.delete("/api/queue/{item_id}")
    def cancel_queue_item(item_id: str):
        try:
            return get_manager().cancel_item(item_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error))

    @app.get("/api/history")
    def get_history(q: str = Query(default="", description="Filter history by video title")):
        return get_manager().get_history(query=q)

    @app.post("/api/history/open-folder")
    def open_history_folder():
        try:
            return get_manager().open_history_folder()
        except OSError as error:
            raise HTTPException(status_code=500, detail=f"Failed to open history folder: {error}")

    @app.post("/api/history/{item_id}/play")
    def play_history_item(item_id: str):
        try:
            return get_manager().play_history_item(item_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail=str(error))
        except PermissionError as error:
            raise HTTPException(status_code=403, detail=str(error))
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error))
        except OSError as error:
            raise HTTPException(status_code=500, detail=f"Failed to open media file: {error}")

    @app.get("/api/settings")
    def get_settings():
        return get_manager().get_settings()

    @app.put("/api/settings")
    def update_settings(payload: SettingsUpdateRequest):
        try:
            return get_manager().update_settings(payload.downloads_dir)
        except (ValueError, OSError) as error:
            raise HTTPException(status_code=400, detail=str(error))

    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")
    return app


app = create_app()
