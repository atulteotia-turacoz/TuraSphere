import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, CheckCircle, Copy, Edit3, Plus, Search, Shield, Trash2, Users, X } from 'lucide-react';
import {
  deleteTeamRole, deleteTeamUser, getTeamCatalog, listTeamRecords, listTeamRoles, listTeamUsers,
  saveTeamRole, saveTeamUser,
} from '../services/api';
import { usePermissions } from '../services/permissions';

/**
 * Users & Roles, for the organisation admin.
 *
 * A role is a list of permissions per module. A user can have several roles;
 * they add up. Separately, each user has a data scope per module: their own
 * records, everyone's, or a chosen set.
 */
const errText = (e, fallback) => {
  const d = e.response?.data?.detail;
  return typeof d === 'string' ? d : fallback;
};
const stick = { position: 'sticky', left: 0, zIndex: 1, background: 'var(--color-surface)', minWidth: 170, maxWidth: 230, whiteSpace: 'normal' };
const cell = { textAlign: 'center', padding: '8px 6px', whiteSpace: 'normal' };
const muted = { color: 'var(--color-text-secondary)', fontSize: '0.84rem' };
const SCOPES = [['own', 'Own'], ['selected', 'Selected'], ['all', 'All']];
const OWN = { scope: 'own', people: [], records: [] };

function Modal({ title, onClose, footer, width = 760, error, children }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="modal-overlay">
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} style={{ maxWidth: width }}>
        <div className="modal-header">
          <h3>{title}</h3>
          <button type="button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="modal-body">{children}</div>
        {error && <div className="alert alert-error" role="alert" style={{ margin: '0 20px 12px' }}><AlertCircle size={16} /> {error}</div>}
        <div className="modal-footer">{footer}</div>
      </div>
    </div>
  );
}

// ── Role editor ─────────────────────────────────────────

