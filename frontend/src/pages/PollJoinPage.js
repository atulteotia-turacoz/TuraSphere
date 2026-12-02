import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Loader, AlertCircle, ArrowRight, BarChart3 } from 'lucide-react';
import { resolvePollJoinCode } from '../services/api';
import ThemeToggle from '../components/common/ThemeToggle';

/** /join and /join/:code — the audience enters the 6-digit code shown on the slide. */
export default function PollJoinPage() {
  const { code: codeParam } = useParams();
  const navigate = useNavigate();
  const [code, setCode] = useState(codeParam || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const join = useCallback(async (value) => {
    const clean = (value || '').replace(/\D/g, '');
    if (clean.length < 6) { setError('Enter the 6-digit code shown on screen'); return; }
    setBusy(true); setError('');
    try {
      const res = await resolvePollJoinCode(clean);
      navigate(`/poll/${res.data.token}`, { replace: true });
    } catch (err) {
      setError(err.response?.status === 404 ? 'No poll found with this code. Check the code on screen.' : 'Could not join. Try again.');
      setBusy(false);
    }
  }, [navigate]);

  // Scanning the QR opens /join/123456 — join straight away.
  useEffect(() => { if (codeParam) join(codeParam); }, [codeParam, join]);

  return (
    <div style={{ minHeight: '100vh', background: 'var(--color-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 }}>
      <ThemeToggle className="theme-toggle-floating" />
      <div className="card" style={{ width: '100%', maxWidth: 420, padding: '36px 28px', textAlign: 'center' }}>
        <div style={{ width: 56, height: 56, borderRadius: '50%', background: 'var(--color-primary-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 16px' }}>
          <BarChart3 size={26} style={{ color: 'var(--color-primary)' }} />
        </div>
        <h1 style={{ fontSize: '1.4rem', fontWeight: 700, marginBottom: 6 }}>Join a live poll</h1>
        <p style={{ color: 'var(--color-text-secondary)', marginBottom: 22 }}>Enter the code shown on the presenter's screen.</p>
        <form onSubmit={(e) => { e.preventDefault(); join(code); }}>
          <div style={{ position: 'relative', marginBottom: 14 }}>
            <span style={{ position: 'absolute', left: 16, top: '50%', transform: 'translateY(-50%)', fontSize: '1.4rem', fontWeight: 700, color: 'var(--color-text-light)' }}>#</span>
            <input className="form-control" inputMode="numeric" autoComplete="off" autoFocus maxLength={7}
              aria-label="Poll code" placeholder="123456" value={code}
              onChange={e => { setCode(e.target.value.replace(/\D/g, '').slice(0, 6)); setError(''); }}
              style={{ fontSize: '1.6rem', fontWeight: 700, letterSpacing: 6, textAlign: 'center', padding: '12px 16px 12px 36px' }} />
          </div>
          {error && (
            <div className="alert alert-error" style={{ marginBottom: 14, textAlign: 'left' }}><AlertCircle size={16} /> {error}</div>
          )}
          <button className="btn btn-primary btn-lg" type="submit" disabled={busy || code.length < 6} style={{ width: '100%' }}>
            {busy ? <Loader size={18} className="spinning" /> : <>Join <ArrowRight size={18} /></>}
          </button>
        </form>
      </div>
    </div>
  );
}
