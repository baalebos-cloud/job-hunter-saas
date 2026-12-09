/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Compliance register (compliance:read; editing needs compliance:manage). Each entry has an
// owner from the Legal team, a status, a review date and the features it covers. Every
// change is kept. "Add suggested entries" only adds names, marked Not assessed.
import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, ClipboardCheck, History, Plus, Save, Sparkles, Trash2, X } from 'lucide-react';
import { adminGet, adminPost, adminPut, message } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Td, Th, card } from '../ui';

const API_PATH = '/console/compliance/register';
const STATUS_TONE = { not_assessed: 'slate', in_progress: 'blue', at_risk: 'amber', compliant: 'green' };
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const BLANK = { title: '', source: '', owner_id: '', status: 'not_assessed', review_date: '', features: [], notes: '', evidence: [] };
const FIELD_NAMES = { title: 'Title', source: 'Source', owner: 'Owner', status: 'Status', review_date: 'Review date',
  features: 'Applies to', notes: 'Notes', evidence: 'Evidence' };

const fmtDate = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');

function dueText(item) {
  if (item.days_left == null) return 'No review date';
  if (item.days_left < 0) return `Overdue by ${-item.days_left} day${item.days_left === -1 ? '' : 's'}`;
  if (item.days_left === 0) return 'Due today';
  return `In ${item.days_left} day${item.days_left === 1 ? '' : 's'}`;
}

function describe(changes, data) {
  if (changes.created) return 'Created the entry';
  const show = (key, v) => {
    if (v == null || v === '' || (Array.isArray(v) && !v.length)) return 'empty';
    if (key === 'status') return data.statuses[v] || v;
    if (key === 'features') return v.map(f => data.features[f] || f).join(', ');
    if (key === 'review_date') return fmtDate(v);
    if (key === 'evidence') return `${v.length} link${v.length === 1 ? '' : 's'}`;
    if (key === 'notes') return 'updated';
    return String(v);
  };
  return Object.entries(changes).map(([key, [from, to]]) => (key === 'notes'
    ? 'Edited the notes' : `${FIELD_NAMES[key] || key}: ${show(key, from)} → ${show(key, to)}`)).join(' · ');
}

