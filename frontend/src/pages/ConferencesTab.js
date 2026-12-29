import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Bell, CheckCircle, Edit3, Loader, Plus, Search, Trash2 } from 'lucide-react';
import ConferenceCalendar, { conferenceDates, formatDay } from '../components/ConferenceCalendar';
import {
  createConference, deleteConference, listConferences, listDrContacts, listDrEmailTypes, listDrTemplates, updateConference,
} from '../services/api';
import { usePermissions } from '../services/permissions';
import { errorMessage } from '../utils/apiError';
import { ComposeModal, Modal, STATUS } from './DrCommunicationsTab';

/** KOL → Conference Calendar: what doctors see in their portal, and telling them about it by email. */

const EMPTY = { name: '', start_date: '', end_date: '', venue: '', region: '', speciality: '', website: '',
  abstract_deadline: '', registration_deadline: '', description: '' };

function ConferenceForm({ initial, onClose, onSaved }) {
  const [form, setForm] = useState(() => Object.fromEntries(Object.keys(EMPTY).map((k) => [k, initial?.[k] || ''])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const field = (k, label, props = {}) => (
    <div style={props.wide ? { gridColumn: '1 / -1' } : undefined}>
      <label className="form-label" htmlFor={`conf-${k}`}>{label}</label>
      <input id={`conf-${k}`} className="form-control" type={props.type || 'text'} min={props.min} maxLength={props.max || 255}
        value={form[k]} onChange={(e) => setForm((f) => ({ ...f, [k]: e.target.value }))} />
    </div>
  );
  const save = async () => {
    setBusy(true); setError('');
    const data = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim() || null]));
    try { if (initial) await updateConference(initial.id, data); else await createConference(data); onSaved(); }
    catch (err) { setError(errorMessage(err, 'Could not save the conference.')); setBusy(false); }
  };
  return (
    <Modal title={initial ? 'Edit conference' : 'Add conference'} onClose={onClose} width={640}
      footer={<>
        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn-primary" onClick={save} disabled={busy || !form.name.trim() || !form.start_date}>{busy ? 'Saving…' : 'Save'}</button>
      </>}>
      {error && <div className="alert alert-error">{error}</div>}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12 }}>
        {field('name', 'Conference name', { wide: true })}
        {field('start_date', 'Starts on', { type: 'date' })}
        {field('end_date', 'Ends on (empty = one day)', { type: 'date', min: form.start_date })}
        {field('venue', 'Venue')}
        {field('region', 'City / country')}
        {field('speciality', 'Speciality')}
        {field('website', 'Website', { max: 990 })}
        {field('abstract_deadline', 'Last date for abstracts', { type: 'date' })}
        {field('registration_deadline', 'Last date to register', { type: 'date' })}
        <div style={{ gridColumn: '1 / -1' }}>
          <label className="form-label" htmlFor="conf-description">Details</label>
          <textarea id="conf-description" className="form-control" rows={4} maxLength={10000} value={form.description}
            onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))} />
        </div>
      </div>
    </Modal>
  );
}

const same = (a, b) => (a || '').trim().toLowerCase() === b.toLowerCase();
const options = (rows, k) => [...new Map(rows.map((r) => (r[k] || '').trim()).filter(Boolean).map((v) => [v.toLowerCase(), v])).values()]
  .sort((a, b) => a.localeCompare(b));

