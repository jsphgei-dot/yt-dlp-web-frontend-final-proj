import { useId, useState } from 'react';
import Icon from './Icon.jsx';

const AUDIO_FORMATS = ['mp3', 'm4a'];
const FOLDER_NAMES = { album: 'Artist / Album / 01 Title', artist: 'Artist / Title', title: 'Title' };
const PART_NAMES = { artist: 'Artist', title: 'Title', album: 'Album', track_number: 'Track number', skip: 'Skip' };

export function Field({ label, help, error, children }) {
  const id = useId();
  return (
    <div className={'field' + (error ? ' invalid' : '')}>
      <div className="box">
        <label htmlFor={id}>{label}</label>
        {children({ id, 'aria-describedby': help || error ? id + '-help' : undefined, 'aria-invalid': error ? true : undefined })}
      </div>
      {(error || help) && <p id={id + '-help'} className="body-small">{error || help}</p>}
    </div>
  );
}

function ListField({ label, help, values, onChange, trim, mono }) {
  const [text, setText] = useState(values.join(','));
  return (
    <Field label={label} help={help}>
      {(props) => (
        <input
          {...props}
          className={mono ? 'mono' : undefined}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            const items = event.target.value.split(',').map((item) => (trim ? item.trim() : item));
            onChange(items.filter((item) => item !== ''));
          }}
        />
      )}
    </Field>
  );
}

export function Segmented({ label, value, options, onChange }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {Object.entries(options).map(([key, name]) => (
        <button key={key} type="button" aria-pressed={value === key} onClick={() => onChange(key)}>
          {value === key && <Icon name="check" size={18} />}
          {name}
        </button>
      ))}
    </div>
  );
}

export default function Options({ controls, onChange, showAlbum }) {
  const set = (changes) => onChange({ ...controls, ...changes });
  const setPart = (index, part) => set({ parts: controls.parts.map((old, i) => (i === index ? part : old)) });

  return (
    <>
      <Segmented label="Download type" value={controls.type} options={{ audio: 'Audio', video: 'Video' }} onChange={(type) => set({ type })} />

      {controls.type === 'audio' && (
        <Field label="Audio format">
          {(props) => (
            <select {...props} value={controls.audioFormat} onChange={(event) => set({ audioFormat: event.target.value })}>
              {[...new Set([...AUDIO_FORMATS, controls.audioFormat])].map((format) => <option key={format}>{format}</option>)}
            </select>
          )}
        </Field>
      )}

      <label className="switch">
        Remove text in brackets
        <input type="checkbox" role="switch" checked={controls.removeBrackets} onChange={(event) => set({ removeBrackets: event.target.checked })} />
        <span className="track" aria-hidden="true" />
      </label>

      <ListField label="Also remove" help="Separate several with commas." values={controls.removeText} trim onChange={(removeText) => set({ removeText })} />
      <ListField label="Title separator" help="Separate several with commas. Leave blank to keep the full title." values={controls.separators} mono onChange={(separators) => set({ separators })} />

      <fieldset className="stack" style={{ margin: 0, padding: 0, border: 0, gap: 16 }}>
        <legend style={{ marginBottom: 16, fontSize: 14, fontWeight: 500 }}>Title parts, in order</legend>
        <div className="stack" style={{ gap: 16 }}>
          {controls.parts.map((part, index) => (
            <div key={index} className="part">
              <Field label={`Part ${index + 1}`}>
                {(props) => (
                  <select {...props} value={part} onChange={(event) => setPart(index, event.target.value)}>
                    {Object.entries(PART_NAMES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                  </select>
                )}
              </Field>
              <button type="button" className="icon-btn" aria-label={`Remove part ${index + 1}`} onClick={() => set({ parts: controls.parts.filter((_, i) => i !== index) })}>
                <Icon name="close" />
              </button>
            </div>
          ))}
        </div>
        <div className="row">
          <button type="button" className="btn tonal" style={{ paddingLeft: 16 }} onClick={() => set({ parts: [...controls.parts, 'skip'] })}>
            <Icon name="add" size={18} />
            Add part
          </button>
        </div>
      </fieldset>

      {showAlbum && (
        <Field label="Album (optional)">
          {(props) => <input {...props} value={controls.album} onChange={(event) => set({ album: event.target.value })} />}
        </Field>
      )}

      <Field label="Folder layout" help={controls.folder ? undefined : 'Set by -o in Advanced Arguments.'}>
        {(props) => (
          <select {...props} value={controls.folder ?? ''} onChange={(event) => set({ folder: event.target.value || null })}>
            {Object.entries(FOLDER_NAMES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            {!controls.folder && <option value="">Custom</option>}
          </select>
        )}
      </Field>
    </>
  );
}
