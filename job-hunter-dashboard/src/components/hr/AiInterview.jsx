/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Written AI interviews: the company switch, each job's setup, and what the hiring team reads.
// AI asks optional follow-ups and picks quotes; it never scores, ranks or decides anything.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { Bot, Loader2, MessageSquareText, Plus, Quote, Sparkles, X } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const inputCls = 'w-full rounded-xl border border-slate-300 px-3 py-2 text-sm outline-none focus:border-emerald-600';
const TONE = {
  sent: 'bg-sky-50 text-sky-700', in_progress: 'bg-sky-50 text-sky-700', completed: 'bg-emerald-50 text-emerald-700',
  opted_out: 'bg-amber-50 text-amber-800', expired: 'bg-slate-100 text-slate-600', cancelled: 'bg-slate-100 text-slate-600',
};

export function AiInterviewChip({ item }) {
  if (!item) return null;
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${TONE[item.status] || TONE.sent}`}>
      <Bot size={12} />Written interview: {item.label}</span>
  );
}

export function AiInterviewSettings({ initial, legalApproved = true, onNotice, onChange }) {
  const [on, setOn] = useState(Boolean(initial));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { setOn(Boolean(initial)); }, [initial]);
  const toggle = async () => {
    setBusy(true); setError('');
    try {
      const r = await axios.put(`${API}/hr/company/ai-interview-settings`, { enabled: !on }, { headers: h() });
      setOn(r.data.enabled); onChange?.(r.data.enabled);
      onNotice?.(r.data.enabled ? 'Written AI interviews are on. Set one up per job from My jobs.' : 'Written AI interviews are off. Interviews already sent stay open until they close.');
    } catch (err) { setError(errorText(err, 'The setting could not be saved.')); }
    finally { setBusy(false); }
  };
  return (
    <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6" aria-labelledby="ai-settings-title">
      <h3 id="ai-settings-title" className="font-semibold text-slate-900 flex items-center gap-2"><Bot size={18} className="text-emerald-700" />Written AI interviews</h3>
      <p className="mt-1 text-sm text-slate-500">Candidates answer your questions in writing, in their own time. AI can ask one follow-up per question and picks quotes from the answers for your team. It never scores, ranks or decides; your team reads the answers and decides.</p>
      <p className="mt-2 text-sm text-slate-500">Rules on AI in hiring differ by country and city (for example the EU AI Act and New York City’s rules on automated hiring tools). Check with your legal counsel before turning this on.</p>
      <label className="mt-4 inline-flex items-center gap-3 text-sm font-medium text-slate-800">
        <button type="button" role="switch" aria-checked={on} disabled={busy || (!legalApproved && !on)} onClick={toggle}
          aria-describedby={legalApproved ? undefined : 'ai-legal-wait'}
          className={`relative h-6 w-11 rounded-full transition ${on ? 'bg-emerald-600' : 'bg-slate-300'} disabled:opacity-60`}>
          <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${on ? 'left-[1.375rem]' : 'left-0.5'}`} />
        </button>
        Allow written AI interviews for our jobs</label>
      {!legalApproved && (
        <p id="ai-legal-wait" className="mt-3 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">
          Waiting for Baalebos legal review. You can turn this on once our legal team has approved the feature.
          {on && ' New interviews cannot be sent until then; candidates can still finish interviews already sent.'}</p>)}
      {error && <p role="alert" className="mt-2 text-sm text-rose-700">{error}</p>}
    </section>
  );
}

