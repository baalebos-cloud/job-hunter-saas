/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Rejection email templates (Company tab). Only {first_name}, {job_title} and {company}
// are filled in; the server checks every template and escapes the values.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { Mail, Plus, Trash2 } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const inputCls = 'w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-emerald-600 focus:ring-4 focus:ring-emerald-600/10';
const MAX = 10;

export default function RejectionTemplates({ onNotice }) {
  const [templates, setTemplates] = useState(null);
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    axios.get(`${API}/hr/company/rejection-templates`, { headers: h() })
      .then(r => setTemplates(r.data.templates)).catch(err => setError(errorText(err, 'Templates could not be loaded.')));
  }, []);

  if (!templates) return error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : null;
  const current = templates[active] || templates[0];
  const edit = patch => setTemplates(ts => ts.map((t, i) => (i === active ? { ...t, ...patch } : t)));
  const add = () => { setTemplates(ts => [...ts, { name: `Template ${ts.length + 1}`, subject: current.subject, body: current.body }]); setActive(templates.length); };
  const remove = () => { setTemplates(ts => ts.filter((_, i) => i !== active)); setActive(0); };
  const save = async () => {
    setBusy(true); setError('');
    try {
      const r = await axios.put(`${API}/hr/company/rejection-templates`, { templates }, { headers: h() });
      setTemplates(r.data.templates);
      onNotice({ type: 'success', text: 'Rejection email templates saved.' });
    } catch (err) { setError(errorText(err, 'The templates could not be saved.')); } finally { setBusy(false); }
  };

  return (
    <section className="bg-white rounded-2xl border border-slate-200 p-6" aria-labelledby="templates-title">
      <h3 id="templates-title" className="font-semibold text-slate-900 flex items-center gap-2"><Mail size={17} className="text-slate-500" />Rejection emails</h3>
      <p className="text-sm text-slate-500 mt-0.5">Chosen when someone declines applicants. You can use {'{first_name}'}, {'{job_title}'} and {'{company}'}. The first template is used for automatic declines.</p>
      <div className="mt-4 grid md:grid-cols-[12rem_minmax(0,1fr)] gap-4">
        <div className="space-y-1">
          {templates.map((t, i) => (
            <button key={t.id || i} type="button" onClick={() => setActive(i)} aria-current={i === active}
              className={`block w-full truncate rounded-lg px-3 py-2 text-left text-sm ${i === active ? 'bg-emerald-50 font-medium text-emerald-800' : 'text-slate-600 hover:bg-slate-50'}`}>
              {t.name || 'Untitled'}{i === 0 && <span className="text-xs font-normal text-slate-400"> · default</span>}</button>))}
          <button type="button" onClick={add} disabled={templates.length >= MAX}
            className="mt-1 inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-emerald-700 hover:bg-emerald-50 disabled:opacity-50"><Plus size={15} />Add template</button>
        </div>
        <div className="space-y-3">
          <label className="block text-sm font-medium text-slate-700">Name
            <input className={`${inputCls} mt-1`} value={current.name} maxLength={60} onChange={e => edit({ name: e.target.value })} /></label>
          <label className="block text-sm font-medium text-slate-700">Subject
            <input className={`${inputCls} mt-1`} value={current.subject} maxLength={150} onChange={e => edit({ subject: e.target.value })} /></label>
          <label className="block text-sm font-medium text-slate-700">Message
            <textarea rows={9} className={`${inputCls} mt-1`} value={current.body} maxLength={4000} onChange={e => edit({ body: e.target.value })} /></label>
          {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={save}
              className="rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium px-4 py-2 disabled:opacity-60">{busy ? 'Saving…' : 'Save templates'}</button>
            {templates.length > 1 && (
              <button type="button" onClick={remove} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-600 hover:bg-rose-50 hover:text-rose-700">
                <Trash2 size={15} />Delete this template</button>)}
          </div>
        </div>
      </div>
    </section>
  );
}
