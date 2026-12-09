/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Marketing > Community (community:read). Community register with staff-entered member counts and
// tracked join/site links, engagement activities, versioned community guidelines, and the
// relationship log (community:contacts only, because it holds names of real people).
// Member counts and attendance are typed in by staff and labelled as such; clicks and sign-ups are counted.
import { useCallback, useEffect, useState } from 'react';
import { Archive, BookOpen, CalendarDays, Check, Copy, Plus, RotateCcw, Trash2, Users, X } from 'lucide-react';
import { adminDelete, adminGet, adminPatch, adminPost, adminPut, message, num } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, Td, Th, card } from '../ui';

const API_PATH = '/console/community';
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const ACT_TONE = { planned: 'blue', done: 'green', cancelled: 'red' };
const fmt = (s) => (s ? new Date(`${s.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
const nullable = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v === '' ? null : v]));

function CopyLink({ name, url, notify }) {
  const copy = async () => { try { await navigator.clipboard.writeText(url); notify?.('Link copied.'); } catch { notify?.(url); } };
  return (
    <div className="flex items-center gap-2 py-1.5 border-b border-slate-200 last:border-0 text-xs">
      <span className="w-24 shrink-0 font-semibold text-slate-700">{name}</span>
      <code className="flex-1 min-w-0 truncate text-slate-600">{url}</code>
      <button type="button" onClick={copy} className="rounded-md p-1.5 text-slate-500 hover:bg-white" aria-label={`Copy ${name.toLowerCase()}`}><Copy size={14} /></button>
    </div>
  );
}

function CommunityForm({ data, initial, onSave, onClose }) {
  const [form, setForm] = useState(initial || { name: '', platform: 'whatsapp', join_url: '', description: '' });
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  return (
    <div className="p-5 grid gap-3 sm:grid-cols-3 border-t border-slate-100 bg-slate-50/60">
      <div><label className={label} htmlFor="cm-name">Community name</label>
        <input id="cm-name" className={field} maxLength={160} value={form.name} onChange={e => set('name', e.target.value)} /></div>
      <div><label className={label} htmlFor="cm-platform">Platform</label>
        <select id="cm-platform" className={field} value={form.platform} onChange={e => set('platform', e.target.value)}>
          {data.platforms.map(p => <option key={p.key} value={p.key}>{p.label}</option>)}</select></div>
      <div><label className={label} htmlFor="cm-join">Invite link (https)</label>
        <input id="cm-join" className={field} maxLength={500} value={form.join_url || ''} onChange={e => set('join_url', e.target.value)} placeholder="https://chat.whatsapp.com/…" /></div>
      <div className="sm:col-span-3"><label className={label} htmlFor="cm-desc">What it is for</label>
        <textarea id="cm-desc" rows={2} className={field} maxLength={1000} value={form.description || ''} onChange={e => set('description', e.target.value)} /></div>
      <div className="sm:col-span-3 flex gap-2">
        <Button variant="primary" disabled={!form.name.trim()} onClick={() => onSave(nullable(form))}>Save</Button>
        <Button onClick={onClose}>Cancel</Button>
      </div>
    </div>
  );
}

function CommunityRow({ c, data, act, open, setOpen, notify }) {
  const [editing, setEditing] = useState(false);
  const [count, setCount] = useState({ members: '', as_of: data.today });
  const platform = data.platforms.find(p => p.key === c.platform)?.label || c.platform;
  const m = c.members;
  return (
    <>
      <tr className="hover:bg-slate-50 cursor-pointer" onClick={() => setOpen(open ? null : c.id)}>
        <Td><div className="font-medium text-slate-900">{c.name}</div><div className="text-xs text-slate-500">{c.code}</div></Td>
        <Td className="text-slate-600">{platform}</Td>
        <Td>{c.status === 'active' ? <Chip tone="green">Active</Chip> : <Chip>Archived</Chip>}</Td>
        <Td className="text-right tabular-nums">{m ? <>{num(m.count)}{m.change != null && <span className={`ml-1 text-xs ${m.change >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>{m.change >= 0 ? '+' : ''}{num(m.change)}</span>}</> : <span className="text-slate-400">Not entered</span>}</Td>
        <Td className="text-right tabular-nums">{num(c.join_clicks)}</Td>
        <Td className="text-right tabular-nums">{num(c.results.signups)}</Td>
        <Td className="text-right tabular-nums">{num(c.results.verified)}</Td>
      </tr>
      {open && (
        <tr><td colSpan={7} className="border-t border-slate-100 bg-slate-50/60">
          {editing ? (
            <CommunityForm data={data} onClose={() => setEditing(false)}
              initial={{ name: c.name, platform: c.platform, join_url: c.join_url || '', description: c.description || '' }}
              onSave={async (body) => { if (await act(() => adminPatch(`${API_PATH}/communities/${c.id}`, body), 'Community saved.')) setEditing(false); }} />
          ) : (
            <div className="p-5 grid gap-5 lg:grid-cols-2">
              <div className="space-y-3 text-sm">
                <p className="text-slate-700">{c.description || <span className="text-slate-400">No description.</span>}</p>
                <div>
                  <h4 className="text-xs font-semibold text-slate-600 mb-1">Member counts (entered by staff from the platform)</h4>
                  {c.members_history.length ? (
                    <ul className="text-xs text-slate-600 space-y-0.5">
                      {c.members_history.map(h => <li key={h.as_of}>{fmt(h.as_of)}: <span className="tabular-nums font-medium text-slate-800">{num(h.count)}</span></li>)}
                    </ul>) : <p className="text-xs text-slate-500">No count entered yet.</p>}
                  {m && <p className="mt-1 text-[11px] text-slate-500">Latest entered by {m.entered_by || 'a former staff member'}.</p>}
                </div>
                {data.can_manage && c.status === 'active' && (
                  <div className="flex flex-wrap items-end gap-2">
                    <div><label className={label} htmlFor={`m-${c.id}`}>Members now</label>
                      <input id={`m-${c.id}`} type="number" min={0} className="w-28 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900" value={count.members} onChange={e => setCount({ ...count, members: e.target.value })} /></div>
                    <div><label className={label} htmlFor={`d-${c.id}`}>As of</label>
                      <input id={`d-${c.id}`} type="date" max={data.today} className="w-40 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm text-slate-900" value={count.as_of} onChange={e => setCount({ ...count, as_of: e.target.value })} /></div>
                    <Button size="sm" variant="primary" disabled={count.members === ''}
                      onClick={async () => { if (await act(() => adminPost(`${API_PATH}/communities/${c.id}/members`, { members: Number(count.members), as_of: count.as_of }), 'Member count recorded.')) setCount({ members: '', as_of: data.today }); }}>Record count</Button>
                  </div>)}
                {data.can_manage && (
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>
                    {c.status === 'active'
                      ? <Button size="sm" icon={Archive} onClick={() => act(() => adminPatch(`${API_PATH}/communities/${c.id}`, { status: 'archived' }), 'Community archived. Its links stop counting.')}>Archive</Button>
                      : <Button size="sm" icon={RotateCcw} onClick={() => act(() => adminPatch(`${API_PATH}/communities/${c.id}`, { status: 'active' }), 'Community reactivated.')}>Reactivate</Button>}
                  </div>)}
              </div>
              <div>
                <h4 className="text-xs font-semibold text-slate-600 mb-2">Tracked links</h4>
                {c.status !== 'active' ? <p className="text-xs text-slate-500">Archived communities have no working links.</p> : <>
                  {c.links.join ? <CopyLink name="Join link" url={c.links.join} notify={notify} /> : <p className="text-xs text-slate-500 py-1.5">Add an invite link to get a join link.</p>}
                  <CopyLink name="Site link" url={c.links.site} notify={notify} />
                  <p className="mt-2 text-[11px] text-slate-500">Share the join link outside the community to count joins. Post the site link inside it: sign-ups from it are tagged with {c.code}.</p>
                </>}
              </div>
            </div>)}
        </td></tr>)}
    </>
  );
}

