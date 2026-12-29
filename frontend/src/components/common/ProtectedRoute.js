import React, { useEffect } from 'react';
import { Link, Navigate } from 'react-router-dom';
import { Lock } from 'lucide-react';
import { loadMe, usePermissions } from '../../services/permissions';

/** Signed-in pages. Waits for the user's permissions, so a page never flashes
 *  buttons or sections the user does not have. */
export default function ProtectedRoute({ children }) {
  const token = localStorage.getItem('token');
  const { status, message } = usePermissions();

  useEffect(() => { if (token) loadMe(); }, [token]);

  if (!token) {
    return <Navigate to="/login" replace />;
  }
  if (status === 'loading') {
    return <div className="loading-container"><div className="spinner" /></div>;
  }
  if (status === 'error') {
    return (
      <div className="loading-container">
        <p>{typeof message === 'string' ? message : 'Could not load your account. Check your connection.'}</p>
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>Try again</button>
          <Link className="btn btn-outline" to="/login" onClick={() => localStorage.removeItem('token')}>Sign in again</Link>
        </div>
      </div>
    );
  }
  return children;
}

/** Shows the page only with the permission (space-separated = any one). */
export function RequirePermission({ perm, orgAdmin, children }) {
  const { can, isOrgAdmin } = usePermissions();
  if (orgAdmin ? isOrgAdmin : (!perm || can(perm))) return children;
  return (
    <div className="page container">
      <div className="empty-state" style={{ textAlign: 'center', padding: '64px 16px' }}>
        <Lock size={32} style={{ color: 'var(--color-text-light)' }} />
        <h3 style={{ margin: '12px 0 6px' }}>You don’t have access to this page</h3>
        <p style={{ color: 'var(--color-text-secondary)' }}>Ask your organisation admin to add it to your role.</p>
        <Link to="/dashboard" className="btn btn-outline">Back to dashboard</Link>
      </div>
    </div>
  );
}
