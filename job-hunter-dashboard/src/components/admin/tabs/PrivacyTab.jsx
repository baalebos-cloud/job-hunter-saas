/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Privacy requests (privacy:manage). Access, deletion, correction and objection requests from
// the profile, the public form (counted once the person confirms their email) or logged by staff.
// The legal deadline is 30 days from verification and can be extended once with a reason.
// Requesters appear with a masked email only.
import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CalendarClock, CheckCircle2, Clock, Inbox, Plus, ShieldCheck, X } from 'lucide-react';
import { adminGet, adminPost, message } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, Td, Th, card } from '../ui';

const API_PATH = '/console/privacy/requests';
const STATUS_TONE = { awaiting_verification: 'slate', verified: 'green', in_progress: 'blue', completed: 'green', refused: 'red' };
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const ACTIONS = { received: 'Received', verified: 'Email confirmed', assigned: 'Assigned', extended: 'Deadline extended',
  completed: 'Completed', refused: 'Refused', downloaded: 'Data downloaded' };
const OPEN = ['verified', 'in_progress'];

const fmtDate = (iso) => (iso ? new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  .toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');

function Due({ item }) {
  if (item.status === 'awaiting_verification') return <span className="text-slate-500">Starts on confirmation</span>;
  if (!OPEN.includes(item.status)) return <span className="text-slate-500">Closed {fmtDate(item.closed_at)}</span>;
  const d = item.days_left;
  const tone = d < 0 ? 'red' : d <= 7 ? 'red' : d <= 14 ? 'amber' : 'slate';
  const text = d < 0 ? `Overdue ${-d} day${d === -1 ? '' : 's'}` : d === 0 ? 'Due today' : `${d} day${d === 1 ? '' : 's'}`;
  return <span className="inline-flex flex-col gap-0.5"><Chip tone={tone}>{text}</Chip>
    <span className="text-xs text-slate-500">{fmtDate(item.due_on)}{item.extended ? ' · extended' : ''}</span></span>;
}

function LogRequest({ kinds, onDone, onClose }) {
  const [form, setForm] = useState({ email: '', kind: 'access', details: '', received_on: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const save = async () => {
    setBusy(true); setError('');
    try {
      await adminPost(API_PATH, { ...form, received_on: form.received_on || null, details: form.details || null });
      onDone('Request logged. The person was emailed a receipt with the deadline.');
    } catch (err) { setError(message(err, 'The request could not be logged.')); }
    finally { setBusy(false); }
  };
  return (
    <section className={card} aria-labelledby="log-title">
      <div className="px-5 py-4 flex items-center justify-between border-b border-slate-100">
        <h3 id="log-title" className="font-semibold text-slate-900">Log a request received by email or post</h3>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X size={16} /></button>
      </div>
      <div className="p-5 grid gap-4 sm:grid-cols-2">
        <p className="sm:col-span-2 text-sm text-slate-600">Only log a request after you have checked it really comes from the person, for example by replying from our support address to the email on their account.</p>
        <div><label className={label} htmlFor="p-email">Their email</label>
          <input id="p-email" type="email" className={field} value={form.email} onChange={e => set('email', e.target.value)} /></div>
        <div><label className={label} htmlFor="p-kind">Request</label>
          <select id="p-kind" className={field} value={form.kind} onChange={e => set('kind', e.target.value)}>
            {Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        <div><label className={label} htmlFor="p-received">Received on (if not today)</label>
          <input id="p-received" type="date" className={field} value={form.received_on} onChange={e => set('received_on', e.target.value)} /></div>
        <div className="sm:col-span-2"><label className={label} htmlFor="p-details">What they asked for</label>
          <textarea id="p-details" rows={3} maxLength={4000} className={field} value={form.details} onChange={e => set('details', e.target.value)} /></div>
        {error && <p className="sm:col-span-2 text-sm text-rose-700">{error}</p>}
        <div className="sm:col-span-2 flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" busy={busy} disabled={!form.email} onClick={save}>Log request</Button>
        </div>
      </div>
    </section>
  );
}

function Detail({ item, handlers, onChanged, onClose, confirm }) {
  const [events, setEvents] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const open = OPEN.includes(item.status);
  const ref = useRef(null);
  useEffect(() => { ref.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' }); }, [item.id]);

  useEffect(() => {
    adminGet(`${API_PATH}/${item.id}/timeline`).then(r => setEvents(r.events)).catch(() => setEvents([]));
  }, [item]);

  const post = async (action, body, done) => {
    setBusy(action); setError('');
    try { onChanged(await adminPost(`${API_PATH}/${item.id}/${action}`, body), done); }
    catch (err) { setError(message(err, 'That did not work.')); throw err; }
    finally { setBusy(''); }
  };
  const errText = (err) => message(err, 'That did not work.');
  const extend = () => confirm({
    title: `Extend ${item.ref} by two months?`,
    body: 'You can do this once. The reason is emailed to the person, as the law requires.',
    reasonLabel: 'Reason (at least 10 characters)', confirmLabel: 'Extend deadline', errorText: errText,
    onConfirm: (reason) => post('extend', { reason }, 'Deadline extended. The person was emailed the reason.'),
  });
  const refuse = () => confirm({
    title: `Refuse ${item.ref}?`, tone: 'red',
    body: 'The request closes and the reason is emailed to the person, with their right to complain to a data protection authority.',
    reasonLabel: 'Reason sent to the person (at least 10 characters)', confirmLabel: 'Refuse request', errorText: errText,
    onConfirm: (reason) => post('refuse', { reason }, 'Request refused. The person was emailed the reason.'),
  });
  const complete = () => {
    const body = { note: note.trim() || null };
    if (item.kind !== 'erasure' || !item.has_account) {
      post('complete', body, 'Request completed. The person was emailed.').catch(() => {});
      return;
    }
    confirm({
      title: `Delete this account for ${item.ref}?`, tone: 'red',
      body: <>This permanently deletes the account, resumes, applications, Studio documents, photos and support tickets. It cannot be undone.
        {item.paid_plan && <span className="block mt-2 font-semibold text-amber-800">The {item.paid_plan.plan} plan is cancelled in Stripe first, so they are not charged again. No refund is issued automatically.</span>}</>,
      confirmLabel: 'Delete account', errorText: errText,
      onConfirm: () => post('complete', body, 'Account deleted and the person was emailed.'),
    });
  };

  const needsNote = ['rectification', 'objection'].includes(item.kind) || !item.has_account;
  const completeLabel = { access: 'Send data copy', erasure: 'Delete account…', rectification: 'Mark corrected', objection: 'Mark done' }[item.kind];

  return (
    <section ref={ref} className={card} aria-labelledby="pr-title">
      <div className="px-5 py-4 flex items-start justify-between border-b border-slate-100">
        <div>
          <h3 id="pr-title" className="font-semibold text-slate-900">{item.ref} · {item.kind_label}</h3>
          <p className="text-xs text-slate-500">{item.requester} · {item.source_label} · received {fmtDate(item.received_at)}
            {item.due_on && ` · due ${fmtDate(item.due_on)}`}</p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X size={16} /></button>
      </div>
      <div className="p-5 space-y-4">
        {error && <Banner onClose={() => setError('')}>{error}</Banner>}
        {!item.has_account && open && <Banner tone="amber">No account matches this email. Complete it with a note (for example, that we hold no data about them) or refuse it with a reason.</Banner>}
        {item.paid_plan && open && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <span className="font-semibold">Paid plan active:</span> {item.paid_plan.plan} ({item.paid_plan.status}).
            {item.kind === 'erasure' && ' Deleting the account cancels it in Stripe first, so they are not charged again. No refund is issued automatically.'}
          </div>)}
        {item.details && <div><div className={label}>What they asked for</div>
          <p className="text-sm text-slate-700 whitespace-pre-wrap rounded-lg bg-slate-50 p-3">{item.details}</p></div>}
        {item.extension_reason && <p className="text-sm text-slate-600"><span className="font-semibold">Extended:</span> {item.extension_reason}</p>}
        {item.outcome_note && <p className="text-sm text-slate-600"><span className="font-semibold">Note sent to the person:</span> {item.outcome_note}</p>}
        <div>
          <div className={label}>Timeline</div>
          {!events ? <Spinner /> : (
            <ol className="space-y-2">
              {events.map((e, i) => (
                <li key={i} className="flex gap-3 text-sm">
                  <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-emerald-500" aria-hidden="true" />
                  <span><span className="font-medium text-slate-800">{ACTIONS[e.action] || e.action}</span>
                    <span className="text-slate-500"> · {fmtDate(e.at)}{e.by ? ` · ${e.by}` : ''}</span>
                    {e.note && <span className="block text-slate-600">{e.note}</span>}</span>
                </li>))}
            </ol>)}
        </div>
        {open && (
          <div className="space-y-3 border-t border-slate-100 pt-4">
            <div className="max-w-xs"><label className={label} htmlFor="pr-owner">Owner</label>
              <select id="pr-owner" className={field} value={item.owner_id ?? ''} disabled={!!busy}
                onChange={e => e.target.value && post('assign', { owner_id: Number(e.target.value) }, 'Owner updated.').catch(() => {})}>
                <option value="">Unassigned</option>
                {handlers.map(h => <option key={h.id} value={h.id}>{h.name}</option>)}</select></div>
            <div><label className={label} htmlFor="pr-note">Note to the person {needsNote ? '(required)' : '(optional)'}</label>
              <textarea id="pr-note" rows={3} maxLength={1000} className={field} value={note} onChange={e => setNote(e.target.value)}
                placeholder={item.kind === 'rectification' ? 'What we corrected.' : item.kind === 'objection' ? 'What we stopped, for example weekly job emails.' : 'Optional message included in the completion email.'} /></div>
            <div className="flex flex-wrap gap-2">
              <Button variant={item.kind === 'erasure' ? 'danger' : 'primary'} icon={CheckCircle2} busy={busy === 'complete'}
                disabled={needsNote && !note.trim()} onClick={complete}>{completeLabel}</Button>
              {!item.extended && <Button icon={CalendarClock} busy={busy === 'extend'} onClick={extend}>Extend deadline</Button>}
              <Button variant="ghost" busy={busy === 'refuse'} onClick={refuse}>Refuse with reason</Button>
            </div>
            {item.kind === 'access' && item.has_account && <p className="text-xs text-slate-500">The person gets a download link that works once and expires in 7 days.</p>}
          </div>)}
      </div>
    </section>
  );
}

export default function PrivacyTab({ notify, confirm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(null);
  const [logging, setLogging] = useState(false);

  const load = useCallback(() => adminGet(API_PATH).then(setData)
    .catch(err => setError(message(err, 'Privacy requests could not be loaded.'))), []);
  useEffect(() => { load(); }, [load]);

  if (error && !data) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const s = data.summary;
  const current = data.items.find(i => i.id === open);

  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      {s.overdue > 0 && <Banner tone="red"><span className="inline-flex items-center gap-2 font-semibold"><AlertTriangle size={16} />
        {s.overdue} request{s.overdue === 1 ? ' is' : 's are'} past the legal deadline.</span></Banner>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Open" value={s.open} icon={Inbox} />
        <Stat label="Due in 7 days or less" value={s.due_soon} icon={Clock} highlight={s.due_soon > 0} />
        <Stat label="Overdue" value={s.overdue} icon={AlertTriangle} highlight={s.overdue > 0} />
        <Stat label="Waiting for the person to confirm" value={s.awaiting_verification} icon={ShieldCheck} />
        <Stat label="Closed, last 90 days" value={s.closed_90_days} icon={CheckCircle2} />
      </div>
      <div className={`grid gap-4 ${current ? '2xl:grid-cols-[minmax(0,1fr)_420px]' : ''}`}>
        <section className={`${card} min-w-0`}>
          <SectionHeader title="Privacy requests"
            subtitle="Access, deletion, correction and objection requests. Deadline: 30 days from confirmation (GDPR Art. 12), extendable once with a reason.">
            <Button variant="primary" icon={Plus} onClick={() => { setLogging(true); setOpen(null); }}>Log a request</Button>
          </SectionHeader>
          {data.items.length === 0 ? <Empty>No privacy requests yet.</Empty> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px]">
                <thead><tr><Th>Ref</Th><Th>Request</Th><Th>Requester</Th><Th>Source</Th><Th>Status</Th><Th>Due</Th><Th>Owner</Th></tr></thead>
                <tbody>
                  {data.items.map(item => (
                    <tr key={item.id} onClick={() => { setOpen(item.id); setLogging(false); }}
                      className={`cursor-pointer hover:bg-slate-50 ${open === item.id ? 'bg-emerald-50/50' : ''}`}>
                      <Td><button type="button" className="font-medium text-slate-900 hover:underline whitespace-nowrap">{item.ref}</button></Td>
                      <Td className="text-slate-700">{item.kind_label}</Td>
                      <Td className="text-slate-700">{item.requester}{!item.has_account && <div className="text-xs text-slate-500">No account</div>}</Td>
                      <Td className="text-slate-600">{item.source_label}</Td>
                      <Td><Chip tone={STATUS_TONE[item.status]}>{item.status_label}</Chip></Td>
                      <Td><Due item={item} /></Td>
                      <Td className="text-slate-700">{item.owner || <span className="text-slate-400">Unassigned</span>}</Td>
                    </tr>))}
                </tbody>
              </table>
            </div>)}
        </section>
        {current && <Detail key={`${current.id}-${current.status}-${current.owner_id}-${current.due_on}`} item={current} handlers={data.handlers}
          confirm={confirm} onClose={() => setOpen(null)}
          onChanged={(_, text) => { notify?.(text); load(); }} />}
      </div>
      {logging && <LogRequest kinds={data.kinds} onClose={() => setLogging(false)}
        onDone={(text) => { setLogging(false); notify?.(text); load(); }} />}
    </div>
  );
}
