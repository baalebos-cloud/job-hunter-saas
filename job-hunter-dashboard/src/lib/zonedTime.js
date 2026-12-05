// Convert between a wall-clock time in an IANA time zone ("2026-12-09T14:00" in
// "Africa/Lagos") and an exact instant, without a date library.

function parts(date, timeZone) {
  const f = new Intl.DateTimeFormat('en-GB', {
    timeZone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
  const p = Object.fromEntries(f.formatToParts(date).filter(x => x.type !== 'literal').map(x => [x.type, Number(x.value)]));
  return p;
}

/** Offset of ``timeZone`` from UTC at ``date``, in milliseconds. */
function offset(date, timeZone) {
  const p = parts(date, timeZone);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - Math.floor(date.getTime() / 1000) * 1000;
}

/** "YYYY-MM-DDTHH:mm" in ``timeZone`` -> ISO string in UTC ("...Z"), or null if invalid. */
export function zonedToIso(local, timeZone) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local || '');
  if (!m) return null;
  const wall = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  let guess = wall - offset(new Date(wall), timeZone);
  guess = wall - offset(new Date(guess), timeZone);      // second pass settles DST edges
  return new Date(guess).toISOString();
}

/** ISO instant -> "YYYY-MM-DDTHH:mm" wall clock in ``timeZone`` (for datetime-local inputs). */
export function isoToZoned(iso, timeZone) {
  const p = parts(new Date(iso), timeZone);
  const pad = n => String(n).padStart(2, '0');
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`;
}

export function browserZone() {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'; } catch { return 'UTC'; }
}

export function allZones() {
  try { return Intl.supportedValuesOf('timeZone'); } catch { return ['UTC', 'Africa/Lagos', 'Africa/Nairobi', 'Africa/Johannesburg', 'Europe/London', 'Europe/Berlin', 'America/New_York', 'America/Los_Angeles', 'Asia/Dubai', 'Asia/Kolkata', 'Asia/Singapore']; }
}
