import { useState } from 'react';
import { api } from './api.js';
import { Field } from './Options.jsx';

export default function Input({ onProbed }) {
  const [source, setSource] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onProbed({ source: source.trim(), probe: await api('/probe', { method: 'POST', body: { source } }) });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page centered">
      <div className="stack" style={{ gap: 8 }}>
        <h1 className="display-small">Download from a link</h1>
        <p className="body-medium" style={{ fontSize: 16, lineHeight: '24px' }}>
          Paste a video, playlist or channel link. You can check the tags and folders before anything downloads.
        </p>
      </div>
      <form className="card" onSubmit={submit}>
        <div className="row" style={{ alignItems: 'flex-start', gap: 16 }}>
          <div style={{ flex: '1 1 360px', minWidth: 0 }}>
            <Field label="Source Link" help={busy ? 'Checking the link.' : 'Checking reads the title and track list without downloading.'} error={error}>
              {(props) => <input {...props} type="url" required autoFocus value={source} onChange={(event) => setSource(event.target.value)} />}
            </Field>
          </div>
          <button className="btn filled tall" disabled={busy}>{busy ? 'Checking' : 'Check link'}</button>
        </div>
      </form>
    </main>
  );
}
