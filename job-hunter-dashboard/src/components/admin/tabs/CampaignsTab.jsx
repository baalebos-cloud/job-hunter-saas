/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Marketing > Campaigns (marketing:read). Campaigns with tracked links, the content calendar and the
// feature promotion list. Planning needs marketing:manage; approving needs marketing:approve.
// Results are never typed in: clicks come from the tracked link and sign-ups from stored UTM tags.
import { useCallback, useEffect, useState } from 'react';
import { Check, ChevronLeft, ChevronRight, Copy, Megaphone, Plus, RotateCcw, Sparkles, X } from 'lucide-react';
import { adminDelete, adminGet, adminPatch, adminPost, message, num } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, Td, Th, card } from '../ui';

const API_PATH = '/console/marketing';
const STATUS = { draft: ['Draft', 'slate'], scheduled: ['Scheduled', 'blue'], live: ['Live', 'green'],
  ended: ['Ended', 'slate'], cancelled: ['Cancelled', 'red'] };
const POST_TONE = { planned: 'blue', posted: 'green', skipped: 'slate' };
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const parse = (s) => new Date(`${s}T00:00:00`);
const fmt = (s) => (s ? parse(s).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) : '—');
const addDays = (s, n) => { const d = parse(s); d.setDate(d.getDate() + n); return iso(d); };

function CampaignForm({ channels, initial, onSave, onClose, busy }) {
  const [form, setForm] = useState(initial || { name: '', goal: '', channels: [], starts_on: '', ends_on: '' });
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const toggle = (key) => set('channels', form.channels.includes(key) ? form.channels.filter(c => c !== key) : [...form.channels, key]);
  return (
    <div className="p-5 grid gap-4 sm:grid-cols-2 border-t border-slate-100 bg-slate-50/60">
      <div><label className={label} htmlFor="c-name">Campaign name</label>
        <input id="c-name" className={field} maxLength={200} value={form.name} onChange={e => set('name', e.target.value)}
          placeholder="For example: Back-to-campus resume week" /></div>
      <div className="grid grid-cols-2 gap-3">
        <div><label className={label} htmlFor="c-start">Starts</label>
          <input id="c-start" type="date" className={field} value={form.starts_on || ''} onChange={e => set('starts_on', e.target.value)} /></div>
        <div><label className={label} htmlFor="c-end">Ends</label>
          <input id="c-end" type="date" className={field} value={form.ends_on || ''} onChange={e => set('ends_on', e.target.value)} /></div>
      </div>
      <div className="sm:col-span-2"><label className={label} htmlFor="c-goal">Goal</label>
        <textarea id="c-goal" rows={2} className={field} maxLength={1000} value={form.goal || ''} onChange={e => set('goal', e.target.value)}
          placeholder="What should this campaign achieve?" /></div>
      <fieldset className="sm:col-span-2"><legend className={label}>Channels</legend>
        <div className="flex flex-wrap gap-2">
          {channels.map(c => (
            <button key={c.key} type="button" onClick={() => toggle(c.key)} aria-pressed={form.channels.includes(c.key)}
              className={`px-3 py-1.5 rounded-full text-xs font-semibold ring-1 ring-inset ${form.channels.includes(c.key)
                ? 'bg-emerald-50 text-emerald-700 ring-emerald-300' : 'bg-white text-slate-600 ring-slate-200 hover:bg-slate-50'}`}>{c.label}</button>))}
        </div></fieldset>
      <div className="sm:col-span-2 flex flex-wrap gap-2">
        <Button variant="primary" busy={busy} disabled={!form.name.trim()}
          onClick={() => onSave({ ...form, starts_on: form.starts_on || null, ends_on: form.ends_on || null })}>Save draft</Button>
        <Button onClick={onClose}>Cancel</Button>
        <span className="text-xs text-slate-500 self-center">The Head of Marketing approves it. Tracked links appear once it is approved.</span>
      </div>
    </div>
  );
}

