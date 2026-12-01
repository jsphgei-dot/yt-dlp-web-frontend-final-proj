import { useEffect, useRef, useState } from 'react';
import { api } from './api.js';
import { DEFAULT_CONTROLS, build } from './argv.js';
import History from './History.jsx';
import Icon from './Icon.jsx';
import Input from './Input.jsx';
import Preview from './Preview.jsx';
import Queue from './Queue.jsx';
import SettingsDialog from './SettingsDialog.jsx';

const SCREENS = { download: { label: 'Download', hash: '#/' }, queue: { label: 'Queue', hash: '#/queue' }, history: { label: 'History', hash: '#/history' } };

function useHash() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  return hash;
}

export default function App() {
  const hash = useHash();
  const [batch, setBatch] = useState(null);
  const [settings, setSettings] = useState(null);
  const [root, setRoot] = useState('');
  const [error, setError] = useState('');
  const dialog = useRef(null);

  const keepSettings = (loaded) => setSettings({ ...loaded, argv: loaded.argv ?? build(DEFAULT_CONTROLS) });
  useEffect(() => {
    api('/settings').then(keepSettings, (err) => setError(err.message));
    api('/root').then((result) => setRoot(result.root), () => {});
  }, []);

  async function openHistoryFolder() {
    try {
      await api('/history/open-folder', { method: 'POST' });
    } catch (err) {
      setError(err.message);
    }
  }

  const screen = hash.startsWith('#/queue') ? 'queue' : hash.startsWith('#/history') ? 'history' : hash.startsWith('#/preview') && batch ? 'preview' : 'download';
  const section = screen === 'preview' ? 'download' : screen;
  useEffect(() => {
    document.title = `${screen === 'preview' ? batch.probe.title : SCREENS[screen].label} · Web yt-dlp`;
  }, [screen, batch]);

  return (
    <div className="layout">
      <nav className="rail" aria-label="Main">
        {Object.entries(SCREENS).map(([key, { label, hash: href }]) => (
          <a key={key} href={href} aria-current={section === key ? 'page' : undefined}>
            <span className="indicator"><Icon name={key} /></span>
            {label}
          </a>
        ))}
        <button type="button" onClick={openHistoryFolder} title={root ? `Open ${root}` : 'Open history folder'}>
          <span className="indicator"><Icon name="folder" /></span>
          Folder
        </button>
        <button type="button" disabled={!settings} onClick={() => dialog.current.showModal()}>
          <span className="indicator"><Icon name="settings" /></span>
          Settings
        </button>
      </nav>
      {error && <main className="page"><p className="banner" role="alert">{error}</p></main>}
      {settings && screen === 'download' && <Input onProbed={(probed) => { setBatch(probed); window.location.hash = '#/preview'; }} />}
      {settings && screen === 'preview' && <Preview key={batch.source + batch.probe.title} batch={batch} settings={settings} onQueued={() => { window.location.hash = '#/queue'; }} />}
      {screen === 'queue' && <Queue concurrency={settings?.concurrency ?? 1} />}
      {screen === 'history' && <History root={root} />}
      {settings && <SettingsDialog ref={dialog} settings={settings} root={root} onSaved={keepSettings} />}
    </div>
  );
}
