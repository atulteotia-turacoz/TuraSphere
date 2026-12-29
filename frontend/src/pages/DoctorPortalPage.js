import React, { useCallback, useEffect, useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, ChevronRight, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Paperclip, User, Video, X } from 'lucide-react';
import {
  changeDoctorPassword, doctorFileUrl, getDoctor, getDoctorBoards, getDoctorConferences, getDoctorMessage,
  getDoctorMessages, getDoctorProjects, getDoctorToken, setDoctorToken, updateDoctor,
} from '../services/doctorApi';
import ConferenceCalendar, { conferenceDates, today } from '../components/ConferenceCalendar';
import {
  IconBoard, IconBook, IconCalendar, IconChat, IconClip, IconDashboard, IconDoc, IconMail, IconUsers,
} from '../components/common/NavIcons';
import { errorMessage } from '../utils/apiError';
import LogoMark from '../components/common/LogoMark';
import ThemeToggle from '../components/common/ThemeToggle';
import Wordmark from '../components/common/Wordmark';

const NAV = [
  [null, [['home', 'Dashboard', IconDashboard], ['boards', 'Advisory Boards', IconBoard], ['projects', 'Projects', IconClip],
    ['conferences', 'Conference Calendar', IconCalendar]]],
  ['Communications', [['communications', 'All messages', IconChat], ['newsletters', 'Newsletters', IconDoc], ['emails', 'Emails', IconMail], ['publications', 'Publications', IconBook]]],
  ['Account', [['profile', 'My Profile', IconUsers]]],
];
const TITLE = Object.fromEntries(NAV.flatMap(([, items]) => items.map(([k, label]) => [k, label])));
const INTRO = {
  boards: 'Boards you are part of, and the link to each meeting.',
  projects: 'Projects you are part of.',
  conferences: 'Conferences in your field, with the dates to register and send abstracts.',
  communications: 'Everything sent to you, newest first.',
  newsletters: 'Newsletters sent to you.',
  emails: 'Invitations, reminders and other emails sent to you.',
  publications: 'News and requests about publications.',
  profile: 'Keep your contact details up to date.',
};
const CATEGORY = { newsletters: 'newsletter', emails: 'email', publications: 'publication' };
const NOTHING = {
  communications: ['No messages yet', 'Newsletters, emails and publication updates sent to you will be listed here.'],
  newsletters: ['No newsletters yet', 'When a newsletter is sent to you, you can read it here too.'],
  emails: ['No emails yet', 'Emails sent to you will also be listed here.'],
  publications: ['Nothing about publications yet', 'Updates and requests about publications will be listed here.'],
};
const STATUS = { scheduled: 'Scheduled', live: 'Live now', completed: 'Completed', cancelled: 'Cancelled' };

const path = (tab, message, project) => {
  const q = new URLSearchParams({ ...(tab === 'home' ? {} : { tab }), ...(message ? { message } : {}), ...(project ? { project } : {}) }).toString();
  return `/doctor${q ? `?${q}` : ''}`;
};
// A conference day ("2027-02-04") is a date without a time; anything else has one.
const toDate = (s) => (s.length === 10 ? new Date(`${s}T00:00`) : new Date(s));
const fmt = (d, opts) => d.toLocaleString('en-IN', opts);
const timeOf = (d) => fmt(d, { hour: 'numeric', minute: '2-digit' });
const sentOn = (iso) => fmt(new Date(/Z$/.test(iso) ? iso : `${iso}Z`), { day: 'numeric', month: 'short', year: 'numeric' });

const Day = ({ date }) => (
  <span className="portal-day">{date
    ? <><strong>{date.getDate()}</strong>{fmt(date, { month: 'short' })}{date.getFullYear() !== new Date().getFullYear() && ` ${date.getFullYear()}`}</>
    : 'Date to follow'}</span>
);
const Nothing = ({ title, children }) => <div className="portal-panel portal-empty"><strong>{title}</strong>{children}</div>;
const Head = ({ title, to, link }) => <div className="portal-head"><h2>{title}</h2>{to && <Link to={path(to)}>{link}</Link>}</div>;

