import { useSyncExternalStore } from 'react';
import { getMe } from './api';

/**
 * Who is signed in and what they may do.
 *
 * `me.permissions` is null for organisation admins and platform admins (no
 * limit) and a list like "surveys.edit" for a team member. The API checks every
 * request itself; this only decides what the pages offer.
 *
 * In JSX, put data-perm="surveys.edit" on a button to hide it from people
 * without that permission (space-separated = any one is enough).
 */
let state = { status: 'loading', me: null };   // loading | ready | error
let token = null;
let request = null;
const listeners = new Set();

const styleTag = () => {
  let el = document.getElementById('perm-style');
  if (!el) {
    el = document.createElement('style');
    el.id = 'perm-style';
    document.head.appendChild(el);
  }
  return el;
};

const set = (next) => {
  state = next;
  const perms = next.me?.permissions;
  styleTag().textContent = Array.isArray(perms)
    ? `[data-perm]${perms.map((p) => `:not([data-perm~="${p}"])`).join('')} { display: none !important; }`
    : '';
  listeners.forEach((fn) => fn());
};

/** Fetch the signed-in user. Safe to call from every page. */
export function loadMe() {
  const now = localStorage.getItem('token');
  if (now !== token) {          // someone else signed in: forget the last person at once
    token = now;
    request = null;
    set({ status: 'loading', me: null });
  }
  if (!request) {
    const mine = getMe()
      .then((r) => { if (request === mine) set({ status: 'ready', me: r.data }); })
      .catch((e) => {
        if (request === mine && state.status !== 'ready') {
          set({ status: 'error', me: null, message: e.response?.data?.detail });
        }
      })
      .finally(() => { if (request === mine) request = null; });
    request = mine;
  }
  return request;
}

const allows = (me, perm) => !Array.isArray(me?.permissions)
  || perm.split(' ').some((p) => me.permissions.includes(p));

export function usePermissions() {
  const s = useSyncExternalStore((fn) => { listeners.add(fn); return () => listeners.delete(fn); }, () => state);
  return {
    ...s,
    isMember: Array.isArray(s.me?.permissions),
    isOrgAdmin: !!s.me?.is_org_admin,
    can: (perm) => allows(s.me, perm),
  };
}
