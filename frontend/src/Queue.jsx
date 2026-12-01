import { useEffect, useState } from 'react';
import { api } from './api.js';
import Icon from './Icon.jsx';

export default function Queue({ concurrency }) {
  const [items, setItems] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = () => !document.hidden && api('/queue').then(setItems, (err) => setError(err.message));
    load();
    const timer = setInterval(load, 1000);
    return () => clearInterval(timer);
  }, []);

  async function cancel(id) {
    setItems(items.filter((item) => item.id !== id));
    await api(`/items/${id}/cancel`, { method: 'POST' }).catch(() => {});
  }

  const running = items.filter((item) => item.status === 'running').length;
  return (
    <main className="page narrow">
      <div className="stack">
        <h1 className="headline-medium">Queue</h1>
        <p className="body-medium" aria-live="polite">
          {items.length ? `${running} downloading and ${items.length - running} waiting.` : 'Nothing is downloading.'} Downloads run {concurrency} at a time.
        </p>
      </div>
      {error && <p className="banner" role="alert">{error}</p>}
      {items.length > 0 && (
        <ul className="list">
          {items.map((item) => (
            <li key={item.id}>
              <div className="grow">
                <div className="split" style={{ alignItems: 'baseline', gap: 8 }}>
                  <span>{item.title}</span>
                  <span className="body-medium">{item.status === 'running' && item.stage.startsWith('Fetching') ? `${item.stage} · ${item.percent}%` : item.stage}</span>
                </div>
                <div className="progress" role="progressbar" aria-label={item.title} aria-valuemin="0" aria-valuemax="100" aria-valuenow={item.percent}>
                  <div className="bar" style={{ width: `${item.percent}%` }} />
                  <div className="track" />
                </div>
                <span className="body-medium">{item.batch} · Item {item.number} of {item.total}</span>
              </div>
              <button type="button" className="icon-btn" aria-label={`Cancel ${item.title}`} onClick={() => cancel(item.id)}>
                <Icon name="close" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
