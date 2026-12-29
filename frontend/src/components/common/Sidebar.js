import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { X } from 'lucide-react';
import { usePermissions } from '../../services/permissions';
import { BrandWordmark, BrandMark } from './BrandLogo';
import {
  IconDashboard, IconBoard, IconDoc, IconBars, IconLive, IconUsers,
  IconMail, IconClip, IconLink, IconUserSearch, IconCalendar, IconGear, IconHelp,
  IconBook, IconChat, IconBookmark, IconChevronDown,
} from './NavIcons';

const KOL_OPEN_KEY = 'turaquant-kol-nav-open';

// The tabs of the KOL page (/assessments), shown as sub-items under KOL.
// Routes are unchanged — each one is the page's existing ?tab= value. `needs`
// mirrors the entitlement check AssessmentsListPage applies to the same tab.
const KOL_SUB = [
  { tab: 'dr-comms', label: 'KOL Database', icon: IconMail, perm: 'kol_database.view' },
  { tab: 'assessments', label: 'KOL Assessment', icon: IconClip, needs: ['assessments', 'assessment_forms'], perm: 'assessments.view' },
  { tab: 'form-links', label: 'KOL Assessment Forms', icon: IconLink, needs: ['assessment_forms'], perm: 'assessment_forms.view' },
  { tab: 'find-kols', label: 'Find New KOLs', icon: IconUserSearch, needs: ['find_kols'], perm: 'find_kols.view' },
  { tab: 'conferences', label: 'Conference Calendar', icon: IconCalendar, perm: 'conferences.view' },
];
const KOL_TAB_KEYS = KOL_SUB.map((k) => k.tab);
const kolHref = (tab) => (tab === 'assessments' ? '/assessments' : `/assessments?tab=${tab}`);

// Every module slug the nav knows about, grouped. Publications / Consensus /
// Recent Guidelines were missing entirely, so a user granted them saw nothing.
// `soon` marks a module that is entitled but not built — it still shows, and
// routes to a page that says so rather than 404ing.
const NAV_GROUPS = [
  {
    label: 'Engage',
    items: [
      { slug: 'advisory_boards', path: '/advisory-boards', label: 'Advisory Board', icon: IconBoard },
      { slug: 'surveys', path: '/surveys', label: 'Surveys', icon: IconDoc },
      { slug: 'polling', path: '/polling', label: 'Polling', icon: IconBars },
      // Same entitlement as Polling: it runs those polls live (screen, PowerPoint).
      { slug: 'polling', path: '/live-polls', label: 'Live Polls', icon: IconLive },
    ],
  },
  {
    label: 'Insight',
    items: [
      // One entry, not two: "Assessment Forms" pointed at the SAME /assessments
      // path, and the forms live there as a tab (?tab=form-links). `altSlugs`
      // keeps the link reachable for an account granted only assessment_forms —
      // without it the nav filter would hide their only route to the page. Boards pick
      // their doctors from the KOL Database, so advisory_boards needs it too.
      { slug: 'assessments', altSlugs: ['assessment_forms', 'find_kols', 'advisory_boards'], path: '/assessments', label: 'KOL', icon: IconUsers, sub: KOL_SUB },
    ],
  },
  {
    label: 'Disseminate',
    items: [
      { slug: 'publications', path: '/publications', label: 'Publications', icon: IconBook, soon: true },
      { slug: 'consensus', path: '/consensus', label: 'Consensus', icon: IconChat, soon: true },
      // Nav label shortened — "Recent Guidelines" plus the badge cannot fit the
      // rail. The page itself still carries the full name.
      { slug: 'recent_guidelines', path: '/recent-guidelines', label: 'Guidelines', icon: IconBookmark, soon: true },
    ],
  },
];

/**
 * Navigation rail. Presentational — the shell owns collapsed/drawer state, so
 * the app bar can drive the same values from the top of the page.
 */
