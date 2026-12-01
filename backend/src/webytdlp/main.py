"""HTTP API and static frontend"""

import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from webytdlp import argv as argv_rules
from webytdlp.db import Store
from webytdlp.probe import ProbeError, probe
from webytdlp.queue import Queue


class ProbeRequest(BaseModel):
    source: str


class ProbedItem(BaseModel):
    title: str
    uploader: str | None = None
    playlist_index: int | None = None
    playlist: str | None = None


class PreviewRequest(BaseModel):
    argv: list[str]
    items: list[ProbedItem]


class BatchRequest(BaseModel):
    source: str
    title: str
    argv: list[str]
    destination: str
    items: list[ProbedItem] = Field(min_length=1)


class Settings(BaseModel):
    destination: str
    concurrency: int = Field(ge=1, le=8)
    argv: list[str]


def inside(root, path):
    return (root / path).resolve().is_relative_to(root.resolve())


def open_in_os(target: Path):
    """Open a local file in the default media player or a directory in the system file explorer"""
    resolved = Path(target).resolve()
    if not resolved.exists():
        raise FileNotFoundError(f'Path does not exist: {resolved}')
    if sys.platform == 'win32':
        os.startfile(str(resolved))  # type: ignore[attr-defined]
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(resolved)])
    else:
        subprocess.Popen(['xdg-open', str(resolved)])


def check_destination(root, destination):
    """Return the Destination as a clean relative path or raise a 400"""
    parts = PurePosixPath(destination.strip()).parts
    if not parts or parts[0] == '/' or any(part == '..' or part.startswith('.') for part in parts):
        raise HTTPException(400, 'Destination must be a folder inside the Download Root.')
    clean = str(PurePosixPath(*parts))
    if not inside(root, clean):
        raise HTTPException(400, 'Destination must be a folder inside the Download Root.')
    return clean


def check_argv(argv):
    try:
        argv_rules.validate(argv)
    except argv_rules.ArgvError as err:
        raise HTTPException(400, str(err))


def create_app(root=None, data_dir=None, static_dir=None, opener=None, spawn=None):
    root = Path(root or os.environ.get('DOWNLOAD_ROOT', 'downloads'))
    data_dir = Path(data_dir or os.environ.get('DATA_DIR', 'data'))
    static_dir = Path(static_dir or os.environ.get('STATIC_DIR', Path(__file__).parents[3] / 'frontend' / 'dist'))
    root.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / 'webytdlp.sqlite3')
    queue = Queue(store, root, spawn=spawn) if spawn is not None else Queue(store, root)
    launch = opener or open_in_os
    app = FastAPI(title='Web yt-dlp')

    @app.post('/api/probe')
    def post_probe(body: ProbeRequest):
        try:
            return probe(body.source.strip())
        except ProbeError as err:
            raise HTTPException(422, str(err))

    @app.post('/api/preview')
    def post_preview(body: PreviewRequest):
        try:
            return argv_rules.preview(body.argv, [item.model_dump() for item in body.items])
        except argv_rules.ArgvError as err:
            raise HTTPException(400, str(err))

    @app.post('/api/batches', status_code=201)
    def post_batch(body: BatchRequest):
        check_argv(body.argv)
        destination = check_destination(root, body.destination)
        queue.add_batch(body.source.strip(), body.title, body.argv, destination, [item.model_dump() for item in body.items])
        return {'queued': len(body.items)}

    @app.get('/api/queue')
    def get_queue():
        return queue.state()

    @app.post('/api/queue/pause')
    def pause_queue():
        return queue.pause_all()

    @app.post('/api/queue/resume')
    def resume_queue():
        return queue.resume_all()

    @app.post('/api/queue/cancel')
    def cancel_queue():
        return queue.cancel_all()

    @app.post('/api/items/{item_id}/cancel')
    def cancel_item(item_id: str):
        if not queue.cancel(item_id):
            raise HTTPException(404, 'That Item is no longer in the Queue.')
        return {'cancelled': item_id}

    @app.get('/api/history')
    def get_history(q: str = ''):
        return store.list_history(q)

    @app.post('/api/history/open-folder')
    def open_history_folder():
        root.mkdir(parents=True, exist_ok=True)
        try:
            launch(root.resolve())
        except OSError as err:
            raise HTTPException(500, f'Could not open history folder: {err}')
        return {'opened': str(root.resolve())}

    @app.post('/api/history/{entry_id}/play')
    def play_history(entry_id: int):
        entry = store.get_history(entry_id)
        if entry is None:
            raise HTTPException(404, 'That History Entry does not exist.')
        if not entry['path']:
            raise HTTPException(404, 'That History Entry has no downloaded file to play.')
        if not inside(root, entry['path']):
            raise HTTPException(403, 'Refusing to open a file outside the Download Root.')
        target = (root / entry['path']).resolve()
        if not target.is_file():
            raise HTTPException(404, f'File not found on disk: {entry["path"]}')
        try:
            launch(target)
        except OSError as err:
            raise HTTPException(500, f'Could not open file in default player: {err}')
        return {'opened': entry['path'], 'title': entry['title']}

    @app.delete('/api/history/{entry_id}')
    def delete_history(entry_id: int, delete_file: bool = False):
        entry = store.get_history(entry_id)
        if entry is None:
            raise HTTPException(404, 'That History Entry does not exist.')
        if delete_file and entry['path'] and inside(root, entry['path']):
            (root / entry['path']).unlink(missing_ok=True)
        store.delete_history(entry_id)
        return {'deleted': entry_id}

    @app.get('/api/settings')
    def get_settings():
        return store.get_settings()

    @app.put('/api/settings')
    def put_settings(body: Settings):
        check_argv(body.argv)
        settings = {**body.model_dump(), 'destination': check_destination(root, body.destination)}
        store.put_settings(settings)
        return settings

    @app.get('/api/root')
    def get_root():
        return {'root': str(root.resolve())}

    if static_dir.is_dir():
        app.mount('/', StaticFiles(directory=static_dir, html=True), name='static')
    return app


def main():
    import uvicorn
    uvicorn.run(create_app(), host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', '8000')))
