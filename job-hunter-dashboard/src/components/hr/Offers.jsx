/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Offers in the employer portal: the chip on each applicant, the offer history with its
// actions (send, approve, send back, withdraw, new version), the offer form, and the
// company's approval setting. Only the candidate accepts or declines.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { CheckCircle2, Gift, Send, ShieldCheck, Undo2, X } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const inputCls = 'mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-emerald-600 focus:ring-4 focus:ring-emerald-600/10';
const PERIODS = [['year', 'per year'], ['month', 'per month'], ['week', 'per week'], ['day', 'per day'], ['hour', 'per hour']];
const CURRENCIES = ['USD', 'EUR', 'GBP', 'NGN', 'GHS', 'KES', 'ZAR', 'EGP', 'MAD', 'INR', 'AED', 'SAR', 'CAD', 'AUD', 'SGD', 'JPY', 'CNY', 'BRL', 'MXN'];
const TONE = {
  draft: 'bg-slate-100 text-slate-700', awaiting_approval: 'bg-amber-50 text-amber-800', sent: 'bg-sky-50 text-sky-800',
  accepted: 'bg-emerald-50 text-emerald-800', declined: 'bg-rose-50 text-rose-700', expired: 'bg-slate-100 text-slate-600',
  withdrawn: 'bg-slate-100 text-slate-600', revised: 'bg-slate-100 text-slate-500',
};
const isoDay = d => d.toISOString().slice(0, 10);
const addDays = n => { const d = new Date(); d.setDate(d.getDate() + n); return isoDay(d); };

