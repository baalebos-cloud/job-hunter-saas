/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Legal matters (matters:read). Contract reviews, partner agreements, takedowns, disputes and other
// work for the Legal department. Changes need matters:manage; legal holds and deleting closed
// matters need matters:admin. Notes and history cannot be edited or deleted. Every file download
// is recorded in the matter's history and the audit log.
import { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { AlertTriangle, CheckCircle2, Clock, Download, Hourglass, Inbox, Lock, Paperclip, Plus, RotateCcw, Trash2, Unlock, X } from 'lucide-react';
import { adminDelete, adminGet, adminPatch, adminPost, message } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, Td, Th, card } from '../ui';

const API_PATH = '/console/matters';
const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const PRIORITY_TONE = { urgent: 'red', high: 'amber', normal: 'slate', low: 'slate' };
const STATUS_TONE = { open: 'blue', in_progress: 'blue', waiting: 'amber', closed: 'green' };
const ACTIONS = { opened: 'Opened', assigned: 'Assigned', updated: 'Updated', note: 'Note', closed: 'Closed', reopened: 'Reopened',
  hold_placed: 'Legal hold placed', hold_lifted: 'Legal hold lifted', file_added: 'File added', file_downloaded: 'File downloaded' };
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:bg-slate-50';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const ACCEPT = '.pdf,.docx,.png,.jpg,.jpeg,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,image/png,image/jpeg';

