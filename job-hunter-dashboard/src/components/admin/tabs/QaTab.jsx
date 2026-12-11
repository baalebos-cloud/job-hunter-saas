/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// AI Evaluation & QA (qa:read). Two tracks: AI Evaluation (accuracy, hallucinations,
// consistency, prompts, output quality, model performance) and Software QA (functional, API,
// reliability, the regression suite, bug reports). The analyst (qa:manage) writes test cases with made-up data,
// logs runs, reports findings with screenshots and retests fixes, after accepting the
// guidelines. The founder (qa:triage) accepts or rejects findings, sets severity, marks them
// fixed and closes them. Nothing here touches user accounts or personal data.
import { useCallback, useEffect, useState } from 'react';
import { Bug, CheckCircle2, ClipboardList, Download, FlaskConical, Gauge, ImagePlus, Plus, Repeat, ShieldCheck, Sparkles, Timer } from 'lucide-react';
import { adminBlob, adminGet, adminPatch, adminPost, downloadCsv, message, num } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Segmented, Spinner, Stat, Td, Th, card } from '../ui';

const API_PATH = '/console/qa';
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const SEV_TONE = { s1: 'red', s2: 'amber', s3: 'blue', s4: 'slate' };
const STATUS_TONE = { new: 'violet', accepted: 'amber', rejected: 'slate', fixed: 'blue', verified: 'green', closed: 'slate' };
const RUN_TONE = { pass: 'green', fail: 'red', blocked: 'amber' };
const TRACK_TONE = { ai_eval: 'violet', software_qa: 'blue' };
const pct = (v) => (v === null || v === undefined ? '—' : `${v}%`);
const secs = (v) => (v === null || v === undefined ? '—' : `${v} s`);
const val = (v) => (v === null || v === undefined ? '—' : v);
const inTrack = (track, t) => track === 'all' || t === track;
const when = (s) => (s ? new Date(s).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
// The moves each person can offer from a status (the server checks again).
const TRIAGE = { new: ['accepted', 'rejected'], accepted: ['fixed', 'rejected'], verified: ['closed', 'accepted'], rejected: ['closed', 'new'], closed: ['accepted'] };
const RETEST = { fixed: ['verified', 'accepted'], verified: ['accepted'], closed: ['accepted'], rejected: ['new'] };
const MOVE_LABEL = { accepted: 'Accept', rejected: 'Reject', fixed: 'Mark fixed', verified: 'Retest passed: verified', closed: 'Close', new: 'Reopen for triage' };
const REOPEN_FROM = new Set(['fixed', 'verified', 'closed']);
const NEEDS_NOTE = (from, to) => to === 'rejected' || (to === 'accepted' && REOPEN_FROM.has(from)) || (from === 'rejected' && to === 'new');

function Guidelines({ data, onAccept, busy }) {
  return (
    <section className={card}>
      <SectionHeader title={`QA guidelines (version ${data.guidelines_version})`}
        subtitle={data.acknowledged ? 'You have accepted these guidelines.' : 'Read and accept these before you write test cases or report findings.'} />
      <ol className="px-5 pb-4 grid gap-2 sm:grid-cols-2">
        {data.guidelines.map((g, i) => (
          <li key={g.title} className="rounded-xl bg-slate-50 ring-1 ring-slate-100 p-3">
            <div className="text-sm font-semibold text-slate-900">{i + 1}. {g.title}</div>
            <p className="text-xs text-slate-600 mt-0.5">{g.text}</p>
          </li>
        ))}
      </ol>
      {data.can_manage && !data.acknowledged && (
        <div className="px-5 pb-5"><Button variant="primary" icon={ShieldCheck} busy={busy} onClick={onAccept}>I have read and accept the guidelines</Button></div>
      )}
    </section>
  );
}

function Structure({ data }) {
  return (
    <div className="grid gap-5">
      <div className="grid gap-5 lg:grid-cols-2">
        {Object.entries(data.tracks).map(([t, info]) => (
          <section key={t} className={card}>
            <SectionHeader title={info.label} subtitle={info.meaning}><Chip tone={TRACK_TONE[t]}>Track</Chip></SectionHeader>
            <ul className="px-5 pb-5 divide-y divide-slate-100">
              {Object.entries(data.categories).filter(([, c]) => c.track === t).map(([k, c]) => (
                <li key={k} className="py-2"><div className="text-sm font-medium text-slate-900">{c.label}</div><p className="text-xs text-slate-500">{c.meaning}</p></li>
              ))}
              {t === 'software_qa' && <>
                <li className="py-2"><div className="text-sm font-medium text-slate-900">Regression testing</div><p className="text-xs text-slate-500">Cases in the regression suite are rerun before every release. A case that passed and then fails is flagged as a regression automatically.</p></li>
                <li className="py-2"><div className="text-sm font-medium text-slate-900">Bug reporting</div><p className="text-xs text-slate-500">Every problem becomes a finding with a severity, steps, screenshots and a full history.</p></li>
              </>}
            </ul>
          </section>
        ))}
      </div>
      <section className={card}>
        <SectionHeader title="How the department works" subtitle="One structure for both tracks." />
        <ol className="px-5 pb-5 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {data.structure.map((x, i) => (
            <li key={x.title} className="rounded-xl bg-slate-50 ring-1 ring-slate-100 p-3">
              <div className="text-sm font-semibold text-slate-900">{i + 1}. {x.title}</div>
              <p className="text-xs text-slate-600 mt-0.5">{x.text}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

function Reference({ data }) {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <section className={card}>
        <SectionHeader title="AI quality rubric" subtitle="Each check sets the severity of a failure. Invented content has zero tolerance." />
        <ul className="px-5 pb-5 divide-y divide-slate-100">
          {Object.entries(data.rubric).map(([k, r]) => (
            <li key={k} className="py-2.5 flex items-start gap-3">
              <Chip tone={SEV_TONE[r.severity]}>{data.severities[r.severity].label}</Chip>
              <div><div className="text-sm font-medium text-slate-900">{r.label}</div><p className="text-xs text-slate-500">{r.meaning}</p></div>
            </li>
          ))}
        </ul>
      </section>
      <div className="grid gap-5 content-start">
        <section className={card}>
          <SectionHeader title="Severity" />
          <ul className="px-5 pb-5 grid gap-2">
            {Object.entries(data.severities).map(([k, s]) => (
              <li key={k} className="flex items-center gap-3 text-sm"><Chip tone={SEV_TONE[k]}>{s.label}</Chip><span className="text-slate-600">{s.meaning}</span></li>
            ))}
          </ul>
        </section>
        <section className={card}>
          <SectionHeader title="Weekly rhythm" />
          <ul className="px-5 pb-5 grid gap-2">
            {data.rhythm.map(r => (
              <li key={r.when} className="text-sm"><span className="font-semibold text-slate-900">{r.when}:</span> <span className="text-slate-600">{r.what}</span></li>
            ))}
          </ul>
        </section>
        <section className={card}>
          <SectionHeader title="Status flow" subtitle="New → Accepted or Rejected (founder) → Fixed (founder) → Verified (analyst retest) → Closed (founder). A failed retest reopens it." />
        </section>
      </div>
    </div>
  );
}

function CaseForm({ data, initial, onSave, onClose }) {
  const [form, setForm] = useState(initial);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const ready = form.title.trim() && form.steps.trim() && form.expected.trim() && form.pass_rule.trim();
  return (
    <div className="p-5 grid gap-3 sm:grid-cols-2">
      <p className="sm:col-span-2 text-xs text-amber-800 rounded-lg bg-amber-50 ring-1 ring-amber-100 px-3 py-2">
        Made-up data only. Never paste a real person&apos;s resume. Email addresses must use example.com.</p>
      <div><label className={label} htmlFor="c-title">Title</label>
        <input id="c-title" className={field} maxLength={160} value={form.title} onChange={e => set('title', e.target.value)} placeholder="e.g. Tailoring never adds skills" /></div>
      <div><label className={label} htmlFor="c-focus">Track and focus</label>
        <select id="c-focus" className={field} value={form.category} onChange={e => set('category', e.target.value)}>
          {Object.entries(data.tracks).map(([t, info]) => (
            <optgroup key={t} label={info.label}>
              {Object.entries(data.categories).filter(([, c]) => c.track === t).map(([k, c]) => <option key={k} value={k}>{c.label}</option>)}
            </optgroup>
          ))}</select>
        <p className="text-[11px] text-slate-500 mt-1">{data.categories[form.category]?.meaning}</p></div>
      <div><label className={label} htmlFor="c-area">Product area</label>
        <select id="c-area" className={field} value={form.area} onChange={e => set('area', e.target.value)}>
          {Object.entries(data.areas).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
      <label className="flex items-center gap-2 text-sm text-slate-700 self-end pb-2">
        <input type="checkbox" checked={!!form.regression} onChange={e => set('regression', e.target.checked)} />
        In the regression suite (rerun before every release)</label>
      <div className="sm:col-span-2"><label className={label} htmlFor="c-steps">Steps</label>
        <textarea id="c-steps" rows={3} className={field} value={form.steps} onChange={e => set('steps', e.target.value)} /></div>
      <div><label className={label} htmlFor="c-resume">Test resume (made up)</label>
        <textarea id="c-resume" rows={5} className={field} value={form.input_resume} onChange={e => set('input_resume', e.target.value)} /></div>
      <div><label className={label} htmlFor="c-job">Test job description (made up)</label>
        <textarea id="c-job" rows={5} className={field} value={form.input_job} onChange={e => set('input_job', e.target.value)} /></div>
      <div><label className={label} htmlFor="c-expected">Expected result</label>
        <textarea id="c-expected" rows={2} className={field} value={form.expected} onChange={e => set('expected', e.target.value)} /></div>
      <div><label className={label} htmlFor="c-rule">Pass rule</label>
        <textarea id="c-rule" rows={2} className={field} maxLength={1000} value={form.pass_rule} onChange={e => set('pass_rule', e.target.value)} /></div>
      <div className="sm:col-span-2 flex gap-2">
        <Button size="sm" variant="primary" disabled={!ready} onClick={() => onSave(form)}>Save test case</Button>
        <Button size="sm" onClick={onClose}>Cancel</Button>
      </div>
    </div>
  );
}

function FindingForm({ data, cases, onSave, onClose }) {
  const [form, setForm] = useState({ kind: 'ai_quality', title: '', area: 'resume_tailoring', severity: 's3', rubric: '', steps: '', expected: '', actual: '', case_id: '' });
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const rubric = form.rubric ? data.rubric[form.rubric] : null;
  const ready = form.title.trim() && form.steps.trim() && form.expected.trim() && form.actual.trim();
  const save = () => onSave({ ...form, rubric: form.rubric || null, case_id: form.case_id ? Number(form.case_id) : null,
    severity: rubric ? rubric.severity : form.severity, kind: rubric ? 'ai_quality' : form.kind });
  return (
    <div className="p-5 grid gap-3 sm:grid-cols-2">
      <p className="sm:col-span-2 text-xs text-slate-600">One problem per finding. Add a screenshot of test data after saving.</p>
      <div className="sm:col-span-2"><label className={label} htmlFor="f-title">Title</label>
        <input id="f-title" className={field} maxLength={160} value={form.title} onChange={e => set('title', e.target.value)} placeholder="e.g. Python added to the skills list" /></div>
      <div><label className={label} htmlFor="f-rubric">AI quality rubric check</label>
        <select id="f-rubric" className={field} value={form.rubric} onChange={e => set('rubric', e.target.value)}>
          <option value="">Not an AI quality check</option>
          {Object.entries(data.rubric).map(([k, r]) => <option key={k} value={k}>{r.label}</option>)}</select></div>
      <div><label className={label} htmlFor="f-sev">Severity</label>
        <select id="f-sev" className={field} disabled={!!rubric} value={rubric ? rubric.severity : form.severity} onChange={e => set('severity', e.target.value)}>
          {Object.entries(data.severities).map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}</select>
        {rubric && <p className="text-[11px] text-slate-500 mt-1">Set by the rubric.</p>}</div>
      <div><label className={label} htmlFor="f-kind">Kind</label>
        <select id="f-kind" className={field} disabled={!!rubric} value={rubric ? 'ai_quality' : form.kind} onChange={e => set('kind', e.target.value)}>
          {Object.entries(data.kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
      <div><label className={label} htmlFor="f-area">Area</label>
        <select id="f-area" className={field} value={form.area} onChange={e => set('area', e.target.value)}>
          {Object.entries(data.areas).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
      <div className="sm:col-span-2"><label className={label} htmlFor="f-case">Test case (optional)</label>
        <select id="f-case" className={field} value={form.case_id} onChange={e => set('case_id', e.target.value)}>
          <option value="">None</option>
          {cases.map(c => <option key={c.id} value={c.id}>{c.ref} · {c.title}</option>)}</select></div>
      <div className="sm:col-span-2"><label className={label} htmlFor="f-steps">Steps to reproduce</label>
        <textarea id="f-steps" rows={3} className={field} value={form.steps} onChange={e => set('steps', e.target.value)} /></div>
      <div><label className={label} htmlFor="f-expected">Expected</label>
        <textarea id="f-expected" rows={2} className={field} value={form.expected} onChange={e => set('expected', e.target.value)} /></div>
      <div><label className={label} htmlFor="f-actual">What actually happened</label>
        <textarea id="f-actual" rows={2} className={field} value={form.actual} onChange={e => set('actual', e.target.value)} /></div>
      <div className="sm:col-span-2 flex gap-2">
        <Button size="sm" variant="primary" disabled={!ready} onClick={save}>Report finding</Button>
        <Button size="sm" onClick={onClose}>Cancel</Button>
      </div>
    </div>
  );
}

function Screenshot({ findingId, file }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    let live = true; let made = '';
    adminBlob(`${API_PATH}/findings/${findingId}/screenshots/${file.id}`)
      .then(b => { made = URL.createObjectURL(b); if (live) setUrl(made); }).catch(() => {});
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [findingId, file.id]);
  return (
    <a href={url || undefined} target="_blank" rel="noreferrer" className="block rounded-lg ring-1 ring-slate-200 overflow-hidden bg-slate-50 w-40 h-28">
      {url ? <img src={url} alt={file.filename} className="w-full h-full object-cover" /> : <span className="text-xs text-slate-400 p-2 block">{file.filename}</span>}
    </a>
  );
}

function FindingDetail({ id, data, notify, onChanged, onClose }) {
  const [f, setF] = useState(null);
  const [note, setNote] = useState('');
  const [severity, setSeverity] = useState('');
  const [busy, setBusy] = useState('');
  const load = useCallback(() => adminGet(`${API_PATH}/findings/${id}`).then(d => { setF(d); setSeverity(d.severity); }), [id]);
  useEffect(() => { load().catch(e => notify(message(e, 'Could not load this finding.'))); }, [load, notify]);
  if (!f) return <div className={`${card} p-5`}><Spinner /></div>;
  const canWork = data.can_manage && data.acknowledged;
  const moves = [...new Set([...(data.can_triage ? TRIAGE[f.status] || [] : []), ...(canWork ? RETEST[f.status] || [] : [])])];
  const act = async (to) => {
    if (NEEDS_NOTE(f.status, to) && !note.trim()) { notify(to === 'rejected' ? 'Give a reason for the rejection.' : 'Add a note saying why.'); return; }
    setBusy(to);
    try {
      const body = { to, note: note.trim() || null };
      if (data.can_triage && severity !== f.severity) body.severity = severity;
      setF(await adminPost(`${API_PATH}/findings/${id}/status`, body)); setNote(''); onChanged();
    } catch (e) { notify(message(e, 'Could not update this finding.')); } finally { setBusy(''); }
  };
  const upload = async (file) => {
    if (!file) return;
    const form = new FormData(); form.append('file', file);
    setBusy('upload');
    try { setF(await adminPost(`${API_PATH}/findings/${id}/screenshots`, form)); onChanged(); }
    catch (e) { notify(message(e, 'Could not add the screenshot.')); } finally { setBusy(''); }
  };
  const addNote = async () => {
    setBusy('note');
    try { setF(await adminPost(`${API_PATH}/findings/${id}/notes`, { note })); setNote(''); }
    catch (e) { notify(message(e, 'Could not add the note.')); } finally { setBusy(''); }
  };
  return (
    <section className={card}>
      <SectionHeader title={`${f.ref} · ${f.title}`} subtitle={`${data.kinds[f.kind]} · ${data.areas[f.area]} · reported by ${f.reported_by || 'a former team member'} ${when(f.created_at)}`}>
        <Chip tone={SEV_TONE[f.severity]}>{data.severities[f.severity].label}</Chip>
        <Chip tone={STATUS_TONE[f.status]}>{data.statuses[f.status]}</Chip>
        <Button size="sm" variant="ghost" onClick={onClose}>Close</Button>
      </SectionHeader>
      <div className="px-5 pb-5 grid gap-4">
        {f.rubric && <p className="text-sm text-slate-700">Rubric check: <b>{data.rubric[f.rubric].label}</b></p>}
        <div className="grid gap-3 sm:grid-cols-3 text-sm">
          {[['Steps', f.steps], ['Expected', f.expected], ['Actual', f.actual]].map(([t, v]) => (
            <div key={t} className="rounded-xl bg-slate-50 ring-1 ring-slate-100 p-3"><div className="text-xs font-semibold text-slate-500 mb-1">{t}</div><p className="whitespace-pre-wrap text-slate-800">{v}</p></div>
          ))}
        </div>
        {f.decision_note && <Banner tone={f.status === 'rejected' ? 'amber' : 'blue'}>Founder&apos;s note: {f.decision_note}</Banner>}
        <div>
          <div className="text-xs font-semibold text-slate-500 mb-2">Screenshots (test data only)</div>
          <div className="flex flex-wrap gap-2 items-center">
            {f.files.map(file => <Screenshot key={file.id} findingId={f.id} file={file} />)}
            {canWork && f.files.length < 5 && (
              <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 cursor-pointer rounded-lg ring-1 ring-emerald-200 px-3 py-2 hover:bg-emerald-50">
                <ImagePlus size={14} />{busy === 'upload' ? 'Uploading…' : 'Add PNG or JPG'}
                <input type="file" accept="image/png,image/jpeg" className="hidden" onChange={e => upload(e.target.files?.[0])} />
              </label>
            )}
            {!f.files.length && !canWork && <span className="text-xs text-slate-400">None</span>}
          </div>
        </div>
        {(moves.length > 0 || data.can_triage || canWork) && (
          <div className="rounded-xl ring-1 ring-slate-200 p-3 grid gap-2">
            <textarea rows={2} className={field} maxLength={1000} value={note} onChange={e => setNote(e.target.value)}
              placeholder="Note (needed to reject, or to reopen after a failed retest)" />
            <div className="flex flex-wrap items-center gap-2">
              {data.can_triage && (
                <select aria-label="Severity" className="rounded-lg border border-slate-200 px-2 py-1.5 text-xs" value={severity} onChange={e => setSeverity(e.target.value)}>
                  {Object.entries(data.severities).map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}</select>
              )}
              {moves.map(to => (
                <Button key={to} size="sm" variant={to === 'rejected' ? 'danger' : to === 'accepted' && REOPEN_FROM.has(f.status) ? 'secondary' : 'primary'}
                  busy={busy === to} onClick={() => act(to)}>
                  {to === 'accepted' && REOPEN_FROM.has(f.status) ? 'Reopen' : MOVE_LABEL[to]}
                </Button>
              ))}
              <Button size="sm" variant="ghost" disabled={!note.trim()} busy={busy === 'note'} onClick={addNote}>Add note</Button>
            </div>
          </div>
        )}
        <div>
          <div className="text-xs font-semibold text-slate-500 mb-1">History</div>
          <ul className="text-xs text-slate-600 grid gap-1">
            {f.history.map((h, i) => (
              <li key={i}>{when(h.at)} · {h.by || 'a former team member'} · {h.action === 'reported' ? 'reported it' : h.action === 'status'
                ? `${data.statuses[h.from] || ''} → ${data.statuses[h.to]}` : h.action === 'severity' ? `severity ${h.note}` : h.action === 'screenshot' ? 'added a screenshot' : 'note'}
              {h.note && h.action !== 'severity' && h.action !== 'screenshot' ? `: ${h.note}` : ''}</li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}

function Findings({ data, track, notify, reload, openId, setOpenId }) {
  const [filter, setFilter] = useState('open');
  const [adding, setAdding] = useState(false);
  const canWork = data.can_manage && data.acknowledged;
  const shown = data.findings.filter(f => inTrack(track, f.track) && (filter === 'all' || (filter === 'open' ? !['closed', 'rejected'].includes(f.status) : f.status === filter)));
  const save = async (body) => {
    try { const f = await adminPost(`${API_PATH}/findings`, body); setAdding(false); await reload(); setOpenId(f.id); notify(`${f.ref} reported.`); }
    catch (e) { notify(message(e, 'Could not report this finding.')); }
  };
  return (
    <div className="grid gap-5">
      {openId && <FindingDetail id={openId} data={data} notify={notify} onChanged={reload} onClose={() => setOpenId(null)} />}
      <section className={card}>
        <SectionHeader title="Findings" subtitle="Bugs, AI quality failures and user experience problems found in testing.">
          <Segmented value={filter} onChange={setFilter} options={[['open', 'Open'], ['new', 'New'], ['fixed', 'To retest'], ['all', 'All']]} />
          {canWork && <Button size="sm" variant="primary" icon={Plus} onClick={() => setAdding(true)}>Report a finding</Button>}
        </SectionHeader>
        {adding && <FindingForm data={data} cases={data.cases.filter(c => c.status === 'active')} onSave={save} onClose={() => setAdding(false)} />}
        {shown.length === 0 ? <Empty>No findings here.</Empty> : (
          <ul className="divide-y divide-slate-100 border-t border-slate-100">
            {shown.map(f => (
              <li key={f.id}>
                <button type="button" onClick={() => setOpenId(f.id)} className="w-full text-left px-5 py-3 hover:bg-slate-50 flex flex-wrap items-center gap-2">
                  <span className="text-xs font-mono text-slate-500 w-14">{f.ref}</span>
                  <Chip tone={SEV_TONE[f.severity]}>{data.severities[f.severity].label}</Chip>
                  <span className="text-sm font-medium text-slate-900 flex-1 min-w-[12rem]">{f.title}</span>
                  <Chip tone={TRACK_TONE[f.track]}>{data.tracks[f.track].label}</Chip>
                  <span className="text-xs text-slate-500">{data.kinds[f.kind]} · {data.areas[f.area]}{f.screenshots ? ` · ${f.screenshots} screenshot${f.screenshots === 1 ? '' : 's'}` : ''}</span>
                  <Chip tone={STATUS_TONE[f.status]}>{data.statuses[f.status]}</Chip>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

const EMPTY_CASE = { title: '', category: 'functional', area: 'resume_tailoring', regression: false, steps: '', input_resume: '', input_job: '', expected: '', pass_rule: '' };
const EMPTY_RUN = { result: 'pass', note: '', score: '', response_seconds: '', build: '', checks: {} };

// The structured result form. AI Evaluation runs carry a quality score, rubric checks and a
// response time; every run can name the build tested.
function RunForm({ data, c, run, setRun, onLog }) {
  const ai = c.track === 'ai_eval';
  const blocked = run.result === 'blocked';
  const failedCheck = Object.values(run.checks).includes('fail');
  const setCheck = (k, v) => setRun(r => { const checks = { ...r.checks }; if (v) checks[k] = v; else delete checks[k]; return { ...r, checks }; });
  return (
    <div className="sm:col-span-2 rounded-xl ring-1 ring-slate-200 p-3 grid gap-3">
      <div className="text-xs font-semibold text-slate-500">Log a run · {data.tracks[c.track].label}</div>
      <div className="flex flex-wrap items-end gap-3">
        <Segmented value={run.result} onChange={v => setRun(r => ({ ...r, result: v }))} options={Object.entries(data.run_results)} />
        {ai && !blocked && (
          <div><label className={label} htmlFor={`score-${c.id}`}>Quality score</label>
            <select id={`score-${c.id}`} className={`${field} w-28`} value={run.score} onChange={e => setRun(r => ({ ...r, score: e.target.value }))}>
              <option value="">Choose</option>
              {[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} / {data.max_score}</option>)}</select></div>
        )}
        {!blocked && (
          <div><label className={label} htmlFor={`time-${c.id}`}>Response time (s)</label>
            <input id={`time-${c.id}`} type="number" min="0.1" max="600" step="0.1" className={`${field} w-28`} value={run.response_seconds} onChange={e => setRun(r => ({ ...r, response_seconds: e.target.value }))} /></div>
        )}
        <div><label className={label} htmlFor={`build-${c.id}`}>Build tested</label>
          <input id={`build-${c.id}`} className={`${field} w-36`} maxLength={60} value={run.build} onChange={e => setRun(r => ({ ...r, build: e.target.value }))} placeholder="e.g. 2026-12-11" /></div>
      </div>
      {ai && !blocked && (
        <div>
          <div className={label}>Rubric checks (leave a check blank if this case does not test it)</div>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {Object.entries(data.rubric).map(([k, r]) => (
              <div key={k} className="flex items-center justify-between gap-2 text-sm">
                <span className="text-slate-700">{r.label}</span>
                <Segmented value={run.checks[k] || ''} onChange={v => setCheck(k, v)} options={[['', '—'], ['pass', 'Pass'], ['fail', 'Fail']]} />
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <input className={`${field} flex-1 min-w-[14rem]`} maxLength={2000} value={run.note} onChange={e => setRun(r => ({ ...r, note: e.target.value }))}
          placeholder={run.result === 'pass' ? 'Note (optional)' : 'What went wrong (required)'} />
        <Button size="sm" variant="primary" icon={FlaskConical} onClick={onLog}>Log run</Button>
      </div>
      {failedCheck && run.result === 'pass' && <p className="text-xs text-red-700">A run with a failed rubric check cannot pass. Log it as a fail.</p>}
    </div>
  );
}

function Cases({ data, track, notify, apply }) {
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState(null);
  const [run, setRun] = useState(EMPTY_RUN);
  const shown = data.cases.filter(c => inTrack(track, c.track));
  const canWork = data.can_manage && data.acknowledged;
  const save = async (body) => {
    try { apply(await adminPost(`${API_PATH}/cases`, body)); setAdding(false); notify('Test case saved.'); }
    catch (e) { notify(message(e, 'Could not save this test case.')); }
  };
  const logRun = async (c) => {
    const ai = c.track === 'ai_eval' && run.result !== 'blocked';
    const body = { result: run.result, note: run.note || null, build: run.build || null,
      response_seconds: run.result !== 'blocked' && run.response_seconds ? Number(run.response_seconds) : null,
      score: ai && run.score ? Number(run.score) : null, checks: ai && Object.keys(run.checks).length ? run.checks : null };
    try {
      const next = await adminPost(`${API_PATH}/cases/${c.id}/runs`, body);
      apply(next); setRun(EMPTY_RUN);
      notify(next.runs[0]?.is_regression ? `Run logged for ${c.ref}. Flagged as a regression: it passed last time.` : `Run logged for ${c.ref}.`);
    }
    catch (e) { notify(message(e, 'Could not log this run.')); }
  };
  const retire = async (c) => {
    try { apply(await adminPatch(`${API_PATH}/cases/${c.id}`, { status: c.status === 'active' ? 'retired' : 'active' })); }
    catch (e) { notify(message(e, 'Could not update this test case.')); }
  };
  return (
    <section className={card}>
      <SectionHeader title="Test cases" subtitle="Each case has a track and focus, made-up inputs, an expected result and a pass rule.">
        {canWork && <Button size="sm" variant="primary" icon={Plus} onClick={() => setAdding(true)}>New test case</Button>}
      </SectionHeader>
      {adding && <CaseForm data={data} initial={EMPTY_CASE} onSave={save} onClose={() => setAdding(false)} />}
      {shown.length === 0 ? <Empty>No test cases yet.</Empty> : (
        <ul className="divide-y divide-slate-100 border-t border-slate-100">
          {shown.map(c => (
            <li key={c.id} className={c.status === 'retired' ? 'opacity-60' : ''}>
              <button type="button" onClick={() => setOpen(open === c.id ? null : c.id)} className="w-full text-left px-5 py-3 hover:bg-slate-50 flex flex-wrap items-center gap-2">
                <span className="text-xs font-mono text-slate-500 w-14">{c.ref}</span>
                <span className="text-sm font-medium text-slate-900 flex-1 min-w-[12rem]">{c.title}</span>
                <Chip tone={TRACK_TONE[c.track]}>{data.categories[c.category].label}</Chip>
                <span className="text-xs text-slate-500">{data.areas[c.area]}</span>
                {c.regression && <Chip tone="slate">Regression suite</Chip>}
                {c.last_run ? <Chip tone={RUN_TONE[c.last_run.result]}>Last run: {data.run_results[c.last_run.result]}</Chip> : <Chip>Not run yet</Chip>}
                {c.status === 'retired' && <Chip>Retired</Chip>}
              </button>
              {open === c.id && (
                <div className="px-5 pb-4 grid gap-3 sm:grid-cols-2 text-sm">
                  {[['Steps', c.steps], ['Expected result', c.expected], ['Test resume', c.input_resume], ['Test job description', c.input_job], ['Pass rule', c.pass_rule]].map(([t, v]) => v && (
                    <div key={t} className="rounded-xl bg-slate-50 ring-1 ring-slate-100 p-3"><div className="text-xs font-semibold text-slate-500 mb-1">{t}</div><p className="whitespace-pre-wrap text-slate-800">{v}</p></div>
                  ))}
                  {canWork && (
                    <>
                      {c.status === 'active' && <RunForm data={data} c={c} run={run} setRun={setRun} onLog={() => logRun(c)} />}
                      <div className="sm:col-span-2"><Button size="sm" variant="ghost" onClick={() => retire(c)}>{c.status === 'active' ? 'Retire this case' : 'Make active'}</Button></div>
                    </>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Runs({ data, track }) {
  const shown = data.runs.filter(r => inTrack(track, r.track));
  return (
    <section className={card}>
      <SectionHeader title="Evaluation results" subtitle="The 50 most recent runs, with the score, checks, response time and build recorded." />
      {shown.length === 0 ? <Empty>No runs logged yet.</Empty> : (
        <ul className="divide-y divide-slate-100 border-t border-slate-100">
          {shown.map(r => {
            const failed = Object.entries(r.checks).filter(([, v]) => v === 'fail').map(([k]) => data.rubric[k].label);
            const checked = Object.keys(r.checks).length;
            return (
            <li key={r.id} className="px-5 py-2.5 flex flex-wrap items-center gap-2 text-sm">
              <Chip tone={RUN_TONE[r.result]}>{data.run_results[r.result]}</Chip>
              {r.is_regression && <Chip tone="red">Regression</Chip>}
              <span className="font-mono text-xs text-slate-500">{r.case_ref}</span>
              <span className="text-slate-900">{r.case_title}</span>
              {r.score !== null && <Chip tone="violet">Quality {r.score}/{data.max_score}</Chip>}
              {checked > 0 && <Chip tone={failed.length ? 'red' : 'green'}>{failed.length ? `Failed: ${failed.join(', ')}` : `${checked} checks passed`}</Chip>}
              {r.response_seconds !== null && <span className="text-xs text-slate-500">{r.response_seconds} s</span>}
              {r.build && <span className="text-xs text-slate-500">· build {r.build}</span>}
              {r.note && <span className="text-slate-500">· {r.note}</span>}
              <span className="ml-auto text-xs text-slate-400">{r.by || 'a former team member'} · {when(r.at)}</span>
            </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function Rows({ title, subtitle, rows }) {
  return (
    <section className={card}>
      <SectionHeader title={title} subtitle={subtitle} />
      <ul className="px-5 pb-4 grid gap-1.5">
        {rows.map(([l, v]) => <li key={l} className="flex justify-between gap-3 text-sm"><span className="text-slate-600">{l}</span><span className="font-semibold text-slate-900 whitespace-nowrap">{v}</span></li>)}
      </ul>
    </section>
  );
}

function Metrics({ data, track, notify }) {
  const [month, setMonth] = useState(data.metrics.month);
  const [m, setM] = useState({ metrics: data.metrics, trend: data.trend, summary: data.summary });
  useEffect(() => {
    if (month === data.metrics.month) { setM({ metrics: data.metrics, trend: data.trend, summary: data.summary }); return; }
    Promise.all([adminGet(`${API_PATH}/metrics`, { month }), adminGet(`${API_PATH}/summary`, { month })])
      .then(([x, summary]) => setM({ ...x, summary })).catch(e => notify(message(e, 'Could not load this month.')));
  }, [month, data.metrics, data.trend, data.summary, notify]);
  const ai = m.metrics.ai_eval; const qa = m.metrics.software_qa; const suite = m.metrics.regression_suite;
  const download = () => downloadCsv(`${API_PATH}/report.csv`, { month }, `baalebos-qa-report-${month}.csv`).catch(e => notify(message(e, 'Could not download the report.')));
  const showAi = track !== 'software_qa'; const showQa = track !== 'ai_eval';
  const issueRows = (x) => [['Findings reported', num(x.findings_reported)], ['Marked fixed', num(x.fixed)],
    ['Median days to fix', val(x.median_days_to_fix)], ['Reopened after a fix', num(x.reopened)], ['Reopen rate', pct(x.reopen_rate)],
    ...Object.entries(x.open_by_severity).map(([k, v]) => [`Open now: ${data.severities[k].label}`, num(v)])];
  const catRows = (t, x) => Object.entries(x.by_category).filter(([k]) => data.categories[k].track === t)
    .map(([k, v]) => [data.categories[k].label, v.runs ? `${pct(v.pass_rate)} of ${num(v.runs)}` : 'No runs']);
  const s = m.summary;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <section className={card}>
        <SectionHeader title="Metrics & reports" subtitle="Worked out from logged runs and findings only. No test data or names. A dash means nothing was measured.">
          <input type="month" aria-label="Month" className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm" value={month} onChange={e => e.target.value && setMonth(e.target.value)} />
          <Button size="sm" icon={Download} onClick={download}>Monthly report (CSV)</Button>
        </SectionHeader>
      </section>
      {showAi && <>
        <h2 className="text-sm font-semibold text-slate-900 -mb-2">AI Evaluation</h2>
        <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
          <Stat label="Hallucination rate" value={pct(ai.hallucination_rate)} icon={ShieldCheck} highlight={ai.hallucinations > 0}
            hint={ai.hallucination_runs ? `${num(ai.hallucinations)} of ${num(ai.hallucination_runs)} checked runs` : 'No runs checked'} />
          <Stat label="Average quality" value={ai.avg_score === null ? '—' : `${ai.avg_score} / ${data.max_score}`} icon={Sparkles} hint={`${num(ai.scored_runs)} scored runs`} />
          <Stat label="Consistency" value={pct(ai.consistency)} icon={Repeat} hint={ai.consistency_cases ? `${num(ai.consistency_cases)} cases run 2+ times` : 'No case run twice'} />
          <Stat label="Response time" value={secs(ai.avg_response_seconds)} icon={Timer} hint={ai.timed_runs ? `Median ${secs(ai.median_response_seconds)}, slowest ${secs(ai.max_response_seconds)}` : 'No runs timed'} />
        </div>
        <div className="grid gap-5 lg:grid-cols-3">
          <Rows title="Accuracy and results" rows={[['Runs', num(ai.runs)], ['Pass rate', pct(ai.pass_rate)], ['Failed', num(ai.failed)], ['Blocked', num(ai.blocked)], ['Regressions', num(ai.regressions)], ...catRows('ai_eval', ai)]} />
          <Rows title="Rubric checks" subtitle="Failure rate where the check was recorded." rows={Object.entries(ai.checks).map(([k, v]) => [data.rubric[k].label, v.recorded ? `${pct(v.fail_rate)} of ${num(v.recorded)}` : 'Not checked'])} />
          <Rows title="AI quality issues" rows={issueRows(ai)} />
        </div>
      </>}
      {showQa && <>
        <h2 className="text-sm font-semibold text-slate-900 -mb-2">Software QA</h2>
        <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
          <Stat label="Pass rate" value={pct(qa.pass_rate)} icon={Gauge} hint={`${num(qa.runs)} runs`} />
          <Stat label="Regressions" value={num(qa.regressions)} icon={Repeat} highlight={qa.regressions > 0} hint="Passed before, failed this month" />
          <Stat label="Regression suite passing" value={`${num(suite.passing)} / ${num(suite.cases)}`} icon={CheckCircle2} hint={`${num(suite.run_this_month)} of ${num(suite.cases)} cases run this month`} />
          <Stat label="Median days to fix" value={val(qa.median_days_to_fix)} icon={Bug} hint={`Reopen rate ${pct(qa.reopen_rate)}`} />
        </div>
        <div className="grid gap-5 lg:grid-cols-2">
          <Rows title="Results by focus" rows={[['Runs', num(qa.runs)], ['Failed', num(qa.failed)], ['Blocked', num(qa.blocked)], ...catRows('software_qa', qa)]} />
          <Rows title="Bugs and issue tracking" rows={issueRows(qa)} />
        </div>
      </>}
      <section className={card}>
        <SectionHeader title="Six-month trend" subtitle="Each month's headline numbers. A dash means nothing was measured that month." />
        <div className="overflow-x-auto px-5 pb-5">
          <table className="min-w-full text-sm">
            <thead><tr><Th>Month</Th><Th right>AI runs</Th><Th right>AI pass rate</Th><Th right>Avg quality</Th><Th right>Hallucination rate</Th><Th right>Consistency</Th><Th right>Response time</Th><Th right>QA runs</Th><Th right>QA pass rate</Th><Th right>Regressions</Th><Th right>Findings</Th><Th right>Days to fix</Th></tr></thead>
            <tbody>
              {m.trend.map(t => (
                <tr key={t.month} className="border-t border-slate-100">
                  <Td className="whitespace-nowrap">{t.month}</Td><Td className="text-right">{num(t.ai_runs)}</Td><Td className="text-right">{pct(t.ai_pass_rate)}</Td><Td className="text-right">{val(t.avg_score)}</Td>
                  <Td className="text-right">{pct(t.hallucination_rate)}</Td><Td className="text-right">{pct(t.consistency)}</Td><Td className="text-right">{secs(t.avg_response_seconds)}</Td>
                  <Td className="text-right">{num(t.qa_runs)}</Td><Td className="text-right">{pct(t.qa_pass_rate)}</Td><Td className="text-right">{num(t.regressions)}</Td>
                  <Td className="text-right">{num(t.findings_reported)}</Td><Td className="text-right">{val(t.median_days_to_fix)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <h2 className="text-sm font-semibold text-slate-900 -mb-2">Monthly summary, both tracks</h2>
      <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
        <Stat label="Findings reported" value={num(s.findings_reported_total)} icon={Bug} />
        <Stat label="S1 critical reported" value={num(s.findings_reported.s1)} highlight={s.findings_reported.s1 > 0} />
        <Stat label="Test runs" value={num(s.runs_total)} icon={ClipboardList} hint={s.pass_rate === null ? 'No runs' : `${s.pass_rate}% passed`} />
        <Stat label="Verified fixes" value={num(s.decisions.verified)} icon={CheckCircle2} hint={`${num(s.reopened)} reopened after retest`} />
      </div>
      <div className="grid gap-5 lg:grid-cols-3">
        {[['Reported by severity', Object.entries(s.findings_reported).map(([k, v]) => [data.severities[k].label, v])],
          ['Decisions this month', Object.entries(s.decisions).map(([k, v]) => [data.statuses[k], v])],
          ['Open now, by severity', Object.entries(s.open_by_severity).map(([k, v]) => [data.severities[k].label, v])],
          ['Reported by kind', Object.entries(s.by_kind).map(([k, v]) => [data.kinds[k], v])],
          ['Test runs', Object.entries(s.runs).map(([k, v]) => [data.run_results[k], v])],
          ['AI quality rubric failures', Object.entries(s.rubric_failures).map(([k, v]) => [data.rubric[k].label, v])]].map(([title, rows]) => (
          <section key={title} className={card}>
            <SectionHeader title={title} />
            <ul className="px-5 pb-4 grid gap-1.5">
              {rows.map(([l, v]) => <li key={l} className="flex justify-between text-sm"><span className="text-slate-600">{l}</span><span className="font-semibold text-slate-900">{num(v)}</span></li>)}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}

export default function QaTab({ notify }) {
  const [track, setTrack] = useState('all');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [view, setView] = useState('findings');
  const [openId, setOpenId] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => adminGet(API_PATH).then(setData).catch(e => setError(message(e, 'Could not load QA.'))), []);
  useEffect(() => { load(); }, [load]);
  if (error) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const accept = async () => {
    setBusy(true);
    try { setData(await adminPost(`${API_PATH}/guidelines/ack`, { version: data.guidelines_version })); notify('Guidelines accepted.'); }
    catch (e) { notify(message(e, 'Could not record your acceptance.')); } finally { setBusy(false); }
  };
  const open = data.findings.filter(f => inTrack(track, f.track) && !['closed', 'rejected'].includes(f.status));
  const s1 = open.filter(f => f.severity === 's1').length;
  const toTriage = open.filter(f => f.status === 'new').length;
  const toRetest = open.filter(f => f.status === 'fixed').length;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">AI Evaluation &amp; QA</h1>
        <p className="text-sm text-slate-500">Two tracks: AI Evaluation measures the quality of AI output, Software QA checks that the product works. Test data only: no user accounts or personal data.</p>
      </div>
      <div className="overflow-x-auto"><Segmented value={track} onChange={setTrack} options={[['all', 'Both tracks'], ['ai_eval', 'AI Evaluation'], ['software_qa', 'Software QA']]} /></div>
      {data.can_manage && !data.acknowledged && <Banner tone="amber">Accept the QA guidelines below before you write test cases or report findings.</Banner>}
      <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
        <Stat label="Open findings" value={num(open.length)} icon={Bug} />
        <Stat label="Open S1 critical" value={num(s1)} highlight={s1 > 0} hint="Invented content, data exposure, payment failure" />
        <Stat label="Waiting for triage" value={num(toTriage)} hint="New findings for the founder" />
        <Stat label="Waiting for retest" value={num(toRetest)} hint="Marked fixed, to verify" />
      </div>
      <div className="overflow-x-auto"><Segmented value={view} onChange={setView} options={[['findings', 'Issues'], ['cases', 'Test cases'], ['runs', 'Evaluation results'], ['metrics', 'Metrics & reports'], ['rules', 'Structure & rules']]} /></div>
      {view === 'findings' && <Findings data={data} track={track} notify={notify} reload={load} openId={openId} setOpenId={setOpenId} />}
      {view === 'cases' && <Cases data={data} track={track} notify={notify} apply={setData} />}
      {view === 'runs' && <Runs data={data} track={track} />}
      {view === 'metrics' && <Metrics data={data} track={track} notify={notify} />}
      {view === 'rules' && <Structure data={data} />}
      {(view === 'rules' || (data.can_manage && !data.acknowledged)) && <Guidelines data={data} onAccept={accept} busy={busy} />}
      {view === 'rules' && <Reference data={data} />}
    </div>
  );
}
