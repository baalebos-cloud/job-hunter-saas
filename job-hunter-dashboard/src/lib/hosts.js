// Two addresses, one app: the employer portal is served at employer.<domain>,
// everything else at www. The www site sends /hr/* links to the employer
// address only when VITE_EMPLOYER_URL is set (set it on Vercel once that
// address has its certificate), so nothing breaks before it is live.
const EMPLOYER_URL = (import.meta.env?.VITE_EMPLOYER_URL || '').replace(/\/+$/, '');

export function isEmployerHost(hostname = window.location.hostname) {
  return hostname.startsWith('employer.');
}

/** Where a www /hr/* page now lives, or null when it should stay where it is. */
export function employerRedirect(location = window.location, employerUrl = EMPLOYER_URL) {
  if (!employerUrl || isEmployerHost(location.hostname) || !location.pathname.startsWith('/hr')) return null;
  let target;
  try { target = new URL(employerUrl); } catch { return null; }
  if (target.hostname === location.hostname) return null;
  return `${target.origin}${location.pathname}${location.search}${location.hash}`;
}
