/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Public campus ambassador application (/ambassadors). The server refuses applications until
// Baalebos Legal signs the page off, so the form is only shown when GET /ambassadors/apply says
// it is open. The reply is the same whether or not an application was stored.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { CheckCircle2, GraduationCap, Loader2, Send } from 'lucide-react';
import { Link } from 'react-router-dom';
import { errorText } from '../../lib/session';
import PublicPage from './PublicPage';
import SEO from '../SEO';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-sm font-semibold text-slate-700 mb-1';
const EMPTY = { name: '', email: '', school: '', country: '', motivation: '', privacy_ack: false, website: '' };

function Shell({ children }) {
  return (
    <PublicPage>
      <SEO path="/ambassadors" title="Campus ambassadors"
        description="Apply to be a Baalebos campus ambassador and help students at your school with their job search." />
      <div className="max-w-xl mx-auto px-5 py-14">{children}</div>
    </PublicPage>
  );
}

export default function AmbassadorApplyPage() {
  const [open, setOpen] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [error, setError] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  useEffect(() => {
    axios.get(`${API}/ambassadors/apply`).then(({ data }) => setOpen(Boolean(data.open))).catch(() => setOpen(false));
  }, []);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try { const { data } = await axios.post(`${API}/ambassadors/apply`, { ...form, website: form.website || null }); setDone(data.message); }
    catch (err) { setError(errorText(err, 'Your application could not be sent. Please try again.')); }
    finally { setBusy(false); }
  };

  if (open === null) return <Shell><div className="flex justify-center py-20"><Loader2 className="animate-spin text-emerald-600" size={32} /></div></Shell>;
  if (done) return (
    <Shell>
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
        <CheckCircle2 className="mx-auto text-emerald-600" size={40} />
        <h1 className="mt-4 text-xl font-bold text-slate-900">Application sent</h1>
        <p className="mt-2 text-sm text-slate-600">{done}</p>
      </div>
    </Shell>
  );
  return (
    <Shell>
      <p className="text-sm font-bold uppercase tracking-widest text-emerald-700">Campus ambassadors</p>
      <h1 className="mt-2 text-3xl font-bold text-slate-900">Help students at your school find work</h1>
      <p className="mt-3 text-slate-600">Ambassadors introduce Baalebos to students at their school. Selected ambassadors complete a short training,
        then get a personal referral link. Progress counts students who sign up with that link and verify their email.</p>
      {!open ? (
        <div className="mt-8 rounded-2xl border border-slate-200 bg-white p-6 text-center">
          <GraduationCap className="mx-auto text-slate-400" size={36} />
          <h2 className="mt-3 text-lg font-semibold text-slate-900">Applications are not open yet</h2>
          <p className="mt-1 text-sm text-slate-600">Please check back later.</p>
        </div>
      ) : (
        <form onSubmit={submit} className="mt-8 space-y-4 rounded-2xl border border-slate-200 bg-white p-6">
          <div><label htmlFor="am-name" className={label}>Full name</label>
            <input id="am-name" required maxLength={120} autoComplete="name" className={field} value={form.name} onChange={e => set('name', e.target.value)} /></div>
          <div><label htmlFor="am-email" className={label}>Email</label>
            <input id="am-email" type="email" required maxLength={254} autoComplete="email" className={field} value={form.email} onChange={e => set('email', e.target.value)} />
            <p className="mt-1 text-xs text-slate-500">To take part you need a verified Baalebos account with this same email.</p></div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div><label htmlFor="am-school" className={label}>School or university</label>
              <input id="am-school" required maxLength={160} className={field} value={form.school} onChange={e => set('school', e.target.value)} /></div>
            <div><label htmlFor="am-country" className={label}>Country</label>
              <input id="am-country" required maxLength={80} autoComplete="country-name" className={field} value={form.country} onChange={e => set('country', e.target.value)} /></div>
          </div>
          <div><label htmlFor="am-why" className={label}>Why do you want to be an ambassador?</label>
            <textarea id="am-why" required minLength={30} maxLength={2000} rows={5} className={field} value={form.motivation} onChange={e => set('motivation', e.target.value)} />
            <p className="mt-1 text-xs text-slate-500">At least 30 characters.</p></div>
          {/* Hidden from people; automated form-fillers fill it and are ignored. */}
          <div className="hidden" aria-hidden="true"><label htmlFor="am-website">Website</label>
            <input id="am-website" tabIndex={-1} autoComplete="off" value={form.website} onChange={e => set('website', e.target.value)} /></div>
          <label className="flex items-start gap-2 text-sm text-slate-700">
            <input type="checkbox" required className="mt-1" checked={form.privacy_ack} onChange={e => set('privacy_ack', e.target.checked)} />
            <span>I have read the <Link to="/legal/privacy" target="_blank" className="font-semibold text-emerald-700 hover:underline">privacy notice</Link>, which explains how Baalebos uses the details in this application.</span>
          </label>
          {error && <p className="text-sm text-rose-700">{error}</p>}
          <button type="submit" disabled={busy} className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white disabled:bg-slate-400">
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}Send application</button>
        </form>
      )}
    </Shell>
  );
}
