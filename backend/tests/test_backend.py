from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from webytdlp.argv import ArgvError, preview, validate
from webytdlp.main import create_app
from webytdlp.probe import summarize
from webytdlp.queue import build_command, read_line


@pytest.mark.parametrize('bad', [
    ['--exec', 'echo hi'], ['--exe', 'x'], ['-o', '/etc/x'], ['-o', '../x'], ['-o', '~/x'],
    ['--paths', '/tmp'], ['https://example.com'], ['--bogus'], ['--config-location', '/etc/passwd'],
])
def test_validate_rejects_unsafe(bad):
    with pytest.raises(ArgvError):
        validate(bad)


def test_validate_allows_curated_vector():
    validate(['-x', '--audio-format', 'mp3', '--parse-metadata', 'title:(?P<track>.+)', '-o', '%(title)s.%(ext)s'])


def test_preview_splits_title_and_builds_path():
    argv = [
        '-x', '--audio-format', 'mp3',
        '--replace-in-metadata', 'title', r'\s*(?:\([^)]*\)|\[[^\]]*\])', '',
        '--parse-metadata', r'title:^(?P<artist>.+?)(?:\ \-\ )(?P<track>.+?)$',
        '--parse-metadata', r'[Greatest Hits]:\[(?P<album>.+)\]',
        '-o', '%(artist)s/%(album|Singles)s/%(playlist_index&{:02d} |)s%(track,title)s.%(ext)s',
    ]
    [row] = preview(argv, [{'title': 'Rick Astley - Never Gonna Give You Up (Official Video)', 'uploader': 'Rick Astley', 'playlist_index': 1}])
    assert row['artist'] == 'Rick Astley'
    assert row['track'] == 'Never Gonna Give You Up'
    assert row['path'] == 'Rick Astley/Greatest Hits/01 Never Gonna Give You Up.mp3'


def test_summarize_playlist_numbers_entries():
    info = {'_type': 'playlist', 'title': 'Hits', 'uploader': 'Rick', 'entries': [{'title': 'A'}, {'title': 'B'}]}
    summary = summarize(info)
    assert summary['playlist'] is True
    assert [item['playlist_index'] for item in summary['items']] == [1, 2]
    assert summary['items'][0]['uploader'] == 'Rick'


def test_build_command_targets_one_playlist_item():
    item = {'id': 'abc', 'destination': 'Music', 'argv': ['-x'], 'playlist_index': 3, 'source': 'https://x'}
    command = build_command(item, Path('/root'))
    assert command[-2:] == ['--', 'https://x']
    assert command[command.index('--playlist-items') + 1] == '3'
    assert 'temp:/root/.tmp/abc' in command


def test_build_command_points_at_pot_provider(monkeypatch):
    monkeypatch.setenv('POT_PROVIDER_URL', 'http://pot:4416')
    item = {'id': 'abc', 'destination': 'Music', 'argv': [], 'playlist_index': None, 'source': 'https://x'}
    command = build_command(item, Path('/root'))
    assert command[command.index('--extractor-args') + 1] == 'youtubepot-bgutilhttp:base_url=http://pot:4416'


def test_read_line_tracks_stage_and_percent():
    item = {'stage': '', 'percent': 0, 'error': None}
    read_line(item, 'PROGRESS 50 200 none\n')
    assert (item['stage'], item['percent']) == ('Fetching audio', 25)
    read_line(item, 'STAGE FFmpegExtractAudio\n')
    assert item['stage'] == 'Converting audio'
    read_line(item, 'STAGE MetadataParser\n')
    assert item['stage'] == 'Converting audio'
    read_line(item, 'ERROR: Video unavailable\n')
    assert item['error'] == 'Video unavailable'


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / 'downloads', tmp_path / 'data', tmp_path / 'nostatic')
    return TestClient(app), tmp_path / 'downloads'


