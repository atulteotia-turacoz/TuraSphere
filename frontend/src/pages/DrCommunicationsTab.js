import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import {
  Search, Upload, Plus, Mail, Send, X, Phone, MessageCircle, StickyNote, FileText, Loader,
  AlertCircle, CheckCircle, Trash2, Edit3, ArrowDownLeft, ArrowUpRight, MapPin, Newspaper,
  BellOff, Building2, Eye, KeyRound, RotateCw, Paperclip, Image as ImageIcon, History, Download, Monitor, Smartphone,
} from 'lucide-react';
import Pagination from '../components/Pagination';
import {
  listDrContacts, createDrContact, updateDrContact, deleteDrContact, importDrContacts,
  listDrCommunications, logDrCommunication, deleteDrCommunication, listDrProjects,
  listDrTemplates, createDrTemplate, updateDrTemplate, deleteDrTemplate, previewDrEmail, sendDrEmail,
  listDrEmailTypes, listDrFailedEmails, resendDrEmails, uploadDrAttachment, drFileUrl,
  getDrAccount, updateDrAccount, listDrEmailLog, getDrCommunication, exportDrContacts, exportDrEmailLog, listPolls,
} from '../services/api';
import { usePermissions } from '../services/permissions';
import DoctorLoginModal from './DoctorLoginModal';
import DoctorProjects from './DoctorProjects';

/**
 * Assessments → Dr Communications. An outreach list of doctors (import the calling
 * sheet or add by hand), email / newsletter templates, bulk or one-to-one sending,
 * and each doctor's full communication timeline.
 */

export const STATUS = {
  new: { label: 'New', color: 'var(--color-text-secondary)', bg: 'var(--color-surface-raised)' },
  interested: { label: 'Interested', color: 'var(--color-success-text)', bg: 'var(--color-success-bg)' },
  awaiting: { label: 'Awaiting response', color: 'var(--color-warning-text)', bg: 'var(--color-warning-bg)' },
  not_interested: { label: 'Not interested', color: 'var(--color-error-text)', bg: 'var(--color-error-bg)' },
  invalid: { label: 'Invalid / wrong no.', color: 'var(--color-text-light)', bg: 'var(--color-surface-raised)' },
  no_contact: { label: 'No contact details', color: 'var(--color-text-light)', bg: 'var(--color-surface-raised)' },
};
const STATUS_KEYS = ['interested', 'awaiting', 'not_interested', 'invalid', 'no_contact', 'new'];

const CHANNEL = {
  call: { label: 'Call', icon: Phone },
  whatsapp: { label: 'WhatsApp', icon: MessageCircle },
  email: { label: 'Email', icon: Mail },
  newsletter: { label: 'Newsletter', icon: Newspaper },
  note: { label: 'Note', icon: StickyNote },
};

const PLACEHOLDERS = ['{{name}}', '{{title}}', '{{first_name}}', '{{middle_name}}', '{{last_name}}', '{{region}}', '{{speciality}}'];

const errText = (err, fallback) => {
  const d = err?.response?.data?.detail;
  return typeof d === 'string' ? d : fallback;
};

function StatusPill({ status }) {
  const s = STATUS[status] || STATUS.new;
  return (
    <span style={{ display: 'inline-block', padding: '3px 10px', borderRadius: 999, fontSize: '0.76rem', fontWeight: 600,
      color: s.color, background: s.bg, whiteSpace: 'nowrap' }}>{s.label}</span>
  );
}