export function AiInterviewSetupDialog({ job, onClose, onNotice }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(null);
  const [lookText, setLookText] = useState('');
  const [suggested, setSuggested] = useState([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    axios.get(`${API}/hr/jobs/${job.id}/ai-interview`, { headers: h() }).then(r => {
      const s = r.data.setup;
      setData(r.data);
      setForm(s ? { ...s, questions: s.questions.map(q => ({ ...q })) }
        : { stage_id: r.data.stages[0]?.id ?? null, questions: [{ text: '' }, { text: '' }, { text: '' }],
            look_for: r.data.suggested_look_for || [], follow_ups: false, deadline_days: 7 });
    }).catch(err => setError(errorText(err, 'The setup could not be loaded.')));
  }, [job.id]);

  const set = patch => setForm(f => ({ ...f, ...patch }));
  const setQ = (i, text) => set({ questions: form.questions.map((q, j) => (j === i ? { ...q, text } : q)) });
  const addLook = () => {
    const label = lookText.trim();
    if (label && !form.look_for.some(l => l.toLowerCase() === label.toLowerCase())) set({ look_for: [...form.look_for, label] });
    setLookText('');
  };
  const suggest = async () => {
    setBusy('suggest'); setError('');
    try {
      const r = await axios.post(`${API}/hr/jobs/${job.id}/ai-interview/suggest`, null, { headers: h() });
      setSuggested(r.data.questions);
      if (!r.data.questions.length) setError('No usable suggestions came back. Write the questions yourself.');
    } catch (err) { setError(errorText(err, 'Suggestions are unavailable right now.')); }
    finally { setBusy(''); }
  };
  const addSuggestion = text => {
    const blank = form.questions.findIndex(q => !q.text.trim());
    if (blank >= 0) setQ(blank, text);
    else if (form.questions.length < data.limits.max_questions) set({ questions: [...form.questions, { text }] });
    setSuggested(s => s.filter(x => x !== text));
  };
  const save = async () => {
    setBusy('save'); setError('');
    try {
      await axios.put(`${API}/hr/jobs/${job.id}/ai-interview`, { ...form, questions: form.questions.filter(q => q.text.trim()) }, { headers: h() });
      onNotice?.(`Written AI interview saved for ${job.title}. Send it from an applicant’s row.`);
      onClose();
    } catch (err) { setError(errorText(err, 'The setup could not be saved.')); }
    finally { setBusy(''); }
  };

  const canEdit = data?.can_edit && data?.enabled;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 sm:p-8" role="dialog" aria-modal="true" aria-labelledby="ai-setup-title">
      <div className="w-full max-w-2xl rounded-2xl bg-white shadow-xl">
        <div className="flex items-start gap-3 border-b border-slate-100 p-5">
          <div className="flex-1">
            <h2 id="ai-setup-title" className="font-semibold text-slate-900 flex items-center gap-2"><Bot size={18} className="text-emerald-700" />Written AI interview</h2>
            <p className="mt-0.5 text-sm text-slate-500">{job.title}</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><X size={18} /></button>
        </div>
        {!form ? <div className="p-6 text-sm text-slate-500">{error || <Loader2 className="animate-spin" size={18} />}</div> : (
          <div className="space-y-5 p-5">
            {!data.enabled && <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-800">Written AI interviews are off for your company. An admin can turn them on in the Company tab.</p>}
            {data.stages.length === 0 && <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-800">This job has no interview stage. Add one in its interview plan first.</p>}
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="mr-auto text-sm font-semibold text-slate-900">Questions <span className="font-normal text-slate-500">({data.limits.min_questions}–{data.limits.max_questions})</span></h3>
                {canEdit && <button type="button" onClick={suggest} disabled={busy === 'suggest'}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                  {busy === 'suggest' ? <Loader2 size={15} className="animate-spin" /> : <Sparkles size={15} />}Suggest from the job ad</button>}
              </div>
              {suggested.length > 0 && (
                <div className="mt-3 rounded-xl border border-violet-200 bg-violet-50/50 p-3">
                  <p className="text-xs font-medium text-violet-800">AI suggestions. Nothing is used until you add it and save.</p>
                  <ul className="mt-2 space-y-1.5">{suggested.map(q => (
                    <li key={q} className="flex items-start gap-2 text-sm text-slate-700"><span className="flex-1">{q}</span>
                      <button type="button" onClick={() => addSuggestion(q)} className="shrink-0 text-sm font-medium text-emerald-700 hover:text-emerald-800">Add</button></li>))}
                  </ul>
                </div>)}
              <ol className="mt-3 space-y-2">
                {form.questions.map((q, i) => (
                  <li key={q.id || `n${i}`} className="flex items-start gap-2">
                    <span className="mt-2 w-5 text-right text-sm text-slate-400">{i + 1}.</span>
                    <label className="sr-only" htmlFor={`aiq-${i}`}>Question {i + 1}</label>
                    <textarea id={`aiq-${i}`} rows={2} maxLength={500} disabled={!canEdit} value={q.text} onChange={e => setQ(i, e.target.value)}
                      placeholder="Write a question the candidate answers in a few paragraphs" className={`${inputCls} flex-1`} />
                    {canEdit && <button type="button" aria-label={`Remove question ${i + 1}`} disabled={form.questions.length <= 1}
                      onClick={() => set({ questions: form.questions.filter((_, j) => j !== i) })}
                      className="mt-1.5 rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 disabled:opacity-30"><X size={16} /></button>}
                  </li>))}
              </ol>
              {canEdit && form.questions.length < data.limits.max_questions && (
                <button type="button" onClick={() => set({ questions: [...form.questions, { text: '' }] })}
                  className="mt-2 ml-7 inline-flex items-center gap-1.5 text-sm font-medium text-emerald-700 hover:text-emerald-800"><Plus size={15} />Add a question</button>)}
            </div>
            <div>
              <h3 className="text-sm font-semibold text-slate-900">What to look for <span className="font-normal text-slate-500">(optional, up to {data.limits.max_look_for})</span></h3>
              <p className="mt-0.5 text-xs text-slate-500">For each item, AI shows the candidate’s own words that address it, or says no matching quote was found. It does not rate them.</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {form.look_for.map(l => (
                  <span key={l} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-700">{l}
                    {canEdit && <button type="button" aria-label={`Remove ${l}`} onClick={() => set({ look_for: form.look_for.filter(x => x !== l) })} className="text-slate-400 hover:text-slate-700"><X size={12} /></button>}</span>))}
              </div>
              {canEdit && form.look_for.length < data.limits.max_look_for && (
                <div className="mt-2 flex gap-2">
                  <input aria-label="Add something to look for" value={lookText} maxLength={80} onChange={e => setLookText(e.target.value)}
                    onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addLook(); } }} placeholder="e.g. Incident response" className={`${inputCls} flex-1`} />
                  <button type="button" onClick={addLook} className="rounded-xl border border-slate-300 px-3 text-sm font-medium text-slate-700 hover:bg-slate-50">Add</button>
                </div>)}
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="text-sm font-medium text-slate-700">Interview stage
                <select disabled={!canEdit} value={form.stage_id ?? ''} onChange={e => set({ stage_id: Number(e.target.value) })} className={`${inputCls} mt-1`}>
                  {data.stages.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <span className="mt-1 block text-xs font-normal text-slate-500">Applicants move here when you send it.</span></label>
              <label className="text-sm font-medium text-slate-700">Days to answer
                <input type="number" min={data.limits.deadline_days[0]} max={data.limits.deadline_days[1]} disabled={!canEdit}
                  value={form.deadline_days} onChange={e => set({ deadline_days: Number(e.target.value) })} className={`${inputCls} mt-1`} />
                <span className="mt-1 block text-xs font-normal text-slate-500">A reminder goes out 48 hours before it closes.</span></label>
            </div>
            <label className="flex items-start gap-3 text-sm text-slate-700">
              <input type="checkbox" disabled={!canEdit} checked={form.follow_ups} onChange={e => set({ follow_ups: e.target.checked })} className="mt-0.5 h-4 w-4 accent-emerald-700" />
              <span><span className="font-medium text-slate-900">Let AI ask one follow-up per question</span><br />
                <span className="text-slate-500">Only on the same topic, to ask for an example or detail. Follow-ups about protected topics (age, family, health, religion and similar) are blocked.</span></span>
            </label>
            {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button onClick={onClose} className="rounded-xl px-4 py-2 text-sm text-slate-600 hover:bg-slate-100">{canEdit ? 'Cancel' : 'Close'}</button>
              {canEdit && <button onClick={save} disabled={busy === 'save' || !data.stages.length}
                className="rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60">{busy === 'save' ? 'Saving…' : 'Save setup'}</button>}
            </div>
          </div>)}
      </div>
    </div>
  );
}

