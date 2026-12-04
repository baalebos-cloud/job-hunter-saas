/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Side panel for investigating one IP address: history, accounts tried, block and automatic lockout.
import { useCallback, useEffect, useState } from 'react';
import { Ban, LockOpen, ShieldCheck, X } from 'lucide-react';
import { adminDelete, adminGet, adminPost, ago, device, eventTone, message, num, when } from './adminApi';
import { Banner, Button, Chip, Empty, Spinner } from './ui';
import { NetworkChip, TimezoneChip, isVpn, networkTitle } from './NetworkInfo';

const minutes = (s) => (s >= 60 ? `${Math.ceil(s / 60)} min` : `${s} s`);

function Fact({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 px-3 py-2.5">
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{label}</div>
      <div className="mt-0.5 font-semibold text-slate-900">{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export default function IpReview({ ip, onClose, onChanged, onShowInLog, notify, confirm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    setError('');
    return adminGet(`/admin/security/ips/${encodeURIComponent(ip)}`)
      .then(setData).catch(err => setError(message(err, 'Could not load this IP address.')));
  }, [ip]);
  useEffect(() => { setData(null); load(); }, [load]);
  useEffect(() => {
    const close = e => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [onClose]);

  const after = async (text) => { notify(text); onChanged(); await load(); };
  const block = () => confirm({
    title: `Block ${ip}?`, tone: 'red', confirmLabel: 'Block IP',
    body: 'Sign-ins and sign-ups from this address will be refused until you unblock it. On mobile data one address can be shared by many people, so block only clear abuse.',
    reasonLabel: 'Reason (kept in the audit log)', reasonPlaceholder: 'e.g. password spraying against several accounts',
    onConfirm: async (reason) => { await adminPost('/admin/security/blocked-ips', { ip, reason }); await after(`${ip} blocked`); },
    errorText: (err) => message(err, 'Could not block this IP.'),
  });
  const unblock = () => confirm({
    title: `Unblock ${ip}?`, confirmLabel: 'Unblock',
    body: 'Sign-ins and sign-ups from this address will be allowed again.',
    onConfirm: async () => { await adminDelete(`/admin/security/blocked-ips/${encodeURIComponent(ip)}`); await after(`${ip} unblocked`); },
    errorText: (err) => message(err, 'Could not unblock this IP.'),
  });
  const lift = () => confirm({
    title: `Lift the automatic lockout of ${ip}?`, confirmLabel: 'Lift lockout',
    body: 'Sign-ins from this address, and from the accounts it was locked out of, are allowed again straight away. If the failures continue, the system locks it again.',
    onConfirm: async () => {
      const r = await adminDelete(`/admin/security/ips/${encodeURIComponent(ip)}/lockout`);
      await after(`Lockout lifted for ${ip}${r.accounts_unlocked ? ` and ${r.accounts_unlocked} account(s)` : ''}`);
    },
    errorText: (err) => message(err, 'Could not lift the lockout.'),
  });

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30" role="dialog" aria-modal="true" aria-label={`Review ${ip}`} onClick={onClose}>
      <aside className="w-full max-w-2xl h-full bg-white shadow-xl overflow-y-auto" onClick={e => e.stopPropagation()}>
        <div className="sticky top-0 z-10 bg-white border-b border-slate-200 px-5 py-4 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="font-semibold text-slate-900 font-mono break-all">{ip}</h2>
            <p className="text-xs text-slate-500">{data?.location ? `${isVpn(data.network) ? 'VPN exit · ' : ''}${data.location}` : 'Location unknown'} · IP review</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1 rounded-lg hover:bg-slate-100"><X size={18} /></button>
        </div>
        {error && <div className="p-5"><Banner>{error}</Banner></div>}
        {!data && !error && <Spinner />}
        {data && (
          <div className="p-5 space-y-5">
            <section aria-label="Access status" className="grid sm:grid-cols-2 gap-3">
              <div className={`rounded-xl border p-4 ${data.block ? 'border-rose-200 bg-rose-50' : 'border-slate-200'}`}>
                <div className="flex items-center gap-2 font-medium text-slate-900">
                  {data.block ? <Ban size={16} className="text-rose-600" /> : <ShieldCheck size={16} className="text-emerald-600" />}
                  {data.block ? 'Blocked by an admin' : 'Not blocked'}
                </div>
                <p className="mt-1 text-xs text-slate-600">{data.block
                  ? `${data.block.reason || 'No reason given'} · by ${data.block.created_by} · ${data.block.expires_at ? `until ${when(data.block.expires_at)}` : 'until removed'}`
                  : 'Sign-ins and sign-ups from this address are allowed.'}</p>
                <div className="mt-3">
                  {data.block ? <Button size="sm" onClick={unblock}>Unblock</Button>
                    : <Button size="sm" variant="danger" icon={Ban} disabled={data.is_you} onClick={block}
                      title={data.is_you ? 'This is the address you are using now' : undefined}>Block IP</Button>}
                </div>
              </div>
              <div className={`rounded-xl border p-4 ${data.locked_seconds ? 'border-amber-200 bg-amber-50' : 'border-slate-200'}`}>
                <div className="flex items-center gap-2 font-medium text-slate-900">
                  <LockOpen size={16} className={data.locked_seconds ? 'text-amber-600' : 'text-slate-400'} />
                  {data.locked_seconds ? `Automatically locked · ${minutes(data.locked_seconds)} left` : 'No automatic lockout'}
                </div>
                <p className="mt-1 text-xs text-slate-600">The system pauses sign-ins for 5 minutes after 10 failed attempts from one address, or 5 on one account.</p>
                {(data.locked_seconds > 0 || data.accounts.some(a => a.locked_seconds)) && (
                  <div className="mt-3"><Button size="sm" icon={LockOpen} onClick={lift}>Lift lockout</Button></div>
                )}
              </div>
            </section>

            <section aria-label="Network" className={`rounded-xl border p-4 text-sm ${isVpn(data.network) ? 'border-amber-200 bg-amber-50' : 'border-slate-200'}`}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-slate-900">Network</span>
                <span className="text-slate-700">{data.network ? networkTitle(data.network).split('. ')[0] : 'Unknown (network lookup not available)'}</span>
                <NetworkChip network={data.network} />
              </div>
              <p className="mt-1 text-xs text-slate-600">{isVpn(data.network)
                ? 'This address belongs to a VPN, cloud or hosting provider. The city above is where the server is, not the person; many people can share it. Use the accounts and time zones below to judge it.'
                : 'Location from an IP address is approximate: the city at best, never a street address.'}</p>
              {data.timezones?.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-600">
                  Browser time zones seen:
                  {data.timezones.map(t => t.mismatch
                    ? <TimezoneChip key={t.timezone} timezone={t.timezone} mismatch />
                    : <Chip key={t.timezone} tone="slate">{t.timezone.replace(/_/g, ' ')}</Chip>)}
                </div>
              )}
            </section>

            <section aria-label="Summary" className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <Fact label="First seen" value={ago(data.first_seen)} hint={when(data.first_seen)} />
              <Fact label="Sign-ins" value={num(data.sign_ins)} />
              <Fact label="Failed" value={num(data.failures)} hint={`${num(data.failures_24h)} in 24 h`} />
              <Fact label="Sign-ups" value={num(data.sign_ups)} hint={data.rejected_sign_ups ? `${num(data.rejected_sign_ups)} rejected` : undefined} />
            </section>

            <section aria-labelledby="ip-accounts">
              <h3 id="ip-accounts" className="text-sm font-semibold text-slate-900 mb-2">Accounts used from this address</h3>
              {data.accounts.length === 0 ? <p className="text-sm text-slate-500">None.</p> : (
                <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
                  {data.accounts.map(a => (
                    <li key={a.email} className="px-3 py-2.5 text-sm flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="font-medium text-slate-800 break-all">{a.email}</span>
                      {!a.known && <Chip tone="slate" title="No account with this email existed when it was tried">No such account</Chip>}
                      {a.locked_seconds > 0 && <Chip tone="amber">Locked · {minutes(a.locked_seconds)}</Chip>}
                      <span className="ml-auto text-xs text-slate-500 whitespace-nowrap">
                        {a.failed ? `${a.failed} failed` : ''}{a.failed && a.signed_in ? ' · ' : ''}{a.signed_in ? `${a.signed_in} signed in` : ''} · {ago(a.last_seen)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-labelledby="ip-events">
              <div className="flex items-center justify-between mb-2">
                <h3 id="ip-events" className="text-sm font-semibold text-slate-900">Latest activity</h3>
                <button type="button" onClick={onShowInLog} className="text-xs font-semibold text-emerald-700 hover:underline">Open in event log</button>
              </div>
              {data.events.length === 0 ? <Empty>No events from this address in the last {data.retention_days} days.</Empty> : (
                <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
                  {data.events.map(e => (
                    <li key={e.id} className="px-3 py-2.5 text-sm">
                      <div className="flex items-center gap-2">
                        <Chip tone={eventTone(e.event)}>{e.label}</Chip>
                        <TimezoneChip timezone={e.timezone} mismatch={e.timezone_mismatch} />
                        <span className="text-xs text-slate-400 ml-auto" title={when(e.ts)}>{ago(e.ts)}</span>
                      </div>
                      <div className="mt-1 text-xs text-slate-500 break-all">{[e.email, e.portal, device(e.user_agent)].filter(Boolean).join(' · ')}</div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </aside>
    </div>
  );
}
