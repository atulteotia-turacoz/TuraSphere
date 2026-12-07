// Load office.js exactly once per page, shared by the PowerPoint add-in pages.
// React runs effects twice in development, and a second copy of office.js crashes
// ("Cannot redefine property: context").
const OFFICE_JS = 'https://appsforoffice.microsoft.com/lib/1/hosted/office.js';
let officePromise = null;

export function loadOffice() {
  if (officePromise) return officePromise;
  officePromise = new Promise((resolve) => {
    const done = () => {
      try { window.Office.onReady(resolve); } catch { resolve(null); }
    };
    if (window.Office) { done(); return; }
    // office.js blanks history.pushState/replaceState, which React Router needs.
    const { pushState, replaceState } = window.history;
    const s = document.createElement('script');
    s.src = OFFICE_JS;
    s.onload = () => {
      window.history.pushState = window.history.pushState || pushState;
      window.history.replaceState = window.history.replaceState || replaceState;
      done();
    };
    s.onerror = () => resolve(null);
    document.head.appendChild(s);
  });
  return officePromise;
}
