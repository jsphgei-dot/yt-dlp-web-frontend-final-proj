import { forwardRef, useEffect, useState } from 'react';
import { api } from './api.js';
import { build, splitArgs, startingControls } from './argv.js';
import Options, { Field } from './Options.jsx';

const SettingsDialog = forwardRef(function SettingsDialog({ settings, root, onSaved }, ref) {
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const dialog = ref.current;
    const reset = () => {
      const { controls, advancedText } = startingControls(settings);
      setDraft({ destination: settings.destination, concurrency: settings.concurrency, controls, advancedText });
      setError('');
    };
    reset();
    dialog.addEventListener('close', reset);
    return () => dialog.removeEventListener('close', reset);
  }, [settings, ref]);

  async function save(event) {
    event.preventDefault();
    try {
      const saved = await api('/settings', {
        method: 'PUT',
        body: { destination: draft.destination, concurrency: draft.concurrency, argv: build(draft.controls, splitArgs(draft.advancedText)) },
      });
      onSaved(saved);
      ref.current.close();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <dialog ref={ref} aria-labelledby="settings-title">
      {draft && (
        <form onSubmit={save}>
          <div className="stack" style={{ gap: 16 }}>
            <h2 id="settings-title" className="headline-small">Settings</h2>
            <p className="body-medium">Defaults for new Batches. You can still change them on the Preview screen.</p>
          </div>
          {error && <p className="banner" role="alert">{error}</p>}
          <Field label="Default Destination" help={`A folder inside the Download Root${root ? ', ' + root : ''}.`}>
            {(props) => <input {...props} required value={draft.destination} onChange={(event) => setDraft({ ...draft, destination: event.target.value })} />}
          </Field>
          <Field label="Downloads at once">
            {(props) => (
              <select {...props} value={draft.concurrency} onChange={(event) => setDraft({ ...draft, concurrency: Number(event.target.value) })}>
                {[1, 2, 3, 4].map((count) => <option key={count}>{count}</option>)}
              </select>
            )}
          </Field>
          <Options controls={draft.controls} onChange={(controls) => setDraft({ ...draft, controls })} />
          <div className="actions">
            <button type="button" className="btn text" onClick={() => ref.current.close()}>Cancel</button>
            <button className="btn text">Save</button>
          </div>
        </form>
      )}
    </dialog>
  );
});

export default SettingsDialog;