function fmtDate(iso, withTime = false) {
  if (!iso) return '';
  const d = new Date(/(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}Z`);
  return d.toLocaleString('en-IN', withTime
    ? { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    : { day: 'numeric', month: 'short', year: 'numeric' });
}

export function Modal({ title, onClose, children, footer, width = 560 }) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: width }}>
        <div className="modal-header">
          <h3>{title}</h3>
          <button type="button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
    </div>
  );
}

// Email type: the ready-made ones, any the user has used, and "+ Add new type".
const ADD_TYPE = '__add__';
const isNewsletter = (k) => (k || '').trim().toLowerCase() === 'newsletter';
const typeLabel = (k) => { const v = (k || 'Email').trim(); return v.charAt(0).toUpperCase() + v.slice(1); };

function TypeSelect({ value, onChange, types }) {
  const [extra, setExtra] = useState([]);
  const all = [...types, ...extra];
  if (value && !all.some(t => t.toLowerCase() === value.toLowerCase())) all.push(typeLabel(value));
  const pick = (v) => {
    if (v !== ADD_TYPE) { onChange(v); return; }
    const name = (window.prompt('Name of the new email type (e.g. Event invitation, Survey request):') || '').trim().slice(0, 50);
    if (!name) return;
    const existing = all.find(t => t.toLowerCase() === name.toLowerCase());
    if (!existing) setExtra(x => [...x, name]);
    onChange(existing || name);
  };
  return (
    <select className="form-control" value={all.find(t => t.toLowerCase() === (value || '').toLowerCase()) || value} onChange={e => pick(e.target.value)}>
      {all.map(t => <option key={t} value={t}>{t}</option>)}
      <option value={ADD_TYPE}>+ Add new type…</option>
    </select>
  );
}

// ── Attachments + pictures in the message ────────────────
const ACCEPT_FILES = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx';
const ACCEPT_IMAGES = '.png,.jpg,.jpeg,.gif,.webp';
const fmtSize = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function AttachmentsField({ files, onChange }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inputRef = useRef(null);

  const add = async (list) => {
    setBusy(true); setError('');
    const added = [];
    for (const f of list) {
      try { added.push((await uploadDrAttachment(f)).data); }
      catch (err) { setError(`${f.name}: ${errText(err, 'upload failed')}`); }
    }
    if (added.length) onChange([...files, ...added]);
    setBusy(false);
    if (inputRef.current) inputRef.current.value = '';
  };
  const total = files.reduce((n, f) => n + (f.size || 0), 0);

  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <button type="button" className="btn btn-sm btn-outline" onClick={() => inputRef.current?.click()} disabled={busy}>
          {busy ? <Loader size={13} className="spinning" /> : <Paperclip size={13} />} Attach files
        </button>
        <span style={{ fontSize: '0.76rem', color: 'var(--color-text-light)' }}>
          PDF, images, Word, Excel, PowerPoint · up to 10 MB each, 20 MB in total{files.length ? ` · ${fmtSize(total)} attached` : ''}
        </span>
        <input ref={inputRef} type="file" multiple accept={ACCEPT_FILES} style={{ display: 'none' }} onChange={e => add([...(e.target.files || [])])} />
      </div>
      {files.length > 0 && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
          {files.map(f => (
            <span key={f.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '4px 6px 4px 10px', borderRadius: 999,
              border: '1px solid var(--color-border)', fontSize: '0.8rem', background: 'var(--color-surface-raised)' }}>
              <Paperclip size={12} />
              <a href={drFileUrl(f.path)} target="_blank" rel="noreferrer" style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.name}</a>
              <span style={{ color: 'var(--color-text-light)' }}>{fmtSize(f.size)}</span>
              <button type="button" onClick={() => onChange(files.filter(x => x.id !== f.id))} aria-label={`Remove ${f.name}`}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--color-text-light)', padding: 2, display: 'inline-flex' }}><X size={13} /></button>
            </span>
          ))}
        </div>
      )}
      {error && <div style={{ color: 'var(--color-error-text)', fontSize: '0.8rem', marginTop: 6 }}>{error}</div>}
    </div>
  );
}

// "Insert image": uploads a picture and puts [[image:ID]] at the cursor; it shows inside the email.
function InsertImageButton({ textareaRef, value, onChange }) {
  const [busy, setBusy] = useState(false);
  const inputRef = useRef(null);
  const pick = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const a = (await uploadDrAttachment(file)).data;
      const el = textareaRef.current;
      const pos = el ? el.selectionStart : value.length;
      const token = `\n[[image:${a.id}]]\n`;
      onChange(value.slice(0, pos) + token + value.slice(pos));
      requestAnimationFrame(() => { if (el) { el.focus(); el.selectionStart = el.selectionEnd = pos + token.length; } });
    } catch (err) { window.alert(errText(err, 'Could not upload the image')); }
    finally { setBusy(false); if (inputRef.current) inputRef.current.value = ''; }
  };
  return (
    <>
      <button type="button" className="btn btn-sm btn-ghost" style={{ padding: '2px 8px', fontSize: '0.76rem' }} onClick={() => inputRef.current?.click()} disabled={busy}
        title="Put a picture inside the message (e.g. a banner or poster)">
        {busy ? <Loader size={12} className="spinning" /> : <ImageIcon size={12} />} Insert image
      </button>
      <input ref={inputRef} type="file" accept={ACCEPT_IMAGES} style={{ display: 'none' }} onChange={e => pick(e.target.files?.[0])} />
    </>
  );
}

// ── Import ────────────────────────────────────────────────

function ImportModal({ onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);

  const run = async () => {
    if (!file) return;
    setBusy(true); setError('');
    try {
      const res = await importDrContacts(file);
      setResult(res.data);
      onDone();
    } catch (err) { setError(errText(err, 'Import failed')); }
    finally { setBusy(false); }
  };

  return (
    <Modal title="Import doctors" onClose={onClose}
      footer={result
        ? <button className="btn btn-primary" onClick={onClose}>Done</button>
        : <>
            <button className="btn btn-outline" onClick={onClose}>Cancel</button>
            <button className="btn btn-primary" onClick={run} disabled={!file || busy}>
              {busy ? <Loader size={14} className="spinning" /> : <Upload size={14} />} Import
            </button>
          </>}>
      {result ? (
        <div>
          <div className="alert alert-success" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <CheckCircle size={16} /> Imported: {result.created} new, {result.updated} updated{result.skipped ? `, ${result.skipped} rows without a name skipped` : ''}.
          </div>
          <p style={{ fontSize: '0.85rem', color: 'var(--color-text-secondary)' }}>
            {result.logged} entries from the sheet (calls, WhatsApp replies, emails, status) were added to the doctors' timelines.
          </p>
          <div style={{ fontSize: '0.8rem', color: 'var(--color-text-light)' }}>
            Columns read: {Object.entries(result.columns || {}).filter(([k]) => k !== 'serial').map(([k, v]) => `${v} → ${k.replace('_', ' ')}`).join(' · ')}
          </div>
        </div>
      ) : (
        <>
          <p style={{ fontSize: '0.88rem', color: 'var(--color-text-secondary)', marginTop: 0 }}>
            Upload the calling sheet (.xlsx or .csv). Name, speciality, region, email and contact number are read from
            their columns. Call status, WhatsApp replies, email status and the latest status go into each doctor's timeline.
            Importing the same sheet again updates doctors instead of adding them twice.
          </p>
          <a href="/downloads/dr-communications-import-template.csv" download
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.85rem', marginBottom: 12, fontWeight: 600 }}>
            <FileText size={14} /> Download the template (CSV)
          </a>
          <div style={{ fontSize: '0.78rem', color: 'var(--color-text-light)', margin: '-6px 0 12px' }}>
            Only <strong>First Name</strong> is required. A sheet with a single <strong>Name</strong> column also works: it is split into title, first, middle and last name. Replace the two example rows with your doctors; open it in Excel and save as .xlsx or .csv.
            Status words like Interested, Not interested, Awaiting response, Wrong no. / Invalid are understood.
          </div>
          <input type="file" accept=".xlsx,.csv" className="form-control" onChange={e => setFile(e.target.files?.[0] || null)} />
          {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}
        </>
      )}
    </Modal>
  );
}

// ── Add / edit doctor ────────────────────────────────────

function DoctorForm({ initial, onClose, onSaved }) {
  const [form, setForm] = useState({
    title: initial ? (initial.title || '') : 'Dr', first_name: initial?.first_name || initial?.name || '',
    middle_name: initial?.middle_name || '', last_name: initial?.last_name || '', speciality: initial?.speciality || '', region: initial?.region || '', institution: initial?.institution || '',
    email: initial?.email || '', phone: initial?.phone || '', status: initial?.status || 'new',
    status_note: initial?.status_note || '',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.value }));

  const save = async () => {
    setBusy(true); setError('');
    try {
      const res = initial ? await updateDrContact(initial.id, form) : await createDrContact(form);
      onSaved(res.data);
    } catch (err) { setError(errText(err, 'Could not save')); }
    finally { setBusy(false); }
  };

  return (
    <Modal title={initial ? 'Edit doctor' : 'Add doctor'} onClose={onClose}
      footer={<>
        <button className="btn btn-outline" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={save} disabled={busy || !form.first_name.trim()}>Save</button>
      </>}>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div style={{ gridColumn: '1 / -1', display: 'grid', gridTemplateColumns: '90px 1fr 1fr 1fr', gap: 10 }}>
          <div>
            <label className="form-label">Title</label>
            <input className="form-control" list="dr-title-options" value={form.title} onChange={set('title')} placeholder="Dr" />
            <datalist id="dr-title-options">{['Dr', 'Prof', 'Mr', 'Mrs', 'Ms'].map(t => <option key={t} value={t} />)}</datalist>
          </div>
          <div><label className="form-label">First name *</label><input className="form-control" value={form.first_name} onChange={set('first_name')} autoFocus /></div>
          <div><label className="form-label">Middle name</label><input className="form-control" value={form.middle_name} onChange={set('middle_name')} /></div>
          <div><label className="form-label">Last name</label><input className="form-control" value={form.last_name} onChange={set('last_name')} /></div>
        </div>
        <div><label className="form-label">Speciality</label><input className="form-control" value={form.speciality} onChange={set('speciality')} /></div>
        <div><label className="form-label">Region</label><input className="form-control" value={form.region} onChange={set('region')} /></div>
        <div style={{ gridColumn: '1 / -1' }}><label className="form-label">Hospital / institution</label><input className="form-control" value={form.institution} onChange={set('institution')} /></div>
        <div><label className="form-label">Email</label><input className="form-control" type="email" value={form.email} onChange={set('email')} /></div>
        <div><label className="form-label">Contact no.</label><input className="form-control" value={form.phone} onChange={set('phone')} /></div>
        <div>
          <label className="form-label">Status</label>
          <select className="form-control" value={form.status} onChange={set('status')}>
            {STATUS_KEYS.map(k => <option key={k} value={k}>{STATUS[k].label}</option>)}
          </select>
        </div>
        <div><label className="form-label">Status remark</label><input className="form-control" value={form.status_note} onChange={set('status_note')} /></div>
      </div>
      {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}
    </Modal>
  );
}

// ── Message: plain text or a designed HTML emailer, with polls ──

const STARTER_HTML = `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#f1f5f9;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
    <tr><td align="center" style="padding:24px 12px;">
      <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:#ffffff;">
        <tr><td style="padding:24px 32px;background:#2a7a3b;color:#ffffff;font-family:Arial,sans-serif;font-size:22px;font-weight:bold;">Your headline</td></tr>
        <tr><td style="padding:28px 32px;font-family:Arial,sans-serif;font-size:15px;line-height:24px;color:#1f2937;">
          <p style="margin:0 0 16px;">Dear Dr. {{last_name}},</p>
          <p style="margin:0 0 24px;">Write your message here.</p>
          <a href="https://www.example.com" style="display:inline-block;padding:12px 24px;background:#2a7a3b;color:#ffffff;text-decoration:none;font-weight:bold;border-radius:6px;">Read more</a>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>`;

const insertAt = (el, value, text) => {
  const a = el ? el.selectionStart : value.length;
  const b = el ? el.selectionEnd : value.length;
  requestAnimationFrame(() => { if (el) { el.focus(); el.selectionStart = el.selectionEnd = a + text.length; } });
  return value.slice(0, a) + text + value.slice(b);
};

function InsertPoll({ onInsert }) {
  const [polls, setPolls] = useState([]);
  useEffect(() => { listPolls().then(r => setPolls(r.data || [])).catch(() => setPolls([])); }, []);
  return (
    <select className="form-control" value="" aria-label="Insert a poll" onChange={e => e.target.value && onInsert(e.target.value)}
      style={{ width: 'auto', maxWidth: 230, height: 28, padding: '2px 32px 2px 8px', fontSize: '0.76rem' }}>
      <option value="">{polls.length ? 'Insert poll…' : 'No polls yet (create one in Polling)'}</option>
      {polls.map(p => <option key={p.id} value={p.id}>{p.title}{p.status !== 'active' ? ` (${p.status}, not open)` : ''}</option>)}
    </select>
  );
}

function MessageField({ form, onChange, rows, label }) {
  const ref = useRef(null);
  const fileRef = useRef(null);
  const [fileError, setFileError] = useState('');
  const isHtml = form.body_format === 'html';
  const setBody = (body) => onChange({ body });
  const insert = (text) => setBody(insertAt(ref.current, form.body, text));
  const canReplace = () => !form.body.trim() || window.confirm('Replace the current message?');

  const loadFile = async (file) => {
    if (!file) return;
    setFileError('');
    try {
      const body = await file.text();
      if (!body.trim()) setFileError(`${file.name} is empty.`);
      else if (canReplace()) onChange({ body, body_format: 'html' });
    } catch {   // e.g. a OneDrive / iCloud file that is not downloaded, or no permission
      setFileError(`Your browser could not read ${file.name}. If it is in OneDrive or iCloud, download it to this computer first, or copy it to Downloads and choose it again. You can also paste the HTML below.`);
    } finally { if (fileRef.current) fileRef.current.value = ''; }
  };

  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
        <span className="form-label" style={{ margin: 0 }}>{label}</span>
        <div role="group" aria-label="Message format" style={{ display: 'flex', gap: 4 }}>
          {[['text', 'Plain text'], ['html', 'HTML emailer']].map(([k, l]) => (
            <button key={k} type="button" aria-pressed={form.body_format === k} className={`btn btn-sm ${form.body_format === k ? 'btn-primary' : 'btn-outline'}`}
              style={{ padding: '3px 10px', fontSize: '0.78rem' }} onClick={() => onChange({ body_format: k })}>{l}</button>
          ))}
        </div>
        {isHtml && (
          <div style={{ display: 'flex', gap: 4, marginLeft: 'auto' }}>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => fileRef.current?.click()}><Upload size={13} /> Upload .html</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => canReplace() && setBody(STARTER_HTML)}>Use starter design</button>
            <input ref={fileRef} type="file" accept=".html,.htm" style={{ display: 'none' }} onChange={e => loadFile(e.target.files?.[0])} />
          </div>
        )}
      </div>
      {isHtml && fileError && <div className="alert alert-error" role="alert" style={{ marginBottom: 8 }}>{fileError}</div>}
      <textarea ref={ref} className="form-control" rows={rows} value={form.body} onChange={e => setBody(e.target.value)} aria-label="Message" spellCheck={!isHtml}
        placeholder={isHtml ? 'Paste your HTML here, upload an .html file, or use the starter design.' : 'Dear Dr. {{last_name}},\n\nThank you for speaking with our team…\n\nRegards,\nTuracoz'}
        style={isHtml ? { fontFamily: 'ui-monospace, Menlo, Consolas, monospace', fontSize: '0.8rem', lineHeight: 1.5 } : { fontFamily: 'inherit' }} />
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 6, fontSize: '0.78rem', color: 'var(--color-text-light)' }}>
        Insert: {PLACEHOLDERS.map(p => (
          <button key={p} type="button" className="btn btn-sm btn-ghost" style={{ padding: '2px 8px', fontSize: '0.76rem' }} onClick={() => insert(p)}>{p}</button>
        ))}
        <InsertImageButton textareaRef={ref} value={form.body} onChange={setBody} />
        <InsertPoll onInsert={(id) => insert(isHtml ? `[[poll:${id}]]` : `\n\n[[poll:${id}]]\n\n`)} />
      </div>
    </div>
  );
}

// The email as the doctor will see it, refreshed while typing.
function LivePreview({ payload, height = 420 }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [mobile, setMobile] = useState(false);
  const key = JSON.stringify(payload);
  const empty = !payload.body.trim();

  useEffect(() => {
    if (empty) { setData(null); setError(''); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      previewDrEmail(JSON.parse(key))
        .then(r => { if (live) { setData(r.data); setError(''); } })
        .catch(err => { if (live) setError(errText(err, 'Could not build the preview')); });
    }, 400);
    return () => { live = false; clearTimeout(t); };
  }, [key, empty]);

  return (
    <div style={{ border: '1px solid var(--color-border)', borderRadius: 10, overflow: 'hidden', minWidth: 0 }}>
      <div style={{ padding: '8px 12px', fontSize: '0.8rem', background: 'var(--color-surface-raised)', borderBottom: '1px solid var(--color-border-light)', display: 'flex', gap: 8, alignItems: 'flex-start' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ color: 'var(--color-text-secondary)' }}>Preview{data ? ` · To: ${data.to}` : ''}</div>
          <div style={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{data?.subject || 'No subject yet'}</div>
          {data?.attachments?.length > 0 && (
            <div style={{ marginTop: 4, display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              {data.attachments.map(a => <span key={a.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><Paperclip size={12} /> {a.name}</span>)}
            </div>
          )}
        </div>
        {[[false, 'Desktop', Monitor], [true, 'Mobile', Smartphone]].map(([m, l, Icon]) => (
          <button key={l} type="button" title={`${l} preview`} aria-label={`${l} preview`} aria-pressed={mobile === m}
            className={`btn btn-sm ${mobile === m ? 'btn-outline' : 'btn-ghost'}`} style={{ padding: '4px 8px' }} onClick={() => setMobile(m)}><Icon size={14} /></button>
        ))}
      </div>
      {error && <div className="alert alert-error" style={{ margin: 10 }}>{error}</div>}
      {data?.warnings?.map(w => (
        <div key={w} style={{ display: 'flex', gap: 6, padding: '8px 12px', fontSize: '0.8rem', color: 'var(--color-warning-text)', background: 'var(--color-warning-bg)' }}>
          <AlertCircle size={14} style={{ flexShrink: 0, marginTop: 2 }} /> {w}
        </div>
      ))}
      {data
        ? <div style={{ background: mobile ? 'var(--color-surface-raised)' : '#fff', textAlign: 'center' }}>
            <iframe title="Email preview" srcDoc={data.html} sandbox="" style={{ width: mobile ? 375 : '100%', maxWidth: '100%', height, border: 'none', background: '#fff', display: 'block', margin: '0 auto' }} />
          </div>
        : <div style={{ padding: 32, textAlign: 'center', fontSize: '0.85rem', color: 'var(--color-text-light)' }}>The preview appears here as you write.</div>}
    </div>
  );
}

// ── What happened to a sent email ────────────────────────

function TrackBadges({ t }) {
  if (!t) return <span title="Sent before email tracking was added" style={{ fontSize: '0.76rem', color: 'var(--color-text-light)' }}>Not tracked</span>;
  const badge = (label, on, title) => (
    <span title={title} style={{ padding: '2px 8px', borderRadius: 999, fontSize: '0.74rem', fontWeight: 600, whiteSpace: 'nowrap',
      color: on ? 'var(--color-success-text)' : 'var(--color-text-secondary)', background: on ? 'var(--color-success-bg)' : 'var(--color-surface-raised)' }}>{label}</span>
  );
  return (
    <span style={{ display: 'inline-flex', gap: 4, flexWrap: 'wrap' }}>
      {t.opens ? badge(`Opened${t.opens > 1 ? ` ×${t.opens}` : ''}`, true, `First opened ${fmtDate(t.first_open, true)}`) : badge('Not opened', false)}
      {t.clicks > 0 && badge(`Clicked${t.clicks > 1 ? ` ×${t.clicks}` : ''}`, true)}
      {t.votes > 0 && badge('Poll answered', true, t.answer)}
    </span>
  );
}

const EVENT_LABEL = { open: 'Opened the email', click: 'Clicked', vote: 'Answered' };

// ── Templates ────────────────────────────────────────────

function TemplateEditor({ initial, types, onCancel, onSaved }) {
  const [form, setForm] = useState({ name: initial?.name || '', kind: initial?.kind || 'Email', subject: initial?.subject || '', body: initial?.body || '', body_format: initial?.body_format || 'text' });
  const [files, setFiles] = useState(initial?.attachments || []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.value }));

  const save = async () => {
    setBusy(true); setError('');
    try {
      const payload = { ...form, attachment_ids: files.map(f => f.id) };
      const res = initial?.id ? await updateDrTemplate(initial.id, payload) : await createDrTemplate(payload);
      onSaved(res.data);
    } catch (err) { setError(errText(err, 'Could not save the template')); }
    finally { setBusy(false); }
  };

  return (
    <div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 200px', gap: 12 }}>
        <div><label className="form-label">Template name *</label><input className="form-control" value={form.name} onChange={set('name')} placeholder="e.g. Expert panel invitation" autoFocus /></div>
        <div>
          <label className="form-label">Type</label>
          <TypeSelect value={form.kind} types={types} onChange={(v) => setForm(f => ({ ...f, kind: v }))} />
        </div>
      </div>
      <label className="form-label" style={{ marginTop: 12 }}>Subject *</label>
      <input className="form-control" value={form.subject} onChange={set('subject')} placeholder="e.g. Invitation to join our dermatology expert panel" />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(420px, 100%), 1fr))', gap: 16, alignItems: 'start' }}>
        <MessageField form={form} rows={18} label="Message *" onChange={(v) => setForm(f => ({ ...f, ...v }))} />
        <div style={{ marginTop: 12 }}>
          <LivePreview payload={{ contact_ids: [], kind: form.kind, subject: form.subject, body: form.body, body_format: form.body_format, attachment_ids: files.map(f => f.id) }} />
        </div>
      </div>
      <AttachmentsField files={files} onChange={setFiles} />
      <p style={{ fontSize: '0.76rem', color: 'var(--color-text-light)', margin: '6px 0 0' }}>
        {form.body_format === 'html'
          ? 'Your HTML is sent as you wrote it. Put {{unsubscribe_url}} in a link to place the unsubscribe link yourself.'
          : 'A blank line starts a new paragraph.'}
        {' '}[[image:…]] is a picture and [[poll:…]] a poll with answer buttons. Opens, link clicks and poll answers are tracked in the Email log.
        An unsubscribe link is added at the bottom of newsletters and of any email sent to more than one doctor.
      </p>
      {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 14 }}>
        <button className="btn btn-outline" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" onClick={save} disabled={busy}>Save template</button>
      </div>
    </div>
  );
}

function TemplatesModal({ templates, types, onClose, onChange }) {
  const [editing, setEditing] = useState(null);   // null | {} (new) | template
  const [viewing, setViewing] = useState(null);

  const remove = async (t) => {
    if (!window.confirm(`Delete the template "${t.name}"?`)) return;
    await deleteDrTemplate(t.id);
    onChange();
  };

  return (
    <Modal title="Email templates" onClose={onClose} width={editing ? 1180 : 760}>
      {viewing ? (
        <div>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setViewing(null)} style={{ marginBottom: 10 }}>← Back to templates</button>
          <LivePreview height={480} payload={{ contact_ids: [], kind: viewing.kind, subject: viewing.subject, body: viewing.body, body_format: viewing.body_format, attachment_ids: (viewing.attachments || []).map(a => a.id) }} />
        </div>
      ) : editing ? (
        <TemplateEditor initial={editing} types={types} onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); onChange(); }} />
      ) : (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <span style={{ fontSize: '0.88rem', color: 'var(--color-text-secondary)' }}>Reusable emails and newsletters for your doctors.</span>
            <button data-perm="kol_database.create" className="btn btn-sm btn-primary" onClick={() => setEditing({})}><Plus size={14} /> New template</button>
          </div>
          {templates.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 32, color: 'var(--color-text-secondary)' }}>
              <FileText size={28} style={{ opacity: 0.5 }} />
              <div style={{ marginTop: 8 }}>No templates yet. Create one for your invitation email or newsletter.</div>
            </div>
          ) : templates.map(t => (
            <div key={t.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 4px', borderBottom: '1px solid var(--color-border-light)' }}>
              {isNewsletter(t.kind) ? <Newspaper size={18} style={{ color: 'var(--color-primary)' }} /> : <Mail size={18} style={{ color: 'var(--color-primary)' }} />}
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600 }}>{t.name} <span style={{ fontWeight: 400, fontSize: '0.78rem', color: 'var(--color-text-light)' }}>· {typeLabel(t.kind)}{t.body_format === 'html' ? ' · HTML' : ''}{t.attachments?.length ? ` · ${t.attachments.length} attachment${t.attachments.length !== 1 ? 's' : ''}` : ''}</span></div>
                <div style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.subject}</div>
                {t.stats && (
                  <div style={{ fontSize: '0.78rem', color: 'var(--color-text-secondary)', marginTop: 2 }}>
                    {t.stats.sent} sent · {t.stats.opened} opened · {t.stats.clicked} clicked{t.stats.voted ? ` · ${t.stats.voted} answered a poll` : ''}
                  </div>
                )}
              </div>
              <button className="btn btn-sm btn-ghost" onClick={() => setViewing(t)} title="Preview" aria-label={`Preview ${t.name}`}><Eye size={14} /></button>
              <button data-perm="kol_database.edit" className="btn btn-sm btn-ghost" onClick={() => setEditing(t)} title="Edit"><Edit3 size={14} /></button>
              <button data-perm="kol_database.delete" className="btn btn-sm btn-ghost" onClick={() => remove(t)} title="Delete"><Trash2 size={14} /></button>
            </div>
          ))}
        </>
      )}
    </Modal>
  );
}

// ── Compose: one doctor or many ──────────────────────────

const revealOnOpen = (el) => el?.scrollIntoView({ block: 'start' });   // stable: runs once, not on every key

/** `initial` pre-fills the message; `conferenceId` ties the email to a conference. */
export function ComposeModal({ recipients, templates, types, onClose, onSent, initial, conferenceId }) {
  const [tplId, setTplId] = useState('');
  const [form, setForm] = useState({ kind: 'Email', subject: '', body: '', body_format: 'text', ...initial });
  const [files, setFiles] = useState([]);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k) => (e) => { setForm(f => ({ ...f, [k]: e.target.value })); };

  const single = recipients.length === 1;
  const withEmail = recipients.filter(r => r.email);
  const unsub = single ? [] : withEmail.filter(r => r.unsubscribed);
  const sendable = withEmail.length - unsub.length;

  const pickTemplate = (id) => {
    setTplId(id);
    const t = templates.find(x => String(x.id) === String(id));
    if (t) { setForm({ kind: t.kind, subject: t.subject, body: t.body, body_format: t.body_format || 'text' }); setFiles(t.attachments || []); }
  };

  const payload = () => ({ contact_ids: recipients.map(r => r.id), kind: form.kind, subject: form.subject, body: form.body, body_format: form.body_format, template_id: tplId ? Number(tplId) : null, conference_id: conferenceId || null, attachment_ids: files.map(f => f.id) });

  const send = async () => {
    if (!single && !window.confirm(`Send this email (${typeLabel(form.kind)}) to ${sendable} doctor${sendable !== 1 ? 's' : ''}?`)) return;
    setBusy(true); setError('');
    try {
      const res = await sendDrEmail(payload());
      onSent(res.data);
    } catch (err) { setError(errText(err, 'Sending failed')); }
    finally { setBusy(false); }
  };

  return (
    <Modal width={760} onClose={onClose}
      title={single ? `Email ${recipients[0].name}` : `Send to ${recipients.length} doctors`}
      footer={<>
        <button className="btn btn-outline" onClick={() => setPreview(p => !p)} disabled={!form.body.trim()}><Eye size={14} /> {preview ? 'Hide preview' : 'Preview'}</button>
        <button className="btn btn-primary" onClick={send} disabled={busy || !sendable || !form.subject.trim() || !form.body.trim()}>
          {busy ? <Loader size={14} className="spinning" /> : <Send size={14} />} {single ? 'Send email' : `Send to ${sendable}`}
        </button>
      </>}>
      <div style={{ fontSize: '0.85rem', color: 'var(--color-text-secondary)', marginBottom: 14, padding: '10px 12px', borderRadius: 8, background: 'var(--color-surface-raised)' }}>
        {single
          ? (withEmail.length ? <>To: <strong>{recipients[0].email}</strong></> : <span style={{ color: 'var(--color-error-text)' }}>This doctor has no email address. Add one first.</span>)
          : <>
              <strong>{sendable}</strong> will receive it.
              {recipients.length - withEmail.length > 0 && <> {recipients.length - withEmail.length} have no email and are skipped.</>}
              {unsub.length > 0 && <> {unsub.length} unsubscribed and are skipped.</>}
              {' '}Each doctor gets their own copy (no one sees the other addresses), with an unsubscribe link at the bottom.
            </>}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 200px', gap: 12 }}>
        <div>
          <label className="form-label">Template</label>
          <select className="form-control" value={tplId} onChange={e => pickTemplate(e.target.value)}>
            <option value="">— Write a new message —</option>
            {templates.map(t => <option key={t.id} value={t.id}>{t.name} ({typeLabel(t.kind)})</option>)}
          </select>
        </div>
        <div>
          <label className="form-label">Type</label>
          <TypeSelect value={form.kind} types={types} onChange={(v) => setForm(f => ({ ...f, kind: v }))} />
        </div>
      </div>
      <label className="form-label" style={{ marginTop: 12 }}>Subject</label>
      <input className="form-control" value={form.subject} onChange={set('subject')} />
      <MessageField form={form} rows={9} label="Message" onChange={(v) => setForm(f => ({ ...f, ...v }))} />
      <div style={{ fontSize: '0.76rem', color: 'var(--color-text-light)', marginTop: 4 }}>
        Changes here apply to this send only; the template is not changed. Opens, link clicks and poll answers are tracked in the Email log.
      </div>
      <AttachmentsField files={files} onChange={setFiles} />
      {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}
      {preview && (
        <div ref={revealOnOpen} style={{ marginTop: 14 }}><LivePreview payload={payload()} /></div>
      )}
    </Modal>
  );
}

// ── Failed emails: review and retry (one, selected or all) ──

function FailedModal({ onClose, onDone }) {
  const [items, setItems] = useState(null);
  const [sel, setSel] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    listDrFailedEmails().then(r => {
      const list = r.data || [];
      setItems(list);
      setSel(new Set(list.filter(x => x.can_resend).map(x => x.id)));
    }).catch(() => setItems([]));
  }, []);

  const resendable = (items || []).filter(x => x.can_resend);
  const allOn = resendable.length > 0 && resendable.every(x => sel.has(x.id));
  const toggle = (id) => setSel(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const retry = async (all) => {
    const ids = all ? resendable.map(x => x.id) : [...sel];
    if (!ids.length) return;
    setBusy(true); setError('');
    try {
      const res = await resendDrEmails(all ? { all_failed: true } : { comm_ids: ids });
      onDone(res.data);
    } catch (err) { setError(errText(err, 'Could not resend')); }
    finally { setBusy(false); }
  };

  return (
    <Modal title="Failed emails" onClose={onClose} width={860}
      footer={<>
        <button data-perm="kol_database.send" className="btn btn-outline" onClick={() => retry(false)} disabled={busy || !sel.size}><RotateCw size={14} /> Resend selected ({sel.size})</button>
        <button data-perm="kol_database.send" className="btn btn-primary" onClick={() => retry(true)} disabled={busy || !resendable.length}>
          {busy ? <Loader size={14} className="spinning" /> : <RotateCw size={14} />} Resend all failed ({resendable.length})
        </button>
      </>}>
      <p style={{ fontSize: '0.85rem', color: 'var(--color-text-secondary)', marginTop: 0 }}>
        These emails did not go through. Resending uses the doctor's <strong>current</strong> email, so fix a wrong address first
        (open the doctor → edit). An email drops off this list once a resend succeeds.
      </p>
      {items === null ? <Loader size={18} className="spinning" /> : items.length === 0 ? (
        <div style={{ textAlign: 'center', padding: 24, color: 'var(--color-text-secondary)' }}><CheckCircle size={22} style={{ color: 'var(--color-success-text)' }} /><div>No failed emails.</div></div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="table" style={{ width: '100%' }}>
            <thead>
              <tr>
                <th style={{ width: 32 }}><input type="checkbox" checked={allOn} onChange={() => setSel(allOn ? new Set() : new Set(resendable.map(x => x.id)))} aria-label="Select all" /></th>
                <th>Doctor</th><th>Email</th><th>Why it failed</th><th>When</th>
              </tr>
            </thead>
            <tbody>
              {items.map(x => (
                <tr key={x.id}>
                  <td><input type="checkbox" disabled={!x.can_resend} checked={sel.has(x.id)} onChange={() => toggle(x.id)} aria-label={`Select ${x.name}`} /></td>
                  <td>
                    <div style={{ fontWeight: 600 }}>{x.name}</div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--color-text-light)' }}>{x.email || 'No email: add one to resend'}</div>
                  </td>
                  <td style={{ fontSize: '0.84rem', maxWidth: 220 }}>
                    <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={x.subject}>{x.subject}</div>
                    {x.email_type && <div style={{ fontSize: '0.74rem', color: 'var(--color-text-light)' }}>{typeLabel(x.email_type)}</div>}
                  </td>
                  <td style={{ fontSize: '0.8rem', color: 'var(--color-error-text)', maxWidth: 240, wordBreak: 'break-word' }}>{x.error || 'Unknown error'}</td>
                  <td style={{ fontSize: '0.8rem', color: 'var(--color-text-secondary)', whiteSpace: 'nowrap' }}>{fmtDate(x.occurred_at, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}
    </Modal>
  );
}

// ── Email log: everything sent from here, with its status ──

const LOG_STATUS = {
  sent: { label: 'Sent', color: 'var(--color-success-text)', bg: 'var(--color-success-bg)' },
  failed: { label: 'Failed', color: 'var(--color-error-text)', bg: 'var(--color-error-bg)' },
  failed_resent: { label: 'Failed → resent OK', color: 'var(--color-text-secondary)', bg: 'var(--color-surface-raised)' },
};

function EmailLogModal({ onClose, onOpenDoctor }) {
  const [rows, setRows] = useState(null);
  const [filter, setFilter] = useState('all');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [view, setView] = useState(null);      // {row, html}
  const [busyId, setBusyId] = useState(null);
  const PAGE = 25;

  const load = useCallback(() => { listDrEmailLog().then(r => setRows(r.data || [])).catch(() => setRows([])); }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setPage(1); }, [filter, q]);

  const all = rows || [];
  const inFilter = (r, k) => k === 'all' || r.status === k ||
    (!!r.tracking && ((k === 'opened' && r.tracking.opens > 0) || (k === 'clicked' && r.tracking.clicks > 0) || (k === 'voted' && r.tracking.votes > 0)));
  const count = (k) => all.filter(r => inFilter(r, k)).length;
  const term = q.trim().toLowerCase();
  const list = all.filter(r => inFilter(r, filter) &&
    (!term || [r.name, r.email, r.subject, r.email_type].some(v => (v || '').toLowerCase().includes(term))));
  const shown = list.slice((page - 1) * PAGE, page * PAGE);
  const pages = Math.max(1, Math.ceil(list.length / PAGE));

  const [exporting, setExporting] = useState(false);
  const exportLog = async (format) => {
    setExporting(true);
    try {
      const res = await exportDrEmailLog({ ids: list.map(r => r.id), format });
      saveBlob(res.data, `dr-email-log-${new Date().toISOString().slice(0, 10)}.${format}`);
    } catch (err) { window.alert(await blobError(err, 'Export failed')); }
    finally { setExporting(false); }
  };

  const openEmail = async (r) => {
    try { const res = await getDrCommunication(r.id); setView({ row: r, html: res.data.body, events: res.data.events || [] }); }
    catch { setView({ row: r, html: '' }); }
  };
  const resend = async (r) => {
    setBusyId(r.id);
    try { await resendDrEmails({ comm_ids: [r.id] }); }
    catch (err) { window.alert(errText(err, 'Resend failed')); }
    finally { setBusyId(null); load(); }
  };

  return (
    <Modal title="Email log" onClose={onClose} width={1040}>
      {view ? (
        <div>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setView(null)} style={{ marginBottom: 10 }}>← Back to the log</button>
          <div style={{ fontSize: '0.85rem', marginBottom: 8 }}>
            <div>To: <strong>{view.row.name}</strong> &lt;{view.row.email}&gt; · {fmtDate(view.row.occurred_at, true)}</div>
            <div style={{ fontWeight: 600, marginTop: 2 }}>{view.row.subject}</div>
            {view.row.attachments?.length > 0 && <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 4, color: 'var(--color-text-secondary)' }}>{view.row.attachments.map(a => <span key={a.id} style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}><Paperclip size={12} /> {a.name}</span>)}</div>}
            {view.row.error && view.row.status !== 'sent' && <div style={{ color: 'var(--color-error-text)', marginTop: 4 }}>Error: {view.row.error}</div>}
          </div>
          {view.row.tracking && (
            <div style={{ marginBottom: 10, padding: '10px 12px', borderRadius: 8, background: 'var(--color-surface-raised)', fontSize: '0.82rem', maxHeight: 160, overflowY: 'auto' }}>
              <strong>Activity</strong>
              {view.events?.length ? view.events.map(e => (
                <div key={e.id} style={{ marginTop: 4, overflowWrap: 'anywhere' }}>
                  <span style={{ color: 'var(--color-text-secondary)' }}>{fmtDate(e.at, true)}</span> · {EVENT_LABEL[e.kind]}{e.detail ? `: ${e.detail}` : ''}
                </div>
              )) : <div style={{ marginTop: 4, color: 'var(--color-text-secondary)' }}>Nothing yet.</div>}
            </div>
          )}
          {view.html
            ? <iframe title="Sent email" srcDoc={view.html} sandbox="" style={{ width: '100%', height: 420, border: '1px solid var(--color-border-light)', borderRadius: 8, background: '#fff' }} />
            : <div style={{ color: 'var(--color-text-light)' }}>The content of this email was not saved.</div>}
        </div>
      ) : (
        <>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
            {[['all', 'All'], ['sent', 'Sent'], ['failed', 'Failed'], ['opened', 'Opened'], ['clicked', 'Clicked'], ['voted', 'Poll answered']].map(([k, label]) => {
              const on = filter === k;
              return (
                <button key={k} type="button" onClick={() => setFilter(k)}
                  style={{ padding: '6px 12px', borderRadius: 999, cursor: 'pointer', fontSize: '0.85rem', fontWeight: on ? 600 : 500,
                    border: `1.5px solid ${on ? 'var(--color-primary)' : 'var(--color-border)'}`, background: on ? 'var(--color-primary-bg)' : 'var(--color-surface)', color: 'var(--color-text)' }}>
                  {label} <strong>{count(k)}</strong>
                </button>
              );
            })}
            <div style={{ display: 'flex', gap: 6, marginLeft: 'auto' }}>
              <button data-perm="kol_database.export" type="button" className="btn btn-sm btn-outline" disabled={exporting || !list.length} onClick={() => exportLog('xlsx')}
                title="Download the emails shown (current filter and search)">
                {exporting ? <Loader size={13} className="spinning" /> : <Download size={13} />} Export Excel ({list.length})
              </button>
              <button data-perm="kol_database.export" type="button" className="btn btn-sm btn-ghost" disabled={exporting || !list.length} onClick={() => exportLog('csv')}>CSV</button>
            </div>
            <div style={{ position: 'relative' }}>
              <input className="form-control" placeholder="Search doctor, email, subject" value={q} onChange={e => setQ(e.target.value)} style={{ width: 260, paddingLeft: 32 }} />
              <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--color-text-light)' }} />
            </div>
          </div>
          <p style={{ fontSize: '0.78rem', color: 'var(--color-text-light)', margin: '0 0 10px' }}>
            “Sent” means your mail server accepted the email for delivery. If an address does not exist, the bounce comes back to your sender mailbox.
            Opens are a guide, not proof: some mail apps block the tracking picture, and others load it (or check links) automatically. Poll answers are the most reliable, as the doctor has to press Submit.
          </p>
          {rows === null ? <Loader size={18} className="spinning" /> : list.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 32, color: 'var(--color-text-secondary)' }}>
              <History size={26} style={{ opacity: 0.5 }} /><div style={{ marginTop: 6 }}>{all.length ? 'No emails match.' : 'No emails sent from here yet.'}</div>
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="table" style={{ width: '100%', minWidth: 860 }}>
                <thead><tr><th>When</th><th>Doctor</th><th>Subject</th><th>Type</th><th>Status</th><th>Activity</th><th /></tr></thead>
                <tbody>
                  {shown.map(r => {
                    const st = LOG_STATUS[r.status] || LOG_STATUS.sent;
                    return (
                      <tr key={r.id}>
                        <td style={{ fontSize: '0.8rem', whiteSpace: 'nowrap', color: 'var(--color-text-secondary)' }}>{fmtDate(r.occurred_at, true)}</td>
                        <td>
                          <button type="button" onClick={() => onOpenDoctor(r.contact_id)} style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', fontWeight: 600, color: 'var(--color-text)', textAlign: 'left' }}>{r.name}</button>
                          <div style={{ fontSize: '0.76rem', color: 'var(--color-text-light)' }}>{r.email}</div>
                        </td>
                        <td style={{ fontSize: '0.84rem', maxWidth: 280 }}>
                          <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={r.subject}>{r.subject}</div>
                          {r.attachments?.length > 0 && <div style={{ fontSize: '0.74rem', color: 'var(--color-text-light)', display: 'inline-flex', gap: 3, alignItems: 'center' }}><Paperclip size={11} /> {r.attachments.length} file{r.attachments.length !== 1 ? 's' : ''}</div>}
                        </td>
                        <td style={{ fontSize: '0.82rem' }}>{typeLabel(r.email_type)}</td>
                        <td>
                          <span style={{ display: 'inline-block', padding: '3px 10px', borderRadius: 999, fontSize: '0.76rem', fontWeight: 600, color: st.color, background: st.bg, whiteSpace: 'nowrap' }}>{st.label}</span>
                          {r.status === 'failed' && r.error && <div title={r.error} style={{ fontSize: '0.72rem', color: 'var(--color-error-text)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', marginTop: 2 }}>{r.error}</div>}
                        </td>
                        <td>{r.status === 'sent' && <TrackBadges t={r.tracking} />}</td>
                        <td style={{ whiteSpace: 'nowrap', textAlign: 'right' }}>
                          <button type="button" className="btn btn-sm btn-ghost" onClick={() => openEmail(r)} title="View email"><Eye size={14} /></button>
                          {r.can_resend && (
                            <button data-perm="kol_database.send" type="button" className="btn btn-sm btn-outline" onClick={() => resend(r)} disabled={busyId === r.id}>
                              {busyId === r.id ? <Loader size={12} className="spinning" /> : <RotateCw size={12} />} Resend
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {pages > 1 && (
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 10, fontSize: '0.85rem', color: 'var(--color-text-secondary)' }}>
              <span>Page {page} of {pages} · {list.length} emails</span>
              <div style={{ display: 'flex', gap: 6 }}>
                <button className="btn btn-sm btn-outline" disabled={page <= 1} onClick={() => setPage(p => p - 1)}>Previous</button>
                <button className="btn btn-sm btn-outline" disabled={page >= pages} onClick={() => setPage(p => p + 1)}>Next</button>
              </div>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

async function blobError(err, fallback) {
  try { const t = await err.response?.data?.text?.(); return JSON.parse(t).detail || fallback; } catch { return fallback; }
}

// ── Export: the current list or the selected doctors, chosen columns ──

const EXPORT_COLS = [
  ['name', 'Full name'], ['title', 'Title'], ['first_name', 'First name'], ['middle_name', 'Middle name'], ['last_name', 'Last name'], ['speciality', 'Speciality'], ['region', 'Region'], ['institution', 'Hospital / institution'], ['email', 'Email'], ['phone', 'Contact No.'],
  ['status', 'Status'], ['status_note', 'Status remark'], ['unsubscribed', 'Unsubscribed'], ['emails_sent', 'Emails sent'],
  ['failed_emails', 'Failed emails'], ['comm_count', 'Log entries'], ['last_activity', 'Last activity'],
  ['source', 'Source'], ['created_at', 'Added on'], ['communication_log', 'Communication log (full timeline)'],
];
const DEFAULT_EXPORT = ['name', 'speciality', 'region', 'email', 'phone', 'status', 'status_note', 'emails_sent', 'last_activity'];
const EXPORT_PREF = 'tq_dr_export_columns';

function ExportModal({ listRows, selectedRows, filterLabel, onClose }) {
  const [scope, setScope] = useState(selectedRows.length ? 'selected' : 'list');
  const [cols, setCols] = useState(() => {
    try { const v = JSON.parse(localStorage.getItem(EXPORT_PREF) || 'null'); if (Array.isArray(v) && v.length) return v; } catch { /* default */ }
    return DEFAULT_EXPORT;
  });
  const [format, setFormat] = useState('xlsx');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const rows = scope === 'selected' ? selectedRows : listRows;
  const toggle = (k) => setCols(c => (c.includes(k) ? c.filter(x => x !== k) : [...c, k]));

  const download = async () => {
    setBusy(true); setError('');
    try {
      const ordered = EXPORT_COLS.map(([k]) => k).filter(k => cols.includes(k));
      localStorage.setItem(EXPORT_PREF, JSON.stringify(ordered));
      const res = await exportDrContacts({ contact_ids: rows.map(r => r.id), columns: ordered, format });
      saveBlob(res.data, `dr-communications-${new Date().toISOString().slice(0, 10)}.${format}`);
      onClose();
    } catch (err) {
      setError(await blobError(err, 'Export failed'));
    } finally { setBusy(false); }
  };

  return (
    <Modal title="Export doctors" onClose={onClose} width={640}
      footer={<>
        <button className="btn btn-outline" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={download} disabled={busy || !cols.length || !rows.length}>
          {busy ? <Loader size={14} className="spinning" /> : <Download size={14} />} Download {rows.length} doctor{rows.length !== 1 ? 's' : ''}
        </button>
      </>}>
      <label className="form-label">Which doctors</label>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 14, fontSize: '0.9rem' }}>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}>
          <input type="radio" checked={scope === 'list'} onChange={() => setScope('list')} />
          Current list: <strong>{listRows.length}</strong> <span style={{ color: 'var(--color-text-light)' }}>({filterLabel})</span>
        </label>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: selectedRows.length ? 'pointer' : 'not-allowed', opacity: selectedRows.length ? 1 : 0.5 }}>
          <input type="radio" checked={scope === 'selected'} disabled={!selectedRows.length} onChange={() => setScope('selected')} />
          Selected doctors only: <strong>{selectedRows.length}</strong>
        </label>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
        <label className="form-label" style={{ margin: 0 }}>Columns ({cols.length})</label>
        <span style={{ display: 'flex', gap: 4 }}>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setCols(EXPORT_COLS.map(([k]) => k))}>Select all</button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setCols([])}>Clear</button>
        </span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: '6px 12px', marginBottom: 14 }}>
        {EXPORT_COLS.map(([k, label]) => (
          <label key={k} style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: '0.88rem', cursor: 'pointer', gridColumn: k === 'communication_log' ? '1 / -1' : undefined }}>
            <input type="checkbox" checked={cols.includes(k)} onChange={() => toggle(k)} /> {label}
          </label>
        ))}
      </div>

      <label className="form-label">Format</label>
      <div style={{ display: 'flex', gap: 16, fontSize: '0.9rem' }}>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center', cursor: 'pointer' }}><input type="radio" checked={format === 'xlsx'} onChange={() => setFormat('xlsx')} /> Excel (.xlsx)</label>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center', cursor: 'pointer' }}><input type="radio" checked={format === 'csv'} onChange={() => setFormat('csv')} /> CSV</label>
      </div>
      {error && <div className="alert alert-error" style={{ marginTop: 12 }}>{error}</div>}
    </Modal>
  );
}

// ── The doctor's own login ───────────────────────────────

function LoginSection({ contact, onChanged }) {
  const allowed = usePermissions().can('kol_database.accounts');
  const [account, setAccount] = useState(undefined);    // undefined = loading, null = none
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    if (allowed) getDrAccount(contact.id).then(r => { setAccount(r.data.account); setError(''); })
      .catch(err => setError(errText(err, 'Could not load the login')));
  }, [allowed, contact.id]);
  useEffect(() => { load(); }, [load]);

  if (!allowed) return null;
  const toggle = async () => {
    if (account.is_active && !window.confirm(`Switch off ${contact.name}'s login? They are signed out at once.`)) return;
    setBusy(true); setError('');
    try { await updateDrAccount(contact.id, { is_active: !account.is_active }); load(); onChanged(); }
    catch (err) { setError(errText(err, 'Could not change the login')); }
    finally { setBusy(false); }
  };

  return (
    <div style={{ marginTop: 12, padding: '10px 12px', borderRadius: 8, background: 'var(--color-surface-raised)', fontSize: '0.84rem' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <KeyRound size={14} />
        {account ? (
          <>
            <div style={{ flex: '1 1 180px', minWidth: 0, overflowWrap: 'anywhere' }}>
              <strong>{account.email}</strong>
              <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.78rem' }}>
                {account.is_active ? (account.last_login_at ? `Last sign-in ${fmtDate(account.last_login_at, true)}` : 'Not signed in yet') : 'Login switched off'}
              </div>
            </div>
            <button type="button" className="btn btn-sm btn-outline" onClick={() => setEditing(true)}>Change credentials</button>
            <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={toggle}>{account.is_active ? 'Deactivate' : 'Activate'}</button>
          </>
        ) : account === null ? (
          <>
            <span style={{ flex: 1, color: 'var(--color-text-secondary)' }}>No login for this doctor</span>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => setEditing(true)}>Create login</button>
          </>
        ) : !error && <Loader size={14} className="spinning" />}
      </div>
      {error && <div style={{ color: 'var(--color-error-text)', marginTop: 6 }}>{error}</div>}
      {editing && <DoctorLoginModal contact={contact} account={account} onClose={() => { setEditing(false); load(); }} onChanged={onChanged} />}
    </div>
  );
}

// ── Doctor panel: details + full timeline ────────────────

function DoctorPanel({ contact, onClose, onChanged, onEmail, onEdit, onDelete }) {
  const [tab, setTab] = useState('log');
  const [projects, setProjects] = useState(null);      // how many
  const [resending, setResending] = useState(null);
  const [items, setItems] = useState(null);
  const [log, setLog] = useState({ channel: 'call', direction: 'out', body: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);

  const load = useCallback(() => {
    listDrCommunications(contact.id).then(r => setItems(r.data || [])).catch(() => setItems([]));
  }, [contact.id]);
  useEffect(() => { setItems(null); load(); }, [load]);
  useEffect(() => { listDrProjects(contact.id).then(r => setProjects(r.data.length)).catch(() => {}); }, [contact.id]);

  const addLog = async (e) => {
    e.preventDefault();
    if (!log.body.trim()) return;
    setBusy(true); setError('');
    try {
      await logDrCommunication(contact.id, log);
      setLog(l => ({ ...l, body: '' }));
      load(); onChanged();
    } catch (err) { setError(errText(err, 'Could not save')); }
    finally { setBusy(false); }
  };

  const setStatus = async (status) => {
    await updateDrContact(contact.id, { name: contact.name, status });
    load(); onChanged();
  };
  const toggleUnsub = async () => {
    await updateDrContact(contact.id, { name: contact.name, unsubscribed: !contact.unsubscribed });
    onChanged();
  };
  const resendEntry = async (m) => {
    setResending(m.id);
    try { await resendDrEmails({ comm_ids: [m.id] }); }
    catch (err) { window.alert(errText(err, 'Resend failed')); }
    finally { setResending(null); load(); onChanged(); }
  };
  const removeEntry = async (m) => {
    if (!window.confirm('Delete this entry from the log?')) return;
    try { await deleteDrCommunication(m.id); load(); onChanged(); }
    catch (err) { window.alert(errText(err, 'Could not delete')); }
  };

  return (
    <div className="modal-overlay" onClick={onClose} style={{ justifyContent: 'flex-end', padding: 0 }}>
      <div onClick={e => e.stopPropagation()} style={{ width: 'min(560px, 100vw)', height: '100vh', background: 'var(--color-surface)',
        borderLeft: '1px solid var(--color-border)', display: 'flex', flexDirection: 'column', boxShadow: 'var(--shadow-xl)' }}>
        {/* Header */}
        <div style={{ padding: '18px 20px', borderBottom: '1px solid var(--color-border-light)' }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <h3 style={{ margin: 0, fontSize: '1.15rem' }}>{contact.name}</h3>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 6, fontSize: '0.84rem', color: 'var(--color-text-secondary)' }}>
                {contact.speciality && <span>{contact.speciality}</span>}
                {contact.region && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}><MapPin size={13} /> {contact.region}</span>}
                {contact.institution && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}><Building2 size={13} /> {contact.institution}</span>}
              </div>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 4, fontSize: '0.84rem' }}>
                {contact.email ? <a href={`mailto:${contact.email}`}>{contact.email}</a> : <span style={{ color: 'var(--color-text-light)' }}>No email</span>}
                {contact.phone && <a href={`tel:${contact.phone}`}>{contact.phone}</a>}
              </div>
            </div>
            <button data-perm="kol_database.edit" className="btn btn-sm btn-ghost" onClick={onEdit} title="Edit details"><Edit3 size={15} /></button>
            <button data-perm="kol_database.delete" className="btn btn-sm btn-ghost" onClick={onDelete} title="Delete doctor"><Trash2 size={15} /></button>
            <button className="btn btn-sm btn-ghost" onClick={onClose} aria-label="Close"><X size={18} /></button>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 12, flexWrap: 'wrap' }}>
            <select className="form-control" value={contact.status} onChange={e => setStatus(e.target.value)} style={{ width: 'auto', height: 34, padding: '4px 10px' }}>
              {STATUS_KEYS.map(k => <option key={k} value={k}>{STATUS[k].label}</option>)}
            </select>
            <button data-perm="kol_database.send" className="btn btn-sm btn-primary" onClick={onEmail} disabled={!contact.email}><Mail size={14} /> Send email</button>
            <button data-perm="kol_database.edit" className="btn btn-sm btn-ghost" onClick={toggleUnsub} title="Unsubscribed doctors are skipped in bulk sends">
              <BellOff size={14} /> {contact.unsubscribed ? 'Unsubscribed · undo' : 'Mark unsubscribed'}
            </button>
            {contact.kol_id && <Link data-perm="find_kols.view" className="btn btn-sm btn-ghost" to={`/kols/${contact.kol_id}`}>Research profile</Link>}
          </div>
          <LoginSection contact={contact} onChanged={() => { load(); onChanged(); }} />
          {contact.status_note && <div style={{ marginTop: 8, fontSize: '0.8rem', color: 'var(--color-text-secondary)' }}>Remark: {contact.status_note}</div>}
        </div>

        <div style={{ display: 'flex', gap: 6, padding: '12px 20px', borderBottom: '1px solid var(--color-border-light)' }}>
          {[['log', 'Communication log', items?.length], ['projects', 'Projects', projects]].map(([k, label, n]) => (
            <button key={k} type="button" className={`chip-btn${tab === k ? ' is-on' : ''}`} aria-pressed={tab === k} onClick={() => setTab(k)}>
              {label} {n != null && <span className="chip-count">{n}</span>}
            </button>
          ))}
        </div>

        {tab === 'projects' && <div style={{ flex: 1, overflowY: 'auto', padding: '14px 20px' }}><DoctorProjects contact={contact} onCount={setProjects} /></div>}

        {tab === 'log' && <>
        {/* Log an interaction */}
        <form onSubmit={addLog} style={{ padding: '14px 20px', borderBottom: '1px solid var(--color-border-light)', background: 'var(--color-surface-raised)' }}>
          <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
            <select className="form-control" value={log.channel} onChange={e => setLog(l => ({ ...l, channel: e.target.value }))} style={{ height: 34, padding: '4px 10px' }}>
              <option value="call">Call</option>
              <option value="whatsapp">WhatsApp</option>
              <option value="email">Email (sent outside)</option>
              <option value="note">Note</option>
            </select>
            <select className="form-control" value={log.direction} onChange={e => setLog(l => ({ ...l, direction: e.target.value }))} style={{ height: 34, padding: '4px 10px' }}>
              <option value="out">We contacted them</option>
              <option value="in">They replied / called</option>
            </select>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <input className="form-control" value={log.body} onChange={e => setLog(l => ({ ...l, body: e.target.value }))} placeholder="What happened? e.g. Called, asked to share details on WhatsApp" />
            <button className="btn btn-sm btn-primary" type="submit" disabled={busy || !log.body.trim()}><Plus size={14} /> Log</button>
          </div>
          {error && <div style={{ color: 'var(--color-error-text)', fontSize: '0.8rem', marginTop: 6 }}>{error}</div>}
        </form>

        {/* Timeline */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '14px 20px' }}>
          {items === null ? <Loader size={18} className="spinning" /> : items.length === 0 ? (
            <div style={{ color: 'var(--color-text-light)', fontSize: '0.88rem' }}>Nothing logged yet.</div>
          ) : items.map(m => {
            const ch = CHANNEL[m.channel] || CHANNEL.note;
            const Icon = ch.icon;
            const isMail = (m.channel === 'email' || m.channel === 'newsletter') && m.subject;
            return (
              <div key={m.id} style={{ display: 'flex', gap: 10, paddingBottom: 14 }}>
                <div style={{ width: 30, height: 30, borderRadius: '50%', flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center',
                  background: m.success ? 'var(--color-primary-bg)' : 'var(--color-error-bg)', color: m.success ? 'var(--color-primary)' : 'var(--color-error-text)' }}>
                  <Icon size={14} />
                </div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.78rem', color: 'var(--color-text-light)' }}>
                    <strong style={{ color: 'var(--color-text)' }}>{m.channel === 'email' && m.email_type ? typeLabel(m.email_type) : ch.label}</strong>
                    {m.direction === 'in' ? <><ArrowDownLeft size={12} /> received</> : <><ArrowUpRight size={12} /> sent</>}
                    <span>· {fmtDate(m.occurred_at, true)}</span>
                    {!m.email_log_id && <button data-perm="kol_database.delete" type="button" onClick={() => removeEntry(m)} title="Delete entry"
                      style={{ marginLeft: 'auto', background: 'none', border: 'none', cursor: 'pointer', color: 'var(--color-text-light)', padding: 0 }}><Trash2 size={12} /></button>}
                  </div>
                  {isMail ? (
                    <>
                      <div style={{ fontWeight: 600, fontSize: '0.9rem', marginTop: 2 }}>{m.subject}</div>
                      {m.attachments?.length > 0 && (
                        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', fontSize: '0.78rem', color: 'var(--color-text-secondary)', marginTop: 2 }}>
                          {m.attachments.map(a => <span key={a.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}><Paperclip size={11} /> {a.name}</span>)}
                        </div>
                      )}
                      {!m.success && (
                        <div style={{ color: 'var(--color-error-text)', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                          <AlertCircle size={12} /> Not delivered: {m.error}
                          {m.can_resend && (
                            <button data-perm="kol_database.send" type="button" className="btn btn-sm btn-outline" style={{ padding: '2px 8px', fontSize: '0.76rem' }}
                              disabled={resending === m.id || !contact.email} onClick={() => resendEntry(m)}>
                              {resending === m.id ? <Loader size={12} className="spinning" /> : <RotateCw size={12} />} Resend
                            </button>
                          )}
                        </div>
                      )}
                      {m.success && m.direction !== 'in' && (
                        <div style={{ marginTop: 4 }}>
                          <TrackBadges t={m.tracking} />
                          {(m.tracking?.first_open || m.tracking?.answer) && (
                            <div style={{ fontSize: '0.78rem', color: 'var(--color-text-secondary)', marginTop: 3 }}>
                              {m.tracking.first_open && <div>First opened {fmtDate(m.tracking.first_open, true)}</div>}
                              {m.tracking.answer && <div>Poll answer: {m.tracking.answer}</div>}
                            </div>
                          )}
                        </div>
                      )}
                      {m.body && (
                        <button type="button" className="btn btn-sm btn-ghost" style={{ padding: '2px 6px', fontSize: '0.78rem' }}
                          onClick={() => setOpen(open === m.id ? null : m.id)}>{open === m.id ? 'Hide email' : 'View email'}</button>
                      )}
                      {open === m.id && <iframe title="Sent email" srcDoc={m.body} sandbox="" style={{ width: '100%', height: 260, border: '1px solid var(--color-border-light)', borderRadius: 8, background: '#fff', marginTop: 4 }} />}
                    </>
                  ) : (
                    <div style={{ fontSize: '0.88rem', marginTop: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{m.body}</div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        </>}
      </div>
    </div>
  );
}

// ── Main tab ─────────────────────────────────────────────

export default function DrCommunicationsTab() {
  const [contacts, setContacts] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [types, setTypes] = useState(['Email', 'Newsletter']);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [region, setRegion] = useState('');
  const [login, setLogin] = useState('');     // '' | yes | no
  const [selected, setSelected] = useState(() => new Set());
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [modal, setModal] = useState(null);   // import | add | templates | {compose: [...]} | {edit: c}
  const [openId, setOpenId] = useState(null);
  const [notice, setNotice] = useState('');

  // Alphabetical by name, ignoring a leading "Dr" / "Dr." so both spellings sort together.
  const sortKey = (n) => (n || '').replace(/^\s*dr\.?\s*/i, '').trim().toLowerCase();
  const loadContacts = useCallback(() => listDrContacts()
    .then(r => setContacts((r.data || []).slice().sort((a, b) => sortKey(a.name).localeCompare(sortKey(b.name)))))
    .catch(() => {}), []); // eslint-disable-line react-hooks/exhaustive-deps
  const loadTemplates = useCallback(() => Promise.all([
    listDrTemplates().then(r => setTemplates(r.data || [])).catch(() => {}),
    listDrEmailTypes().then(r => setTypes(r.data || ['Email', 'Newsletter'])).catch(() => {}),
  ]), []);
  useEffect(() => {
    Promise.all([loadContacts(), loadTemplates()]).finally(() => setLoading(false));
  }, [loadContacts, loadTemplates]);
  useEffect(() => { setPage(1); }, [search, status, region, login]);

  const failedTotal = contacts.reduce((n, c) => n + (c.failed_emails || 0), 0);

  const counts = useMemo(() => {
    const c = { all: contacts.length };
    contacts.forEach(x => { c[x.status] = (c[x.status] || 0) + 1; });
    return c;
  }, [contacts]);
  const regions = useMemo(() => [...new Set(contacts.map(c => (c.region || '').trim()).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b)), [contacts]);

  const q = search.trim().toLowerCase();
  const rows = contacts.filter(c =>
    (!status || c.status === status) &&
    (!login || (login === 'yes') === !!c.login) &&
    (!region || (c.region || '').trim().toLowerCase() === region.toLowerCase()) &&
    (!q || [c.name, c.email, c.phone, c.region, c.institution, c.status_note].some(v => (v || '').toLowerCase().includes(q))));
  const shown = rows.slice((page - 1) * pageSize, page * pageSize);
  const allShownSelected = rows.length > 0 && rows.every(r => selected.has(r.id));
  const openContact = contacts.find(c => c.id === openId);

  const toggle = (id) => setSelected(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const toggleAll = () => setSelected(s => {
    const n = new Set(s);
    if (allShownSelected) rows.forEach(r => n.delete(r.id)); else rows.forEach(r => n.add(r.id));
    return n;
  });

  const bulkTargets = selected.size ? contacts.filter(c => selected.has(c.id)) : rows;
  const flash = (msg) => { setNotice(msg); setTimeout(() => setNotice(''), 6000); };

  const onSent = (r) => {
    setModal(null);
    if (r.sent) flash('Email sent. It is logged on the doctor\'s timeline.');
    else flash(`Sending to ${r.queued} doctor${r.queued !== 1 ? 's' : ''} in the background. Each email shows on that doctor's timeline once sent.`
      + (r.skipped_no_email ? ` ${r.skipped_no_email} without email skipped.` : '')
      + (r.skipped_unsubscribed ? ` ${r.skipped_unsubscribed} unsubscribed skipped.` : ''));
    setSelected(new Set());
    loadContacts();
    setTimeout(loadContacts, 8000);
  };

  const removeContact = async (c) => {
    if (!window.confirm(`Delete ${c.name} and their whole communication log?`)) return;
    try { await deleteDrContact(c.id); }
    catch (err) { window.alert(errText(err, 'Could not delete')); return; }
    setOpenId(null);
    loadContacts();
  };

  if (loading) return <div style={{ padding: 48, textAlign: 'center' }}><Loader size={22} className="spinning" /></div>;

  return (
    <div>
      {/* Toolbar */}
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 14 }}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <div style={{ position: 'relative' }}>
            <input className="form-control" placeholder="Search name, email, phone, remark" value={search} onChange={e => setSearch(e.target.value)} style={{ width: 380, maxWidth: '100%', paddingLeft: 34 }} />
            <Search size={15} style={{ position: 'absolute', left: 11, top: '50%', transform: 'translateY(-50%)', color: 'var(--color-text-light)' }} />
          </div>
          <select className="form-control" value={region} onChange={e => setRegion(e.target.value)} style={{ width: 180 }}>
            <option value="">All regions</option>
            {regions.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <select className="form-control" aria-label="Login" value={login} onChange={e => setLogin(e.target.value)} style={{ width: 150 }}>
            <option value="">Login: all</option>
            <option value="yes">Has login</option>
            <option value="no">No login</option>
          </select>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="btn btn-sm btn-outline" onClick={() => setModal('log')}><History size={15} /> Email log</button>
          <button className="btn btn-sm btn-outline" onClick={() => setModal('templates')}><FileText size={15} /> Email templates ({templates.length})</button>
          <button data-perm="kol_database.create" className="btn btn-sm btn-outline" onClick={() => setModal('import')}><Upload size={15} /> Import</button>
          <button data-perm="kol_database.export" className="btn btn-sm btn-outline" onClick={() => setModal('export')} disabled={!contacts.length}><Download size={15} /> Export</button>
          <button data-perm="kol_database.create" className="btn btn-sm btn-primary" onClick={() => setModal('add')}><Plus size={15} /> Add doctor</button>
          <button data-perm="kol_database.send" className="btn btn-sm btn-outline" disabled={!bulkTargets.length} onClick={() => setModal({ compose: bulkTargets })}
            title={selected.size ? 'Send to the selected doctors' : 'Send to every doctor in the current list'}>
            <Send size={15} /> {selected.size ? `Email selected (${selected.size})` : `Email all shown (${rows.length})`}
          </button>
        </div>
      </div>

      {/* Status chips */}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 14 }}>
        {[['', 'All', counts.all], ...STATUS_KEYS.filter(k => counts[k]).map(k => [k, STATUS[k].label, counts[k]])].map(([k, label, n]) => {
          const on = status === k;
          return (
            <button key={k || 'all'} type="button" onClick={() => setStatus(k)}
              className={`chip-btn${on ? ' is-on' : ''}`} aria-pressed={on}>
              {label} <span className="chip-count">{n || 0}</span>
            </button>
          );
        })}
      </div>

      {failedTotal > 0 && (
        <div className="alert alert-error" style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <AlertCircle size={16} /> <span><strong>{failedTotal}</strong> email{failedTotal !== 1 ? 's' : ''} failed to send.</span>
          <button data-perm="kol_database.send" className="btn btn-sm btn-outline" style={{ marginLeft: 'auto' }} onClick={() => setModal('failed')}><RotateCw size={14} /> Review & retry</button>
        </div>
      )}
      {notice && <div className="alert alert-success" style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle size={16} /> {notice}</div>}

      {/* Table */}
      {contacts.length === 0 ? (
        <div className="card" style={{ padding: '44px 24px', textAlign: 'center' }}>
          <span className="empty-icon"><Mail /></span>
          <div style={{ fontSize: 20, fontWeight: 500, letterSpacing: '-0.02em', margin: '0 0 6px' }}>No doctors yet</div>
          <div style={{ color: 'var(--color-text-secondary)', marginBottom: 18 }}>Import your calling sheet to bring in the doctors and their call history.</div>
          <button data-perm="kol_database.create" className="btn btn-primary" onClick={() => setModal('import')}><Upload size={15} /> Import sheet</button>
        </div>
      ) : (
        <div className="card" style={{ padding: 0, overflowX: 'auto' }}>
          <table className="table" style={{ width: '100%', minWidth: 900 }}>
            <thead>
              <tr>
                <th style={{ width: 36 }}><input type="checkbox" checked={allShownSelected} onChange={toggleAll} aria-label="Select all in this list" /></th>
                <th>Doctor</th>
                <th>Region</th>
                <th>Contact</th>
                <th>Status</th>
                <th>Emails</th>
                <th>Last activity</th>
              </tr>
            </thead>
            <tbody>
              {shown.length === 0 ? (
                <tr><td colSpan={7} style={{ textAlign: 'center', padding: 32, color: 'var(--color-text-secondary)' }}>No doctors match.</td></tr>
              ) : shown.map(c => (
                <tr key={c.id} onClick={() => setOpenId(c.id)} style={{ cursor: 'pointer' }}>
                  <td onClick={e => e.stopPropagation()}><input type="checkbox" checked={selected.has(c.id)} onChange={() => toggle(c.id)} aria-label={`Select ${c.name}`} /></td>
                  <td>
                    <div style={{ fontWeight: 600 }}>{c.name}
                      {c.login && <span title={c.login === 'active' ? 'Has a login' : 'Login switched off'} style={{ marginLeft: 6, verticalAlign: -1,
                        color: c.login === 'active' ? 'var(--color-success)' : 'var(--color-text-light)' }}><KeyRound size={13} aria-label={c.login === 'active' ? 'Has a login' : 'Login switched off'} /></span>}
                    </div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--color-text-light)' }}>{c.speciality}</div>
                  </td>
                  <td style={{ fontSize: '0.88rem' }}>{c.region}</td>
                  <td style={{ fontSize: '0.84rem' }}>
                    <div style={{ color: c.email ? 'var(--color-text)' : 'var(--color-text-light)' }}>{c.email || 'No email'}{c.unsubscribed && <span title="Unsubscribed" style={{ marginLeft: 6, color: 'var(--color-text-light)' }}><BellOff size={12} /></span>}</div>
                    <div style={{ color: 'var(--color-text-secondary)' }}>{c.phone}</div>
                  </td>
                  <td>
                    <StatusPill status={c.status} />
                    {c.status_note && STATUS[c.status]?.label.toLowerCase() !== c.status_note.toLowerCase() && (
                      <div title={c.status_note} style={{ fontSize: '0.74rem', color: 'var(--color-text-light)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', marginTop: 3 }}>{c.status_note}</div>
                    )}
                  </td>
                  <td style={{ fontSize: '0.88rem' }}>
                    {c.emails_sent || 0}
                    {c.failed_emails > 0 && <div style={{ fontSize: '0.74rem', color: 'var(--color-error-text)', fontWeight: 600 }}>{c.failed_emails} failed</div>}
                  </td>
                  <td style={{ fontSize: '0.82rem', color: 'var(--color-text-secondary)' }}>
                    {c.last_activity ? fmtDate(c.last_activity) : '—'}
                    <div style={{ fontSize: '0.74rem', color: 'var(--color-text-light)' }}>{c.comm_count || 0} entries</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pagination currentPage={page} totalItems={rows.length} pageSize={pageSize} onPageChange={setPage} onPageSizeChange={(n) => { setPageSize(n); setPage(1); }} />

      {modal === 'import' && <ImportModal onClose={() => setModal(null)} onDone={loadContacts} />}
      {modal === 'add' && <DoctorForm onClose={() => setModal(null)} onSaved={() => { setModal(null); loadContacts(); }} />}
      {modal?.edit && <DoctorForm initial={modal.edit} onClose={() => setModal(null)} onSaved={() => { setModal(null); loadContacts(); }} />}
      {modal === 'failed' && <FailedModal onClose={() => setModal(null)} onDone={(r) => {
        setModal(null);
        flash(r.sent ? 'Resent.' : `Resending ${r.queued} email${r.queued !== 1 ? 's' : ''} in the background. Each doctor's timeline shows the result.`);
        loadContacts(); setTimeout(loadContacts, 8000);
      }} />}
      {modal === 'log' && <EmailLogModal onClose={() => { setModal(null); loadContacts(); }} onOpenDoctor={(id) => { setModal(null); setOpenId(id); }} />}
      {modal === 'export' && (
        <ExportModal listRows={rows} selectedRows={contacts.filter(c => selected.has(c.id))} onClose={() => setModal(null)}
          filterLabel={[status ? STATUS[status]?.label : 'All statuses', region || 'all regions', login ? (login === 'yes' ? 'has login' : 'no login') : null, search.trim() ? `search “${search.trim()}”` : null].filter(Boolean).join(', ')} />
      )}
      {modal === 'templates' && <TemplatesModal templates={templates} types={types} onClose={() => setModal(null)} onChange={loadTemplates} />}
      {modal?.compose && <ComposeModal recipients={modal.compose} templates={templates} types={types} onClose={() => setModal(null)} onSent={(r) => { onSent(r); loadTemplates(); }} />}
      {openContact && !modal && (
        <DoctorPanel key={openContact.id} contact={openContact} onClose={() => setOpenId(null)} onChanged={loadContacts}
          onEmail={() => setModal({ compose: [openContact] })} onEdit={() => setModal({ edit: openContact })}
          onDelete={() => removeContact(openContact)} />
      )}
    </div>
  );
}
