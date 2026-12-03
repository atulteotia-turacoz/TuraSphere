import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import {
  ChevronLeft, ChevronRight, Eye, EyeOff, Lock, Unlock, Maximize, Minimize,
  Users, Loader, AlertCircle, Radio, Square, MessageSquare,
} from 'lucide-react';
import { getPresentState, controlPresent, pollQrUrl } from '../services/api';

// The presenter screen is projected, so it keeps one fixed light look whatever
// theme the presenter's app is in.
const C = {
  bg: '#F8FAFC', surface: '#FFFFFF', ink: '#0F172A', muted: '#64748B', line: '#E2E8F0',
  primary: '#3EA151', primarySoft: '#EEF4E0', bar: '#E4F0DA', win: '#3EA151', other: '#A9D49B',
  live: '#DC2626', dark: '#16341F',
};
const REFRESH_MS = 1500;

const optText = (o, i) => (typeof o === 'string' ? o : (o?.text || `Option ${String.fromCharCode(65 + i)}`));
const pick = (obj, k) => (obj ? (obj[k] ?? obj[String(k)]) : undefined);

function JoinBadge({ token, code, big = false, onQr }) {
  const host = window.location.host;
  if (big) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: '4vw', justifyContent: 'center', flexWrap: 'wrap' }}>
        <div>
          <div style={{ fontSize: 'clamp(16px, 2vw, 30px)', color: 'rgba(255,255,255,.72)' }}>Join at</div>
          <div style={{ fontSize: 'clamp(24px, 3.6vw, 56px)', fontWeight: 800, color: '#fff' }}>{host}/join</div>
          <div style={{ fontSize: 'clamp(16px, 2vw, 30px)', color: 'rgba(255,255,255,.72)', marginTop: '1.5vh' }}>and enter code</div>
          <div style={{ fontSize: 'clamp(40px, 7vw, 110px)', fontWeight: 800, color: '#fff', letterSpacing: 2 }}>#{code}</div>
        </div>
        <div style={{ background: '#fff', borderRadius: 16, padding: 14, textAlign: 'center' }}>
          <img src={pollQrUrl(token)} alt="QR code to join" style={{ width: 'clamp(160px, 22vw, 340px)', height: 'auto', display: 'block' }} />
          <div style={{ fontWeight: 700, color: C.ink, marginTop: 6, fontSize: 'clamp(13px, 1.3vw, 20px)' }}>Scan to join</div>
        </div>
      </div>
    );
  }
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
      <span style={{ fontSize: 'clamp(13px, 1.4vw, 22px)', color: 'rgba(255,255,255,.85)' }}>Join at <strong style={{ color: '#fff' }}>{host}/join</strong></span>
      <span style={{ fontSize: 'clamp(20px, 2.4vw, 38px)', fontWeight: 800, color: '#fff' }}>#{code}</span>
      <button type="button" onClick={onQr} title="Show QR code" aria-label="Show QR code"
        style={{ border: 'none', padding: 3, background: '#fff', borderRadius: 6, cursor: 'pointer', display: 'flex' }}>
        <img src={pollQrUrl(token)} alt="" style={{ width: 'clamp(34px, 3.6vw, 56px)', height: 'clamp(34px, 3.6vw, 56px)' }} />
      </button>
    </div>
  );
}

