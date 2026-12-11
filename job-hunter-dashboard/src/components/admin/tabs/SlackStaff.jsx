/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// Owner console -> Access control -> Slack for staff. Staff invitation emails carry the
// workspace invite link; once someone accepts (or joins Slack later) the bot adds them to
// their department's channel, moves them if their department changes and removes them with
// their role. Slack only allows email invites from Enterprise Grid apps, hence the link.
import { useCallback, useEffect, useState } from 'react';
import { Hash, Link2, RotateCw, Slack, UserCheck } from 'lucide-react';
import { adminGet, adminPost, adminPut, message } from '../adminApi';
import { Banner, Button, Chip, SectionHeader, Spinner, card } from '../ui';

const TONE = { unchecked: 'slate', waiting: 'amber', added: 'green', removed: 'slate', no_channel: 'slate', error: 'red' };
const field = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/40';
const EVENTS_URL = 'https://api.baalebo.xyz/api/v1/integrations/slack/events';

function Setup({ data }) {
  const steps = [
    ['Create the Slack app', 'At api.slack.com/apps: Create New App → From a manifest → the baaleebos workspace, using the manifest Claude gave you.'],
    ['Add the two keys on Railway', 'SLACK_BOT_TOKEN (OAuth & Permissions → Bot User OAuth Token, starts with xoxb-) and SLACK_SIGNING_SECRET (Basic Information → Signing Secret).'],
    ['Turn on join events', `In the app: Event Subscriptions → On → Request URL ${EVENTS_URL} → Subscribe to bot events → team_join → Save.`],
    ['Paste the invite link below', 'In Slack: Invite people to Baalebos → Copy invite link. On Pro you can make it never expire.'],
  ];
  const done = [data.configured, data.configured && data.events_ready, data.events_ready, !!data.invite_link];
  return (
    <ol className="px-5 pb-4 grid gap-2 sm:grid-cols-2">
      {steps.map(([t, x], i) => (
        <li key={t} className="rounded-xl bg-slate-50 ring-1 ring-slate-100 p-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">{i + 1}. {t}
            {i < 2 || i === 3 ? <Chip tone={done[i] ? 'green' : 'amber'}>{done[i] ? 'Done' : 'To do'}</Chip> : null}</div>
          <p className="text-xs text-slate-600 mt-0.5 break-words">{x}</p>
        </li>
      ))}
    </ol>
  );
}

