/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Public privacy pages:
//   /privacy/request   anyone (signed in or not) asks about their data; we email a confirmation link
//   /privacy/verify    the confirmation link; starts the 30-day deadline
//   /privacy/download  the one-time download link sent when an access request is complete
// Tokens are sent in the request body, never left in server logs.
import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { CheckCircle2, Download, Loader2, ShieldCheck, XCircle } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { errorText } from '../../lib/session';
import PublicPage from './PublicPage';
import SEO from '../SEO';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const KINDS = [['access', 'Copy of my data'], ['erasure', 'Delete my account'], ['rectification', 'Correct my data'],
  ['objection', 'Stop marketing or object to processing']];
const field = 'w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';

function Shell({ path, title, children }) {
  return (
    <PublicPage>
      <SEO path={path} title={title} description="Ask Baalebos for a copy of your data, a correction, or deletion." />
      <div className="max-w-xl mx-auto px-5 py-14">{children}</div>
    </PublicPage>
  );
}

function Result({ ok, title, children }) {
  const Icon = ok ? CheckCircle2 : XCircle;
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
      <Icon className={`mx-auto ${ok ? 'text-emerald-600' : 'text-rose-600'}`} size={40} />
      <h1 className="mt-4 text-xl font-bold text-slate-900">{title}</h1>
      <div className="mt-2 text-sm text-slate-600">{children}</div>
    </div>
  );
}

export function PrivacyRequestForm() {
  const [form, setForm] = useState({ email: '', kind: 'access', details: '' });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState('');
  const [error, setError] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try { const { data } = await axios.post(`${API}/privacy/requests/public`, { ...form, details: form.details || null }); setDone(data.message); }
    catch (err) { setError(errorText(err, 'The request could not be sent. Please try again.')); }
    finally { setBusy(false); }
  };
  if (done) return <Shell path="/privacy/request" title="Privacy request"><Result ok title="Check your email">{done}</Result></Shell>;
  return (
    <Shell path="/privacy/request" title="Privacy request">
      <p className="text-sm font-bold uppercase tracking-widest text-emerald-700">Privacy</p>
      <h1 className="mt-2 text-3xl font-bold text-slate-900">Ask about your data</h1>
      <p className="mt-3 text-slate-600">Ask for a copy of your data, a correction, deletion, or for us to stop marketing to you. We answer within 30 days of you confirming the request by email.
        If you can sign in, you can also do this from your <Link to="/profile" className="font-semibold text-emerald-700 hover:underline">profile</Link>.</p>
      <form onSubmit={submit} className="mt-8 space-y-4 rounded-2xl border border-slate-200 bg-white p-6">
        <div><label htmlFor="pq-email" className="block text-sm font-semibold text-slate-700 mb-1">Your email</label>
          <input id="pq-email" type="email" required autoComplete="email" className={field} value={form.email} onChange={e => set('email', e.target.value)} />
          <p className="mt-1 text-xs text-slate-500">Use the email on your Baalebos account, if you have one.</p></div>
        <div><label htmlFor="pq-kind" className="block text-sm font-semibold text-slate-700 mb-1">What would you like?</label>
          <select id="pq-kind" className={field} value={form.kind} onChange={e => set('kind', e.target.value)}>
            {KINDS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        <div><label htmlFor="pq-details" className="block text-sm font-semibold text-slate-700 mb-1">Details (optional)</label>
          <textarea id="pq-details" rows={4} maxLength={4000} className={field} value={form.details} onChange={e => set('details', e.target.value)} /></div>
        {error && <p className="text-sm text-rose-700">{error}</p>}
        <button type="submit" disabled={busy} className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white disabled:bg-slate-400">
          {busy ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />}Send request</button>
        <p className="text-xs text-slate-500">We email you a link to confirm the request is yours. Nothing happens until you click it.</p>
      </form>
    </Shell>
  );
}

export function PrivacyVerify() {
  const [params] = useSearchParams();
  const [state, setState] = useState({ busy: true });
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true;
    axios.post(`${API}/privacy/requests/verify`, { token: params.get('token') || '' })
      .then(({ data }) => setState({ ok: true, text: data.message }))
      .catch(err => setState({ ok: false, text: errorText(err, 'This link is not valid.') }));
  }, [params]);
  return (
    <Shell path="/privacy/verify" title="Confirm privacy request">
      {state.busy ? <div className="flex justify-center py-20"><Loader2 className="animate-spin text-emerald-600" size={32} /></div>
        : <Result ok={state.ok} title={state.ok ? 'Request confirmed' : 'We could not confirm this request'}>{state.text}
          {!state.ok && <p className="mt-3"><Link to="/privacy/request" className="font-semibold text-emerald-700 hover:underline">Send a new request</Link></p>}</Result>}
    </Shell>
  );
}

export function PrivacyDownload() {
  const [params] = useSearchParams();
  const [state, setState] = useState({});
  const download = async () => {
    setState({ busy: true });
    try {
      const res = await axios.post(`${API}/privacy/requests/download`, { token: params.get('token') || '' }, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = Object.assign(document.createElement('a'), { href: url, download: 'baalebos-data-export.json' });
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setState({ ok: true });
    } catch (err) {
      let text = 'This download link is not valid.';
      try { text = JSON.parse(await err.response.data.text()).detail || text; } catch { /* keep default */ }
      setState({ ok: false, text });
    }
  };
  return (
    <Shell path="/privacy/download" title="Download your data">
      {state.ok === true ? <Result ok title="Your download has started">The link has now been used. Keep the file somewhere safe: it contains your personal data.</Result>
        : state.ok === false ? <Result ok={false} title="We could not start the download">{state.text}</Result>
        : (
          <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
            <Download className="mx-auto text-emerald-600" size={40} />
            <h1 className="mt-4 text-xl font-bold text-slate-900">Download your data</h1>
            <p className="mt-2 text-sm text-slate-600">This link works once. The file is in JSON format and contains your personal data.</p>
            <button type="button" onClick={download} disabled={state.busy}
              className="mt-6 inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white disabled:bg-slate-400">
              {state.busy ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}Download my data</button>
          </div>)}
    </Shell>
  );
}