export function ChoiceResults({ question, tallies, respondents, hidden }) {
  const opts = question.options || [];
  const counts = opts.map((_, i) => pick(tallies, i) || 0);
  const max = Math.max(0, ...counts);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'clamp(8px, 1.6vh, 18px)' }}>
      {opts.map((o, i) => {
        const n = counts[i];
        const pct = respondents > 0 ? Math.round((n / respondents) * 100) : 0;
        const lead = !hidden && n > 0 && n === max;
        return (
          <div key={i}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 16, marginBottom: 6 }}>
              <span style={{ fontSize: 'clamp(16px, 2vw, 32px)', fontWeight: lead ? 700 : 500, color: C.ink }}>
                <span style={{ color: C.muted, marginRight: 10 }}>{String.fromCharCode(65 + i)}</span>{optText(o, i)}
              </span>
              {!hidden && (
                <span style={{ fontSize: 'clamp(16px, 2vw, 32px)', fontWeight: 800, color: lead ? C.win : C.ink, whiteSpace: 'nowrap' }}>
                  {pct}%<span style={{ fontSize: '0.55em', fontWeight: 500, color: C.muted, marginLeft: 8 }}>{n}</span>
                </span>
              )}
            </div>
            <div style={{ height: 'clamp(10px, 1.8vh, 22px)', background: C.bar, borderRadius: 999, overflow: 'hidden' }}>
              <div style={{ height: '100%', width: hidden ? '0%' : `${pct}%`, background: lead ? C.win : C.other,
                borderRadius: 999, transition: 'width 0.7s cubic-bezier(.2,.8,.2,1)' }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function TextResults({ answers, hidden }) {
  if (hidden) return <div style={{ color: C.muted, fontSize: 'clamp(16px, 1.8vw, 26px)' }}>Responses are hidden.</div>;
  if (!answers.length) return <div style={{ color: C.muted, fontSize: 'clamp(16px, 1.8vw, 26px)' }}>Waiting for the first response…</div>;
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 280px), 1fr))', gap: 14, alignContent: 'start' }}>
      {answers.map((a, i) => (
        <div key={`${a.text}-${i}`} style={{ background: C.surface, border: `1px solid ${C.line}`, borderRadius: 14, padding: '14px 18px',
          fontSize: 'clamp(15px, 1.5vw, 24px)', color: C.ink, boxShadow: '0 1px 3px rgba(15,23,42,.06)', animation: 'tqFadeIn .4s ease' }}>
          {a.text}
          {a.voter_name && <div style={{ fontSize: '0.65em', color: C.muted, marginTop: 6 }}>— {a.voter_name}</div>}
        </div>
      ))}
    </div>
  );
}

const ctrlBtn = (active) => ({
  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '8px 12px', borderRadius: 8, cursor: 'pointer',
  border: `1px solid ${active ? C.primary : C.line}`, background: active ? C.primarySoft : C.surface,
  color: active ? C.primary : C.ink, fontSize: 14, fontWeight: 600,
});

/**
 * Live poll results for a presenter screen.
 * presentKey     poll.present_token
 * fixedQuestion  show only this question (PowerPoint slide); otherwise the view
 *                follows the live question and ←/→ switch it for the audience too.
 * initialQuestion activate this question once on load (the deck's ?q=N links).
 * embed          compact chrome for a slide frame.
 */
