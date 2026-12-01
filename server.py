"""Web Downloadium in one file served on 127.0.0.1:8000"""
import json, os, re, signal, sqlite3, subprocess, sys, threading, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_FOLDER = Path(__file__).parent
DOWNLOAD_ROOT = Path(os.environ.get('DOWNLOAD_ROOT', APP_FOLDER / 'downloads')).resolve()
STATIC_FILES = {
    '/': ('index.html', 'text/html'),
    '/app.js': ('app.js', 'text/javascript'),
    '/style.css': ('style.css', 'text/css'),
}
TITLE_PART_TO_TAG = {'artist': 'artist', 'title': 'track', 'album': 'album', 'number': 'track_number'}
FOLDER_LAYOUT_TEMPLATES = {
    'album': '%(album_artist,artist,uploader|Unknown Artist)s/%(album|Singles)s/%(playlist_index&{:02d} |)s%(track,title)s.%(ext)s',
    'artist': '%(artist,uploader|Unknown Artist)s/%(track,title)s.%(ext)s',
    'title': '%(track,title)s.%(ext)s',
}
BRACKETED_TEXT_PATTERN = r'\s*(?:\([^)]*\)|\[[^\]]*\]|【[^】]*】)'

running_jobs = {}
history_database = sqlite3.connect(APP_FOLDER / 'history.sqlite3', check_same_thread=False, isolation_level=None)
history_database.row_factory = sqlite3.Row
history_database.execute('CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, title, type, status, detail, finished_at)')


