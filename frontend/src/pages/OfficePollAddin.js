import React, { useState, useEffect, useCallback } from 'react';
import { Loader, AlertCircle, Settings, BarChart3, Search, ChevronRight, ArrowLeft } from 'lucide-react';
import { getPresentState, addinLogin, addinPolls, getAddinToken, clearAddinToken } from '../services/api';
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

// Load office.js exactly once per page. React runs effects twice in development, and a
// second copy of office.js crashes ("Cannot redefine property: context").
let officePromise = null;
function loadOffice() {
  if (officePromise) return officePromise;
  officePromise = new Promise((resolve) => {
    const done = () => {
      try { window.Office.onReady(resolve); } catch { resolve(null); }
    };
    if (window.Office) { done(); return; }
    // office.js blanks history.pushState/replaceState, which React Router needs.
    const { pushState, replaceState } = window.history;
    const s = document.createElement('script');
    s.src = OFFICE_JS;
    s.onload = () => {
      window.history.pushState = window.history.pushState || pushState;
      window.history.replaceState = window.history.replaceState || replaceState;
      done();
    };
    s.onerror = () => resolve(null);
    document.head.appendChild(s);
  });
  return officePromise;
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

const input = { width: '100%', padding: '9px 12px', fontSize: 14, border: '1px solid #CBD5E1', borderRadius: 8, boxSizing: 'border-box', marginBottom: 10 };
const primaryBtn = { width: '100%', padding: 10, border: 'none', borderRadius: 8, background: '#3EA151', color: '#fff', fontWeight: 600, cursor: 'pointer', fontSize: 14 };
const linkBtn = { display: 'inline-flex', alignItems: 'center', gap: 4, padding: 0, background: 'none', border: 'none', color: '#64748B', cursor: 'pointer', fontSize: 13 };
const hint = { color: '#64748B', fontSize: 13, margin: '0 0 14px' };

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
  // Sign-in + poll picker (the simple path); pasting a presenter link stays as a fallback.
  const [signedIn, setSignedIn] = useState(() => !!getAddinToken());
  const [userName, setUserName] = useState('');
  const [creds, setCreds] = useState({ email: '', password: '' });
  const [polls, setPolls] = useState(null);
  const [search, setSearch] = useState('');
  const [pasteMode, setPasteMode] = useState(false);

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

  const signOut = () => {
    clearAddinToken();
    setSignedIn(false); setPolls(null); setPoll(null); setUserName('');
  };

  // Signed in once on this device; the add-in keeps its own token for a year.
  const signIn = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try {
      const res = await addinLogin(creds.email.trim(), creds.password);
      setUserName(res.data.name || '');
      setCreds({ email: '', password: '' });
      setPolls(null);
      setSignedIn(true);
    } catch (err) {
      const msg = err.response?.data?.detail;
      setError(typeof msg === 'string' ? msg : 'Could not reach TuraQuant.');
    } finally { setBusy(false); }
  };

  // Load the user's polls once signed in and the picker is showing.
  const needPolls = ready && signedIn && !pasteMode && !poll && polls === null && (!saved.key || editing);
  useEffect(() => {
    if (!needPolls) return;
    addinPolls()
      .then(r => { setPolls(r.data.polls || []); setUserName(r.data.name || ''); })
      .catch(err => {
        if (err.response?.status === 401) { signOut(); setError('Please sign in again.'); }
        else { setPolls([]); setError('Could not load your polls.'); }
      });
  }, [needPolls]); // eslint-disable-line react-hooks/exhaustive-deps

  const choosePoll = (p) => {
    setError('');
    setPoll({ key: p.present_token, title: p.title, questions: p.questions });
    setQuestion(p.live_question !== null && p.live_question !== undefined ? 'live' : '0');
  };

  const lookup = useCallback(async () => {
    const key = parseKey(link);
    if (!key) { setError('Paste the presenter link from Live Polls'); return; }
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
    setEditing(false); setPoll(null); setLink(''); setPolls(null); setSearch('');
  };

  if (!ready) {
    return <div style={{ height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Loader size={24} className="spinning" /></div>;
  }

  if (saved.key && !editing) {
    return (
      <div style={{ height: '100vh', position: 'relative' }}>
        <LivePollView presentKey={saved.key} fixedQuestion={saved.question} embed autoActivate={!inEditView} />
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
        {poll ? (
          <>
            <button type="button" onClick={() => setPoll(null)} style={linkBtn}><ArrowLeft size={13} /> Back</button>
            <div style={{ fontWeight: 600, margin: '10px 0 8px' }}>{poll.title}</div>
            <label style={{ fontSize: 13, color: '#475569', display: 'block', marginBottom: 6 }}>Question on this slide</label>
            <select value={question} onChange={e => setQuestion(e.target.value)}
              style={{ width: '100%', padding: '9px 10px', fontSize: 14, border: '1px solid #CBD5E1', borderRadius: 8, marginBottom: 14 }}>
              {(poll.questions || []).map((q, i) => <option key={i} value={String(i)}>Q{i + 1}. {q.title}</option>)}
              <option value="live">Follow the live question</option>
            </select>
            <button type="button" onClick={save} style={primaryBtn}>Insert on this slide</button>
          </>
        ) : pasteMode ? (
          <form onSubmit={(e) => { e.preventDefault(); lookup(); }}>
            <p style={hint}>Paste the presenter link from <strong>Live Polls → Copy presenter link</strong>.</p>
            <input value={link} onChange={e => setLink(e.target.value)} placeholder="https://…/present/…" autoFocus style={input} />
            <button type="submit" disabled={busy} style={primaryBtn}>{busy ? 'Loading…' : 'Continue'}</button>
            <button type="button" onClick={() => { setPasteMode(false); setError(''); }} style={{ ...linkBtn, marginTop: 10 }}>
              <ArrowLeft size={13} /> Sign in and pick a poll instead
            </button>
          </form>
        ) : !signedIn ? (
          <form onSubmit={signIn}>
            <p style={hint}>Sign in once with your TuraQuant account. This device stays signed in.</p>
            <input type="email" value={creds.email} onChange={e => setCreds({ ...creds, email: e.target.value })} placeholder="Email" autoFocus required style={input} autoComplete="username" />
            <input type="password" value={creds.password} onChange={e => setCreds({ ...creds, password: e.target.value })} placeholder="Password" required style={input} autoComplete="current-password" />
            <button type="submit" disabled={busy} style={primaryBtn}>{busy ? 'Signing in…' : 'Sign in'}</button>
            <button type="button" onClick={() => { setPasteMode(true); setError(''); }} style={{ ...linkBtn, marginTop: 10 }}>
              Or paste a presenter link
            </button>
          </form>
        ) : (
          <>
            <p style={hint}>Pick the poll to show on this slide.</p>
            <div style={{ position: 'relative', marginBottom: 10 }}>
              <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by name or code" style={{ ...input, marginBottom: 0, paddingRight: 34 }} />
              <Search size={15} color="#94A3B8" style={{ position: 'absolute', right: 11, top: '50%', transform: 'translateY(-50%)' }} />
            </div>
            <div style={{ maxHeight: 260, overflowY: 'auto', border: '1px solid #E2E8F0', borderRadius: 10 }}>
              {polls === null ? (
                <div style={{ padding: 24, textAlign: 'center' }}><Loader size={18} className="spinning" /></div>
              ) : (() => {
                const q = search.trim().toLowerCase().replace(/^#/, '');
                const rows = polls.filter(p => !q || (p.title || '').toLowerCase().includes(q) || (p.join_code || '').includes(q));
                if (!rows.length) return <div style={{ padding: 20, textAlign: 'center', color: '#64748B', fontSize: 13 }}>{polls.length ? 'No polls match.' : 'No polls with questions yet. Create one in TuraQuant first.'}</div>;
                return rows.map(p => (
                  <button key={p.id} type="button" onClick={() => choosePoll(p)}
                    style={{ display: 'flex', alignItems: 'center', gap: 10, width: '100%', padding: '11px 14px', border: 'none', borderBottom: '1px solid #F1F5F9', background: '#fff', cursor: 'pointer', textAlign: 'left' }}>
                    <span style={{ flex: 1, minWidth: 0 }}>
                      <span style={{ display: 'block', fontWeight: 600, fontSize: 14, color: '#0F172A', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.title}</span>
                      <span style={{ fontSize: 12, color: '#64748B' }}>#{p.join_code} · {p.questions.length} question{p.questions.length !== 1 ? 's' : ''}{p.status === 'active' ? ' · open' : ''}</span>
                    </span>
                    <ChevronRight size={16} color="#94A3B8" />
                  </button>
                ));
              })()}
            </div>
            <button type="button" onClick={signOut} style={{ ...linkBtn, marginTop: 10 }}>{userName ? `Signed in as ${userName} · ` : ''}Sign out</button>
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