function Activities({ data, act, notify }) {
  const [form, setForm] = useState(null);
  const [attendance, setAttendance] = useState({});
  const kinds = Object.fromEntries(data.activity_kinds.map(k => [k.key, k.label]));
  const save = async () => {
    const body = nullable({ ...form, community_id: form.community_id ? Number(form.community_id) : '' });
    if (await act(() => adminPost(`${API_PATH}/activities`, body), 'Activity planned.')) setForm(null);
  };
  const copy = async (url) => { try { await navigator.clipboard.writeText(url); notify?.('Link copied.'); } catch { notify?.(url); } };
  return (
    <section className={card}>
      <SectionHeader title="Engagement activities" subtitle="Webinars, AMAs, challenges and meetups. Attendance is entered by staff after the event.">
        {data.can_manage && <Button size="sm" variant="primary" icon={Plus} onClick={() => setForm({ kind: 'webinar', title: '', host: '', starts_on: data.today, ends_on: '', community_id: '' })}>Plan activity</Button>}
      </SectionHeader>
      {form && (
        <div className="px-5 pb-4 grid gap-3 sm:grid-cols-3">
          <div><label className={label} htmlFor="a-kind">Type</label>
            <select id="a-kind" className={field} value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value })}>
              {data.activity_kinds.map(k => <option key={k.key} value={k.key}>{k.label}</option>)}</select></div>
          <div className="sm:col-span-2"><label className={label} htmlFor="a-title">Title</label>
            <input id="a-title" className={field} maxLength={200} value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} /></div>
          <div><label className={label} htmlFor="a-host">Host</label>
            <input id="a-host" className={field} maxLength={120} value={form.host} onChange={e => setForm({ ...form, host: e.target.value })} /></div>
          <div className="grid grid-cols-2 gap-2">
            <div><label className={label} htmlFor="a-start">Starts</label><input id="a-start" type="date" className={field} value={form.starts_on} onChange={e => setForm({ ...form, starts_on: e.target.value })} /></div>
            <div><label className={label} htmlFor="a-end">Ends</label><input id="a-end" type="date" className={field} value={form.ends_on} onChange={e => setForm({ ...form, ends_on: e.target.value })} /></div>
          </div>
          <div><label className={label} htmlFor="a-comm">Community (optional)</label>
            <select id="a-comm" className={field} value={form.community_id} onChange={e => setForm({ ...form, community_id: e.target.value })}>
              <option value="">None</option>
              {data.communities.filter(c => c.status === 'active').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
          <div className="sm:col-span-3 flex gap-2"><Button variant="primary" disabled={!form.title.trim() || !form.starts_on} onClick={save}>Save</Button><Button onClick={() => setForm(null)}>Cancel</Button></div>
        </div>)}
      {data.activities.length === 0 ? <Empty>No activities yet.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[900px]">
          <thead><tr><Th>Activity</Th><Th>Date</Th><Th>Community</Th><Th>Status</Th><Th right>Attendance</Th><Th right>Clicks</Th><Th right>Sign-ups</Th><Th right>Actions</Th></tr></thead>
          <tbody>{data.activities.map(a => {
            const started = a.starts_on <= data.today;
            return (
              <tr key={a.id}>
                <Td><div className="font-medium text-slate-900">{a.title}</div><div className="text-xs text-slate-500">{kinds[a.kind] || a.kind}{a.host ? ` · ${a.host}` : ''}</div></Td>
                <Td className="whitespace-nowrap text-slate-600">{fmt(a.starts_on)}{a.ends_on && a.ends_on !== a.starts_on ? ` – ${fmt(a.ends_on)}` : ''}</Td>
                <Td className="text-slate-600">{a.community || '—'}</Td>
                <Td><Chip tone={ACT_TONE[a.status]}>{a.status}</Chip></Td>
                <Td className="text-right tabular-nums">{a.attendance != null ? num(a.attendance) : '—'}</Td>
                <Td className="text-right tabular-nums">{num(a.results.clicks)}</Td>
                <Td className="text-right tabular-nums">{num(a.results.signups)}</Td>
                <Td className="text-right whitespace-nowrap">
                  <div className="inline-flex flex-wrap justify-end items-center gap-1.5">
                    {a.link && <button type="button" onClick={() => copy(a.link)} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100" aria-label={`Copy link for ${a.title}`} title="Copy tracked link"><Copy size={14} /></button>}
                    {data.can_manage && a.status === 'planned' && started && <>
                      <input type="number" min={0} aria-label={`Attendance for ${a.title}`} placeholder="Attended" className="w-24 rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm"
                        value={attendance[a.id] ?? ''} onChange={e => setAttendance({ ...attendance, [a.id]: e.target.value })} />
                      <Button size="sm" variant="primary" icon={Check} onClick={() => act(() => adminPost(`${API_PATH}/activities/${a.id}/done`, { attendance: attendance[a.id] === undefined || attendance[a.id] === '' ? null : Number(attendance[a.id]) }), 'Marked as done.')}>Done</Button></>}
                    {data.can_manage && a.status === 'planned' && <Button size="sm" icon={X} onClick={() => act(() => adminPost(`${API_PATH}/activities/${a.id}/cancel`), 'Activity cancelled.')}>Cancel</Button>}
                  </div>
                </Td>
              </tr>);
          })}</tbody>
        </table></div>)}
    </section>
  );
}

