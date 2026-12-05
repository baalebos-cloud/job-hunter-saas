/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Hiring reports: totals only, built from what the system recorded. Admins and Recruiters
// see every company job; Hiring managers see the jobs they are on.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { BarChart3, Download } from 'lucide-react';
import { errorText } from '../../lib/session';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const h = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` });
const card = 'bg-white rounded-2xl border border-slate-200 shadow-sm';
const selectCls = 'rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700';
const days = n => (n == null ? '—' : `${n} day${n === 1 ? '' : 's'}`);

function Tile({ label, value, note }) {
  return (
    <div className={`${card} p-5`}>
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-slate-900 tabular-nums">{value}</p>
      {note && <p className="mt-1 text-xs text-slate-500">{note}</p>}
    </div>
  );
}

function Bars({ rows, total, empty }) {
  if (!rows.length) return <p className="text-sm text-slate-500">{empty}</p>;
  const max = Math.max(total || 0, ...rows.map(r => r.count), 1);
  return (
    <ul className="space-y-2.5">
      {rows.map(r => (
        <li key={r.label}>
          <div className="flex justify-between gap-3 text-sm"><span className="text-slate-700 truncate">{r.label}</span><span className="font-medium text-slate-900 tabular-nums">{r.count}</span></div>
          <div className="mt-1 h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-emerald-600" style={{ width: `${(100 * r.count) / max}%` }} /></div>
        </li>))}
    </ul>
  );
}

function Section({ title, note, children }) {
  return (
    <section className={`${card} p-6`}>
      <h3 className="font-semibold text-slate-900">{title}</h3>
      {note && <p className="mt-1 text-xs text-slate-500">{note}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

export default function Reports({ jobs }) {
  const [jobId, setJobId] = useState('');
  const [period, setPeriod] = useState('90');
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const params = { days: period, ...(jobId ? { job_id: jobId } : {}) };

  useEffect(() => {
    setError('');
    axios.get(`${API}/hr/reports`, { params, headers: h() }).then(r => setReport(r.data))
      .catch(err => setError(errorText(err, 'The report could not be loaded.')));
  }, [jobId, period]); // eslint-disable-line react-hooks/exhaustive-deps

  const exportCsv = async () => {
    setBusy(true);
    try {
      const r = await axios.get(`${API}/hr/reports.csv`, { params, headers: h(), responseType: 'blob' });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement('a');
      a.href = url; a.download = `hiring-report-${report?.period?.to || 'export'}.csv`; a.click();
      URL.revokeObjectURL(url);
    } catch (err) { setError(errorText(err, 'The CSV could not be downloaded.')); }
    finally { setBusy(false); }
  };

  const o = report?.offers;
  const sc = report?.scorecards;
  const ai = report?.ai_interviews;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto font-semibold text-slate-900 flex items-center gap-2"><BarChart3 size={18} className="text-emerald-700" />Hiring reports</h2>
        <select aria-label="Job" className={selectCls} value={jobId} onChange={e => setJobId(e.target.value)}>
          <option value="">All jobs you can see</option>
          {jobs.filter(j => !j.url).map(j => <option key={j.id} value={j.id}>{j.title}</option>)}
        </select>
        <select aria-label="Period" className={selectCls} value={period} onChange={e => setPeriod(e.target.value)}>
          <option value="30">Last 30 days</option><option value="90">Last 90 days</option>
          <option value="365">Last 12 months</option><option value="0">All time</option>
        </select>
        <button onClick={exportCsv} disabled={!report || busy} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">
          <Download size={15} />{busy ? 'Preparing…' : 'Export CSV'}</button>
      </div>
      <p className="text-xs text-slate-500">Totals only, from applications received on Baalebos in the period chosen. No candidate is named here.</p>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      {report && <>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Tile label="Applications" value={report.applications} note={report.period.label} />
          <Tile label="Hired" value={report.funnel[report.funnel.length - 1].reached} note="Accepted an offer" />
          <Tile label="Time to hire" value={days(report.time_to_hire.median_days)}
            note={report.time_to_hire.hires ? `Median, application to accepted offer (${report.time_to_hire.hires} hire${report.time_to_hire.hires === 1 ? '' : 's'})` : 'No hires in this period'} />
          <Tile label="Offer acceptance" value={o.acceptance_pct == null ? '—' : `${o.acceptance_pct}%`}
            note={o.acceptance_pct == null ? 'No offers answered or expired yet' : 'Of offers accepted, declined or expired'} />
        </div>

        <div className="grid gap-5 lg:grid-cols-2">
          <Section title="Pipeline" note={jobId ? 'How many applicants reached each stage, and the share of the step before.' : 'Across your jobs, by type of stage.'}>
            <ul className="space-y-2.5">
              {report.funnel.map(r => (
                <li key={r.label}>
                  <div className="flex justify-between gap-3 text-sm">
                    <span className="text-slate-700">{r.label}</span>
                    <span className="text-slate-900 tabular-nums"><span className="font-medium">{r.reached}</span>
                      {r.moved_on_pct != null && <span className="text-slate-500"> · {r.moved_on_pct}% moved on</span>}
                      {r.here_now != null && <span className="text-slate-500"> · {r.here_now} here now</span>}</span>
                  </div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100"><div className="h-2 rounded-full bg-emerald-600" style={{ width: `${report.applications ? (100 * r.reached) / report.applications : 0}%` }} /></div>
                </li>))}
            </ul>
          </Section>
          <Section title="Time in each stage" note="Median days before moving on or being declined. Counts only stays that ended; applicants still in a stage are not included.">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs text-slate-500"><th className="pb-2 font-medium">Stage</th><th className="pb-2 font-medium text-right">Median</th><th className="pb-2 font-medium text-right">Stays</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {report.time_in_stage.map(r => (
                  <tr key={r.label}><td className="py-2 text-slate-700">{r.label}</td><td className="py-2 text-right tabular-nums text-slate-900">{days(r.median_days)}</td><td className="py-2 text-right tabular-nums text-slate-500">{r.count}</td></tr>))}
              </tbody>
            </table>
          </Section>
          <Section title="Where applicants came from" note="The campaign tag (utm_source) or the site that linked to Baalebos. Applications sent before this was recorded show as Not recorded.">
            <Bars rows={report.sources} total={report.applications} empty="No applications in this period." />
          </Section>
          <Section title="Declines" note="Why applicants were declined: automatically on a must-have answer, or by a person (with the email template used).">
            <Bars rows={report.declines} empty="No one was declined in this period." />
          </Section>
          <Section title="Offers" note="Every version counts. A new version replaces the one the candidate had.">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
              {[['Sent', o.sent], ['Accepted', o.accepted], ['Declined', o.declined], ['Expired', o.expired], ['Awaiting an answer', o.awaiting_answer],
                ['Withdrawn after sending', o.withdrawn_after_sending], ['Replaced by a new version', o.replaced_by_new_version]].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3 border-b border-slate-100 pb-1.5"><dt className="text-slate-600">{k}</dt><dd className="font-medium tabular-nums text-slate-900">{v}</dd></div>))}
            </dl>
          </Section>
          <Section title="Scorecards" note={`On time means submitted within ${sc.grace_hours} hours of the interview ending.`}>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
              {[['On time', sc.on_time], ['Late', sc.late], ['Missing', sc.missing], ['Not due yet', sc.not_due_yet]].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3 border-b border-slate-100 pb-1.5"><dt className="text-slate-600">{k}</dt><dd className="font-medium tabular-nums text-slate-900">{v}</dd></div>))}
            </dl>
            <p className="mt-3 text-sm text-slate-700">{sc.on_time_pct == null ? 'No scorecards were due in this period.' : `${sc.on_time_pct}% of scorecards due were on time.`}</p>
          </Section>
          {ai && ai.sent > 0 && (
            <Section title="Written AI interviews" note="Counts only. AI does not score candidates, so there is no score to report.">
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
                {[['Sent', ai.sent], ['Completed', ai.completed], ['Asked for a person instead', ai.asked_for_a_person],
                  ['Not finished yet', ai.not_finished_yet], ['Expired', ai.expired], ['Cancelled', ai.cancelled]].map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3 border-b border-slate-100 pb-1.5"><dt className="text-slate-600">{k}</dt><dd className="font-medium tabular-nums text-slate-900">{v}</dd></div>))}
              </dl>
            </Section>)}
        </div>
      </>}
    </div>
  );
}