function PasswordForm({ first, onDone, onCancel }) {
  const [f, setF] = useState({ current: '', a: '', b: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    if (f.a !== f.b) { setError('The two new passwords are not the same.'); return; }
    setBusy(true); setError('');
    try {
      const r = await changeDoctorPassword({ current_password: f.current, new_password: f.a });
      setDoctorToken(r.data.access_token);
      onDone();
    } catch (err) { setError(errorMessage(err, 'Could not change the password.')); setBusy(false); }
  };

  return (
    <form onSubmit={submit} style={{ padding: 20 }}>
      {first && <h1 style={{ margin: '0 0 6px', fontSize: 24 }}>Choose your own password</h1>}
      <p style={{ margin: '0 0 16px', color: 'var(--color-text-secondary)' }}>
        {first ? 'You signed in with a temporary password. Choose your own to continue.' : 'At least 8 characters.'}
      </p>
      {error && <div className="alert alert-error">{error}</div>}
      {[['current', first ? 'Temporary password' : 'Current password', 'current-password'],
        ['a', 'New password', 'new-password'], ['b', 'New password again', 'new-password']].map(([k, label, ac]) => (
        <div className="form-group" key={k}>
          <label htmlFor={`pw-${k}`}>{label}</label>
          <input id={`pw-${k}`} className="form-control" type="password" autoComplete={ac} required
            minLength={k === 'a' ? 8 : undefined} value={f[k]} onChange={set(k)} />
        </div>
      ))}
      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn btn-primary" disabled={busy}>Save password</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

// ── Dashboard ────────────────────────────────────────────

const allMeetings = (boards) => boards.flatMap((b) => b.meetings.map((m) => ({ ...m, board: b.title, at: m.scheduled_at ? toDate(m.scheduled_at) : null })));

/** The meeting going on now, else the next one, else the next conference. */
function nextUp({ boards, conferences }) {
  const open = allMeetings(boards).filter((m) => !['completed', 'cancelled'].includes(m.status));
  const m = open.find((x) => x.status === 'live')
    || open.filter((x) => x.at && x.at >= new Date()).sort((a, b) => a.at - b.at)[0];
  if (m) {
    return { date: m.at, kicker: m.status === 'live' ? 'Your advisory board meeting is live now' : 'Your next advisory board meeting', title: m.board,
      line: m.at && `${fmt(m.at, { weekday: 'long' })}, ${timeOf(m.at)}${m.duration_minutes ? ` for ${m.duration_minutes} minutes` : ''}`, meeting: m };
  }
  const c = conferences.find((x) => x.end_date >= today());
  return c && { date: toDate(c.start_date), kicker: 'Your next conference', title: c.name, conference: c,
    line: `${conferenceDates(c)}${c.venue || c.region ? `, ${[c.venue, c.region].filter(Boolean).join(', ')}` : ''}` };
}

function NextUp({ next }) {
  if (!next) {
    return (
      <div className="portal-next">
        <div className="portal-next-body">
          <h2>Nothing is scheduled for you right now</h2>
          <p>Your next advisory board meeting or conference will show here.</p>
        </div>
      </div>
    );
  }
  const { date, meeting: m, conference: c } = next;
  return (
    <div className="portal-next">
      {date && <div className="portal-next-date"><span>{fmt(date, { month: 'long' })}</span><strong>{date.getDate()}</strong><span>{date.getFullYear()}</span></div>}
      <div className="portal-next-body">
        <p>{next.kicker}</p>
        <h2>{next.title}</h2>
        {next.line && <p>{next.line}</p>}
        <div className="portal-next-actions">
          {m && <a className="btn" href={m.join_path}><Video size={18} /> Open meeting page</a>}
          {m?.access_code && <span>Access code: <strong>{m.access_code}</strong></span>}
          {c?.website && <a className="btn" href={c.website} target="_blank" rel="noopener noreferrer">Visit website</a>}
        </div>
      </div>
    </div>
  );
}

/** Everything with a date still to come: meetings, conferences and their deadlines. */
function diary({ boards, conferences }) {
  const now = today();
  const out = allMeetings(boards).filter((m) => m.at && m.at >= new Date() && !['completed', 'cancelled'].includes(m.status))
    .map((m) => ({ key: `m${m.id}`, date: m.at, title: m.board, note: `Meeting at ${timeOf(m.at)}`, to: 'boards' }));
  conferences.forEach((c) => {
    [[c.registration_deadline, 'Last date to register'], [c.abstract_deadline, 'Last date for abstracts'],
      [c.end_date >= now ? c.start_date : null, c.region ? `Conference in ${c.region}` : 'Conference']].forEach(([d, note]) => {
      if (d && (d >= now || d === c.start_date)) out.push({ key: `c${c.id}${note}`, date: toDate(d), title: c.name, note, to: 'conferences' });
    });
  });
  return out.sort((a, b) => a.date - b.date).slice(0, 7);
}

function Dashboard({ me, data }) {
  const next = nextUp(data);
  const dates = diary(data);
  return (
    <>
      <div className="page-header"><div><h1>Welcome, {me.name}</h1></div></div>
      <div className="portal-grid">
        <div className="portal-stack">
          <NextUp next={next} />
          <section>
            <Head title="Latest communications" to={data.messages.length ? 'communications' : null} link="See all" />
            <MessageList items={data.messages.slice(0, 5)} tab="communications" />
          </section>
        </div>
        <div className="portal-stack">
          <section>
            <Head title="Coming up" to="conferences" link="Open calendar" />
            {dates.length ? (
              <div className="portal-panel">
                {dates.map((d) => (
                  <Link key={d.key} to={path(d.to)} className="portal-row"><Day date={d.date} /><span className="portal-row-body">{d.title}<small>{d.note}</small></span></Link>
                ))}
              </div>
            ) : <Nothing title="No dates yet">Meetings, conferences and their deadlines will be listed here.</Nothing>}
          </section>
          <section>
            <Head title="My advisory boards" to={data.boards.length ? 'boards' : null} link="See all" />
            {data.boards.length ? (
              <div className="portal-panel">
                {data.boards.slice(0, 4).map((b) => (
                  <Link key={b.id} to={path('boards')} className="portal-row">
                    <span className="portal-row-body">{b.title}<small>{b.meetings.length ? (b.meetings.length === 1 ? '1 meeting' : `${b.meetings.length} meetings`) : 'Meeting invitation to follow'}</small></span>
                  </Link>
                ))}
              </div>
            ) : <Nothing title="Not on a board yet">Boards you are selected for will be listed here.</Nothing>}
          </section>
        </div>
      </div>
    </>
  );
}

// ── Sections ─────────────────────────────────────────────

function Boards({ boards }) {
  if (!boards.length) return <Nothing title="You are not on an advisory board yet">When you are selected for one, it shows here with your meeting link.</Nothing>;
  return boards.map((b) => (
    <section key={b.id} className="portal-panel portal-board">
      <div className="portal-board-head"><h2>{b.title}</h2></div>
      {b.meetings.length === 0 && (
        <div className="portal-row">
          <Day date={b.scheduled_date ? toDate(b.scheduled_date) : null} />
          <span className="portal-row-body">You are on this board
            <small>{(b.start_time || b.venue) && `${[b.start_time && `Planned for ${b.start_time}`, b.venue].filter(Boolean).join(', ')}. `}Your meeting link shows here once you are invited.</small></span>
        </div>
      )}
      {b.meetings.map((m) => {
        const at = m.scheduled_at ? toDate(m.scheduled_at) : null;
        return (
          <div key={m.id} className="portal-row">
            <Day date={at} />
            <span className="portal-row-body">
              {m.title !== b.title ? m.title : 'Board meeting'}
              <small>{at ? `${fmt(at, { weekday: 'long' })}, ${timeOf(at)}${m.duration_minutes ? ` for ${m.duration_minutes} minutes` : ''}` : 'The time is not fixed yet'}</small>
              {m.access_code && <small>Access code: <strong>{m.access_code}</strong></small>}
            </span>
            <span className="portal-row-side">
              <span className={`portal-status${m.status === 'live' ? ' is-live' : ''}`}>{STATUS[m.status] || m.status}</span>
              <a className="btn btn-sm btn-primary" href={m.join_path}><Video size={14} /> Open meeting page</a>
            </span>
          </div>
        );
      })}
    </section>
  ));
}

function Projects({ projects }) {
  if (!projects.length) return <Nothing title="No projects yet">When you are added to a project, it shows here with its details.</Nothing>;
  return (
    <div className="portal-panel">
      {projects.map((p) => (
        <Link key={p.id} to={path('projects', null, p.id)} className="portal-row portal-project">
          <span className="portal-code">{p.code}</span>
          <span className="portal-row-body">{p.title}{p.brief && <span className="project-brief is-short">{p.brief}</span>}</span>
          <ChevronRight size={18} aria-hidden="true" />
        </Link>
      ))}
    </div>
  );
}

function ProjectDetail({ project: p }) {
  return (
    <>
      <Link to={path('projects')} className="portal-back"><ArrowLeft size={16} /> Back to projects</Link>
      {!p ? <Nothing title="This project is not available">It may have been removed. Your other projects are in the list.</Nothing> : (
        <>
          <div className="page-header"><div><h1>{p.title}</h1></div></div>
          <div className="portal-grid">
            <section className="portal-panel">
              <div className="portal-panel-head"><h2>Project brief</h2></div>
              <div style={{ padding: 20 }}>{p.brief ? <div className="project-brief">{p.brief}</div>
                : <span style={{ color: 'var(--color-text-secondary)' }}>No brief has been added yet.</span>}</div>
            </section>
            <section className="portal-panel">
              <div className="portal-panel-head"><h2>Details</h2></div>
              <div className="portal-fields">
                <div style={{ overflowWrap: 'anywhere' }}><span className="portal-label">Project code</span>{p.code}</div>
                <div><span className="portal-label">Added on</span>{sentOn(p.created_at)}</div>
                <div><span className="portal-label">Last updated</span>{sentOn(p.updated_at)}</div>
              </div>
            </section>
          </div>
        </>
      )}
    </>
  );
}

function MessageList({ items, tab, openId }) {
  if (!items.length) return <Nothing title={NOTHING[tab][0]}>{NOTHING[tab][1]}</Nothing>;
  return (
    <div className="portal-panel portal-list">
      {items.map((m) => (
        <Link key={m.id} to={path(tab, m.id)} aria-current={openId === m.id ? 'true' : undefined}
          className={`portal-message${m.read ? '' : ' is-new'}${openId === m.id ? ' is-open' : ''}`}>
          <i aria-hidden="true" />
          <span>{!m.read && <span className="sr-only">New: </span>}{m.subject || 'No subject'}<small>{m.type}</small></span>
          <time>{sentOn(m.sent_at)}</time>
        </Link>
      ))}
    </div>
  );
}

function Reader({ id, tab, onRead }) {
  const [m, setM] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    getDoctorMessage(id).then((r) => { if (live) { setM(r.data); onRead(id); } })
      .catch((e) => { if (live) setError(errorMessage(e, 'Could not open this message.')); });
    return () => { live = false; };
  }, [id, onRead]);
  return (
    <div>
      <Link to={path(tab)} className="portal-back"><ArrowLeft size={16} /> Back to {TITLE[tab].toLowerCase()}</Link>
      {error && <div className="alert alert-error">{error}</div>}
      {!m ? !error && <div className="spinner" /> : (
        <article className="portal-panel portal-reader">
          <div className="portal-reader-head">
            <h2>{m.subject}</h2>
            <span style={{ color: 'var(--color-text-secondary)' }}>{m.type}, sent on {sentOn(m.sent_at)}</span>
            {m.attachments.length > 0 && (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
                {m.attachments.map((f) => <a key={f.id} className="btn btn-sm btn-outline" href={doctorFileUrl(f.path)} target="_blank" rel="noopener noreferrer"><Paperclip size={13} /> {f.name}</a>)}
              </div>
            )}
          </div>
          {/* No scripts and no access to this page: the email is someone else's HTML. */}
          <iframe title="Message" srcDoc={m.html} sandbox="allow-popups allow-popups-to-escape-sandbox" />
        </article>
      )}
    </div>
  );
}

const FIELDS = [['phone', 'Contact number', 64], ['speciality', 'Speciality', 255], ['region', 'Region', 255],
  ['institution', 'Hospital or institution', 255]];

function Profile({ me, onSaved }) {
  const [form, setForm] = useState(null);      // null = just showing
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [changing, setChanging] = useState(false);
  const [notice, setNotice] = useState('');
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try { onSaved((await updateDoctor(form)).data); setForm(null); }
    catch (err) { setError(errorMessage(err, 'Could not save.')); }
    finally { setBusy(false); }
  };
  return (
    <div className="portal-grid">
      <form onSubmit={save} className="portal-panel">
        <div className="portal-panel-head">
          <h2>Your details</h2>
          {form ? (
            <span style={{ display: 'flex', gap: 8 }}>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setForm(null); setError(''); }}>Cancel</button>
              <button className="btn btn-sm btn-primary" disabled={busy}>Save</button>
            </span>
          ) : <button type="button" className="btn btn-sm btn-outline" onClick={() => setForm(Object.fromEntries(FIELDS.map(([k]) => [k, me[k] || ''])))}>Edit</button>}
        </div>
        {error && <div className="alert alert-error" style={{ margin: '16px 20px 0' }}>{error}</div>}
        <div className="portal-fields">
          <div><span className="portal-label">Name</span>{me.name}</div>
          {FIELDS.map(([k, label, max]) => (
            <div key={k}>
              {form ? <label htmlFor={`p-${k}`}>{label}</label> : <span className="portal-label">{label}</span>}
              {form ? <input id={`p-${k}`} className="form-control" maxLength={max} value={form[k]}
                onChange={(e) => setForm((f) => ({ ...f, [k]: e.target.value }))} /> : (me[k] || <span style={{ color: 'var(--color-text-light)' }}>Not added</span>)}
            </div>
          ))}
        </div>
      </form>
      <section className="portal-panel">
        <div className="portal-panel-head">
          <h2>Sign-in</h2>
          {!changing && <button type="button" className="btn btn-sm btn-outline" onClick={() => { setChanging(true); setNotice(''); }}>Change password</button>}
        </div>
        {changing ? <PasswordForm onCancel={() => setChanging(false)} onDone={() => { setChanging(false); setNotice('Your password is changed.'); }} /> : (
          <div className="portal-fields">
            {notice && <div className="alert alert-success" style={{ margin: 0, gridColumn: '1 / -1' }}>{notice}</div>}
            <div style={{ overflowWrap: 'anywhere' }}><span className="portal-label">Email</span>{me.email}</div>
            <div style={{ gridColumn: '1 / -1', fontSize: 14, color: 'var(--color-text-secondary)' }}>To change your name or email, contact {me.organization}.</div>
          </div>
        )}
      </section>
    </div>
  );
}

