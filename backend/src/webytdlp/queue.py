"""In memory Queue that runs each Item in its own yt-dlp process"""

import os
import shutil
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from webytdlp.probe import pot_args

PROGRESS_TEMPLATE = 'download:PROGRESS %(progress.downloaded_bytes|0)s %(progress.total_bytes,progress.total_bytes_estimate|0)s %(info.vcodec|none)s'
STAGE_TEMPLATE = 'postprocess:STAGE %(progress.postprocessor)s'
STAGE_NAMES = {
    'ExtractAudio': 'Converting audio',
    'Merger': 'Merging',
    'EmbedThumbnail': 'Embedding thumbnail',
    'Metadata': 'Writing tags',
    'MoveFiles': 'Moving file',
    'MetadataParser': None,
    'Concat': None,
}


def build_command(item, root):
    command = [
        sys.executable, '-m', 'yt_dlp', '--ignore-config', *pot_args(), '--newline', '--progress',
        '--progress-template', PROGRESS_TEMPLATE, '--progress-template', STAGE_TEMPLATE,
        '-P', str(root / item['destination']), '-P', 'temp:' + str(root / '.tmp' / item['id']),
        '--print-to-file', 'after_move:%(track,title)s\t%(filepath)s', str(root / '.tmp' / (item['id'] + '.paths')),
        *item['argv'],
    ]
    if item['playlist_index'] is not None:
        command += ['--playlist-items', str(item['playlist_index'])]
    return command + ['--', item['source']]


def read_line(item, line):
    """Update the Stage and percent of an Item from one line of yt-dlp output"""
    if line.startswith('PROGRESS '):
        done, total, vcodec = (line.split() + ['', '', ''])[1:4]
        item['stage'] = 'Fetching audio' if vcodec == 'none' else 'Fetching video'
        try:
            item['percent'] = min(100, int(float(done) * 100 / float(total))) if float(total) else 0
        except ValueError:
            pass
    elif line.startswith('STAGE '):
        name = line.removeprefix('STAGE ').strip().removeprefix('FFmpeg')
        stage = STAGE_NAMES.get(name, name)
        if stage:
            item['stage'] = stage
            item['percent'] = 100
    elif line.startswith('ERROR: '):
        item['error'] = line.removeprefix('ERROR: ').strip()


class Queue:
    def __init__(self, store, root):
        self.store = store
        self.root = Path(root)
        self.items = {}
        self.lock = threading.Lock()

    def add_batch(self, source, title, argv, destination, items):
        with self.lock:
            for number, probed in enumerate(items, start=1):
                item_id = uuid.uuid4().hex
                self.items[item_id] = {
                    'id': item_id, 'batch': title, 'number': number, 'total': len(items),
                    'title': probed['title'], 'playlist_index': probed.get('playlist_index'),
                    'source': source, 'argv': list(argv), 'destination': destination,
                    'status': 'queued', 'stage': 'Waiting', 'percent': 0, 'error': None,
                    'process': None, 'cancelled': False,
                }
        self.pump()

    def snapshot(self):
        keys = ('id', 'batch', 'number', 'total', 'title', 'status', 'stage', 'percent')
        with self.lock:
            return [{key: item[key] for key in keys} for item in self.items.values()]

    def cancel(self, item_id):
        with self.lock:
            item = self.items.get(item_id)
            if item is None:
                return False
            item['cancelled'] = True
            if item['process'] is None:
                del self.items[item_id]
            else:
                # Stop the whole process group because yt-dlp runs ffmpeg as a child
                try:
                    os.killpg(item['process'].pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        return True

    def pump(self):
        limit = max(1, int(self.store.get_settings()['concurrency']))
        with self.lock:
            running = sum(1 for item in self.items.values() if item['status'] == 'running')
            for item in self.items.values():
                if running >= limit:
                    break
                if item['status'] == 'queued':
                    item['status'] = 'running'
                    item['stage'] = 'Starting'
                    (self.root / item['destination']).mkdir(parents=True, exist_ok=True)
                    item['process'] = subprocess.Popen(
                        build_command(item, self.root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, errors='replace', start_new_session=True,
                    )
                    threading.Thread(target=self.watch, args=(item,), daemon=True).start()
                    running += 1

    def watch(self, item):
        for line in item['process'].stdout:
            read_line(item, line)
        code = item['process'].wait()
        paths_file = self.root / '.tmp' / (item['id'] + '.paths')
        paths = paths_file.read_text().splitlines() if paths_file.exists() else []
        shutil.rmtree(self.root / '.tmp' / item['id'], ignore_errors=True)
        paths_file.unlink(missing_ok=True)
        if not item['cancelled']:
            if code == 0 and paths:
                title, _, path = paths[-1].rpartition('\t')
                self.store.add_history(title or item['title'], item['source'], 'completed', path=os.path.relpath(path, self.root))
            else:
                self.store.add_history(item['title'], item['source'], 'failed',
                                       error=item['error'] or f'yt-dlp exited with code {code}')
        with self.lock:
            self.items.pop(item['id'], None)
        self.pump()
