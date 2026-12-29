import React, { useState } from 'react';
import { Copy, X } from 'lucide-react';
import { createDrAccount, updateDrAccount } from '../services/api';
import { errorMessage } from '../utils/apiError';

/** Create a doctor's login, or change its email / password. `account` null = create. */
export default function DoctorLoginModal({ contact, account, onClose, onChanged }) {
  const [email, setEmail] = useState(account?.email || contact.email || '');
  const [mode, setMode] = useState(account ? 'keep' : 'generate');   // keep | generate | type
  const [password, setPassword] = useState('');
  const [send, setSend] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(null);
  const [copied, setCopied] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    const data = { email: email.trim(), send_email: send,
      generate_password: mode === 'generate', password: mode === 'type' ? password : null };
    try {
      const r = account ? await updateDrAccount(contact.id, data) : await createDrAccount(contact.id, data);
      setDone(r.data);
      onChanged();
    } catch (err) { setError(errorMessage(err, 'Could not save the login.')); }
    finally { setBusy(false); }
  };

  const loginUrl = `${window.location.origin}/login`;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`Sign in: ${loginUrl}\nEmail: ${done.account.email}`
        + (done.password ? `\nTemporary password: ${done.password}` : ''));
      setCopied(true);
    } catch { setError('Could not copy. Select the text and copy it.'); }
  };

  const radio = (value, label) => (
    <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer', fontWeight: 400 }}>
      <input type="radio" name="pw-mode" checked={mode === value} onChange={() => setMode(value)} /> {label}
    </label>
  );

  return (
    <div className="modal-overlay" onClick={busy ? undefined : onClose} style={{ zIndex: 1100 }}>
      <form className="modal" onSubmit={save} onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
        <div className="modal-header">
          <h3>{done ? 'Login saved' : account ? 'Change credentials' : 'Create login'}</h3>
          <button type="button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="modal-body">
          {error && <div className="alert alert-error">{error}</div>}
          {done ? (
            <>
              {done.email_sent && <div className="alert alert-success">Login details emailed to {done.account.email}.</div>}
              {done.email_error && <div className="alert alert-error">The login is saved, but the email was not sent: {done.email_error}</div>}
              <div className="card" style={{ padding: 14, lineHeight: 1.8, overflowWrap: 'anywhere' }}>
                <div>Sign in: {loginUrl}</div>
                <div>Email: <strong>{done.account.email}</strong></div>
                {done.password && <div>Temporary password: <strong style={{ fontFamily: 'monospace' }}>{done.password}</strong></div>}
              </div>
              {done.password && (
                <p style={{ fontSize: '0.84rem', color: 'var(--color-text-secondary)', margin: '10px 0 0' }}>
                  Copy the password now, it is not shown again. The doctor chooses their own password at the first sign-in.
                </p>
              )}
            </>
          ) : (
            <div style={{ display: 'grid', gap: 14 }}>
              <div>
                <label className="form-label" htmlFor="login-email">Login email</label>
                <input id="login-email" className="form-control" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
              <div style={{ display: 'grid', gap: 8 }}>
                <div className="form-label" style={{ margin: 0 }}>Password</div>
                {account && radio('keep', 'Keep the current password')}
                {radio('generate', 'Generate a new password')}
                {radio('type', 'Type a password')}
                {mode === 'type' && <input className="form-control" aria-label="New password" required minLength={8} autoComplete="off"
                  placeholder="At least 8 characters" value={password} onChange={(e) => setPassword(e.target.value)} />}
              </div>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer', fontWeight: 400 }}>
                <input type="checkbox" checked={send} onChange={(e) => setSend(e.target.checked)} /> Email the login details to the doctor
              </label>
            </div>
          )}
        </div>
        <div className="modal-footer">
          {done ? (
            <>
              <button type="button" className="btn btn-outline" onClick={copy}><Copy size={14} /> {copied ? 'Copied' : 'Copy details'}</button>
              <button type="button" className="btn btn-primary" onClick={onClose}>Done</button>
            </>
          ) : (
            <>
              <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
              <button className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : account ? 'Save' : 'Create login'}</button>
            </>
          )}
        </div>
      </form>
    </div>
  );
}
