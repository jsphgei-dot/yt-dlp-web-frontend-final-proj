"""Validation and preview of the Argument Vector of a Batch"""

import optparse
from pathlib import PurePosixPath

import yt_dlp
from yt_dlp.options import create_parser
from yt_dlp.postprocessor import MetadataParserPP

# Options that would run commands or touch files outside the Download Root or replace yt-dlp itself
DENIED_DESTS = {
    'exec_cmd': 'runs a shell command',
    'netrc_cmd': 'runs a shell command',
    'external_downloader': 'runs another program',
    'external_downloader_args': 'passes arguments to another program',
    'postprocessor_args': 'passes raw arguments to ffmpeg',
    'add_postprocessors': 'loads plugin code',
    'plugin_dirs': 'loads plugin code',
    'config_locations': 'reads files on the host',
    'batchfile': 'reads files on the host',
    'load_info_filename': 'reads files on the host',
    'cookiefile': 'reads and writes files on the host',
    'cookiesfrombrowser': 'reads browser data on the host',
    'netrc_location': 'reads files on the host',
    'client_certificate': 'reads files on the host',
    'client_certificate_key': 'reads files on the host',
    'ffmpeg_location': 'runs another program',
    'cachedir': 'writes outside the Download Root',
    'download_archive': 'writes outside the Download Root',
    'paths': 'is set by the server from the Destination',
    'print_to_file': 'writes outside the Download Root',
    'update_self': 'replaces yt-dlp itself',
}


class ArgvError(ValueError):
    pass


def validate(argv):
    """Raise ArgvError when the vector is unsafe to run on the host or holds a URL"""
    parser = create_parser()
    try:
        opts, urls = parser.parse_args(list(argv))
    except optparse.OptParseError as err:
        raise ArgvError(str(err).strip().splitlines()[-1].partition('error: ')[2] or str(err))
    if urls:
        raise ArgvError(f'Remove {urls[0]!r} from the arguments. The Source Link is added by the server.')
    defaults = parser.get_default_values()
    for dest, reason in DENIED_DESTS.items():
        if getattr(opts, dest, None) != getattr(defaults, dest, None):
            raise ArgvError(f'{dest.replace("_", " ")} is not allowed because it {reason}.')
    for template in opts.outtmpl.values():
        parts = PurePosixPath(template).parts
        if template.startswith(('/', '~')) or '..' in parts:
            raise ArgvError(f'Output template {template!r} must stay inside the Destination.')
    return opts


def preview(argv, items):
    """Resolve the Field Rules and output path for each probed Item without the network"""
    validate(argv)
    ydl_opts = yt_dlp.parse_options(['--ignore-config', *argv]).ydl_opts
    actions = [
        action
        for pp in ydl_opts.get('postprocessors', [])
        if pp['key'] == 'MetadataParser' and pp.get('when', 'pre_process') == 'pre_process'
        for action in pp['actions']
    ]
    codec = next((pp['preferredcodec'] for pp in ydl_opts.get('postprocessors', []) if pp['key'] == 'FFmpegExtractAudio'), 'best')
    ext = 'mp4' if codec == 'best' else codec
    with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'outtmpl': ydl_opts['outtmpl']}) as ydl:
        parser = MetadataParserPP(ydl, actions)
        results = []
        for item in items:
            info = {
                'id': item.get('id') or '', 'title': item.get('title') or '', 'ext': ext,
                'uploader': item.get('uploader'), 'channel': item.get('uploader'),
                'playlist_index': item.get('playlist_index'), 'playlist': item.get('playlist'),
            }
            parser.run(info)
            results.append({
                'artist': info.get('artist'), 'track': info.get('track'), 'album': info.get('album'),
                'track_number': info.get('track_number'), 'title': info.get('title'),
                'path': ydl.prepare_filename(info),
            })
    return results
