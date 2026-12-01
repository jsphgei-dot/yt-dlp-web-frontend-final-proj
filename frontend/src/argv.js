// Curated Controls read and write the Argument Vector and anything they do not recognise stays in Advanced Arguments

export const BRACKETS = String.raw`\s*(?:\([^)]*\)|\[[^\]]*\])`;
export const VIDEO_FORMAT = 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best';

export const FOLDERS = {
  album: '%(album_artist,artist,uploader|Unknown Artist)s/%(album|Singles)s/%(playlist_index&{:02d} |)s%(track,title)s.%(ext)s',
  artist: '%(artist,uploader|Unknown Artist)s/%(track,title)s.%(ext)s',
  title: '%(track,title)s.%(ext)s',
};

export const PART_FIELDS = { artist: 'artist', title: 'track', album: 'album', track_number: 'track_number', skip: null };

const ARTIST_RULES = ['%(artist,uploader|)s:%(artist)s', '%(artist|)s:(?P<artist>.+?)(?: - Topic)?$'];
const TAIL_RULES = ['%(artist|)s:%(album_artist)s', '%(track_number,playlist_index|)s:%(track_number)s'];

export const DEFAULT_CONTROLS = {
  type: 'audio',
  audioFormat: 'mp3',
  removeBrackets: true,
  removeText: [],
  separators: [' - '],
  parts: ['artist', 'title'],
  album: '',
  folder: 'album',
};

export function escapeRegex(text) {
  return text.replace(/[^\p{L}\p{N}]/gu, '\\$&');
}

function unescapeRegex(text) {
  return text.replace(/\\(.)/gsu, '$1');
}

function splitRule(separators, parts) {
  const anySeparator = separators.map(escapeRegex).join('|');
  const groups = parts.map((part) => (PART_FIELDS[part] ? `(?P<${PART_FIELDS[part]}>.+?)` : '(?:.+?)'));
  return 'title:^' + groups.join(`(?:${anySeparator})`) + '$';
}

function albumRule(album) {
  return `[${album.replace(/%/g, '%%').replace(/:/g, '\\:')}]:\\[(?P<album>.+)\\]`;
}

function readSplitRule(value) {
  const body = value.match(/^title:\^(.*)\$$/s)?.[1];
  const anySeparator = body?.match(/\(\?:((?:\\.|[\p{L}\p{N}|])+)\)/u)?.[1];
  if (!anySeparator) return null;
  const separators = anySeparator.match(/(?:\\.|[\p{L}\p{N}])+/gu).map(unescapeRegex);
  const fieldToPart = Object.fromEntries(Object.entries(PART_FIELDS).map(([part, field]) => [field ? `(?P<${field}>.+?)` : '(?:.+?)', part]));
  const parts = body.split(`(?:${anySeparator})`).map((group) => fieldToPart[group]);
  if (parts.includes(undefined) || splitRule(separators, parts) !== value) return null;
  return { separators, parts };
}

function readAlbumRule(value) {
  const literal = value.match(/^\[(.*)\]:\\\[\(\?P<album>\.\+\)\\\]$/s)?.[1];
  if (literal === undefined) return null;
  const album = literal.replace(/\\:/g, ':').replace(/%%/g, '%');
  return albumRule(album) === value ? album : null;
}

export function build(controls, advanced = []) {
  const argv = controls.type === 'audio'
    ? ['-x', '--audio-format', controls.audioFormat]
    : ['-f', VIDEO_FORMAT];
  argv.push('--embed-metadata', '--embed-thumbnail');
  if (controls.removeBrackets) argv.push('--replace-in-metadata', 'title', BRACKETS, '');
  for (const text of controls.removeText) argv.push('--replace-in-metadata', 'title', String.raw`\s*` + escapeRegex(text), '');
  if (controls.separators.length && controls.parts.some((part) => PART_FIELDS[part])) {
    argv.push('--parse-metadata', splitRule(controls.separators, controls.parts));
  }
  for (const rule of ARTIST_RULES) argv.push('--parse-metadata', rule);
  if (controls.album) argv.push('--parse-metadata', albumRule(controls.album));
  for (const rule of TAIL_RULES) argv.push('--parse-metadata', rule);
  if (controls.folder) argv.push('-o', FOLDERS[controls.folder]);
  return [...argv, ...advanced];
}

export function parse(argv) {
  const controls = { ...DEFAULT_CONTROLS, type: 'video', removeBrackets: false, removeText: [], separators: [], parts: [], album: '', folder: null };
  const advanced = [];
  for (let i = 0; i < argv.length; i++) {
    const [arg, value] = [argv[i], argv[i + 1]];
    if (arg === '-x') {
      controls.type = 'audio';
      continue;
    }
    if (arg === '--embed-metadata' || arg === '--embed-thumbnail') continue;
    if (value !== undefined) {
      if (arg === '--audio-format') {
        controls.audioFormat = value;
        i++;
        continue;
      }
      if (arg === '-f' && value === VIDEO_FORMAT) {
        i++;
        continue;
      }
      if (arg === '-o' && Object.values(FOLDERS).includes(value)) {
        controls.folder = Object.keys(FOLDERS).find((key) => FOLDERS[key] === value);
        i++;
        continue;
      }
      if (arg === '--replace-in-metadata' && value === 'title' && argv[i + 3] === '') {
        const pattern = argv[i + 2] ?? '';
        const text = unescapeRegex(pattern.slice(3));
        if (pattern === BRACKETS) {
          controls.removeBrackets = true;
          i += 3;
          continue;
        }
        if (text && String.raw`\s*` + escapeRegex(text) === pattern) {
          controls.removeText.push(text);
          i += 3;
          continue;
        }
      }
      if (arg === '--parse-metadata') {
        const split = readSplitRule(value);
        const album = readAlbumRule(value);
        if (ARTIST_RULES.includes(value) || TAIL_RULES.includes(value)) {
          i++;
          continue;
        }
        if (split) {
          Object.assign(controls, split);
          i++;
          continue;
        }
        if (album !== null) {
          controls.album = album;
          i++;
          continue;
        }
      }
    }
    advanced.push(arg);
  }
  return { controls, advanced };
}

export function startingControls(settings, probe) {
  const { controls, advanced } = parse(settings.argv);
  if (probe?.playlist && !controls.album) controls.album = probe.title;
  return { controls, advancedText: advanced.map(quote).join(' ') };
}

export function quote(token) {
  return /^[\w@%+=:,./-]+$/.test(token) ? token : "'" + token.replace(/'/g, "'\\''") + "'";
}

export function splitArgs(text) {
  const tokens = [];
  let current = null;
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (/\s/.test(char)) {
      if (current !== null) tokens.push(current);
      current = null;
      continue;
    }
    current ??= '';
    if (char === "'") {
      const end = text.indexOf("'", i + 1);
      if (end < 0) throw new Error('A single quote is not closed.');
      current += text.slice(i + 1, end);
      i = end;
    } else if (char === '"') {
      for (i++; i < text.length && text[i] !== '"'; i++) {
        if (text[i] === '\\' && '"\\$`'.includes(text[i + 1])) i++;
        current += text[i];
      }
      if (i >= text.length) throw new Error('A double quote is not closed.');
    } else if (char === '\\' && i + 1 < text.length) {
      current += text[++i];
    } else {
      current += char;
    }
  }
  if (current !== null) tokens.push(current);
  return tokens;
}