export function OfferChip({ offer }) {
  if (!offer) return null;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${TONE[offer.status] || TONE.draft}`}>
      <Gift size={12} />Offer{offer.version > 1 ? ` v${offer.version}` : ''}: {offer.label}
    </span>
  );
}

export function OfferDialog({ app, job, base, editing, onClose, onDone }) {
  const from = editing || base;
  const [form, setForm] = useState(() => ({
    title: from?.title || job?.title || '',
    pay_amount: from?.pay_amount ? String(Number(from.pay_amount)) : '',
    currency: from?.currency || 'USD',
    pay_period: from?.pay_period || 'year',
    start_date: editing?.start_date || addDays(30),
    expires_on: editing?.expires_on || addDays(7),
    message: from?.message || '',
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = patch => setForm(f => ({ ...f, ...patch }));
  useEffect(() => {
    const close = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);

  const save = async () => {
    setBusy(true); setError('');
    try {
      const r = editing
        ? await axios.patch(`${API}/hr/offers/${editing.id}`, form, { headers: h() })
        : await axios.post(`${API}/hr/applications/${app.application_id}/offers`, form, { headers: h() });
      onDone(r.data, editing ? 'Draft saved.' : `Draft offer saved for ${app.applicant_name}. Nothing has been sent yet.`);
    } catch (err) { setError(errorText(err, 'The offer could not be saved.')); setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/50 backdrop-blur-sm p-4 flex items-center justify-center">
      <section role="dialog" aria-modal="true" aria-labelledby="offer-title" className="bg-white rounded-2xl w-full max-w-lg max-h-[92vh] flex flex-col shadow-2xl">
        <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-slate-200">
          <div>
            <h2 id="offer-title" className="font-semibold text-slate-900 flex items-center gap-2"><Gift size={18} className="text-emerald-700" />
              {editing ? 'Edit draft offer' : base ? 'New version of the offer' : 'Make an offer'}</h2>
            <p className="text-sm text-slate-500">{app.applicant_name} · {job?.title}</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X size={18} /></button>
        </div>
        <div className="p-6 overflow-y-auto space-y-4">
          <label className="block text-sm font-medium text-slate-700">Job title
            <input className={inputCls} value={form.title} maxLength={200} onChange={e => set({ title: e.target.value })} /></label>
          <div className="grid grid-cols-[1fr_6.5rem_8.5rem] gap-2">
            <label className="block text-sm font-medium text-slate-700">Pay
              <input className={inputCls} inputMode="decimal" value={form.pay_amount} placeholder="85000" onChange={e => set({ pay_amount: e.target.value })} /></label>
            <label className="block text-sm font-medium text-slate-700">Currency
              <select className={inputCls} value={form.currency} onChange={e => set({ currency: e.target.value })}>
                {(CURRENCIES.includes(form.currency) ? CURRENCIES : [form.currency, ...CURRENCIES]).map(c => <option key={c}>{c}</option>)}
              </select></label>
            <label className="block text-sm font-medium text-slate-700">Period
              <select className={inputCls} value={form.pay_period} onChange={e => set({ pay_period: e.target.value })}>
                {PERIODS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select></label>
          </div>
          <div className="grid sm:grid-cols-2 gap-3">
            <label className="block text-sm font-medium text-slate-700">Start date
              <input type="date" className={inputCls} value={form.start_date} min={isoDay(new Date())} onChange={e => set({ start_date: e.target.value })} /></label>
            <label className="block text-sm font-medium text-slate-700">Respond by
              <input type="date" className={inputCls} value={form.expires_on} min={isoDay(new Date())} max={form.start_date || undefined}
                onChange={e => set({ expires_on: e.target.value })} />
              <span className="mt-1 block text-xs font-normal text-slate-500">The offer expires at the end of this day (UTC).</span></label>
          </div>
          <label className="block text-sm font-medium text-slate-700">Message to the candidate <span className="font-normal text-slate-400">(optional)</span>
            <textarea rows={4} className={inputCls} value={form.message} maxLength={5000} onChange={e => set({ message: e.target.value })}
              placeholder="Benefits, working arrangements, what happens after they accept" /></label>
          <p className="text-xs text-slate-500">This saves a draft. You send it from the applicant&apos;s offer section, and every version is kept.</p>
        </div>
        <div className="px-6 py-4 border-t border-slate-200 flex flex-wrap items-center justify-end gap-3">
          {error && <p role="alert" className="mr-auto text-sm text-rose-700">{error}</p>}
          <button onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-100">Cancel</button>
          <button onClick={save} disabled={busy} className="rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium px-5 py-2.5 disabled:opacity-60">
            {busy ? 'Saving…' : 'Save draft'}</button>
        </div>
      </section>
    </div>
  );
}

function Row({ label, children }) {
  return <><dt className="text-slate-500">{label}</dt><dd className="text-slate-800">{children}</dd></>;
}

export function OffersPanel({ app, job, onNotice, onChange, reloadKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(null);
  const [dialog, setDialog] = useState(null);         // { editing? , base? }
  const [showOld, setShowOld] = useState(false);

  const load = () => axios.get(`${API}/hr/applications/${app.application_id}/offers`, { headers: h() })
    .then(r => setData(r.data)).catch(err => setError(errorText(err, 'Offers could not be loaded.')));
  useEffect(() => { load(); }, [app.application_id, reloadKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (offer, action, confirmText) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(`${offer.id}:${action}`); setError('');
    try {
      const r = await axios.post(`${API}/hr/offers/${offer.id}/${action}`, null, { headers: h() });
      onNotice?.(r.data.message); await load(); onChange?.();
    } catch (err) { setError(errorText(err, 'That did not work. Please try again.')); }
    finally { setBusy(null); }
  };

  if (!data) return error ? <p className="mt-3 text-sm text-rose-700">{error}</p> : null;
  const [latest, ...older] = data.offers;
  const canMake = data.can_make;
  const accepted = data.offers.some(o => o.status === 'accepted');
  const hasDraft = data.offers.some(o => ['draft', 'awaiting_approval'].includes(o.status));
  const declined = app.status === 'rejected';
  if (!latest && !canMake) return null;

  const card = offer => (
    <div key={offer.id} className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-900">Version {offer.version}</span>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${TONE[offer.status] || TONE.draft}`}>{offer.status_label}</span>
        <span className="ml-auto text-xs text-slate-400">Created {new Date(offer.created_at).toLocaleDateString()}{offer.created_by ? ` by ${offer.created_by}` : ''}</span>
      </div>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <Row label="Role">{offer.title}</Row>
        <Row label="Pay">{offer.pay}</Row>
        <Row label="Start date">{new Date(`${offer.start_date}T00:00:00`).toLocaleDateString()}</Row>
        <Row label="Respond by">{new Date(`${offer.expires_on}T00:00:00`).toLocaleDateString()} (end of day UTC)</Row>
        {offer.submitted_by && offer.status === 'awaiting_approval' && <Row label="Submitted by">{offer.submitted_by}</Row>}
        {offer.approved_by && <Row label="Approved by">{offer.approved_by}</Row>}
        {offer.sent_at && <Row label="Sent">{new Date(offer.sent_at).toLocaleString()}{offer.sent_by ? ` by ${offer.sent_by}` : ''}</Row>}
        {offer.responded_at && <Row label="Answered">{new Date(offer.responded_at).toLocaleString()}</Row>}
      </dl>
      {offer.message && <p className="mt-2 whitespace-pre-line text-slate-600">{offer.message}</p>}
      {offer.response_note && <p className="mt-2 rounded-lg bg-slate-50 p-2 text-slate-700">Candidate&apos;s note: {offer.response_note}</p>}
      {canMake && offer.is_open && (
        <div className="mt-3 flex flex-wrap gap-2">
          {offer.status === 'draft' && <>
            <button disabled={busy || declined} onClick={() => act(offer, 'send', `Send this offer to ${app.applicant_name}?`)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60">
              <Send size={14} />{data.approval_required && !data.can_approve ? 'Submit for approval' : 'Send to candidate'}</button>
            <button disabled={busy} onClick={() => setDialog({ editing: offer })} className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Edit</button>
          </>}
          {offer.status === 'awaiting_approval' && data.can_approve && <>
            <button disabled={busy} onClick={() => act(offer, 'approve', `Approve and send this offer to ${app.applicant_name}?`)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60">
              <ShieldCheck size={14} />Approve and send</button>
            <button disabled={busy} onClick={() => act(offer, 'return')} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
              <Undo2 size={14} />Send back as draft</button>
          </>}
          <button disabled={busy} onClick={() => act(offer, 'withdraw', offer.status === 'sent'
            ? `Withdraw this offer? ${app.applicant_name} will be emailed that it was withdrawn.` : 'Withdraw this draft?')}
            className="rounded-xl px-3 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50">Withdraw</button>
        </div>)}
    </div>
  );

  return (
    <div className="mt-4 rounded-2xl border border-amber-100 bg-amber-50/40 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-semibold text-slate-900 flex items-center gap-2"><Gift size={16} className="text-amber-700" />Offer</h4>
        {accepted && <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-800"><CheckCircle2 size={12} />Accepted: Hired</span>}
        {canMake && !accepted && !hasDraft && !declined && (
          <button onClick={() => setDialog({ base: latest })} className="ml-auto rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
            {latest ? 'Make a new version' : 'Make an offer'}</button>)}
      </div>
      {data.approval_required && canMake && !data.can_approve && <p className="mt-1 text-xs text-slate-500">Your company requires an admin to approve offers before they are sent.</p>}
      {!latest && <p className="mt-2 text-sm text-slate-500">No offer yet.</p>}
      <div className="mt-3 space-y-2">
        {latest && card(latest)}
        {older.length > 0 && (
          <button onClick={() => setShowOld(v => !v)} className="text-sm font-medium text-emerald-700 hover:text-emerald-800">
            {showOld ? 'Hide earlier versions' : `Show ${older.length} earlier version${older.length === 1 ? '' : 's'}`}</button>)}
        {showOld && older.map(card)}
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-rose-700">{error}</p>}
      {dialog && (
        <OfferDialog app={app} job={job} base={dialog.base} editing={dialog.editing} onClose={() => setDialog(null)}
          onDone={(_o, msg) => { setDialog(null); onNotice?.(msg); load(); onChange?.(); }} />)}
    </div>
  );
}

export function OfferSettings({ initial, onNotice }) {
  const [on, setOn] = useState(Boolean(initial));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { setOn(Boolean(initial)); }, [initial]);
  const toggle = async () => {
    setBusy(true); setError('');
    try {
      const r = await axios.put(`${API}/hr/company/offer-settings`, { approval_required: !on }, { headers: h() });
      setOn(r.data.approval_required);
      onNotice?.(r.data.approval_required ? 'Offers from recruiters now need an admin’s approval.' : 'Offers no longer need approval.');
    } catch (err) { setError(errorText(err, 'The setting could not be saved.')); }
    finally { setBusy(false); }
  };
  return (
    <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6" aria-labelledby="offer-settings-title">
      <h3 id="offer-settings-title" className="font-semibold text-slate-900 flex items-center gap-2"><ShieldCheck size={18} className="text-emerald-700" />Offer approval</h3>
      <p className="mt-1 text-sm text-slate-500">When this is on, an offer a recruiter drafts waits for an admin to approve it before the candidate gets it. Offers an admin sends go straight out.</p>
      <label className="mt-4 inline-flex items-center gap-3 text-sm font-medium text-slate-800">
        <button type="button" role="switch" aria-checked={on} disabled={busy} onClick={toggle}
          className={`relative h-6 w-11 rounded-full transition ${on ? 'bg-emerald-600' : 'bg-slate-300'} disabled:opacity-60`}>
          <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${on ? 'left-[1.375rem]' : 'left-0.5'}`} />
        </button>
        Require an admin&apos;s approval for offers</label>
      {error && <p role="alert" className="mt-2 text-sm text-rose-700">{error}</p>}
    </section>
  );
}