function Guidelines({ data, act }) {
  const g = data.guidelines;
  const [form, setForm] = useState(null);
  const startEdit = () => setForm({ body: g.draft?.body ?? g.in_force?.body ?? '', change_note: g.draft?.change_note || '' });
  const save = async () => { if (await act(() => adminPut(`${API_PATH}/guidelines/draft`, nullable(form)), 'Draft saved. The Head of Marketing approves it.')) setForm(null); };
  return (
    <section className={card}>
      <SectionHeader title="Community guidelines" subtitle="Drafted by the community team, in force once the Head of Marketing approves. Earlier versions are kept.">
        {data.can_manage && !form && <Button size="sm" icon={BookOpen} onClick={startEdit}>{g.draft ? 'Edit draft' : 'Draft new version'}</Button>}
      </SectionHeader>
      <div className="px-5 pb-5 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 space-y-3">
          {form ? (
            <div className="space-y-3">
              <div><label className={label} htmlFor="g-body">Guidelines text</label>
                <textarea id="g-body" rows={10} className={field} maxLength={20000} value={form.body} onChange={e => setForm({ ...form, body: e.target.value })} /></div>
              <div><label className={label} htmlFor="g-note">What changed</label>
                <input id="g-note" className={field} maxLength={500} value={form.change_note} onChange={e => setForm({ ...form, change_note: e.target.value })} /></div>
              <div className="flex gap-2"><Button variant="primary" disabled={form.body.trim().length < 20} onClick={save}>Save draft</Button><Button onClick={() => setForm(null)}>Cancel</Button></div>
            </div>
          ) : <>
            {g.draft && (
              <div className="rounded-xl ring-1 ring-amber-200 bg-amber-50/60 p-4">
                <div className="flex flex-wrap items-center gap-2 mb-2"><Chip tone="amber">Draft v{g.draft.version}</Chip>
                  <span className="text-xs text-slate-500">by {g.draft.edited_by || 'a former staff member'}{g.draft.change_note ? ` · ${g.draft.change_note}` : ''}</span></div>
                <p className="text-sm text-slate-700 whitespace-pre-wrap">{g.draft.body}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {data.can_approve && <Button size="sm" variant="primary" icon={Check} onClick={() => act(() => adminPost(`${API_PATH}/guidelines/approve`), 'Guidelines approved and in force.')}>Approve</Button>}
                  {data.can_manage && <Button size="sm" icon={Trash2} onClick={() => act(() => adminDelete(`${API_PATH}/guidelines/draft`), 'Draft discarded.')}>Discard draft</Button>}
                </div>
              </div>)}
            {g.in_force ? (
              <div className="rounded-xl ring-1 ring-slate-200 p-4">
                <div className="flex flex-wrap items-center gap-2 mb-2"><Chip tone="green">In force · v{g.in_force.version}</Chip>
                  <span className="text-xs text-slate-500">approved by {g.in_force.approved_by || 'a former staff member'} on {fmt(g.in_force.approved_at)}</span></div>
                <p className="text-sm text-slate-700 whitespace-pre-wrap">{g.in_force.body}</p>
              </div>) : !g.draft && <Empty>No guidelines yet.</Empty>}
          </>}
        </div>
        <div>
          <h4 className="text-xs font-semibold text-slate-600 mb-2">Version history</h4>
          {g.history.length ? (
            <ul className="space-y-1.5 text-xs">
              {g.history.map(h => (
                <li key={h.id} className="flex items-center justify-between gap-2 border-b border-slate-100 pb-1.5">
                  <span className="text-slate-700">v{h.version}{h.change_note ? ` · ${h.change_note}` : ''}</span>
                  <span className="shrink-0 text-slate-500">{h.status === 'in_force' ? 'In force' : 'Superseded'} {fmt(h.approved_at)}</span>
                </li>))}
            </ul>) : <p className="text-xs text-slate-500">No approved versions yet.</p>}
        </div>
      </div>
    </section>
  );
}

