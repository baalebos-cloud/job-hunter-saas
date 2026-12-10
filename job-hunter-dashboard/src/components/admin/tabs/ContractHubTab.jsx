/* eslint-disable react/prop-types -- the project does not use the prop-types package */
import { useCallback, useEffect, useState } from 'react';
import { ArrowUpRight, BadgeCheck, Eye, EyeOff, Pencil, Plus, ShieldAlert, Trash2 } from 'lucide-react';
import { adminDelete, adminGet, adminPatch, adminPost, adminPut, message, num, when } from '../adminApi';
import { Banner, Button, Chip, Empty, SectionHeader, Spinner, card } from '../ui';

// Contract & hourly work hub (admins only). Members see a platform only when it is
// verified AND live, and only while the hub is switched on. Drafts and unverified
// entries never leave this screen.
const PAY = { hourly: 'Paid hourly', per_project: 'Paid per project', contract: 'Fixed-term contract', varies: 'Pay varies' };
const EMPTY = { slug: '', name: '', label: '', headline: '', description: '', facts: '', pay_type: 'hourly', url: '',
  is_referral: false, disclaimer: '', sort_order: 100 };
const input = 'mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500/40';

function PlatformForm({ initial, creating, onSave, onCancel }) {
  const [form, setForm] = useState(() => ({ ...EMPTY, ...initial, facts: (initial?.facts || []).join('\n'),
    disclaimer: initial?.disclaimer || '' }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    const body = { ...form, facts: form.facts.split('\n').map(s => s.trim()).filter(Boolean), sort_order: Number(form.sort_order) || 0 };
    if (!creating) delete body.slug;
    try { await onSave(body); } catch (err) { setError(message(err, 'Could not save the platform.')); setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="px-5 pb-5 grid gap-3 sm:grid-cols-2">
      {!creating && initial?.verified && (
        <div className="sm:col-span-2"><Banner tone="amber">Changing what members read sends this platform back to <b>draft</b> and
          removes its verification, so the new wording is checked before members see it.</Banner></div>)}
      {creating && <label className="text-sm font-medium text-slate-700">Short name (fixed)
        <input required value={form.slug} onChange={set('slug')} placeholder="e.g. platform-name" className={input} /></label>}
      <label className="text-sm font-medium text-slate-700">Platform name
        <input required maxLength={80} value={form.name} onChange={set('name')} className={input} /></label>
      <label className="text-sm font-medium text-slate-700 sm:col-span-2">Headline
        <input required maxLength={160} value={form.headline} onChange={set('headline')} className={input} /></label>
      <label className="text-sm font-medium text-slate-700 sm:col-span-2">Description (from the platform&apos;s own pages)
        <textarea required maxLength={1000} rows={3} value={form.description} onChange={set('description')} className={input} /></label>
      <label className="text-sm font-medium text-slate-700">Short facts, one per line (up to 4)
        <textarea rows={3} value={form.facts} onChange={set('facts')} placeholder={'Remote\nPaid hourly'} className={input} /></label>
      <div className="grid gap-3">
        <label className="text-sm font-medium text-slate-700">Pay
          <select value={form.pay_type} onChange={set('pay_type')} className={input}>
            {Object.entries(PAY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="text-sm font-medium text-slate-700">Order on the page
          <input type="number" min={0} value={form.sort_order} onChange={set('sort_order')} className={input} /></label>
      </div>
      <label className="text-sm font-medium text-slate-700 sm:col-span-2">Link (https://)
        <input required type="url" value={form.url} onChange={set('url')} className={input} /></label>
      <label className="text-sm font-medium text-slate-700">Badge
        <input maxLength={40} value={form.label} onChange={set('label')} placeholder="Partner opportunity" className={input} /></label>
      <label className="text-sm font-medium text-slate-700">Disclaimer (optional)
        <input maxLength={300} value={form.disclaimer} onChange={set('disclaimer')} placeholder="e.g. Not affiliated with …" className={input} /></label>
      <label className="sm:col-span-2 inline-flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" checked={form.is_referral} onChange={set('is_referral')} /> This is a referral link (Baalebos may earn a reward)</label>
      {error && <p className="sm:col-span-2 text-sm text-rose-700">{error}</p>}
      <div className="sm:col-span-2 flex justify-end gap-2">
        <Button onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button type="submit" variant="primary" busy={busy}>{creating ? 'Save as draft' : 'Save changes'}</Button>
      </div>
    </form>
  );
}

function PlatformRow({ p, editing, onEdit, onAction }) {
  return (
    <div className="px-5 py-4 border-t border-slate-100">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-900">{p.name}</span>
            {p.status === 'live' ? <Chip tone="green">Live</Chip> : <Chip>Draft</Chip>}
            {p.verified ? <Chip tone="blue"><BadgeCheck size={11} />Verified</Chip>
              : <Chip tone="amber" title="Admins only. Members never see unverified platforms."><ShieldAlert size={11} />Unverified · admins only</Chip>}
            {p.shown_to_members && <Chip tone="violet">Shown to members when the hub is on</Chip>}
          </div>
          <p className="mt-1 text-sm text-slate-700">{p.headline}</p>
          <p className="mt-0.5 text-xs text-slate-500">{[...new Set([...(p.facts || []), PAY[p.pay_type]])].filter(Boolean).join(' · ')}
            {p.is_referral ? ' · Referral link' : ''}{p.disclaimer ? ` · ${p.disclaimer}` : ''}</p>
          {p.verified && p.verification_note && (
            <p className="mt-1 text-xs text-slate-500">Checked: {p.verification_note}{p.verified_at ? ` (${when(p.verified_at)})` : ''}</p>)}
        </div>
        <div className="text-right text-xs text-slate-500 shrink-0">
          <div className="text-lg font-semibold text-slate-900">{num(p.clicks_30d)}</div>clicks, last 30 days
        </div>
      </div>
      {!editing && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" icon={Pencil} onClick={onEdit}>Edit</Button>
          {p.verified ? <Button size="sm" onClick={() => onAction('unverify', p)}>Remove verification</Button>
            : <Button size="sm" variant="dark" icon={BadgeCheck} onClick={() => onAction('verify', p)}>Mark verified</Button>}
          {p.status === 'live' ? <Button size="sm" onClick={() => onAction('draft', p)}>Move to draft</Button>
            : <Button size="sm" variant="primary" disabled={!p.verified} title={p.verified ? '' : 'Verify the facts first'}
              onClick={() => onAction('live', p)}>Make live</Button>}
          {p.status === 'draft' && <Button size="sm" variant="ghost" icon={Trash2} onClick={() => onAction('delete', p)}>Delete</Button>}
          <a href={p.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-xs font-semibold text-slate-600 px-2.5 py-1.5 hover:underline">
            Open link<ArrowUpRight size={13} /></a>
        </div>)}
    </div>
  );
}

export default function ContractHubTab({ notify, confirm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState(null);         // platform id, or 'new'
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => adminGet('/console/contract-hub').then(setData)
    .catch(err => setError(message(err, 'Could not load the contract work hub.'))), []);
  useEffect(() => { load(); }, [load]);

  const replace = (p) => setData(d => ({ ...d, platforms: d.platforms.map(x => (x.id === p.id ? p : x)) }));
  const toggleHub = async () => {
    setBusy(true); setError('');
    try {
      const next = await adminPut('/console/contract-hub/visibility', { enabled: !data.enabled });
      setData(next);
      notify?.(next.enabled ? 'The hub is now shown to members.' : 'The hub is hidden from members again.');
    } catch (err) { setError(message(err, 'Could not change the hub.')); }
    setBusy(false);
  };
  const action = async (kind, p) => {
    const base = `/console/contract-hub/platforms/${p.id}`;
    if (kind === 'verify') {
      confirm({ title: `Mark ${p.name} as verified`, confirmLabel: 'Mark verified',
        body: 'Only verify after checking every fact and the link against the platform\'s own pages.',
        reasonLabel: 'Where did you check the facts?', reasonPlaceholder: 'e.g. Platform careers page and referral terms, 10 Dec',
        errorText: (err) => message(err, 'Could not verify.'),
        onConfirm: async (note) => { replace(await adminPut(`${base}/verification`, { verified: true, note })); } });
      return;
    }
    if (kind === 'delete') {
      confirm({ title: `Delete ${p.name}?`, body: 'This removes the draft. Click counts already recorded stay in the totals.',
        confirmLabel: 'Delete', tone: 'red', errorText: (err) => message(err, 'Could not delete.'),
        onConfirm: async () => { await adminDelete(base); await load(); } });
      return;
    }
    try {
      if (kind === 'unverify') replace(await adminPut(`${base}/verification`, { verified: false }));
      else replace(await adminPut(`${base}/status`, { status: kind }));
      load();
    } catch (err) { setError(message(err, 'Could not update the platform.')); }
  };

  if (!data && !error) return <Spinner />;
  if (!data) return <Banner>{error}</Banner>;
  const shown = data.platforms.filter(p => p.shown_to_members).length;
  return (
    <div className="space-y-4">
      {error && <Banner onClose={() => setError('')}>{error}</Banner>}
      <section className={`${card} p-5 flex flex-wrap items-center gap-4`}>
        <div className="flex-1 min-w-[240px]">
          <h2 className="font-semibold text-slate-900">Contract &amp; hourly work hub</h2>
          <p className="mt-1 text-sm text-slate-600">
            {data.enabled
              ? <>Members can open the hub from the Jobs page. They see the <b>{shown}</b> verified, live platform{shown === 1 ? '' : 's'}.</>
              : <>Hidden from members. Only admins can open it, with a &ldquo;Hidden from members&rdquo; banner.</>}
          </p>
        </div>
        <a href="/contract-work" className="text-sm font-semibold text-slate-700 hover:underline">Preview the member page</a>
        <Button variant={data.enabled ? 'secondary' : 'dark'} icon={data.enabled ? EyeOff : Eye} busy={busy} onClick={toggleHub}
          disabled={!data.enabled && !shown} title={!data.enabled && !shown ? 'Make at least one verified platform live first' : ''}>
          {data.enabled ? 'Hide the hub from members' : 'Show the hub to members'}</Button>
      </section>

      <section className={`${card} overflow-hidden`}>
        <SectionHeader title="Platforms" subtitle="We link out to each platform. Unverified drafts are visible to admins only.">
          {editing !== 'new' && <Button size="sm" icon={Plus} onClick={() => setEditing('new')}>Add platform</Button>}
        </SectionHeader>
        {editing === 'new' && (
          <div className="border-t border-slate-100 pt-4">
            <p className="px-5 pb-3 text-xs text-slate-500">New platforms start as unverified drafts. Copy wording only from the
              platform&apos;s own pages; members won&apos;t see it until you verify it and make it live.</p>
            <PlatformForm creating onCancel={() => setEditing(null)}
              onSave={async (body) => { await adminPost('/console/contract-hub/platforms', body); setEditing(null); await load(); }} />
          </div>)}
        {data.platforms.length ? (
          <ul>
            {data.platforms.map(p => (
              <li key={p.id}>
                <PlatformRow p={p} editing={editing === p.id} onEdit={() => setEditing(p.id)} onAction={action} />
                {editing === p.id && <PlatformForm initial={p} onCancel={() => setEditing(null)}
                  onSave={async (body) => { replace(await adminPatch(`/console/contract-hub/platforms/${p.id}`, body)); setEditing(null); load(); }} />}
              </li>))}
          </ul>
        ) : <Empty>No platforms yet.</Empty>}
      </section>
    </div>
  );
}
