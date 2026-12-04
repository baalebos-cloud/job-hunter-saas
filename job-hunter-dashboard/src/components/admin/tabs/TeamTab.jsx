/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// My team: who else is in my department (admins see every department).
// A directory only: names and roles, no contact details, activity or messaging.
import { useCallback, useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import { adminGet, message } from '../adminApi';
import { Banner, Chip, Empty, SectionHeader, Spinner, card } from '../ui';

function Department({ dept, highlight }) {
  return (
    <section className={`${card} overflow-hidden ${highlight ? 'ring-1 ring-emerald-200' : ''}`}>
      <SectionHeader title={dept.label} subtitle={`${dept.summary} · ${dept.members.length} ${dept.members.length === 1 ? 'person' : 'people'}`}>
        {highlight && <Chip tone="green">Your department</Chip>}
      </SectionHeader>
      <ul className="px-5 pb-5 grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
        {dept.members.map(m => (
          <li key={m.id} className="flex items-center gap-3 rounded-xl border border-slate-200 px-3 py-2.5">
            <span aria-hidden="true" className="h-9 w-9 shrink-0 rounded-full bg-slate-900 text-white text-xs font-semibold grid place-items-center">{m.initials}</span>
            <span className="min-w-0">
              <span className="block font-medium text-slate-900 truncate">{m.name}{m.is_you && <span className="ml-1.5 text-xs font-normal text-slate-500">(you)</span>}</span>
              <span className="block text-xs text-slate-500">{m.role_label}</span>
            </span>
          </li>))}
      </ul>
    </section>
  );
}

export default function TeamTab({ onError }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    try { setData(await adminGet('/console/team')); setError(''); }
    catch (err) { if (!onError?.(err)) setError(message(err, 'Your team could not be loaded.')); }
  }, [onError]);
  useEffect(() => { load(); }, [load]);

  if (error) return <Banner>{error}</Banner>;
  if (!data) return <Spinner />;
  const mine = data.departments.find(d => d.is_mine);
  const others = data.departments.filter(d => !d.is_mine);
  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2 text-sm text-slate-600">
        <Users size={16} className="mt-0.5 shrink-0 text-slate-400" />
        <p>{data.all_departments
          ? 'Every department and who is in it. Staff see only their own department.'
          : `People in ${data.my_department ? data.my_department.label : 'your department'}.`} {data.note}</p>
      </div>
      {!mine && !others.length && <Empty>No one is in a department yet.</Empty>}
      {mine && <Department dept={mine} highlight />}
      {others.map(d => <Department key={d.key} dept={d} />)}
    </div>
  );
}
