/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// The offer an employer sent: pay, start date and respond-by date, with Accept / Decline.
import { useState } from 'react';
import axios from 'axios';
import { CheckCircle2, Gift, XCircle } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const CLOSED = {
  accepted: ['You accepted this offer.', 'border-emerald-200 bg-emerald-50/70'],
  declined: ['You declined this offer.', 'border-slate-200 bg-slate-50'],
  expired: ['This offer expired without an answer.', 'border-slate-200 bg-slate-50'],
  withdrawn: ['The employer withdrew this offer.', 'border-slate-200 bg-slate-50'],
};

export default function OfferCard({ offer, token, onAnswered }) {
  const [mode, setMode] = useState(null);          // null | accept | decline
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const closed = CLOSED[offer.status];

  const answer = async decision => {
    setBusy(true); setError('');
    try {
      const r = await axios.post(`${API}/dashboard/offers/${offer.id}/respond`, { decision, note: decision === 'decline' ? note : null },
        { headers: { Authorization: `Bearer ${token}` } });
      onAnswered?.(r.data.offer, r.data.status);
      setMode(null);
    } catch (err) { setError(errorText(err, 'Your answer could not be saved. Please try again.')); }
    finally { setBusy(false); }
  };

  return (
    <div className={`mt-4 rounded-xl border p-4 text-sm ${closed ? closed[1] : 'border-amber-200 bg-amber-50/60'}`}>
      <p className="flex items-center gap-2 font-medium text-slate-900"><Gift size={16} className="text-amber-700" />
        {offer.status === 'withdrawn' ? 'Offer withdrawn' : `Job offer: ${offer.title}`}</p>
      {offer.status !== 'withdrawn' && (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-slate-700">
          <dt className="text-slate-500">Pay</dt><dd className="font-medium text-slate-900">{offer.pay}</dd>
          <dt className="text-slate-500">Start date</dt><dd>{offer.start_text}</dd>
          <dt className="text-slate-500">Respond by</dt><dd>{offer.expires_text} (end of day UTC)</dd>
        </dl>)}
      {offer.message && <p className="mt-3 whitespace-pre-line text-slate-600">{offer.message}</p>}
      {closed && <p className="mt-3 text-slate-600">{closed[0]}</p>}
      {offer.can_respond && !mode && (
        <div className="mt-4 flex flex-wrap gap-2">
          <button onClick={() => setMode('accept')} className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 font-medium text-white hover:bg-emerald-800">
            <CheckCircle2 size={16} /> Accept offer</button>
          <button onClick={() => setMode('decline')} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2 font-medium text-slate-700 hover:bg-slate-50">
            <XCircle size={16} /> Decline</button>
        </div>)}
      {mode === 'accept' && (
        <div className="mt-4 rounded-xl border border-emerald-200 bg-white p-3">
          <p className="text-slate-700">Accept this offer? The employer is told straight away. Anything still to agree, such as the contract, is between you and the employer.</p>
          <div className="mt-3 flex gap-2">
            <button disabled={busy} onClick={() => answer('accept')} className="rounded-xl bg-emerald-700 px-4 py-2 font-medium text-white disabled:opacity-60">{busy ? 'Saving…' : 'Yes, accept'}</button>
            <button disabled={busy} onClick={() => setMode(null)} className="rounded-xl px-4 py-2 text-slate-600 hover:bg-slate-100">Back</button>
          </div>
        </div>)}
      {mode === 'decline' && (
        <div className="mt-4 rounded-xl border border-slate-200 bg-white p-3">
          <label className="block text-slate-700">A note for the employer <span className="text-slate-400">(optional)</span>
            <textarea rows={2} maxLength={1000} value={note} onChange={e => setNote(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 outline-none focus:border-emerald-600" /></label>
          <div className="mt-3 flex gap-2">
            <button disabled={busy} onClick={() => answer('decline')} className="rounded-xl bg-slate-800 px-4 py-2 font-medium text-white disabled:opacity-60">{busy ? 'Saving…' : 'Decline offer'}</button>
            <button disabled={busy} onClick={() => setMode(null)} className="rounded-xl px-4 py-2 text-slate-600 hover:bg-slate-100">Back</button>
          </div>
        </div>)}
      {error && <p role="alert" className="mt-2 text-rose-700">{error}</p>}
    </div>
  );
}
