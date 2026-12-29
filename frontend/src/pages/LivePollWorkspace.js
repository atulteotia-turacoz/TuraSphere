import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import AddinInstallButton from '../components/polls/AddinInstallButton';
import {
  ArrowLeft, Play, Download, Copy, CheckCircle, Radio, Square, Eye, EyeOff, Lock, Unlock,
  ListChecks, MessageSquare, Users, Loader, AlertCircle, Edit3, Monitor, Presentation, Puzzle, QrCode,
} from 'lucide-react';
import {
  getPoll, getPresentState, controlPresent, downloadPollPptx, pollQrUrl, officeAddinManifestUrl,
} from '../services/api';
import { ChoiceResults, TextResults } from './PollPresentPage';

const REFRESH_MS = 2000;
const pick = (obj, k) => (obj ? (obj[k] ?? obj[String(k)]) : undefined);
// Long questions get a smaller title so the options stay in view.
const titleSize = (t, [s, m, l]) => ((t || '').length > 100 ? l : (t || '').length > 55 ? m : s);

function CopyButton({ text, label, primary = false }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className={`btn btn-sm ${primary ? 'btn-primary' : 'btn-outline'}`}
      onClick={(e) => { e.stopPropagation(); navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1800); }}>
      {done ? <><CheckCircle size={13} /> Copied</> : <><Copy size={13} /> {label}</>}
    </button>
  );
}

