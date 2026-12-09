/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Marketing > Ambassadors (ambassadors:read). Terms, targets, the leaderboard and rewards are
// visible to readers without names. Managers (ambassadors:manage) also review applications,
// record training, set terms and reward tiers, and record rewards given. A code only counts
// sign-ups once the ambassador is active and trained; only verified, non-suspended accounts
// count toward targets. Nothing is paid by the app: rewards are records.
import { useCallback, useEffect, useState } from 'react';
import { Award, Check, Copy, GraduationCap, Plus, ShieldCheck, Trophy, UserCheck, X } from 'lucide-react';
import { adminGet, adminPatch, adminPost, message, num } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, Stat, Td, Th, card } from '../ui';

const API_PATH = '/console/ambassadors';
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const small = 'rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm text-slate-900';
const label = 'block text-xs font-semibold text-slate-600 mb-1';
const STATUS_TONE = { active: 'green', paused: 'amber', ended: 'slate' };
const STATUS_LABEL = { active: 'Active', paused: 'Paused', ended: 'Ended' };
const fmt = (s) => (s ? new Date(`${s.slice(0, 10)}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—');

function Applications({ data, act }) {
  const [open, setOpen] = useState(null);
  const [note, setNote] = useState('');
  const waiting = data.applications.filter(a => a.status === 'new');
  const reviewed = data.applications.filter(a => a.status !== 'new');
  const row = (a) => (
    <tbody key={a.id}>
      <tr className="hover:bg-slate-50 cursor-pointer" onClick={() => { setOpen(open === a.id ? null : a.id); setNote(''); }}>
        <Td><div className="font-medium text-slate-900">{a.name}</div><div className="text-xs text-slate-500">{a.email}</div></Td>
        <Td className="text-slate-600">{a.school}<div className="text-xs text-slate-500">{a.country}</div></Td>
        <Td className="whitespace-nowrap text-slate-600">{fmt(a.created_at)}</Td>
        <Td>{a.has_account ? <Chip tone="green">Verified account</Chip> : <Chip tone="amber">No verified account yet</Chip>}</Td>
        <Td>{a.status === 'new' ? <Chip tone="blue">Waiting</Chip> : a.status === 'approved' ? <Chip tone="green">Approved</Chip> : <Chip>Declined</Chip>}</Td>
      </tr>
      {open === a.id && (
        <tr><td colSpan={5} className="border-t border-slate-100 bg-slate-50/60 p-5 space-y-3">
          <p className="text-sm text-slate-700 whitespace-pre-wrap">{a.motivation}</p>
          {a.status !== 'new' && <p className="text-xs text-slate-500">Reviewed by {a.reviewed_by || 'a former staff member'}{a.review_note ? ` · ${a.review_note}` : ''}</p>}
          {a.status === 'new' && <>
            {!a.has_account && <p className="text-xs text-amber-700">Approving needs a verified Baalebos account with this email. Ask the applicant to sign up first.</p>}
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="primary" icon={Check} onClick={() => act(() => adminPost(`${API_PATH}/applications/${a.id}/approve`), 'Approved. Record their training to switch on their code.')}>Approve</Button>
              <input aria-label="Reason for declining (staff only)" className={`${small} w-64`} value={note} onChange={e => setNote(e.target.value)} placeholder="Reason (staff only, optional)" />
              <Button size="sm" icon={X} onClick={() => act(() => adminPost(`${API_PATH}/applications/${a.id}/decline`, { note: note || null }), 'Application declined.')}>Decline</Button>
            </div>
          </>}
        </td></tr>)}
    </tbody>
  );
  return (
    <section className={card}>
      <SectionHeader title="Applications" subtitle={`${waiting.length} waiting for review. Applicants are not emailed by the app; contact selected applicants yourself.`} />
      {data.applications.length === 0 ? <Empty>No applications yet.</Empty> : (
        <div className="overflow-x-auto"><table className="w-full min-w-[760px]">
          <thead><tr><Th>Applicant</Th><Th>School</Th><Th>Received</Th><Th>Account</Th><Th>Status</Th></tr></thead>
          {[...waiting, ...reviewed].map(row)}
        </table></div>)}
    </section>
  );
}

function AmbassadorRow({ a, data, act, notify }) {
  const [open, setOpen] = useState(false);
  const [day, setDay] = useState(data.today);
  const [reward, setReward] = useState({ tier_id: '', description: '', issued_on: data.today });
  const modules = data.modules.filter(m => m.active);
  const copy = async () => { try { await navigator.clipboard.writeText(a.link); notify?.('Link copied.'); } catch { notify?.(a.link); } };
  const reached = data.tiers.filter(t => a.verified >= t.min_verified);
  const giveReward = async () => {
    const body = { term_id: reward.tier_id ? data.term?.id : (data.term?.id ?? null), tier_id: reward.tier_id ? Number(reward.tier_id) : null,
      description: reward.description || null, issued_on: reward.issued_on };
    if (await act(() => adminPost(`${API_PATH}/${a.id}/rewards`, body), 'Reward recorded.')) setReward({ tier_id: '', description: '', issued_on: data.today });
  };
  return (
    <>
      <tr className="hover:bg-slate-50 cursor-pointer" onClick={() => setOpen(!open)}>
        <Td><div className="font-medium text-slate-900">{a.name}</div><div className="text-xs text-slate-500">{a.school || '—'}{a.country ? ` · ${a.country}` : ''}</div></Td>
        <Td><Chip tone={STATUS_TONE[a.status]}>{STATUS_LABEL[a.status]}</Chip></Td>
        <Td className="whitespace-nowrap text-slate-600">{a.training_done}/{a.training_required} {a.trained ? <Chip tone="green">Trained</Chip> : null}</Td>
        <Td>{a.code_works ? <Chip tone="green">Working</Chip> : <Chip tone="slate">Off</Chip>}</Td>
        <Td className="text-right tabular-nums">{num(a.signups)}</Td>
        <Td className="text-right tabular-nums">{num(a.verified)}</Td>
        <Td className="text-right tabular-nums">{a.target_pct != null ? `${a.target_pct}%` : '—'}</Td>
        <Td>{a.tier || '—'}</Td>
      </tr>
      {open && (
        <tr><td colSpan={8} className="border-t border-slate-100 bg-slate-50/60">
          <div className="p-5 grid gap-5 lg:grid-cols-3">
            <div className="space-y-2 text-sm">
              <h4 className="text-xs font-semibold text-slate-600">Ambassador</h4>
              {a.email && <p className="text-slate-700">{a.email}</p>}
              {a.code && <p className="text-xs text-slate-500">Code {a.code}</p>}
              {a.link ? (
                <div className="flex items-center gap-2 text-xs"><code className="min-w-0 flex-1 truncate text-slate-600">{a.link}</code>
                  <button type="button" onClick={copy} className="rounded-md p-1.5 text-slate-500 hover:bg-white" aria-label="Copy referral link"><Copy size={14} /></button></div>
              ) : <p className="text-xs text-slate-500">{a.status !== 'active' ? 'The code is off while the ambassador is not active.' : 'The code switches on once every required training module is recorded.'}</p>}
              {data.can_manage && a.status !== 'ended' && (
                <div className="flex flex-wrap gap-2 pt-1">
                  {a.status === 'active' ? <Button size="sm" onClick={() => act(() => adminPost(`${API_PATH}/${a.id}/status`, { status: 'paused' }), 'Paused. The code stops counting.')}>Pause</Button>
                    : <Button size="sm" onClick={() => act(() => adminPost(`${API_PATH}/${a.id}/status`, { status: 'active' }), 'Reactivated.')}>Reactivate</Button>}
                  <Button size="sm" onClick={() => act(() => adminPost(`${API_PATH}/${a.id}/status`, { status: 'ended' }), 'Ambassadorship ended.')}>End</Button>
                </div>)}
            </div>
            <div>
              <h4 className="text-xs font-semibold text-slate-600 mb-2">Training (recorded by staff)</h4>
              {modules.length === 0 ? <p className="text-xs text-slate-500">No training modules yet.</p> : (
                <ul className="space-y-1.5 text-xs">
                  {modules.map(m => (
                    <li key={m.id} className="flex items-center justify-between gap-2">
                      <span className="text-slate-700">{m.title}{m.required ? '' : ' (optional)'}</span>
                      {a.completions[m.id] ? <span className="text-emerald-700">Done {fmt(a.completions[m.id])}</span>
                        : data.can_manage && a.status !== 'ended' ? <button type="button" className="font-semibold text-emerald-700 hover:underline"
                          onClick={() => act(() => adminPost(`${API_PATH}/${a.id}/training/${m.id}`, { completed_on: day }), 'Training recorded.')}>Mark done</button>
                          : <span className="text-slate-400">Not done</span>}
                    </li>))}
                </ul>)}
              {data.can_manage && modules.length > 0 && a.status !== 'ended' && (
                <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">Date done
                  <input type="date" aria-label="Date the training was done" max={data.today} className={`${small} w-40`} value={day} onChange={e => setDay(e.target.value)} /></div>)}
            </div>
            <div>
              <h4 className="text-xs font-semibold text-slate-600 mb-2">Rewards given</h4>
              {a.rewards.length === 0 ? <p className="text-xs text-slate-500">None yet.</p> : (
                <ul className="space-y-1 text-xs text-slate-700">
                  {a.rewards.map(r => <li key={r.id}>{fmt(r.issued_on)} · {r.description}{r.tier ? ` (${r.tier}${r.term ? `, ${r.term}` : ''})` : ''}</li>)}
                </ul>)}
              {data.can_manage && (
                <div className="mt-3 space-y-2">
                  <select aria-label="Reward tier" className={`${small} w-full`} value={reward.tier_id} onChange={e => setReward({ ...reward, tier_id: e.target.value })}>
                    <option value="">Other recognition (describe it)</option>
                    {reached.map(t => <option key={t.id} value={t.id}>{t.name} — {t.reward}</option>)}
                  </select>
                  <input aria-label="What was given" className={`${small} w-full`} maxLength={300} value={reward.description}
                    onChange={e => setReward({ ...reward, description: e.target.value })} placeholder={reward.tier_id ? 'Leave empty to use the tier reward' : 'What was given'} />
                  <div className="flex items-center gap-2">
                    <input type="date" aria-label="Date given" max={data.today} className={`${small} w-40`} value={reward.issued_on} onChange={e => setReward({ ...reward, issued_on: e.target.value })} />
                    <Button size="sm" icon={Award} disabled={!reward.tier_id && !reward.description.trim()} onClick={giveReward}>Record reward</Button>
                  </div>
                  {data.tiers.length > 0 && reached.length === 0 && <p className="text-[11px] text-slate-500">No tier reached in this term yet.</p>}
                </div>)}
            </div>
          </div>
        </td></tr>)}
    </>
  );
}

function Setup({ data, act }) {
  const [module, setModule] = useState(null);
  const [term, setTerm] = useState(null);
  const [tier, setTier] = useState(null);
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <section className={card}>
        <SectionHeader title="Training modules" subtitle="Required modules must all be recorded before a code works.">
          {data.can_manage && <Button size="sm" icon={Plus} onClick={() => setModule({ title: '', url: '', description: '', required: true })}>Add</Button>}
        </SectionHeader>
        <div className="px-5 pb-5 space-y-2">
          {module && (
            <div className="space-y-2 rounded-xl ring-1 ring-slate-200 p-3">
              <input aria-label="Module title" className={field} maxLength={160} placeholder="Title" value={module.title} onChange={e => setModule({ ...module, title: e.target.value })} />
              <input aria-label="Link to the material" className={field} maxLength={500} placeholder="https:// link to the material (optional)" value={module.url} onChange={e => setModule({ ...module, url: e.target.value })} />
              <label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" checked={module.required} onChange={e => setModule({ ...module, required: e.target.checked })} />Required</label>
              <div className="flex gap-2"><Button size="sm" variant="primary" disabled={!module.title.trim()}
                onClick={async () => { if (await act(() => adminPost(`${API_PATH}/modules`, { ...module, url: module.url || null, description: module.description || null }), 'Module added.')) setModule(null); }}>Save</Button>
                <Button size="sm" onClick={() => setModule(null)}>Cancel</Button></div>
            </div>)}
          {data.modules.length === 0 ? <p className="text-sm text-slate-500">No modules yet. Codes cannot switch on until at least one required module exists and is recorded.</p> :
            data.modules.map(m => (
              <div key={m.id} className={`flex items-center justify-between gap-2 text-sm ${m.active ? '' : 'opacity-60'}`}>
                <div className="min-w-0"><div className="font-medium text-slate-800 truncate">{m.title}</div>
                  <div className="text-xs text-slate-500">{m.required ? 'Required' : 'Optional'}{m.active ? '' : ' · retired'}{m.url ? ' · ' : ''}{m.url && <a className="text-emerald-700 hover:underline" href={m.url} target="_blank" rel="noreferrer">open</a>}</div></div>
                {data.can_manage && <button type="button" className="shrink-0 text-xs text-slate-500 hover:underline"
                  onClick={() => act(() => adminPatch(`${API_PATH}/modules/${m.id}`, { active: !m.active }), m.active ? 'Module retired.' : 'Module back in use.')}>{m.active ? 'Retire' : 'Restore'}</button>}
              </div>))}
        </div>
      </section>
      <section className={card}>
        <SectionHeader title="Terms and targets" subtitle="Terms cannot overlap. Targets count verified sign-ups.">
          {data.can_manage && <Button size="sm" icon={Plus} onClick={() => setTerm({ name: '', starts_on: data.today, ends_on: '', target_verified: 25 })}>Add</Button>}
        </SectionHeader>
        <div className="px-5 pb-5 space-y-2">
          {term && (
            <div className="space-y-2 rounded-xl ring-1 ring-slate-200 p-3">
              <input aria-label="Term name" className={field} maxLength={80} placeholder="For example: Autumn semester" value={term.name} onChange={e => setTerm({ ...term, name: e.target.value })} />
              <div className="grid grid-cols-2 gap-2">
                <div><label className={label} htmlFor="t-start">Starts</label><input id="t-start" type="date" className={field} value={term.starts_on} onChange={e => setTerm({ ...term, starts_on: e.target.value })} /></div>
                <div><label className={label} htmlFor="t-end">Ends</label><input id="t-end" type="date" className={field} value={term.ends_on} onChange={e => setTerm({ ...term, ends_on: e.target.value })} /></div>
              </div>
              <div><label className={label} htmlFor="t-target">Target (verified sign-ups per ambassador)</label>
                <input id="t-target" type="number" min={1} className={field} value={term.target_verified} onChange={e => setTerm({ ...term, target_verified: e.target.value })} /></div>
              <div className="flex gap-2"><Button size="sm" variant="primary" disabled={!term.name.trim() || !term.ends_on}
                onClick={async () => { const body = { ...term, target_verified: Number(term.target_verified) };
                  if (await act(() => (term.id ? adminPatch(`${API_PATH}/terms/${term.id}`, body) : adminPost(`${API_PATH}/terms`, body)), 'Term saved.')) setTerm(null); }}>Save</Button>
                <Button size="sm" onClick={() => setTerm(null)}>Cancel</Button></div>
            </div>)}
          {data.terms.length === 0 ? <p className="text-sm text-slate-500">No terms yet.</p> : data.terms.map(t => (
            <div key={t.id} className="flex items-center justify-between gap-2 text-sm">
              <div><div className="font-medium text-slate-800">{t.name}</div><div className="text-xs text-slate-500">{fmt(t.starts_on)} – {fmt(t.ends_on)} · target {t.target_verified}</div></div>
              {data.can_manage && <button type="button" className="text-xs text-slate-500 hover:underline" onClick={() => setTerm({ ...t })}>Edit</button>}
            </div>))}
        </div>
      </section>
      <section className={card}>
        <SectionHeader title="Reward tiers and badges" subtitle="Reached from verified sign-ups in one term. Nothing is paid by the app.">
          {data.can_manage && <Button size="sm" icon={Plus} onClick={() => setTier({ name: '', min_verified: 10, reward: '' })}>Add</Button>}
        </SectionHeader>
        <div className="px-5 pb-5 space-y-2">
          {tier && (
            <div className="space-y-2 rounded-xl ring-1 ring-slate-200 p-3">
              <div className="grid grid-cols-2 gap-2">
                <input aria-label="Badge name" className={field} maxLength={60} placeholder="Badge, e.g. Bronze" value={tier.name} onChange={e => setTier({ ...tier, name: e.target.value })} />
                <input aria-label="Verified sign-ups needed" type="number" min={1} className={field} value={tier.min_verified} onChange={e => setTier({ ...tier, min_verified: e.target.value })} />
              </div>
              <input aria-label="Reward" className={field} maxLength={300} placeholder="What it earns, e.g. Certificate and a month of Pro" value={tier.reward} onChange={e => setTier({ ...tier, reward: e.target.value })} />
              <div className="flex gap-2"><Button size="sm" variant="primary" disabled={!tier.name.trim() || !tier.reward.trim()}
                onClick={async () => { const body = { ...tier, min_verified: Number(tier.min_verified) };
                  if (await act(() => (tier.id ? adminPatch(`${API_PATH}/tiers/${tier.id}`, body) : adminPost(`${API_PATH}/tiers`, body)), 'Tier saved.')) setTier(null); }}>Save</Button>
                <Button size="sm" onClick={() => setTier(null)}>Cancel</Button></div>
            </div>)}
          {data.tiers.length === 0 ? <p className="text-sm text-slate-500">No tiers yet.</p> : data.tiers.map(t => (
            <div key={t.id} className="flex items-center justify-between gap-2 text-sm">
              <div><div className="font-medium text-slate-800">{t.name} · {t.min_verified}+ verified</div><div className="text-xs text-slate-500">{t.reward}</div></div>
              {data.can_manage && <button type="button" className="text-xs text-slate-500 hover:underline" onClick={() => setTier({ ...t })}>Edit</button>}
            </div>))}
        </div>
      </section>
    </div>
  );
}

export default function AmbassadorsTab({ notify }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [termId, setTermId] = useState(null);
  const load = useCallback(async (id) => {
    try { setData(await adminGet(API_PATH, id ? { term_id: id } : undefined)); setError(''); } catch (err) { setError(message(err, 'Ambassadors could not be loaded.')); }
  }, []);
  useEffect(() => { load(termId); }, [termId, load]);
  const act = async (fn, done) => {
    try { await fn(); notify?.(done); await load(termId); return true; } catch (err) { setError(message(err, 'That did not work.')); return false; }
  };
  if (!data) return error ? <Banner>{error}</Banner> : <Spinner />;
  const t = data.totals;
  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <div className={`${card} px-5 py-3 flex flex-wrap items-center gap-2 text-sm`}>
        <ShieldCheck size={16} className={data.applications_open ? 'text-emerald-600' : 'text-amber-600'} />
        {data.applications_open
          ? <span className="text-slate-700">The public application page (/ambassadors) is <strong>open</strong>. Legal signed it off.</span>
          : <span className="text-slate-700">The public application page (/ambassadors) is <strong>closed</strong> until Legal signs it off in Legal → Sign-offs (status: {data.signoff_status}).</span>}
      </div>
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Stat label="Active ambassadors" value={t.active} hint={`${t.working_codes} with a working code`} icon={UserCheck} iconTone="text-emerald-500" />
        <Stat label="Verified sign-ups" value={num(t.verified)} hint={data.term ? `${num(t.signups)} sign-ups in ${data.term.name}` : 'No term set yet'} icon={GraduationCap} />
        <Stat label="Applications waiting" value={t.waiting} hint="Need review" />
        <Stat label="Rewards recorded" value={t.rewards_in_term} hint={data.term ? `In ${data.term.name}` : 'No term set yet'} icon={Award} />
      </div>
      <section className={card}>
        <SectionHeader title="Leaderboard" subtitle={data.term ? `${data.term.name}: ${fmt(data.term.starts_on)} – ${fmt(data.term.ends_on)} · target ${data.term.target_verified} verified sign-ups each` : 'Add a term to start counting progress.'}>
          {data.terms.length > 0 && (
            <select aria-label="Term" className={small} value={data.term?.id || ''} onChange={e => setTermId(Number(e.target.value))}>
              {data.terms.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</select>)}
        </SectionHeader>
        {data.leaderboard.length === 0 ? <Empty>No sign-ups from ambassador codes in this term yet.</Empty> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[640px]">
            <thead><tr><Th>#</Th><Th>Ambassador</Th><Th right>Verified</Th><Th right>Sign-ups</Th><Th right>Of target</Th><Th>Badge</Th></tr></thead>
            <tbody>{data.leaderboard.map(r => (
              <tr key={r.id}>
                <Td className="tabular-nums">{r.rank === 1 ? <Trophy size={16} className="text-amber-500" /> : r.rank}</Td>
                <Td><div className="font-medium text-slate-900">{r.name}</div><div className="text-xs text-slate-500">{r.school || ''}</div></Td>
                <Td className="text-right tabular-nums font-semibold">{num(r.verified)}</Td>
                <Td className="text-right tabular-nums">{num(r.signups)}</Td>
                <Td className="text-right tabular-nums">{r.target_pct != null ? `${r.target_pct}%` : '—'}</Td>
                <Td>{r.tier ? <Chip tone="amber">{r.tier}</Chip> : '—'}</Td>
              </tr>))}</tbody>
          </table></div>)}
      </section>
      {data.can_manage && <Applications data={data} act={act} />}
      <section className={card}>
        <SectionHeader title="Ambassadors" subtitle="Counts are for the selected term. Only verified, non-suspended accounts count toward targets." />
        {data.ambassadors.length === 0 ? <Empty>No ambassadors yet.</Empty> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[860px]">
            <thead><tr><Th>Ambassador</Th><Th>Status</Th><Th>Training</Th><Th>Code</Th><Th right>Sign-ups</Th><Th right>Verified</Th><Th right>Of target</Th><Th>Badge</Th></tr></thead>
            <tbody>{data.ambassadors.map(a => <AmbassadorRow key={a.id} a={a} data={data} act={act} notify={notify} />)}</tbody>
          </table></div>)}
      </section>
      <Setup data={data} act={act} />
    </div>
  );
}
