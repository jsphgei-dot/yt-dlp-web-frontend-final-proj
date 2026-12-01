import { useEffect, useRef, useState } from 'react';
import { api } from './api.js';
import Icon from './Icon.jsx';

function normalizeQueue(data) {
  if (Array.isArray(data)) {
    return { paused: false, items: data };
  }
  return { paused: Boolean(data?.paused), items: data?.items ?? [] };
}

export default function Queue({ concurrency }) {
  const [items, setItems] = useState([]);
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState('');
  const versionRef = useRef(0);

  function applyState(data) {
    const next = normalizeQueue(data);
    setItems(next.items);
    setPaused(next.paused);
  }

  useEffect(() => {
    const load = () => {
      if (document.hidden) return;
      const expected = versionRef.current;
      api('/queue').then(
        (data) => {
          if (expected === versionRef.current) {
            setError('');
            applyState(data);
          }
        },
        (err) => {
          if (expected === versionRef.current) setError(err.message);
        }
      );
    };
    load();
    const timer = setInterval(load, 1000);
    return () => clearInterval(timer);
  }, []);

  async function cancel(id) {
    versionRef.current += 1;
    setItems((prev) => {
      const remaining = prev.filter((item) => item.id !== id);
      if (remaining.length === 0) setPaused(false);
      return remaining;
    });
    try {
      await api(`/items/${id}/cancel`, { method: 'POST' });
    } catch (err) {
      setError(err.message);
    }
  }

  async function togglePauseAll() {
    versionRef.current += 1;
    setError('');
    try {
      const data = await api(paused ? '/queue/resume' : '/queue/pause', { method: 'POST' });
      applyState(data);
    } catch (err) {
      setError(err.message);
    }
  }

  async function cancelAll() {
    versionRef.current += 1;
    setError('');
    setItems([]);
    setPaused(false);
    try {
      const data = await api('/queue/cancel', { method: 'POST' });
      applyState(data);
    } catch (err) {
      setError(err.message);
    }
  }

  const running = items.filter((item) => item.status === 'running').length;
  const pausedCount = items.filter((item) => item.status === 'paused').length;
  const waiting = items.length - running - pausedCount;

  const summary = !items.length
    ? 'Nothing is downloading.'
    : paused
      ? `Queue paused (${items.length} ${items.length === 1 ? 'item' : 'items'} held).`
      : `${running} downloading and ${waiting} waiting.`;

  return (
    <main className="page narrow">
      <div className="split">
        <div className="stack">
          <h1 className="headline-medium">Queue</h1>
          <p className="body-medium" aria-live="polite">
            {summary} Downloads run {concurrency} at a time.
          </p>
        </div>
        <div className="row">
          <button
            type="button"
            className="btn tonal"
            disabled={items.length === 0 && !paused}
            onClick={togglePauseAll}
          >
            <Icon name={paused ? 'play' : 'pause'} size={18} />
            {paused ? 'Resume all' : 'Pause all'}
          </button>
          <button
            type="button"
            className="btn danger-tonal"
            disabled={items.length === 0}
            onClick={cancelAll}
          >
            <Icon name="close" size={18} />
            Cancel all
          </button>
        </div>
      </div>
      {error && <p className="banner" role="alert">{error}</p>}
      {items.length > 0 && (
        <ul className="list">
          {items.map((item) => (
            <li key={item.id}>
              <div className="grow">
                <div className="split" style={{ alignItems: 'baseline', gap: 8 }}>
                  <span>{item.title}</span>
                  <span className="body-medium">
                    {item.status === 'running' && item.stage.startsWith('Fetching') ? `${item.stage} · ${item.percent}%` : item.stage}
                  </span>
                </div>
                <div className="progress" role="progressbar" aria-label={item.title} aria-valuemin="0" aria-valuemax="100" aria-valuenow={item.percent}>
                  <div className={'bar' + (item.status === 'paused' ? ' paused' : '')} style={{ width: `${item.percent}%` }} />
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
