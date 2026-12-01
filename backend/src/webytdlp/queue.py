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


def spawn_process(command):
    kwargs = {'stdout': subprocess.PIPE, 'stderr': subprocess.STDOUT, 'text': True, 'errors': 'replace'}
    if sys.platform == 'win32':
        kwargs['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs['start_new_session'] = True
    return subprocess.Popen(command, **kwargs)


def terminate_process(proc):
    """Stop a running yt-dlp process (and its child ffmpeg processes when possible)"""
    if proc is None:
        return
    if sys.platform == 'win32':
        try:
            proc.terminate()
        except OSError:
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.terminate()
            except OSError:
                pass


class Queue:
    def __init__(self, store, root, spawn=spawn_process):
        self.store = store
        self.root = Path(root)
        self.spawn = spawn
        self.items = {}
        self.paused = False
        self.lock = threading.Lock()

    def _cleanup_temp(self, item_id):
        shutil.rmtree(self.root / '.tmp' / item_id, ignore_errors=True)
        (self.root / '.tmp' / (item_id + '.paths')).unlink(missing_ok=True)

    def add_batch(self, source, title, argv, destination, items):
        with self.lock:
            initial_status = 'paused' if self.paused else 'queued'
            initial_stage = 'Paused' if self.paused else 'Waiting'
            for number, probed in enumerate(items, start=1):
                item_id = uuid.uuid4().hex
                self.items[item_id] = {
                    'id': item_id, 'batch': title, 'number': number, 'total': len(items),
                    'title': probed['title'], 'playlist_index': probed.get('playlist_index'),
                    'source': source, 'argv': list(argv), 'destination': destination,
                    'status': initial_status, 'stage': initial_stage, 'percent': 0, 'error': None,
                    'process': None, 'cancelled': False, 'paused': False,
                }
        self.pump()

    def snapshot(self):
        keys = ('id', 'batch', 'number', 'total', 'title', 'status', 'stage', 'percent')
        with self.lock:
            return [{key: item[key] for key in keys} for item in self.items.values()]

    def state(self):
        keys = ('id', 'batch', 'number', 'total', 'title', 'status', 'stage', 'percent')
        with self.lock:
            return {
                'paused': self.paused,
                'items': [{key: item[key] for key in keys} for item in self.items.values()],
            }

    def cancel(self, item_id):
        proc = None
        with self.lock:
            item = self.items.pop(item_id, None)
            if item is None:
                return False
            item['cancelled'] = True
            item['paused'] = False
            proc = item['process']
            if not self.items:
                self.paused = False
        if proc is None:
            self._cleanup_temp(item_id)
        else:
            terminate_process(proc)
        return True

    def pause_all(self):
        procs = []
        with self.lock:
            self.paused = True
            for item in self.items.values():
                if item['status'] == 'queued':
                    item['status'] = 'paused'
                    item['stage'] = 'Paused'
                elif item['status'] == 'running':
                    item['paused'] = True
                    item['status'] = 'paused'
                    item['stage'] = 'Paused'
                    if item['process'] is not None:
                        procs.append(item['process'])
        for proc in procs:
            terminate_process(proc)
        return self.state()

    def resume_all(self):
        with self.lock:
            self.paused = False
            for item in self.items.values():
                if item['status'] == 'paused':
                    item['status'] = 'queued'
                    item['stage'] = 'Waiting'
                    if item['process'] is None:
                        item['paused'] = False
        self.pump()
        return self.state()

    def cancel_all(self):
        with self.lock:
            self.paused = False
            removed = list(self.items.values())
            self.items.clear()
            for item in removed:
                item['cancelled'] = True
                item['paused'] = False
        for item in removed:
            if item['process'] is None:
                self._cleanup_temp(item['id'])
            else:
                terminate_process(item['process'])
        return {**self.state(), 'cancelled': len(removed)}

    def pump(self):
        limit = max(1, int(self.store.get_settings()['concurrency']))
        with self.lock:
            if self.paused:
                return
            running = sum(1 for item in self.items.values() if item['status'] == 'running')
            for item in self.items.values():
                if running >= limit:
                    break
                if item['status'] == 'queued' and item['process'] is None and not item['cancelled']:
                    item['status'] = 'running'
                    item['stage'] = 'Starting'
                    item['paused'] = False
                    (self.root / item['destination']).mkdir(parents=True, exist_ok=True)
                    proc = self.spawn(build_command(item, self.root))
                    item['process'] = proc
                    threading.Thread(target=self.watch, args=(item, proc), daemon=True).start()
                    running += 1

    def watch(self, item, proc):
        if proc.stdout is not None:
            for line in proc.stdout:
                read_line(item, line)
        code = proc.wait()

        with self.lock:
            cancelled = item['cancelled']
            paused = item['paused']

        if cancelled:
            self._cleanup_temp(item['id'])
            with self.lock:
                self.items.pop(item['id'], None)
            self.pump()
            return

        if paused:
            with self.lock:
                if item['process'] is proc:
                    item['process'] = None
                item['paused'] = False
                if item['id'] in self.items and not item['cancelled']:
                    item['status'] = 'paused' if self.paused else 'queued'
                    item['stage'] = 'Paused' if self.paused else 'Waiting'
            self.pump()
            return

        paths_file = self.root / '.tmp' / (item['id'] + '.paths')
        paths = paths_file.read_text().splitlines() if paths_file.exists() else []
        self._cleanup_temp(item['id'])
        with self.lock:
            cancelled_now = item['cancelled']
            if item['process'] is proc:
                item['process'] = None
            self.items.pop(item['id'], None)
        if not cancelled_now:
            if code == 0 and paths:
                title, _, path = paths[-1].rpartition('\t')
                self.store.add_history(title or item['title'], item['source'], 'completed', path=os.path.relpath(path, self.root))
            else:
                self.store.add_history(item['title'], item['source'], 'failed',
                                       error=item['error'] or f'yt-dlp exited with code {code}')
        self.pump()
