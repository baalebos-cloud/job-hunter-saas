/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// A job's interview plan: the stages applicants move through. First and last are fixed.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { ArrowDown, ArrowUp, Loader2, Plus, X } from 'lucide-react';
import { errorText } from '../../lib/session';
import ScorecardCriteria from './ScorecardCriteria';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });

/** Editable middle stages: [{id?, name, applicants?}] with move, rename, add and remove. */
export function StageList({ stages, onChange, first, last, idPrefix }) {
  const move = (i, d) => { const next = [...stages]; [next[i], next[i + d]] = [next[i + d], next[i]]; onChange(next); };
  return (
    <ol className="space-y-2 text-sm">
      <li className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
        <span className="flex-1 font-medium text-slate-900">{first}</span><span className="text-xs text-slate-500">Always first</span>
      </li>
      {stages.map((s, i) => (
        <li key={s.id ?? `new-${i}`} className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2">
          <div className="flex flex-col">
            <button type="button" aria-label={`Move ${s.name || 'stage'} up`} disabled={i === 0} onClick={() => move(i, -1)}
              className="p-0.5 rounded text-slate-400 hover:text-slate-700 disabled:opacity-30"><ArrowUp size={14} /></button>
            <button type="button" aria-label={`Move ${s.name || 'stage'} down`} disabled={i === stages.length - 1} onClick={() => move(i, 1)}
              className="p-0.5 rounded text-slate-400 hover:text-slate-700 disabled:opacity-30"><ArrowDown size={14} /></button>
          </div>
          <label className="sr-only" htmlFor={`${idPrefix}-stage-${i}`}>Stage {i + 2} name</label>
          <input id={`${idPrefix}-stage-${i}`} value={s.name} maxLength={60} placeholder="Stage name"
            onChange={e => onChange(stages.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
            className="flex-1 min-w-0 rounded-md border border-transparent px-2 py-1 font-medium text-slate-900 outline-none hover:border-slate-200 focus:border-emerald-600" />
          {s.applicants > 0 && <span className="text-xs text-slate-500 whitespace-nowrap">{s.applicants} applicant{s.applicants === 1 ? '' : 's'}</span>}
          <button type="button" aria-label={`Remove ${s.name || 'stage'}`} disabled={s.applicants > 0}
            title={s.applicants > 0 ? 'Move its applicants first' : 'Remove stage'}
            onClick={() => onChange(stages.filter((_, j) => j !== i))}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30"><X size={16} /></button>
        </li>
      ))}
      <li className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
        <span className="flex-1 font-medium text-slate-900">{last}</span><span className="text-xs text-slate-500">Always last</span>
      </li>
      <li>
        <button type="button" disabled={stages.length >= 13} onClick={() => onChange([...stages, { name: '' }])}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-emerald-700 hover:text-emerald-800 disabled:opacity-40">
          <Plus size={15} />Add a stage</button>
      </li>
    </ol>
  );
}

export default function InterviewPlanDialog({ job, onClose, onSaved, canEdit }) {
  const [plan, setPlan] = useState(null);   // full ordered list from the API
  const [middle, setMiddle] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    axios.get(`${API}/hr/jobs/${job.id}/plan`, { headers: h() })
      .then(r => { setPlan(r.data.stages); setMiddle(r.data.stages.slice(1, -1)); })
      .catch(err => setError(errorText(err, 'The interview plan could not be loaded.')));
  }, [job.id]);
  useEffect(() => {
    const close = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);

  const save = async () => {
    setSaving(true); setError('');
    try {
      await axios.put(`${API}/hr/jobs/${job.id}/plan`, { stages: middle.map(s => (s.id ? { id: s.id, name: s.name } : { name: s.name })) }, { headers: h() });
      onSaved(`Interview plan for “${job.title}” saved.`);
    } catch (err) { setError(errorText(err, 'The interview plan could not be saved.')); setSaving(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/50 backdrop-blur-sm p-4 flex items-center justify-center">
      <section role="dialog" aria-modal="true" aria-labelledby="plan-title" className="bg-white rounded-2xl w-full max-w-xl max-h-[90vh] flex flex-col shadow-2xl">
        <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-slate-200">
          <div>
            <h2 id="plan-title" className="font-semibold text-slate-900">Interview plan · {job.title}</h2>
            <p className="text-sm text-slate-500">Applicants move through these stages in order.</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X size={18} /></button>
        </div>
        <div className="p-6 overflow-y-auto">
          {!plan ? (error ? null : <div className="py-6 flex justify-center"><Loader2 className="animate-spin text-slate-400" /></div>)
            : canEdit ? <StageList stages={middle} onChange={setMiddle} first={plan[0].name} last={plan[plan.length - 1].name} idPrefix="plan" />
              : <ol className="space-y-2 text-sm list-decimal pl-5">{plan.map(s => <li key={s.id}>{s.name}{s.applicants ? ` · ${s.applicants}` : ''}</li>)}</ol>}
          {canEdit && plan && <p className="mt-4 text-xs text-slate-500">A stage with applicants in it can’t be removed until they’re moved. Save the plan before setting scorecards for new stages.</p>}
          {plan && <ScorecardCriteria stages={plan} canEdit={canEdit} />}
        </div>
        <div className="px-6 py-4 border-t border-slate-200 flex flex-wrap items-center justify-end gap-3">
          {error && <p role="alert" className="mr-auto text-sm text-rose-700">{error}</p>}
          <button onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-100">{canEdit ? 'Cancel' : 'Close'}</button>
          {canEdit && <button onClick={save} disabled={saving || !plan}
            className="rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium px-5 py-2.5 disabled:opacity-60">{saving ? 'Saving…' : 'Save interview plan'}</button>}
        </div>
      </section>
    </div>
  );
}