function CampaignRow({ c, data, act, open, setOpen, notify }) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState('');
  const [status, tone] = STATUS[c.display_status] || [c.display_status, 'slate'];
  const run = async (key, fn) => { setBusy(key); await fn(); setBusy(''); };
  const copy = async (url) => { try { await navigator.clipboard.writeText(url); notify('Link copied.'); } catch { notify(url); } };
  const names = Object.fromEntries(data.channels.map(ch => [ch.key, ch.label]));
  return (
    <>
      <tr className="hover:bg-slate-50 cursor-pointer" onClick={() => setOpen(open ? null : c.id)}>
        <Td><div className="font-medium text-slate-900">{c.name}</div><div className="text-xs text-slate-500">{c.code}</div></Td>
        <Td className="text-slate-600">{c.channels.map(k => names[k] || k).join(', ') || '—'}</Td>
        <Td className="whitespace-nowrap text-slate-600">{c.starts_on ? `${fmt(c.starts_on)} – ${fmt(c.ends_on)}` : 'No dates'}</Td>
        <Td><Chip tone={tone}>{status}</Chip></Td>
        <Td className="text-right tabular-nums">{num(c.results.clicks)}</Td>
        <Td className="text-right tabular-nums">{num(c.results.signups)}</Td>
        <Td className="text-right tabular-nums">{num(c.results.verified)}</Td>
        <Td className="text-right tabular-nums">{num(c.results.paid)}</Td>
      </tr>
      {open && (
        <tr><td colSpan={8} className="border-t border-slate-100 bg-slate-50/60">
          {editing ? (
            <CampaignForm channels={data.channels} busy={busy === 'save'} onClose={() => setEditing(false)}
              initial={{ name: c.name, goal: c.goal || '', channels: c.channels, starts_on: c.starts_on || '', ends_on: c.ends_on || '' }}
              onSave={(body) => run('save', async () => { if (await act(() => adminPatch(`${API_PATH}/campaigns/${c.id}`, body), 'Campaign saved.')) setEditing(false); })} />
          ) : (
            <div className="p-5 grid gap-4 lg:grid-cols-2">
              <div className="space-y-2 text-sm">
                {c.review_note && <Banner tone="amber">Sent back: {c.review_note}</Banner>}
                <p className="text-slate-700">{c.goal || <span className="text-slate-400">No goal written.</span>}</p>
                <p className="text-xs text-slate-500">Owner {c.owner || '—'}{c.approved_by ? ` · approved by ${c.approved_by}` : ''}</p>
                {c.partners?.length > 0 && <p className="text-xs text-slate-500">Joint campaign with {c.partners.join(', ')} (see Partnerships)</p>}
                <div className="flex flex-wrap gap-2 pt-1">
                  {data.can_manage && c.status === 'draft' && <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>}
                  {data.can_approve && c.status === 'draft' && <Button size="sm" variant="primary" icon={Check} busy={busy === 'approve'}
                    onClick={() => run('approve', () => act(() => adminPost(`${API_PATH}/campaigns/${c.id}/approve`), 'Campaign approved.'))}>Approve</Button>}
                  {data.can_approve && c.status === 'approved' && <>
                    <input aria-label="What needs to change" className={`${field} max-w-xs py-1.5`} value={note} onChange={e => setNote(e.target.value)} placeholder="What needs to change?" />
                    <Button size="sm" icon={RotateCcw} disabled={!note.trim()} busy={busy === 'back'}
                      onClick={() => run('back', () => act(() => adminPost(`${API_PATH}/campaigns/${c.id}/send-back`, { note }), 'Sent back to draft.'))}>Send back</Button></>}
                  {c.status !== 'cancelled' && (c.status === 'draft' ? data.can_manage : data.can_approve) &&
                    <Button size="sm" icon={X} busy={busy === 'cancel'}
                      onClick={() => run('cancel', () => act(() => adminPost(`${API_PATH}/campaigns/${c.id}/cancel`), 'Campaign cancelled.'))}>Cancel campaign</Button>}
                </div>
              </div>
              <div>
                <h4 className="text-xs font-semibold text-slate-600 mb-2">Tracked links</h4>
                {c.links.length ? c.links.map(l => (
                  <div key={l.channel} className="flex items-center gap-2 py-1.5 border-b border-slate-200 last:border-0 text-xs">
                    <span className="w-20 shrink-0 font-semibold text-slate-700">{names[l.channel] || l.channel}</span>
                    <code className="flex-1 min-w-0 truncate text-slate-600">{l.url}</code>
                    <button type="button" onClick={() => copy(l.url)} className="rounded-md p-1.5 text-slate-500 hover:bg-white" aria-label={`Copy ${l.channel} link`}><Copy size={14} /></button>
                  </div>)) : <p className="text-xs text-slate-500">Links appear once the campaign is approved. Clicks count only while it is live.</p>}
              </div>
            </div>)}
        </td></tr>)}
    </>
  );
}