export default function Sidebar({ collapsed, drawerOpen, onCloseDrawer, allowedServices }) {
  const location = useLocation();
  const navigate = useNavigate();

  // Leaving the drawer open over the page you just moved to is disorienting.
  useEffect(() => { onCloseDrawer(); }, [location.pathname, location.search]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!drawerOpen) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') onCloseDrawer(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawerOpen, onCloseDrawer]);

  const isActive = (path) => location.pathname.startsWith(path);

  // Which KOL sub-item is open: the page's own ?tab=, defaulting to Assessments.
  const onKolPage = location.pathname === '/assessments';
  const tabParam = new URLSearchParams(location.search).get('tab');
  const kolTab = KOL_TAB_KEYS.includes(tabParam) ? tabParam : 'assessments';
  // HCP and KOL profile pages belong to the KOL area, so the parent stays lit.
  const inKolArea = onKolPage || /^\/(hcp|kols)(\/|$)/.test(location.pathname);
  // KOL sub-menu opens and closes from its parent row. The choice is
  // remembered; landing on a KOL page always opens it so the current item shows.
  const [kolOpen, setKolOpen] = useState(() => {
    try { return localStorage.getItem(KOL_OPEN_KEY) !== '0'; } catch (e) { return true; }
  });
  useEffect(() => { if (onKolPage) setKolOpen(true); }, [onKolPage]);
  const toggleKol = (firstHref) => {
    // On the narrow rail there is no room for sub-items: go to the first one.
    if (collapsed && !drawerOpen) { navigate(firstHref); return; }
    setKolOpen((prev) => {
      const next = !prev;
      try { localStorage.setItem(KOL_OPEN_KEY, next ? '1' : '0'); } catch (e) { /* ignore */ }
      return next;
    });
  };

  const { can, isMember, isOrgAdmin } = usePermissions();
  // A team member's menu follows their roles; an account's own menu follows its modules.
  const showKolSub = (k) => (isMember ? can(k.perm) : !k.needs || allowedServices === null || k.needs.some((s) => allowedServices.includes(s)));
  // `allowedServices` is the EFFECTIVE set from the API (granted ∩ selected).
  // null still means unrestricted, for admins and legacy accounts.
  const showService = (item) => {
    if (isMember) return item.sub ? item.sub.some(showKolSub) : can(`${item.slug}.view`);
    if (allowedServices === null) return true;   // unrestricted: admins, legacy accounts
    const slugs = [item.slug, ...(item.altSlugs || [])];
    return slugs.some((s) => allowedServices.includes(s));
  };

  // Only render a group that has something in it — an empty "Disseminate"
  // heading is worse than no heading.
  const groups = NAV_GROUPS
    .map((g) => ({ ...g, items: g.items.filter(showService) }))
    .filter((g) => g.items.length > 0);

  return (
    <>
      {drawerOpen && (
        <div className="sidebar-scrim" onClick={onCloseDrawer} role="presentation" />
      )}

      <aside
        className={[
          'sidebar',
          collapsed ? 'is-collapsed' : '',
          drawerOpen ? 'is-open' : '',
        ].filter(Boolean).join(' ')}
      >
        <div className="sidebar-head">
          <Link to="/dashboard" className="sidebar-brand" title="TuraSphere KOL">
            {/* The sphere shows ONLY when the rail is collapsed, where the
                wordmark is hidden — otherwise it would repeat the sphere that
                is already inside the logo. */}
            <BrandMark className="sidebar-brand-mark" height={26} />
            <span className="sidebar-label"><BrandWordmark height={22} /></span>
          </Link>
          <button
            type="button"
            className="sidebar-close"
            onClick={onCloseDrawer}
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="sidebar-nav">
          <Link
            to="/dashboard"
            className={`sidebar-link${isActive('/dashboard') ? ' active' : ''}`}
            title={collapsed ? 'Dashboard' : undefined}
          >
            <IconDashboard size={20} />
            <span className="sidebar-label">Dashboard</span>
          </Link>

          {groups.map((group) => (
            <React.Fragment key={group.label}>
              <div className="sidebar-group-label">
                <span className="sidebar-label">{group.label}</span>
              </div>
              {group.items.map(({ path, label, icon: Icon, soon, sub }) => (sub ? (
                <React.Fragment key={path}>
                  {(() => {
                    const items = sub.filter(showKolSub);
                    return (
                      <>
                        <button
                          type="button"
                          onClick={() => toggleKol(kolHref(items[0].tab))}
                          className={`sidebar-link sidebar-parent${inKolArea ? ' is-current' : ''}${kolOpen ? ' is-open' : ''}`}
                          title={collapsed ? label : undefined}
                          aria-expanded={kolOpen}
                          aria-controls="sidebar-kol-sub"
                        >
                          <Icon size={20} />
                          <span className="sidebar-label">{label}</span>
                          <span className="sidebar-chevron sidebar-label" aria-hidden="true"><IconChevronDown size={16} /></span>
                        </button>
                        <div className="sidebar-sub" id="sidebar-kol-sub" hidden={!kolOpen}>
                          {items.map(({ tab, label: subLabel, icon: SubIcon }) => {
                            const on = onKolPage && kolTab === tab;
                            return (
                              <Link
                                key={tab}
                                to={kolHref(tab)}
                                className={`sidebar-link sidebar-sublink${on ? ' active' : ''}`}
                                aria-current={on ? 'page' : undefined}
                              >
                                <SubIcon size={16} />
                                <span className="sidebar-label">{subLabel}</span>
                              </Link>
                            );
                          })}
                        </div>
                      </>
                    );
                  })()}
                </React.Fragment>
              ) : (
                <Link
                  key={path}
                  to={path}
                  className={`sidebar-link${isActive(path) ? ' active' : ''}`}
                  title={collapsed ? label : undefined}
                >
                  <Icon size={20} />
                  <span className="sidebar-label">{label}</span>
                  {soon && <span className="sidebar-soon sidebar-label">soon</span>}
                </Link>
              )))}
            </React.Fragment>
          ))}

          <div className="sidebar-group-label">
            <span className="sidebar-label">Account</span>
          </div>
          <Link
            to="/account"
            className={`sidebar-link${isActive('/account') ? ' active' : ''}`}
            title={collapsed ? 'My Account' : undefined}
          >
            <IconGear size={20} />
            <span className="sidebar-label">My Account</span>
          </Link>
          {isOrgAdmin && (
            <Link
              to="/team"
              className={`sidebar-link${isActive('/team') ? ' active' : ''}`}
              title={collapsed ? 'Users & Roles' : undefined}
            >
              <IconUsers size={20} />
              <span className="sidebar-label">Users &amp; Roles</span>
            </Link>
          )}
        </nav>

        {/* The rail read as mostly empty space below the nav. A support link
            gives the bottom something to sit on without inventing features. */}
        <div className="sidebar-foot">
          <a
            className="sidebar-link sidebar-help"
            href="mailto:support@turacoz.com"
            title={collapsed ? 'Help & support' : undefined}
          >
            <IconHelp size={20} />
            <span className="sidebar-label">Help &amp; Support</span>
          </a>
        </div>
      </aside>
    </>
  );
}
