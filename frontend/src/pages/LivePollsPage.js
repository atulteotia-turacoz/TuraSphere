import React, { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Search, Plus, Play, ChevronLeft, ChevronRight, Radio, Clock, Users, BarChart3, Loader, ListChecks, X, ListPlus,
} from 'lucide-react';
import { listPolls, updatePoll } from '../services/api';
import AddinInstallButton from '../components/polls/AddinInstallButton';

const PAGE_SIZE = 10;

export function timeAgo(iso) {
  if (!iso) return '';
  const s = Math.max(0, (Date.now() - new Date(/(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}Z`).getTime()) / 1000);
  if (s < 60) return 'just now';
  const units = [[60, 'minute'], [24, 'hour'], [7, 'day'], [4.35, 'week'], [12, 'month'], [Infinity, 'year']];
  let v = s / 60;
  for (let i = 0; i < units.length; i++) {
    const [div, name] = units[i];
    if (v < div) { const n = Math.floor(v); return `${n} ${name}${n !== 1 ? 's' : ''} ago`; }
    v /= div;
  }
  return '';
}

// One status for the list: a live question beats "open", which beats draft/closed.
export function liveStatus(p) {
  if (p.status === 'active' && p.live_question !== null && p.live_question !== undefined) {
    return { key: 'live', label: `Live · Q${p.live_question + 1}`, color: 'var(--color-error)', pulse: true };
  }
  if (p.status === 'active') return { key: 'active', label: 'Open for votes', color: 'var(--color-success)' };
  if (p.status === 'closed') return { key: 'closed', label: 'Closed', color: 'var(--color-text-light)' };
  return { key: 'draft', label: 'Draft', color: 'var(--color-warning, #D97706)' };
}

const TABS = [
  { key: 'all', label: 'All' },
  { key: 'running', label: 'Live & active' },
  { key: 'draft', label: 'Drafts' },
  { key: 'closed', label: 'Past' },
];
const inTab = (p, tab) => {
  const k = liveStatus(p).key;
  if (tab === 'running') return k === 'live' || k === 'active';
  if (tab === 'draft') return k === 'draft';
  if (tab === 'closed') return k === 'closed';
  return true;
};

export default function LivePollsPage() {
  const navigate = useNavigate();
  // Only polls marked for live use (made here or in PowerPoint, or presented). Normal
  // Polling polls, e.g. Advisory Board ones, can be added with "Add existing poll".
  const [allPolls, setAllPolls] = useState([]);
  const polls = useMemo(() => allPolls.filter(p => p.is_live), [allPolls]);
  const [showAdd, setShowAdd] = useState(false);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState('all');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  useEffect(() => {
    listPolls().then(r => setAllPolls(r.data || [])).catch(() => setAllPolls([])).finally(() => setLoading(false));
  }, []);

  const setLive = async (p, isLive) => {
    if (!isLive && !window.confirm(`Remove "${p.title}" from Live Polls? It stays in Polling with its votes.`)) return;
    try {
      await updatePoll(p.id, { is_live: isLive });
      setAllPolls(ps => ps.map(x => (x.id === p.id ? { ...x, is_live: isLive } : x)));
    } catch { window.alert('Could not update the poll.'); }
  };
  useEffect(() => { setPage(1); }, [tab, search]);

  const counts = useMemo(() => Object.fromEntries(TABS.map(t => [t.key, polls.filter(p => inTab(p, t.key)).length])), [polls]);
  const q = search.trim().toLowerCase().replace(/^#/, '');
  const rows = polls
    .filter(p => inTab(p, tab))
    .filter(p => !q || (p.title || '').toLowerCase().includes(q) || (p.join_code || '').includes(q));
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const shown = rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const presentUrl = (p) => `${window.location.origin}/present/${p.present_token}`;

  return (
    <div className="page container">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, marginBottom: 22, flexWrap: 'wrap' }}>
        <div>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 700, margin: 0 }}>Live Polls</h1>
          <p style={{ color: 'var(--color-text-secondary)', margin: '4px 0 0' }}>Run your polls live on screen and in PowerPoint. The audience joins with a code.</p>
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start', flexWrap: 'wrap' }}>
          <AddinInstallButton />
          <button data-perm="polling.edit" className="btn btn-outline" onClick={() => setShowAdd(true)} title="Run one of your Polling polls live"><ListPlus size={16} /> Add existing poll</button>
          <button data-perm="polling.create" className="btn btn-primary" onClick={() => navigate('/polling?live=1')}><Plus size={16} /> Create poll</button>
        </div>
      </div>

      {/* Tabs with counts */}
      <div role="tablist" style={{ display: 'flex', gap: 6, marginBottom: 16, flexWrap: 'wrap' }}>
        {TABS.map(t => {
          const on = tab === t.key;
          return (
            <button key={t.key} role="tab" aria-selected={on} onClick={() => setTab(t.key)}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 10, padding: '9px 16px', borderRadius: 10, cursor: 'pointer',
                fontSize: '0.95rem', fontWeight: on ? 600 : 500,
                border: `1.5px solid ${on ? 'var(--color-primary)' : 'transparent'}`,
                background: on ? 'var(--color-primary-bg)' : 'transparent', color: 'var(--color-text)' }}>
              {t.label}
              <span style={{ minWidth: 24, padding: '2px 7px', borderRadius: 6, fontSize: '0.8rem', fontWeight: 700,
                background: on ? 'var(--color-primary)' : 'var(--color-surface-raised)', color: on ? 'var(--color-primary-contrast, #fff)' : 'var(--color-text)' }}>
                {counts[t.key] || 0}
              </span>
            </button>
          );
        })}
      </div>

      {/* Search */}
      <div style={{ position: 'relative', maxWidth: 440, marginBottom: 16 }}>
        <input className="form-control" placeholder="Search by name or code" value={search} onChange={e => setSearch(e.target.value)}
          style={{ paddingRight: 40, height: 44 }} aria-label="Search polls" />
        <Search size={18} style={{ position: 'absolute', right: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--color-text-light)' }} />
      </div>

      {/* Table */}
      <div className="card" style={{ overflow: 'hidden', padding: 0 }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 190px 110px 250px', gap: 16, padding: '14px 22px',
          background: 'var(--color-surface-raised)', borderBottom: '1px solid var(--color-border-light)', fontSize: '0.85rem', fontWeight: 600, color: 'var(--color-text-secondary)' }}
          className="live-polls-head">
          <span>Poll details</span><span>Status</span><span>Votes</span><span />
        </div>

        {loading ? (
          <div style={{ padding: 48, textAlign: 'center' }}><Loader size={22} className="spinning" /></div>
        ) : shown.length === 0 ? (
          <div style={{ padding: '56px 24px', textAlign: 'center' }}>
            <div style={{ width: 56, height: 56, borderRadius: '50%', background: 'var(--color-primary-bg)', display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 12px' }}>
              <BarChart3 size={24} style={{ color: 'var(--color-primary)' }} />
            </div>
            <div style={{ fontWeight: 600, marginBottom: 4 }}>{polls.length ? 'No polls match' : 'No polls yet'}</div>
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.9rem' }}>
              {polls.length ? 'Try another tab or search.' : 'Create a poll here, or add one of your Polling polls with "Add existing poll".'}
            </div>
          </div>
        ) : shown.map(p => {
          const st = liveStatus(p);
          return (
            <div key={p.id} onClick={() => navigate(`/live-polls/${p.id}`)} className="live-polls-row"
              style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 190px 110px 250px', gap: 16, alignItems: 'center',
                padding: '16px 22px', borderBottom: '1px solid var(--color-border-light)', cursor: 'pointer' }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, minWidth: 0 }}>
                  <span style={{ fontWeight: 600, fontSize: '1rem', color: 'var(--color-text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.title}</span>
                  {p.join_code && <span style={{ color: 'var(--color-text-light)', fontSize: '0.88rem', flexShrink: 0 }}>(#{p.join_code})</span>}
                </div>
                <div style={{ display: 'flex', gap: 14, marginTop: 4, fontSize: '0.83rem', color: 'var(--color-text-secondary)' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><ListChecks size={13} /> {(p.questions || []).length} question{(p.questions || []).length !== 1 ? 's' : ''}</span>
                  <span>Created {new Date(p.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}</span>
                </div>
              </div>
              <div>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: '0.88rem', fontWeight: 600, color: 'var(--color-text)' }}>
                  {st.key === 'live'
                    ? <Radio size={15} style={{ color: st.color }} />
                    : <span style={{ width: 8, height: 8, borderRadius: '50%', background: st.color }} />}
                  {st.label}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.78rem', color: 'var(--color-text-light)', marginTop: 3 }}>
                  <Clock size={12} /> {timeAgo(p.updated_at)}
                </div>
              </div>
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600 }}>
                <Users size={15} style={{ color: 'var(--color-text-light)' }} /> {p.vote_count || 0}
              </div>
              <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }} onClick={e => e.stopPropagation()}>
                <button data-perm="polling.edit" className="btn btn-sm btn-ghost" onClick={() => setLive(p, false)} title="Remove from Live Polls (stays in Polling)" aria-label="Remove from Live Polls"><X size={14} /></button>
                <button data-perm="polling.edit" className="btn btn-sm btn-outline" onClick={() => navigate(`/live-polls/${p.id}`)}>Open</button>
                <button data-perm="polling.edit" className="btn btn-sm btn-primary" disabled={!p.present_token || !(p.questions || []).length}
                  onClick={() => window.open(presentUrl(p), '_blank')} title="Open the full-screen presenter view">
                  <Play size={13} /> Present
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {/* Pager */}
      {!loading && rows.length > 0 && (
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 14, color: 'var(--color-text-secondary)', fontSize: '0.9rem' }}>
          <span>Page {page} of {pages}</span>
          <div style={{ display: 'flex', gap: 4 }}>
            <button className="btn btn-sm btn-ghost" disabled={page <= 1} onClick={() => setPage(p => p - 1)} aria-label="Previous page"><ChevronLeft size={16} /></button>
            <button className="btn btn-sm btn-ghost" disabled={page >= pages} onClick={() => setPage(p => p + 1)} aria-label="Next page"><ChevronRight size={16} /></button>
          </div>
        </div>
      )}

      {showAdd && (
        <AddExistingModal polls={allPolls.filter(p => !p.is_live)} onClose={() => setShowAdd(false)}
          onAdd={async (p) => { await setLive(p, true); setShowAdd(false); navigate(`/live-polls/${p.id}`); }} />
      )}

      <style>{`
        .live-polls-row:hover { background: var(--color-surface-raised); }
        @media (max-width: 860px) {
          .live-polls-head { display: none !important; }
          .live-polls-row { grid-template-columns: 1fr !important; gap: 8px !important; }
          .live-polls-row > div:last-child { justify-content: flex-start !important; }
        }
      `}</style>
    </div>
  );
}

// Pick one of your Polling polls (not yet in Live Polls) to run live.
function AddExistingModal({ polls, onClose, onAdd }) {
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(null);
  const q = search.trim().toLowerCase();
  const rows = polls.filter(p => (p.questions || []).length && (!q || (p.title || '').toLowerCase().includes(q)));
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <div className="modal-header">
          <h3>Add a poll to Live Polls</h3>
          <button className="modal-close" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer' }} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="modal-body">
          <p style={{ margin: '0 0 12px', color: 'var(--color-text-secondary)', fontSize: '0.9rem' }}>
            Pick a poll from Polling to present it live. It stays in Polling too.
          </p>
          <input className="form-control" placeholder="Search polls" value={search} onChange={e => setSearch(e.target.value)} style={{ marginBottom: 10 }} autoFocus />
          <div style={{ maxHeight: 340, overflowY: 'auto', border: '1px solid var(--color-border-light)', borderRadius: 10 }}>
            {!rows.length ? (
              <div style={{ padding: 24, textAlign: 'center', color: 'var(--color-text-secondary)', fontSize: '0.9rem' }}>
                {polls.length ? 'No polls match.' : 'All your polls are already in Live Polls.'}
              </div>
            ) : rows.map(p => (
              <div key={p.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px', borderBottom: '1px solid var(--color-border-light)' }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.title}</div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--color-text-secondary)' }}>
                    {(p.questions || []).length} question{(p.questions || []).length !== 1 ? 's' : ''} · {liveStatus(p).label} · {p.vote_count || 0} votes
                  </div>
                </div>
                <button className="btn btn-sm btn-primary" disabled={busy === p.id} onClick={async () => { setBusy(p.id); await onAdd(p); setBusy(null); }}>
                  {busy === p.id ? <Loader size={13} className="spinning" /> : <Plus size={13} />} Add
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
