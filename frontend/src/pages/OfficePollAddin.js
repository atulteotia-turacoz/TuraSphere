import React, { useState, useEffect, useCallback } from 'react';
import { Loader, AlertCircle, Settings, BarChart3 } from 'lucide-react';
import { getPresentState } from '../services/api';
import { LivePollView } from './PollPresentPage';

/**
 * PowerPoint content add-in (/office/poll). Inserted on a slide via
 * Insert → My Add-ins; the chosen poll + question are saved inside the .pptx
 * (Office document settings), so the slide shows live results in the slideshow.
 * Opened in a plain browser it still works, keeping the choice in localStorage.
 */
const OFFICE_JS = 'https://appsforoffice.microsoft.com/lib/1/hosted/office.js';
const KEY_SETTING = 'tqPresentKey';
const Q_SETTING = 'tqQuestion';

function loadOffice() {
  return new Promise((resolve) => {
    if (window.Office) { window.Office.onReady(resolve); return; }
    // office.js blanks history.pushState/replaceState, which React Router needs.
    const { pushState, replaceState } = window.history;
    const s = document.createElement('script');
    s.src = OFFICE_JS;
    s.onload = () => {
      window.history.pushState = window.history.pushState || pushState;
      window.history.replaceState = window.history.replaceState || replaceState;
      window.Office.onReady(resolve);
    };
    s.onerror = () => resolve(null);
    document.head.appendChild(s);
  });
}

const settingsApi = () => window.Office?.context?.document?.settings || null;

function readSaved() {
  const st = settingsApi();
  if (st) return { key: st.get(KEY_SETTING) || '', question: st.get(Q_SETTING) };
  try { return JSON.parse(localStorage.getItem('tq_office_poll') || '{}'); } catch { return {}; }
}

function writeSaved(key, question) {
  const st = settingsApi();
  if (st) {
    st.set(KEY_SETTING, key);
    st.set(Q_SETTING, question);
    return new Promise((res) => st.saveAsync(() => res()));
  }
  localStorage.setItem('tq_office_poll', JSON.stringify({ key, question }));
  return Promise.resolve();
}