// ── Page ─────────────────────────────────────────────────

/** A doctor's own area: advisory boards, what the organisation sent them, conferences and profile. */
export default function DoctorPortalPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [me, setMe] = useState(null);
  const [data, setData] = useState(null);       // {boards, messages, conferences, projects}
  const [error, setError] = useState('');
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);

  const load = useCallback(async () => {
    try {
      const r = await getDoctor();
      if (!r.data.must_change_password) {
        const [boards, messages, conferences, projects] = await Promise.all([
          getDoctorBoards(), getDoctorMessages(), getDoctorConferences(), getDoctorProjects()]);
        setData({ boards: boards.data, messages: messages.data, conferences: conferences.data, projects: projects.data });
      }
      setMe(r.data);
      setError('');
    } catch (e) { setError(errorMessage(e, 'Could not load your page. Check your connection.')); }
  }, []);
  useEffect(() => { if (getDoctorToken()) load(); }, [load]);
  const markRead = useCallback((id) => setData((d) => d && ({ ...d, messages: d.messages.map((m) => (m.id === id ? { ...m, read: true } : m)) })), []);

  const tab = TITLE[params.get('tab')] ? params.get('tab') : 'home';
  const openId = (tab in NOTHING && Number(params.get('message'))) || null;
  const projectId = (tab === 'projects' && Number(params.get('project'))) || null;
  useEffect(() => { window.scrollTo(0, 0); setDrawer(false); }, [tab, openId, projectId]);

  if (!getDoctorToken()) return <Navigate to="/login" replace />;
  const signOut = () => { setDoctorToken(null); navigate('/login'); };
  const problem = error && <div className="alert alert-error">{error} <button className="btn btn-sm btn-outline" onClick={load}>Try again</button></div>;

  if (!me || me.must_change_password) {
    return (
      <div className="portal-first">
        <div style={{ marginBottom: 20 }}><Wordmark /></div>
        {problem || (me ? <div className="portal-panel"><PasswordForm first onDone={load} /></div> : <div className="spinner" />)}
      </div>
    );
  }

  const messagesOf = (t) => (CATEGORY[t] ? data.messages.filter((m) => m.category === CATEGORY[t]) : data.messages);
  return (
    <div className={`app-shell${collapsed ? ' sidebar-collapsed' : ''}`}>
      {drawer && <div className="sidebar-scrim" role="presentation" onClick={() => setDrawer(false)} />}
      <aside className={`sidebar${collapsed ? ' is-collapsed' : ''}${drawer ? ' is-open' : ''}`}>
        <div className="sidebar-head">
          <Link to="/doctor" className="sidebar-brand" title="Dashboard">
            <LogoMark className="sidebar-brand-mark" height={26} />
            <span className="sidebar-label"><Wordmark height={22} /></span>
          </Link>
          <button type="button" className="sidebar-close" onClick={() => setDrawer(false)} aria-label="Close menu"><X size={18} /></button>
        </div>
        <nav className="sidebar-nav" aria-label="Portal">
          {NAV.map(([group, items]) => (
            <React.Fragment key={group || 'main'}>
              {group && <div className="sidebar-group-label"><span className="sidebar-label">{group}</span></div>}
              {items.map(([k, label, Icon]) => {
                const n = k in NOTHING ? messagesOf(k).filter((m) => !m.read).length : 0;
                return (
                  <Link key={k} to={path(k)} title={collapsed ? label : undefined} aria-current={tab === k ? 'page' : undefined}
                    className={`sidebar-link${tab === k ? ' active' : ''}`}>
                    <Icon size={20} /><span className="sidebar-label">{label}</span>
                    {n > 0 && !collapsed && <span className="portal-count" aria-label={`${n} new`}>{n}</span>}
                  </Link>
                );
              })}
            </React.Fragment>
          ))}
        </nav>
      </aside>
      <div className="app-main">
        <header className="appbar">
          <button type="button" className="appbar-icon-btn appbar-collapse" onClick={() => setCollapsed((v) => !v)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
            {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
          <button type="button" className="appbar-icon-btn appbar-drawer" onClick={() => setDrawer(true)} aria-label="Open menu"><Menu size={18} /></button>
          <span className="portal-org">{me.organization}</span>
          <div className="appbar-actions">
            <ThemeToggle />
            <Link to={path('profile')} className="appbar-user" title="My Profile"><User size={14} /><span className="appbar-username">{me.name}</span></Link>
            <button type="button" className="appbar-icon-btn appbar-logout" onClick={signOut} title="Sign out" aria-label="Sign out"><LogOut size={16} /></button>
          </div>
        </header>
        <main className="app-content">
          {problem}
          {tab === 'home' ? <Dashboard me={me} data={data} /> : projectId ? (
            <ProjectDetail project={data.projects.find((p) => p.id === projectId)} />
          ) : (
            <>
              <div className="page-header"><div><h1>{tab === 'communications' ? 'Communications' : TITLE[tab]}</h1><p>{INTRO[tab]}</p></div></div>
              {tab === 'boards' && <Boards boards={data.boards} />}
              {tab === 'projects' && <Projects projects={data.projects} />}
              {tab === 'conferences' && <ConferenceCalendar conferences={data.conferences} />}
              {tab === 'profile' && <Profile me={me} onSaved={setMe} />}
              {tab in NOTHING && (
                <div className={`portal-mail${openId ? ' has-open' : ''}`}>
                  <MessageList items={messagesOf(tab)} tab={tab} openId={openId} />
                  {openId && <Reader key={openId} id={openId} tab={tab} onRead={markRead} />}
                </div>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
