import { useEffect, useState } from 'react';
import { api } from './api.js';
import { build, splitArgs, startingControls } from './argv.js';
import Icon from './Icon.jsx';
import Options, { Field } from './Options.jsx';

export default function Preview({ batch, settings, onQueued }) {
  const { source, probe } = batch;
  const [start] = useState(() => startingControls(settings, probe));
  const [controls, setControls] = useState(start.controls);
  const [advancedText, setAdvancedText] = useState(start.advancedText);
  const [destination, setDestination] = useState(settings.destination);
  const [included, setIncluded] = useState(() => probe.items.map(() => true));
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  let argv = null;
  let advancedError = '';
  try {
    argv = build(controls, splitArgs(advancedText));
  } catch (err) {
    advancedError = err.message;
  }
  const argvKey = JSON.stringify(argv);

  useEffect(() => {
    if (!argv) return;
    const timer = setTimeout(() => {
      api('/preview', { method: 'POST', body: { argv, items: probe.items } }).then(
        (result) => {
          setRows(result);
          setError('');
        },
        (err) => setError(err.message),
      );
    }, 300);
    return () => clearTimeout(timer);
  }, [argvKey, probe]);

  const chosen = probe.items.filter((_, index) => included[index]);

  async function queue() {
    setBusy(true);
    try {
      await api('/batches', { method: 'POST', body: { source, title: probe.title, argv, destination, items: chosen } });
      onQueued();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <div className="split">
        <div className="stack">
          <a href="#/" style={{ fontSize: 14, lineHeight: '20px', fontWeight: 500 }}>Back to link</a>
          <h1 className="headline-medium">{probe.title}</h1>
          <p className="body-medium">
            {probe.playlist ? `Playlist · ${probe.items.length} Items` : 'Single Item'}{probe.uploader ? ` · ${probe.uploader}` : ''}
          </p>
        </div>
        <button type="button" className="btn filled" style={{ paddingLeft: 16 }} disabled={busy || !argv || chosen.length === 0} onClick={queue}>
          <Icon name="download" size={18} />
          Add {chosen.length} {chosen.length === 1 ? 'Item' : 'Items'} to queue
        </button>
      </div>
      {error && <p className="banner" role="alert">{error}</p>}

      <div className="columns">
        <section className="card options" aria-labelledby="options-title">
          <h2 id="options-title" className="title-large">Options</h2>
          <Options controls={controls} onChange={setControls} showAlbum />
          <Field label="Destination" help="A folder inside the Download Root.">
            {(props) => <input {...props} value={destination} onChange={(event) => setDestination(event.target.value)} />}
          </Field>
        </section>

        <div>
          <section className="card" aria-labelledby="items-title">
            <div className="stack">
              <h2 id="items-title" className="title-large">Items</h2>
              <p className="body-medium">Preview from the title and channel. Tags read from the full video page can differ.</p>
            </div>
            <div className="scroll-x">
              <table>
                <thead>
                  <tr>
                    <th scope="col" style={{ width: 40 }}>
                      <input
                        type="checkbox"
                        aria-label="Include all Items"
                        checked={chosen.length === probe.items.length}
                        onChange={(event) => setIncluded(probe.items.map(() => event.target.checked))}
                      />
                    </th>
                    <th scope="col">#</th>
                    <th scope="col">Artist</th>
                    <th scope="col">Title</th>
                    <th scope="col">Album</th>
                    <th scope="col">Saved as</th>
                  </tr>
                </thead>
                <tbody>
                  {probe.items.map((item, index) => {
                    const row = rows[index] ?? {};
                    return (
                      <tr key={index}>
                        <td>
                          <input
                            type="checkbox"
                            aria-label={`Include ${item.title}`}
                            checked={included[index]}
                            onChange={(event) => setIncluded(included.map((old, i) => (i === index ? event.target.checked : old)))}
                          />
                        </td>
                        <td>{row.track_number ?? item.playlist_index ?? ''}</td>
                        <td>{row.artist}</td>
                        <td style={{ fontWeight: 500 }}>{row.track ?? row.title ?? item.title}</td>
                        <td>{row.album}</td>
                        <td className="path mono">{row.path}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card" aria-labelledby="argv-title">
            <div className="stack">
              <h2 id="argv-title" className="title-large">Argument Vector</h2>
              <p className="body-medium">The exact yt-dlp command this Batch runs. The options edit it.</p>
            </div>
            <pre className="vector mono">{argv ? ['yt-dlp', ...argv].map(quote).join(' ') : 'Fix the Advanced Arguments to see the command.'}</pre>
            <Field label="Advanced Arguments" help="Any other yt-dlp options. They stay in the vector as typed." error={advancedError}>
              {(props) => <textarea {...props} className="mono" rows={3} value={advancedText} onChange={(event) => setAdvancedText(event.target.value)} />}
            </Field>
          </section>
        </div>
      </div>
    </main>
  );
}
