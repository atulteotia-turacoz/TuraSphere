import React, { useState } from 'react';
import { ChevronLeft, ChevronRight, ExternalLink, MapPin, Stethoscope } from 'lucide-react';

/**
 * Conferences as a month calendar and a list. Used by the team (KOL → Conference
 * Calendar) and by doctors in their portal; `actions(conference)` adds the team's buttons.
 * Dates are plain days ("2027-02-04"), compared as text so no time zone can shift them.
 */
const pad = (n) => String(n).padStart(2, '0');
const key = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const asDate = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const day = (s, opts) => asDate(s).toLocaleDateString('en-IN', opts || { day: 'numeric', month: 'short', year: 'numeric' });
export const today = () => key(new Date());
export const conferenceDates = (c) => (c.start_date === c.end_date ? day(c.start_date) : `${day(c.start_date)} – ${day(c.end_date)}`);
export const formatDay = (s) => day(s);

function Month({ conferences, onPick }) {
  const [at, setAt] = useState(() => { const n = new Date(); return new Date(n.getFullYear(), n.getMonth(), 1); });
  const move = (n) => setAt((d) => new Date(d.getFullYear(), d.getMonth() + n, 1));
  const lead = (at.getDay() + 6) % 7;                                   // weeks start on Monday
  const count = new Date(at.getFullYear(), at.getMonth() + 1, 0).getDate();
  const cells = Array.from({ length: Math.ceil((lead + count) / 7) * 7 },
    (_, i) => new Date(at.getFullYear(), at.getMonth(), i - lead + 1));
  const now = today();

  return (
    <div className="card conf-month">
      <div className="conf-month-head">
        <strong aria-live="polite">{at.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</strong>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => { const n = new Date(); setAt(new Date(n.getFullYear(), n.getMonth(), 1)); }}>Today</button>
        <button type="button" className="btn btn-sm btn-ghost" aria-label="Previous month" onClick={() => move(-1)}><ChevronLeft size={16} /></button>
        <button type="button" className="btn btn-sm btn-ghost" aria-label="Next month" onClick={() => move(1)}><ChevronRight size={16} /></button>
      </div>
      <div className="conf-grid">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <div key={d} className="conf-weekday">{d}</div>)}
        {cells.map((d) => {
          const k = key(d);
          const here = conferences.filter((c) => c.start_date <= k && k <= c.end_date);
          return (
            <div key={k} className={`conf-day${d.getMonth() !== at.getMonth() ? ' is-out' : ''}${k === now ? ' is-today' : ''}`}>
              <span className="conf-date">{d.getDate()}</span>
              {here.slice(0, 3).map((c) => (
                <button key={c.id} type="button" className="conf-pill" title={`${c.name} · ${conferenceDates(c)}`} onClick={() => onPick(c.id)}>{c.name}</button>
              ))}
              {here.length > 3 && <span className="conf-more">+{here.length - 3} more</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ConferenceCard({ c, actions }) {
  return (
    <div className="card conf-card" id={`conference-${c.id}`} tabIndex={-1}>
      <div className="conf-when">
        <span>{day(c.start_date, { month: 'short' })}</span>
        <strong>{asDate(c.start_date).getDate()}</strong>
        <span>{c.start_date.slice(0, 4)}</span>
      </div>
      <div style={{ flex: '1 1 220px', minWidth: 0 }}>
        <div style={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{c.name}</div>
        <div className="conf-meta">
          <span>{conferenceDates(c)}</span>
          {(c.venue || c.region) && <span><MapPin size={13} /> {[c.venue, c.region].filter(Boolean).join(', ')}</span>}
          {c.speciality && <span><Stethoscope size={13} /> {c.speciality}</span>}
        </div>
        {(c.abstract_deadline || c.registration_deadline) && (
          <div className="conf-meta">
            {c.abstract_deadline && <span>Abstracts by <strong>{day(c.abstract_deadline)}</strong></span>}
            {c.registration_deadline && <span>Register by <strong>{day(c.registration_deadline)}</strong></span>}
          </div>
        )}
        {c.description && <p style={{ margin: '8px 0 0', fontSize: '0.88rem', whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}>{c.description}</p>}
        {c.website && <a href={c.website} target="_blank" rel="noopener noreferrer" className="conf-link"><ExternalLink size={13} /> Website</a>}
      </div>
      {actions && <div className="conf-actions">{actions(c)}</div>}
    </div>
  );
}

export default function ConferenceCalendar({ conferences, actions, empty }) {
  const [past, setPast] = useState(false);
  const now = today();
  const upcoming = conferences.filter((c) => c.end_date >= now);
  const over = conferences.filter((c) => c.end_date < now).reverse();
  const list = past ? over : upcoming;
  const pick = (id) => {
    setPast(over.some((c) => c.id === id));
    setTimeout(() => {
      const el = document.getElementById(`conference-${id}`);
      if (el) { el.scrollIntoView({ block: 'center' }); el.focus({ preventScroll: true }); }
    });
  };
  return (
    <div className="conf-layout">
      <Month conferences={conferences} onPick={pick} />
      <div>
        <div className="conf-filter">
          {[[false, 'Upcoming', upcoming.length], [true, 'Past', over.length]].map(([v, label, n]) => (
            <button key={label} type="button" className={`chip-btn${past === v ? ' is-on' : ''}`} aria-pressed={past === v} onClick={() => setPast(v)}>
              {label} <span className="chip-count">{n}</span>
            </button>
          ))}
        </div>
        {list.length === 0
          ? <div className="card" style={{ padding: 28, textAlign: 'center', color: 'var(--color-text-secondary)' }}>{past ? 'No past conferences.' : (empty || 'No upcoming conferences.')}</div>
          : list.map((c) => <ConferenceCard key={c.id} c={c} actions={actions} />)}
      </div>
    </div>
  );
}
