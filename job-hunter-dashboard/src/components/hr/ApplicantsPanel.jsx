/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Applicants for one job: a list (sort, filter, bulk actions) and a board of the job's
// hiring stages with drag and drop. People decide; a score never declines anyone. The
// only automatic decline is a missed must-have answer, when the employer switched it on,
// and it can be undone here before the email goes out.
import { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import {
  CalendarPlus, Check, Gift, ChevronDown, ChevronLeft, Columns3, Eye, FileText, List, ShieldAlert, ShieldCheck, Undo2, X, XCircle,
} from 'lucide-react';
import { errorText } from '../../lib/session';
import { ReadabilityBadge } from '../common/AtsReadability';
import ScheduleDialog from './ScheduleDialog';
import { InterviewsPanel, NextInterview, ScorecardChip } from './Interviews';
import { OfferChip, OfferDialog, OffersPanel } from './Offers';
import { AiInterviewChip, AiInterviewPanel } from './AiInterview';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const card = 'bg-white rounded-2xl border border-slate-200';
const DECLINED = 'declined';

const answerText = (v) => (v == null || v === '' ? 'Not provided' : Array.isArray(v) ? v.join(', ') : v === 'yes' ? 'Yes' : v === 'no' ? 'No' : String(v));
const isLink = (v) => typeof v === 'string' && v.startsWith('https://');
const initials = (name) => (name || '?').split(' ').map(p => p[0]).join('').slice(0, 2).toUpperCase();
const firstName = (app) => ((app.details?.full_name || app.applicant_name || '').split(' ')[0]) || 'there';

function hoursLeft(due) {
  const ms = new Date(due).getTime() - Date.now();
  if (!(ms > 0)) return 'shortly';
  const hours = Math.ceil(ms / 3600000);
  return hours <= 1 ? 'within the hour' : `in ${hours}h`;
}

function fill(text, values) {
  return text.replace(/{(first_name|job_title|company)}/g, (_, k) => values[k]);
}

/** Must-have result: met, or which answers missed. */
function ScreeningChip({ screening }) {
  if (!screening?.checked) return null;
  if (screening.passed) {
    return <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700"><ShieldCheck size={12} />Meets must-haves</span>;
  }
  const missed = screening.failed.map(f => f.label).join(', ');
  return (
    <span title={screening.failed.map(f => `${f.label}: answered ${answerText(f.answer)}, needed ${f.expected}`).join('\n')}
      className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 max-w-full">
      <ShieldAlert size={12} className="shrink-0" /><span className="truncate">Missed: {missed}</span>
    </span>
  );
}

function Requirements({ items }) {
  if (!items?.length) return null;
  const met = items.filter(r => r.matched).length;
  return (
    <div className="mt-3 rounded-xl border border-slate-200 p-4">
      <p className="text-sm font-medium text-slate-800">Job requirements shown on the resume <span className="font-normal text-slate-500">({met} of {items.length})</span></p>
      <ul className="mt-2 grid sm:grid-cols-2 gap-x-4 gap-y-1.5">
        {items.map((r, i) => (
          <li key={i} className="flex items-start gap-2 text-sm">
            {r.matched ? <Check size={15} className="mt-0.5 shrink-0 text-emerald-600" aria-label="Shown" />
              : <X size={15} className="mt-0.5 shrink-0 text-slate-400" aria-label="Not shown" />}
            <span className={r.matched ? 'text-slate-800' : 'text-slate-500'}>{r.requirement}
              <span className="text-xs text-slate-400"> · {r.priority}{r.match === 'equivalent' ? ' · equivalent skill' : ''}</span></span>
          </li>))}
      </ul>
      <p className="mt-2 text-xs text-slate-400">Read from the resume against the job description. Check the resume itself before deciding.</p>
    </div>
  );
}

function AnswersPanel({ app }) {
  const d = app.details || {};
  const rows = [['Phone', d.phone], ['Country', d.country], ...(app.answers || []).map(a => [a.label, a.value])];
  return (
    <dl className="mt-3 grid sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)] gap-x-4 gap-y-2 rounded-xl bg-slate-50 p-4 text-sm">
      {rows.filter(([, v]) => v !== undefined).map(([label, value], i) => (
        <div key={i} className="contents">
          <dt className="text-slate-500">{label}</dt>
          <dd className={`break-words whitespace-pre-line ${value == null || value === '' ? 'text-slate-400' : 'text-slate-900'}`}>
            {isLink(value) ? <a href={value} target="_blank" rel="noopener noreferrer nofollow" className="text-emerald-700 hover:underline">{value}</a> : answerText(value)}
          </dd>
        </div>))}
    </dl>
  );
}

/** Declined: why, when the email goes (or went), and Undo. */
function DeclineNote({ app, canMove, onUndo, busy }) {
  if (app.status !== 'rejected') return null;
  const auto = app.decline_reason === 'knockout';
  const email = app.decline_email_due_at ? `Email sends ${hoursLeft(app.decline_email_due_at)}`
    : app.decline_email_sent_at ? 'Email sent' : 'No email sent';
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl bg-rose-50/70 px-3 py-2 text-sm text-rose-900">
      <XCircle size={15} className="shrink-0" />
      <span>{auto ? 'Declined automatically: missed a must-have answer' : 'Declined'} · {email}</span>
      {canMove && (
        <button type="button" onClick={() => onUndo(app)} disabled={busy}
          className="ml-auto inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-xs font-medium text-rose-800 hover:bg-rose-50 disabled:opacity-50">
          <Undo2 size={13} />Undo</button>)}
    </div>
  );
}