function RecipientsModal({ conference, contacts, onClose, onNext }) {
  const [f, setF] = useState({ q: '', region: '', speciality: '', status: '', login: '', told: '' });
  const [sel, setSel] = useState(() => new Set());
  const told = useMemo(() => new Set(conference.notified_ids), [conference]);
  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }));
  const q = f.q.trim().toLowerCase();
  const rows = contacts.filter((c) =>
    (!f.region || same(c.region, f.region)) && (!f.speciality || same(c.speciality, f.speciality)) &&
    (!f.status || c.status === f.status) && (!f.login || (f.login === 'yes') === !!c.login) &&
    (!f.told || (f.told === 'yes') === told.has(c.id)) &&
    (!q || [c.name, c.email, c.phone, c.region, c.institution].some((v) => (v || '').toLowerCase().includes(q))));
  const allOn = rows.length > 0 && rows.every((r) => sel.has(r.id));
  const toggleAll = () => setSel((s) => { const n = new Set(s); rows.forEach((r) => (allOn ? n.delete(r.id) : n.add(r.id))); return n; });
  const toggle = (id) => setSel((s) => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n; });
  const pick = (k, label, opts) => (
    <select className="form-control" aria-label={label} value={f[k]} onChange={set(k)} style={{ width: 'auto', flex: '1 1 140px' }}>
      <option value="">{label}: all</option>
      {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
  const plain = (k) => options(contacts, k).map((v) => [v, v]);
  return (
    <Modal title={`Notify KOLs: ${conference.name}`} onClose={onClose} width={860}
      footer={<>
        <span style={{ marginRight: 'auto', fontSize: '0.88rem' }}>
          <strong>{sel.size}</strong> selected {sel.size > 0 && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setSel(new Set())}>Clear</button>}
        </span>
        <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn-primary" disabled={!sel.size} onClick={() => onNext(contacts.filter((c) => sel.has(c.id)))}>Write the email</button>
      </>}>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
        <div style={{ position: 'relative', flex: '2 1 220px' }}>
          <input className="form-control" aria-label="Search KOLs" placeholder="Search name, email, hospital" value={f.q} onChange={set('q')} style={{ paddingLeft: 32 }} />
          <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--color-text-light)' }} />
        </div>
        {pick('region', 'Region', plain('region'))}
        {pick('speciality', 'Speciality', plain('speciality'))}
        {pick('status', 'Status', Object.entries(STATUS).map(([k, v]) => [k, v.label]))}
        {pick('login', 'Login', [['yes', 'Has login'], ['no', 'No login']])}
        {pick('told', 'Notified', [['no', 'Not yet notified'], ['yes', 'Already notified']])}
      </div>
      <label style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '6px 10px', fontWeight: 600, cursor: 'pointer' }}>
        <input type="checkbox" checked={allOn} disabled={!rows.length} onChange={toggleAll} /> Select all {rows.length} in this list
      </label>
      <div style={{ maxHeight: 340, overflowY: 'auto', border: '1px solid var(--color-border-light)', borderRadius: 8 }}>
        {rows.length === 0 ? <div style={{ padding: 24, textAlign: 'center', color: 'var(--color-text-secondary)' }}>No doctors match.</div> : rows.map((c) => (
          <label key={c.id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '8px 10px', cursor: 'pointer', borderBottom: '1px solid var(--color-border-light)', fontWeight: 400 }}>
            <input type="checkbox" checked={sel.has(c.id)} onChange={() => toggle(c.id)} />
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ fontWeight: 600 }}>{c.name}</span>
              <span style={{ display: 'block', fontSize: '0.78rem', color: 'var(--color-text-secondary)', overflowWrap: 'anywhere' }}>
                {[c.speciality, c.region, c.email || 'No email'].filter(Boolean).join(' · ')}{c.unsubscribed ? ' · Unsubscribed' : ''}
              </span>
            </span>
            {told.has(c.id) && <span style={{ fontSize: '0.76rem', color: 'var(--color-success-text)' }}>Notified</span>}
          </label>
        ))}
      </div>
    </Modal>
  );
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');

function announcement(c, organization) {
  const lines = [
    `Date: ${conferenceDates(c)}`,
    (c.venue || c.region) && `Venue: ${esc([c.venue, c.region].filter(Boolean).join(', '))}`,
    c.abstract_deadline && `Last date for abstracts: ${formatDay(c.abstract_deadline)}`,
    c.registration_deadline && `Last date to register: ${formatDay(c.registration_deadline)}`,
  ].filter(Boolean).join('\n');
  return {
    kind: 'Conference', subject: `${c.name}, ${conferenceDates(c)}`,
    body: [`Dear {{name}},`, `We would like to inform you about <b>${esc(c.name)}</b>.`, lines, c.description && esc(c.description),
      c.website && `<a href="${esc(c.website)}">Visit the conference website</a>`, `Regards,\n${esc(organization || '')}`].filter(Boolean).join('\n\n'),
  };
}

