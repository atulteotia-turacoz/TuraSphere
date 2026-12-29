import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AlertCircle } from 'lucide-react';
import { login } from '../services/api';
import { forgotDoctorPassword, setDoctorToken } from '../services/doctorApi';
import ThemeToggle from '../components/common/ThemeToggle';
import Wordmark from '../components/common/Wordmark';

export default function LoginPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ email: '', password: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [choose, setChoose] = useState(null);      // a doctor known to several organisations
  const [forgot, setForgot] = useState(false);
  const [notice, setNotice] = useState('');

  const handleChange = (e) => {
    setForm({ ...form, [e.target.name]: e.target.value });
  };

  const handleForgot = async (e) => {
    e.preventDefault();
    setError(''); setLoading(true);
    try {
      await forgotDoctorPassword(form.email);
      setNotice('If there is a doctor login with this email, a link to choose a new password is on its way.');
      setForgot(false);
    } catch { setError('Could not send the request. Please try again.'); }
    finally { setLoading(false); }
  };

  const handleSubmit = async (e, accountId) => {
    e?.preventDefault();
    setError(''); setNotice('');
    setLoading(true);

    try {
      const res = await login(accountId ? { ...form, account_id: accountId } : form);
      if (res.data.choose) { setChoose(res.data.choose); return; }
      if (res.data.user?.role === 'doctor') {
        setDoctorToken(res.data.access_token);
        navigate('/doctor');
        return;
      }
      localStorage.setItem('token', res.data.access_token);
      if (res.data.user) {
        localStorage.setItem('user', JSON.stringify(res.data.user));
      }
      navigate('/dashboard');
    } catch (err) {
      const msg = err.response?.data?.detail || err.response?.data?.message || 'Invalid credentials. Please try again.';
      setError(typeof msg === 'string' ? msg : JSON.stringify(msg));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-page">
      <ThemeToggle className="theme-toggle-floating" />
      <div className="auth-card">
        <Link to="/" className="auth-brand" style={{ textDecoration: 'none' }}>
          {<Wordmark />}
        </Link>
        <h2>{forgot ? 'Forgot password' : choose ? 'Choose organisation' : 'Welcome Back'}</h2>
        <p className="auth-subtitle">
          {forgot ? 'For doctors: we email you a link to choose a new password. Team users, please ask your organisation admin.'
            : choose ? 'Your login works for more than one organisation.' : 'Sign in to your account to continue'}
        </p>
        {notice && <div className="alert alert-success">{notice}</div>}

        {error && (
          <div className="alert alert-error">
            <AlertCircle size={18} />
            {error}
          </div>
        )}

        {choose ? (
          <div style={{ display: 'grid', gap: 10 }}>
            {choose.map((c) => (
              <button key={c.id} type="button" className="btn btn-outline btn-block" disabled={loading}
                onClick={() => handleSubmit(null, c.id)}>{c.organization}</button>
            ))}
            <button type="button" className="btn btn-ghost btn-block" onClick={() => setChoose(null)}>Back</button>
          </div>
        ) : (
        <form onSubmit={forgot ? handleForgot : handleSubmit}>
          <div className="form-group">
            <label htmlFor="email">Email Address</label>
            <input
              id="email"
              type="email"
              name="email"
              value={form.email}
              onChange={handleChange}
              placeholder="you@example.com"
              required
            />
          </div>

          {!forgot && <div className="form-group">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              name="password"
              value={form.password}
              onChange={handleChange}
              placeholder="Enter your password"
              required
            />
          </div>}

          <button type="submit" className="btn btn-primary btn-block" disabled={loading}>
            {loading ? <><span className="spinner spinner-sm"></span> Please wait...</> : forgot ? 'Email me a link' : 'Sign In'}
          </button>
          <button type="button" className="btn btn-ghost btn-sm btn-block" style={{ marginTop: 10 }}
            onClick={() => { setForgot((v) => !v); setError(''); setNotice(''); }}>
            {forgot ? 'Back to sign in' : 'Forgot password?'}
          </button>
        </form>
        )}

        {/* <div className="auth-footer">
          Don't have an account? <Link to="/register">Create one</Link>
        </div> */}
      </div>
    </div>
  );
}
