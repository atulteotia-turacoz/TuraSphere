import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { resetDoctorPassword } from '../services/doctorApi';
import { errorMessage } from '../utils/apiError';
import ThemeToggle from '../components/common/ThemeToggle';
import Wordmark from '../components/common/Wordmark';

/** Opened from the "Reset your password" email a doctor gets. */
export default function ResetPasswordPage() {
  const token = window.location.hash.slice(1);
  const [form, setForm] = useState({ a: '', b: '' });
  const [error, setError] = useState(token ? '' : 'This link is not complete. Open it again from the email.');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (form.a !== form.b) { setError('The two passwords are not the same.'); return; }
    setBusy(true); setError('');
    try { await resetDoctorPassword(token, form.a); setDone(true); }
    catch (err) { setError(errorMessage(err, 'Could not change the password.')); }
    finally { setBusy(false); }
  };

  return (
    <div className="auth-page">
      <ThemeToggle className="theme-toggle-floating" />
      <div className="auth-card">
        <Link to="/" className="auth-brand" style={{ textDecoration: 'none' }}><Wordmark /></Link>
        <h2>Choose a new password</h2>
        {done ? (
          <>
            <div className="alert alert-success">Your password is changed.</div>
            <Link to="/login" className="btn btn-primary btn-block">Sign in</Link>
          </>
        ) : (
          <form onSubmit={submit}>
            <p className="auth-subtitle">At least 8 characters</p>
            {error && <div className="alert alert-error">{error}</div>}
            <div className="form-group">
              <label htmlFor="new-password">New password</label>
              <input id="new-password" type="password" autoComplete="new-password" minLength={8} required
                value={form.a} onChange={(e) => setForm((f) => ({ ...f, a: e.target.value }))} />
            </div>
            <div className="form-group">
              <label htmlFor="new-password-2">New password again</label>
              <input id="new-password-2" type="password" autoComplete="new-password" required
                value={form.b} onChange={(e) => setForm((f) => ({ ...f, b: e.target.value }))} />
            </div>
            <button className="btn btn-primary btn-block" disabled={busy || !token}>Save password</button>
            <div className="auth-footer"><Link to="/login">Back to sign in</Link></div>
          </form>
        )}
      </div>
    </div>
  );
}
