/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// What interviewers rate (1-4) at each interview stage of a job. Saved per stage.
import { useState } from 'react';
import axios from 'axios';
import { ChevronDown, ClipboardCheck, Plus, X } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });

function StageCriteria({ stage, canEdit, onNotice }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState(stage.scorecard || []);
  const [isDefault, setIsDefault] = useState(stage.scorecard_is_default);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const save = async () => {
    setBusy(true); setError('');
    try {
      const r = await axios.put(`${API}/hr/stages/${stage.id}/scorecard`, { criteria: items.filter(c => c.label.trim()) }, { headers: h() });
      setItems(r.data.criteria); setIsDefault(false);
      onNotice?.(`Scorecard for “${stage.name}” saved. It applies to scorecards not yet submitted.`);
    } catch (err) { setError(errorText(err, 'The scorecard could not be saved.')); } finally { setBusy(false); }
  };
  return (
    <li className="rounded-lg border border-slate-200">
      <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open}
        className="w-full flex items-center gap-2 px-3 py-2.5 text-left text-sm">
        <span className="flex-1 font-medium text-slate-900">{stage.name}</span>
        <span className="text-xs text-slate-500">{items.length} to rate{isDefault ? ' · default' : ''}</span>
        <ChevronDown size={15} className={`text-slate-400 ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="border-t border-slate-100 px-3 py-3 space-y-2">
          {items.map((c, i) => (
            <div key={c.id || `n${i}`} className="flex items-center gap-2">
              <input value={c.label} maxLength={80} disabled={!canEdit} aria-label={`Criterion ${i + 1} for ${stage.name}`}
                onChange={e => setItems(items.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))}
                className="flex-1 rounded-md border border-slate-300 px-2.5 py-1.5 text-sm outline-none focus:border-emerald-600 disabled:bg-slate-50" />
              {canEdit && items.length > 1 && (
                <button type="button" aria-label={`Remove ${c.label || 'criterion'}`} onClick={() => setItems(items.filter((_, j) => j !== i))}
                  className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X size={15} /></button>)}
            </div>))}
          {canEdit && (
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button type="button" disabled={items.length >= 10} onClick={() => setItems([...items, { label: '' }])}
                className="inline-flex items-center gap-1 text-sm font-medium text-emerald-700 disabled:opacity-40"><Plus size={14} />Add</button>
              <button type="button" disabled={busy} onClick={save}
                className="ml-auto rounded-lg bg-emerald-700 hover:bg-emerald-800 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60">{busy ? 'Saving…' : 'Save scorecard'}</button>
            </div>)}
          {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        </div>)}
    </li>
  );
}

export default function ScorecardCriteria({ stages, canEdit, onNotice }) {
  const interviewStages = stages.filter(s => s.kind === 'interview' && s.id);
  if (!interviewStages.length) return null;
  return (
    <div className="mt-6">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900"><ClipboardCheck size={16} className="text-slate-500" />Scorecards</h3>
      <p className="mt-0.5 text-xs text-slate-500">What interviewers rate from 1 (poor) to 4 (excellent) at each interview stage, with notes and a recommendation.
        Scores never move or decline anyone.</p>
      <ul className="mt-2 space-y-2">{interviewStages.map(s => <StageCriteria key={s.id} stage={s} canEdit={canEdit} onNotice={onNotice} />)}</ul>
    </div>
  );
}