export default function SlackStaff({ notify }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [link, setLink] = useState('');
  const [busy, setBusy] = useState('');
  const load = useCallback(() => adminGet('/rbac/slack').then(d => { setData(d); setLink(d.invite_link || ''); })
    .catch(e => setError(message(e, 'Slack settings could not be loaded.'))), []);
  useEffect(() => { load(); }, [load]);
  if (error) return <Banner>{error}</Banner>;
  if (!data) return <div className={card}><Spinner /></div>;
  const run = async (key, fn, done) => {
    setBusy(key);
    try { const d = await fn(); setData(d); setLink(d.invite_link || ''); if (done) notify(done); }
    catch (e) { notify(message(e, 'That did not work.')); } finally { setBusy(''); }
  };
  const saveLink = () => run('link', () => adminPut('/rbac/slack/invite-link', { invite_link: link.trim() || null }),
    link.trim() ? 'Invite link saved. New staff invitations will include it.' : 'Invite link removed.');
  const setChannel = (dept, id) => run(dept.key, () => adminPut(`/rbac/slack/channels/${dept.key}`, { channel_id: id || null }),
    id ? `${dept.label} now uses #${data.channels.find(c => c.id === id)?.name}.` : `${dept.label} has no channel now.`);
  const checkAll = () => run('all', () => adminPost('/rbac/slack/check-all'), 'Checked everyone in Slack.');
  const retry = (m) => run(`m${m.user_id}`, () => adminPost(`/rbac/slack/members/${m.user_id}/sync`), `Tried again for ${m.name}.`);
  return (
    <section className={card}>
      <SectionHeader title="Slack for staff" subtitle="New staff get the Slack invite link with their invitation, then the Baalebos bot adds them to their department's channel.">
        <Chip tone={data.configured ? 'green' : 'amber'}><Slack size={11} />{data.configured ? 'Connected' : 'Not connected'}</Chip>
        <Button size="sm" variant="ghost" icon={RotateCw} onClick={load}>Refresh</Button>
      </SectionHeader>
      {data.problem && <div className="px-5 pb-3"><Banner>{data.problem}</Banner></div>}
      {(!data.configured || !data.events_ready || !data.invite_link) && <Setup data={data} />}
      <div className="px-5 pb-4 grid gap-2">
        <label className="block text-xs font-semibold text-slate-600" htmlFor="slack-link">Workspace invite link</label>
        <div className="flex flex-col sm:flex-row gap-2">
          <input id="slack-link" className={field} value={link} maxLength={300} onChange={e => setLink(e.target.value)} placeholder="https://join.slack.com/t/baaleebos/shared_invite/…" />
          <Button size="sm" variant="primary" icon={Link2} busy={busy === 'link'} disabled={link.trim() === (data.invite_link || '')} onClick={saveLink}>Save link</Button>
        </div>
        <p className="text-[11px] text-slate-500">Slack only lets Enterprise Grid apps invite people by email, so new staff join with this link. Links on the Free plan expire after 30 days.</p>
      </div>
      <div className="grid gap-5 lg:grid-cols-2 px-5 pb-5">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">Channel for each department</h3>
          {!data.configured ? <p className="text-sm text-slate-500">Connect the Slack app to choose channels.</p> : (
            <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-100">
              {data.departments.map(d => (
                <li key={d.key} className="px-3 py-2 flex items-center gap-2">
                  <span className="text-sm text-slate-800 flex-1 min-w-0">{d.label}</span>
                  <select aria-label={`Slack channel for ${d.label}`} className="text-sm border border-slate-200 rounded-lg px-2 py-1.5 bg-white max-w-[12rem]"
                    value={d.channel_id || ''} disabled={busy === d.key} onChange={e => setChannel(d, e.target.value)}>
                    <option value="">No channel</option>
                    {d.channel_id && !data.channels.some(c => c.id === d.channel_id) && <option value={d.channel_id}>#{d.channel_name} (not visible)</option>}
                    {data.channels.map(c => <option key={c.id} value={c.id}>#{c.name}{c.is_private ? ' (private)' : ''}</option>)}
                  </select>
                </li>
              ))}
            </ul>
          )}
          <p className="text-[11px] text-slate-500 mt-2">Private channels appear here once you invite the bot: type /invite @Baalebos Bot in the channel.</p>
        </div>
        <div>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Staff in Slack</h3>
            {data.configured && data.members.length > 0 && (
              <Button size="sm" variant="ghost" icon={UserCheck} busy={busy === 'all'} onClick={checkAll}>Check everyone now</Button>)}
          </div>
          {data.members.length === 0 ? <p className="text-sm text-slate-500">No staff yet.</p> : (
            <ul className="divide-y divide-slate-100 rounded-xl ring-1 ring-slate-100">
              {data.members.map(m => (
                <li key={m.user_id} className="px-3 py-2 grid gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-slate-900">{m.name}</span>
                    {m.channel && <span className="text-xs text-slate-500 inline-flex items-center"><Hash size={11} />{m.channel}</span>}
                    {m.status ? <Chip tone={TONE[m.status]}>{m.status_label}</Chip> : <Chip>Slack not connected</Chip>}
                    {data.configured && m.status !== 'added' && (
                      <Button size="sm" variant="ghost" busy={busy === `m${m.user_id}`} onClick={() => retry(m)}>Try again</Button>)}
                  </div>
                  {m.problem && <p className="text-xs text-red-700">{m.problem}</p>}
                </li>
              ))}
            </ul>
          )}
          <p className="text-[11px] text-slate-500 mt-2">Removing a staff role takes the person out of their channel. To remove them from the workspace, deactivate them in Slack (Manage members).</p>
        </div>
      </div>
    </section>
  );
}