// Accepts the full presenter link (…/present/KEY?q=2) or the bare key.
function parseKey(input) {
  const v = (input || '').trim();
  const m = v.match(/\/present\/([^/?#\s]+)/);
  return m ? m[1] : v;
}

export default function OfficePollAddin() {
  const [ready, setReady] = useState(false);
  const [saved, setSaved] = useState({ key: '', question: null });
  const [editing, setEditing] = useState(false);
  const [inEditView, setInEditView] = useState(true);
  const [link, setLink] = useState('');
  const [poll, setPoll] = useState(null);
  const [question, setQuestion] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    loadOffice().then(() => {
      if (!alive) return;
      const s = readSaved();
      setSaved({ key: s.key || '', question: s.question ?? null });
      const doc = window.Office?.context?.document;
      if (doc?.getActiveViewAsync) {
        doc.getActiveViewAsync((r) => setInEditView(r.value !== 'read'));
        doc.addHandlerAsync?.(window.Office.EventType.ActiveViewChanged, (e) => setInEditView(e.activeView !== 'read'));
      }
      setReady(true);
    });
    return () => { alive = false; };
  }, []);

  const lookup = useCallback(async () => {
    const key = parseKey(link);
    if (!key) { setError('Paste the presenter link from the Polling page'); return; }
    setBusy(true); setError('');
    try {
      const res = await getPresentState(key);
      setPoll({ key, ...res.data });
      setQuestion(link.match(/[?&]q=(\d+)/)?.[1] ?? '0');
    } catch (err) {
      setError(err.response?.status === 404 ? 'That presenter link is not valid.' : 'Could not reach TuraQuant.');
    } finally { setBusy(false); }
  }, [link]);

  const save = async () => {
    const q = question === 'live' ? null : parseInt(question, 10);
    await writeSaved(poll.key, q);
    setSaved({ key: poll.key, question: q });
    setEditing(false); setPoll(null); setLink('');
  };

  if (!ready) {
    return <div style={{ height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Loader size={24} className="spinning" /></div>;
  }

  if (saved.key && !editing) {
    return (
      <div style={{ height: '100vh', position: 'relative' }}>
        <LivePollView presentKey={saved.key} fixedQuestion={saved.question} embed />
        {inEditView && (
          <button type="button" onClick={() => setEditing(true)} title="Choose another poll or question"
            style={{ position: 'absolute', bottom: 8, left: '50%', transform: 'translateX(-50%)', display: 'inline-flex', alignItems: 'center', gap: 6,
              padding: '5px 12px', fontSize: 12, borderRadius: 999, border: '1px solid #CBD5E1', background: '#fff', cursor: 'pointer', zIndex: 20 }}>
            <Settings size={13} /> Change poll
          </button>
        )}
      </div>
    );
  }

  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#F8FAFC', padding: 20,
      fontFamily: 'Inter, "Segoe UI", system-ui, sans-serif' }}>
      <div style={{ width: '100%', maxWidth: 480, background: '#fff', border: '1px solid #E2E8F0', borderRadius: 14, padding: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
          <BarChart3 size={22} color="#3EA151" />
          <h2 style={{ margin: 0, fontSize: 18 }}>Add a live poll to this slide</h2>
        </div>
        <p style={{ color: '#64748B', fontSize: 13, margin: '0 0 16px' }}>
          In TuraQuant → Polling, open <strong>Present → Copy presenter link</strong> and paste it here.
        </p>
        {!poll ? (
          <form onSubmit={(e) => { e.preventDefault(); lookup(); }}>
            <input className="form-control" value={link} onChange={e => setLink(e.target.value)} placeholder="https://…/present/…" autoFocus
              style={{ width: '100%', padding: '9px 12px', fontSize: 14, border: '1px solid #CBD5E1', borderRadius: 8, boxSizing: 'border-box', marginBottom: 12 }} />
            <button type="submit" disabled={busy} style={{ width: '100%', padding: 10, border: 'none', borderRadius: 8, background: '#3EA151', color: '#fff', fontWeight: 600, cursor: 'pointer' }}>
              {busy ? 'Loading…' : 'Continue'}
            </button>
          </form>
        ) : (
          <>
            <div style={{ fontWeight: 600, marginBottom: 8 }}>{poll.title}</div>
            <label style={{ fontSize: 13, color: '#475569', display: 'block', marginBottom: 6 }}>Question on this slide</label>
            <select value={question} onChange={e => setQuestion(e.target.value)}
              style={{ width: '100%', padding: '9px 10px', fontSize: 14, border: '1px solid #CBD5E1', borderRadius: 8, marginBottom: 14 }}>
              {(poll.questions || []).map((q, i) => <option key={i} value={String(i)}>Q{i + 1}. {q.title}</option>)}
              <option value="live">Follow the live question</option>
            </select>
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" onClick={save} style={{ flex: 1, padding: 10, border: 'none', borderRadius: 8, background: '#3EA151', color: '#fff', fontWeight: 600, cursor: 'pointer' }}>Insert</button>
              <button type="button" onClick={() => setPoll(null)} style={{ padding: '10px 14px', border: '1px solid #CBD5E1', borderRadius: 8, background: '#fff', cursor: 'pointer' }}>Back</button>
            </div>
          </>
        )}
        {error && <div style={{ marginTop: 12, color: '#B91C1C', fontSize: 13, display: 'flex', gap: 6, alignItems: 'center' }}><AlertCircle size={14} /> {error}</div>}
        {editing && saved.key && (
          <button type="button" onClick={() => { setEditing(false); setPoll(null); }}
            style={{ marginTop: 12, background: 'none', border: 'none', color: '#64748B', cursor: 'pointer', fontSize: 13 }}>Cancel</button>
        )}
      </div>
    </div>
  );
}