function Steps({ items }) {
  return (
    <ol style={{ listStyle: 'none', padding: 0, margin: '0 0 14px', display: 'flex', flexDirection: 'column', gap: 8 }}>
      {items.map((t, i) => (
        <li key={i} style={{ display: 'flex', gap: 10, alignItems: 'flex-start', fontSize: '0.86rem', color: 'var(--color-text-secondary)' }}>
          <span style={{ flexShrink: 0, width: 22, height: 22, borderRadius: '50%', background: 'var(--color-primary-bg)', color: 'var(--color-primary)',
            fontSize: '0.75rem', fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{i + 1}</span>
          <span style={{ paddingTop: 2 }}>{t}</span>
        </li>
      ))}
    </ol>
  );
}

function ShareCard({ icon: Icon, title, children }) {
  return (
    <div className="card" style={{ padding: 20, display: 'flex', flexDirection: 'column' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
        <span style={{ width: 34, height: 34, borderRadius: 9, background: 'var(--color-primary-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Icon size={17} style={{ color: 'var(--color-primary)' }} />
        </span>
        <h3 style={{ margin: 0, fontSize: '1rem', fontWeight: 600 }}>{title}</h3>
      </div>
      {children}
    </div>
  );
}

export default function LivePollWorkspace() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [poll, setPoll] = useState(null);
  const [live, setLive] = useState(null);
  const [selected, setSelected] = useState(0);
  const [hidden, setHidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  const followedLive = useRef(false);

  useEffect(() => {
    getPoll(id).then(r => setPoll(r.data)).catch(err => {
      setError(err.response?.status === 404 ? 'Poll not found.' : 'Failed to load the poll.');
    });
  }, [id]);

  const key = poll?.present_token;
  const refresh = useCallback(async () => {
    if (!key || inFlight.current) return;
    inFlight.current = true;
    try {
      const r = await getPresentState(key);
      setLive(r.data);
      // On first load, preview whichever question is already live.
      if (!followedLive.current && r.data.live_question !== null && r.data.live_question !== undefined) {
        setSelected(r.data.live_question);
      }
      followedLive.current = true;
    } catch { /* next tick retries */ }
    finally { inFlight.current = false; }
  }, [key]);

  useEffect(() => {
    if (!key) return undefined;
    refresh();
    const t = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(t);
  }, [key, refresh]);

  const control = async (data) => {
    setBusy(true); setError('');
    try { const r = await controlPresent(key, data); setLive(r.data); }
    catch (err) { setError(err.response?.data?.detail || 'Could not update the live poll'); }
    finally { setBusy(false); }
  };

  const downloadPptx = async () => {
    setDownloading(true);
    try {
      const res = await downloadPollPptx(poll.id);
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${(poll.title || 'poll').replace(/[^\w\s-]+/g, '').trim().replace(/\s+/g, '_') || 'poll'}_live_poll.pptx`;
      a.click();
      URL.revokeObjectURL(url);
    } catch { setError('Failed to build the PowerPoint file'); }
    finally { setDownloading(false); }
  };

  if (!poll) {
    return (
      <div className="page container">
        {error
          ? <div className="alert alert-error"><AlertCircle size={16} /> {error} <Link to="/live-polls" style={{ marginLeft: 8 }}>Back to Live Polls</Link></div>
          : <div className="loading-container"><div className="spinner" /><p>Loading poll…</p></div>}
      </div>
    );
  }

  const questions = (live?.questions || poll.questions || []);
  const liveQ = live?.live_question ?? null;
  const status = live?.status || poll.status;
  const locked = status !== 'active';
  const origin = window.location.origin;
  const presentUrl = `${origin}/present/${poll.present_token}`;
  const joinUrl = `${origin}/join/${poll.join_code}`;
  const host = window.location.host;
  const q = questions[selected];
  const isSelLive = q && liveQ === selected && !locked;
  const qRespondents = pick(live?.respondents, selected) || 0;
  const totalVotes = live?.total_votes ?? poll.vote_count ?? 0;

  const statusPill = liveQ !== null && !locked
    ? { label: `Live · Q${liveQ + 1}`, bg: 'var(--color-error-bg)', color: 'var(--color-error-text)', icon: Radio }
    : !locked ? { label: 'Open for votes', bg: 'var(--color-success-bg)', color: 'var(--color-success-text)' }
      : { label: status === 'draft' ? 'Draft' : 'Closed', bg: 'var(--color-surface-raised)', color: 'var(--color-text-secondary)' };

  return (
    <div className="page container">
      {/* ── Header ── */}
      <button type="button" onClick={() => navigate('/live-polls')}
        style={{ background: 'none', border: 'none', padding: 0, marginBottom: 10, cursor: 'pointer', color: 'var(--color-text-secondary)',
          display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.88rem' }}>
        <ArrowLeft size={15} /> Live Polls
      </button>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16, flexWrap: 'wrap', marginBottom: 20 }}>
        <div style={{ minWidth: 0 }}>
          <h1 style={{ fontSize: '1.55rem', fontWeight: 700, margin: '0 0 8px' }}>{poll.title}</h1>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', fontSize: '0.88rem' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '4px 10px', borderRadius: 999, fontWeight: 600, background: statusPill.bg, color: statusPill.color }}>
              {statusPill.icon ? <statusPill.icon size={13} /> : <span style={{ width: 7, height: 7, borderRadius: '50%', background: 'currentColor' }} />}
              {statusPill.label}
            </span>
            <span style={{ fontWeight: 700, color: 'var(--color-text)' }}>#{poll.join_code}</span>
            <span style={{ color: 'var(--color-text-secondary)', display: 'inline-flex', alignItems: 'center', gap: 4 }}><ListChecks size={14} /> {questions.length} questions</span>
            <span style={{ color: 'var(--color-text-secondary)', display: 'inline-flex', alignItems: 'center', gap: 4 }}><Users size={14} /> {totalVotes} votes</span>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button data-perm="polling.export" className="btn btn-outline" onClick={downloadPptx} disabled={downloading || !questions.length}>
            {downloading ? <Loader size={15} className="spinning" /> : <Download size={15} />} PowerPoint
          </button>
          <button className="btn btn-primary" onClick={() => window.open(presentUrl, '_blank')} disabled={!questions.length}>
            <Play size={15} /> Present
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error" style={{ marginBottom: 16 }}><AlertCircle size={16} /> {error}</div>}

      {/* ── Questions | Preview ── */}
      <div className="lp-main" style={{ display: 'grid', gridTemplateColumns: '360px minmax(0, 1fr)', gap: 20, alignItems: 'start', marginBottom: 20 }}>
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '14px 18px', borderBottom: '1px solid var(--color-border-light)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontWeight: 600 }}>Questions <span style={{ color: 'var(--color-text-light)', fontWeight: 500 }}>({questions.length})</span></span>
            <Link to="/polling" style={{ fontSize: '0.82rem', display: 'inline-flex', alignItems: 'center', gap: 4 }}><Edit3 size={13} /> Edit</Link>
          </div>
          {questions.length === 0 && <div style={{ padding: 24, color: 'var(--color-text-secondary)', fontSize: '0.9rem' }}>This poll has no questions yet.</div>}
          {questions.map((qq, i) => {
            const isLive = liveQ === i && !locked;
            const isSel = selected === i;
            const n = pick(live?.respondents, i) || 0;
            const isText = qq.type === 'text';
            return (
              <div key={i} onClick={() => { setSelected(i); setHidden(false); }}
                style={{ display: 'flex', gap: 12, alignItems: 'flex-start', padding: '14px 18px', cursor: 'pointer',
                  borderBottom: '1px solid var(--color-border-light)',
                  borderLeft: `3px solid ${isSel ? 'var(--color-primary)' : 'transparent'}`,
                  background: isSel ? 'var(--color-primary-bg)' : 'transparent' }}>
                <span style={{ flexShrink: 0, width: 26, height: 26, borderRadius: 7, fontSize: '0.78rem', fontWeight: 700,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  background: isLive ? 'var(--color-error)' : 'var(--color-surface-raised)', color: isLive ? '#fff' : 'var(--color-text-secondary)' }}>
                  {i + 1}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 600, fontSize: '0.92rem', lineHeight: 1.35, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{qq.title}</div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 4, fontSize: '0.78rem', color: 'var(--color-text-secondary)' }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      {isText ? <MessageSquare size={12} /> : <ListChecks size={12} />} {isText ? 'Open text' : qq.allow_multiple ? 'Multiple choice' : 'Single choice'}
                    </span>
                    <span>{n} {isText ? 'answers' : 'votes'}</span>
                    {isLive && <span style={{ color: 'var(--color-error-text)', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 3 }}><Radio size={12} /> LIVE</span>}
                  </div>
                </div>
                <button type="button" disabled={busy}
                  title={isLive ? 'Stop: participants see the full poll again' : 'Make this question live for every participant'}
                  onClick={(e) => { e.stopPropagation(); setSelected(i); control({ question: isLive ? null : i }); }}
                  style={{ flexShrink: 0, width: 32, height: 32, borderRadius: '50%', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                    border: `1px solid ${isLive ? 'var(--color-error)' : 'var(--color-border)'}`,
                    background: isLive ? 'var(--color-error)' : 'var(--color-surface)', color: isLive ? '#fff' : 'var(--color-primary)' }}>
                  {isLive ? <Square size={12} fill="currentColor" /> : <Play size={14} fill="currentColor" />}
                </button>
              </div>
            );
          })}
        </div>

        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '12px 18px', borderBottom: '1px solid var(--color-border-light)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
              <Monitor size={16} style={{ color: 'var(--color-text-secondary)' }} /> Screen preview
              {q && <span style={{ fontWeight: 500, color: 'var(--color-text-light)' }}>· Q{selected + 1} of {questions.length}</span>}
            </span>
            {q && (
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {isSelLive
                  ? <button className="btn btn-sm btn-outline" disabled={busy} onClick={() => control({ question: null })}><Square size={12} /> Stop live</button>
                  : <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => control({ question: selected })}><Radio size={13} /> Make live</button>}
                <button className="btn btn-sm btn-outline" onClick={() => setHidden(h => !h)}>
                  {hidden ? <><Eye size={13} /> Show results</> : <><EyeOff size={13} /> Hide results</>}
                </button>
                <button className="btn btn-sm btn-outline" disabled={busy} onClick={() => control({ status: locked ? 'active' : 'closed' })}>
                  {locked ? <><Unlock size={13} /> Open voting</> : <><Lock size={13} /> Lock voting</>}
                </button>
              </div>
            )}
          </div>
          {/* 16:9 frame: what the audience sees on the big screen */}
          <div style={{ padding: 18, background: 'var(--color-bg)' }}>
            <div style={{ minHeight: 340, background: '#F8FAFC', borderRadius: 12, border: '1px solid var(--color-border-light)',
              boxShadow: '0 6px 24px rgba(15,23,42,.08)', overflow: 'hidden', display: 'flex', flexDirection: 'column', color: '#0F172A' }}>
              <div style={{ background: '#3EA151', color: '#fff', padding: '8px 16px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 13 }}>
                <span>Join at <strong>{host}/join</strong></span>
                <strong style={{ fontSize: 17 }}>#{poll.join_code}</strong>
              </div>
              <div style={{ flex: 1, padding: '18px 26px 24px', zoom: 0.72 }}>
                {!q ? (
                  <div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#64748B' }}>Add a question to preview it.</div>
                ) : (
                  <>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                      <span style={{ fontSize: 14, fontWeight: 700, color: '#3EA151', letterSpacing: 1 }}>QUESTION {selected + 1} OF {questions.length}</span>
                      {isSelLive && <span style={{ fontSize: 12, fontWeight: 700, color: '#DC2626', background: '#FEE2E2', padding: '2px 9px', borderRadius: 999 }}>● LIVE</span>}
                    </div>
                    <div style={{ fontSize: titleSize(q.title, [34, 29, 25]), fontWeight: 800, lineHeight: 1.25, marginBottom: 24 }}>{q.title}</div>
                    {q.type === 'text'
                      ? <TextResults answers={pick(live?.text_answers, selected) || []} hidden={hidden} />
                      : <ChoiceResults question={q} tallies={pick(live?.tallies, selected) || {}} respondents={qRespondents} hidden={hidden} />}
                  </>
                )}
              </div>
              <div style={{ borderTop: '1px solid #E2E8F0', padding: '6px 16px', fontSize: 12, color: '#64748B', display: 'flex', alignItems: 'center', gap: 6, background: '#fff' }}>
                <Users size={13} /> {qRespondents} {q?.type === 'text' ? 'responses' : 'voted'}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* ── Share & present ── */}
      <h2 style={{ fontSize: '1.05rem', fontWeight: 600, margin: '8px 0 12px' }}>Share & present</h2>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 16 }}>
        <ShareCard icon={QrCode} title="Audience joins">
          <div style={{ display: 'flex', gap: 16, alignItems: 'center', marginBottom: 14 }}>
            <img src={pollQrUrl(poll.token)} alt="QR code to join" style={{ width: 96, height: 96, borderRadius: 8, background: '#fff', border: '1px solid var(--color-border-light)', flexShrink: 0 }} />
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>Go to</div>
              <div style={{ fontSize: '0.9rem', fontWeight: 600, wordBreak: 'break-all' }}>{host}/join</div>
              <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', marginTop: 6 }}>and enter code</div>
              <div style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--color-primary)', letterSpacing: 1, lineHeight: 1.2 }}>#{poll.join_code}</div>
            </div>
          </div>
          <div className="lp-card-actions">
            <CopyButton text={joinUrl} label="Copy join link" />
            <CopyButton text={poll.join_code} label="Copy code" />
          </div>
        </ShareCard>

        <ShareCard icon={Presentation} title="PowerPoint slides">
          <Steps items={[
            'Download the deck: a join slide plus one slide per question.',
            'Start the slideshow as usual.',
            <>On a question slide, click <strong>Show live results</strong>. The question goes live and results appear.</>,
          ]} />
          <div className="lp-card-actions">
            <button data-perm="polling.export" className="btn btn-sm btn-primary" onClick={downloadPptx} disabled={downloading || !questions.length}>
              {downloading ? <Loader size={13} className="spinning" /> : <Download size={13} />} Download .pptx
            </button>
            <button className="btn btn-sm btn-outline" onClick={() => window.open(presentUrl, '_blank')} disabled={!questions.length}>
              <Monitor size={13} /> Open presenter screen
            </button>
          </div>
        </ShareCard>

        <ShareCard icon={Puzzle} title="Live results inside a slide">
          <Steps items={[
            <>Install the PowerPoint add-in <strong>once</strong> on this computer, then quit and reopen PowerPoint.</>,
            <>PowerPoint → <strong>Home → TuraQuant Poll</strong> opens the side panel. Sign in once.</>,
            <>Create a question or pick one from this poll, then <strong>Insert</strong>. Results show on the slide and the question goes live in the slideshow.</>,
          ]} />
          <div className="lp-card-actions">
            <AddinInstallButton className="btn btn-sm btn-outline" />
          </div>
          <p style={{ fontSize: '0.78rem', color: 'var(--color-text-light)', margin: '10px 0 0' }}>
            For the whole team at once: your Microsoft 365 admin can upload the{' '}
            <a href={officeAddinManifestUrl()} download>slide add-in</a> and the{' '}
            <a href={officeAddinManifestUrl().replace('/manifest.xml', '/taskpane-manifest.xml')} download>side panel add-in</a> files in <em>Admin center → Settings → Integrated apps</em>.
          </p>
        </ShareCard>
      </div>

      <style>{`
        @media (max-width: 960px) { .lp-main { grid-template-columns: 1fr !important; } }
        .lp-card-actions { margin-top: auto; display: flex; flex-direction: column; gap: 8px; }
        .lp-card-actions > .btn { width: 100%; justify-content: center; }
      `}</style>
    </div>
  );
}
