"""Flat Probe of a Source Link"""

import json
import os
import subprocess
import sys


class ProbeError(Exception):
    pass


def pot_args():
    url = os.environ.get('POT_PROVIDER_URL')
    return ['--extractor-args', f'youtubepot-bgutilhttp:base_url={url}'] if url else []


def probe(source):
    result = subprocess.run(
        [sys.executable, '-m', 'yt_dlp', '--ignore-config', *pot_args(), '--flat-playlist', '-J', '--', source],
        capture_output=True, text=True, timeout=180,
    )
    if result.returncode != 0:
        errors = [line for line in result.stderr.splitlines() if line.startswith('ERROR:')]
        raise ProbeError((errors or ['ERROR: yt-dlp could not read this link'])[-1].removeprefix('ERROR: '))
    return summarize(json.loads(result.stdout))


def summarize(info):
    playlist = info.get('_type') == 'playlist'
    title = info.get('title') or ('Playlist' if playlist else 'Untitled')
    uploader = info.get('uploader') or info.get('channel')
    entries = (info.get('entries') or []) if playlist else [info]
    items = [
        {
            'title': entry.get('title') or entry.get('id') or 'Untitled',
            'uploader': entry.get('uploader') or entry.get('channel') or uploader,
            'playlist_index': (entry.get('playlist_index') or index) if playlist else None,
            'playlist': title if playlist else None,
        }
        for index, entry in enumerate(entries, start=1)
    ]
    return {'title': title, 'uploader': uploader, 'playlist': playlist, 'items': items}
