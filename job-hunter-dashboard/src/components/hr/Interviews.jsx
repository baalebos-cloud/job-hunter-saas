/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Interviews and scorecards: the per-applicant panel, the scorecard form and "My interviews".
// Other people's scorecards stay hidden until you submit your own (Admins and Recruiters see all).
import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { CalendarClock, ClipboardCheck, EyeOff, Loader2, MapPin, Phone, Video } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const RECS = [['strong_no', 'Strong no'], ['no', 'No'], ['yes', 'Yes'], ['strong_yes', 'Strong yes']];
const REC_TONE = { strong_no: 'bg-rose-100 text-rose-800', no: 'bg-rose-50 text-rose-700', yes: 'bg-emerald-50 text-emerald-700', strong_yes: 'bg-emerald-100 text-emerald-800' };
const RATING = { 1: 'Poor', 2: 'Mixed', 3: 'Good', 4: 'Excellent' };
const PLACE_ICON = { video: Video, phone: Phone, onsite: MapPin };

/** "Scorecards 2/3 · 3.2 avg · 2 yes" or "1 of 2 in · hidden". */
export function ScorecardChip({ summary }) {
  if (!summary || (!summary.submitted && !summary.expected)) return null;
  const count = `${summary.submitted}/${Math.max(summary.expected, summary.submitted)}`;
  if (summary.hidden) {
    return <span title="Submit your own scorecard to see the others" className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600"><EyeOff size={12} />Scorecards {count}</span>;
  }
  const yes = (summary.recommendations?.yes || 0) + (summary.recommendations?.strong_yes || 0);
  const no = (summary.recommendations?.no || 0) + (summary.recommendations?.strong_no || 0);
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
      <ClipboardCheck size={12} />Scorecards {count}{summary.average != null ? ` · ${summary.average} avg` : ''}{summary.submitted ? ` · ${yes} yes, ${no} no` : ''}
    </span>
  );
}

export function NextInterview({ item }) {
  if (!item) return null;
  const Icon = PLACE_ICON[item.location_kind] || CalendarClock;
  return <p className="mt-2 flex items-start gap-1.5 text-xs text-indigo-700"><Icon size={13} className="mt-px shrink-0" /><span>Next: {item.stage} · {item.when}</span></p>;
}

function Card({ card, labels }) {
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-slate-900">{card.name}</span>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${REC_TONE[card.recommendation]}`}>{labels?.[card.recommendation] || card.recommendation}</span>
        <span className="ml-auto text-xs text-slate-400">{new Date(card.submitted_at).toLocaleDateString()}</span>
      </div>
      <ul className="mt-2 grid sm:grid-cols-2 gap-x-4 gap-y-1 text-sm">
        {(card.criteria || []).map(c => (
          <li key={c.id} className="flex justify-between gap-2"><span className="text-slate-600">{c.label}</span>
            <span className="font-medium text-slate-900">{card.ratings?.[c.id] ?? '–'}<span className="text-xs font-normal text-slate-400"> {RATING[card.ratings?.[c.id]] || ''}</span></span></li>))}
      </ul>
      {card.notes && <p className="mt-2 whitespace-pre-line text-sm text-slate-700">{card.notes}</p>}
    </div>
  );
}