def test_settings_round_trip_and_reject_escape(client):
    http, _ = client
    assert http.get('/api/settings').json()['concurrency'] == 2
    saved = http.put('/api/settings', json={'destination': 'Music/Rock/', 'concurrency': 3, 'argv': ['-x']})
    assert saved.json()['destination'] == 'Music/Rock'
    assert http.get('/api/settings').json()['concurrency'] == 3
    assert http.put('/api/settings', json={'destination': '../etc', 'concurrency': 1, 'argv': []}).status_code == 400
    assert http.put('/api/settings', json={'destination': 'Music', 'concurrency': 1, 'argv': ['--exec', 'x']}).status_code == 400


def test_history_delete_keeps_or_removes_file(client):
    http, root = client
    (root / 'Music').mkdir(parents=True)
    kept, removed = root / 'Music' / 'a.mp3', root / 'Music' / 'b.mp3'
    kept.write_text('a')
    removed.write_text('b')
    from webytdlp.db import Store
    store = Store(root.parent / 'data' / 'webytdlp.sqlite3')
    store.add_history('A', 'https://x', 'completed', path='Music/a.mp3')
    store.add_history('B', 'https://x', 'completed', path='Music/b.mp3')
    entries = {entry['title']: entry['id'] for entry in http.get('/api/history').json()}
    assert http.delete(f'/api/history/{entries["A"]}').status_code == 200
    assert http.delete(f'/api/history/{entries["B"]}?delete_file=true').status_code == 200
    assert kept.exists() and not removed.exists()
    assert http.get('/api/history').json() == []


def test_history_search_play_and_open_folder(tmp_path):
    opened = []
    app = create_app(tmp_path / 'downloads', tmp_path / 'data', tmp_path / 'nostatic', opener=opened.append)
    http = TestClient(app)
    root = tmp_path / 'downloads'
    (root / 'Music').mkdir(parents=True)
    video = root / 'Music' / 'Lofi Study Beats.mp4'
    audio = root / 'Music' / 'Night Drive.mp3'
    video.write_bytes(b'mp4')
    audio.write_bytes(b'mp3')

    from webytdlp.db import Store
    store = Store(tmp_path / 'data' / 'webytdlp.sqlite3')
    store.add_history('Lofi Study Beats', 'https://youtube.com/watch?v=1', 'completed', path='Music/Lofi Study Beats.mp4')
    store.add_history('Night Drive', 'https://youtube.com/watch?v=2', 'completed', path='Music/Night Drive.mp3')
    store.add_history('Broken Clip', 'https://youtube.com/watch?v=3', 'failed', error='boom')
    store.add_history('Escape', 'https://youtube.com/watch?v=4', 'completed', path='../outside.mp4')

    # Search by title (case-insensitive)
    found = http.get('/api/history', params={'q': 'LOFI'}).json()
    assert [entry['title'] for entry in found] == ['Lofi Study Beats']
    assert http.get('/api/history', params={'q': 'missing'}).json() == []

    by_title = {entry['title']: entry['id'] for entry in http.get('/api/history').json()}

    # Play video and audio in default player
    assert http.post(f'/api/history/{by_title["Lofi Study Beats"]}/play').status_code == 200
    assert opened[-1] == video.resolve()
    assert http.post(f'/api/history/{by_title["Night Drive"]}/play').status_code == 200
    assert opened[-1] == audio.resolve()

    # Reject failed entry, missing file, and path traversal
    assert http.post(f'/api/history/{by_title["Broken Clip"]}/play').status_code == 404
    assert http.post(f'/api/history/{by_title["Escape"]}/play').status_code == 403
    audio.unlink()
    assert http.post(f'/api/history/{by_title["Night Drive"]}/play').status_code == 404

    # Open history folder
    res = http.post('/api/history/open-folder')
    assert res.status_code == 200
    assert opened[-1] == root.resolve()


class _FakeProcess:
    def __init__(self, on_wait):
        self.pid = 99999
        self.stdout = []
        self._terminated = False
        self._done = __import__('threading').Event()
        self._on_wait = on_wait

    def terminate(self):
        self._terminated = True
        self._done.set()

    def wait(self):
        return self._on_wait(self)


