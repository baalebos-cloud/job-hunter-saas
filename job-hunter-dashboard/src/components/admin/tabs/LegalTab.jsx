/* eslint-disable react/prop-types -- the project does not use the prop-types package */
import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { CalendarClock, Check, ExternalLink, FileText, Lock, Save, Send, Undo2, X } from 'lucide-react';
import { adminGet, message } from '../adminApi';
import { Banner, Button, Chip, SectionHeader, Spinner, card } from '../ui';
import LegalText from '../../site/LegalText';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const headers = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const day = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '');
const STEPS = [['draft', 'Draft'], ['in_review', 'In review'], ['approved', 'Approved'], ['published', 'Published']];
const STATUS_TONE = { draft: 'violet', in_review: 'blue', approved: 'green' };
// datetime-local value for an ISO time (local clock) and back to ISO (UTC).
const localInput = (date) => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const toIso = (value) => (value ? new Date(value).toISOString() : null);

function Workflow({ status }) {
  const at = status ? STEPS.findIndex(([s]) => s === status) : 3;
  return (
    <ol className="flex flex-wrap items-center gap-1.5 text-xs" aria-label="Review workflow">
      {STEPS.map(([key, label], i) => (
        <li key={key} className="flex items-center gap-1.5">
          <span aria-current={i === at ? 'step' : undefined}
            className={`px-2 py-1 rounded-full border ${i === at ? 'bg-slate-900 text-white border-slate-900' : i < at ? 'bg-emerald-50 text-emerald-800 border-emerald-200' : 'bg-white text-slate-500 border-slate-200'}`}>{label}</span>
          {i < STEPS.length - 1 && <span className="text-slate-300" aria-hidden="true">→</span>}
        </li>))}
    </ol>
  );
}

function PublishPanel({ doc, onCancel, onDone }) {
  const [form, setForm] = useState({ note: doc.working?.note || '', material: false, mode: 'now', at: localInput(new Date(Date.now() + 86400000)), effective: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));
  const go = async () => {
    setBusy(true); setError('');
    try {
      const body = { note: form.note, material: form.material, effective_at: form.effective ? toIso(`${form.effective}T00:00`) : null,
        scheduled_for: form.mode === 'later' ? toIso(form.at) : null };
      onDone((await axios.post(`${API}/console/legal/${doc.slug}/publish`, body, { headers: headers() })).data,
        form.mode === 'later' ? `${doc.title} scheduled for ${when(toIso(form.at))}.` : `${doc.title} published.`);
    } catch (err) { setError(message(err, 'The document could not be published.')); }
    finally { setBusy(false); }
  };
  return (
    <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 space-y-3 text-sm">
      <h3 className="font-semibold text-slate-900">Publish version {(doc.published_version || 0) + 1}</h3>
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <label className="block">What changed <span className="text-slate-500">(shown in the history and in any notice)</span>
        <input value={form.note} onChange={set('note')} maxLength={255} placeholder="e.g. Added the dispute resolution clause"
          className="mt-1 w-full border border-slate-200 rounded-lg px-3 py-2 bg-white" /></label>
      <fieldset className="flex flex-wrap gap-4">
        <legend className="sr-only">When</legend>
        <label className="flex items-center gap-2"><input type="radio" name="when" value="now" checked={form.mode === 'now'} onChange={set('mode')} />Publish now</label>
        <label className="flex items-center gap-2"><input type="radio" name="when" value="later" checked={form.mode === 'later'} onChange={set('mode')} />Schedule</label>
        {form.mode === 'later' && <input type="datetime-local" aria-label="Publish at" value={form.at} onChange={set('at')} className="border border-slate-200 rounded-lg px-2 py-1 bg-white" />}
      </fieldset>
      <label className="block">Effective date <span className="text-slate-500">(optional; defaults to the day it goes live)</span>
        <input type="date" value={form.effective} onChange={set('effective')} className="mt-1 block border border-slate-200 rounded-lg px-3 py-2 bg-white" /></label>
      <label className="flex items-start gap-2">
        <input type="checkbox" checked={form.material} onChange={set('material')} className="mt-0.5 h-4 w-4 accent-emerald-700" />
        <span><strong>Material change.</strong> Members who joined before it goes live see a banner until they close it, and get one email{['employer-terms', 'dpa'].includes(doc.slug) ? ' (employers only)' : ''}.</span>
      </label>
      <div className="flex gap-2">
        <Button variant="primary" icon={form.mode === 'later' ? CalendarClock : Send} busy={busy} onClick={go}>{form.mode === 'later' ? 'Schedule' : 'Publish now'}</Button>
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    </div>
  );
}

