/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// ATS readability report for a resume file: can an applicant tracking system read it?
// It explains what to fix and never blocks an upload or an application.
import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ScanText, XCircle } from 'lucide-react';

const TONE = {
  good: { text: 'text-emerald-700', bg: 'bg-emerald-50', ring: '#059669' },
  fair: { text: 'text-amber-700', bg: 'bg-amber-50', ring: '#d97706' },
  poor: { text: 'text-rose-700', bg: 'bg-rose-50', ring: '#e11d48' },
};
const ICON = {
  pass: <CheckCircle2 size={16} className="text-emerald-600 shrink-0 mt-0.5" aria-label="Passed" />,
  warn: <AlertTriangle size={16} className="text-amber-600 shrink-0 mt-0.5" aria-label="Recommended fix" />,
  fail: <XCircle size={16} className="text-rose-600 shrink-0 mt-0.5" aria-label="Needs fixing" />,
};

export function ReadabilityBadge({ report, prefix = 'ATS readability' }) {
  if (!report || typeof report.score !== 'number') return null;
  const tone = TONE[report.grade] || TONE.fair;
  return (
    <span title={(report.issues && report.issues.length ? `To fix: ${report.issues.join(', ')}` : report.label) || ''}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${tone.bg} ${tone.text}`}>
      <ScanText size={12} aria-hidden="true" />{prefix} {report.score}/100
    </span>
  );
}

function Gauge({ score, grade }) {
  const tone = TONE[grade] || TONE.fair;
  return (
    <div className="relative w-14 h-14 shrink-0" role="img" aria-label={`ATS readability ${score} out of 100`}>
      <svg viewBox="0 0 36 36" className="w-14 h-14 -rotate-90">
        <circle cx="18" cy="18" r="15.9" fill="none" stroke="#f1f5f9" strokeWidth="3.5" />
        <circle cx="18" cy="18" r="15.9" fill="none" stroke={tone.ring} strokeWidth="3.5" strokeLinecap="round" strokeDasharray={`${score} 100`} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-sm font-semibold text-slate-900">{score}</div>
    </div>
  );
}

/** Full report. ``title`` names the file; ``defaultOpen`` shows every check at once. */
export default function AtsReadability({ report, title = 'ATS readability', subtitle, defaultOpen }) {
  const issues = (report?.checks || []).filter(c => c.status !== 'pass');
  const [open, setOpen] = useState(defaultOpen ?? issues.length > 0);
  if (!report || typeof report.score !== 'number') return null;
  const tone = TONE[report.grade] || TONE.fair;
  const ordered = [...issues, ...report.checks.filter(c => c.status === 'pass')];
  return (
    <div className="rounded-xl border border-slate-200">
      <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open}
        className="w-full flex items-center gap-3 p-3 text-left hover:bg-slate-50 rounded-xl">
        <Gauge score={report.score} grade={report.grade} />
        <span className="flex-1 min-w-0">
          <span className="block text-sm font-semibold text-slate-900">{title}</span>
          <span className={`block text-sm ${tone.text}`}>{report.label}
            {issues.length ? ` · ${issues.length} ${issues.length === 1 ? 'thing' : 'things'} to fix` : ''}</span>
          {subtitle && <span className="block text-xs text-slate-500 mt-0.5">{subtitle}</span>}
        </span>
        <ChevronDown size={16} className={`text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>
      {open && (
        <ul className="border-t border-slate-100 px-3 py-2 divide-y divide-slate-100">
          {ordered.map(c => (
            <li key={c.id} className="flex gap-2.5 py-2">
              {ICON[c.status]}
              <span className="min-w-0">
                <span className="block text-sm font-medium text-slate-800">{c.label}</span>
                <span className="block text-xs text-slate-500">{c.detail}</span>
              </span>
            </li>))}
          <li className="py-2 text-[11px] text-slate-400">Checked on our servers without AI: the same file always gets the same result. This never stops you uploading or applying.</li>
        </ul>
      )}
    </div>
  );
}
