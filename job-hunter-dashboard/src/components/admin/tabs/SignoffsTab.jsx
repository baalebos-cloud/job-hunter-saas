/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Feature sign-offs (compliance:read; deciding needs features:signoff). A gated feature stays
// off for every company until General Counsel or the Compliance Officer approves it. If the
// approval is withdrawn, nothing new can start, work under way can finish, and the Admins of
// companies that had it on are emailed.
import { useCallback, useEffect, useState } from 'react';
import { BadgeCheck, Ban, History, ShieldQuestion, Undo2 } from 'lucide-react';
import { adminGet, adminPost, message } from '../adminApi';
import { Banner, Button, Chip, SectionHeader, Spinner, card } from '../ui';

const STATUS = {
  pending: ['amber', 'Waiting for legal review'], approved: ['green', 'Approved'],
  rejected: ['red', 'Rejected'], withdrawn: ['red', 'Approval withdrawn'],
};
const DECISION = { approved: 'Approved', rejected: 'Rejected', withdrawn: 'Withdrew approval' };

function Feature({ feature, items, canDecide, onDone, confirm }) {
  const [note, setNote] = useState('');
  const [linked, setLinked] = useState([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [tone, label] = STATUS[feature.status];
  const approved = feature.status === 'approved';

  const act = async (action) => {
    setBusy(action); setError('');
    try {
      const res = await adminPost(`/console/compliance/signoffs/${feature.feature}/${action}`,
        { note: note.trim() || null, item_ids: action === 'withdraw' ? [] : linked });
      setNote(''); setLinked([]);
      onDone(res, { approve: 'Feature approved. Companies can now turn it on.', reject: 'Feature rejected. It stays off.',
        withdraw: 'Approval withdrawn. Nothing new can be sent; the Admins of companies using it were emailed.' }[action]);
    } catch (err) { setError(message(err, 'The decision could not be saved.')); }
    finally { setBusy(''); }
  };
  const withdraw = () => confirm({
    title: `Withdraw approval for ${feature.label}?`,
    body: `No company can send new interviews after this. Interviews already sent can still be finished. ${feature.companies_turned_on} compan${feature.companies_turned_on === 1 ? 'y has' : 'ies have'} it turned on; their Admins will be emailed.`,
    confirmLabel: 'Withdraw approval', tone: 'red', onConfirm: () => act('withdraw'),
  });

  return (
    <section className={card} aria-label={feature.label}>
      <SectionHeader title={feature.label}
        subtitle={`${feature.companies_turned_on} compan${feature.companies_turned_on === 1 ? 'y has' : 'ies have'} turned it on.`}>
        <Chip tone={tone}>{label}</Chip>
      </SectionHeader>
      <div className="px-5 pb-5 space-y-4">
        {!approved && <p className="text-sm text-slate-600">Until it is approved, company Admins see the switch greyed out with “Waiting for Baalebos legal review”, and the server refuses it.</p>}
        {canDecide ? (
          <div className="rounded-xl border border-slate-200 p-4 space-y-3">
            <div>
              <label htmlFor={`note-${feature.feature}`} className="block text-xs font-semibold text-slate-600 mb-1">
                Notes {approved ? '(required to withdraw)' : '(required to reject)'}</label>
              <textarea id={`note-${feature.feature}`} rows={3} value={note} onChange={e => setNote(e.target.value)} maxLength={1000}
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500/40"
                placeholder="What was checked and why you decided this. Kept in the history; not shown to companies." />
            </div>
            {!approved && (
              <div>
                <span className="block text-xs font-semibold text-slate-600 mb-1">Register entries checked</span>
                {items.length === 0 ? <p className="text-xs text-slate-500">The compliance register is empty. Add entries there to link them.</p> : (
                  <div className="flex flex-wrap gap-1.5">
                    {items.map(i => {
                      const on = linked.includes(i.id);
                      return (
                        <button key={i.id} type="button" aria-pressed={on} onClick={() => setLinked(on ? linked.filter(x => x !== i.id) : [...linked, i.id])}
                          className={`rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${on ? 'bg-emerald-50 text-emerald-800 ring-emerald-200' : 'bg-white text-slate-600 ring-slate-200 hover:bg-slate-50'}`}>
                          {i.title} · {i.status_label}</button>);
                    })}
                  </div>)}
              </div>)}
            {error && <Banner>{error}</Banner>}
            <div className="flex flex-wrap justify-end gap-2">
              {approved ? <Button variant="danger" icon={Undo2} busy={busy === 'withdraw'} onClick={withdraw}>Withdraw approval</Button> : <>
                <Button icon={Ban} busy={busy === 'reject'} onClick={() => act('reject')}>Reject</Button>
                <Button variant="primary" icon={BadgeCheck} busy={busy === 'approve'} onClick={() => act('approve')}>Approve</Button>
              </>}
            </div>
          </div>
        ) : <p className="text-xs text-slate-500 flex items-center gap-1.5"><ShieldQuestion size={14} />General Counsel or the Compliance Officer decides.</p>}
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5"><History size={14} />Decisions</h4>
          {feature.history.length === 0 ? <p className="mt-2 text-sm text-slate-500">No decision yet.</p> : (
            <ol className="mt-2 space-y-3">
              {feature.history.map(h => (
                <li key={h.id} className="text-[13px] text-slate-700">
                  <div><span className="font-semibold">{DECISION[h.decision]}</span> <span className="text-slate-500">· {h.by || 'Former member'} · {new Date(h.at).toLocaleString()}</span></div>
                  {h.note && <p className="mt-0.5 text-slate-600 whitespace-pre-line">{h.note}</p>}
                  {h.items.length > 0 && <p className="mt-0.5 text-xs text-slate-500">Checked: {h.items.map(i => i.title).join(', ')}</p>}
                </li>))}
            </ol>)}
        </div>
      </div>
    </section>
  );
}

export default function SignoffsTab({ notify, confirm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const load = useCallback(() => adminGet('/console/compliance/signoffs').then(setData)
    .catch(err => setError(message(err, 'Sign-offs could not be loaded.'))), []);
  useEffect(() => { load(); }, [load]);

  if (error && !data) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">Features listed here need a Baalebos legal sign-off before any company can turn them on.</p>
      {data.features.map(f => (
        <Feature key={f.feature} feature={f} items={data.items} canDecide={data.can_decide} confirm={confirm}
          onDone={(res, text) => { setData(res); notify?.(text); }} />))}
    </div>
  );
}