function Editor({ data, item, onSaved, onClose }) {
  const editable = data.can_manage;
  const [form, setForm] = useState(() => (item ? {
    title: item.title, source: item.source || '', owner_id: item.owner_id ?? '', status: item.status,
    review_date: item.review_date || '', features: item.features, notes: item.notes || '', evidence: item.evidence,
  } : BLANK));
  const [history, setHistory] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  useEffect(() => {
    if (!item) return;
    adminGet(`${API_PATH}/${item.id}/history`).then(setHistory).catch(() => setHistory([]));
  }, [item]);

  const save = async () => {
    setBusy(true); setError('');
    const body = { ...form, owner_id: form.owner_id === '' ? null : Number(form.owner_id),
      review_date: form.review_date || null, evidence: form.evidence.filter(e => e.url.trim()) };
    try {
      const res = item ? await adminPut(`${API_PATH}/${item.id}`, body) : await adminPost(API_PATH, body);
      onSaved(res, item ? 'Entry saved.' : 'Entry added.');
    } catch (err) { setError(message(err, 'The entry could not be saved.')); }
    finally { setBusy(false); }
  };

  return (
    <section className={`${card}`} aria-labelledby="compliance-editor-title">
      <div className="px-5 py-4 flex items-center justify-between border-b border-slate-100">
        <h3 id="compliance-editor-title" className="font-semibold text-slate-900">{item ? item.title : 'New entry'}</h3>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X size={16} /></button>
      </div>
      <fieldset disabled={!editable || busy} className="p-5 grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2"><label className={label} htmlFor="c-title">Title</label>
          <input id="c-title" className={field} value={form.title} onChange={e => set('title', e.target.value)} placeholder="e.g. EU AI Act" /></div>
        <div className="sm:col-span-2"><label className={label} htmlFor="c-source">Source (law or rule)</label>
          <input id="c-source" className={field} value={form.source} onChange={e => set('source', e.target.value)} placeholder="e.g. Regulation (EU) 2024/1689" /></div>
        <div><label className={label} htmlFor="c-owner">Owner</label>
          <select id="c-owner" className={field} value={form.owner_id} onChange={e => set('owner_id', e.target.value)}>
            <option value="">No owner yet</option>
            {data.owners.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
          </select></div>
        <div><label className={label} htmlFor="c-status">Status</label>
          <select id="c-status" className={field} value={form.status} onChange={e => set('status', e.target.value)}>
            {Object.entries(data.statuses).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select></div>
        <div><label className={label} htmlFor="c-date">Next review</label>
          <input id="c-date" type="date" className={field} value={form.review_date} onChange={e => set('review_date', e.target.value)} />
          <p className="mt-1 text-[11px] text-slate-500">The owner is emailed 14 and 3 days before.</p></div>
        <div><span className={label}>Applies to</span>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(data.features).map(([id, name]) => {
              const on = form.features.includes(id);
              return (
                <button key={id} type="button" aria-pressed={on}
                  onClick={() => set('features', on ? form.features.filter(f => f !== id) : [...form.features, id])}
                  className={`rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${on ? 'bg-emerald-50 text-emerald-800 ring-emerald-200' : 'bg-white text-slate-600 ring-slate-200 hover:bg-slate-50'}`}>
                  {name}</button>);
            })}
          </div></div>
        <div className="sm:col-span-2"><label className={label} htmlFor="c-notes">Notes and evidence</label>
          <textarea id="c-notes" rows={5} className={field} value={form.notes} onChange={e => set('notes', e.target.value)}
            placeholder="What was checked, what is left, decisions taken." /></div>
        <div className="sm:col-span-2">
          <span className={label}>Evidence links</span>
          <div className="space-y-2">
            {form.evidence.map((link, i) => (
              <div key={i} className="flex gap-2">
                <input aria-label="Link name" className={`${field} sm:w-48`} value={link.label} placeholder="Name"
                  onChange={e => set('evidence', form.evidence.map((l, j) => (j === i ? { ...l, label: e.target.value } : l)))} />
                <input aria-label="Link address" className={field} value={link.url} placeholder="https://"
                  onChange={e => set('evidence', form.evidence.map((l, j) => (j === i ? { ...l, url: e.target.value } : l)))} />
                {editable && <button type="button" aria-label="Remove link" onClick={() => set('evidence', form.evidence.filter((_, j) => j !== i))}
                  className="rounded-lg p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"><Trash2 size={15} /></button>}
              </div>))}
            {editable && <Button size="sm" icon={Plus} onClick={() => set('evidence', [...form.evidence, { label: '', url: '' }])}>Add link</Button>}
          </div>
        </div>
      </fieldset>
      {error && <div className="px-5 pb-3"><Banner>{error}</Banner></div>}
      {editable && (
        <div className="px-5 pb-5 flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" icon={Save} busy={busy} onClick={save}>{item ? 'Save changes' : 'Add entry'}</Button>
        </div>)}
      {item && (
        <div className="border-t border-slate-100 px-5 py-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5"><History size={14} />History</h4>
          {!history ? <div className="py-3"><Spinner /></div> : (
            <ol className="mt-2 space-y-2">
              {history.map((h, i) => (
                <li key={i} className="text-[13px] text-slate-700">
                  <span className="text-slate-500">{new Date(h.at).toLocaleString()} · {h.by || 'Former member'}:</span> {describe(h.changes, data)}
                </li>))}
            </ol>)}
        </div>)}
    </section>
  );
}

export default function ComplianceTab({ notify }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);       // null | 'new' | item id
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => adminGet(API_PATH).then(setData)
    .catch(err => setError(message(err, 'The compliance register could not be loaded.'))), []);
  useEffect(() => { load(); }, [load]);

  const addSuggested = async () => {
    setBusy(true);
    try {
      const res = await adminPost(`${API_PATH}/suggested`);
      setData(res);
      notify?.(res.added ? `Added ${res.added} suggested entr${res.added === 1 ? 'y' : 'ies'}, marked Not assessed.` : 'All suggested entries are already in the register.');
    } catch (err) { setError(message(err, 'Suggested entries could not be added.')); }
    finally { setBusy(false); }
  };

  if (error && !data) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const overdue = data.items.filter(i => i.overdue);
  const current = typeof open === 'number' ? data.items.find(i => i.id === open) : null;

  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      {overdue.length > 0 && (
        <Banner tone="red"><span className="inline-flex items-center gap-2 font-semibold"><AlertTriangle size={16} />
          {overdue.length} entr{overdue.length === 1 ? 'y is' : 'ies are'} past the review date:</span>{' '}
          {overdue.map(i => i.title).join(', ')}</Banner>)}
      <section className={card}>
        <SectionHeader title="Compliance register"
          subtitle="Laws and rules Baalebos must meet, who owns each one and when it is next reviewed. Statuses are set by people, never by the app.">
          {data.can_manage && <>
            <Button icon={Sparkles} busy={busy} onClick={addSuggested}>Add suggested entries</Button>
            <Button variant="primary" icon={Plus} onClick={() => setOpen('new')}>Add entry</Button>
          </>}
        </SectionHeader>
        {data.items.length === 0 ? (
          <Empty>No entries yet.{data.can_manage ? ' Add one, or start from the suggested list (names only; your counsel fills in the rest).' : ''}</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead><tr><Th>Obligation</Th><Th>Owner</Th><Th>Status</Th><Th>Next review</Th><Th>Applies to</Th></tr></thead>
              <tbody>
                {data.items.map(item => (
                  <tr key={item.id} onClick={() => setOpen(item.id)} className={`cursor-pointer hover:bg-slate-50 ${open === item.id ? 'bg-emerald-50/50' : ''}`}>
                    <Td><button type="button" className="text-left font-medium text-slate-900 hover:underline">{item.title}</button>
                      {item.source && <div className="text-xs text-slate-500">{item.source}</div>}</Td>
                    <Td className="text-slate-700">{item.owner_name || <span className="text-slate-400">No owner</span>}</Td>
                    <Td><Chip tone={STATUS_TONE[item.status]}>{item.status_label}</Chip></Td>
                    <Td><div className={item.overdue ? 'font-semibold text-rose-700' : 'text-slate-700'}>{fmtDate(item.review_date)}</div>
                      <div className={`text-xs ${item.overdue ? 'text-rose-600' : 'text-slate-500'}`}>{dueText(item)}</div></Td>
                    <Td className="text-xs text-slate-600">{item.features.map(f => data.features[f]).join(', ') || '—'}</Td>
                  </tr>))}
              </tbody>
            </table>
          </div>)}
      </section>
      {open && (
        <Editor key={open} data={data} item={current} onClose={() => setOpen(null)}
          onSaved={(res, text) => { setData(res); setOpen(null); notify?.(text); }} />)}
      {!data.can_manage && (
        <p className="text-xs text-slate-500 flex items-center gap-1.5"><ClipboardCheck size={14} />You can read the register. General Counsel, the Compliance Officer and the Privacy Officer can edit it.</p>)}
    </div>
  );
}
