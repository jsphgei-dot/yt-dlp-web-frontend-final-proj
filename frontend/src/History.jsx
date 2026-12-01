import { useEffect, useState } from 'react';
import { api } from './api.js';
import Icon from './Icon.jsx';

const FILTERS = { all: 'All', completed: 'Completed', failed: 'Failed' };

export default function History() {
  const [entries, setEntries] = useState(null);
  const [filter, setFilter] = useState('all');
  const [error, setError] = useState('');

  const load = () => api('/history').then(setEntries, (err) => setError(err.message));
  useEffect(() => {
    load();
  }, []);

  async function remove(entry, deleteFile) {
    if (deleteFile && !window.confirm(`Delete ${entry.path} from the server? This cannot be undone.`)) return;
    try {
      await api(`/history/${entry.id}?delete_file=${deleteFile}`, { method: 'DELETE' });
      load();
    } catch (err) {
      setError(err.message);
    }
  }

  const shown = (entries ?? []).filter((entry) => filter === 'all' || entry.status === filter);
  return (
    <main className="page narrow">
      <div className="stack">
        <h1 className="headline-medium">History</h1>
        <p className="body-medium">Finished and failed downloads. Removing an entry keeps the file unless you delete it too.</p>
      </div>
      <div className="row" role="group" aria-label="Filter">
        {Object.entries(FILTERS).map(([key, name]) => (
          <button key={key} type="button" className="chip" aria-pressed={filter === key} onClick={() => setFilter(key)}>
            {filter === key && <Icon name="check" size={18} />}
            {name}
          </button>
        ))}
      </div>
      {error && <p className="banner" role="alert">{error}</p>}
      {entries && shown.length === 0 && <p className="body-medium empty">No downloads here yet.</p>}
      {shown.length > 0 && (
        <ul className="list">
          {shown.map((entry) => (
            <li key={entry.id}>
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
              <div className="row">
                <button type="button" className="btn text" onClick={() => remove(entry, false)}>Remove entry</button>
                {entry.path && <button type="button" className="btn text danger" onClick={() => remove(entry, true)}>Delete file</button>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
