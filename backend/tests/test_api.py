from __future__ import annotations

import asyncio
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BACKEND_DIR.parent / "frontend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from download_manager import QueueManager  # noqa: E402
from server import create_app  # noqa: E402


class SyncASGIClient:
    """Thin synchronous wrapper around httpx.ASGITransport for FastAPI apps."""

    def __init__(self, app):
        self._app = app

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async def _send() -> httpx.Response:
            transport = httpx.ASGITransport(app=self._app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(_send())

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def put(self, url: str, **kwargs) -> httpx.Response:
        return self.request("PUT", url, **kwargs)

    def delete(self, url: str, **kwargs) -> httpx.Response:
        return self.request("DELETE", url, **kwargs)


AppClient = SyncASGIClient


def wait_until(predicate, timeout: float = 3.0, interval: float = 0.02) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError("Condition was not met before timeout")


def test_history_search_play_and_open_folder(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    downloads_dir.mkdir()

    video_file = downloads_dir / "Lofi Study Beats.mp4"
    video_file.write_bytes(b"fake-mp4-data")
    audio_file = downloads_dir / "Synthwave Night Drive.mp3"
    audio_file.write_bytes(b"fake-mp3-data")
    # Partial file must be ignored by history sync
    (downloads_dir / "Incomplete Video.mp4.part").write_bytes(b"partial")

    opened_paths: list[Path] = []
    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda p: opened_paths.append(p),
        start_worker=False,
        fetch_metadata_async=False,
    )
    app = create_app(manager)
    client = AppClient(app)

    # Full history lists both media files and ignores .part file
    res = client.get("/api/history")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2
    titles = {item["title"]: item for item in body["items"]}
    assert "Lofi Study Beats" in titles
    assert "Synthwave Night Drive" in titles
    assert titles["Lofi Study Beats"]["media_type"] == "video"
    assert titles["Synthwave Night Drive"]["media_type"] == "audio"

    # Search by video title (case-insensitive substring)
    search_res = client.get("/api/history", params={"q": "LOFI"})
    assert search_res.status_code == 200
    search_body = search_res.json()
    assert search_body["total"] == 2
    assert [item["title"] for item in search_body["items"]] == ["Lofi Study Beats"]

    # Non-matching search
    empty_res = client.get("/api/history", params={"q": "nonexistent"})
    assert empty_res.status_code == 200
    assert empty_res.json()["items"] == []
    assert empty_res.json()["total"] == 2

    # Clicking history item plays video and audio files in OS default player
    video_id = titles["Lofi Study Beats"]["id"]
    audio_id = titles["Synthwave Night Drive"]["id"]

    play_video = client.post(f"/api/history/{video_id}/play")
    assert play_video.status_code == 200
    assert opened_paths[-1] == video_file.resolve()

    play_audio = client.post(f"/api/history/{audio_id}/play")
    assert play_audio.status_code == 200
    assert opened_paths[-1] == audio_file.resolve()

    # Open history folder in explorer
    open_folder = client.post("/api/history/open-folder")
    assert open_folder.status_code == 200
    assert opened_paths[-1] == downloads_dir.resolve()

    # Missing file returns 404
    audio_file.unlink()
    missing_res = client.post(f"/api/history/{audio_id}/play")
    assert missing_res.status_code == 404


def test_history_play_blocks_path_traversal(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    downloads_dir.mkdir()
    outside_file = tmp_path / "secret.mp4"
    outside_file.write_bytes(b"secret")

    opened_paths: list[Path] = []
    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda p: opened_paths.append(p),
        start_worker=False,
        fetch_metadata_async=False,
    )
    # Inject a forged history entry pointing outside downloads_dir
    manager._history.append(
        {
            "id": "forged123",
            "title": "Secret",
            "file_path": str(outside_file),
            "filename": "secret.mp4",
            "media_type": "video",
            "downloaded_at": "2026-11-30T00:00:00+00:00",
        }
    )
    app = create_app(manager)
    client = AppClient(app)

    res = client.post("/api/history/forged123/play")
    assert res.status_code == 403
    assert opened_paths == []


def test_cancel_all_directly_clears_active_and_queued_items(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    started = threading.Event()

    def slow_download(item, on_progress, check_control):
        part_file = downloads_dir / f"{item['id']}.mp4.part"
        part_file.write_bytes(b"partial-bytes")
        on_progress(
            {
                "status": "downloading",
                "downloaded_bytes": 50,
                "total_bytes": 100,
                "tmpfilename": str(part_file),
                "filename": str(downloads_dir / f"{item['id']}.mp4"),
            }
        )
        started.set()
        while True:
            check_control()
            time.sleep(0.01)

    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda _p: None,
        download_fn=slow_download,
        fetch_metadata_async=False,
    )
    app = create_app(manager)
    client = AppClient(app)

    try:
        r1 = client.post(
            "/api/queue",
            json={"url": "https://www.youtube.com/watch?v=abc11111111", "title": "Video One"},
        )
        r2 = client.post(
            "/api/queue",
            json={"url": "https://www.youtube.com/watch?v=def22222222", "title": "Video Two"},
        )
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert started.wait(timeout=2.0)

        cancel_res = client.post("/api/queue/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json() == {"paused": False, "items": []}

        # Ensure nothing reappears and temp file is cleaned up
        wait_until(lambda: not list(downloads_dir.glob("*.part")))
        assert client.get("/api/queue").json() == {"paused": False, "items": []}
        assert client.get("/api/history").json()["items"] == []
    finally:
        manager.shutdown()


def test_pause_all_then_cancel_all_removes_all_queued_elements(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    downloads_dir.mkdir()
    # Pre-existing completed file must stay intact in history after Cancel All
    existing_file = downloads_dir / "Already Finished.mp4"
    existing_file.write_bytes(b"existing")

    started = threading.Event()
    paused_hit = threading.Event()

    def slow_download(item, on_progress, check_control):
        on_progress({"status": "downloading", "downloaded_bytes": 40, "total_bytes": 100})
        started.set()
        try:
            while True:
                check_control()
                time.sleep(0.01)
        except Exception:
            paused_hit.set()
            raise

    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda _p: None,
        download_fn=slow_download,
        fetch_metadata_async=False,
    )
    app = create_app(manager)
    client = AppClient(app)

    try:
        client.post(
            "/api/queue",
            json={"url": "https://www.youtube.com/watch?v=aaa11111111", "title": "First Queued"},
        )
        client.post(
            "/api/queue",
            json={"url": "https://www.youtube.com/watch?v=bbb22222222", "title": "Second Queued"},
        )
        assert started.wait(timeout=2.0)

        # Hit Pause All
        pause_res = client.post("/api/queue/pause")
        assert pause_res.status_code == 200
        pause_state = pause_res.json()
        assert pause_state["paused"] is True
        assert len(pause_state["items"]) == 2
        assert all(item["status"] == "paused" for item in pause_state["items"])
        assert paused_hit.wait(timeout=2.0)

        # Now hit Cancel All while paused -> all queued elements must go away!
        cancel_res = client.post("/api/queue/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json() == {"paused": False, "items": []}

        # Re-check queue stays empty and prior history remains untouched
        time.sleep(0.1)
        assert client.get("/api/queue").json() == {"paused": False, "items": []}
        history = client.get("/api/history").json()
        assert [item["title"] for item in history["items"]] == ["Already Finished"]
    finally:
        manager.shutdown()


def test_pause_all_then_resume_all_completes_into_history(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"
    first_attempt_started = threading.Event()
    attempt_counts: dict[str, int] = {}

    def resumable_download(item, on_progress, check_control):
        item_id = item["id"]
        attempt_counts[item_id] = attempt_counts.get(item_id, 0) + 1
        on_progress({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
        if attempt_counts[item_id] == 1 and item["title"] == "Resumable Video":
            first_attempt_started.set()
            while True:
                check_control()
                time.sleep(0.01)

        out_path = downloads_dir / f"{item['title']}.mp4"
        out_path.write_bytes(b"completed-video-data")
        on_progress({"status": "finished", "downloaded_bytes": 100, "total_bytes": 100})
        return {
            "title": item["title"],
            "uploader": "Test Channel",
            "duration": 125,
            "thumbnail": None,
            "media_type": item["media_type"],
            "file_path": str(out_path),
        }

    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda _p: None,
        download_fn=resumable_download,
        fetch_metadata_async=False,
    )
    app = create_app(manager)
    client = AppClient(app)

    try:
        client.post(
            "/api/queue",
            json={"url": "https://www.youtube.com/watch?v=res11111111", "title": "Resumable Video"},
        )
        client.post(
            "/api/queue",
            json={"url": "https://www.youtube.com/watch?v=res22222222", "title": "Second Video"},
        )
        assert first_attempt_started.wait(timeout=2.0)

        pause_res = client.post("/api/queue/pause")
        assert pause_res.json()["paused"] is True
        assert all(i["status"] == "paused" for i in pause_res.json()["items"])

        resume_res = client.post("/api/queue/resume")
        assert resume_res.json()["paused"] is False

        wait_until(lambda: len(client.get("/api/queue").json()["items"]) == 0, timeout=3.0)
        history_titles = {item["title"] for item in client.get("/api/history").json()["items"]}
        assert history_titles == {"Resumable Video", "Second Video"}
    finally:
        manager.shutdown()


def test_validation_and_settings_and_frontend_pages(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    alt_dir = tmp_path / "custom_history_dir"
    data_dir = tmp_path / "data"

    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda _p: None,
        start_worker=False,
        fetch_metadata_async=False,
    )
    app = create_app(manager)
    client = AppClient(app)

    # Reject non-YouTube URL
    bad_res = client.post("/api/queue", json={"url": "https://example.com/video"})
    assert bad_res.status_code == 400

    # Settings update
    put_res = client.put("/api/settings", json={"downloads_dir": str(alt_dir)})
    assert put_res.status_code == 200
    assert Path(put_res.json()["downloads_dir"]) == alt_dir.resolve()
    assert alt_dir.is_dir()

    # Frontend pages served cleanly and contain required tabbed menu bar & controls
    index_html = client.get("/index.html").text
    assert 'role="tablist"' in index_html
    assert "Upload" in index_html and "Downloads" in index_html
    assert 'id="pause-all-btn"' in index_html
    assert 'id="cancel-all-btn"' in index_html
    assert 'id="open-history-folder-btn"' in index_html

    history_html = client.get("/history.html").text
    assert 'role="tablist"' in history_html
    assert 'id="history-search"' in history_html
    assert 'id="open-history-folder-btn"' in history_html
    assert "history-item-btn" in history_html

    downloads_html = client.get("/downloads.html").text
    assert 'role="tablist"' in downloads_html
    assert 'id="pause-all-btn"' in downloads_html
    assert 'id="cancel-all-btn"' in downloads_html
    assert 'id="open-history-folder-btn"' in downloads_html


def test_enqueue_while_paused_and_single_item_cancel(tmp_path: Path):
    downloads_dir = tmp_path / "downloads"
    data_dir = tmp_path / "data"

    manager = QueueManager(
        downloads_dir=downloads_dir,
        data_dir=data_dir,
        opener=lambda _p: None,
        start_worker=False,
        fetch_metadata_async=False,
    )
    app = create_app(manager)
    client = AppClient(app)

    # Pause first, then enqueue two items -> both enter as paused
    assert client.post("/api/queue/pause").json()["paused"] is True
    r1 = client.post(
        "/api/queue",
        json={"url": "https://youtu.be/item1111111", "title": "Paused One"},
    )
    r2 = client.post(
        "/api/queue",
        json={"url": "https://youtu.be/item2222222", "title": "Paused Two", "media_type": "audio"},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    item1_id = r1.json()["item"]["id"]
    state = client.get("/api/queue").json()
    assert state["paused"] is True
    assert [i["status"] for i in state["items"]] == ["paused", "paused"]

    # Cancel a single item leaves the other item intact
    del_res = client.delete(f"/api/queue/{item1_id}")
    assert del_res.status_code == 200
    assert [i["title"] for i in del_res.json()["items"]] == ["Paused Two"]

    # Cancel all removes remaining paused item and resets paused state
    cancel_res = client.post("/api/queue/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json() == {"paused": False, "items": []}
