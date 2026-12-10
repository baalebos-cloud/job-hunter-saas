/* eslint-disable react/prop-types -- the project does not use the prop-types package */
import { useCallback, useEffect, useState } from 'react';
import { Activity, BadgeCheck, Download, Info, MessageSquareText, Star, TrendingDown, TrendingUp, UserPlus } from 'lucide-react';
import { adminGet, downloadCsv, message, num } from '../adminApi';
import { Banner, Button, Empty, SectionHeader, Segmented, Select, Spinner, Stat, card } from '../ui';
import { Bars } from './AnalyticsTab';

// Marketing > Performance (growth:read). Every figure is counted from platform records
// for one calendar month. Days before active-user tracking began show as "not tracked".
const shortDate = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
const pct = (v) => (v == null ? '—' : `${v}%`);
const TONES = { good: 'border-emerald-200 bg-emerald-50 text-emerald-900', warn: 'border-amber-200 bg-amber-50 text-amber-900',
  info: 'border-slate-200 bg-slate-50 text-slate-700' };

function ActiveBars({ daily }) {
  const max = Math.max(1, ...daily.map(d => (d.jobseekers || 0) + (d.employers || 0)));
  return (
    <div>
      <div className="flex items-end gap-[3px] h-24" role="img" aria-label="Active accounts per day">
        {daily.map(d => {
          const total = (d.jobseekers || 0) + (d.employers || 0);
          return d.tracked
            ? <div key={d.date} title={`${d.date}: ${d.jobseekers} job seekers, ${d.employers} employers`}
                className={`flex-1 rounded-t ${total ? 'bg-sky-500' : 'bg-slate-100'}`} style={{ height: `${Math.max(4, (100 * total) / max)}%` }} />
            : <div key={d.date} title={`${d.date}: not tracked`} className="flex-1 h-full rounded-t border border-dashed border-slate-200" />;
        })}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-slate-400">
        <span>{daily[0]?.date}</span><span>{daily[daily.length - 1]?.date}</span>
      </div>
    </div>
  );
}

function Registrations({ reg }) {
  const [view, setView] = useState('daily');
  const series = view === 'daily' ? reg.daily
    : view === 'weekly' ? reg.weekly.map(w => ({ date: w.week_of, count: w.count }))
      : reg.monthly.map(m => ({ date: m.month, count: m.count }));
  return (
    <section className={card}>
      <SectionHeader title="New job-seeker accounts" subtitle={view === 'daily' ? 'Each day of the month' : view === 'weekly' ? 'Weeks starting Monday, last 12 weeks' : 'Last 12 months'}>
        <Segmented options={[['daily', 'Daily'], ['weekly', 'Weekly'], ['monthly', 'Monthly']]} value={view} onChange={setView} />
      </SectionHeader>
      <div className="px-5 pb-5"><Bars series={series} label="New accounts" /></div>
    </section>
  );
}

