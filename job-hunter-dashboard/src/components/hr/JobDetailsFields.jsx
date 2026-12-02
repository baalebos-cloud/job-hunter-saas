/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Department, office, employment type and openings: shared by "Post a job" and "Edit job".
const inputCls = 'w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 outline-none transition focus:border-emerald-600 focus:ring-4 focus:ring-emerald-600/10';
const labelCls = 'block text-sm font-medium text-slate-700 mb-1.5';

export default function JobDetailsFields({ value, onChange, company, idPrefix = 'job' }) {
  const set = (k, v) => onChange({ ...value, [k]: v });
  const departments = company?.departments || [];
  const offices = company?.offices || [];
  const noneHint = company?.can_manage ? 'Add them in the Company tab.' : 'Your admin adds them in Company settings.';
  return (
    <div className="grid md:grid-cols-2 gap-4">
      <div>
        <label htmlFor={`${idPrefix}-department`} className={labelCls}>Department</label>
        <select id={`${idPrefix}-department`} className={inputCls} value={value.department_id ?? ''}
          onChange={e => set('department_id', e.target.value ? Number(e.target.value) : null)}>
          <option value="">No department</option>
          {departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        {!departments.length && <p className="text-xs text-slate-500 mt-1.5">No departments yet. {noneHint}</p>}
      </div>
      <div>
        <label htmlFor={`${idPrefix}-office`} className={labelCls}>Office</label>
        <select id={`${idPrefix}-office`} className={inputCls} value={value.office_id ?? ''}
          onChange={e => set('office_id', e.target.value ? Number(e.target.value) : null)}>
          <option value="">No office</option>
          {offices.map(o => <option key={o.id} value={o.id}>{o.name}{o.country ? `, ${o.country}` : ''}</option>)}
        </select>
        {!offices.length && <p className="text-xs text-slate-500 mt-1.5">No offices yet. {noneHint}</p>}
      </div>
      <div>
        <label htmlFor={`${idPrefix}-employment`} className={labelCls}>Employment type</label>
        <select id={`${idPrefix}-employment`} className={inputCls} value={value.employment_type || ''}
          onChange={e => set('employment_type', e.target.value || null)}>
          <option value="">Not specified</option>
          {(company?.employment_types || ['Full-time', 'Part-time', 'Contract', 'Internship', 'Temporary']).map(t => <option key={t} value={t}>{t}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={`${idPrefix}-openings`} className={labelCls}>Openings</label>
        <input id={`${idPrefix}-openings`} type="number" min="1" max="999" className={inputCls} value={value.openings ?? ''}
          onChange={e => set('openings', e.target.value === '' ? null : Number(e.target.value))} />
      </div>
    </div>
  );
}

export function StatusSwitch({ value, onChange, allowClosed = true, idPrefix = 'job' }) {
  const options = [['draft', 'Draft'], ['open', 'Open'], ...(allowClosed ? [['closed', 'Closed']] : [])];
  return (
    <div>
      <p id={`${idPrefix}-status-label`} className={labelCls}>Status</p>
      <div role="radiogroup" aria-labelledby={`${idPrefix}-status-label`} className="inline-flex rounded-lg bg-slate-100 p-1 text-sm">
        {options.map(([id, label]) => (
          <button key={id} type="button" role="radio" aria-checked={value === id} onClick={() => onChange(id)}
            className={`px-3 py-1.5 rounded-md font-medium ${value === id ? 'bg-white shadow-sm text-slate-900' : 'text-slate-600 hover:text-slate-900'}`}>{label}</button>
        ))}
      </div>
      <p className="text-xs text-slate-500 mt-1.5">Draft: only your team sees it. Open: on the Baalebos job board and taking applications.
        {allowClosed && ' Closed: off the board; applicants stay in your pipeline.'}</p>
    </div>
  );
}
