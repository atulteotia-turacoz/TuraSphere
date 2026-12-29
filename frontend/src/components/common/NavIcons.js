import React from 'react';

// Navigation icons from the brand restyle reference: one outline set, 1.5px
// stroke, round caps. Same call shape as lucide (`size`) so they drop in.
const P = {
  grid: <path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z" />,
  board: <path d="M3 10l9-6 9 6M5 10v9M19 10v9M9.5 10v9M14.5 10v9M3 20h18" />,
  doc: <path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6" />,
  bars: <path d="M5 20V10M12 20V4M19 20v-7" />,
  live: <><circle cx="12" cy="12" r="3" /><path d="M6.5 6.5a8 8 0 000 11M17.5 6.5a8 8 0 010 11" /></>,
  users: <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 4.8a3.5 3.5 0 010 6.4M18 14.8c2 .7 3.2 2.4 3.6 5.2" /></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 7.5l9 6 9-6" /></>,
  clip: <><rect x="5" y="4" width="14" height="17" rx="2" /><path d="M9 4V3h6v1M9 13l2 2 4-4" /></>,
  link: <path d="M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1" />,
  usearch: <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5 1 0 1.9.2 2.7.5" /><circle cx="17" cy="17" r="3" /><path d="M19.2 19.2L21.5 21.5" /></>,
  calendar: <><rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 10h17M8 3v4M16 3v4" /></>,
  gear: <><circle cx="12" cy="12" r="3" /><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1" /></>,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 115 0c0 1.7-2.5 2-2.5 4M12 17h.01" /></>,
  book: <path d="M4 5c3-1.5 5-1.5 8 0v15c-3-1.5-5-1.5-8 0zM12 5c3-1.5 5-1.5 8 0v15c-3-1.5-5-1.5-8 0z" />,
  chat: <path d="M4 5h16v11H9l-5 4z" />,
  bookmark: <path d="M6 3h12v18l-6-4-6 4z" />,
  down: <path d="M6 9l6 6 6-6" />,
};

const make = (key) => {
  const Icon = ({ size = 20, className = '' }) => (
    <svg
      className={`nav-icon ${className}`.trim()}
      width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"
      fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"
    >
      {P[key]}
    </svg>
  );
  Icon.displayName = `NavIcon(${key})`;
  return Icon;
};

export const IconDashboard = make('grid');
export const IconBoard = make('board');
export const IconDoc = make('doc');
export const IconBars = make('bars');
export const IconLive = make('live');
export const IconUsers = make('users');
export const IconMail = make('mail');
export const IconClip = make('clip');
export const IconLink = make('link');
export const IconUserSearch = make('usearch');
export const IconCalendar = make('calendar');
export const IconGear = make('gear');
export const IconHelp = make('help');
export const IconBook = make('book');
export const IconChat = make('chat');
export const IconBookmark = make('bookmark');
export const IconChevronDown = make('down');
