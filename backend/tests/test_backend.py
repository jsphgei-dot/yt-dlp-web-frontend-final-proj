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