function RoleModal({ role, catalog, onClose, onSaved }) {
  const [name, setName] = useState(role.name || '');
  const [description, setDescription] = useState(role.description || '');
  const [perms, setPerms] = useState(() => new Set(role.permissions || []));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const columns = Object.keys(catalog.actions).filter((a) => catalog.modules.some((m) => m.actions.includes(a)));

  const toggle = (m, action) => setPerms((prev) => {
    const next = new Set(prev);
    const key = `${m.key}.${action}`;
    if (next.has(key)) {
      next.delete(key);
      // Nothing works without View, so taking it away clears the row.
      if (action === 'view') m.actions.forEach((a) => next.delete(`${m.key}.${a}`));
    } else {
      next.add(key);
      next.add(`${m.key}.view`);
    }
    return next;
  });
  const setAll = (mods, on) => setPerms((prev) => {
    const next = new Set(prev);
    mods.forEach((m) => m.actions.forEach((a) => (on ? next.add(`${m.key}.${a}`) : next.delete(`${m.key}.${a}`))));
    return next;
  });
  const full = (m) => m.actions.every((a) => perms.has(`${m.key}.${a}`));

  const save = async () => {
    setBusy(true); setError('');
    try {
      await saveTeamRole(role.id, { name, description, permissions: [...perms] });
      onSaved(role.id ? 'Role saved. It applies to its users right away.' : 'Role created');
    } catch (e) { setError(errText(e, 'Could not save the role')); setBusy(false); }
  };

  return (
    <Modal title={role.id ? `Edit role: ${role.name}` : 'New role'} onClose={onClose} width={1040} error={error}
      footer={<>
        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy || !name.trim() || !perms.size}>
          {busy ? 'Saving…' : 'Save role'}
        </button>
      </>}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 12, marginBottom: 16 }}>
        <div>
          <label htmlFor="role-name">Role name</label>
          <input id="role-name" className="form-control" value={name} maxLength={100} autoFocus
            onChange={(e) => setName(e.target.value)} placeholder="e.g. Survey Manager" />
        </div>
        <div>
          <label htmlFor="role-desc">Description (optional)</label>
          <input id="role-desc" className="form-control" value={description} maxLength={500}
            onChange={(e) => setDescription(e.target.value)} />
        </div>
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
        <strong>Permissions</strong>
        <span style={{ display: 'flex', gap: 6 }}>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAll(catalog.modules, true)}>Select all</button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPerms(new Set())}>Clear</button>
        </span>
      </div>
      <div style={{ overflowX: 'auto' }}>
        <table className="table" style={{ width: '100%' }}>
          <thead>
            <tr>
              <th scope="col" style={stick}>Module</th>
              {columns.map((a) => <th key={a} scope="col" style={cell}>{catalog.actions[a]}</th>)}
              <th scope="col" style={cell}>Everything</th>
            </tr>
          </thead>
          <tbody>
            {catalog.modules.map((m) => (
              <tr key={m.key}>
                <th scope="row" style={{ ...stick, textAlign: 'left', fontWeight: 500, textTransform: 'none', letterSpacing: 0 }}>
                  {m.label}{m.hint && <div style={{ ...muted, fontSize: '0.76rem', fontWeight: 400 }}>{m.hint}</div>}
                </th>
                {columns.map((a) => (
                  <td key={a} style={cell}>
                    {m.actions.includes(a) && (
                      <input type="checkbox" checked={perms.has(`${m.key}.${a}`)} onChange={() => toggle(m, a)}
                        aria-label={`${m.label}: ${catalog.actions[a]}`} />
                    )}
                  </td>
                ))}
                <td style={cell}>
                  <input type="checkbox" checked={full(m)} onChange={() => setAll([m], !full(m))}
                    aria-label={`${m.label}: everything`} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Modal>
  );
}

// ── Data access of one user ─────────────────────────────

function RecordPicker({ module, value, onChange }) {
  const [q, setQ] = useState('');
  const [found, setFound] = useState(null);
  const [known, setKnown] = useState({});       // id -> record, so chosen ones keep their names
  const remember = (rows) => setKnown((k) => ({ ...k, ...Object.fromEntries(rows.map((r) => [r.id, r])) }));
  const [initial] = useState(value);

  useEffect(() => {
    if (initial.length) listTeamRecords(module.key, { ids: initial.join(',') }).then((r) => remember(r.data)).catch(() => {});
  }, [initial, module.key]);

  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      listTeamRecords(module.key, { q })
        .then((r) => { if (live) { setFound(r.data); remember(r.data); } })
        .catch(() => { if (live) setFound([]); });
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [q, module.key]);

  const toggle = (id) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id]);

  return (
    <div>
      {value.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8 }}>
          {value.map((id) => (
            <span key={id} className="badge" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              {known[id]?.label || `#${id}`}
              <button type="button" onClick={() => toggle(id)} aria-label={`Remove ${known[id]?.label || id}`}
                style={{ background: 'none', border: 0, padding: 0, cursor: 'pointer', display: 'flex', color: 'inherit' }}><X size={12} /></button>
            </span>
          ))}
        </div>
      )}
      <div style={{ position: 'relative' }}>
        <Search size={14} style={{ position: 'absolute', left: 10, top: 11, color: 'var(--color-text-light)' }} />
        <input className="form-control" value={q} onChange={(e) => setQ(e.target.value)} style={{ paddingLeft: 30 }}
          placeholder={`Search ${module.record_label}…`} aria-label={`Search ${module.record_label}`} />
      </div>
      <div style={{ maxHeight: 170, overflowY: 'auto', border: '1px solid var(--color-border)', borderRadius: 6, marginTop: 6 }}>
        {found === null && <div style={{ ...muted, padding: 10 }}>Loading…</div>}
        {found?.length === 0 && <div style={{ ...muted, padding: 10 }}>No {module.record_label} found</div>}
        {found?.map((r) => (
          <label key={r.id} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '6px 10px', margin: 0, cursor: 'pointer', fontWeight: 400 }}>
            <input type="checkbox" checked={value.includes(r.id)} onChange={() => toggle(r.id)} />
            <span style={{ flex: 1, minWidth: 0 }}>{r.label}</span>
            <span style={{ ...muted, fontSize: '0.76rem' }}>by {r.by}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

function DataAccess({ modules, access, onChange, people }) {
  const [open, setOpen] = useState(null);
  const set = (key, patch) => onChange({ ...access, [key]: { ...OWN, ...access[key], ...patch } });
  return (
    <div style={{ border: '1px solid var(--color-border)', borderRadius: 8 }}>
      {modules.map((m, i) => {
        const a = access[m.key] || OWN;
        const count = a.people.length + a.records.length;
        return (
          <div key={m.key} style={{ padding: '10px 14px', borderTop: i ? '1px solid var(--color-border-light)' : 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <span style={{ flex: 1, minWidth: 160, fontWeight: 500 }}>{m.label}</span>
              {a.scope === 'selected' && (
                <button type="button" className="btn btn-sm btn-ghost" aria-expanded={open === m.key}
                  onClick={() => setOpen(open === m.key ? null : m.key)}>
                  {open === m.key ? 'Hide' : count ? `Change (${a.people.length} people, ${a.records.length} ${m.record_label})` : 'Choose…'}
                </button>
              )}
              <div role="radiogroup" aria-label={`${m.label} data`} style={{ display: 'flex', gap: 4 }}>
                {SCOPES.map(([k, l]) => (
                  <button key={k} type="button" role="radio" aria-checked={a.scope === k}
                    className={`btn btn-sm ${a.scope === k ? 'btn-primary' : 'btn-outline'}`}
                    onClick={() => { set(m.key, { scope: k }); setOpen(k === 'selected' ? m.key : null); }}>{l}</button>
                ))}
              </div>
            </div>
            {a.scope === 'selected' && open === m.key && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16, marginTop: 12 }}>
                <div>
                  <div style={{ ...muted, marginBottom: 6 }}>Everything made by</div>
                  {people.map((p) => (
                    <label key={p.id} style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '0 0 6px', cursor: 'pointer', fontWeight: 400 }}>
                      <input type="checkbox" checked={a.people.includes(p.id)}
                        onChange={() => set(m.key, { people: a.people.includes(p.id) ? a.people.filter((x) => x !== p.id) : [...a.people, p.id] })} />
                      {p.name}
                    </label>
                  ))}
                </div>
                <div>
                  <div style={{ ...muted, marginBottom: 6 }}>And these {m.record_label}</div>
                  <RecordPicker module={m} value={a.records} onChange={(records) => set(m.key, { records })} />
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ── User editor ─────────────────────────────────────────

const newPassword = () => {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789';
  return Array.from(crypto.getRandomValues(new Uint32Array(14)), (n) => chars[n % chars.length]).join('');
};

function UserModal({ user, roles, users, catalog, admin, onClose, onSaved }) {
  const [form, setForm] = useState({ full_name: user.full_name || '', email: user.email || '', password: '' });
  const [roleIds, setRoleIds] = useState(() => (user.roles || []).map((r) => r.id));
  const [access, setAccess] = useState(user.access || {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const field = (k) => ({ className: 'form-control', value: form[k], onChange: (e) => setForm({ ...form, [k]: e.target.value }) });

  // Data access only matters for modules one of the chosen roles opens.
  const dataModules = useMemo(() => {
    const perms = new Set(roles.filter((r) => roleIds.includes(r.id)).flatMap((r) => r.permissions));
    return catalog.modules.filter((m) => m.data && perms.has(`${m.key}.view`));
  }, [roles, roleIds, catalog]);
  const people = [{ id: admin.id, name: `${admin.full_name} (admin)` },
    ...users.filter((u) => u.id !== user.id).map((u) => ({ id: u.id, name: u.full_name }))];
  const unfinished = dataModules.find((m) => access[m.key]?.scope === 'selected'
    && !access[m.key].people.length && !access[m.key].records.length);

  const save = async () => {
    if (unfinished) { setError(`Choose whose data to share for ${unfinished.label}, or pick Own or All.`); return; }
    setBusy(true); setError('');
    const data = { full_name: form.full_name, email: form.email, role_ids: roleIds, access };
    if (form.password) data.password = form.password;
    try {
      await saveTeamUser(user.id, data);
      onSaved(user.id ? 'User saved' : `${form.full_name} can now sign in with this email and password`);
    } catch (e) { setError(errText(e, 'Could not save the user')); setBusy(false); }
  };

  return (
    <Modal title={user.id ? `Edit user: ${user.full_name}` : 'New user'} onClose={onClose} width={860} error={error}
      footer={<>
        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn-primary" onClick={save}
          disabled={busy || !form.full_name.trim() || !form.email.trim() || (!user.id && !form.password)}>
          {busy ? 'Saving…' : user.id ? 'Save user' : 'Create user'}
        </button>
      </>}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
        <div><label htmlFor="u-name">Full name</label><input id="u-name" autoFocus autoComplete="off" {...field('full_name')} /></div>
        <div><label htmlFor="u-email">Email</label><input id="u-email" type="email" autoComplete="off" {...field('email')} /></div>
        <div>
          <label htmlFor="u-pw">{user.id ? 'New password (optional)' : 'Password'}</label>
          <div style={{ display: 'flex', gap: 6 }}>
            <input id="u-pw" type="text" autoComplete="off" placeholder="At least 8 characters" {...field('password')} />
            {form.password
              ? <button type="button" className="btn btn-sm btn-outline" title="Copy password" aria-label="Copy password"
                  onClick={() => navigator.clipboard?.writeText(form.password)}><Copy size={14} /></button>
              : <button type="button" className="btn btn-sm btn-outline" onClick={() => setForm({ ...form, password: newPassword() })}>Generate</button>}
          </div>
        </div>
      </div>

      <h4 style={{ margin: '20px 0 4px' }}>Roles</h4>
      <p style={{ ...muted, margin: '0 0 8px' }}>Pick one or more. Permissions add up.</p>
      {roles.length === 0 && <p style={muted}>No roles yet. You can create one in the Roles tab and assign it later.</p>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        {roles.map((r) => (
          <label key={r.id} title={r.description || undefined} style={{
            display: 'flex', gap: 8, alignItems: 'center', margin: 0, padding: '6px 12px', cursor: 'pointer', borderRadius: 8, fontWeight: 400,
            border: `1px solid ${roleIds.includes(r.id) ? 'var(--color-primary)' : 'var(--color-border)'}`,
          }}>
            <input type="checkbox" checked={roleIds.includes(r.id)}
              onChange={() => setRoleIds((ids) => (ids.includes(r.id) ? ids.filter((x) => x !== r.id) : [...ids, r.id]))} />
            {r.name}
          </label>
        ))}
      </div>

      {dataModules.length > 0 && (
        <>
          <h4 style={{ margin: '20px 0 4px' }}>Data access</h4>
          <p style={{ ...muted, margin: '0 0 8px' }}>
            Whose records this user sees. They can always see their own. What they can do with a record (edit, delete…) comes from the roles.
          </p>
          <DataAccess modules={dataModules} access={access} onChange={setAccess} people={people} />
        </>
      )}
    </Modal>
  );
}

// ── Page ────────────────────────────────────────────────

const describe = (role, catalog) => catalog.modules
  .map((m) => [m, m.actions.filter((a) => role.permissions.includes(`${m.key}.${a}`))])
  .filter(([, acts]) => acts.length);

export default function TeamPage() {
  const { me } = usePermissions();
  const [tab, setTab] = useState('users');
  const [data, setData] = useState(null);
  const [modal, setModal] = useState(null);   // { user } | { role }
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const [c, r, u] = await Promise.all([getTeamCatalog(), listTeamRoles(), listTeamUsers()]);
      setData({ catalog: c.data, roles: r.data, users: u.data });
    } catch (e) { setError(errText(e, 'Could not load users and roles')); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!notice) return undefined;
    const t = setTimeout(() => setNotice(''), 5000);
    return () => clearTimeout(t);
  }, [notice]);

  const close = useCallback(() => setModal(null), []);
  const saved = (msg) => { setModal(null); setError(''); setNotice(msg); load(); };
  const run = async (fn, msg) => {
    try { await fn(); saved(msg); } catch (e) { setError(errText(e, 'That did not work. Try again.')); }
  };
  const removeRole = (r) => {
    const who = r.user_count ? ` ${r.user_count} user${r.user_count > 1 ? 's' : ''} will lose these permissions.` : '';
    if (window.confirm(`Delete the role "${r.name}"?${who}`)) run(() => deleteTeamRole(r.id), 'Role deleted');
  };
  const removeUser = (u) => {
    if (window.confirm(`Delete ${u.full_name}? They can no longer sign in. The records they made stay and become yours.`)) {
      run(() => deleteTeamUser(u.id), 'User deleted');
    }
  };

  if (!data) {
    return (
      <div className="page container">
        {error ? <div className="alert alert-error"><AlertCircle size={16} /> {error}</div>
          : <div className="loading-container"><div className="spinner" /></div>}
      </div>
    );
  }
  const { catalog, roles, users } = data;

  return (
    <div className="page container">
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <h1 className="sr-only">Users &amp; Roles</h1>
          <p style={{ color: 'var(--color-text-secondary)' }}>Add people to your organisation and decide what each of them can do and see.</p>
        </div>
        {tab === 'users'
          ? <button type="button" className="btn btn-primary" onClick={() => setModal({ user: {} })}><Plus size={16} /> New user</button>
          : <button type="button" className="btn btn-primary" onClick={() => setModal({ role: {} })}><Plus size={16} /> New role</button>}
      </div>

      {notice && <div className="alert alert-success" role="status"><CheckCircle size={16} /> {notice}</div>}
      {error && <div className="alert alert-error" role="alert"><AlertCircle size={16} /> {error}</div>}

      <div role="tablist" style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
        {[['users', `Users (${users.length})`, Users], ['roles', `Roles (${roles.length})`, Shield]].map(([k, l, Icon]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`btn btn-sm ${tab === k ? 'btn-primary' : 'btn-outline'}`}><Icon size={14} /> {l}</button>
        ))}
      </div>

      <div className="card" style={{ overflowX: 'auto' }}>
        {tab === 'users' && (users.length === 0 ? (
          <div style={{ padding: 40, textAlign: 'center' }}>
            <p style={muted}>{roles.length ? 'No users yet.' : 'Start with a role (what people can do), then add users and give them the role.'}</p>
            <button type="button" className="btn btn-primary" onClick={() => (roles.length ? setModal({ user: {} }) : (setTab('roles'), setModal({ role: {} })))}>
              <Plus size={16} /> {roles.length ? 'New user' : 'Create the first role'}
            </button>
          </div>
        ) : (
          <table className="table" style={{ width: '100%' }}>
            <thead><tr><th>Name</th><th>Roles</th><th>Data access</th><th>Status</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {users.map((u) => {
                const perms = new Set(roles.filter((r) => u.roles.some((x) => x.id === r.id)).flatMap((r) => r.permissions));
                const wider = catalog.modules.filter((m) => m.data && perms.has(`${m.key}.view`) && u.access[m.key]?.scope !== 'own');
                return (
                  <tr key={u.id}>
                    <td><strong>{u.full_name}</strong><div style={muted}>{u.email}</div></td>
                    <td>{u.roles.length
                      ? <span style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>{u.roles.map((r) => <span key={r.id} className="badge badge-national">{r.name}</span>)}</span>
                      : <span style={{ color: 'var(--color-warning-text)', fontSize: '0.84rem' }}>No role: can’t open anything</span>}</td>
                    <td style={{ fontSize: '0.84rem' }}>
                      {wider.map((m) => <div key={m.key}>{m.label}: {u.access[m.key].scope === 'all' ? 'all data' : 'selected data'}</div>)}
                      {perms.size > 0 && <div style={muted}>{wider.length ? 'Other modules: own data' : 'Own data only'}</div>}
                    </td>
                    <td><span className={`badge ${u.is_active ? 'badge-success' : 'badge-danger'}`}>{u.is_active ? 'Active' : 'Deactivated'}</span></td>
                    <td style={{ whiteSpace: 'nowrap', textAlign: 'right' }}>
                      <button type="button" className="btn btn-sm btn-ghost" onClick={() => run(() => saveTeamUser(u.id, { is_active: !u.is_active }), u.is_active ? `${u.full_name} can no longer sign in` : `${u.full_name} can sign in again`)}>
                        {u.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                      <button type="button" className="btn btn-sm btn-ghost" onClick={() => setModal({ user: u })} aria-label={`Edit ${u.full_name}`} title="Edit"><Edit3 size={14} /></button>
                      <button type="button" className="btn btn-sm btn-ghost" onClick={() => removeUser(u)} aria-label={`Delete ${u.full_name}`} title="Delete"><Trash2 size={14} /></button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ))}

        {tab === 'roles' && (roles.length === 0 ? (
          <div style={{ padding: 40, textAlign: 'center' }}>
            <p style={muted}>A role is a set of permissions, for example “Survey Manager” or “Viewer”.</p>
            <button type="button" className="btn btn-primary" onClick={() => setModal({ role: {} })}><Plus size={16} /> Create the first role</button>
          </div>
        ) : (
          <table className="table" style={{ width: '100%' }}>
            <thead><tr><th>Role</th><th>Permissions</th><th>Users</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {roles.map((r) => (
                <tr key={r.id}>
                  <td><strong>{r.name}</strong>{r.description && <div style={muted}>{r.description}</div>}</td>
                  <td style={{ fontSize: '0.84rem' }}>
                    {describe(r, catalog).map(([m, acts]) => (
                      <div key={m.key}><strong style={{ fontWeight: 500 }}>{m.label}:</strong>{' '}
                        <span style={muted}>{acts.length === m.actions.length ? 'everything' : acts.map((a) => catalog.actions[a]).join(', ')}</span></div>
                    ))}
                  </td>
                  <td>{r.user_count}</td>
                  <td style={{ whiteSpace: 'nowrap', textAlign: 'right' }}>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => setModal({ role: r })} aria-label={`Edit ${r.name}`} title="Edit"><Edit3 size={14} /></button>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => removeRole(r)} aria-label={`Delete ${r.name}`} title="Delete"><Trash2 size={14} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      </div>

      {modal?.role && <RoleModal role={modal.role} catalog={catalog} onClose={close} onSaved={saved} />}
      {modal?.user && <UserModal user={modal.user} roles={roles} users={users} catalog={catalog} admin={me} onClose={close} onSaved={saved} />}
    </div>
  );
}