function Transcript({ item }) {
  const summary = item.summary;
  const quotes = Object.fromEntries((summary?.questions || []).map(q => [q.question_id, q.quotes]));
  return (
    <div className="mt-3 space-y-4">
      {summary && item.look_for.length > 0 && (
        <div className="rounded-xl border border-violet-200 bg-violet-50/40 p-3">
          <p className="text-xs font-medium text-violet-800">AI-picked quotes: check them against the transcript. Every quote was matched word for word to the candidate’s answers{summary.dropped ? `; ${summary.dropped} that did not match ${summary.dropped === 1 ? 'was' : 'were'} removed` : ''}. No score is given.</p>
          <dl className="mt-2 space-y-1.5 text-sm">
            {summary.look_for.map(l => (
              <div key={l.label} className="grid gap-x-3 sm:grid-cols-[10rem_1fr]"><dt className="font-medium text-slate-800">{l.label}</dt>
                <dd className={l.quote ? 'text-slate-700' : 'text-slate-500'}>{l.quote ? `“${l.quote}”` : 'No matching quote found'}</dd></div>))}
          </dl>
        </div>)}
      {item.summary_status === 'pending' && <p className="text-xs text-slate-500">Picking quotes… the transcript is below.</p>}
      {item.summary_status === 'unavailable' && <p className="text-xs text-slate-500">AI was unavailable, so no quotes were picked. The full transcript is below.</p>}
      <ol className="space-y-3">
        {item.transcript.map((t, i) => (
          <li key={t.question_id} className="rounded-xl border border-slate-200 p-3 text-sm">
            <p className="font-medium text-slate-900">{i + 1}. {t.question}</p>
            <p className="mt-1.5 whitespace-pre-line text-slate-700">{t.answer}</p>
            {t.follow_up && <>
              <p className="mt-2 text-xs font-medium text-slate-500">AI follow-up</p>
              <p className="font-medium text-slate-800">{t.follow_up}</p>
              <p className="mt-1 whitespace-pre-line text-slate-700">{t.follow_up_answer}</p></>}
            {quotes[t.question_id]?.length > 0 && (
              <ul className="mt-2 space-y-1 border-t border-slate-100 pt-2">{quotes[t.question_id].map(q => (
                <li key={q} className="flex gap-1.5 text-xs text-violet-800"><Quote size={12} className="mt-0.5 shrink-0" />{q}</li>))}</ul>)}
          </li>))}
      </ol>
    </div>
  );
}