/** Interviews of one applicant, with scorecards when this person may read them. */
export function InterviewsPanel({ applicationId, canMove, onChange, onReschedule, onNotice, reloadKey }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => axios.get(`${API}/hr/applications/${applicationId}/interviews`, { headers: h() })
    .then(r => setData(r.data)).catch(() => setData({ interviews: [] })), [applicationId]);
  useEffect(() => { load(); }, [load, reloadKey]);
  if (!data) return <div className="mt-3 flex justify-center py-3"><Loader2 size={18} className="animate-spin text-slate-400" /></div>;
  if (!data.interviews.length) return null;
  const cancel = async (item) => {
    if (!window.confirm(`Cancel the ${item.stage} on ${item.when}? The candidate and the panel are emailed.`)) return;
    setBusy(true);
    try {
      await axios.post(`${API}/hr/interviews/${item.id}/cancel`, {}, { headers: h() });
      onNotice?.({ type: 'success', text: 'Interview cancelled. The candidate and the panel were told.' });
      await load(); onChange?.();
    } catch (err) { onNotice?.({ type: 'error', text: errorText(err, 'The interview could not be cancelled.') }); } finally { setBusy(false); }
  };
  return (
    <div className="mt-3 rounded-xl border border-slate-200 p-4">
      <p className="text-sm font-medium text-slate-800">Interviews</p>
      <ul className="mt-2 space-y-3">
        {data.interviews.map(item => {
          const Icon = PLACE_ICON[item.location_kind] || CalendarClock;
          return (
            <li key={item.id} className={item.status === 'cancelled' ? 'opacity-60' : ''}>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Icon size={15} className="text-slate-500" />
                <span className="font-medium text-slate-900">{item.stage}</span>
                <span className="text-slate-600">{item.when}</span>
                {item.status === 'cancelled' && <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">Cancelled</span>}
                {canMove && item.status === 'scheduled' && (
                  <span className="ml-auto flex gap-3">
                    <button type="button" onClick={() => onReschedule(item)} className="text-sm font-medium text-emerald-700 hover:underline">Change</button>
                    <button type="button" disabled={busy} onClick={() => cancel(item)} className="text-sm font-medium text-rose-700 hover:underline disabled:opacity-50">Cancel</button>
                  </span>)}
              </div>
              <p className="mt-0.5 text-xs text-slate-500">With {item.panel.map(p => p.name).join(', ')} · {item.scorecards_submitted} of {item.panel.length} scorecard{item.panel.length === 1 ? '' : 's'} in</p>
              {item.scorecards.length > 0 && <div className="mt-2 space-y-2">{item.scorecards.map(c => <Card key={c.id} card={c} labels={data.recommendation_labels} />)}</div>}
            </li>);
        })}
      </ul>
      {!data.can_read_scorecards && data.summary?.submitted > 0 && (
        <p className="mt-3 flex items-center gap-1.5 text-xs text-slate-500"><EyeOff size={13} />Other scorecards stay hidden until you submit your own, so everyone scores independently.</p>)}
    </div>
  );
}

