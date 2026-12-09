/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Legal monthly summary (legal:read or compliance:read). Totals only: no names, emails, matter
// titles or other side. Months use UTC. Register status is as of today; everything else is for
// the chosen month. The audit coverage table is enforced by a test in CI.
import { useCallback, useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { adminGet, downloadCsv, message } from '../adminApi';
import { Banner, Button, Chip, Spinner, Td, Th, card } from '../ui';

const API_PATH = '/console/legal-summary';
const KIND = { access: 'access', erasure: 'erasure', rectification: 'correction', objection: 'objection' };
const MATTER_KIND = { contract_review: 'contract review', partner_agreement: 'partner', takedown: 'takedown', dispute: 'dispute', other: 'other' };
const monthName = (m) => new Date(`${m}-01T00:00:00Z`).toLocaleDateString(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' });

function Row({ label, value, tone = '' }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-dashed border-slate-200 py-2 last:border-0">
      <span className="text-sm text-slate-700">{label}</span>
      <span className={`text-sm font-semibold tabular-nums ${tone}`}>{value}</span>
    </div>
  );
}

function Block({ title, subtitle, children }) {
  return (
    <section className={`${card} min-w-0`}>
      <div className="border-b border-slate-100 px-5 py-4">
        <h3 className="font-semibold text-slate-900">{title}</h3>
        {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
      </div>
      <div className="px-5 py-2">{children}</div>
    </section>
  );
}

const split = (obj, labels) => Object.keys(labels).map(k => obj[k] ?? 0).join(' / ');

export default function SummaryTab() {
  const [month, setMonth] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback((m) => adminGet(API_PATH, m ? { month: m } : undefined)
    .then(d => { setData(d); setMonth(d.month); setError(''); })
    .catch(err => setError(message(err, 'The summary could not be loaded.'))), []);
  useEffect(() => { load(''); }, [load]);

  const download = async () => {
    setBusy(true);
    try { await downloadCsv(`${API_PATH}.csv`, { month }, `legal-summary-${month}.csv`); }
    catch (err) { setError(message(err, 'The CSV could not be downloaded.')); }
    finally { setBusy(false); }
  };

  if (error && !data) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const { documents: d, privacy: p, matters: m, compliance: c } = data;

  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <section className={card}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="font-semibold text-slate-900">Legal monthly summary</h2>
            <p className="text-sm text-slate-500">Totals only. No names, emails or matter titles. Months use UTC.
              {data.current_month && ' This month is still in progress.'}</p>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="sum-month" className="sr-only">Month</label>
            <select id="sum-month" value={month} onChange={e => load(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500/40">
              {data.months.map(x => <option key={x} value={x}>{monthName(x)}</option>)}
            </select>
            <Button icon={Download} busy={busy} onClick={download}>Download CSV</Button>
          </div>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4">
          {[['Documents published', d.published, ''],
            ['Privacy requests closed on time', `${p.closed_on_time} of ${p.closed}`, p.closed_late ? 'text-rose-600' : 'text-emerald-700'],
            ['Matters opened / closed', `${m.opened} / ${m.closed}`, ''],
            ['Register items at risk now', c.by_status_now.at_risk, c.by_status_now.at_risk ? 'text-amber-600' : '']].map(([label, value, tone]) => (
            <div key={label} className="border-slate-100 px-5 py-4 [&:not(:last-child)]:border-r">
              <p className="text-xs text-slate-500">{label}</p>
              <p className={`mt-1 text-2xl font-bold tabular-nums ${tone}`}>{value}</p>
            </div>))}
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-2">
        <Block title="Legal documents" subtitle="From the document history; sent back is counted from the audit log">
          <Row label="Published" value={d.published} />
          <Row label="… of which material changes (users notified)" value={d.published_material} />
          <Row label="Approved" value={d.approved} />
          <Row label="Sent back for changes" value={d.sent_back} />
          <Row label="In review now" value={d.in_review_now} />
        </Block>
        <Block title="Privacy requests" subtitle="Deadline: 30 days from confirmation, extendable once">
          <Row label="Received (confirmed)" value={p.received} />
          <Row label="… access / erasure / correction / objection" value={split(p.received_by_kind, KIND)} />
          <Row label="Closed on time" value={p.closed_on_time} tone={p.closed_on_time ? 'text-emerald-700' : ''} />
          <Row label="Closed late" value={p.closed_late} tone={p.closed_late ? 'text-rose-600' : ''} />
          <Row label="… of which refused" value={p.refused} />
          <Row label="Deadline extended" value={p.extended} />
          <Row label="Open and overdue at month end" value={p.open_overdue_at_month_end} tone={p.open_overdue_at_month_end ? 'text-rose-600' : ''} />
          <Row label="Unconfirmed public requests deleted after 30 days" value={p.unconfirmed_expired} />
        </Block>
        <Block title="Legal matters" subtitle="Counts by type, no titles or other side">
          <Row label="Opened" value={m.opened} />
          <Row label="… contract review / partner / takedown / dispute / other" value={split(m.opened_by_kind, MATTER_KIND)} />
          <Row label="Closed" value={m.closed} />
          <Row label="Open at month end" value={m.open_at_month_end} />
          <Row label="On legal hold at month end" value={m.on_hold_at_month_end} />
          <Row label="Files downloaded" value={m.files_downloaded} />
        </Block>
        <Block title="Compliance" subtitle="Register status is as of today; sign-offs are for the month">
          <Row label="Register items" value={c.items_now} />
          <Row label="… compliant / in progress / at risk / not assessed"
            value={['compliant', 'in_progress', 'at_risk', 'not_assessed'].map(s => c.by_status_now[s]).join(' / ')} />
          <Row label="Reviews past their date" value={c.reviews_past_date_now} tone={c.reviews_past_date_now ? 'text-rose-600' : ''} />
          <Row label="Feature sign-offs approved / rejected / withdrawn"
            value={['approved', 'rejected', 'withdrawn'].map(s => c.signoffs[s]).join(' / ')} />
        </Block>
      </div>

      <section className={card}>
        <div className="border-b border-slate-100 px-5 py-4">
          <h3 className="font-semibold text-slate-900">Audit coverage</h3>
          <p className="text-xs text-slate-500">Every action that changes legal data writes to the audit log. A test in CI fails the build if a new one doesn&apos;t.</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px]">
            <thead><tr><Th>Area</Th><Th>Actions</Th><Th>Status</Th><Th right>Events this month</Th></tr></thead>
            <tbody>
              {data.audit_coverage.map(row => (
                <tr key={row.area}>
                  <Td className="whitespace-nowrap font-medium text-slate-800">{row.area}</Td>
                  <Td className="text-slate-600">{row.actions}</Td>
                  <Td><Chip tone={row.logged ? 'green' : 'red'}>{row.logged ? 'Logged' : 'Not logged'}</Chip></Td>
                  <Td className="text-right tabular-nums">{row.events}</Td>
                </tr>))}
              <tr>
                <Td className="whitespace-nowrap font-medium text-slate-800">Users</Td>
                <Td className="text-slate-600">dismissing a &quot;policy updated&quot; notice</Td>
                <Td><Chip>Not a legal staff action</Chip></Td>
                <Td className="text-right text-slate-400">—</Td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="mx-5 my-4 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          Events are counted from the audit log by action name (for example legal.published). Who did what is not shown here;
          it stays in Security &amp; governance → Audit trail for people with audit access.</p>
      </section>
    </div>
  );
}