def build_ytdlp_arguments(download_options):
    if download_options.get('type') != 'audio':
        return ['-f', 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best', '--embed-metadata', '--embed-thumbnail', '-o', '%(title)s.%(ext)s']

    audio_format = 'm4a' if download_options.get('format') == 'm4a' else 'mp3'
    folder_layout = FOLDER_LAYOUT_TEMPLATES.get(download_options.get('folder'), FOLDER_LAYOUT_TEMPLATES['title'])
    ytdlp_arguments = ['-x', '--audio-format', audio_format, '--embed-metadata', '--embed-thumbnail', '-o', folder_layout]

    if download_options.get('brackets'):
        ytdlp_arguments += ['--replace-in-metadata', 'title', BRACKETED_TEXT_PATTERN, '']
    for text_to_remove in str(download_options.get('remove', '')).split(','):
        text_to_remove = text_to_remove.strip()
        if text_to_remove:
            ytdlp_arguments += ['--replace-in-metadata', 'title', r'\s*' + re.escape(text_to_remove), '']

    title_tags_in_order = [TITLE_PART_TO_TAG[part] for part in str(download_options.get('layout', '')).split(',') if part in TITLE_PART_TO_TAG]
    title_separator = str(download_options.get('separator', ''))
    if title_tags_in_order and title_separator:
        tag_groups = [f'(?P<{tag_name}>.+?)' for tag_name in title_tags_in_order]
        ytdlp_arguments += ['--parse-metadata', 'title:^' + re.escape(title_separator).join(tag_groups) + '$']

    # Channel name becomes the artist without the Topic suffix that YouTube Music adds
    ytdlp_arguments += ['--parse-metadata', '%(artist,uploader|)s:%(artist)s']
    ytdlp_arguments += ['--parse-metadata', '%(artist|)s:(?P<artist>.+?)(?: - Topic)?$']

    album_name = str(download_options.get('album', '')).strip()
    if album_name:
        escaped_album_name = album_name.replace('%', '%%').replace(':', '\\:')
        ytdlp_arguments += ['--parse-metadata', f'[{escaped_album_name}]:\\[(?P<album>.+)\\]']

    ytdlp_arguments += ['--parse-metadata', '%(artist|)s:%(album_artist)s']
    ytdlp_arguments += ['--parse-metadata', '%(track_number,playlist_index|)s:%(track_number)s']
    return ytdlp_arguments


def save_history_entry(download_job, status, detail):
    finished_at = datetime.now(timezone.utc).isoformat()
    history_database.execute('INSERT INTO history VALUES (NULL, ?, ?, ?, ?, ?)', (download_job['title'], download_job['type'], status, detail, finished_at))


def run_download_job(download_job):
    destination_folder = DOWNLOAD_ROOT / ('Music' if download_job['type'] == 'audio' else 'Videos')
    ytdlp_command = [
        sys.executable, '-m', 'yt_dlp', '--ignore-config', '--js-runtimes', 'node', '--newline', '--progress', '-P', str(destination_folder),
        '--progress-template', 'download:PROGRESS %(progress.downloaded_bytes|0)s %(progress.total_bytes,progress.total_bytes_estimate|0)s %(info.title)s',
        '--progress-template', 'postprocess:STAGE',
        '--print', 'after_move:DONE %(track,title)s\t%(filepath)s',
        *download_job['ytdlp_arguments'], '--', download_job['url'],
    ]
    ytdlp_process = subprocess.Popen(ytdlp_command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', start_new_session=True)
    download_job['process'] = ytdlp_process

    for output_line in ytdlp_process.stdout:
        line_keyword, _, rest_of_line = output_line.strip().partition(' ')
        if line_keyword == 'PROGRESS':
            downloaded_bytes, total_bytes, video_title = (rest_of_line.split(' ', 2) + ['', download_job['title']])[:3]
            percent_done = min(100, int(float(downloaded_bytes) * 100 / (float(total_bytes) or float('inf'))))
            download_job.update(title=video_title, stage='Downloading', percent=percent_done)
        elif line_keyword == 'STAGE':
            download_job.update(stage='Processing', percent=100)
        elif line_keyword == 'DONE':
            finished_title, _, saved_file_path = rest_of_line.partition('\t')
            download_job['title'] = finished_title
            save_history_entry(download_job, 'completed', os.path.relpath(saved_file_path, DOWNLOAD_ROOT))
        elif line_keyword == 'ERROR:':
            download_job['error'] = rest_of_line

    exit_code = ytdlp_process.wait()
    if exit_code != 0 and not download_job['cancelled']:
        save_history_entry(download_job, 'failed', download_job['error'] or f'yt-dlp exited with code {exit_code}')
    running_jobs.pop(download_job['id'], None)


def cancel_download_job(job_id):
    download_job = running_jobs.get(job_id)
    if download_job:
        download_job['cancelled'] = True
        ytdlp_process = download_job['process']
        if ytdlp_process and ytdlp_process.poll() is None:
            os.killpg(ytdlp_process.pid, signal.SIGTERM)  # Group kill also stops the ffmpeg child
    return {'cancelled': bool(download_job)}


def start_download_job(download_options):
    link = str(download_options.get('url', '')).strip()
    download_job = {
        'id': uuid.uuid4().hex,
        'url': link,
        'title': link,
        'type': 'audio' if download_options.get('type') == 'audio' else 'video',
        'ytdlp_arguments': build_ytdlp_arguments(download_options),
        'stage': 'Waiting',
        'percent': 0,
        'error': None,
        'cancelled': False,
        'process': None,
    }
    running_jobs[download_job['id']] = download_job
    threading.Thread(target=run_download_job, args=(download_job,), daemon=True).start()
    return {'queued': download_job['id']}


class RequestHandler(BaseHTTPRequestHandler):
    def send_reply(self, status_code, reply_body, content_type='application/json'):
        reply_bytes = reply_body if isinstance(reply_body, bytes) else json.dumps(reply_body).encode()
        self.send_response(status_code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(reply_bytes)))
        self.end_headers()
        self.wfile.write(reply_bytes)

    def do_GET(self):
        request_path = self.path.split('?')[0]
        if request_path in STATIC_FILES:
            file_name, content_type = STATIC_FILES[request_path]
            self.send_reply(200, (APP_FOLDER / file_name).read_bytes(), content_type)
        elif request_path == '/api/queue':
            visible_jobs = []
            for download_job in list(running_jobs.values()):
                if not download_job['cancelled']:
                    visible_jobs.append({'id': download_job['id'], 'title': download_job['title'], 'stage': download_job['stage'], 'percent': download_job['percent']})
            self.send_reply(200, visible_jobs)
        elif request_path == '/api/history':
            history_rows = history_database.execute('SELECT title, type, status, detail, finished_at FROM history ORDER BY id DESC')
            self.send_reply(200, [dict(history_row) for history_row in history_rows])
        else:
            self.send_reply(404, {'detail': 'Not found'})

    def do_POST(self):
        try:
            request_length = int(self.headers.get('Content-Length') or 0)
            request_body = json.loads(self.rfile.read(request_length) or b'{}')
            if self.path.startswith('/api/cancel/'):
                self.send_reply(200, cancel_download_job(self.path.removeprefix('/api/cancel/')))
            elif self.path == '/api/download':
                self.send_reply(200, start_download_job(request_body))
            else:
                self.send_reply(404, {'detail': 'Not found'})
        except (ValueError, AttributeError, ProcessLookupError) as request_error:
            self.send_reply(400, {'detail': str(request_error)})


server_host = os.environ.get('HOST', '127.0.0.1')
server_port = int(os.environ.get('PORT', '8000'))
ThreadingHTTPServer((server_host, server_port), RequestHandler).serve_forever()
