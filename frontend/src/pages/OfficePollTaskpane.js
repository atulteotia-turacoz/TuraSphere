import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Loader, AlertCircle, BarChart3, Search, ChevronRight, Plus, X, LogOut, ArrowLeft,
  ListChecks, MessageSquareText, CheckCircle2, Radio, ExternalLink, Play, Square, RefreshCw,
} from 'lucide-react';
import {
  addinLogin, addinPolls, addinCreatePoll, addinSlide, getAddinToken, clearAddinToken,
  getPresentState, controlPresent,
} from '../services/api';
import { loadOffice } from '../utils/officeLoader';

/**
 * PowerPoint side panel (/office/taskpane), opened from Home → TuraQuant Poll, like
 * Slido. Screens: your polls (with "+ Create poll"), the create form, and one poll's
 * page with its questions and live results. Insert adds a new slide after the current
 * one that already holds the TuraQuant Slide Results add-in set to that question.
 */
const GREEN = '#3EA151';
const INK = '#0F172A';
const MUTED = '#64748B';
// colorScheme light: in Mac dark mode Office's web view would otherwise paint inputs black.
const input = { width: '100%', padding: '8px 10px', fontSize: 13, border: '1px solid #CBD5E1', borderRadius: 7, boxSizing: 'border-box', fontFamily: 'inherit', background: '#fff', color: INK, colorScheme: 'light' };
const primaryBtn = { width: '100%', padding: '9px 10px', border: 'none', borderRadius: 7, background: GREEN, color: '#fff', fontWeight: 600, cursor: 'pointer', fontSize: 13, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 6 };
const ghostBtn = { padding: '5px 9px', border: '1px solid #CBD5E1', borderRadius: 6, background: '#fff', color: INK, cursor: 'pointer', fontSize: 12, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap' };
const linkBtn = { padding: 0, background: 'none', border: 'none', color: MUTED, cursor: 'pointer', fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 };
const label = { display: 'block', fontSize: 12, fontWeight: 600, color: '#475569', margin: '12px 0 5px' };
const card = { background: '#fff', border: '1px solid #E2E8F0', borderRadius: 10 };

const STATUS = {
  active: { text: 'Live', bg: '#DCFCE7', color: '#166534' },
  draft: { text: 'Draft', bg: '#F1F5F9', color: '#475569' },
  closed: { text: 'Closed', bg: '#FEE2E2', color: '#991B1B' },
};
const StatusPill = ({ status }) => {
  const s = STATUS[status] || STATUS.draft;
  return <span style={{ fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 999, background: s.bg, color: s.color }}>{s.text}</span>;
};

const canInsert = () => !!window.Office?.context?.requirements?.isSetSupported?.('PowerPointApi', '1.2') && !!window.PowerPoint;

// Insert after the current slide, then go to it. PowerPoint only starts an add-in when
// its slide is on screen, so without this the new slide looks blank until clicked.
async function insertSlide(base64) {
  await window.PowerPoint.run(async (ctx) => {
    const before = ctx.presentation.slides;
    before.load('items/id');
    await ctx.sync();
    const known = new Set(before.items.map(s => s.id));

    ctx.presentation.insertSlidesFromBase64(base64, { formatting: 'KeepSourceFormatting' });
    await ctx.sync();

    try {
      const after = ctx.presentation.slides;
      after.load('items/id');
      await ctx.sync();
      const index = after.items.findIndex(s => !known.has(s.id));
      if (index < 0) return;
      if (window.Office.context.requirements.isSetSupported('PowerPointApi', '1.5')) {
        ctx.presentation.setSelectedSlides([after.items[index].id]);
        await ctx.sync();
      } else {
        await new Promise(res => window.Office.context.document.goToByIdAsync(index + 1, window.Office.GoToType.Index, () => res()));
      }
    } catch { /* the slide is in; moving to it is only a nicety */ }
  });
}

const errText = (err, fallback) => {
  const d = err?.response?.data?.detail;
  if (typeof d === 'string') return d;
  if (err?.code || err?.message?.includes?.('PowerPoint')) return `PowerPoint could not insert the slide (${err.message}).`;
  return fallback;
};

export default function OfficePollTaskpane() {
  const [ready, setReady] = useState(false);
  const [inOffice, setInOffice] = useState(false);
  const [signedIn, setSignedIn] = useState(() => !!getAddinToken());
  const [userName, setUserName] = useState('');
  const [creds, setCreds] = useState({ email: '', password: '' });
  // view: 'list' | 'create' | 'poll'
  const [view, setView] = useState('list');
  const [openId, setOpenId] = useState(null);
  const [createFor, setCreateFor] = useState(null); // poll id to add a question to, or null = new poll
  const [polls, setPolls] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    loadOffice().then((info) => {
      setInOffice(!!info && !!window.Office?.context?.document);
      setReady(true);
    });
  }, []);

  const signOut = () => { clearAddinToken(); setSignedIn(false); setPolls(null); setUserName(''); setView('list'); };

  const loadPolls = useCallback(() => addinPolls()
    .then(r => { setPolls(r.data.polls || []); setUserName(r.data.name || ''); })
    .catch(err => {
      if (err.response?.status === 401) { signOut(); setError('Please sign in again.'); }
      else { setPolls(p => p || []); setError('Could not load your polls.'); }
    }), []);

  useEffect(() => { if (ready && signedIn && polls === null) loadPolls(); }, [ready, signedIn, polls, loadPolls]);

  const go = (v, id = null) => { setView(v); setOpenId(id); setError(''); setNotice(''); };

  const signIn = async (e) => {
    e.preventDefault();
    setBusy('signin'); setError('');
    try {
      const res = await addinLogin(creds.email.trim(), creds.password);
      setUserName(res.data.name || '');
      setCreds({ email: '', password: '' });
      setPolls(null);
      setSignedIn(true);
    } catch (err) { setError(errText(err, 'Could not reach TuraQuant.')); }
    finally { setBusy(''); }
  };

  // Insert one slide per question (null = a slide that follows the live question).
  const insert = async (poll, questions, busyKey) => {
    setError(''); setNotice('');
    if (!inOffice || !canInsert()) {
      setError(inOffice
        ? 'This PowerPoint is too old to insert slides from an add-in. Update Office, or use Live Polls → Download PowerPoint.'
        : 'Open this panel inside PowerPoint (Home → TuraQuant Poll) to insert slides.');
      return false;
    }
    setBusy(busyKey);
    try {
      // Insert from the last one, so they end up in order after the current slide.
      for (const q of [...questions].reverse()) {
        const res = await addinSlide(poll.id, q);
        await insertSlide(res.data.base64);
      }
      setNotice(questions.length > 1 ? `${questions.length} slides added after the current slide.` : 'Slide added after the current slide.');
      return true;
    } catch (err) { setError(errText(err, 'Could not insert the slide.')); return false; }
    finally { setBusy(''); }
  };

  const created = async (poll, qi) => {
    // Show the poll straight away (its questions + results), then insert its slide.
    setPolls(ps => [poll, ...(ps || []).filter(p => p.id !== poll.id)]);
    go('poll', poll.id);
    await insert(poll, [qi], `q${poll.id}-${qi}`);
    loadPolls();
  };

  if (!ready) {
    return <div style={{ height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Loader size={22} className="spinning" /></div>;
  }

  const openPoll = (polls || []).find(p => p.id === openId);

  return (
    <div style={{ minHeight: '100vh', background: '#F8FAFC', fontFamily: 'Inter, "Segoe UI", system-ui, sans-serif', color: INK, fontSize: 13, colorScheme: 'light' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 14px', background: '#fff', borderBottom: '1px solid #E2E8F0' }}>
        <BarChart3 size={20} color={GREEN} />
        <strong style={{ fontSize: 15, flex: 1 }}>TuraQuant Poll</strong>
        {signedIn && <button type="button" onClick={signOut} style={linkBtn} title={userName ? `Signed in as ${userName}` : 'Sign out'}><LogOut size={13} /> Sign out</button>}
      </div>

      <div style={{ padding: 14 }}>
        {!signedIn ? (
          <form onSubmit={signIn} style={{ ...card, padding: 16 }}>
            <h3 style={{ margin: '0 0 4px', fontSize: 15 }}>Sign in</h3>
            <p style={{ margin: '0 0 12px', color: MUTED, fontSize: 12 }}>Use your TuraQuant account. This computer stays signed in.</p>
            <input type="email" value={creds.email} onChange={e => setCreds({ ...creds, email: e.target.value })} placeholder="Email" autoFocus required style={{ ...input, marginBottom: 8 }} autoComplete="username" />
            <input type="password" value={creds.password} onChange={e => setCreds({ ...creds, password: e.target.value })} placeholder="Password" required style={{ ...input, marginBottom: 12 }} autoComplete="current-password" />
            <button type="submit" disabled={busy === 'signin'} style={primaryBtn}>{busy === 'signin' ? 'Signing in…' : 'Sign in'}</button>
          </form>
        ) : view === 'create' ? (
          <CreatePanel polls={polls || []} pollId={createFor} busy={busy} setBusy={setBusy} setError={setError}
            onBack={() => (createFor ? go('poll', createFor) : go('list'))} onCreated={created} />
        ) : view === 'poll' && openPoll ? (
          <PollPanel poll={openPoll} busy={busy} onBack={() => { go('list'); loadPolls(); }} onInsert={insert}
            onAddQuestion={() => { setCreateFor(openPoll.id); go('create'); }} setError={setError} />
        ) : (
          <ListPanel polls={polls} userName={userName} onOpen={(p) => go('poll', p.id)}
            onCreate={() => { setCreateFor(null); go('create'); }} onRefresh={() => setPolls(null)} />
        )}

        {notice && <div style={{ marginTop: 12, color: '#166534', background: '#DCFCE7', borderRadius: 7, padding: '8px 10px', fontSize: 12, display: 'flex', gap: 6, alignItems: 'center' }}><CheckCircle2 size={14} /> {notice}</div>}
        {error && <div style={{ marginTop: 12, color: '#B91C1C', background: '#FEE2E2', borderRadius: 7, padding: '8px 10px', fontSize: 12, display: 'flex', gap: 6, alignItems: 'flex-start' }}><AlertCircle size={14} style={{ flexShrink: 0, marginTop: 1 }} /> {error}</div>}
      </div>
    </div>
  );
}

function ListPanel({ polls, userName, onOpen, onCreate, onRefresh }) {
  const [search, setSearch] = useState('');
  const s = search.trim().toLowerCase().replace(/^#/, '');
  const rows = (polls || []).filter(p => !s || (p.title || '').toLowerCase().includes(s) || (p.join_code || '').includes(s));

  return (
    <>
      {userName && <div style={{ color: MUTED, fontSize: 12, marginBottom: 10 }}>Signed in as <strong style={{ color: INK }}>{userName}</strong></div>}
      <button type="button" onClick={onCreate} style={{ ...primaryBtn, padding: '11px 10px', fontSize: 14, marginBottom: 14 }}>
        <Plus size={16} /> Create poll
      </button>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
        <strong style={{ fontSize: 13 }}>Your polls</strong>
        <button type="button" onClick={onRefresh} style={linkBtn} title="Reload your polls"><RefreshCw size={12} /> Refresh</button>
      </div>
      {polls === null ? (
        <div style={{ padding: 24, textAlign: 'center' }}><Loader size={18} className="spinning" /></div>
      ) : (
        <>
          {polls.length > 3 && (
            <div style={{ position: 'relative', marginBottom: 8 }}>
              <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by name or code" style={{ ...input, paddingRight: 30 }} />
              <Search size={14} color="#94A3B8" style={{ position: 'absolute', right: 9, top: '50%', transform: 'translateY(-50%)' }} />
            </div>
          )}
          {!rows.length && (
            <div style={{ ...card, padding: 20, textAlign: 'center', color: MUTED, fontSize: 12 }}>
              {polls.length ? 'No polls match.' : 'No polls yet. Click "Create poll" to make your first one.'}
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {rows.map(p => (
              <button key={p.id} type="button" onClick={() => onOpen(p)}
                style={{ ...card, display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: '10px 12px', cursor: 'pointer', textAlign: 'left', color: INK }}>
                <span style={{ flex: 1, minWidth: 0 }}>
                  <span style={{ display: 'block', fontWeight: 600, fontSize: 13, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.title}</span>
                  <span style={{ fontSize: 11, color: MUTED }}>#{p.join_code} · {p.questions.length} question{p.questions.length !== 1 ? 's' : ''}</span>
                </span>
                <StatusPill status={p.status} />
                <ChevronRight size={15} color="#94A3B8" />
              </button>
            ))}
          </div>
        </>
      )}
    </>
  );
}

function CreatePanel({ polls, pollId, busy, setBusy, setError, onBack, onCreated }) {
  const [type, setType] = useState('choice');
  const [pollName, setPollName] = useState('');
  const [title, setTitle] = useState('');
  const [options, setOptions] = useState(['', '']);
  const [multi, setMulti] = useState(false);
  const [target, setTarget] = useState(pollId ? String(pollId) : 'new');
  const existing = polls.find(p => String(p.id) === target);

  const setOpt = (i, v) => setOptions(options.map((o, j) => (j === i ? v : o)));

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    const opts = options.map(o => o.trim()).filter(Boolean);
    if (!title.trim()) { setError('Type the question.'); return; }
    if (type === 'choice' && opts.length < 2) { setError('Add at least two options.'); return; }
    setBusy('create');
    try {
      const res = await addinCreatePoll({
        title: target === 'new' ? pollName.trim() || null : null,
        poll_id: target === 'new' ? null : Number(target),
        question: { title: title.trim(), type, options: type === 'choice' ? opts : [], allow_multiple: multi },
      });
      setBusy('');
      await onCreated(res.data.poll, res.data.question);
    } catch (err) { setError(errText(err, 'Could not create the poll.')); setBusy(''); }
  };

  return (
    <>
      <button type="button" onClick={onBack} style={{ ...linkBtn, marginBottom: 10 }}><ArrowLeft size={13} /> Back</button>
      <form onSubmit={submit} style={{ ...card, padding: 14 }}>
        <h3 style={{ margin: '0 0 10px', fontSize: 15 }}>{existing ? `Add a question to “${existing.title}”` : 'Create poll'}</h3>

        {!pollId && (
          <>
            <label style={{ ...label, marginTop: 0 }}>Save to</label>
            <select value={target} onChange={e => setTarget(e.target.value)} style={input}>
              <option value="new">A new poll</option>
              {polls.map(p => <option key={p.id} value={String(p.id)}>Add to: {p.title} (#{p.join_code})</option>)}
            </select>
            {target === 'new' && (
              <>
                <label style={label}>Poll name <span style={{ fontWeight: 400, color: '#94A3B8' }}>(optional)</span></label>
                <input value={pollName} onChange={e => setPollName(e.target.value)} placeholder="e.g. Advisory board, Day 1" style={input} />
              </>
            )}
          </>
        )}

        <label style={label}>Question type</label>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
          {[['choice', 'Multiple choice', ListChecks], ['text', 'Open text', MessageSquareText]].map(([k, t, Icon]) => (
            <button key={k} type="button" onClick={() => setType(k)}
              style={{ padding: '8px 6px', borderRadius: 8, cursor: 'pointer', fontSize: 12, fontWeight: 600, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5,
                border: `1.5px solid ${type === k ? GREEN : '#E2E8F0'}`, background: type === k ? '#F0FDF4' : '#fff', color: type === k ? '#166534' : '#475569' }}>
              <Icon size={15} /> {t}
            </button>
          ))}
        </div>

        <label style={label}>Question</label>
        <textarea value={title} onChange={e => setTitle(e.target.value)} rows={2} placeholder="What would you like to ask?" style={{ ...input, resize: 'vertical' }} />

        {type === 'choice' && (
          <>
            <label style={label}>Options</label>
            {options.map((o, i) => (
              <div key={i} style={{ display: 'flex', gap: 6, alignItems: 'center', marginBottom: 6 }}>
                <span style={{ width: 22, height: 22, borderRadius: '50%', background: GREEN, color: '#fff', fontSize: 11, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{String.fromCharCode(65 + i)}</span>
                <input value={o} onChange={e => setOpt(i, e.target.value)} placeholder={`Option ${i + 1}`} style={input} />
                {options.length > 2 && (
                  <button type="button" onClick={() => setOptions(options.filter((_, j) => j !== i))} style={{ ...linkBtn, padding: 2 }} title="Remove option"><X size={14} /></button>
                )}
              </div>
            ))}
            {options.length < 10 && (
              <button type="button" onClick={() => setOptions([...options, ''])} style={{ ...linkBtn, color: GREEN, fontWeight: 600 }}><Plus size={13} /> Add option</button>
            )}
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 10, fontSize: 12, color: '#475569', cursor: 'pointer' }}>
              <input type="checkbox" checked={multi} onChange={e => setMulti(e.target.checked)} style={{ colorScheme: 'light' }} /> Allow more than one answer
            </label>
          </>
        )}

        <button type="submit" disabled={busy === 'create'} style={{ ...primaryBtn, marginTop: 14 }}>
          {busy === 'create' ? <><Loader size={14} className="spinning" /> Creating…</> : <><Plus size={14} /> Create and insert slide</>}
        </button>
      </form>
    </>
  );
}

// One poll: its questions with live results (refreshed every 3 s), voting controls, insert.
function PollPanel({ poll, busy, onBack, onInsert, onAddQuestion, setError }) {
  const [live, setLive] = useState(null);
  const [ctl, setCtl] = useState(false);
  const inFlight = useRef(false);

  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try { const r = await getPresentState(poll.present_token); setLive(r.data); }
    catch { /* keep the last results; retry on the next tick */ }
    finally { inFlight.current = false; }
  }, [poll.present_token]);

  useEffect(() => {
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [load]);

  const control = async (data) => {
    setCtl(true); setError('');
    try { const r = await controlPresent(poll.present_token, data); setLive(r.data); }
    catch (err) { setError(errText(err, 'Could not update the poll.')); }
    finally { setCtl(false); }
  };

  const questions = live?.questions || poll.questions;
  const status = live?.status || poll.status;
  const liveQ = live ? live.live_question : poll.live_question;

  return (
    <>
      <button type="button" onClick={onBack} style={{ ...linkBtn, marginBottom: 10 }}><ArrowLeft size={13} /> All polls</button>

      <div style={{ ...card, padding: 12, marginBottom: 10 }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
          <strong style={{ flex: 1, fontSize: 14, lineHeight: 1.3 }}>{live?.title || poll.title}</strong>
          <StatusPill status={status} />
        </div>
        <div style={{ fontSize: 12, color: MUTED, margin: '4px 0 10px' }}>
          Join code <strong style={{ color: INK, letterSpacing: 0.5 }}>#{poll.join_code}</strong> · {live ? `${live.total_votes} response${live.total_votes !== 1 ? 's' : ''}` : '…'}
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          {status === 'active' ? (
            <button type="button" disabled={ctl} onClick={() => control({ status: 'closed', question: null })} style={{ ...ghostBtn, flex: 1, justifyContent: 'center', color: '#991B1B' }}>
              <Square size={12} /> Stop voting
            </button>
          ) : (
            <button type="button" disabled={ctl} onClick={() => control({ status: 'active' })} style={{ ...primaryBtn, flex: 1, padding: '6px 9px', fontSize: 12 }}>
              <Play size={12} /> Start voting
            </button>
          )}
          <a href={`${window.location.origin}/present/${poll.present_token}`} target="_blank" rel="noreferrer" style={{ ...ghostBtn, textDecoration: 'none' }} title="Open the full-screen presenter view">
            <ExternalLink size={12} /> Presenter
          </a>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {questions.map((q, i) => (
          <QuestionCard key={i} q={q} i={i} live={live} isLive={liveQ === i} busy={busy} ctl={ctl}
            onInsert={() => onInsert(poll, [i], `q${poll.id}-${i}`)}
            onToggleLive={() => control({ question: liveQ === i ? null : i })} />
        ))}
      </div>

      <button type="button" onClick={onAddQuestion} style={{ ...ghostBtn, width: '100%', justifyContent: 'center', marginTop: 10, padding: '8px 9px', color: GREEN, borderColor: GREEN }}>
        <Plus size={13} /> Add question
      </button>
      <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
        {questions.length > 1 && (
          <button type="button" disabled={!!busy} onClick={() => onInsert(poll, questions.map((_, i) => i), `all${poll.id}`)} style={{ ...ghostBtn, flex: 1, justifyContent: 'center' }}>
            {busy === `all${poll.id}` ? <Loader size={12} className="spinning" /> : <Plus size={12} />} Insert all {questions.length}
          </button>
        )}
        <button type="button" disabled={!!busy} onClick={() => onInsert(poll, [null], `live${poll.id}`)} style={{ ...ghostBtn, flex: 1, justifyContent: 'center' }}
          title="One slide that always shows whichever question is live">
          {busy === `live${poll.id}` ? <Loader size={12} className="spinning" /> : <Radio size={12} />} Follow-live slide
        </button>
      </div>
    </>
  );
}

function QuestionCard({ q, i, live, isLive, busy, ctl, onInsert, onToggleLive }) {
  const isText = q.type === 'text';
  const opts = (q.options || []).map((o, oi) => (typeof o === 'string' ? o : (o?.text || `Option ${String.fromCharCode(65 + oi)}`)));
  const tally = live?.tallies?.[String(i)] || {};
  const answered = live?.respondents?.[String(i)] || 0;
  const texts = live?.text_answers?.[String(i)] || [];
  const insertKey = busy && busy.endsWith(`-${i}`) && busy.startsWith('q');

  return (
    <div style={{ ...card, padding: 12, borderColor: isLive ? GREEN : '#E2E8F0', boxShadow: isLive ? '0 0 0 1px #3EA151' : 'none' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 6, marginBottom: 8 }}>
        {isText ? <MessageSquareText size={14} color={MUTED} style={{ marginTop: 2, flexShrink: 0 }} /> : <ListChecks size={14} color={MUTED} style={{ marginTop: 2, flexShrink: 0 }} />}
        <span style={{ flex: 1, fontWeight: 600, fontSize: 13, lineHeight: 1.35 }}>Q{i + 1}. {q.title}</span>
        {isLive && <span style={{ fontSize: 10, fontWeight: 700, color: '#DC2626', background: '#FEE2E2', padding: '2px 7px', borderRadius: 999, whiteSpace: 'nowrap' }}>● LIVE</span>}
      </div>

      {isText ? (
        texts.length ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 140, overflowY: 'auto' }}>
            {texts.slice(0, 20).map((t, k) => (
              <div key={k} style={{ fontSize: 12, background: '#F8FAFC', borderRadius: 6, padding: '5px 8px' }}>
                {t.text}{t.voter_name && <span style={{ color: '#94A3B8' }}> · {t.voter_name}</span>}
              </div>
            ))}
          </div>
        ) : <div style={{ fontSize: 12, color: '#94A3B8' }}>No answers yet.</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {opts.map((o, oi) => {
            const n = tally[String(oi)] || 0;
            const pct = answered ? Math.round((n / answered) * 100) : 0;
            return (
              <div key={oi}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 2, gap: 8 }}>
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{String.fromCharCode(65 + oi)}. {o}</span>
                  <span style={{ color: MUTED, whiteSpace: 'nowrap' }}>{n} · {pct}%</span>
                </div>
                <div style={{ height: 7, background: '#F1F5F9', borderRadius: 999, overflow: 'hidden' }}>
                  <div style={{ width: `${pct}%`, height: '100%', background: GREEN, borderRadius: 999, transition: 'width .4s' }} />
                </div>
              </div>
            );
          })}
        </div>
      )}
      <div style={{ fontSize: 11, color: '#94A3B8', marginTop: 6 }}>{answered} answer{answered !== 1 ? 's' : ''}</div>

      <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
        <button type="button" disabled={!!busy} onClick={onInsert} style={{ ...ghostBtn, flex: 1, justifyContent: 'center' }}>
          {insertKey ? <Loader size={12} className="spinning" /> : <Plus size={12} />} Insert slide
        </button>
        <button type="button" disabled={ctl} onClick={onToggleLive}
          style={{ ...ghostBtn, flex: 1, justifyContent: 'center', ...(isLive ? { color: '#991B1B' } : { background: GREEN, borderColor: GREEN, color: '#fff' }) }}
          title={isLive ? 'Stop showing this question on phones' : 'Show this question on every phone now'}>
          {isLive ? <><Square size={12} /> Stop</> : <><Play size={12} /> Make live</>}
        </button>
      </div>
    </div>
  );
}