export function AiInterviewPanel({ app, onNotice, onChange, reloadKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [open, setOpen] = useState(null);
  const load = () => axios.get(`${API}/hr/applications/${app.application_id}/ai-interviews`, { headers: h() })
    .then(r => setData(r.data)).catch(err => setError(errorText(err, 'Written interviews could not be loaded.')));
  useEffect(() => { load(); }, [app.application_id, reloadKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (url, key, confirmText) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(key); setError('');
    try {
      const r = await axios.post(url, null, { headers: h() });
      if (r.data.message) onNotice?.(r.data.message);
      await load(); onChange?.();
    } catch (err) { setError(errorText(err, 'That did not work. Please try again.')); }
    finally { setBusy(''); }
  };

  if (!data) return error ? <p className="mt-3 text-sm text-rose-700">{error}</p> : null;
  if (!data.interviews.length && !data.can_send) return null;
  return (
    <section className="mt-4 rounded-xl border border-slate-200 p-4" aria-label="Written AI interviews">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="mr-auto text-sm font-semibold text-slate-900 flex items-center gap-2"><MessageSquareText size={16} className="text-emerald-700" />Written AI interview</h4>
        {data.can_send && <button type="button" disabled={busy === 'send'}
          onClick={() => act(`${API}/hr/applications/${app.application_id}/ai-interview`, 'send', 'Send the written AI interview to this applicant? They get an email, and move to the stage in the job’s setup.')}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"><Bot size={15} />{busy === 'send' ? 'Sending…' : 'Send'}</button>}
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-rose-700">{error}</p>}
      <ul className="mt-2 divide-y divide-slate-100">
        {data.interviews.map(item => (
          <li key={item.id} className="py-2.5 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <AiInterviewChip item={{ status: item.status, label: item.status_label }} />
              <span className="text-slate-500">
                {item.status === 'completed' ? `Finished ${new Date(item.completed_at).toLocaleDateString()}`
                  : item.status === 'opted_out' ? 'The candidate asked to speak with a person. Book an interview with them.'
                  : item.is_open ? `${item.answered} of ${item.total} answered · closes ${item.deadline_text}` : `Sent ${new Date(item.sent_at).toLocaleDateString()}`}
                {item.sent_by ? ` · sent by ${item.sent_by}` : ''}</span>
              <span className="ml-auto flex gap-2">
                {item.status === 'completed' && <button type="button" onClick={() => setOpen(o => (o === item.id ? null : item.id))} className="font-medium text-emerald-700 hover:text-emerald-800">{open === item.id ? 'Hide answers' : 'Read answers'}</button>}
                {item.status === 'completed' && item.summary_status === 'unavailable' && <button type="button" disabled={busy === `q${item.id}`}
                  onClick={() => act(`${API}/hr/ai-interviews/${item.id}/summary`, `q${item.id}`)} className="text-slate-600 hover:text-slate-900">Try picking quotes again</button>}
                {item.is_open && <button type="button" disabled={busy === `c${item.id}`}
                  onClick={() => act(`${API}/hr/ai-interviews/${item.id}/cancel`, `c${item.id}`, 'Cancel this written interview? The candidate is told.')} className="text-slate-600 hover:text-rose-700">Cancel</button>}
              </span>
            </div>
            {open === item.id && item.transcript && <Transcript item={item} />}
          </li>))}
      </ul>
    </section>
  );
}
