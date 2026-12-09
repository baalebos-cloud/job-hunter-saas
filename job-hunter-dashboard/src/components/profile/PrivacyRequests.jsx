/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Profile > Privacy requests: the signed-in person asks for a copy of their data, a correction,
// deletion, or for us to stop marketing; and follows each request. Signed-in requests count as
// verified, so the 30-day deadline starts at once.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { Loader2, ShieldCheck } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const headers = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const TONE = { verified: 'bg-emerald-50 text-emerald-700', in_progress: 'bg-blue-50 text-blue-700',
  completed: 'bg-emerald-50 text-emerald-700', refused: 'bg-rose-50 text-rose-700', awaiting_verification: 'bg-slate-100 text-slate-700' };
const HINT = {
  access: 'We email you a link to download everything we hold about you. You can also download it instantly below.',
  erasure: 'Our privacy team deletes your account and data. To delete it yourself right away, use "Delete my account" above.',
  rectification: 'Tell us what is wrong and what it should say.',
  objection: 'Tell us what to stop, for example job alert emails or using your data for analytics.',
};
const fmt = (iso) => (iso ? new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '');

export default function PrivacyRequests({ card, notify }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState({ kind: 'access', details: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = () => axios.get(`${API}/privacy/requests/mine`, { headers: headers() }).then(r => setData(r.data)).catch(() => setData({ items: [], kinds: {} }));
  useEffect(() => { load(); }, []);

  const send = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try {
      const { data: res } = await axios.post(`${API}/privacy/requests`, { kind: form.kind, details: form.details || null }, { headers: headers() });
      notify?.(res.message);
      setForm({ kind: 'access', details: '' });
      load();
    } catch (err) { setError(errorText(err, 'The request could not be sent.')); }
    finally { setBusy(false); }
  };
  const download = async () => {
    try {
      const res = await axios.get(`${API}/privacy/export`, { headers: headers(), responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = Object.assign(document.createElement('a'), { href: url, download: 'baalebos-data-export.json' });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setError(errorText(err, 'The download could not start.')); }
  };

  const needsDetails = ['rectification', 'objection'].includes(form.kind);
  return (
    <section className={card} aria-labelledby="privacy-title">
      <h2 id="privacy-title" className="font-semibold text-slate-900 flex items-center gap-2"><ShieldCheck size={16} className="text-emerald-600" />Privacy requests</h2>
      <p className="mt-1 text-xs text-slate-500">We answer within 30 days. You get an email at each step.</p>
      <button type="button" onClick={download} className="mt-3 text-xs font-semibold text-emerald-700 hover:underline">Download my data now</button>
      <form onSubmit={send} className="mt-3 space-y-2">
        <label className="block text-xs font-semibold text-slate-600" htmlFor="pr-kind">Make a request</label>
        <select id="pr-kind" className={field} value={form.kind} onChange={e => setForm(f => ({ ...f, kind: e.target.value }))}>
          {Object.entries(data?.kinds || {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <p className="text-xs text-slate-500">{HINT[form.kind]}</p>
        <textarea aria-label="Details" rows={3} maxLength={4000} className={field} value={form.details}
          onChange={e => setForm(f => ({ ...f, details: e.target.value }))} placeholder={needsDetails ? 'Required' : 'Anything we should know (optional)'} />
        {error && <p className="text-xs text-rose-700">{error}</p>}
        <button type="submit" disabled={busy || (needsDetails && !form.details.trim())}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white disabled:bg-slate-400">
          {busy && <Loader2 size={12} className="animate-spin" />}Send request</button>
      </form>
      {data?.items?.length > 0 && (
        <ul className="mt-4 space-y-2 border-t border-slate-100 pt-3">
          {data.items.map(r => (
            <li key={r.ref} className="text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-800">{r.ref} · {r.kind_label}</span>
                <span className={`rounded-full px-2 py-0.5 font-semibold ${TONE[r.status]}`}>{r.status_label}</span>
              </div>
              <div className="text-slate-500">Sent {fmt(r.received_at)}{r.due_on && ['verified', 'in_progress'].includes(r.status) ? ` · answer by ${fmt(r.due_on)}` : ''}</div>
              {r.outcome_note && <div className="text-slate-600 mt-0.5">{r.outcome_note}</div>}
            </li>))}
        </ul>)}
    </section>
  );
}
