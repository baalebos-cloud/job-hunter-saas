// Plans and pricing. Logged-out visitors see it inside the public site shell,
// members inside the portal (see App.jsx). Styled to match the light portal.
import { useState, useEffect } from 'react';
import axios from 'axios';
import { errorText } from '../lib/session';
import SEO from './SEO';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';

const PLANS = [
  {
    id:       'free',
    name:     'Free',
    price:    0,
    features: [
      '3 AI resume scans per month',
      'ATS score + keyword analysis',
      'Tailored PDF + Word download',
      'Global job feed access',
      'Application tracker',
    ],
    limits: ['No unlimited scans', 'No priority support'],
  },
  {
    id:       'pro',
    name:     'Pro',
    price:    19,
    label:    'Recommended for job seekers',
    features: [
      'Unlimited AI resume scans',
      'Full ATS score + keyword gap analysis',
      'AI-optimized PDF resume download',
      'Edit wording, length (1–2 pages) and layout before download',
      'Priority AI processing',
      'Resume history (last 30 scans)',
      'Email support',
    ],
    limits: [],
  },
  {
    id:       'enterprise',
    name:     'Enterprise',
    price:    49,
    features: [
      'Everything in Pro',
      'Team access (up to 10 seats)',
      'Bulk resume processing',
      'API access for integrations',
      'Dedicated Slack support',
      'Custom branding on PDF exports',
    ],
    limits: [],
  },
];

const Check = () => (
  <svg className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7" />
  </svg>
);

const Cross = () => (
  <svg className="w-4 h-4 text-slate-300 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
  </svg>
);

// Paid features being built. Subscribers receive each one automatically, at
// no extra cost, the moment it ships; until then it is marked here so nobody
// is told they already have it. Remove an entry when the feature goes live.
const COMING_SOON = new Set([]);

const FAQ = [
  ['Can I cancel anytime?', 'Yes. Cancel from the billing portal and you keep Pro access until the end of your billing period.'],
  ['What counts as a scan?', 'Each tailored resume that is successfully created counts as one scan. If tailoring fails, nothing is counted.'],
  ['Do unused scans roll over?', 'Free plan scans reset monthly and do not roll over. Pro and Enterprise have unlimited scans, so rollover does not apply.'],
  ['What payment methods are accepted?', 'All major credit and debit cards, processed securely by Stripe.'],
  ['Is there a refund policy?', <>Yes. The terms are in our <a href="/legal/refunds" className="font-semibold text-emerald-700 hover:underline">Refund Policy</a>.</>],
  ['Can I upgrade or downgrade?', 'Yes, at any time from the billing portal. Changes take effect immediately.'],
];

// A plan chosen while logged out, so the member can finish checkout after signing in.
const PENDING_KEY = 'pendingPlan';
const readPending = () => { try { return localStorage.getItem(PENDING_KEY) || ''; } catch { return ''; } };
const clearPending = () => { try { localStorage.removeItem(PENDING_KEY); } catch { /* storage unavailable */ } };