export function ScorecardForm({ interview, onSaved }) {
  const existing = interview.my_scorecard;
  const [ratings, setRatings] = useState(existing?.ratings || {});
  const [rec, setRec] = useState(existing?.recommendation || '');
  const [notes, setNotes] = useState(existing?.notes || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async () => {
    setBusy(true); setError('');
    try {
      const r = await axios.put(`${API}/hr/interviews/${interview.id}/scorecard`, { ratings, recommendation: rec, notes }, { headers: h() });
      onSaved(r.data);
    } catch (err) { setError(errorText(err, 'Your scorecard could not be saved.')); } finally { setBusy(false); }
  };
  return (
    <div className="mt-3 space-y-3 rounded-xl bg-slate-50 p-4">
      {interview.criteria.map(c => (
        <div key={c.id} className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm text-slate-800">{c.label}</span>
          <div role="radiogroup" aria-label={c.label} className="inline-flex rounded-lg bg-white p-0.5 ring-1 ring-slate-200">
            {[1, 2, 3, 4].map(n => (
              <button key={n} type="button" role="radio" aria-checked={ratings[c.id] === n} title={RATING[n]} onClick={() => setRatings(r => ({ ...r, [c.id]: n }))}
                className={`whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium ${ratings[c.id] === n ? 'bg-emerald-700 text-white' : 'text-slate-600 hover:bg-slate-100'}`}>{n} · {RATING[n]}</button>))}
          </div>
        </div>))}
      <label className="block text-sm font-medium text-slate-700">Notes
        <textarea rows={4} value={notes} maxLength={5000} onChange={e => setNotes(e.target.value)}
          placeholder="What you saw and heard: examples, not impressions"
          className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-600" /></label>
      <div>
        <p className="text-sm font-medium text-slate-700">Your recommendation</p>
        <div role="radiogroup" aria-label="Your recommendation" className="mt-1 flex flex-wrap gap-2">
          {RECS.map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={rec === id} onClick={() => setRec(id)}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium ring-1 ${rec === id ? `${REC_TONE[id]} ring-2 ring-current` : 'bg-white text-slate-600 ring-slate-200 hover:bg-slate-100'}`}>{label}</button>))}
        </div>
      </div>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      <div className="flex items-center gap-3">
        <button type="button" disabled={busy} onClick={submit}
          className="rounded-xl bg-emerald-700 hover:bg-emerald-800 px-4 py-2 text-sm font-medium text-white disabled:opacity-60">{busy ? 'Saving…' : existing ? 'Update scorecard' : 'Submit scorecard'}</button>
        <span className="text-xs text-slate-500">Your scorecard informs the hiring decision; it never moves or declines anyone by itself.</span>
      </div>
    </div>
  );
}

/** Interviews this person is on the panel for. */
export default function MyInterviews({ onNotice }) {
  const [items, setItems] = useState(null);
  const [open, setOpen] = useState(null);
  const load = useCallback(() => axios.get(`${API}/hr/interviews/mine`, { headers: h() })
    .then(r => setItems(r.data.interviews)).catch(() => setItems([])), []);
  useEffect(() => { load(); }, [load]);
  if (!items) return <div className="flex justify-center py-10"><Loader2 className="animate-spin text-slate-400" /></div>;
  if (!items.length) {
    return (
      <div className="bg-white rounded-2xl border border-dashed border-slate-200 p-12 text-center">
        <p className="font-medium text-slate-900">No interviews yet</p>
        <p className="text-sm text-slate-500 mt-1">Interviews you are booked on appear here, with your scorecard.</p>
      </div>);
  }
  const now = Date.now();
  const upcoming = items.filter(i => i.status === 'scheduled' && new Date(i.starts_at).getTime() > now).reverse();
  const toScore = items.filter(i => i.can_score && !i.my_scorecard);
  const done = items.filter(i => !upcoming.includes(i) && !toScore.includes(i));
  const Section = ({ title, list }) => list.length > 0 && (
    <section>
      <h3 className="text-sm font-semibold text-slate-700">{title} <span className="font-normal text-slate-400">({list.length})</span></h3>
      <ul className="mt-2 bg-white rounded-2xl border border-slate-200 divide-y divide-slate-100">
        {list.map(i => {
          const Icon = PLACE_ICON[i.location_kind] || CalendarClock;
          return (
            <li key={i.id} className="p-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-slate-900">{i.applicant_name}</span>
                <span className="text-sm text-slate-500">{i.job_title} · {i.stage}</span>
                {i.status === 'cancelled' && <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">Cancelled</span>}
                {i.my_scorecard && <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${REC_TONE[i.my_scorecard.recommendation]}`}>You: {RECS.find(r => r[0] === i.my_scorecard.recommendation)?.[1]}</span>}
                {i.can_score && (
                  <button type="button" onClick={() => setOpen(o => (o === i.id ? null : i.id))}
                    className="ml-auto rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
                    {open === i.id ? 'Close' : i.my_scorecard ? 'Edit scorecard' : 'Fill in scorecard'}</button>)}
              </div>
              <p className="mt-1 flex flex-wrap items-center gap-1.5 text-sm text-slate-600"><Icon size={14} />{i.when}
                {i.location_kind === 'video' && i.location && i.status === 'scheduled' && (
                  <a href={i.location} target="_blank" rel="noopener noreferrer" className="text-emerald-700 hover:underline">Join link</a>)}
                {i.location_kind !== 'video' && i.location && <span>· {i.location}</span>}</p>
              {open === i.id && <ScorecardForm interview={i} onSaved={() => { setOpen(null); onNotice?.({ type: 'success', text: 'Scorecard saved.' }); load(); }} />}
            </li>);
        })}
      </ul>
    </section>);
  return (
    <div className="space-y-6">
      <Section title="Scorecards to fill in" list={toScore} />
      <Section title="Upcoming" list={upcoming} />
      <Section title="Done" list={done} />
    </div>
  );
}
