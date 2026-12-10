/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Marketing > Partnerships (partners:read). One pipeline for student organisations, influencers,
// promotional partners and institutions. Readers see the pipeline, follow-up dates, the Legal
// review status and counted results. Managers (partners:manage) also see the contact person,
// notes and history, and move partners along. "Agreed" opens a partner-agreement matter in
// Legal; only the Head of Marketing (marketing:approve) can make a partner active, and only
// once Legal has closed that matter.
import { useCallback, useEffect, useState } from 'react';
import { AlarmClock, Copy, Handshake, Plus, Scale, Send } from 'lucide-react';
import { adminGet, adminPatch, adminPost, message, num } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, card } from '../ui';

const API_PATH = '/console/partners';
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const BOARD = ['prospect', 'contacted', 'in_talks', 'agreed', 'active'];
const MOVES = {
  prospect: ['contacted', 'in_talks', 'agreed'],
  contacted: ['prospect', 'in_talks', 'agreed'],
  in_talks: ['prospect', 'contacted', 'agreed'],
  agreed: ['in_talks', 'active'],
  active: [],
};
const fmt = (s) => (s ? new Date(`${s.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
const when = (s) => (s ? new Date(s).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
const EMPTY = { name: '', kind: 'student_org', summary: '', owner_id: '', next_follow_up: '', campaign_id: '', contact_name: '', contact_email: '', contact_phone: '' };

function followUp(p) {
  if (p.stage === 'ended') return null;
  if (p.overdue_days > 0) return <span className="text-red-700 font-medium">Follow-up overdue {p.overdue_days} day{p.overdue_days === 1 ? '' : 's'}</span>;
  if (p.next_follow_up) return <span>Follow up {fmt(p.next_follow_up)}</span>;
  return <span className="text-slate-400">No follow-up date</span>;
}

function PartnerForm({ data, initial, onSave, onClose }) {
  const [form, setForm] = useState(initial);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const save = () => onSave({
    ...form, owner_id: form.owner_id ? Number(form.owner_id) : null, campaign_id: form.campaign_id ? Number(form.campaign_id) : null,
    next_follow_up: form.next_follow_up || null,
  });
  return (
    <div className="p-5 grid gap-3 sm:grid-cols-2">
      <div><label className={label} htmlFor="p-name">Partner</label>
        <input id="p-name" className={field} maxLength={160} value={form.name} onChange={e => set('name', e.target.value)} placeholder="e.g. NACOS, University of Lagos" /></div>
      <div><label className={label} htmlFor="p-kind">Type</label>
        <select id="p-kind" className={field} value={form.kind} onChange={e => set('kind', e.target.value)}>
          {data.kinds.map(k => <option key={k.key} value={k.key}>{k.label}</option>)}</select></div>
      <div className="sm:col-span-2"><label className={label} htmlFor="p-summary">About the partnership</label>
        <textarea id="p-summary" rows={2} className={field} maxLength={1000} value={form.summary} onChange={e => set('summary', e.target.value)}
          placeholder="What we plan to do together. Readers can see this, so keep personal details out." /></div>
      <div><label className={label} htmlFor="p-owner">Owner</label>
        <select id="p-owner" className={field} value={form.owner_id} onChange={e => set('owner_id', e.target.value)}>
          <option value="">Me</option>
          {data.owners.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}</select></div>
      <div><label className={label} htmlFor="p-follow">Next follow-up</label>
        <input id="p-follow" type="date" className={field} value={form.next_follow_up} onChange={e => set('next_follow_up', e.target.value)} /></div>
      <div className="sm:col-span-2"><label className={label} htmlFor="p-campaign">Joint campaign (optional)</label>
        <select id="p-campaign" className={field} value={form.campaign_id} onChange={e => set('campaign_id', e.target.value)}>
          <option value="">None</option>
          {data.campaigns.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
      <div className="sm:col-span-2 rounded-xl bg-amber-50/60 ring-1 ring-amber-100 p-3 grid gap-3 sm:grid-cols-3">
        <p className="sm:col-span-3 text-xs text-amber-800">Contact person: personal data, shown only to the partnerships team.</p>
        <div><label className={label} htmlFor="p-cname">Name</label>
          <input id="p-cname" className={field} maxLength={120} value={form.contact_name} onChange={e => set('contact_name', e.target.value)} /></div>
        <div><label className={label} htmlFor="p-cemail">Email</label>
          <input id="p-cemail" type="email" className={field} maxLength={254} value={form.contact_email} onChange={e => set('contact_email', e.target.value)} /></div>
        <div><label className={label} htmlFor="p-cphone">Phone</label>
          <input id="p-cphone" className={field} maxLength={40} value={form.contact_phone} onChange={e => set('contact_phone', e.target.value)} /></div>
      </div>
      <div className="sm:col-span-2 flex gap-2">
        <Button size="sm" variant="primary" disabled={!form.name.trim()} onClick={save}>Save</Button>
        <Button size="sm" onClick={onClose}>Cancel</Button>
      </div>
    </div>
  );
}

function Results({ r }) {
  return (
    <div className="grid grid-cols-4 gap-2 text-center">
      {[['Clicks', r.clicks], ['Sign-ups', r.signups], ['Verified', r.verified], ['Paid', r.paid]].map(([k, v]) => (
        <div key={k} className="rounded-lg bg-white ring-1 ring-slate-200 py-2"><div className="text-base font-semibold tabular-nums text-slate-900">{num(v)}</div>
          <div className="text-[11px] text-slate-500">{k}</div></div>))}
    </div>
  );
}

function Detail({ p, data, act, notify, onClose }) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState('');
  const [reason, setReason] = useState('');
  const stageLabel = Object.fromEntries(data.stages.map(s => [s.key, s.label]));
  const copy = async () => { try { await navigator.clipboard.writeText(p.link); notify?.('Link copied.'); } catch { notify?.(p.link); } };
  const go = (stage, extra) => act(() => adminPost(`${API_PATH}/${p.id}/stage`, { stage, note: extra || null }),
    stage === 'agreed' ? 'Marked agreed. A partner-agreement matter was sent to Legal.' : `Moved to ${stageLabel[stage]}.`);
  const legalDone = p.legal?.status === 'closed';
  if (editing) {
    return (
      <section className={card}>
        <SectionHeader title={`Edit ${p.name}`} />
        <PartnerForm data={data} onClose={() => setEditing(false)}
          initial={{ name: p.name, kind: p.kind, summary: p.summary || '', owner_id: p.owner_id || '', next_follow_up: p.next_follow_up || '',
            campaign_id: p.campaign?.id || '', contact_name: p.contact?.name || '', contact_email: p.contact?.email || '', contact_phone: p.contact?.phone || '' }}
          onSave={async (body) => { if (await act(() => adminPatch(`${API_PATH}/${p.id}`, body), 'Partner saved.')) setEditing(false); }} />
      </section>
    );
  }
  return (
    <section className={card}>
      <SectionHeader title={p.name} subtitle={`${p.ref} · ${p.kind_label} · ${stageLabel[p.stage]} · owner ${p.owner || '—'}`}>
        <div className="flex gap-2">
          {data.can_manage && p.stage !== 'ended' && <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>}
          <Button size="sm" onClick={onClose}>Close</Button>
        </div>
      </SectionHeader>
      <div className="px-5 pb-5 grid gap-5 lg:grid-cols-3">
        <div className="space-y-3 text-sm">
          <p className="text-slate-700">{p.summary || <span className="text-slate-400">No description yet.</span>}</p>
          <p className="text-xs text-slate-600 flex items-center gap-1.5"><AlarmClock size={14} />{followUp(p) || 'Ended'}</p>
          {p.stage === 'ended' && p.ended_reason && <p className="text-xs text-slate-500">Ended: {p.ended_reason}</p>}
          {p.contact && (
            <div className="rounded-xl bg-amber-50/60 ring-1 ring-amber-100 p-3 text-xs space-y-0.5">
              <div className="font-semibold text-amber-800">Contact person</div>
              {p.contact.name || p.contact.email || p.contact.phone ? <>
                {p.contact.name && <div className="text-slate-800">{p.contact.name}</div>}
                {p.contact.email && <div className="text-slate-600">{p.contact.email}</div>}
                {p.contact.phone && <div className="text-slate-600">{p.contact.phone}</div>}
              </> : <div className="text-slate-500">Not recorded.</div>}
            </div>)}
        </div>
        <div className="space-y-3 text-sm">
          <h4 className="text-xs font-semibold text-slate-600 flex items-center gap-1.5"><Scale size={14} />Legal review</h4>
          {p.legal ? (
            <p className="text-xs text-slate-700">{p.legal.ref} · {p.legal.status_label}{p.legal.closed_on ? ` on ${fmt(p.legal.closed_on)}` : ''}.
              {!legalDone ? ' Legal is reviewing the agreement.' : p.stage === 'agreed' ? ' Read the outcome in Legal matters before going live.' : ''}</p>
          ) : <p className="text-xs text-slate-500">Marking the partner as agreed sends the agreement to Legal for review.</p>}
          {p.activated_by && <p className="text-xs text-slate-500">Made active by {p.activated_by} on {fmt(p.activated_at)}</p>}
          <h4 className="text-xs font-semibold text-slate-600 pt-1">Tracked link</h4>
          {p.link ? (
            <div className="flex items-center gap-2 text-xs"><code className="min-w-0 flex-1 truncate text-slate-600">{p.link}</code>
              <button type="button" onClick={copy} className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100" aria-label="Copy tracked link"><Copy size={14} /></button></div>
          ) : <p className="text-xs text-slate-500">The link works once the partnership is active.</p>}
          <Results r={p.results} />
          {p.campaign && (
            <div className="text-xs text-slate-600 space-y-1.5"><div>Joint campaign: <strong>{p.campaign.name}</strong> ({p.campaign.status})</div>
              {p.campaign.results && <Results r={p.campaign.results} />}</div>)}
        </div>
        <div className="space-y-3 text-sm">
          {data.can_manage && p.stage !== 'ended' && (
            <div className="space-y-2">
              <h4 className="text-xs font-semibold text-slate-600">Move to</h4>
              <div className="flex flex-wrap gap-2">
                {MOVES[p.stage].filter(s => s !== 'active').map(s => (
                  <Button key={s} size="sm" icon={s === 'agreed' ? Send : undefined} onClick={() => go(s)}>
                    {s === 'agreed' ? 'Agreed (send to Legal)' : stageLabel[s]}</Button>))}
                {p.stage === 'agreed' && data.can_approve && (
                  <Button size="sm" variant="primary" disabled={!legalDone} onClick={() => go('active')}
                    title={legalDone ? undefined : 'Waiting for Legal to close the matter'}>Make active</Button>)}
              </div>
              {p.stage === 'agreed' && !data.can_approve && <p className="text-xs text-slate-500">The Head of Marketing makes it active once Legal has closed the matter.</p>}
              <div className="flex gap-2">
                <input aria-label="Why the partnership ended" className={field} maxLength={1000} value={reason} onChange={e => setReason(e.target.value)} placeholder="Reason, to end the partnership" />
                <Button size="sm" disabled={!reason.trim()} onClick={async () => { if (await go('ended', reason)) setReason(''); }}>End</Button>
              </div>
            </div>)}
          {p.history && (
            <div className="space-y-2">
              <h4 className="text-xs font-semibold text-slate-600">Notes and history</h4>
              {p.stage !== 'ended' && (
                <div className="flex gap-2">
                  <input aria-label="Add a note" className={field} maxLength={4000} value={note} onChange={e => setNote(e.target.value)} placeholder="Add a note (partnerships team only)" />
                  <Button size="sm" disabled={!note.trim()} onClick={async () => { if (await act(() => adminPost(`${API_PATH}/${p.id}/notes`, { note }), 'Note added.')) setNote(''); }}>Add</Button>
                </div>)}
              <ul className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                {p.history.map((e, i) => (
                  <li key={i} className="text-xs"><span className="text-slate-400">{when(e.at)} · {e.by || 'Former staff member'}</span>
                    <div className="text-slate-700 whitespace-pre-wrap">{e.action === 'added' ? 'Added to the pipeline.' : e.note}</div></li>))}
              </ul>
            </div>)}
        </div>
      </div>
    </section>
  );
}

export default function PartnershipsTab({ notify }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [showEnded, setShowEnded] = useState(false);
  const load = useCallback(async () => {
    try { setData(await adminGet(API_PATH)); setError(''); } catch (err) { setError(message(err, 'Partnerships could not be loaded.')); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn, done) => {
    try { await fn(); notify?.(done); await load(); return true; } catch (err) { setError(message(err, 'That did not work.')); return false; }
  };
  if (!data) return error ? <Banner>{error}</Banner> : <Spinner />;
  const t = data.totals;
  const stageLabel = Object.fromEntries(data.stages.map(s => [s.key, s.label]));
  const open = data.partners.find(p => p.id === openId);
  const ended = data.partners.filter(p => p.stage === 'ended');
  const cardFor = (p) => (
    <button key={p.id} type="button" onClick={() => setOpenId(openId === p.id ? null : p.id)}
      className={`w-full text-left rounded-xl bg-white p-3 ring-1 transition hover:ring-emerald-300 ${openId === p.id ? 'ring-2 ring-emerald-500' : p.overdue_days > 0 ? 'ring-red-200' : 'ring-slate-200'}`}>
      <div className="font-medium text-sm text-slate-900">{p.name}</div>
      <div className="text-xs text-slate-500">{p.kind_label}</div>
      <div className="mt-1 text-xs text-slate-600">{followUp(p)}</div>
      {p.legal && p.stage === 'agreed' && <div className="mt-1.5"><Chip tone={p.legal.status === 'closed' ? 'green' : 'amber'}>{p.legal.ref} · {p.legal.status === 'closed' ? 'Legal done' : 'With Legal'}</Chip></div>}
      {p.stage === 'active' && <div className="mt-1.5 text-xs text-slate-600 tabular-nums">{num(p.results.clicks)} clicks · {num(p.results.signups)} sign-ups</div>}
      {p.campaign && <div className="mt-1 text-[11px] text-slate-500 truncate">Joint: {p.campaign.name}</div>}
    </button>
  );
  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Stat label="In the pipeline" value={t.in_pipeline} hint="Prospect to agreed" icon={Handshake} />
        <Stat label="Active partners" value={t.active} hint={`${num(t.signups)} sign-ups, ${num(t.verified)} verified`} iconTone="text-emerald-500" />
        <Stat label="With Legal" value={t.with_legal} hint="Agreements under review" icon={Scale} />
        <Stat label="Overdue follow-ups" value={t.overdue} hint={t.overdue ? 'Need a nudge' : 'All on track'} hintTone={t.overdue ? 'text-red-600' : 'text-slate-500'} icon={AlarmClock} />
      </div>
      {adding && (
        <section className={card}>
          <SectionHeader title="Add a partner" subtitle="New partners start as prospects." />
          <PartnerForm data={data} initial={EMPTY} onClose={() => setAdding(false)}
            onSave={async (body) => { if (await act(() => adminPost(API_PATH, body), 'Partner added.')) setAdding(false); }} />
        </section>)}
      <section className={card}>
        <SectionHeader title="Partner pipeline" subtitle="Results are counted from each partner's tracked link and sign-ups; nothing is typed in.">
          {data.can_manage && !adding && <Button size="sm" icon={Plus} onClick={() => setAdding(true)}>Add partner</Button>}
        </SectionHeader>
        {data.partners.length === 0 ? <Empty>No partners yet.</Empty> : (
          <div className="px-5 pb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
            {BOARD.map(stage => {
              const items = data.partners.filter(p => p.stage === stage);
              return (
                <div key={stage} className="rounded-xl bg-slate-50 p-2.5 space-y-2 min-w-0">
                  <div className="flex items-center justify-between px-1 text-xs font-semibold text-slate-600">
                    <span>{stageLabel[stage]}</span><span className="tabular-nums text-slate-400">{items.length}</span></div>
                  {items.length === 0 ? <p className="px-1 pb-1 text-xs text-slate-400">None</p> : items.map(cardFor)}
                </div>
              );
            })}
          </div>)}
        {ended.length > 0 && (
          <div className="px-5 pb-4">
            <button type="button" className="text-xs font-semibold text-slate-500 hover:underline" onClick={() => setShowEnded(!showEnded)}>
              {showEnded ? 'Hide' : 'Show'} ended partnerships ({ended.length})</button>
            {showEnded && <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">{ended.map(cardFor)}</div>}
          </div>)}
      </section>
      {open && <Detail key={open.id} p={open} data={data} act={act} notify={notify} onClose={() => setOpenId(null)} />}
    </div>
  );
}