function Calendar({ data, act }) {
  const [week, setWeek] = useState(null);
  const [cal, setCal] = useState(null);
  const [form, setForm] = useState(null);
  const load = useCallback(async (w) => {
    try { setCal(await adminGet(`${API_PATH}/calendar`, w ? { week: w } : undefined)); } catch { setCal({ error: true }); }
  }, []);
  useEffect(() => { load(week); }, [week, load]);
  if (!cal) return <Spinner />;
  if (cal.error) return <Empty>The calendar could not be loaded.</Empty>;
  const names = Object.fromEntries(data.channels.map(ch => [ch.key, ch.label]));
  const days = Array.from({ length: 7 }, (_, i) => addDays(cal.week_start, i));
  const save = async () => { if (await act(() => adminPost(`${API_PATH}/posts`, { ...form, campaign_id: form.campaign_id ? Number(form.campaign_id) : null }), 'Post planned.')) { setForm(null); load(week); } };
  const setStatus = async (p, status) => { if (await act(() => adminPatch(`${API_PATH}/posts/${p.id}`, { status }), status === 'posted' ? 'Marked as posted.' : 'Marked as skipped.')) load(week); };
  const remove = async (p) => { if (await act(() => adminDelete(`${API_PATH}/posts/${p.id}`), 'Post removed.')) load(week); };
  return (
    <section className={card}>
      <SectionHeader title="Content calendar" subtitle={`${fmt(cal.week_start)} – ${fmt(cal.week_end)} · ${cal.totals.planned} planned, ${cal.totals.posted} posted, ${cal.totals.skipped} skipped`}>
        <Button size="sm" icon={ChevronLeft} aria-label="Previous week" onClick={() => setWeek(addDays(cal.week_start, -7))} />
        <Button size="sm" onClick={() => setWeek(null)}>This week</Button>
        <Button size="sm" icon={ChevronRight} aria-label="Next week" onClick={() => setWeek(addDays(cal.week_start, 7))} />
        {data.can_manage && <Button size="sm" variant="primary" icon={Plus} onClick={() => setForm({ day: days[0], channel: 'linkedin', text: '', campaign_id: '' })}>Plan a post</Button>}
      </SectionHeader>
      {form && (
        <div className="px-5 pb-4 grid gap-3 sm:grid-cols-4">
          <div><label className={label} htmlFor="p-day">Day</label><input id="p-day" type="date" className={field} value={form.day} onChange={e => setForm({ ...form, day: e.target.value })} /></div>
          <div><label className={label} htmlFor="p-ch">Channel</label>
            <select id="p-ch" className={field} value={form.channel} onChange={e => setForm({ ...form, channel: e.target.value })}>
              {data.channels.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}</select></div>
          <div className="sm:col-span-2"><label className={label} htmlFor="p-camp">Campaign (optional)</label>
            <select id="p-camp" className={field} value={form.campaign_id} onChange={e => setForm({ ...form, campaign_id: e.target.value })}>
              <option value="">None</option>
              {data.campaigns.filter(c => c.status !== 'cancelled').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
          <div className="sm:col-span-4"><label className={label} htmlFor="p-text">What will be posted</label>
            <textarea id="p-text" rows={3} className={field} maxLength={2000} value={form.text} onChange={e => setForm({ ...form, text: e.target.value })}
              placeholder="Paste or write the post. Ready-made job posts are in the Content tab." /></div>
          <div className="sm:col-span-4 flex gap-2"><Button variant="primary" disabled={!form.text.trim()} onClick={save}>Add to calendar</Button><Button onClick={() => setForm(null)}>Cancel</Button></div>
        </div>)}
      <div className="px-5 pb-5 overflow-x-auto">
        <div className="grid grid-cols-7 gap-2 min-w-[840px]">
          {days.map(d => (
            <div key={d} className={`rounded-xl border p-2 min-h-[120px] ${d === data.today ? 'border-emerald-300 bg-emerald-50/40' : 'border-slate-200'}`}>
              <div className="text-xs font-semibold text-slate-500 mb-1.5">{parse(d).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' })}</div>
              {cal.posts.filter(p => p.day === d).map(p => (
                <div key={p.id} className="rounded-lg bg-white ring-1 ring-slate-200 p-2 mb-1.5 text-xs">
                  <div className="flex items-center justify-between gap-1 mb-1"><span className="font-semibold text-slate-700">{names[p.channel] || p.channel}</span><Chip tone={POST_TONE[p.status]}>{p.status}</Chip></div>
                  <p className="text-slate-600 line-clamp-3 break-words" title={p.text}>{p.text}</p>
                  {p.campaign && <p className="mt-1 text-[11px] text-slate-500 truncate">{p.campaign}</p>}
                  {data.can_manage && p.status === 'planned' && (
                    <div className="mt-1.5 flex flex-wrap gap-x-1.5 gap-y-0.5">
                      <button type="button" className="text-emerald-700 font-semibold hover:underline" onClick={() => setStatus(p, 'posted')}>Posted</button>
                      <button type="button" className="text-slate-500 hover:underline" onClick={() => setStatus(p, 'skipped')}>Skip</button>
                      <button type="button" className="text-rose-600 hover:underline" onClick={() => remove(p)}>Remove</button>
                    </div>)}
                </div>))}
            </div>))}
        </div>
      </div>
    </section>
  );
}

function Features({ data, act }) {
  const [form, setForm] = useState(null);
  const [promote, setPromote] = useState({});
  const save = async () => {
    const ok = form.id ? await act(() => adminPatch(`${API_PATH}/features/${form.id}`, { name: form.name, wording: form.wording }), 'Wording saved. It needs approval again.')
      : await act(() => adminPost(`${API_PATH}/features`, form), 'Feature added.');
    if (ok) setForm(null);
  };
  return (
    <section className={card}>
      <SectionHeader title="Feature promotion" subtitle="Approved wording for each feature, and when it was last promoted">
        {data.can_manage && <Button size="sm" icon={Plus} onClick={() => setForm({ name: '', wording: '' })}>Add feature</Button>}
      </SectionHeader>
      {form && (
        <div className="px-5 pb-4 grid gap-3 sm:grid-cols-3">
          <div><label className={label} htmlFor="f-name">Feature</label><input id="f-name" className={field} maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
          <div className="sm:col-span-2"><label className={label} htmlFor="f-word">Wording to use</label>
            <textarea id="f-word" rows={2} className={field} maxLength={2000} value={form.wording} onChange={e => setForm({ ...form, wording: e.target.value })} /></div>
          <div className="sm:col-span-3 flex gap-2"><Button variant="primary" disabled={!form.name.trim() || !form.wording.trim()} onClick={save}>Save</Button><Button onClick={() => setForm(null)}>Cancel</Button></div>
        </div>)}
      {data.features.length === 0 ? <Empty>No features listed yet.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[720px]">
          <thead><tr><Th>Feature</Th><Th>Wording</Th><Th>Status</Th><Th>Last promoted</Th><Th right>Actions</Th></tr></thead>
          <tbody>{data.features.map(f => (
            <tr key={f.id}>
              <Td className="font-medium text-slate-900 whitespace-nowrap">{f.name}</Td>
              <Td className="text-slate-600 max-w-md">{f.wording}</Td>
              <Td>{f.status === 'approved' ? <Chip tone="green">Approved</Chip> : <Chip>Draft</Chip>}</Td>
              <Td className="whitespace-nowrap">{fmt(f.last_promoted_on)}</Td>
              <Td className="text-right whitespace-nowrap">
                <div className="inline-flex flex-wrap justify-end items-center gap-1.5">
                  {data.can_approve && f.status === 'draft' && <Button size="sm" variant="primary" icon={Check} onClick={() => act(() => adminPost(`${API_PATH}/features/${f.id}/approve`), 'Wording approved.')}>Approve</Button>}
                  {data.can_manage && f.status === 'approved' && <>
                    <input type="date" aria-label={`Promotion date for ${f.name}`} max={data.today} className="w-36 rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm text-slate-900" value={promote[f.id] || data.today}
                      onChange={e => setPromote({ ...promote, [f.id]: e.target.value })} />
                    <Button size="sm" icon={Sparkles} onClick={() => act(() => adminPost(`${API_PATH}/features/${f.id}/promoted`, { day: promote[f.id] || data.today }), 'Promotion recorded.')}>Promoted</Button></>}
                  {data.can_manage && <Button size="sm" onClick={() => setForm({ id: f.id, name: f.name, wording: f.wording })}>Edit</Button>}
                </div>
              </Td>
            </tr>))}</tbody>
        </table></div>)}
    </section>
  );
}

export default function CampaignsTab({ notify }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(null);
  const load = useCallback(async () => {
    try { setData(await adminGet(API_PATH)); setError(''); } catch (err) { setError(message(err, 'Marketing could not be loaded.')); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn, done) => {
    try { await fn(); notify?.(done); await load(); return true; } catch (err) { setError(message(err, 'That did not work.')); return false; }
  };
  if (!data) return error ? <Banner>{error}</Banner> : <Spinner />;
  const totals = data.campaigns.reduce((t, c) => ({ clicks: t.clicks + c.results.clicks, signups: t.signups + c.results.signups,
    verified: t.verified + c.results.verified }), { clicks: 0, signups: 0, verified: 0 });
  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Stat label="Live campaigns" value={data.by_status.live} hint={`${data.by_status.scheduled} scheduled`} icon={Megaphone} iconTone="text-emerald-500" />
        <Stat label="Drafts waiting" value={data.by_status.draft} hint="Need approval before links work" />
        <Stat label="Clicks on tracked links" value={num(totals.clicks)} hint="All campaigns, link previews excluded" />
        <Stat label="Sign-ups from campaigns" value={num(totals.signups)} hint={`${num(totals.verified)} verified`} />
      </div>
      <section className={card}>
        <SectionHeader title="Campaigns" subtitle="Clicks, sign-ups, verified and paid accounts are counted automatically from each campaign's tracked links">
          {data.can_manage && <Button size="sm" variant="primary" icon={Plus} onClick={() => setCreating(true)}>New campaign</Button>}
        </SectionHeader>
        {creating && <CampaignForm channels={data.channels} busy={busy} onClose={() => setCreating(false)}
          onSave={async (body) => { setBusy(true); if (await act(() => adminPost(`${API_PATH}/campaigns`, body), 'Draft saved.')) setCreating(false); setBusy(false); }} />}
        {data.campaigns.length === 0 ? <Empty>No campaigns yet.</Empty> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[860px]">
            <thead><tr><Th>Campaign</Th><Th>Channels</Th><Th>Dates</Th><Th>Status</Th><Th right>Clicks</Th><Th right>Sign-ups</Th><Th right>Verified</Th><Th right>Paid</Th></tr></thead>
            <tbody>{data.campaigns.map(c => <CampaignRow key={c.id} c={c} data={data} act={act} open={open === c.id} setOpen={setOpen} notify={notify} />)}</tbody>
          </table></div>)}
      </section>
      <Calendar data={data} act={act} />
      <Features data={data} act={act} />
    </div>
  );
}
