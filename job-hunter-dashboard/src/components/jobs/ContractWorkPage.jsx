import { useEffect, useState } from 'react';
import axios from 'axios';
import { Link } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, Check, EyeOff, Globe2, Sparkles } from 'lucide-react';

// Contract & hourly work: outside platforms with remote contract or hourly work.
// We link out and never copy their listings. The server only returns platforms an
// admin has verified and made live, and only while the hub is switched on (admins
// can preview it while it is off).
const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const auth = () => (localStorage.getItem('token') ? { Authorization: `Bearer ${localStorage.getItem('token')}` } : {});
const PAY = { hourly: 'Paid hourly', per_project: 'Paid per project', contract: 'Fixed-term contract', varies: 'Pay varies' };
const initials = (name) => name.split(/\s+/).map(w => w[0]).join('').slice(0, 2);

// Counts the click (no personal data); never blocks the link.
const countClick = (platform) => { axios.post(`${API}/track/contract-click`, { platform }).catch(() => {}); };

export default function ContractWorkPage() {
  const [state, setState] = useState({ loading: true });
  useEffect(() => {
    axios.get(`${API}/contract-work`, { headers: auth() })
      .then(({ data }) => setState({ data }))
      .catch(err => setState({ missing: err?.response?.status === 404, failed: err?.response?.status !== 404 }));
  }, []);

  if (state.loading) return <p className="text-sm text-slate-500">Loading…</p>;
  if (state.missing) {
    return (
      <div className="max-w-xl mx-auto text-center py-16">
        <h1 className="text-xl font-semibold text-slate-900">This page isn&apos;t available</h1>
        <p className="mt-2 text-sm text-slate-600">You can still browse every job on the Jobs page.</p>
        <Link to="/jobs" className="mt-4 inline-block text-sm font-semibold text-emerald-700 hover:underline">Go to Jobs</Link>
      </div>);
  }
  if (state.failed) return <p role="alert" className="text-sm text-rose-700 bg-rose-50 rounded-xl p-4">Could not load this page. Please try again.</p>;

  const { platforms, preview } = state.data;
  return (
    <div className="max-w-5xl mx-auto">
      <Link to="/jobs" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft size={15} />Jobs</Link>
      {preview && (
        <div role="status" className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <EyeOff size={16} className="mt-0.5 shrink-0" />
          <span><b>Hidden from members.</b> You&apos;re seeing an admin preview. Members can&apos;t open this page until the hub is
            switched on in the console (Contract work hub). Only verified, live platforms are shown here.</span>
        </div>)}
      <header className="mt-4">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 flex items-center gap-2"><Globe2 size={22} className="text-emerald-600" />Contract &amp; hourly work</h1>
        <p className="mt-1 text-sm text-slate-600 max-w-3xl">Remote, flexible work on outside platforms. You apply on each platform&apos;s own
          site; their terms, pay and checks apply. Baalebos doesn&apos;t employ you there or guarantee work.</p>
      </header>

      {platforms.length ? (
        <ul className="mt-5 grid gap-4 md:grid-cols-2">
          {platforms.map(p => (
            <li key={p.slug} className="flex flex-col rounded-2xl border border-slate-200 bg-white p-5">
              <div className="flex items-start gap-3">
                <div className="w-11 h-11 shrink-0 rounded-xl bg-slate-900 text-white grid place-items-center font-bold tracking-tight">{initials(p.name)}</div>
                <div className="min-w-0">
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-violet-700 bg-violet-100 rounded-full px-2 py-0.5">
                    <Sparkles size={11} />{p.label}</span>
                  <h2 className="mt-1 font-semibold text-slate-900">{p.headline}</h2>
                </div>
              </div>
              <p className="mt-3 text-sm text-slate-600">{p.description}</p>
              <ul className="mt-3 flex flex-wrap gap-2 text-xs text-slate-700">
                {[...new Set([...p.facts, PAY[p.pay_type]])].filter(Boolean).map(f => (
                  <li key={f} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1"><Check size={12} className="text-emerald-600" />{f}</li>))}
              </ul>
              <div className="mt-auto pt-4">
                <a href={p.url} target="_blank" rel={`noopener noreferrer${p.is_referral ? ' sponsored' : ''}`} onClick={() => countClick(p.slug)}
                  className="inline-flex items-center gap-1.5 text-sm font-semibold rounded-xl px-4 py-2.5 bg-slate-900 text-white hover:bg-slate-800">
                  Browse {p.name} roles<ArrowUpRight size={16} /></a>
                <p className="mt-2 text-[11px] text-slate-400">Opens {p.name}.{p.is_referral ? ' Referral link: Baalebos may earn a reward.' : ''}{p.disclaimer ? ` ${p.disclaimer}` : ''}</p>
              </div>
            </li>))}
        </ul>
      ) : <p className="mt-6 rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">No platforms to show right now. Check back soon.</p>}
    </div>
  );
}

// Link for the Jobs page: shown only when the hub is open to this account.
export function ContractWorkLink() {
  const [info, setInfo] = useState(null);
  useEffect(() => {
    axios.get(`${API}/contract-work`, { headers: auth() }).then(({ data }) => setInfo(data)).catch(() => {});
  }, []);
  if (!info?.platforms?.length) return null;
  return (
    <Link to="/contract-work" className="mt-4 flex flex-wrap items-center gap-2 rounded-2xl border border-emerald-200 bg-emerald-50/60 px-4 py-3 text-sm text-emerald-900 hover:bg-emerald-50">
      <Globe2 size={16} className="text-emerald-700" />
      <span><b>Contract &amp; hourly work</b> · remote, flexible projects on outside platforms</span>
      {info.preview && <span className="text-[11px] font-semibold uppercase tracking-wider text-amber-800 bg-amber-100 rounded-full px-2 py-0.5">Hidden from members</span>}
      <ArrowUpRight size={15} className="ml-auto" />
    </Link>
  );
}