function Sources({ rows }) {
  return (
    <section className={`${card} overflow-hidden`}>
      <SectionHeader title="Where sign-ups came from" subtitle="Campaigns, communities, activities, partners and ambassadors, for accounts created this month" />
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-slate-500 border-y border-slate-100">
            <th className="px-5 py-2 font-medium">Source</th><th className="px-3 py-2 font-medium text-right">Clicks</th>
            <th className="px-3 py-2 font-medium text-right">Sign-ups</th><th className="px-3 py-2 font-medium text-right">Click → sign-up</th>
            <th className="px-3 py-2 font-medium text-right">Verified</th><th className="px-5 py-2 font-medium text-right">Paid now</th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {rows.length === 0 && <tr><td colSpan={6} className="px-5 py-6 text-center text-slate-500">No campaigns, communities or partners with tracked links yet.</td></tr>}
            {rows.map(r => (
              <tr key={`${r.type}|${r.name}`}>
                <td className="px-5 py-2"><div className="font-medium text-slate-900">{r.name}</div><div className="text-xs text-slate-500">{r.type}</div></td>
                <td className="px-3 py-2 text-right" title={r.clicks == null ? 'Ambassador links go straight to the site, so clicks are not counted' : undefined}>
                  {r.clicks == null ? <span className="text-slate-400">not tracked</span> : num(r.clicks)}</td>
                <td className="px-3 py-2 text-right">{num(r.signups)}</td>
                <td className="px-3 py-2 text-right text-slate-600">{pct(r.click_to_signup_pct)}</td>
                <td className="px-3 py-2 text-right">{num(r.verified)} <span className="text-xs text-slate-500">{pct(r.verified_pct)}</span></td>
                <td className="px-5 py-2 text-right">{num(r.paid)}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
      <p className="px-5 py-3 border-t border-slate-100 text-xs text-slate-500">Clicks are counted on each tracked link for the days of this month. “Paid now” is accounts on a paid plan today.</p>
    </section>
  );
}

function Feedback({ fb }) {
  const max = Math.max(1, ...fb.distribution.map(d => d.count));
  return (
    <section className={card}>
      <SectionHeader title="User feedback" subtitle={fb.count ? `${num(fb.count)} ratings this month · average ${fb.average} of 5` : 'No ratings this month yet'} />
      <div className="px-5 pb-5 grid grid-cols-1 lg:grid-cols-2 gap-6">
        <ul className="space-y-1.5" aria-label="Ratings">
          {fb.distribution.map(d => (
            <li key={d.rating} className="flex items-center gap-2 text-sm">
              <span className="w-10 text-slate-600 inline-flex items-center gap-0.5">{d.rating}<Star size={12} className="text-amber-500" /></span>
              <div className="flex-1 h-2.5 rounded-full bg-slate-100 overflow-hidden"><div className="h-full bg-amber-400 rounded-full" style={{ width: `${(100 * d.count) / max}%` }} /></div>
              <span className="w-8 text-right text-slate-700">{num(d.count)}</span>
            </li>))}
        </ul>
        <div>
          <div className="text-xs font-medium text-slate-500 mb-2 flex items-center gap-1.5"><MessageSquareText size={14} />Comments (shown without names)</div>
          {fb.comments.length === 0 ? <p className="text-sm text-slate-500">No comments yet.</p> : (
            <ul className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {fb.comments.map((c, i) => (
                <li key={i} className="text-sm rounded-lg border border-slate-100 px-3 py-2"><span className="text-xs text-amber-600 mr-2">{c.rating}★</span>{c.text}</li>))}
            </ul>)}
        </div>
      </div>
    </section>
  );
}

export default function PerformanceTab({ onError }) {
  const [month, setMonth] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    try { setData(await adminGet('/console/performance', month ? { month } : undefined)); setError(''); }
    catch (err) { if (!onError?.(err)) setError(message(err, 'Performance could not be loaded.')); }
  }, [month, onError]);
  useEffect(() => { load(); }, [load]);

  if (error) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const { registrations: reg, active: act } = data;
  const change = reg.change_pct;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Performance · {data.label}</h1>
          <p className="text-sm text-slate-500">Counted from Baalebos records{data.is_current ? `, up to ${shortDate(data.today)}` : ''}. Nothing is estimated.</p>
        </div>
        <div className="flex items-center gap-2">
          <Select label="Month" value={data.month} onChange={setMonth}
            options={data.months.map(m => [m, new Date(`${m}-01T00:00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })])} />
          <Button icon={Download} onClick={() => downloadCsv('/console/performance.csv', { month: data.month }, `baalebos-performance-${data.month}.csv`)}>Monthly report</Button>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Stat label="New job-seeker accounts" value={num(reg.total)} icon={UserPlus}
          hint={change == null ? `${num(reg.previous_month)} last month` : `${change > 0 ? '+' : ''}${change}% on last month (${num(reg.previous_month)})`}
          hintTone={change == null ? 'text-slate-500' : change >= 0 ? 'text-emerald-600' : 'text-rose-600'} />
        <Stat label="Verified their email" value={pct(reg.verified_pct)} icon={BadgeCheck} hint={`${num(reg.verified)} of ${num(reg.total)} · ${num(reg.employers)} new employers`} />
        <Stat label="Active in the last 7 days" value={act.last_7_days == null ? '—' : num(act.last_7_days)} icon={Activity}
          hint={!data.is_current ? 'Only shown for the current month' : act.last_7_days == null ? 'Shown once 7 days are counted'
            : act.last_30_days == null ? '30-day figure once 30 days are counted' : `${num(act.last_30_days)} in the last 30 days`} />
        <Stat label="Average daily active job seekers" value={act.average_daily_jobseekers == null ? '—' : act.average_daily_jobseekers}
          icon={change != null && change < 0 ? TrendingDown : TrendingUp}
          hint={act.peak_daily_jobseekers == null ? 'Not counted yet' : `Peak ${num(act.peak_daily_jobseekers)} in a day`} />
      </div>

      {data.notes.length > 0 && (
        <section className={card}>
          <SectionHeader title="What stands out" subtitle="Plain rules over the numbers on this page" />
          <ul className="px-5 pb-5 space-y-2">
            {data.notes.map(n => (
              <li key={n.text} className={`text-sm rounded-lg border px-3 py-2 flex gap-2 ${TONES[n.tone] || TONES.info}`}>
                <Info size={15} className="shrink-0 mt-0.5" /><span>{n.text}</span></li>))}
          </ul>
        </section>)}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <Registrations reg={reg} />
        <section className={card}>
          <SectionHeader title="Active accounts per day" subtitle={act.tracking_since ? `Job seekers and employers who used Baalebos, counted since ${shortDate(act.tracking_since)}` : 'Counting starts when this release goes live'} />
          <div className="px-5 pb-5">
            {act.daily.length ? <ActiveBars daily={act.daily} /> : <Empty>No days to show.</Empty>}
            <p className="mt-2 text-[11px] text-slate-500"><span className="inline-block w-2.5 h-2.5 align-middle border border-dashed border-slate-300 rounded-sm mr-1" />not tracked (before counting began)</p>
          </div>
        </section>
      </div>

      <Sources rows={data.sources} />
      <Feedback fb={data.feedback} />
    </div>
  );
}
