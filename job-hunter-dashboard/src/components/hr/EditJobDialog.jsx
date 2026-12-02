/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Edit a posted job's details and status (Draft / Open / Closed).
import { useEffect, useState } from 'react';
import axios from 'axios';
import { X } from 'lucide-react';
import { errorText } from '../../lib/session';
import JobDetailsFields, { StatusSwitch } from './JobDetailsFields';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const inputCls = 'w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 outline-none transition focus:border-emerald-600 focus:ring-4 focus:ring-emerald-600/10';
const labelCls = 'block text-sm font-medium text-slate-700 mb-1.5';

export default function EditJobDialog({ job, company, onClose, onSaved }) {
  const [form, setForm] = useState({
    title: job.title || '', location: job.location || '', salary_range: job.salary_range || '', description: job.description || '',
    department_id: job.department_id ?? null, office_id: job.office_id ?? null, employment_type: job.employment_type || null,
    openings: job.openings ?? 1, status: job.job_status || (job.is_active ? 'open' : 'closed'),
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const close = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  const save = async (e) => {
    e.preventDefault();
    setSaving(true); setError('');
    try {
      await axios.put(`${API}/hr/jobs/${job.id}`, form, { headers: h() });
      onSaved(`“${form.title}” saved${form.status !== (job.job_status || 'open') ? ` and ${form.status === 'open' ? 'opened' : form.status === 'closed' ? 'closed' : 'moved to drafts'}` : ''}.`);
    } catch (err) { setError(errorText(err, 'The job could not be saved.')); setSaving(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-slate-900/50 backdrop-blur-sm p-4 flex items-center justify-center">
      <form onSubmit={save} role="dialog" aria-modal="true" aria-labelledby="edit-job-title" className="bg-white rounded-2xl w-full max-w-2xl max-h-[90vh] flex flex-col shadow-2xl">
        <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-slate-200">
          <div><h2 id="edit-job-title" className="font-semibold text-slate-900">Edit job</h2>
            <p className="text-sm text-slate-500">Changes show on the job board straight away. Application form and hiring team have their own buttons.</p></div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X size={18} /></button>
        </div>
        <div className="p-6 overflow-y-auto space-y-4">
          <div><label htmlFor="edit-title" className={labelCls}>Job title</label>
            <input id="edit-title" required className={inputCls} value={form.title} onChange={e => set('title', e.target.value)} /></div>
          <div className="grid md:grid-cols-2 gap-4">
            <div><label htmlFor="edit-location" className={labelCls}>Location</label>
              <input id="edit-location" required className={inputCls} value={form.location} onChange={e => set('location', e.target.value)} /></div>
            <div><label htmlFor="edit-salary" className={labelCls}>Salary range <span className="font-normal text-slate-500">(optional)</span></label>
              <input id="edit-salary" className={inputCls} placeholder="Any currency, e.g. €60k–70k / year" value={form.salary_range} onChange={e => set('salary_range', e.target.value)} /></div>
          </div>
          <JobDetailsFields value={form} onChange={setForm} company={company} idPrefix="edit" />
          <div><label htmlFor="edit-description" className={labelCls}>Job description</label>
            <textarea id="edit-description" required rows={8} className={`${inputCls} resize-y`} value={form.description} onChange={e => set('description', e.target.value)} /></div>
          <StatusSwitch value={form.status} onChange={v => set('status', v)} idPrefix="edit" />
        </div>
        <div className="px-6 py-4 border-t border-slate-200 flex flex-wrap items-center justify-end gap-3">
          {error && <p role="alert" className="mr-auto text-sm text-rose-700">{error}</p>}
          <button type="button" onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-100">Cancel</button>
          <button type="submit" disabled={saving} className="rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium px-5 py-2.5 disabled:opacity-60">{saving ? 'Saving…' : 'Save job'}</button>
        </div>
      </form>
    </div>
  );
}
