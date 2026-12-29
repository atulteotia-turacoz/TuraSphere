import React, { useCallback, useEffect, useState } from 'react';
import { Edit3, Loader, Plus, Trash2 } from 'lucide-react';
import { createDrProject, deleteDrProject, listDrProjects, updateDrProject } from '../services/api';
import { errorMessage } from '../utils/apiError';

const BLANK = { code: '', title: '', brief: '' };

/** KOL Database → doctor → Projects. The doctor sees the same list in their portal. */
export default function DoctorProjects({ contact, onCount }) {
  const [items, setItems] = useState(null);
  const [form, setForm] = useState(null);       // null = closed; with an id = editing that one
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(() => listDrProjects(contact.id)
    .then((r) => { setItems(r.data); onCount(r.data.length); setError(''); })
    .catch((e) => setError(errorMessage(e, 'Could not load the projects.'))), [contact.id, onCount]);
  useEffect(() => { load(); }, [load]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    const { id, code, title, brief } = form;
    setBusy(true); setError('');
    try {
      await (id ? updateDrProject(contact.id, id, { code, title, brief }) : createDrProject(contact.id, { code, title, brief }));
      setForm(null);
      await load();
    } catch (err) { setError(errorMessage(err, 'Could not save the project.')); }
    finally { setBusy(false); }
  };
  const remove = async (p) => {
    if (!window.confirm(`Delete project ${p.code}, "${p.title}"? ${contact.name} will no longer see it.`)) return;
    try { await deleteDrProject(contact.id, p.id); await load(); }
    catch (err) { setError(errorMessage(err, 'Could not delete the project.')); }
  };

  return (
    <div>
      {error && <div className="alert alert-error" style={{ marginBottom: 12 }}>{error}</div>}
      {form ? (
        <form onSubmit={save} className="card" style={{ padding: 16, marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px' }}>{form.id ? 'Edit project' : 'Add project'}</h4>
          <div className="form-group">
            <label htmlFor="dp-code">Project code *</label>
            <input id="dp-code" className="form-control" value={form.code} onChange={set('code')} maxLength={50} required autoFocus />
          </div>
          <div className="form-group">
            <label htmlFor="dp-title">Project title *</label>
            <input id="dp-title" className="form-control" value={form.title} onChange={set('title')} maxLength={255} required />
          </div>
          <div className="form-group">
            <label htmlFor="dp-brief">Project brief</label>
            <textarea id="dp-brief" className="form-control" rows={6} value={form.brief} onChange={set('brief')} maxLength={10000} />
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="btn btn-sm btn-primary" disabled={busy || !form.code.trim() || !form.title.trim()}>{form.id ? 'Save changes' : 'Add project'}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setForm(null); setError(''); }}>Cancel</button>
          </div>
        </form>
      ) : (
        <button type="button" data-perm="kol_database.edit" className="btn btn-sm btn-primary" style={{ marginBottom: 14 }} onClick={() => setForm(BLANK)}>
          <Plus size={14} /> Add project
        </button>
      )}
      {items === null ? !error && <Loader size={18} className="spinning" /> : items.length === 0 ? (
        <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.88rem' }}>No projects yet. {contact.name} sees the projects you add here in their portal.</div>
      ) : items.map((p) => (
        <div key={p.id} style={{ display: 'flex', gap: 8, padding: '12px 0', borderTop: '1px solid var(--color-border-light)' }}>
          <div style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
            <div style={{ fontSize: '0.8rem', color: 'var(--color-text-secondary)' }}>{p.code}</div>
            <div style={{ fontWeight: 500 }}>{p.title}</div>
            {p.brief && <div className="project-brief is-short">{p.brief}</div>}
          </div>
          <button type="button" data-perm="kol_database.edit" className="btn btn-sm btn-ghost" onClick={() => { setForm({ ...p, brief: p.brief || '' }); setError(''); }} title="Edit project" aria-label={`Edit ${p.code}`}><Edit3 size={15} /></button>
          <button type="button" data-perm="kol_database.delete" className="btn btn-sm btn-ghost" onClick={() => remove(p)} title="Delete project" aria-label={`Delete ${p.code}`}><Trash2 size={15} /></button>
        </div>
      ))}
    </div>
  );
}
