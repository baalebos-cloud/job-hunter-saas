/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Finance (finance:read): subscriptions by plan, revenue estimate at list price and
// payment problems. Names and emails appear only with finance:customers.
import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CreditCard, Download, ExternalLink, Wallet, XCircle } from 'lucide-react';
import { adminGet, ago, downloadCsv, message, num } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, Td, Th, card } from '../ui';

const usd = (n) => `$${num(n)}`;
const monthName = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString(undefined, { month: 'short', year: '2-digit' });

function MonthlyChart({ months }) {
  const max = Math.max(1, ...months.flatMap(m => [m.upgrades, m.cancellations, m.payment_failures]));
  const bar = (value, color, label) => (
    <div title={`${label}: ${value}`} className={`w-2 rounded-t ${value ? color : 'bg-slate-100'}`}
      style={{ height: `${Math.max(3, (100 * value) / max)}%` }} />
  );
  return (
    <div className="px-5 pb-5">
      <div className="flex items-end gap-2 h-32" role="img"
        aria-label={`Last 12 months: ${months.reduce((n, m) => n + m.upgrades, 0)} upgrades, ${months.reduce((n, m) => n + m.cancellations, 0)} cancellations`}>
        {months.map(m => (
          <div key={m.month} className="flex-1 flex items-end justify-center gap-0.5 h-full">
            {bar(m.upgrades, 'bg-emerald-500', 'Upgrades')}{bar(m.cancellations, 'bg-slate-400', 'Cancellations')}
            {bar(m.payment_failures, 'bg-rose-500', 'Failed payments')}
          </div>))}
      </div>
      <div className="mt-1 flex gap-2 text-[10px] text-slate-400">{months.map(m => <span key={m.month} className="flex-1 text-center">{monthName(m.month)}</span>)}</div>
      <div className="mt-3 flex flex-wrap gap-3 text-xs text-slate-600">
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-emerald-500" />Upgrades</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-slate-400" />Cancellations</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-rose-500" />Failed payments</span>
      </div>
    </div>
  );
}

export default function FinanceTab({ onError }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState(false);
  const load = useCallback(async () => {
    try { setData(await adminGet('/console/finance')); setError(''); }
    catch (err) { if (!onError?.(err)) setError(message(err, 'Finance figures could not be loaded.')); }
  }, [onError]);
  useEffect(() => { load(); }, [load]);

  const exportCsv = async () => {
    setExporting(true);
    try { await downloadCsv('/console/finance.csv', {}, 'baalebos-finance-12-months.csv'); }
    catch (err) { setError(message(err, 'The export failed.')); }
    finally { setExporting(false); }
  };

  if (error) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  return (
    <div className="space-y-4">
      <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <Stat label="Monthly revenue (estimate)" value={usd(data.estimated_mrr)} icon={Wallet} hint={`About ${usd(data.estimated_arr)} a year at list price`} />
        <Stat label="Active paid subscriptions" value={num(data.active_paid)} icon={CreditCard}
          hint={data.plans.map(p => `${num(p.active)} ${p.name}`).join(' · ')} />
        <Stat label="Payment failed" value={num(data.past_due)} icon={AlertTriangle} highlight={data.past_due > 0}
          hint={data.past_due ? 'Paid plans waiting on a successful payment' : 'No failed payments'} />
        <Stat label="Cancelled" value={num(data.cancelled)} icon={XCircle} hint="Paid plans cancelled (all time)" />
      </div>
      <p className="text-xs text-slate-500">{data.mrr_note}</p>

      <div className="grid xl:grid-cols-3 gap-4">
        <section className={`${card} xl:col-span-2 overflow-hidden`}>
          <SectionHeader title="Last 12 months" subtitle={data.tracked_since ? `Plan changes recorded since ${new Date(`${data.tracked_since}T00:00:00`).toLocaleDateString()}` : 'Plan changes are recorded from the next Stripe event'}>
            <Button icon={Download} busy={exporting} onClick={exportCsv}>CSV</Button>
          </SectionHeader>
          <MonthlyChart months={data.monthly} />
        </section>
        <section className={`${card} overflow-hidden`}>
          <SectionHeader title="By plan" subtitle="Active subscriptions at list price" />
          <table className="w-full text-sm">
            <thead><tr><Th>Plan</Th><Th right>Active</Th><Th right>Per month</Th></tr></thead>
            <tbody>{data.plans.map(p => (
              <tr key={p.plan}><Td>{p.name} <span className="text-xs text-slate-400">{usd(p.price)}</span></Td>
                <Td className="text-right">{num(p.active)}</Td><Td className="text-right font-medium">{usd(p.estimated_mrr)}</Td></tr>))}
            </tbody>
          </table>
          <div className="px-5 py-4 border-t border-slate-100">
            <a href={data.stripe_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm font-semibold text-emerald-700 hover:underline">
              Open Stripe for payments, refunds and invoices <ExternalLink size={13} /></a>
          </div>
        </section>
      </div>

      {data.can_see_customers ? (
        <section className={`${card} overflow-hidden`}>
          <SectionHeader title="Needs attention" subtitle="Paid accounts with a failed or cancelled payment · contains personal data · each view is audited" />
          {(data.attention || []).length === 0 ? <Empty>No failed or cancelled payments.</Empty> : (
            <div className="overflow-x-auto"><table className="w-full text-sm">
              <thead><tr><Th>Account</Th><Th>Plan</Th><Th>Status</Th><Th>Updated</Th></tr></thead>
              <tbody>{data.attention.map(a => (
                <tr key={a.user_id}>
                  <Td><div className="font-medium text-slate-900">{a.name || a.email}</div>
                    <div className="text-xs text-slate-500">{a.email}{a.company ? ` · ${a.company}` : ''}</div></Td>
                  <Td className="capitalize">{a.plan}</Td>
                  <Td><Chip tone={a.status === 'past_due' ? 'red' : 'slate'}>{a.status_label}</Chip></Td>
                  <Td className="text-slate-500">{a.updated_at ? ago(a.updated_at) : '—'}</Td>
                </tr>))}
              </tbody>
            </table></div>
          )}
        </section>
      ) : (
        <p className="text-xs text-slate-500">Your role shows totals only. A finance manager sees the accounts behind failed or cancelled payments.</p>
      )}
    </div>
  );
}
