/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Book or change an interview. The candidate and the panel get an email with a calendar invite.
import { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { CalendarClock, X } from 'lucide-react';
import { errorText } from '../../lib/session';
import { allZones, browserZone, isoToZoned, zonedToIso } from '../../lib/zonedTime';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const inputCls = 'mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-emerald-600 focus:ring-4 focus:ring-emerald-600/10';
const DURATIONS = [15, 30, 45, 60, 90, 120];
const PLACES = [['video', 'Video call'], ['phone', 'Phone call'], ['onsite', 'In person']];

export default function ScheduleDialog({ app, job, stages, existing, onClose, onDone }) {
  const interviewStages = stages.filter(s => s.kind === 'interview');
  const zone = existing?.timezone || browserZone();
  const [form, setForm] = useState(() => ({
    stage_id: existing?.stage_id || (interviewStages.find(s => s.id === app.stage_id) || interviewStages[0])?.id || '',
    local: existing ? isoToZoned(existing.starts_at, zone) : '',
    timezone: zone,
    duration_minutes: existing?.duration_minutes || 45,
    location_kind: existing?.location_kind || 'video',
    location: existing?.location || '',
    interviewer_ids: existing ? existing.panel.map(p => p.user_id) : [],
    message: existing?.message || '',
  }));
  const [people, setPeople] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const zones = useMemo(allZones, []);
  const set = patch => setForm(f => ({ ...f, ...patch }));

  useEffect(() => {
    axios.get(`${API}/hr/jobs/${job.id}/interviewers`, { headers: h() }).then(r => setPeople(r.data.people || [])).catch(() => setPeople([]));
  }, [job.id]);
  useEffect(() => {
    const close = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);

  const toggle = id => set({ interviewer_ids: form.interviewer_ids.includes(id) ? form.interviewer_ids.filter(x => x !== id) : [...form.interviewer_ids, id] });
  const submit = async () => {
    const starts_at = zonedToIso(form.local, form.timezone);
    if (!starts_at) { setError('Choose a date and time.'); return; }
    if (!form.interviewer_ids.length) { setError('Choose at least one interviewer.'); return; }
    setBusy(true); setError('');
    const body = { starts_at, timezone: form.timezone, duration_minutes: Number(form.duration_minutes), location_kind: form.location_kind,
      location: form.location || null, interviewer_ids: form.interviewer_ids, message: form.message };
    try {
      if (existing) await axios.patch(`${API}/hr/interviews/${existing.id}`, body, { headers: h() });
      else await axios.post(`${API}/hr/applications/${app.application_id}/interviews`, { ...body, stage_id: Number(form.stage_id) }, { headers: h() });
      onDone(existing ? `Interview updated. ${app.applicant_name} and the panel were sent the new details.`
        : `Interview booked. ${app.applicant_name} and the panel were sent a calendar invite.`);
    } catch (err) { setError(errorText(err, 'The interview could not be saved.')); setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/50 backdrop-blur-sm p-4 flex items-center justify-center">
      <section role="dialog" aria-modal="true" aria-labelledby="schedule-title" className="bg-white rounded-2xl w-full max-w-lg max-h-[92vh] flex flex-col shadow-2xl">
        <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-slate-200">
          <div>
            <h2 id="schedule-title" className="font-semibold text-slate-900 flex items-center gap-2"><CalendarClock size={18} className="text-emerald-700" />
              {existing ? 'Change interview' : 'Book an interview'}</h2>
            <p className="text-sm text-slate-500">{app.applicant_name} · {job.title}</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X size={18} /></button>
        </div>
        <div className="p-6 overflow-y-auto space-y-4">
          {!existing && (
            <label className="block text-sm font-medium text-slate-700">Stage
              <select className={inputCls} value={form.stage_id} onChange={e => set({ stage_id: e.target.value })}>
                {interviewStages.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              {!interviewStages.length && <span className="mt-1 block text-xs text-rose-700">This job&apos;s plan has no interview stages. Add one in the interview plan.</span>}
            </label>)}
          <div className="grid sm:grid-cols-2 gap-3">
            <label className="block text-sm font-medium text-slate-700">Date and time
              <input type="datetime-local" className={inputCls} value={form.local} onChange={e => set({ local: e.target.value })} /></label>
            <label className="block text-sm font-medium text-slate-700">Length
              <select className={inputCls} value={form.duration_minutes} onChange={e => set({ duration_minutes: e.target.value })}>
                {DURATIONS.map(d => <option key={d} value={d}>{d < 60 ? `${d} minutes` : `${d / 60} hour${d > 60 ? 's' : ''}`}</option>)}
              </select></label>
          </div>
          <label className="block text-sm font-medium text-slate-700">Time zone of that time
            <select className={inputCls} value={form.timezone} onChange={e => set({ timezone: e.target.value })}>
              {(zones.includes(form.timezone) ? zones : [form.timezone, ...zones]).map(z => <option key={z} value={z}>{z.replace(/_/g, ' ')}</option>)}
            </select>
            <span className="mt-1 block text-xs font-normal text-slate-500">Emails show this time zone and UTC, and the calendar invite adjusts to each person&apos;s own time zone.</span>
          </label>
          <fieldset>
            <legend className="text-sm font-medium text-slate-700">Where</legend>
            <div className="mt-1 inline-flex rounded-xl bg-slate-100 p-0.5" role="radiogroup" aria-label="Where">
              {PLACES.map(([id, label]) => (
                <button key={id} type="button" role="radio" aria-checked={form.location_kind === id} onClick={() => set({ location_kind: id })}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium ${form.location_kind === id ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}`}>{label}</button>))}
            </div>
            <input className={inputCls} value={form.location} maxLength={300} aria-label="Meeting link, phone details or address"
              onChange={e => set({ location: e.target.value })}
              placeholder={form.location_kind === 'video' ? 'Meeting link, e.g. https://meet.google.com/…' : form.location_kind === 'phone' ? 'Optional: who calls whom, or a number to call' : 'Address'} />
          </fieldset>
          <fieldset>
            <legend className="text-sm font-medium text-slate-700">Interviewers</legend>
            <div className="mt-1 max-h-40 overflow-y-auto rounded-xl border border-slate-200 divide-y divide-slate-100">
              {people.map(p => (
                <label key={p.user_id} className="flex items-center gap-2.5 px-3 py-2 text-sm">
                  <input type="checkbox" className="accent-emerald-600" checked={form.interviewer_ids.includes(p.user_id)} onChange={() => toggle(p.user_id)} />
                  <span className="flex-1 text-slate-800">{p.name}</span><span className="text-xs text-slate-400">{p.role.replace('_', ' ')}</span>
                </label>))}
              {!people.length && <p className="px-3 py-2 text-sm text-slate-500">Loading your team…</p>}
            </div>
            <span className="mt-1 block text-xs text-slate-500">Anyone not yet on this job&apos;s hiring team is added as an interviewer, so they can see this applicant.</span>
          </fieldset>
          <label className="block text-sm font-medium text-slate-700">Note for the candidate <span className="font-normal text-slate-400">(optional)</span>
            <textarea rows={3} className={inputCls} value={form.message} maxLength={2000} onChange={e => set({ message: e.target.value })}
              placeholder="What to prepare, who they will meet, how long it takes" /></label>
        </div>
        <div className="px-6 py-4 border-t border-slate-200 flex flex-wrap items-center justify-end gap-3">
          {error && <p role="alert" className="mr-auto text-sm text-rose-700">{error}</p>}
          <button onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-100">Cancel</button>
          <button onClick={submit} disabled={busy || (!existing && !interviewStages.length)}
            className="rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium px-5 py-2.5 disabled:opacity-60">
            {busy ? 'Saving…' : existing ? 'Save and notify' : 'Book and send invite'}</button>
        </div>
      </section>
    </div>
  );
}