function DeclineDialog({ apps, job, company, templates, onCancel, onConfirm, busy, error }) {
  const [templateId, setTemplateId] = useState(templates[0]?.id || '');
  const [send, setSend] = useState(true);
  const template = templates.find(t => t.id === templateId) || templates[0];
  const sample = apps[0];
  const values = { first_name: firstName(sample), job_title: job?.title || 'the role', company: job?.company || company || 'the employer' };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true" aria-labelledby="decline-title">
      <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl max-h-[90vh] overflow-y-auto">
        <h2 id="decline-title" className="text-lg font-semibold text-slate-900">
          Decline {apps.length === 1 ? sample.applicant_name : `${apps.length} applicants`}</h2>
        <p className="mt-1 text-sm text-slate-500">You can undo this from the applicant list. If you send an email, it goes out now.</p>
        <label className="mt-4 flex items-center gap-2 text-sm text-slate-800">
          <input type="checkbox" className="accent-emerald-600" checked={send} onChange={e => setSend(e.target.checked)} />Send a decline email</label>
        {send && template && (<>
          <label className="mt-3 block text-sm font-medium text-slate-700" htmlFor="decline-template">Template</label>
          <select id="decline-template" value={templateId} onChange={e => setTemplateId(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm">
            {templates.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
          <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm">
            <p className="text-xs text-slate-500">Preview for {sample.applicant_name}{apps.length > 1 ? ' (each person gets their own name)' : ''}</p>
            <p className="mt-1 font-medium text-slate-900">{fill(template.subject, values)}</p>
            <p className="mt-2 whitespace-pre-line text-slate-700">{fill(template.body, values)}</p>
          </div>
        </>)}
        {error && <p role="alert" className="mt-3 text-sm text-rose-700">{error}</p>}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={onCancel} className="rounded-xl border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">Cancel</button>
          <button type="button" disabled={busy} onClick={() => onConfirm({ send_email: send, template_id: send ? template?.id : null })}
            className="rounded-xl bg-rose-700 px-4 py-2 text-sm font-medium text-white hover:bg-rose-800 disabled:opacity-50">
            {busy ? 'Declining…' : `Decline${send ? ' and email' : ''}`}</button>
        </div>
      </div>
    </div>
  );
}

export default function ApplicantsPanel({ job, applications, canMove, canOffer, aiEnabled, company, onBack, onReload, onNotice, viewResume, loadingResume, resumeError }) {
  const [view, setView] = useState('list');
  const [plan, setPlan] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [sort, setSort] = useState('newest');
  const [show, setShow] = useState('all');
  const [answerFilter, setAnswerFilter] = useState('');
  const [selected, setSelected] = useState(new Set());
  const [open, setOpen] = useState(null);
  const [declining, setDeclining] = useState(null);   // { apps, error }
  const [busy, setBusy] = useState(false);
  const [dragOver, setDragOver] = useState(null);
  const [scheduling, setScheduling] = useState(null);   // { app, existing? }
  const [offering, setOffering] = useState(null);       // app
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!job?.id) return;
    setSelected(new Set()); setOpen(null); setAnswerFilter(''); setShow('all');
    axios.get(`${API}/hr/jobs/${job.id}/plan`, { headers: h() }).then(r => setPlan(r.data.stages || [])).catch(() => setPlan([]));
  }, [job?.id]);
  useEffect(() => {
    axios.get(`${API}/hr/company/rejection-templates`, { headers: h() }).then(r => setTemplates(r.data.templates || [])).catch(() => setTemplates([]));
  }, []);

  const hasScreening = applications.some(a => a.screening?.checked);
  const yesNoLabels = [...new Set(applications.flatMap(a => (a.answers || []).filter(x => x.type === 'yes_no').map(x => x.label)))];
  const shown = useMemo(() => {
    let list = applications.filter(a => {
      if (show === 'active' && a.status === 'rejected') return false;
      if (show === 'meets' && !(a.screening?.checked && a.screening.passed)) return false;
      if (show === 'missed' && !(a.screening?.checked && !a.screening.passed)) return false;
      if (show === 'declined' && a.status !== 'rejected') return false;
      if (show === 'hired' && a.status !== 'hired') return false;
      if (answerFilter) {
        const [label, value] = answerFilter.split('||');
        if (!(a.answers || []).some(x => x.label === label && x.value === value)) return false;
      }
      return true;
    });
    const num = v => (typeof v === 'number' ? v : -1);
    if (sort === 'match') list = [...list].sort((a, b) => num(b.ats_score) - num(a.ats_score));
    if (sort === 'readability') list = [...list].sort((a, b) => num(b.readability?.score) - num(a.readability?.score));
    return list;
  }, [applications, show, answerFilter, sort]);

  const run = async (fn, okText) => {
    setBusy(true);
    try {
      const r = await fn();
      if (okText) onNotice({ type: 'success', text: typeof okText === 'function' ? okText(r.data) : okText });
      setSelected(new Set());
      await onReload();
      return true;
    } catch (err) {
      onNotice({ type: 'error', text: errorText(err, 'That change could not be saved. Please try again.') });
      return false;
    } finally { setBusy(false); }
  };

  const moveTo = (apps, stageId) => {
    if (stageId === DECLINED) { setDeclining({ apps: apps.filter(a => a.status !== 'rejected'), error: '' }); return; }
    const target = plan.find(s => s.id === Number(stageId));
    if (!target) return;
    const ids = apps.filter(a => !(a.stage_id === target.id && a.status !== 'rejected')).map(a => a.application_id);
    if (!ids.length) return;
    run(() => (ids.length === 1
      ? axios.patch(`${API}/hr/applications/${ids[0]}/stage`, { stage_id: target.id }, { headers: h() })
      : axios.post(`${API}/hr/jobs/${job.id}/applications/bulk`, { application_ids: ids, action: 'move', stage_id: target.id }, { headers: h() })),
    `${ids.length === 1 ? '1 applicant' : `${ids.length} applicants`} moved to ${target.name}.`);
  };

  const confirmDecline = async (choice) => {
    const ids = declining.apps.map(a => a.application_id);
    if (!ids.length) { setDeclining(null); return; }
    const ok = await run(() => axios.post(`${API}/hr/jobs/${job.id}/applications/bulk`,
      { application_ids: ids, action: 'reject', ...choice }, { headers: h() }),
    d => `${d.updated === 1 ? '1 applicant' : `${d.updated} applicants`} declined${choice.send_email ? ` · ${d.emails_sent} email${d.emails_sent === 1 ? '' : 's'} sent` : ''}.`);
    if (ok) setDeclining(null);
  };

  const undo = (app) => run(() => axios.post(`${API}/hr/applications/${app.application_id}/undo-decline`, {}, { headers: h() }),
    d => d.message);

  const stageValue = a => (a.status === 'rejected' ? DECLINED : String(a.stage_id ?? plan[0]?.id ?? ''));
  const toggle = id => setSelected(s => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const selectedApps = applications.filter(a => selected.has(a.application_id));
  const allShownSelected = shown.length > 0 && shown.every(a => selected.has(a.application_id));

  const StageSelect = ({ app, compact }) => (
    <>
      <label className="sr-only" htmlFor={`stage-${app.application_id}`}>Stage for {app.applicant_name}</label>
      <select id={`stage-${app.application_id}`} value={stageValue(app)} disabled={busy}
        onChange={e => moveTo([app], e.target.value)}
        className={`rounded-xl border border-slate-300 bg-white text-slate-700 outline-none focus:border-emerald-600 ${compact ? 'px-2 py-1 text-xs w-full' : 'px-3 py-2 text-sm'}`}>
        {plan.map(s => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
        <option value={DECLINED}>Declined</option>
      </select>
    </>
  );

  const hasInterviewStage = plan.some(s => s.kind === 'interview');
  const afterSchedule = async (text) => {
    setScheduling(null); onNotice({ type: 'success', text }); setReloadKey(k => k + 1); await onReload();
  };

  const columns = [...plan.map(s => ({ id: String(s.id), name: s.name })), { id: DECLINED, name: 'Declined' }];
  const inColumn = col => shown.filter(a => stageValue(a) === col);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <button onClick={onBack} className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ChevronLeft size={16} />All postings</button>
        <h3 className="text-lg font-semibold text-slate-900">{job?.title || 'Applicants'}</h3>
        <span className="text-sm text-slate-500">{applications.length} applicant{applications.length === 1 ? '' : 's'}</span>
        <div role="radiogroup" aria-label="View" className="ml-auto inline-flex rounded-xl bg-slate-100 p-0.5">
          {[['list', 'List', List], ['board', 'Board', Columns3]].map(([id, label, Icon]) => (
            <button key={id} type="button" role="radio" aria-checked={view === id} onClick={() => setView(id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium ${view === id ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
              <Icon size={15} />{label}</button>))}
        </div>
      </div>
      <p className="text-sm text-slate-500">The match score is a screening aid based on the resume and the job description, not a verified qualification or a hiring decision. Nobody is declined because of a score.</p>

      {applications.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
          <label className="inline-flex items-center gap-2">Show
            <select value={show} onChange={e => setShow(e.target.value)} aria-label="Show applicants" className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700">
              <option value="all">Everyone</option>
              <option value="active">In progress</option>
              {hasScreening && <option value="meets">Meets must-haves</option>}
              {hasScreening && <option value="missed">Missed a must-have</option>}
              <option value="hired">Hired</option>
              <option value="declined">Declined</option>
            </select></label>
          {yesNoLabels.length > 0 && (
            <select value={answerFilter} onChange={e => setAnswerFilter(e.target.value)} aria-label="Filter applicants by answer"
              className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700">
              <option value="">Any answers</option>
              {yesNoLabels.flatMap(label => ['yes', 'no'].map(v => (
                <option key={`${label}||${v}`} value={`${label}||${v}`}>{label} Answered {v === 'yes' ? 'Yes' : 'No'}</option>)))}
            </select>)}
          {view === 'list' && (
            <label className="inline-flex items-center gap-2">Sort
              <select value={sort} onChange={e => setSort(e.target.value)} aria-label="Sort applicants" className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700">
                <option value="newest">Newest first</option>
                <option value="match">Best job match</option>
                <option value="readability">ATS readability</option>
              </select></label>)}
          {(show !== 'all' || answerFilter) && <span className="text-slate-500">{shown.length} of {applications.length}</span>}
        </div>)}

      {canMove && selected.size > 0 && (
        <div className="sticky top-2 z-10 flex flex-wrap items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm">
          <span className="font-medium text-emerald-900">{selected.size} selected</span>
          <select defaultValue="" disabled={busy} aria-label="Move selected applicants to a stage"
            onChange={e => { if (e.target.value) moveTo(selectedApps, e.target.value); e.target.value = ''; }}
            className="rounded-lg border border-emerald-300 bg-white px-2.5 py-1.5 text-sm">
            <option value="">Move to…</option>
            {plan.map(s => <option key={s.id} value={String(s.id)}>{s.name}</option>)}
          </select>
          <button type="button" disabled={busy} onClick={() => moveTo(selectedApps, DECLINED)}
            className="rounded-lg border border-rose-200 bg-white px-3 py-1.5 font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50">Decline…</button>
          <button type="button" onClick={() => setSelected(new Set())} className="ml-auto text-emerald-800 hover:underline">Clear</button>
        </div>)}

      {resumeError && <p role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-4 py-3 text-sm text-rose-800">{resumeError}</p>}

      {applications.length === 0 ? (
        <div className={`${card} border-dashed p-12 text-center`}>
          <p className="font-medium text-slate-900">No applicants yet</p>
          <p className="text-sm text-slate-500 mt-1">New applications appear here as candidates apply.</p>
        </div>
      ) : view === 'board' ? (
        <div className="flex gap-3 overflow-x-auto pb-2" aria-label="Hiring stages board">
          {columns.map(col => {
            const items = inColumn(col.id);
            return (
              <section key={col.id} aria-label={col.name}
                onDragOver={e => { if (canMove) { e.preventDefault(); setDragOver(col.id); } }}
                onDragLeave={() => setDragOver(d => (d === col.id ? null : d))}
                onDrop={e => {
                  e.preventDefault(); setDragOver(null);
                  const app = applications.find(a => String(a.application_id) === e.dataTransfer.getData('text/plain'));
                  if (app && stageValue(app) !== col.id) moveTo([app], col.id);
                }}
                className={`w-64 shrink-0 rounded-2xl border p-2.5 ${dragOver === col.id ? 'border-emerald-400 bg-emerald-50/60' : col.id === DECLINED ? 'border-rose-100 bg-rose-50/40' : 'border-slate-200 bg-slate-50'}`}>
                <h4 className="flex items-center justify-between px-1 pb-2 text-sm font-semibold text-slate-800">{col.name}
                  <span className="rounded-full bg-white px-2 py-0.5 text-xs font-medium text-slate-500">{items.length}</span></h4>
                <div className="space-y-2 min-h-16">
                  {items.map(app => (
                    <article key={app.application_id} draggable={canMove && !busy}
                      onDragStart={e => e.dataTransfer.setData('text/plain', String(app.application_id))}
                      className={`rounded-xl border border-slate-200 bg-white p-3 shadow-sm ${canMove ? 'cursor-grab active:cursor-grabbing' : ''}`}>
                      <p className="text-sm font-medium text-slate-900 truncate">{app.applicant_name}</p>
                      <p className="text-xs text-slate-500">Job match {app.ats_score == null ? 'not assessed' : `${app.ats_score}%`}</p>
                      <div className="mt-1.5 flex flex-wrap gap-1"><ScreeningChip screening={app.screening} /><ScorecardChip summary={app.scorecards} /><OfferChip offer={app.offer} /><AiInterviewChip item={app.ai_interview} /></div>
                      <NextInterview item={app.next_interview} />
                      {app.status === 'rejected' && app.decline_email_due_at && (
                        <p className="mt-1.5 text-xs text-rose-700">Email sends {hoursLeft(app.decline_email_due_at)}</p>)}
                      {canMove && <div className="mt-2"><StageSelect app={app} compact /></div>}
                    </article>))}
                </div>
              </section>);
          })}
        </div>
      ) : (
        <div className={`${card} divide-y divide-slate-100`}>
          {canMove && shown.length > 0 && (
            <label className="flex items-center gap-2 px-5 py-2.5 text-sm text-slate-600">
              <input type="checkbox" className="accent-emerald-600" checked={allShownSelected}
                onChange={() => setSelected(allShownSelected ? new Set() : new Set(shown.map(a => a.application_id)))} />
              Select all {shown.length} shown</label>)}
          {shown.length === 0 && <p className="p-5 text-sm text-slate-500">No applicants match these filters.</p>}
          {shown.map(app => {
            const score = app.ats_score;
            const bar = score >= 80 ? 'bg-emerald-600' : score >= 60 ? 'bg-amber-500' : 'bg-slate-400';
            const isOpen = open === app.application_id;
            return (
              <div key={app.application_id} className="p-5">
                <div className="grid md:grid-cols-[minmax(0,1fr)_11rem] 2xl:grid-cols-[minmax(0,1fr)_11rem_auto] gap-4 items-center">
                  <div className="flex items-center gap-3 min-w-0">
                    {canMove && <input type="checkbox" className="accent-emerald-600 shrink-0" checked={selected.has(app.application_id)}
                      onChange={() => toggle(app.application_id)} aria-label={`Select ${app.applicant_name}`} />}
                    <div className="w-10 h-10 shrink-0 rounded-full bg-emerald-50 text-emerald-800 flex items-center justify-center text-sm font-semibold">{initials(app.applicant_name)}</div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <p className="font-medium text-slate-900">{app.applicant_name}</p>
                        {app.status === 'hired' && <span className="rounded-full bg-emerald-600 px-2.5 py-0.5 text-xs font-semibold text-white">Hired</span>}
                        {app.stage && app.status !== 'rejected' && <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">{app.stage}</span>}
                        <ScreeningChip screening={app.screening} />
                        <ReadabilityBadge report={app.readability} prefix="ATS readable" />
                        <ScorecardChip summary={app.scorecards} />
                        <OfferChip offer={app.offer} />
                        <AiInterviewChip item={app.ai_interview} />
                      </div>
                      <p className="text-sm text-slate-500 truncate">{app.applicant_email}</p>
                      <p className="text-xs text-slate-400 mt-0.5">
                        {[app.career_track, app.applicant_country, `Applied ${new Date(app.applied_at).toLocaleDateString()}`].filter(Boolean).join(' · ')}
                      </p>
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-xs text-slate-500 mb-1">
                      <span>Job match</span><span className="font-medium text-slate-700">{score == null ? 'Not assessed' : `${score}%`}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-100 overflow-hidden">
                      {score != null && <div className={`h-full rounded-full ${bar}`} style={{ width: `${Math.max(0, Math.min(100, score))}%` }} />}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 md:col-span-2 2xl:col-span-1 md:justify-end flex-wrap">
                    {app.resume_available ? (
                      <button onClick={() => viewResume(app)} disabled={loadingResume !== null}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                        {loadingResume === app.application_id ? <FileText size={15} /> : <Eye size={15} />}
                        {loadingResume === app.application_id ? 'Loading…' : 'Resume'}
                      </button>
                    ) : <span className="text-xs text-slate-400">Applied externally</span>}
                    {canMove && !['rejected', 'hired'].includes(app.status) && hasInterviewStage && (
                      <button type="button" onClick={() => setScheduling({ app })}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                        <CalendarPlus size={15} />Interview</button>)}
                    {canOffer && !['rejected', 'hired'].includes(app.status) && !['draft', 'awaiting_approval', 'sent'].includes(app.offer?.status) && (
                      <button type="button" onClick={() => setOffering(app)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                        <Gift size={15} />Offer</button>)}
                    {canMove && <StageSelect app={app} />}
                  </div>
                </div>
                <NextInterview item={app.next_interview} />
                <DeclineNote app={app} canMove={canMove} onUndo={undo} busy={busy} />
                {(app.details || app.answers?.length > 0 || app.requirements?.length > 0 || app.interview_count > 0 || app.scorecards || app.offer || app.ai_interview || (aiEnabled && canMove)) && (<>
                  <button type="button" onClick={() => setOpen(o => (o === app.application_id ? null : app.application_id))} aria-expanded={isOpen}
                    className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-emerald-700 hover:text-emerald-800">
                    <ChevronDown size={15} className={isOpen ? 'rotate-180' : ''} />
                    {isOpen ? 'Hide application' : `View application (${app.answers?.length || 0} answer${app.answers?.length === 1 ? '' : 's'})`}
                  </button>
                  {isOpen && <>
                    {(app.interview_count > 0 || app.scorecards) && (
                      <InterviewsPanel applicationId={app.application_id} canMove={canMove} onNotice={onNotice} reloadKey={reloadKey}
                        onChange={onReload} onReschedule={item => setScheduling({ app, existing: item })} />)}
                    {app.offer && <OffersPanel app={app} job={job} onNotice={onNotice} onChange={onReload} reloadKey={reloadKey} />}
                    {(app.ai_interview || (aiEnabled && canMove)) && <AiInterviewPanel app={app} onNotice={onNotice} onChange={onReload} reloadKey={reloadKey} />}
                    <Requirements items={app.requirements} />{(app.details || app.answers?.length > 0) && <AnswersPanel app={app} />}</>}
                </>)}
              </div>
            );
          })}
        </div>
      )}

      {scheduling && (
        <ScheduleDialog app={scheduling.app} existing={scheduling.existing} job={job} stages={plan}
          onClose={() => setScheduling(null)} onDone={afterSchedule} />)}

      {offering && (
        <OfferDialog app={offering} job={job} onClose={() => setOffering(null)}
          onDone={(_o, msg) => { const id = offering.application_id; setOffering(null); onNotice?.(msg); onReload?.(); setOpen(id); setReloadKey(k => k + 1); }} />)}

      {declining && (declining.apps.length === 0 ? null : (
        <DeclineDialog apps={declining.apps} job={job} company={company} templates={templates} busy={busy} error={declining.error}
          onCancel={() => setDeclining(null)} onConfirm={confirmDecline} />))}
    </div>
  );
}