// Team console -> Legal: documents move Draft -> In review -> Approved -> Published.
// What each person can do comes from the server (doc.can); the server checks again.
export default function LegalTab({ notify, confirm }) {
  const [docs, setDocs] = useState(null);
  const [slug, setSlug] = useState('terms');
  const [draft, setDraft] = useState({ title: '', body: '' });
  const [view, setView] = useState('edit');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [publishing, setPublishing] = useState(false);
  const doc = docs?.find(d => d.slug === slug);
  const dirty = doc && (draft.title !== doc.title || draft.body !== doc.body);
  const editable = Boolean(doc?.can.edit);

  const load = useCallback(() => adminGet('/console/legal').then(setDocs).catch(err => setError(message(err, 'Legal documents could not be loaded.'))), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (doc) setDraft({ title: doc.title, body: doc.body }); }, [doc]);
  useEffect(() => { setPublishing(false); setError(''); }, [slug]);
  useEffect(() => { if (doc) setView(doc.can.edit ? 'edit' : 'preview'); }, [doc?.slug, doc?.can.edit]); // eslint-disable-line react-hooks/exhaustive-deps

  const replace = (updated) => setDocs(ds => ds.map(d => (d.slug === updated.slug ? updated : d)));
  const post = (action, body = {}) => axios.post(`${API}/console/legal/${slug}/${action}`, body, { headers: headers() }).then(r => r.data);
  const run = async (key, fn, done) => {
    setBusy(key); setError('');
    try { replace(await fn()); if (done) notify(done); }
    catch (err) { setError(message(err, 'That did not work. Please try again.')); }
    finally { setBusy(''); }
  };
  const saveDraft = () => axios.put(`${API}/console/legal/${slug}`, draft, { headers: headers() }).then(r => r.data);
  const save = () => run('save', saveDraft, 'Draft saved. Visitors still see the published version.');
  const submit = () => run('submit', async () => { if (dirty) replace(await saveDraft()); return post('submit'); }, 'Submitted for review.');
  const sendBack = () => confirm({
    title: 'Send back to the author?', body: 'The version returns to Draft with your note so the author can fix it.',
    confirmLabel: 'Send back', reasonLabel: 'What needs to change (required)', reasonPlaceholder: 'e.g. Add the refund window in days',
    errorText: (err) => message(err, 'It could not be sent back.'),
    onConfirm: async (note) => { replace(await post('reject', { note: note || '' })); notify('Sent back to the author.'); },
  });

  if (!docs) return error ? <Banner>{error}</Banner> : <Spinner />;
  const placeholders = (draft.body.match(/\[[^\]]+\]/g) || []).length;
  const w = doc.working;
  const offSite = !doc.published_version && !doc.has_starter;
  const subtitle = doc.published_version
    ? `Version ${doc.published_version} live since ${when(doc.published_at)} · effective ${day(doc.effective_at)}`
    : offSite ? 'Not on the site yet: it appears once a version is published' : 'Not published yet: visitors see the starter draft, marked as pending legal review';
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[16rem_minmax(0,1fr)] gap-4 items-start">
      <nav className={`${card} p-2`} aria-label="Legal documents">
        {docs.map(d => (
          <button key={d.slug} type="button" onClick={() => setSlug(d.slug)} aria-current={d.slug === slug ? 'page' : undefined}
            className={`w-full text-left px-3 py-2.5 rounded-lg ${d.slug === slug ? 'bg-emerald-50 text-emerald-800' : 'hover:bg-slate-50'}`}>
            <div className="flex items-center gap-2 text-sm font-medium"><FileText size={15} />{d.title}</div>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {d.published_version ? <Chip tone="green">v{d.published_version} live</Chip> : <Chip tone="amber">{d.has_starter ? 'Not published' : 'Off the site'}</Chip>}
              {d.status && <Chip tone={STATUS_TONE[d.status]}>{d.working?.scheduled_for ? 'Scheduled' : d.status_label}</Chip>}
            </div>
          </button>))}
      </nav>
      <section className={`${card} overflow-hidden`}>
        <SectionHeader title={doc.title} subtitle={subtitle}>
          {!offSite && <a href={`/legal/${slug}`} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900">Public page <ExternalLink size={13} /></a>}
        </SectionHeader>
        <div className="px-5 pb-5 space-y-3">
          <Workflow status={doc.status} />
          {error && <Banner onClose={() => setError('')}>{error}</Banner>}
          {w?.review_note && w.status === 'draft' && <Banner tone="amber"><strong>Sent back:</strong> {w.review_note}</Banner>}
          {w && w.status !== 'draft' && (
            <p className="text-sm text-slate-600">
              {w.submitted_by && <>Submitted by {w.submitted_by} {when(w.submitted_at)}. </>}
              {w.approved_by && <>Approved by {w.approved_by} {when(w.approved_at)}. </>}
              {w.scheduled_for && <strong className="text-slate-900">Goes live {when(w.scheduled_for)}{w.material ? ', with a change notice' : ''}.</strong>}
            </p>)}
          {doc.status === 'in_review' && doc.own_version && doc.can.reject && <p className="text-sm text-slate-600">You wrote or submitted this version, so a second person approves it.</p>}
          {!editable && doc.status && doc.can.withdraw && <p className="flex items-center gap-1.5 text-sm text-slate-600"><Lock size={14} />Locked while {doc.status === 'approved' ? 'approved' : 'in review'}. Withdraw it to make changes.</p>}
          {editable && placeholders > 0 && <p className="rounded-lg bg-amber-50 border border-amber-200 p-2.5 text-sm text-amber-900">{placeholders} [bracketed] placeholder{placeholders > 1 ? 's' : ''} still to fill in, such as the company name, address or refund window.</p>}
          {editable
            ? <input aria-label="Title" value={draft.title} onChange={e => setDraft(d => ({ ...d, title: e.target.value }))} maxLength={120}
                className="w-full text-lg font-semibold border border-slate-200 rounded-lg px-3 py-2" />
            : <h2 className="text-lg font-semibold">{draft.title}</h2>}
          {editable && (
            <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-sm">
              {[['edit', 'Edit'], ['preview', 'Preview']].map(([id, label]) => (
                <button key={id} type="button" onClick={() => setView(id)} className={`px-3 py-1 rounded-md ${view === id ? 'bg-white shadow-sm font-medium' : 'text-slate-600'}`}>{label}</button>))}
            </div>)}
          {editable && view === 'edit'
            ? <textarea aria-label="Document text" value={draft.body} onChange={e => setDraft(d => ({ ...d, body: e.target.value }))} rows={24}
                placeholder={doc.has_starter ? '' : 'Paste the text your legal counsel wrote. Baalebos does not write legal text.'}
                className="w-full font-mono text-[13px] leading-6 border border-slate-200 rounded-lg p-3" />
            : <div className="border border-slate-200 rounded-lg p-5 max-h-[38rem] overflow-y-auto">
                {draft.body ? <LegalText source={draft.body} /> : <p className="text-sm text-slate-500">No text yet.</p>}</div>}
          {editable && <p className="text-xs text-slate-500">Formatting: <code>## Heading</code>, <code>- bullet</code>, <code>**bold**</code>, and tables with <code>|</code>.</p>}
          {publishing && doc.can.publish
            ? <PublishPanel doc={doc} onCancel={() => setPublishing(false)} onDone={(updated, text) => { replace(updated); setPublishing(false); notify(text); }} />
            : (
              <div className="flex flex-wrap items-center gap-2">
                {editable && <Button icon={Save} busy={busy === 'save'} disabled={!dirty} onClick={save}>Save draft</Button>}
                {(doc.can.submit || (editable && dirty)) && <Button variant="dark" icon={Send} busy={busy === 'submit'} onClick={submit}>Submit for review</Button>}
                {doc.can.approve && <Button variant="primary" icon={Check} busy={busy === 'approve'} onClick={() => run('approve', () => post('approve'), 'Approved. It can now be published.')}>Approve</Button>}
                {doc.can.reject && <Button icon={X} onClick={sendBack}>Send back</Button>}
                {doc.can.publish && <Button variant="primary" icon={Send} onClick={() => setPublishing(true)}>Publish…</Button>}
                {doc.can.cancel_schedule && <Button icon={CalendarClock} busy={busy === 'cancel'} onClick={() => run('cancel', () => post('cancel-schedule'), 'Schedule cancelled.')}>Cancel schedule</Button>}
                {doc.can.withdraw && <Button variant="ghost" icon={Undo2} busy={busy === 'withdraw'} onClick={() => run('withdraw', () => post('withdraw'), 'Withdrawn to Draft.')}>Withdraw</Button>}
                {doc.draft_updated_at && <span className="text-xs text-slate-500">Draft saved {when(doc.draft_updated_at)}{w?.edited_by ? ` by ${w.edited_by}` : ''}</span>}
                {!Object.values(doc.can).some(Boolean) && !editable && <span className="text-xs text-slate-500">Read only for your role.</span>}
              </div>)}
          {doc.history.length > 0 && (
            <div className="pt-3 border-t border-slate-100">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Version history</h3>
              <ul className="mt-2 text-sm divide-y divide-slate-100">{doc.history.map(h => (
                <li key={h.version} className="py-2 flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-medium">v{h.version}</span>
                  <Chip tone={h.status === 'published' ? 'green' : 'slate'}>{h.status === 'published' ? 'Live' : 'Archived'}</Chip>
                  {h.material && <Chip tone="amber">Material change</Chip>}
                  <span className="text-slate-600">Published {when(h.published_at)} · effective {day(h.effective_at)}</span>
                  {h.note && <span className="w-full text-slate-700">{h.note}</span>}
                  <span className="w-full text-xs text-slate-500">{[h.edited_by && `Written by ${h.edited_by}`, h.approved_by && `approved by ${h.approved_by}`, h.published_by && `published by ${h.published_by}`].filter(Boolean).join(', ')}</span>
                </li>))}</ul>
            </div>)}
        </div>
      </section>
    </div>
  );
}