function RelationshipLog({ data, notify }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState('');
  const [form, setForm] = useState(null);
  const relations = Object.fromEntries(data.relations.map(r => [r.key, r.label]));
  const load = useCallback(async () => {
    try { setRows((await adminGet(`${API_PATH}/contacts`)).contacts); } catch (err) { setError(message(err, 'The relationship log could not be loaded.')); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn, done) => {
    try { setRows((await fn()).contacts); notify?.(done); setError(''); return true; } catch (err) { setError(message(err, 'That did not work.')); return false; }
  };
  const save = async () => {
    const body = nullable({ ...form, community_id: form.community_id ? Number(form.community_id) : '' });
    delete body.id;
    if (await run(() => (form.id ? adminPatch(`${API_PATH}/contacts/${form.id}`, body) : adminPost(`${API_PATH}/contacts`, body)), 'Contact saved.')) setForm(null);
  };
  return (
    <section className={card}>
      <SectionHeader title="Relationship log" subtitle="Moderators, key members and creators. Visible only to the community team and the Head of Marketing.">
        <Button size="sm" icon={Plus} onClick={() => setForm({ name: '', relation: 'moderator', community_id: '', notes: '', last_contacted_on: '' })}>Add person</Button>
      </SectionHeader>
      {error && <div className="px-5 pb-3"><Banner onClose={() => setError('')}>{error}</Banner></div>}
      {form && (
        <div className="px-5 pb-4 grid gap-3 sm:grid-cols-4">
          <div><label className={label} htmlFor="r-name">Name</label><input id="r-name" className={field} maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
          <div><label className={label} htmlFor="r-rel">Relation</label>
            <select id="r-rel" className={field} value={form.relation} onChange={e => setForm({ ...form, relation: e.target.value })}>
              {data.relations.map(r => <option key={r.key} value={r.key}>{r.label}</option>)}</select></div>
          <div><label className={label} htmlFor="r-comm">Community</label>
            <select id="r-comm" className={field} value={form.community_id} onChange={e => setForm({ ...form, community_id: e.target.value })}>
              <option value="">None</option>{data.communities.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
          <div><label className={label} htmlFor="r-last">Last contacted</label><input id="r-last" type="date" max={data.today} className={field} value={form.last_contacted_on} onChange={e => setForm({ ...form, last_contacted_on: e.target.value })} /></div>
          <div className="sm:col-span-4"><label className={label} htmlFor="r-notes">Notes (work context only)</label>
            <textarea id="r-notes" rows={2} className={field} maxLength={2000} value={form.notes} onChange={e => setForm({ ...form, notes: e.target.value })} /></div>
          <div className="sm:col-span-4 flex gap-2"><Button variant="primary" disabled={!form.name.trim()} onClick={save}>Save</Button><Button onClick={() => setForm(null)}>Cancel</Button></div>
        </div>)}
      {!rows ? (error ? null : <Spinner />) : rows.length === 0 ? <Empty>No one logged yet.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[760px]">
          <thead><tr><Th>Name</Th><Th>Relation</Th><Th>Community</Th><Th>Notes</Th><Th>Last contacted</Th><Th right>Actions</Th></tr></thead>
          <tbody>{rows.map(r => (
            <tr key={r.id}>
              <Td className="font-medium text-slate-900 whitespace-nowrap">{r.name}</Td>
              <Td className="text-slate-600">{relations[r.relation] || r.relation}</Td>
              <Td className="text-slate-600">{r.community || '—'}</Td>
              <Td className="text-slate-600 max-w-sm">{r.notes || '—'}</Td>
              <Td className="whitespace-nowrap">{fmt(r.last_contacted_on)}</Td>
              <Td className="text-right whitespace-nowrap">
                <div className="inline-flex gap-1.5">
                  <Button size="sm" onClick={() => setForm({ id: r.id, name: r.name, relation: r.relation, community_id: r.community_id || '', notes: r.notes || '', last_contacted_on: r.last_contacted_on || '' })}>Edit</Button>
                  <Button size="sm" icon={Trash2} aria-label={`Remove ${r.name}`} onClick={() => run(() => adminDelete(`${API_PATH}/contacts/${r.id}`), 'Removed from the log.')} />
                </div>
              </Td>
            </tr>))}</tbody>
        </table></div>)}
    </section>
  );
}

export default function CommunityTab({ notify }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState(null);
  const load = useCallback(async () => {
    try { setData(await adminGet(API_PATH)); setError(''); } catch (err) { setError(message(err, 'Community could not be loaded.')); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn, done) => {
    try { setData(await fn()); notify?.(done); setError(''); return true; } catch (err) { setError(message(err, 'That did not work.')); return false; }
  };
  if (!data) return error ? <Banner>{error}</Banner> : <Spinner />;
  const t = data.totals;
  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Stat label="Active communities" value={t.active_communities} icon={Users} iconTone="text-emerald-500"
          hint={t.communities_without_count ? `${t.communities_without_count} without a member count` : 'All have a member count'} />
        <Stat label="Members (entered by staff)" value={num(t.members_entered)} hint="Latest count per community, typed in from each platform" />
        <Stat label="Join-link clicks" value={num(t.join_clicks)} hint="Link previews excluded" />
        <Stat label="Sign-ups from community links" value={num(t.signups)} hint={`${num(t.verified)} verified · includes activity links · ${t.upcoming_activities} ${t.upcoming_activities === 1 ? 'activity' : 'activities'} coming up`} icon={CalendarDays} />
      </div>
      <section className={card}>
        <SectionHeader title="Communities" subtitle="Our groups on each platform. Clicks and sign-ups are counted from their tracked links; member counts are entered by staff.">
          {data.can_manage && <Button size="sm" variant="primary" icon={Plus} onClick={() => setCreating(true)}>Add community</Button>}
        </SectionHeader>
        {creating && <CommunityForm data={data} onClose={() => setCreating(false)}
          onSave={async (body) => { if (await act(() => adminPost(`${API_PATH}/communities`, body), 'Community added.')) setCreating(false); }} />}
        {data.communities.length === 0 ? <Empty>No communities yet.</Empty> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[800px]">
            <thead><tr><Th>Community</Th><Th>Platform</Th><Th>Status</Th><Th right>Members</Th><Th right>Join clicks</Th><Th right>Sign-ups</Th><Th right>Verified</Th></tr></thead>
            <tbody>{data.communities.map(c => <CommunityRow key={c.id} c={c} data={data} act={act} open={open === c.id} setOpen={setOpen} notify={notify} />)}</tbody>
          </table></div>)}
      </section>
      <Activities data={data} act={act} notify={notify} />
      <Guidelines data={data} act={act} />
      {data.can_see_contacts && <RelationshipLog data={data} notify={notify} />}
    </div>
  );
}
