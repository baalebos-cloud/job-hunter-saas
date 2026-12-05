/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Company tab (Admins): departments, offices, the default interview plan for new jobs and rejection emails.
import { useState } from 'react';
import axios from 'axios';
import { Plus, X } from 'lucide-react';
import { errorText } from '../../lib/session';
import { StageList } from './InterviewPlanDialog';
import RejectionTemplates from './RejectionTemplates';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const card = 'bg-white rounded-2xl border border-slate-200';
const inputCls = 'w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-emerald-600 focus:ring-4 focus:ring-emerald-600/10';

function NameList({ title, items, onAdd, onRemove, busy, withCountry }) {
  const [name, setName] = useState('');
  const [country, setCountry] = useState('');
  const id = title.toLowerCase();
  return (
    <section className={`${card} p-6`} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} className="font-semibold text-slate-900">{title}</h3>
      <ul className="mt-3 divide-y divide-slate-100 text-sm">
        {items.length === 0 && <li className="py-2 text-slate-500">None yet.</li>}
        {items.map(it => (
          <li key={it.id} className="flex items-center justify-between gap-3 py-2">
            <span className="text-slate-800">{it.name}{it.country ? <span className="text-slate-500">, {it.country}</span> : null}</span>
            <button type="button" disabled={busy} aria-label={`Remove ${it.name}`} onClick={() => onRemove(it)}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-40"><X size={15} /></button>
          </li>))}
      </ul>
      <form className="mt-3 space-y-2" onSubmit={e => { e.preventDefault(); if (!name.trim()) return; onAdd(name, country).then(ok => { if (ok) { setName(''); setCountry(''); } }); }}>
        <label className="sr-only" htmlFor={`${id}-new`}>New {title.slice(0, -1).toLowerCase()} name</label>
        <input id={`${id}-new`} className={inputCls} maxLength={80} placeholder={withCountry ? 'Office name, e.g. Lagos or Remote' : 'Department name, e.g. Engineering'}
          value={name} onChange={e => setName(e.target.value)} />
        {withCountry && (<>
          <label className="sr-only" htmlFor={`${id}-country`}>Country</label>
          <input id={`${id}-country`} className={inputCls} maxLength={80} placeholder="Country (optional)" value={country} onChange={e => setCountry(e.target.value)} />
        </>)}
        <button type="submit" disabled={busy || !name.trim()} className="inline-flex items-center gap-1.5 text-sm font-medium text-emerald-700 hover:text-emerald-800 disabled:opacity-40">
          <Plus size={15} />Add {title.slice(0, -1).toLowerCase()}</button>
      </form>
    </section>
  );
}

export default function CompanyPanel({ company, onChange, onNotice }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [stages, setStages] = useState(() => company.default_stages.slice(1, -1).map(name => ({ name })));

  const call = async (request, success) => {
    setBusy(true); setError('');
    try { const r = await request(); onChange(r.data); if (success) onNotice({ type: 'success', text: success }); return true; }
    catch (err) { setError(errorText(err, 'That change could not be saved.')); return false; }
    finally { setBusy(false); }
  };

  return (
    <div className="space-y-6">
      {error && <p role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-4 py-3 text-sm text-rose-800">{error}</p>}
      <div className="grid lg:grid-cols-3 gap-6 items-start">
        <NameList title="Departments" items={company.departments} busy={busy}
          onAdd={name => call(() => axios.post(`${API}/hr/company/departments`, { name }, { headers: h() }), `Department “${name.trim()}” added.`)}
          onRemove={d => window.confirm(`Remove “${d.name}”? Jobs in it keep everything else.`) && call(() => axios.delete(`${API}/hr/company/departments/${d.id}`, { headers: h() }))} />
        <NameList title="Offices" items={company.offices} busy={busy} withCountry
          onAdd={(name, country) => call(() => axios.post(`${API}/hr/company/offices`, { name, country }, { headers: h() }), `Office “${name.trim()}” added.`)}
          onRemove={o => window.confirm(`Remove “${o.name}”? Jobs there keep everything else.`) && call(() => axios.delete(`${API}/hr/company/offices/${o.id}`, { headers: h() }))} />
        <section className={`${card} p-6`} aria-labelledby="default-plan-title">
          <h3 id="default-plan-title" className="font-semibold text-slate-900">Default interview plan</h3>
          <p className="text-sm text-slate-500 mt-0.5 mb-4">New jobs start with this plan. Existing jobs keep their own.</p>
          <StageList stages={stages} onChange={setStages} first={company.default_stages[0]} last={company.default_stages[company.default_stages.length - 1]} idPrefix="default" />
          <button type="button" disabled={busy} onClick={() => call(() => axios.put(`${API}/hr/company/default-stages`, { stages: stages.map(s => s.name) }, { headers: h() }), 'Default interview plan saved.')}
            className="mt-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium px-4 py-2 disabled:opacity-60">Save default plan</button>
        </section>
      </div>
      <RejectionTemplates onNotice={onNotice} />
    </div>
  );
}