const fmtDate = (iso) => (iso ? new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  .toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
const fmtTime = (iso) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const size = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

function Due({ item }) {
  if (item.status === 'closed') return <span className="text-xs text-slate-500">Closed {fmtDate(item.closed_at)}</span>;
  if (!item.due_on) return <span className="text-slate-400">No date</span>;
  const d = item.days_left;
  const text = d < 0 ? `Overdue ${-d} day${d === -1 ? '' : 's'}` : d === 0 ? 'Due today' : `${d} day${d === 1 ? '' : 's'}`;
  return <span className="inline-flex flex-col gap-0.5 whitespace-nowrap">{fmtDate(item.due_on)}
    <span className={`text-xs ${d <= 7 ? 'text-rose-600' : 'text-slate-500'}`}>{text}</span></span>;
}

function NewMatter({ data, onDone, onClose }) {
  const [form, setForm] = useState({ kind: 'contract_review', title: '', counterparty: '', priority: 'normal', due_on: '', assignee_id: '', note: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const save = async () => {
    setBusy(true); setError('');
    try {
      const created = await adminPost(API_PATH, { ...form, due_on: form.due_on || null, counterparty: form.counterparty || null,
        assignee_id: form.assignee_id ? Number(form.assignee_id) : null, note: form.note || null });
      onDone(created, `${created.ref} opened.`);
    } catch (err) { setError(message(err, 'The matter could not be opened.')); }
    finally { setBusy(false); }
  };
  return (
    <section className={card} aria-labelledby="new-matter-title">
      <div className="px-5 py-4 flex items-center justify-between border-b border-slate-100">
        <h3 id="new-matter-title" className="font-semibold text-slate-900">New matter</h3>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X size={16} /></button>
      </div>
      <div className="p-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <div className="sm:col-span-2"><label className={label} htmlFor="m-title">Title</label>
          <input id="m-title" className={field} maxLength={200} value={form.title} onChange={e => set('title', e.target.value)}
            placeholder="For example: Hosting provider DPA renewal" /></div>
        <div><label className={label} htmlFor="m-kind">Type</label>
          <select id="m-kind" className={field} value={form.kind} onChange={e => set('kind', e.target.value)}>
            {Object.entries(data.kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        <div><label className={label} htmlFor="m-other">Other side (optional)</label>
          <input id="m-other" className={field} maxLength={200} value={form.counterparty} onChange={e => set('counterparty', e.target.value)}
            placeholder="Company or party" /></div>
        <div><label className={label} htmlFor="m-priority">Priority</label>
          <select id="m-priority" className={field} value={form.priority} onChange={e => set('priority', e.target.value)}>
            {Object.entries(data.priorities).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        <div><label className={label} htmlFor="m-due">Due (optional)</label>
          <input id="m-due" type="date" className={field} value={form.due_on} onChange={e => set('due_on', e.target.value)} /></div>
        <div><label className={label} htmlFor="m-assignee">Assignee (Legal department)</label>
          <select id="m-assignee" className={field} value={form.assignee_id} onChange={e => set('assignee_id', e.target.value)}>
            <option value="">Unassigned</option>
            {data.assignees.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></div>
        <div className="sm:col-span-2"><label className={label} htmlFor="m-note">First note (internal, optional)</label>
          <textarea id="m-note" rows={2} maxLength={4000} className={field} value={form.note} onChange={e => set('note', e.target.value)} /></div>
        {error && <p className="sm:col-span-2 lg:col-span-3 text-sm text-rose-700">{error}</p>}
        <div className="sm:col-span-2 lg:col-span-3 flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={!form.title.trim()} onClick={save}>Open matter</Button>
        </div>
      </div>
    </section>
  );
}

function Detail({ id, data, onChanged, onDeleted, onClose, confirm }) {
  const [item, setItem] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const ref = useRef(null);
  const fileInput = useRef(null);

  useEffect(() => {
    setItem(null);
    adminGet(`${API_PATH}/${id}`).then(setItem).catch(err => setError(message(err, 'The matter could not be loaded.')));
  }, [id]);
  useEffect(() => { ref.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' }); }, [id]);

  const run = async (key, fn, done) => {
    setBusy(key); setError('');
    try { const next = await fn(); setItem(next); onChanged(done); return next; }
    catch (err) { setError(message(err, 'That did not work.')); throw err; }
    finally { setBusy(''); }
  };
  const errText = (err) => message(err, 'That did not work.');

  if (!item) return <section ref={ref} className={`${card} p-5`}>{error ? <Banner>{error}</Banner> : <Spinner />}</section>;
  const closed = item.status === 'closed';
  const editable = item.can_manage && !closed;
  const patch = (body, done) => run('patch', () => adminPatch(`${API_PATH}/${id}`, body), done).catch(() => {});

  const addNote = () => run('note', () => adminPost(`${API_PATH}/${id}/notes`, { text: note }), 'Note added.')
    .then(() => setNote('')).catch(() => {});
  const upload = async (file) => {
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    await run('file', () => adminPost(`${API_PATH}/${id}/files`, form), `${file.name} added.`).catch(() => {});
    if (fileInput.current) fileInput.current.value = '';
  };
  const download = async (f) => {
    setBusy(`dl-${f.id}`); setError('');
    try {
      const res = await axios.get(`${API}${API_PATH}/${id}/files/${f.id}`, {
        headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }, responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const link = Object.assign(document.createElement('a'), { href: url, download: f.filename });
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setItem(await adminGet(`${API_PATH}/${id}`));
    } catch (err) { setError(message(err, 'The file could not be downloaded.')); }
    finally { setBusy(''); }
  };
  const close = () => confirm({
    title: `Close ${item.ref}?`, body: 'The outcome is kept in the matter history. You can reopen it later with a reason.',
    reasonLabel: 'Outcome (required)', confirmLabel: 'Close matter', errorText: errText,
    onConfirm: (text) => run('close', () => adminPost(`${API_PATH}/${id}/close`, { text }), `${item.ref} closed.`),
  });
  const reopen = () => confirm({
    title: `Reopen ${item.ref}?`, reasonLabel: 'Reason (required)', confirmLabel: 'Reopen', errorText: errText,
    onConfirm: (text) => run('reopen', () => adminPost(`${API_PATH}/${id}/reopen`, { text }), `${item.ref} reopened.`),
  });
  const hold = (on) => confirm({
    title: on ? `Place a legal hold on ${item.ref}?` : `Lift the legal hold on ${item.ref}?`,
    body: on ? 'While the hold is on, this matter, its history and its files cannot be deleted.' : 'The matter can be deleted again once it is closed.',
    reasonLabel: 'Reason (required)', confirmLabel: on ? 'Place hold' : 'Lift hold', errorText: errText,
    onConfirm: (reason) => run('hold', () => adminPost(`${API_PATH}/${id}/hold`, { on, reason }), on ? 'Legal hold placed.' : 'Legal hold lifted.'),
  });
  const remove = () => confirm({
    title: `Delete ${item.ref} permanently?`, tone: 'red',
    body: `This deletes the matter, its history and ${item.files.length} file${item.files.length === 1 ? '' : 's'}. It cannot be undone. The deletion itself stays in the audit log.`,
    confirmLabel: 'Delete matter', errorText: errText,
    onConfirm: async () => { await adminDelete(`${API_PATH}/${id}`); onDeleted(`${item.ref} deleted.`); },
  });

  return (
    <section ref={ref} className={`${card} min-w-0`} aria-labelledby="matter-title">
      <div className="px-5 py-4 flex items-start justify-between gap-3 border-b border-slate-100">
        <div className="min-w-0">
          <h3 id="matter-title" className="font-semibold text-slate-900">{item.ref} · {item.title}</h3>
          <p className="text-xs text-slate-500">{item.kind_label} · opened {fmtDate(item.created_at)}{item.created_by ? ` by ${item.created_by}` : ''}
            {item.counterparty ? ` · other side: ${item.counterparty}` : ''}</p>
          {item.legal_hold && <div className="mt-2"><Chip tone="violet"><Lock size={11} /> Legal hold</Chip></div>}
        </div>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X size={16} /></button>
      </div>
      <div className="p-5 space-y-4">
        {error && <Banner onClose={() => setError('')}>{error}</Banner>}
        {closed && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <span className="font-semibold">Closed {fmtDate(item.closed_at)}.</span> {item.outcome_note}</div>}
        <div className="grid grid-cols-2 gap-3">
          <div><label className={label} htmlFor="md-status">Status</label>
            <select id="md-status" className={field} value={item.status} disabled={!editable || !!busy}
              onChange={e => patch({ status: e.target.value }, 'Status updated.')}>
              {Object.entries(data.statuses).filter(([k]) => k !== 'closed' || closed).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><label className={label} htmlFor="md-priority">Priority</label>
            <select id="md-priority" className={field} value={item.priority} disabled={!editable || !!busy}
              onChange={e => patch({ priority: e.target.value }, 'Priority updated.')}>
              {Object.entries(data.priorities).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><label className={label} htmlFor="md-assignee">Assignee (Legal only)</label>
            <select id="md-assignee" className={field} value={item.assignee_id ?? ''} disabled={!editable || !!busy}
              onChange={e => patch({ assignee_id: e.target.value ? Number(e.target.value) : null }, 'Assignee updated.')}>
              <option value="">Unassigned</option>
              {data.assignees.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
              {item.assignee_id && !data.assignees.some(a => a.id === item.assignee_id) && <option value={item.assignee_id}>{item.assignee}</option>}
            </select></div>
          <div><label className={label} htmlFor="md-due">Due</label>
            <input id="md-due" type="date" className={field} value={item.due_on || ''} disabled={!editable || !!busy}
              onChange={e => patch({ due_on: e.target.value || null }, 'Due date updated.')} /></div>
        </div>

        <div>
          <div className={label}>Attachments <span className="font-normal text-slate-500">(PDF, DOCX, PNG, JPG · up to 10 MB)</span></div>
          {item.files.length === 0 ? <p className="text-sm text-slate-500">No files yet.</p> : (
            <ul className="space-y-1.5">
              {item.files.map(f => (
                <li key={f.id} className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-slate-800">{f.filename}</div>
                    <div className="text-xs text-slate-500">{size(f.size_bytes)} · added by {f.uploaded_by || 'a former team member'} · downloaded {f.download_count} time{f.download_count === 1 ? '' : 's'}</div>
                  </div>
                  <Button size="sm" variant="ghost" icon={Download} busy={busy === `dl-${f.id}`} onClick={() => download(f)}>Download</Button>
                </li>))}
            </ul>)}
          {editable && <>
            <input ref={fileInput} type="file" accept={ACCEPT} className="hidden" onChange={e => upload(e.target.files?.[0])} />
            <Button size="sm" variant="ghost" icon={Paperclip} busy={busy === 'file'} className="mt-2" onClick={() => fileInput.current?.click()}>Add file</Button>
          </>}
          <p className="mt-1 text-xs text-slate-500">Every download is recorded below and in the audit log.</p>
        </div>

        <div>
          <div className={label}>Internal notes and history</div>
          <ol className="space-y-2">
            {item.events.map((e, i) => (
              <li key={i} className="flex gap-3 text-sm">
                <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-emerald-500" aria-hidden="true" />
                <span className="min-w-0"><span className="font-medium text-slate-800">{ACTIONS[e.action] || e.action}</span>
                  <span className="text-slate-500"> · {fmtTime(e.at)}{e.by ? ` · ${e.by}` : ''}</span>
                  {e.note && <span className="block whitespace-pre-wrap break-words text-slate-600">{e.note}</span>}</span>
              </li>))}
          </ol>
        </div>

        {editable && <div>
          <label className={label} htmlFor="md-note">Add an internal note</label>
          <textarea id="md-note" rows={3} maxLength={4000} className={field} value={note} onChange={e => setNote(e.target.value)}
            placeholder="Staff only, never emailed. Notes cannot be edited or deleted." />
        </div>}
        <div className="flex flex-wrap gap-2">
          {editable && <Button busy={busy === 'note'} disabled={!note.trim()} onClick={addNote}>Add note</Button>}
          {item.can_admin && <Button icon={item.legal_hold ? Unlock : Lock} busy={busy === 'hold'} onClick={() => hold(!item.legal_hold)}>
            {item.legal_hold ? 'Lift legal hold' : 'Place legal hold'}</Button>}
          {editable && <Button variant="primary" icon={CheckCircle2} busy={busy === 'close'} onClick={close}>Close matter…</Button>}
          {closed && item.can_manage && <Button icon={RotateCcw} busy={busy === 'reopen'} onClick={reopen}>Reopen</Button>}
          {closed && item.can_admin && !item.legal_hold && <Button variant="danger" icon={Trash2} onClick={remove}>Delete…</Button>}
        </div>
        {editable && <p className="text-xs text-slate-500">Closing needs an outcome note.</p>}
      </div>
    </section>
  );
}

const FILTERS = [['open', 'All open'], ['mine', 'Mine'], ['contract_review', 'Contract review'], ['partner_agreement', 'Partner agreement'],
  ['takedown', 'Takedown'], ['dispute', 'Dispute'], ['other', 'Other'], ['closed', 'Closed']];

export default function MattersTab({ notify, confirm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState('open');
  const [version, setVersion] = useState(0);

  const load = useCallback(() => adminGet(API_PATH).then(setData)
    .catch(err => setError(message(err, 'Legal matters could not be loaded.'))), []);
  useEffect(() => { load(); }, [load]);

  if (error && !data) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const s = data.summary;
  const rows = data.items.filter(i => {
    if (filter === 'closed') return i.status === 'closed';
    if (i.status === 'closed') return false;
    if (filter === 'mine') return i.assignee_id === data.me;
    return filter === 'open' || i.kind === filter;
  });
  const changed = (text) => { if (text) notify?.(text); load(); };

  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      {s.overdue > 0 && <Banner tone="red"><span className="inline-flex items-center gap-2 font-semibold"><AlertTriangle size={16} />
        {s.overdue} matter{s.overdue === 1 ? ' is' : 's are'} past the due date.</span></Banner>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Open" value={s.open} icon={Inbox} />
        <Stat label="Urgent or high" value={s.urgent_or_high} icon={AlertTriangle} highlight={s.urgent_or_high > 0} />
        <Stat label="Due in 7 days or less" value={s.due_7_days} icon={Clock} highlight={s.due_7_days > 0} />
        <Stat label="Waiting on the other side" value={s.waiting} icon={Hourglass} />
        <Stat label="Closed, last 90 days" value={s.closed_90_days} icon={CheckCircle2} />
      </div>
      {creating && <NewMatter data={data} onClose={() => setCreating(false)}
        onDone={(created, text) => { setCreating(false); setFilter('open'); setOpen(created.id); changed(text); }} />}
      <div className={`grid gap-4 ${open ? '2xl:grid-cols-[minmax(0,1fr)_400px]' : ''}`}>
        <section className={`${card} min-w-0`}>
          <SectionHeader title="Legal matters"
            subtitle="Contract reviews, partner agreements, takedowns and disputes. Visible to the Legal department only.">
            {data.can_manage && <Button variant="primary" icon={Plus} onClick={() => { setCreating(true); setOpen(null); }}>New matter</Button>}
          </SectionHeader>
          <div className="px-5 pb-3 flex flex-wrap gap-2" role="group" aria-label="Filter matters">
            {FILTERS.map(([key, text]) => (
              <button key={key} type="button" onClick={() => setFilter(key)} aria-pressed={filter === key}
                className={`rounded-full border px-3 py-1 text-xs font-medium ${filter === key ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>
                {text}</button>))}
          </div>
          {rows.length === 0 ? <Empty>{data.items.length === 0 ? 'No legal matters yet.' : 'No matters match this filter.'}</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[700px]">
                <thead><tr><Th>Ref</Th><Th>Matter</Th><Th>Type</Th><Th>Priority</Th><Th>Status</Th><Th>Due</Th><Th>Assignee</Th></tr></thead>
                <tbody>
                  {rows.map(item => (
                    <tr key={item.id} onClick={() => { setOpen(item.id); setCreating(false); }}
                      className={`cursor-pointer hover:bg-slate-50 ${open === item.id ? 'bg-emerald-50/50' : ''}`}>
                      <Td><button type="button" className="font-medium text-slate-900 hover:underline whitespace-nowrap">{item.ref}</button></Td>
                      <Td className="text-slate-800">{item.title}{item.counterparty && <div className="text-xs text-slate-500">{item.counterparty}</div>}</Td>
                      <Td className="text-slate-600">{item.kind_label}</Td>
                      <Td><Chip tone={PRIORITY_TONE[item.priority]}>{item.priority_label}</Chip></Td>
                      <Td><span className="inline-flex flex-col items-start gap-1"><Chip tone={STATUS_TONE[item.status]}>{item.status_label}</Chip>
                        {item.legal_hold && <Chip tone="violet"><Lock size={11} /> Legal hold</Chip>}</span></Td>
                      <Td><Due item={item} /></Td>
                      <Td className="text-slate-700">{item.assignee || <span className="text-slate-400">Unassigned</span>}</Td>
                    </tr>))}
                </tbody>
              </table>
            </div>)}
        </section>
        {open && <Detail key={`${open}-${version}`} id={open} data={data} confirm={confirm}
          onClose={() => setOpen(null)} onChanged={changed}
          onDeleted={(text) => { setOpen(null); setVersion(v => v + 1); changed(text); }} />}
      </div>
    </div>
  );
}
