import { useEffect, useState } from 'react';
import { api } from './api.js';
import Icon from './Icon.jsx';

const FILTERS = { all: 'All', completed: 'Completed', failed: 'Failed' };

export default function History({ root = '' }) {
  const [entries, setEntries] = useState(null);
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [playingId, setPlayingId] = useState(null);

  const load = () => api('/history').then(setEntries, (err) => setError(err.message));
  useEffect(() => {
    load();
  }, []);

  async function play(entry) {
    setError('');
    setNotice('');
    setPlayingId(entry.id);
    try {
      const result = await api(`/history/${entry.id}/play`, { method: 'POST' });
      setNotice(`Opened "${result.title}" in your default player.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setPlayingId(null);
    }
  }

  async function openFolder() {
    setError('');
    setNotice('');
    try {
      const result = await api('/history/open-folder', { method: 'POST' });
      setNotice(`Opened history folder: ${result.opened}`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function remove(entry, deleteFile) {
    if (deleteFile && !window.confirm(`Delete ${entry.path} from the server? This cannot be undone.`)) return;
    setError('');
    try {
      await api(`/history/${entry.id}?delete_file=${deleteFile}`, { method: 'DELETE' });
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  const normalizedQuery = query.trim().toLowerCase();
  const shown = (entries ?? []).filter((entry) => {
    if (filter !== 'all' && entry.status !== filter) return false;
    if (normalizedQuery && !(entry.title || '').toLowerCase().includes(normalizedQuery)) return false;
    return true;
  });

  return (
    <main className="page narrow">
      <div className="split">
        <div className="stack">
          <h1 className="headline-medium">History</h1>
          <p className="body-medium">
            Click a finished download to play it in your default player. Removing an entry keeps the file unless you delete it too.
          </p>
        </div>
        <button type="button" className="btn tonal" onClick={openFolder} title={root || 'Open history folder in Explorer'}>
          <Icon name="folder" size={18} />
          Open history folder
        </button>
      </div>

      <div className="field search-field">
        <div className="box">
          <label htmlFor="history-search">Search by video title</label>
          <span className="search-leading" aria-hidden="true"><Icon name="search" size={20} /></span>
          <input
            id="history-search"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Type a video title..."
            autoComplete="off"
          />
          {query && (
            <button
              type="button"
              className="icon-btn search-clear"
              aria-label="Clear search"
              onClick={() => setQuery('')}
            >
              <Icon name="close" size={18} />
            </button>
          )}
        </div>
      </div>

      <div className="split" style={{ alignItems: 'center' }}>
        <div className="row" role="group" aria-label="Filter">
          {Object.entries(FILTERS).map(([key, name]) => (
            <button key={key} type="button" className="chip" aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {filter === key && <Icon name="check" size={18} />}
              {name}
            </button>
          ))}
        </div>
        {entries && (
          <span className="body-small">
            {normalizedQuery ? `Showing ${shown.length} of ${entries.length}` : `${shown.length} ${shown.length === 1 ? 'entry' : 'entries'}`}
          </span>
        )}
      </div>

      {error && <p className="banner" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}

      {entries && shown.length === 0 && (
        <div className="empty stack" style={{ alignItems: 'center', gap: 12 }}>
          <p className="body-medium">
            {normalizedQuery ? `No history entries match "${query.trim()}".` : 'No downloads here yet.'}
          </p>
          {normalizedQuery && (
            <button type="button" className="btn tonal" onClick={() => setQuery('')}>Clear search</button>
          )}
        </div>
      )}

      {shown.length > 0 && (
        <ul className="list">
          {shown.map((entry) => {
            const playable = entry.status === 'completed' && Boolean(entry.path);
            return (
              <li key={entry.id}>
                {playable ? (
                  <button
                    type="button"
                    className="history-item-btn"
                    disabled={playingId === entry.id}
                    onClick={() => play(entry)}
                    title={`Play "${entry.title}" in default player`}
                  >
                    <span className="avatar play-avatar">
                      <Icon name="play" />
                    </span>
                    <span className="grow" style={{ gap: 2 }}>
                      <span className="history-title">{entry.title}</span>
                      <span className="body-medium">
                        Completed · {new Date(entry.finished_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}
                      </span>
                      <span className="body-small mono ellipsis" title={entry.path}>{entry.path}</span>
                    </span>
                  </button>
                ) : (
                  <div className="history-item-static">
                    <span className={'avatar' + (entry.status === 'failed' ? ' error' : '')}>
                      <Icon name={entry.status === 'failed' ? 'error' : 'check'} />
                    </span>
                    <div className="grow" style={{ gap: 2 }}>
                      <span>{entry.title}</span>
                      <span className="body-medium">
                        {entry.status === 'failed' ? 'Failed' : 'Completed'} · {new Date(entry.finished_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}
                      </span>
                      <span className="body-small mono ellipsis" title={entry.path || entry.error}>{entry.path || entry.error}</span>
                    </div>
                  </div>
                )}
                <div className="row">
                  <button type="button" className="btn text" onClick={() => remove(entry, false)}>Remove entry</button>
                  {entry.path && <button type="button" className="btn text danger" onClick={() => remove(entry, true)}>Delete file</button>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </main>
  );
}
