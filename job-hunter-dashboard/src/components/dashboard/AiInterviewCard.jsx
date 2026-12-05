/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// A written interview the employer sent. The candidate reads how AI is used first, and can
// ask for a person instead at any point before finishing.
import { useState } from 'react';
import axios from 'axios';
import { Bot, Loader2, UserRound } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const CLOSED = {
  completed: ['You finished this interview. People at {company} will read your answers and decide the next step.', 'border-emerald-200 bg-emerald-50/70'],
  opted_out: ['You asked to speak with a person instead. {company} has been told.', 'border-slate-200 bg-slate-50'],
  expired: ['This interview closed before it was finished. Contact the employer if you are still interested.', 'border-slate-200 bg-slate-50'],
  cancelled: ['The employer cancelled this interview. You do not need to do anything.', 'border-slate-200 bg-slate-50'],
};

export default function AiInterviewCard({ item, token }) {
  const [state, setState] = useState(item);
  const [agreed, setAgreed] = useState(false);
  const [answer, setAnswer] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [confirmPerson, setConfirmPerson] = useState(false);
  const auth = { headers: { Authorization: `Bearer ${token}` } };
  const company = state.company || 'The employer';
  const closed = CLOSED[state.status];

  const call = async (path, body, key) => {
    setBusy(key); setError('');
    try {
      const r = await axios.post(`${API}/dashboard/ai-interviews/${state.id}/${path}`, body, auth);
      setState(r.data); setConfirmPerson(false);
      return true;
    } catch (err) { setError(errorText(err, 'That did not save. Please try again.')); return false; }
    finally { setBusy(''); }
  };
  const submit = async () => { if (await call('answer', { answer }, 'answer')) setAnswer(''); };
  const step = state.step;

  return (
    <div className={`mt-4 rounded-xl border p-4 text-sm ${closed ? closed[1] : 'border-sky-200 bg-sky-50/50'}`}>
      <p className="flex items-center gap-2 font-medium text-slate-900"><Bot size={16} className="text-sky-700" />Written interview{state.job_title ? `: ${state.job_title}` : ''}</p>
      {closed && <p className="mt-2 text-slate-600">{closed[0].replace('{company}', company)}</p>}

      {state.status === 'sent' && (<>
        <p className="mt-2 text-slate-700">{company} invited you to answer {state.questions} written questions in your own time. Please finish by <strong>{state.deadline_text}</strong>.</p>
        <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3">
          <p className="font-medium text-slate-900">How this works</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-slate-600">
            {state.follow_ups && <li>After an answer, AI may ask one short follow-up on the same topic.</li>}
            <li>AI picks quotes from your answers for the hiring team. Every quote is your own words.</li>
            <li>AI does not score, rank or decide anything. People at {company} read your answers and make every decision.</li>
            <li>Text only: no video, voice, face or emotion analysis.</li>
            <li>Your answers are processed by our AI provider to do this, and are deleted if your application is deleted.</li>
            <li>Once you send an answer you cannot change it. You can stop and come back before the deadline.</li>
          </ul>
          <label className="mt-3 flex items-start gap-2 text-slate-700">
            <input type="checkbox" checked={agreed} onChange={e => setAgreed(e.target.checked)} className="mt-0.5 h-4 w-4 accent-emerald-700" />
            I have read how this interview works and want to go ahead.</label>
          <div className="mt-3 flex flex-wrap gap-2">
            <button disabled={!agreed || busy === 'start'} onClick={() => call('start', { consent: true }, 'start')}
              className="rounded-xl bg-emerald-700 px-4 py-2 font-medium text-white hover:bg-emerald-800 disabled:opacity-50">{busy === 'start' ? 'Starting…' : 'Start the interview'}</button>
            <button onClick={() => setConfirmPerson(true)} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2 font-medium text-slate-700 hover:bg-slate-50">
              <UserRound size={15} />I’d prefer a person</button>
          </div>
        </div>
      </>)}

      {state.status === 'in_progress' && step && (
        <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3">
          <p className="text-xs font-medium text-slate-500">
            {step.kind === 'follow_up' ? `AI follow-up on question ${step.number} of ${state.questions}` : `Question ${step.number} of ${state.questions}`} · closes {state.deadline_text}</p>
          <p className="mt-1 font-medium text-slate-900">{step.text}</p>
          <label className="sr-only" htmlFor={`ai-answer-${state.id}`}>Your answer</label>
          <textarea id={`ai-answer-${state.id}`} rows={6} maxLength={4000} value={answer} onChange={e => setAnswer(e.target.value)}
            className="mt-2 w-full rounded-xl border border-slate-300 px-3 py-2 outline-none focus:border-emerald-600" />
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-500">{answer.length} / 4000</span>
            <button onClick={() => setConfirmPerson(true)} className="ml-auto text-sm text-slate-600 hover:text-slate-900">I’d prefer a person</button>
            <button disabled={answer.trim().length < 2 || busy === 'answer'} onClick={submit}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 font-medium text-white hover:bg-emerald-800 disabled:opacity-50">
              {busy === 'answer' && <Loader2 size={15} className="animate-spin" />}{busy === 'answer' ? 'Saving…' : 'Send answer'}</button>
          </div>
          {busy === 'answer' && state.follow_ups && step.kind === 'question' && <p className="mt-1 text-xs text-slate-500">AI is checking whether to ask a follow-up. This can take a few seconds.</p>}
        </div>)}

      {confirmPerson && (
        <div className="mt-3 rounded-xl border border-amber-200 bg-white p-3">
          <p className="text-slate-700">Ask to speak with a person instead? {company} is told so they can arrange an interview. Any answers you have sent here are deleted.</p>
          <div className="mt-3 flex gap-2">
            <button disabled={busy === 'person'} onClick={() => call('opt-out', {}, 'person')} className="rounded-xl bg-slate-800 px-4 py-2 font-medium text-white disabled:opacity-60">{busy === 'person' ? 'Sending…' : 'Yes, I’d prefer a person'}</button>
            <button onClick={() => setConfirmPerson(false)} className="rounded-xl px-4 py-2 text-slate-600 hover:bg-slate-100">Back</button>
          </div>
        </div>)}
      {error && <p role="alert" className="mt-2 text-rose-700">{error}</p>}
    </div>
  );
}