export function LivePollView({ presentKey, fixedQuestion = null, initialQuestion = null, embed = false, autoActivate = false }) {
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [view, setView] = useState(fixedQuestion);
  const [hidden, setHidden] = useState(false);
  const [showQr, setShowQr] = useState(false);
  const [isFs, setIsFs] = useState(!!document.fullscreenElement);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const rootRef = useRef(null);

  const load = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const res = await getPresentState(presentKey);
      setState(res.data);
      setError('');
    } catch (err) {
      setError(err.response?.status === 404 ? 'This presentation link is not valid.' : 'Connection lost — retrying…');
    } finally { inFlight.current = false; }
  }, [presentKey]);

  const control = useCallback(async (data) => {
    setBusy(true);
    try { const res = await controlPresent(presentKey, data); setState(res.data); setError(''); }
    catch (err) { setError(err.response?.data?.detail || 'Could not update the live poll'); }
    finally { setBusy(false); }
  }, [presentKey]);

  // First load; a ?q=N link also makes that question live straight away.
  useEffect(() => {
    if (initialQuestion !== null && initialQuestion !== undefined && !Number.isNaN(initialQuestion)) {
      control({ question: initialQuestion });
      setView(initialQuestion);
    } else {
      load();
    }
    const t = setInterval(load, REFRESH_MS);
    return () => clearInterval(t);
  }, [load, control, initialQuestion]);

  // PowerPoint slideshow (like Slido): when this slide is on screen, make its question
  // live by itself, so phones switch to it and the results fill in on the slide.
  useEffect(() => {
    if (!autoActivate || fixedQuestion === null || fixedQuestion === undefined) return undefined;
    let done = false;
    const fire = () => {
      if (done || document.visibilityState === 'hidden') return;
      done = true;
      control({ question: fixedQuestion });
    };
    const t = setTimeout(fire, 400);
    const onVis = () => { if (document.visibilityState === 'visible') { done = false; fire(); } };
    document.addEventListener('visibilitychange', onVis);
    return () => { clearTimeout(t); document.removeEventListener('visibilitychange', onVis); };
  }, [autoActivate, fixedQuestion, control]);

  // Not pinned to a question: follow whichever one is live.
  useEffect(() => {
    if (fixedQuestion === null && state && state.live_question !== null && state.live_question !== undefined) {
      setView(state.live_question);
    }
  }, [state, fixedQuestion]);

  const total = state?.questions?.length || 0;
  const go = useCallback((idx) => {
    if (fixedQuestion !== null || !total) return;
    const next = Math.max(0, Math.min(total - 1, idx));
    setView(next);
    setHidden(false);
    control({ question: next });
  }, [fixedQuestion, total, control]);

  const toggleFs = useCallback(() => {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else (rootRef.current || document.documentElement).requestFullscreen?.();
  }, []);

  useEffect(() => {
    const onFs = () => setIsFs(!!document.fullscreenElement);
    document.addEventListener('fullscreenchange', onFs);
    return () => document.removeEventListener('fullscreenchange', onFs);
  }, []);

  useEffect(() => {
    if (embed) return undefined;
    const onKey = (e) => {
      if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
      const cur = view ?? -1;
      if (['ArrowRight', 'PageDown', ' '].includes(e.key)) { e.preventDefault(); go(cur + 1); }
      else if (['ArrowLeft', 'PageUp'].includes(e.key)) { e.preventDefault(); go(cur - 1); }
      else if (e.key === 'h' || e.key === 'H') setHidden(h => !h);
      else if (e.key === 'f' || e.key === 'F') toggleFs();
      else if (e.key === 'q' || e.key === 'Q') setShowQr(s => !s);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [embed, view, go, toggleFs]);

  if (!state) {
    return (
      <div style={{ height: '100%', minHeight: embed ? '100%' : '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: C.bg, color: C.muted }}>
        {error ? <span style={{ display: 'flex', gap: 8, alignItems: 'center' }}><AlertCircle size={20} /> {error}</span> : <Loader size={28} className="spinning" />}
      </div>
    );
  }

  const q = view !== null && view !== undefined ? state.questions[view] : null;
  const isLive = q && state.live_question === view;
  const locked = state.status !== 'active';
  const respondents = q ? (pick(state.respondents, view) || 0) : 0;

  return (
    <div ref={rootRef} style={{ height: embed ? '100%' : '100vh', display: 'flex', flexDirection: 'column', background: C.bg,
      fontFamily: 'Inter, "Segoe UI", system-ui, -apple-system, sans-serif', overflow: 'hidden', position: 'relative' }}>
      <style>{'@keyframes tqFadeIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}@keyframes tqPulse{0%,100%{opacity:1}50%{opacity:.35}}'}</style>

      {/* Join strip */}
      <div style={{ background: C.primary, padding: embed ? '8px 16px' : '12px 28px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16 }}>
        <div style={{ color: '#fff', fontWeight: 700, fontSize: 'clamp(13px, 1.3vw, 20px)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{state.title}</div>
        <JoinBadge token={state.token} code={state.join_code} onQr={() => setShowQr(true)} />
      </div>

      {/* Body */}
      <div style={{ flex: 1, overflowY: 'auto', background: q ? C.bg : C.dark,
        padding: !q ? 24 : embed ? '16px 24px' : 'clamp(20px, 4vh, 56px) clamp(24px, 6vw, 120px)' }}>
        {!q ? (
          <div style={{ minHeight: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '4vh' }}>
            <JoinBadge token={state.token} code={state.join_code} big />
            {total > 0 && !embed && (
              <button type="button" onClick={() => go(0)} style={{ ...ctrlBtn(false), fontSize: 18, padding: '12px 22px' }}>
                <Radio size={18} /> Start with question 1
              </button>
            )}
            {total === 0 && <div style={{ color: 'rgba(255,255,255,.72)' }}>This poll has no questions yet.</div>}
          </div>
        ) : (
          <div style={{ maxWidth: 1400, margin: '0 auto' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 'clamp(8px, 1.5vh, 16px)' }}>
              <span style={{ fontSize: 'clamp(12px, 1.1vw, 16px)', fontWeight: 700, color: C.primary, letterSpacing: 1 }}>
                QUESTION {view + 1} OF {total}
              </span>
              {isLive && !locked && (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 700, color: C.live, background: '#FEE2E2', padding: '3px 10px', borderRadius: 999 }}>
                  <span style={{ width: 8, height: 8, borderRadius: '50%', background: C.live, animation: 'tqPulse 1.4s infinite' }} /> LIVE
                </span>
              )}
              {locked && (
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 700, color: C.muted, background: C.line, padding: '3px 10px', borderRadius: 999 }}>
                  <Lock size={12} /> VOTING CLOSED
                </span>
              )}
              {q.type !== 'text' && q.allow_multiple && <span style={{ fontSize: 12, color: C.muted }}>Multiple choice</span>}
            </div>
            <h1 style={{ fontSize: (q.title || '').length > 100 ? 'clamp(20px, 2.5vw, 40px)' : (q.title || '').length > 55 ? 'clamp(21px, 2.9vw, 46px)' : 'clamp(22px, 3.4vw, 54px)', fontWeight: 800, color: C.ink, margin: '0 0 clamp(16px, 4vh, 44px)', lineHeight: 1.15 }}>
              {q.title}
            </h1>
            {q.type === 'text'
              ? <TextResults answers={pick(state.text_answers, view) || []} hidden={hidden} />
              : <ChoiceResults question={q} tallies={pick(state.tallies, view) || {}} respondents={respondents} hidden={hidden} />}
          </div>
        )}
      </div>

      {/* Footer controls */}
      <div style={{ borderTop: `1px solid ${C.line}`, background: C.surface, padding: embed ? '6px 12px' : '10px 24px',
        display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, color: C.muted, fontSize: 14 }}>
          {q && (
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600, color: C.ink, fontSize: embed ? 13 : 16 }}>
              {q.type === 'text' ? <MessageSquare size={16} /> : <Users size={16} />} {respondents}
              <span style={{ fontWeight: 400, color: C.muted }}>{q.type === 'text' ? 'responses' : 'voted'}</span>
            </span>
          )}
          {error && <span style={{ color: C.live, display: 'inline-flex', alignItems: 'center', gap: 4 }}><AlertCircle size={14} /> {error}</span>}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          {fixedQuestion === null && (
            <>
              <button type="button" style={ctrlBtn(false)} onClick={() => go((view ?? 0) - 1)} disabled={busy || !q || view <= 0} title="Previous question (←)">
                <ChevronLeft size={16} />
              </button>
              <span style={{ fontSize: 13, color: C.muted, minWidth: 44, textAlign: 'center' }}>{q ? `${view + 1} / ${total}` : `– / ${total}`}</span>
              <button type="button" style={ctrlBtn(false)} onClick={() => go((view ?? -1) + 1)} disabled={busy || !total || view >= total - 1} title="Next question (→)">
                <ChevronRight size={16} />
              </button>
            </>
          )}
          {q && !isLive && (
            <button type="button" style={ctrlBtn(true)} onClick={() => control({ question: view })} disabled={busy} title="Send this question to every participant">
              <Radio size={15} /> Activate
            </button>
          )}
          {q && isLive && !embed && (
            <button type="button" style={ctrlBtn(false)} onClick={() => control({ question: null })} disabled={busy} title="End the live session: participants see the full poll again">
              <Square size={14} /> Stop live
            </button>
          )}
          {q && (
            <button type="button" style={ctrlBtn(hidden)} onClick={() => setHidden(h => !h)} title="Hide / show results on screen (H)">
              {hidden ? <Eye size={15} /> : <EyeOff size={15} />} {embed ? '' : hidden ? 'Show results' : 'Hide results'}
            </button>
          )}
          <button type="button" style={ctrlBtn(locked)} onClick={() => control({ status: locked ? 'active' : 'closed' })} disabled={busy}
            title={locked ? 'Open voting' : 'Lock voting'}>
            {locked ? <Unlock size={15} /> : <Lock size={15} />} {embed ? '' : locked ? 'Open voting' : 'Lock voting'}
          </button>
          {!embed && (
            <button type="button" style={ctrlBtn(false)} onClick={toggleFs} title="Full screen (F)">
              {isFs ? <Minimize size={15} /> : <Maximize size={15} />}
            </button>
          )}
        </div>
      </div>

      {showQr && (
        <div role="dialog" aria-label="Join QR code" onClick={() => setShowQr(false)}
          style={{ position: 'absolute', inset: 0, background: 'rgba(22,52,31,.95)', display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', zIndex: 10 }}>
          <JoinBadge token={state.token} code={state.join_code} big />
        </div>
      )}
    </div>
  );
}

export default function PollPresentPage() {
  const { key } = useParams();
  const [params] = useSearchParams();
  const qParam = params.get('q');
  const initial = qParam !== null && qParam !== '' ? parseInt(qParam, 10) : null;
  useEffect(() => { document.title = 'Live poll'; }, []);
  return <LivePollView presentKey={key} initialQuestion={Number.isNaN(initial) ? null : initial} />;
}