export default function ConferencesTab() {
  const { me, can } = usePermissions();
  const canNotify = can('kol_database.view') && can('kol_database.send');
  const [items, setItems] = useState(null);
  const [doctors, setDoctors] = useState(null);     // {contacts, templates, types}, loaded for the first notification
  const [modal, setModal] = useState(null);         // {edit: c|null} | {notify: c} | {compose: c, to: [...]}
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(() => listConferences().then((r) => { setItems(r.data); setError(''); })
    .catch((e) => setError(errorMessage(e, 'Could not load the conferences.'))), []);
  useEffect(() => { load(); }, [load]);

  const notify = async (c) => {
    setNotice(''); setError('');
    try {
      const [contacts, templates, types] = await Promise.all([listDrContacts(), listDrTemplates(), listDrEmailTypes()]);
      setDoctors({ contacts: contacts.data, templates: templates.data, types: types.data });
      setModal({ notify: c });
    } catch (e) { setError(errorMessage(e, 'Could not load the doctors.')); }
  };
  const remove = async (c) => {
    if (!window.confirm(`Delete ${c.name}? It also disappears from the doctors' portal.`)) return;
    try { await deleteConference(c.id); load(); } catch (e) { setError(errorMessage(e, 'Could not delete the conference.')); }
  };
  const sent = (r) => {
    setModal(null);
    const skipped = [r.skipped_no_email && `${r.skipped_no_email} without email`, r.skipped_unsubscribed && `${r.skipped_unsubscribed} unsubscribed`].filter(Boolean);
    setNotice((r.sent ? 'Notification sent.' : `Sending to ${r.queued} doctor${r.queued === 1 ? '' : 's'} in the background.`)
      + (skipped.length ? ` Skipped: ${skipped.join(', ')}.` : '') + ' Opens and clicks show in KOL Database → Email log.');
    load(); setTimeout(load, 8000);
  };

  if (!items) return error ? <div className="alert alert-error">{error}</div> : <div style={{ padding: 48, textAlign: 'center' }}><Loader size={22} className="spinning" /></div>;
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 14 }}>
        <button data-perm="conferences.create" className="btn btn-primary" onClick={() => setModal({ edit: null })}><Plus size={15} /> Add conference</button>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {notice && <div className="alert alert-success" style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle size={16} /> {notice}</div>}
      <ConferenceCalendar conferences={items} empty="No upcoming conferences. Add one and every doctor with a login sees it."
        actions={(c) => (
          <>
            {canNotify && <button className="btn btn-sm btn-primary" onClick={() => notify(c)}><Bell size={14} /> Notify KOLs</button>}
            <button data-perm="conferences.edit" className="btn btn-sm btn-ghost" aria-label={`Edit ${c.name}`} title="Edit" onClick={() => setModal({ edit: c })}><Edit3 size={14} /></button>
            <button data-perm="conferences.delete" className="btn btn-sm btn-ghost" aria-label={`Delete ${c.name}`} title="Delete" onClick={() => remove(c)}><Trash2 size={14} /></button>
            {c.notified_ids.length > 0 && <div style={{ flexBasis: '100%', fontSize: '0.8rem', color: 'var(--color-text-secondary)' }}>{c.notified_ids.length} notified</div>}
          </>
        )} />
      {modal && 'edit' in modal && <ConferenceForm initial={modal.edit} onClose={() => setModal(null)} onSaved={() => { setModal(null); load(); }} />}
      {modal?.notify && <RecipientsModal conference={modal.notify} contacts={doctors.contacts} onClose={() => setModal(null)} onNext={(to) => setModal({ compose: modal.notify, to })} />}
      {modal?.compose && <ComposeModal recipients={modal.to} templates={doctors.templates} types={doctors.types} conferenceId={modal.compose.id}
        initial={announcement(modal.compose, me?.organization)} onClose={() => setModal(null)} onSent={sent} />}
    </div>
  );
}
