from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

try:
    import yt_dlp
except ImportError:  # pragma: no cover - optional when running isolated unit tests
    yt_dlp = None  # type: ignore[assignment]

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS
IGNORED_SUFFIXES = {".part", ".ytdl", ".temp", ".tmp"}
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text).strip()


class DownloadPausedError(Exception):
    """Raised inside yt-dlp hooks to cleanly pause an active download."""


class DownloadCancelledError(Exception):
    """Raised inside yt-dlp hooks to cleanly cancel an active download."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_youtube_url(url: str) -> str:
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in ALLOWED_HOSTS:
        raise ValueError("Only YouTube URLs are supported")
    return cleaned


def detect_media_type(file_path: Path) -> str:
    return "audio" if file_path.suffix.lower() in AUDIO_EXTENSIONS else "video"


def open_path_in_os(target: Path) -> None:
    resolved = target.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Path does not exist: {resolved}")

    if sys.platform == "win32":
        os.startfile(str(resolved))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(resolved)])
    else:
        subprocess.Popen(["xdg-open", str(resolved)])


def _base_ydl_opts() -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "color": {"stdout": "no_color", "stderr": "no_color"},
        "remote_components": ["ejs:github"],
    }
    if shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}
    return opts


def extract_video_info(url: str) -> dict[str, Any]:
    cleaned_url = validate_youtube_url(url)
    if yt_dlp is None:
        raise RuntimeError("yt-dlp is not installed. Run pip install -r backend/requirements.txt.")
    with yt_dlp.YoutubeDL(_base_ydl_opts()) as ydl:
        info_dict = ydl.extract_info(cleaned_url, download=False)

    return {
        "url": cleaned_url,
        "title": info_dict.get("title"),
        "uploader": info_dict.get("uploader"),
        "duration": info_dict.get("duration"),
        "thumbnail": info_dict.get("thumbnail"),
    }


def _safe_unlink(path: Path) -> None:
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass


class QueueManager:
    """Thread-safe download queue and history manager."""

    def __init__(
        self,
        downloads_dir: Path | None = None,
        data_dir: Path | None = None,
        opener: Callable[[Path], None] | None = None,
        download_fn: Callable[[dict[str, Any], Callable[[dict[str, Any]], None], Callable[[], None]], dict[str, Any]] | None = None,
        info_fn: Callable[[str], dict[str, Any]] | None = None,
        start_worker: bool = True,
        fetch_metadata_async: bool = True,
    ) -> None:
        base_backend_dir = Path(__file__).resolve().parent
        self._data_dir = (data_dir or (base_backend_dir / "data")).resolve()
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._settings_path = self._data_dir / "settings.json"
        self._history_path = self._data_dir / "history.json"

        env_downloads_dir = os.environ.get("YTDLP_DOWNLOAD_DIR")
        if downloads_dir is not None:
            self._downloads_dir = Path(downloads_dir).resolve()
        elif env_downloads_dir:
            self._downloads_dir = Path(env_downloads_dir).expanduser().resolve()
        else:
            saved_dir = self._load_saved_downloads_dir()
            self._downloads_dir = (saved_dir or (base_backend_dir / "downloads")).resolve()
        self._downloads_dir.mkdir(parents=True, exist_ok=True)

        self._opener = opener or open_path_in_os
        self._download_fn = download_fn or self._default_download
        self._info_fn = info_fn or extract_video_info
        self._fetch_metadata_async = fetch_metadata_async

        self._lock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._queue: list[dict[str, Any]] = []
        self._paused: bool = False
        self._cancel_epoch: int = 0
        self._pause_epoch: int = 0
        self._active_item_id: str | None = None
        self._active_filenames: set[str] = set()
        self._cancelled_item_ids: set[str] = set()
        self._history: list[dict[str, Any]] = self._load_history()
        self._shutdown = False

        self._worker_thread: threading.Thread | None = None
        if start_worker:
            self._worker_thread = threading.Thread(
                target=self._worker_loop,
                name="ytdlp-queue-worker",
                daemon=True,
            )
            self._worker_thread.start()

    @property
    def downloads_dir(self) -> Path:
        with self._lock:
            return self._downloads_dir

    def shutdown(self) -> None:
        with self._condition:
            self._shutdown = True
            self._cancel_epoch += 1
            self._condition.notify_all()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=3)

    # ------------------------------------------------------------------
    # Settings & persistence helpers
    # ------------------------------------------------------------------

    def _load_saved_downloads_dir(self) -> Path | None:
        if not self._settings_path.is_file():
            return None
        try:
            data = json.loads(self._settings_path.read_text(encoding="utf-8"))
            raw = data.get("downloads_dir")
            if isinstance(raw, str) and raw.strip():
                return Path(raw).expanduser().resolve()
        except (OSError, json.JSONDecodeError):
            return None
        return None

    def _save_settings(self) -> None:
        payload = {"downloads_dir": str(self._downloads_dir)}
        self._settings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            return {"downloads_dir": str(self._downloads_dir)}

    def update_settings(self, downloads_dir: str) -> dict[str, Any]:
        cleaned = (downloads_dir or "").strip()
        if not cleaned:
            raise ValueError("Downloads folder path cannot be empty")
        new_dir = Path(cleaned).expanduser().resolve()
        new_dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._downloads_dir = new_dir
            self._save_settings()
            return {"downloads_dir": str(self._downloads_dir)}

    def _load_history(self) -> list[dict[str, Any]]:
        if not self._history_path.is_file():
            return []
        try:
            data = json.loads(self._history_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError):
            return []
        return []

    def _save_history(self) -> None:
        self._history_path.write_text(json.dumps(self._history, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------
    # Queue operations
    # ------------------------------------------------------------------

    def get_queue_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "paused": self._paused,
                "items": [dict(item) for item in self._queue],
            }

    def enqueue(
        self,
        url: str,
        media_type: str = "video",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        cleaned_url = validate_youtube_url(url)
        normalized_media_type = (media_type or "video").strip().lower()
        if normalized_media_type not in {"video", "audio"}:
            raise ValueError("media_type must be 'video' or 'audio'")

        meta = metadata or {}
        item_id = uuid.uuid4().hex[:12]

        with self._condition:
            item: dict[str, Any] = {
                "id": item_id,
                "url": cleaned_url,
                "media_type": normalized_media_type,
                "title": meta.get("title") or cleaned_url,
                "uploader": meta.get("uploader"),
                "duration": meta.get("duration"),
                "thumbnail": meta.get("thumbnail"),
                "status": "paused" if self._paused else "queued",
                "progress": 0.0,
                "downloaded_bytes": 0,
                "total_bytes": None,
                "speed": None,
                "eta": None,
                "error": None,
                "created_at": utc_now_iso(),
            }
            self._queue.append(item)
            snapshot = dict(item)
            self._condition.notify_all()

        if self._fetch_metadata_async and not meta.get("title"):
            threading.Thread(
                target=self._populate_metadata,
                args=(item_id, cleaned_url),
                name=f"ytdlp-meta-{item_id}",
                daemon=True,
            ).start()

        return snapshot

    def _populate_metadata(self, item_id: str, url: str) -> None:
        try:
            info = self._info_fn(url)
        except Exception:
            return

        with self._lock:
            if item_id in self._cancelled_item_ids:
                return
            for item in self._queue:
                if item["id"] == item_id:
                    if info.get("title"):
                        item["title"] = info["title"]
                    if info.get("uploader") is not None:
                        item["uploader"] = info["uploader"]
                    if info.get("duration") is not None:
                        item["duration"] = info["duration"]
                    if info.get("thumbnail"):
                        item["thumbnail"] = info["thumbnail"]
                    break

    def pause_all(self) -> dict[str, Any]:
        with self._condition:
            self._paused = True
            self._pause_epoch += 1
            for item in self._queue:
                if item["status"] in {"queued", "downloading"}:
                    item["status"] = "paused"
                    item["speed"] = None
                    item["eta"] = None
            self._condition.notify_all()
            return self.get_queue_state()

    def resume_all(self) -> dict[str, Any]:
        with self._condition:
            self._paused = False
            for item in self._queue:
                if item["status"] == "paused":
                    item["status"] = "queued"
            self._condition.notify_all()
            return self.get_queue_state()

    def cancel_all(self) -> dict[str, Any]:
        with self._condition:
            self._cancel_epoch += 1
            self._paused = False
            for item in self._queue:
                self._cancelled_item_ids.add(item["id"])
            if self._active_item_id:
                self._cancelled_item_ids.add(self._active_item_id)
            self._queue.clear()
            self._condition.notify_all()
            return self.get_queue_state()

    def cancel_item(self, item_id: str) -> dict[str, Any]:
        with self._condition:
            found = False
            remaining: list[dict[str, Any]] = []
            for item in self._queue:
                if item["id"] == item_id:
                    found = True
                    self._cancelled_item_ids.add(item_id)
                else:
                    remaining.append(item)
            if not found:
                raise KeyError(f"Queue item not found: {item_id}")
            self._queue = remaining
            if not self._queue:
                self._paused = False
            self._condition.notify_all()
            return self.get_queue_state()

    # ------------------------------------------------------------------
    # Worker & yt-dlp download execution
    # ------------------------------------------------------------------

    def _find_next_queued_item_locked(self) -> dict[str, Any] | None:
        if self._paused:
            return None
        for item in self._queue:
            if item["status"] == "queued":
                return item
        return None

    def _worker_loop(self) -> None:
        while True:
            with self._condition:
                while not self._shutdown:
                    next_item = self._find_next_queued_item_locked()
                    if next_item is not None:
                        break
                    self._condition.wait(timeout=0.5)

                if self._shutdown:
                    return

                item = next_item
                assert item is not None
                item_id = item["id"]
                cancel_epoch = self._cancel_epoch
                pause_epoch = self._pause_epoch
                item["status"] = "downloading"
                item["error"] = None
                self._active_item_id = item_id
                item_snapshot = dict(item)

            tracked_temp_files: set[Path] = set()
            final_file_candidates: set[Path] = set()

            def check_control() -> None:
                with self._lock:
                    if (
                        self._shutdown
                        or self._cancel_epoch != cancel_epoch
                        or item_id in self._cancelled_item_ids
                    ):
                        raise DownloadCancelledError()
                    if self._paused or self._pause_epoch != pause_epoch:
                        raise DownloadPausedError()

            def on_progress(progress_data: dict[str, Any]) -> None:
                check_control()
                tmp_name = progress_data.get("tmpfilename")
                file_name = progress_data.get("filename")
                if tmp_name:
                    tracked_temp_files.add(Path(tmp_name))
                if file_name:
                    file_path = Path(file_name)
                    final_file_candidates.add(file_path)
                    tracked_temp_files.add(Path(f"{file_name}.part"))
                    tracked_temp_files.add(Path(f"{file_name}.ytdl"))
                    with self._lock:
                        self._active_filenames.add(file_path.name)

                downloaded = progress_data.get("downloaded_bytes") or 0
                total = progress_data.get("total_bytes") or progress_data.get("total_bytes_estimate")
                percent = progress_data.get("progress")
                if percent is None:
                    if total and total > 0:
                        percent = min(100.0, round((downloaded / total) * 100.0, 1))
                    elif progress_data.get("status") == "finished":
                        percent = 100.0

                with self._lock:
                    for q_item in self._queue:
                        if q_item["id"] == item_id:
                            q_item["downloaded_bytes"] = downloaded
                            q_item["total_bytes"] = total
                            if percent is not None:
                                q_item["progress"] = float(percent)
                            q_item["speed"] = progress_data.get("speed")
                            q_item["eta"] = progress_data.get("eta")
                            break

            try:
                check_control()
                result = self._download_fn(item_snapshot, on_progress, check_control)
                check_control()
            except DownloadPausedError:
                with self._lock:
                    self._active_item_id = None
                    self._active_filenames.clear()
                    if self._cancel_epoch == cancel_epoch and item_id not in self._cancelled_item_ids:
                        for q_item in self._queue:
                            if q_item["id"] == item_id:
                                q_item["status"] = "paused" if self._paused else "queued"
                                q_item["speed"] = None
                                q_item["eta"] = None
                                break
                    else:
                        self._cleanup_cancelled_files(tracked_temp_files, final_file_candidates)
                continue
            except DownloadCancelledError:
                with self._lock:
                    self._active_item_id = None
                    self._active_filenames.clear()
                    self._queue = [q for q in self._queue if q["id"] != item_id]
                self._cleanup_cancelled_files(tracked_temp_files, final_file_candidates)
                continue
            except Exception as exc:
                with self._lock:
                    self._active_item_id = None
                    self._active_filenames.clear()
                    if self._cancel_epoch == cancel_epoch and item_id not in self._cancelled_item_ids:
                        for q_item in self._queue:
                            if q_item["id"] == item_id:
                                q_item["status"] = "failed"
                                q_item["error"] = strip_ansi(str(exc))
                                q_item["speed"] = None
                                q_item["eta"] = None
                                break
                continue

            # Download finished successfully
            file_path = Path(result["file_path"]).resolve()
            with self._lock:
                self._active_item_id = None
                self._active_filenames.clear()
                if self._cancel_epoch != cancel_epoch or item_id in self._cancelled_item_ids:
                    _safe_unlink(file_path)
                    self._cleanup_cancelled_files(tracked_temp_files, final_file_candidates)
                    continue

                self._queue = [q for q in self._queue if q["id"] != item_id]
                self._record_history_locked(
                    title=result.get("title") or item_snapshot["title"] or file_path.stem,
                    url=item_snapshot["url"],
                    uploader=result.get("uploader") or item_snapshot.get("uploader"),
                    duration=result.get("duration") if result.get("duration") is not None else item_snapshot.get("duration"),
                    thumbnail=result.get("thumbnail") or item_snapshot.get("thumbnail"),
                    media_type=result.get("media_type") or item_snapshot["media_type"] or detect_media_type(file_path),
                    file_path=file_path,
                )

    def _cleanup_cancelled_files(self, temp_files: set[Path], candidate_files: set[Path]) -> None:
        for temp_path in temp_files:
            _safe_unlink(temp_path)
        for cand in candidate_files:
            if cand.suffix.lower() in IGNORED_SUFFIXES:
                _safe_unlink(cand)

    def _default_download(
        self,
        item: dict[str, Any],
        on_progress: Callable[[dict[str, Any]], None],
        check_control: Callable[[], None],
    ) -> dict[str, Any]:
        if yt_dlp is None:
            raise RuntimeError("yt-dlp is not installed. Run pip install -r backend/requirements.txt.")
        downloads_dir = self.downloads_dir
        downloads_dir.mkdir(parents=True, exist_ok=True)
        has_ffmpeg = shutil.which("ffmpeg") is not None
        media_type = item.get("media_type", "video")

        def progress_hook(data: dict[str, Any]) -> None:
            on_progress(data)

        def postprocessor_hook(_data: dict[str, Any]) -> None:
            check_control()

        ydl_opts: dict[str, Any] = {
            **_base_ydl_opts(),
            "continuedl": True,
            "outtmpl": str(downloads_dir / "%(title)s [%(id)s].%(ext)s"),
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
        }

        if media_type == "audio":
            if has_ffmpeg:
                ydl_opts["format"] = "bestaudio/best"
                ydl_opts["postprocessors"] = [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }
                ]
            else:
                ydl_opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        else:
            if has_ffmpeg:
                ydl_opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                ydl_opts["merge_output_format"] = "mp4"
            else:
                ydl_opts["format"] = "best[ext=mp4]/best/bestvideo[ext=mp4]/bestvideo"

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info_dict = ydl.extract_info(item["url"], download=True)
            check_control()
            filepath = self._resolve_downloaded_filepath(ydl, info_dict, media_type, has_ffmpeg)

        return {
            "title": info_dict.get("title") or filepath.stem,
            "uploader": info_dict.get("uploader"),
            "duration": info_dict.get("duration"),
            "thumbnail": info_dict.get("thumbnail"),
            "media_type": media_type,
            "file_path": str(filepath),
        }

    def _resolve_downloaded_filepath(
        self,
        ydl: yt_dlp.YoutubeDL,
        info_dict: dict[str, Any],
        media_type: str,
        has_ffmpeg: bool,
    ) -> Path:
        requested = info_dict.get("requested_downloads") or []
        for entry in requested:
            candidate = entry.get("filepath") or entry.get("_filename")
            if candidate and Path(candidate).is_file():
                return Path(candidate).resolve()

        prepared = Path(ydl.prepare_filename(info_dict))
        if media_type == "audio" and has_ffmpeg:
            mp3_candidate = prepared.with_suffix(".mp3")
            if mp3_candidate.is_file():
                return mp3_candidate.resolve()
        if media_type == "video" and has_ffmpeg:
            mp4_candidate = prepared.with_suffix(".mp4")
            if mp4_candidate.is_file():
                return mp4_candidate.resolve()
        if prepared.is_file():
            return prepared.resolve()

        # Fallback: look for any file matching the video id in downloads_dir
        video_id = info_dict.get("id")
        if video_id:
            for existing in self.downloads_dir.iterdir():
                if existing.is_file() and f"[{video_id}]" in existing.name and existing.suffix.lower() in MEDIA_EXTENSIONS:
                    return existing.resolve()

        return prepared.resolve()

    # ------------------------------------------------------------------
    # History operations
    # ------------------------------------------------------------------

    def _record_history_locked(
        self,
        *,
        title: str,
        url: str | None,
        uploader: str | None,
        duration: int | float | None,
        thumbnail: str | None,
        media_type: str,
        file_path: Path,
    ) -> dict[str, Any]:
        resolved = file_path.resolve()
        file_size = resolved.stat().st_size if resolved.is_file() else None
        record: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "title": title,
            "url": url,
            "uploader": uploader,
            "duration": duration,
            "thumbnail": thumbnail,
            "media_type": media_type,
            "file_path": str(resolved),
            "filename": resolved.name,
            "file_size": file_size,
            "downloaded_at": utc_now_iso(),
        }
        # Replace any older entry pointing to the exact same file path so duplicates don't pile up
        normalized_target = os.path.normcase(str(resolved))
        self._history = [
            entry
            for entry in self._history
            if os.path.normcase(str(Path(entry.get("file_path", "")))) != normalized_target
        ]
        self._history.insert(0, record)
        self._save_history()
        return record

    def _sync_history_with_folder_locked(self) -> None:
        self._downloads_dir.mkdir(parents=True, exist_ok=True)
        known_paths = {
            os.path.normcase(str(Path(entry.get("file_path", "")).resolve()))
            for entry in self._history
            if entry.get("file_path")
        }

        added = False
        for path in self._downloads_dir.iterdir():
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix in IGNORED_SUFFIXES or suffix not in MEDIA_EXTENSIONS:
                continue
            if path.name in self._active_filenames:
                continue
            resolved = path.resolve()
            norm = os.path.normcase(str(resolved))
            if norm in known_paths:
                continue

            stat = resolved.stat()
            mtime_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
            self._history.append(
                {
                    "id": uuid.uuid4().hex[:12],
                    "title": resolved.stem,
                    "url": None,
                    "uploader": None,
                    "duration": None,
                    "thumbnail": None,
                    "media_type": detect_media_type(resolved),
                    "file_path": str(resolved),
                    "filename": resolved.name,
                    "file_size": stat.st_size,
                    "downloaded_at": mtime_iso,
                }
            )
            known_paths.add(norm)
            added = True

        if added:
            self._history.sort(key=lambda item: item.get("downloaded_at") or "", reverse=True)
            self._save_history()

    def get_history(self, query: str = "") -> dict[str, Any]:
        cleaned_query = (query or "").strip().lower()
        with self._lock:
            self._sync_history_with_folder_locked()
            enriched: list[dict[str, Any]] = []
            for entry in self._history:
                item = dict(entry)
                raw_path = item.get("file_path")
                path = Path(raw_path) if raw_path else None
                exists = bool(path and path.is_file())
                item["file_exists"] = exists
                if exists and path is not None:
                    try:
                        item["file_size"] = path.stat().st_size
                    except OSError:
                        pass
                enriched.append(item)

            enriched.sort(key=lambda item: item.get("downloaded_at") or "", reverse=True)
            total = len(enriched)

            if cleaned_query:
                filtered = [
                    item
                    for item in enriched
                    if cleaned_query in (item.get("title") or "").lower()
                ]
            else:
                filtered = enriched

            return {
                "folder": str(self._downloads_dir),
                "total": total,
                "items": filtered,
            }

    def play_history_item(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            self._sync_history_with_folder_locked()
            target_entry = next((e for e in self._history if e.get("id") == item_id), None)
            if target_entry is None:
                raise KeyError(f"History item not found: {item_id}")

            file_path = Path(target_entry["file_path"]).resolve()
            downloads_root = self._downloads_dir.resolve()
            if not file_path.is_relative_to(downloads_root):
                raise PermissionError("Refusing to open a file outside the downloads folder")
            if not file_path.is_file():
                raise FileNotFoundError(f"File not found on disk: {file_path.name}")

            title = target_entry.get("title") or file_path.name

        self._opener(file_path)
        return {
            "status": "opened",
            "id": item_id,
            "title": title,
            "file_path": str(file_path),
        }

    def open_history_folder(self) -> dict[str, Any]:
        with self._lock:
            folder = self._downloads_dir
            folder.mkdir(parents=True, exist_ok=True)
        self._opener(folder)
        return {
            "status": "opened",
            "folder": str(folder),
        }