def test_queue_pause_then_cancel_and_direct_cancel(tmp_path):
    import threading
    import time

    started = threading.Event()

    def spawn(_cmd):
        def on_wait(proc):
            started.set()
            proc._done.wait(timeout=3.0)
            return -15 if proc._terminated else 0
        return _FakeProcess(on_wait)

    app = create_app(tmp_path / 'downloads', tmp_path / 'data', tmp_path / 'nostatic', opener=lambda _p: None, spawn=spawn)
    http = TestClient(app)
    http.put('/api/settings', json={'destination': 'Music', 'concurrency': 1, 'argv': []})

    batch_payload = {
        'source': 'https://youtube.com/watch?v=abc',
        'title': 'Test Batch',
        'argv': [],
        'destination': 'Music',
        'items': [{'title': 'First'}, {'title': 'Second'}],
    }

    # Case 1: Pause all -> Cancel all removes all queued/paused items
    assert http.post('/api/batches', json=batch_payload).status_code == 201
    assert started.wait(timeout=2.0)

    paused = http.post('/api/queue/pause').json()
    assert paused['paused'] is True
    assert len(paused['items']) == 2
    assert all(item['status'] == 'paused' for item in paused['items'])

    cancelled = http.post('/api/queue/cancel').json()
    assert cancelled['paused'] is False
    assert cancelled['items'] == []
    assert cancelled['cancelled'] == 2
    time.sleep(0.05)
    assert http.get('/api/queue').json() == {'paused': False, 'items': []}
    assert http.get('/api/history').json() == []

    # Case 2: Direct Cancel all without pausing also clears everything
    started.clear()
    assert http.post('/api/batches', json=batch_payload).status_code == 201
    assert started.wait(timeout=2.0)
    direct = http.post('/api/queue/cancel').json()
    assert direct['paused'] is False
    assert direct['items'] == []
    time.sleep(0.05)
    assert http.get('/api/queue').json() == {'paused': False, 'items': []}
    assert http.get('/api/history').json() == []


def test_queue_pause_then_resume_completes_items(tmp_path):
    import threading
    import time

    first_started = threading.Event()
    calls = {'count': 0}

    def spawn(cmd):
        calls['count'] += 1
        call_num = calls['count']
        paths_idx = cmd.index('--print-to-file') + 2
        paths_file = Path(cmd[paths_idx])

        def on_wait(proc):
            if call_num == 1:
                first_started.set()
                proc._done.wait(timeout=3.0)
                return -15
            out_dir = tmp_path / 'downloads' / 'Music'
            out_dir.mkdir(parents=True, exist_ok=True)
            out_file = out_dir / f'track-{call_num}.mp3'
            out_file.write_bytes(b'audio')
            paths_file.parent.mkdir(parents=True, exist_ok=True)
            paths_file.write_text(f'Track {call_num}\t{out_file}\n')
            return 0

        return _FakeProcess(on_wait)

    app = create_app(tmp_path / 'downloads', tmp_path / 'data', tmp_path / 'nostatic', opener=lambda _p: None, spawn=spawn)
    http = TestClient(app)
    http.put('/api/settings', json={'destination': 'Music', 'concurrency': 1, 'argv': []})

    http.post('/api/batches', json={
        'source': 'https://youtube.com/watch?v=xyz',
        'title': 'Album',
        'argv': [],
        'destination': 'Music',
        'items': [{'title': 'Song 1'}, {'title': 'Song 2'}],
    })
    assert first_started.wait(timeout=2.0)
    assert http.post('/api/queue/pause').json()['paused'] is True
    assert http.post('/api/queue/resume').json()['paused'] is False

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if http.get('/api/queue').json()['items'] == []:
            break
        time.sleep(0.02)

    assert http.get('/api/queue').json() == {'paused': False, 'items': []}
    history = http.get('/api/history').json()
    assert len(history) == 2
    assert all(entry['status'] == 'completed' for entry in history)
