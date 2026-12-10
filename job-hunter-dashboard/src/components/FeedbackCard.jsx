import { useEffect, useState } from 'react';
import axios from 'axios';
import { Star } from 'lucide-react';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const LABELS = { 1: 'Poor', 2: 'Fair', 3: 'Good', 4: 'Very good', 5: 'Excellent' };

// Optional monthly rating (M5). Shown only while the account has not rated this month.
// Staff see the ratings as totals, and comments without names.
export default function FeedbackCard() {
  const [open, setOpen] = useState(false);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState('');
  const [state, setState] = useState('idle'); // idle | sending | done
  const [error, setError] = useState('');
  const config = { headers: { Authorization: `Bearer ${localStorage.getItem('token')}` } };

  useEffect(() => {
    axios.get(`${API}/feedback`, config).then(r => setOpen(Boolean(r.data?.can_give))).catch(() => setOpen(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);

  const send = async (e) => {
    e.preventDefault();
    if (!rating) return;
    setState('sending'); setError('');
    try {
      await axios.post(`${API}/feedback`, { rating, comment: comment.trim() || null }, config);
      setState('done');
    } catch (err) {
      setState('idle');
      setError(err?.response?.data?.detail && typeof err.response.data.detail === 'string'
        ? err.response.data.detail : 'Your feedback could not be sent. Please try again.');
    }
  };

  if (!open) return null;
  if (state === 'done') {
    return (
      <section className="bg-white rounded-2xl p-6 border border-slate-200">
        <h3 className="font-semibold">Thank you</h3>
        <p className="text-sm text-slate-600 mt-2">Your feedback helps us improve Baalebos. You can rate us again next month.</p>
      </section>);
  }
  return (
    <form onSubmit={send} className="bg-white rounded-2xl p-6 border border-slate-200">
      <h3 className="font-semibold">How is Baalebos working for you?</h3>
      <p className="text-sm text-slate-600 mt-1">Optional, once a month. Our team sees the rating and comment without your name.</p>
      <div className="flex items-center gap-1 mt-4" role="radiogroup" aria-label="Rating from 1 to 5">
        {[1, 2, 3, 4, 5].map(n => (
          <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} – ${LABELS[n]}`} onClick={() => setRating(n)}
            className="p-1 rounded-md hover:bg-amber-50 focus:outline-none focus:ring-2 focus:ring-amber-400/50">
            <Star size={24} className={n <= rating ? 'text-amber-500 fill-amber-400' : 'text-slate-300'} />
          </button>))}
        {rating > 0 && <span className="ml-2 text-sm text-slate-600">{LABELS[rating]}</span>}
      </div>
      <textarea value={comment} onChange={e => setComment(e.target.value)} maxLength={1000} rows={3}
        placeholder="Anything we should improve? (optional — please don't include personal details)"
        className="mt-3 w-full text-sm border border-slate-200 rounded-xl px-3 py-2 focus:outline-none focus:ring-2 focus:ring-emerald-500/40" />
      {error && <p className="text-sm text-rose-600 mt-2">{error}</p>}
      <button type="submit" disabled={!rating || state === 'sending'}
        className="mt-3 inline-flex items-center rounded-xl bg-slate-900 text-white text-sm font-medium px-4 py-2 disabled:opacity-50">
        {state === 'sending' ? 'Sending…' : 'Send feedback'}
      </button>
    </form>
  );
}