export default function PricingPage() {
  const [billing, setBilling]     = useState(null);
  const [loading, setLoading]     = useState(true);
  const [upgrading, setUpgrading] = useState('');
  const [error, setError]         = useState({ plan: '', text: '' });
  const [pending, setPending]     = useState(readPending);
  const token = localStorage.getItem('token');

  useEffect(() => {
    if (!token) { setLoading(false); return; }
    axios.get(`${API_BASE_URL}/billing/status`, {
      headers: { Authorization: `Bearer ${token}` }
    })
      .then(r => setBilling(r.data))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [token]);

  const lifetime = !!(billing?.lifetime || billing?.plan_exempt);
  // Owner/admin accounts are Enterprise for life, even against an older API that still reports the stored plan.
  // Logged-out visitors (and members whose status has not loaded) have no current plan.
  const currentPlan = !billing ? '' : lifetime ? 'enterprise' : (billing.plan || 'free');
  const pendingPlan = token && billing && pending && pending !== currentPlan && !lifetime
    && PLANS.some(p => p.id === pending && p.price > 0) ? PLANS.find(p => p.id === pending) : null;

  const handleUpgrade = async (planId) => {
    if (!token) {
      if (planId !== 'free') { try { localStorage.setItem(PENDING_KEY, planId); } catch { /* storage unavailable */ } }
      window.location.href = '/signup';
      return;
    }
    if (planId === 'free') return;
    setUpgrading(planId); setError({ plan: '', text: '' });
    try {
      const res = await axios.post(
        `${API_BASE_URL}/billing/checkout?plan=${planId}`,
        {},
        { headers: { Authorization: `Bearer ${token}` } }
      );
      clearPending();
      window.location.href = res.data.checkout_url;
    } catch (err) {
      setError({ plan: planId, text: errorText(err, 'Could not start checkout. Please try again.') });
    } finally {
      setUpgrading('');
    }
  };

  const handlePortal = async () => {
    if (!token) return;
    setError({ plan: '', text: '' });
    try {
      const res = await axios.post(
        `${API_BASE_URL}/billing/portal`,
        {},
        { headers: { Authorization: `Bearer ${token}` } }
      );
      window.location.href = res.data.portal_url;
    } catch {
      setError({ plan: 'portal', text: 'Could not open the billing portal. Please contact support.' });
    }
  };

  const buttonLabel = (plan, isCurrent) => {
    if (upgrading === plan.id) return 'Opening checkout…';
    if (isCurrent) return lifetime ? 'Your plan, for life' : 'Your plan';
    if (lifetime) return 'Included in your plan';
    if (!token) return plan.price === 0 ? 'Start free' : `Get ${plan.name}`;
    if (!billing) return loading ? 'Loading…' : `Upgrade to ${plan.name}`;
    const rank = { free: 0, pro: 1, enterprise: 2 };
    if (rank[plan.id] < rank[currentPlan]) return 'Change in billing portal';
    return `Upgrade to ${plan.name}`;
  };

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-10 sm:py-14" style={{ fontFamily: "'Inter', sans-serif" }}>
      <SEO path="/pricing" />

      <div className="text-center max-w-2xl mx-auto">
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-slate-900">Plans and pricing</h1>
        <p className="mt-3 text-slate-600">
          Start free. Upgrade when you need unlimited tailored resumes, priority processing or team features. Cancel anytime.
        </p>

        {billing && (
          <div className="mt-6 inline-flex flex-wrap items-center justify-center gap-x-3 gap-y-1 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm">
            <span className="text-slate-600">Current plan: <b className="font-semibold text-slate-900">{lifetime ? 'Enterprise' : billing.plan_name}</b></span>
            {billing.scans_limit !== -1
              ? <span className="text-slate-500">{billing.scans_this_month}/{billing.scans_limit} scans used this month</span>
              : <span className="text-emerald-700 font-medium">Unlimited scans</span>}
            {lifetime && <span className="text-slate-500">Lifetime, never billed</span>}
            {billing.complimentary && (
              <span className="text-slate-500">Complimentary until {new Date(billing.complimentary.expires_at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}</span>
            )}
            {billing.is_pro && !lifetime && (billing.paid_plan || billing.plan) !== 'free' && !billing.via_team && (
              <button onClick={handlePortal} className="font-semibold text-emerald-700 hover:underline">Manage billing</button>
            )}
          </div>
        )}
        {error.plan === 'portal' && <p role="alert" className="mt-3 text-sm text-rose-600">{error.text}</p>}
      </div>

      {pendingPlan && (
        <div className="mt-8 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p className="text-sm text-emerald-900">You chose <b>{pendingPlan.name}</b> before signing in. Continue to checkout when you are ready.</p>
          <div className="flex gap-2 shrink-0">
            <button onClick={() => { clearPending(); setPending(''); }} className="rounded-lg px-3 py-2 text-sm font-semibold text-emerald-900 hover:bg-emerald-100">Not now</button>
            <button onClick={() => handleUpgrade(pendingPlan.id)} disabled={upgrading === pendingPlan.id}
              className="rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold px-4 py-2 disabled:opacity-60">
              {upgrading === pendingPlan.id ? 'Opening checkout…' : `Continue to ${pendingPlan.name} checkout`}
            </button>
          </div>
        </div>
      )}

      <div className="mt-10 grid grid-cols-1 md:grid-cols-3 gap-5 items-stretch">
        {PLANS.map((plan) => {
          const isCurrent = currentPlan === plan.id;
          const featured  = plan.id === 'pro';
          const disabled  = isCurrent || lifetime || upgrading === plan.id || (token && !billing && loading);
          return (
            <section key={plan.id} aria-label={`${plan.name} plan`}
              className={`relative flex flex-col rounded-2xl bg-white p-6 sm:p-7 border ${featured ? 'border-emerald-500 ring-1 ring-emerald-500' : 'border-slate-200'}`}>
              <div className="flex flex-wrap items-center justify-between gap-2 min-h-[28px]">
                <h2 className="text-lg font-semibold text-slate-900">{plan.name}</h2>
                {isCurrent
                  ? <span className="whitespace-nowrap rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">Your plan</span>
                  : plan.label && <span className="whitespace-nowrap rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">{plan.label}</span>}
              </div>
              <p className="mt-4 flex items-baseline gap-1 md:min-h-[44px]">
                <span className="text-4xl font-bold tracking-tight text-slate-900">${plan.price}</span>
                <span className="text-sm text-slate-500">{plan.price > 0 ? '/month' : 'forever'}</span>
              </p>

              <ul className="mt-6 space-y-3 flex-1">
                {plan.features.map((f) => (
                  <li key={f} className="flex items-start gap-2.5 text-sm text-slate-700">
                    <Check />
                    <span>
                      {f}
                      {COMING_SOON.has(f) && (
                        <span className="ml-2 inline-block whitespace-nowrap align-middle text-[11px] font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-full px-2 py-0.5">Coming soon</span>
                      )}
                    </span>
                  </li>
                ))}
                {plan.limits.map((l) => (
                  <li key={l} className="flex items-start gap-2.5 text-sm text-slate-400"><Cross /><span>{l}</span></li>
                ))}
              </ul>

              <button
                onClick={() => handleUpgrade(plan.id)}
                disabled={disabled}
                className={`mt-7 w-full rounded-xl py-3 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${
                  isCurrent || lifetime
                    ? 'bg-slate-100 text-slate-500'
                    : featured
                    ? 'bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-60'
                    : 'bg-slate-900 hover:bg-slate-800 text-white disabled:opacity-60'
                }`}>
                {buttonLabel(plan, isCurrent)}
              </button>
              {error.plan === plan.id && <p role="alert" className="mt-2 text-sm text-rose-600">{error.text}</p>}
            </section>
          );
        })}
      </div>

      {billing && billing.plan === 'free' && !lifetime && billing.scans_limit !== -1 && billing.scans_this_month >= 1 && (
        <div className={`mt-6 rounded-2xl border p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
          billing.scans_this_month >= billing.scans_limit ? 'bg-rose-50 border-rose-200' : 'bg-amber-50 border-amber-200'
        }`}>
          <div>
            <p className={`font-semibold ${billing.scans_this_month >= billing.scans_limit ? 'text-rose-800' : 'text-amber-900'}`}>
              {billing.scans_this_month >= billing.scans_limit
                ? 'You have used all your free scans this month'
                : `${billing.scans_left} free scan${billing.scans_left !== 1 ? 's' : ''} left this month`}
            </p>
            <p className="text-sm text-slate-600 mt-0.5">Pro gives you unlimited tailored resumes for $19/month.</p>
          </div>
          <button onClick={() => handleUpgrade('pro')} disabled={upgrading === 'pro'}
            className="shrink-0 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold px-5 py-2.5 disabled:opacity-60">
            Upgrade to Pro
          </button>
        </div>
      )}

      <div className="mt-16">
        <h2 className="text-2xl font-bold tracking-tight text-slate-900 text-center">Frequently asked questions</h2>
        <dl className="mt-8 grid grid-cols-1 md:grid-cols-2 gap-4 max-w-4xl mx-auto">
          {FAQ.map(([q, a]) => (
            <div key={q} className="rounded-2xl border border-slate-200 bg-white p-5">
              <dt className="font-semibold text-slate-900 text-sm">{q}</dt>
              <dd className="mt-1.5 text-sm text-slate-600 leading-relaxed">{a}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
