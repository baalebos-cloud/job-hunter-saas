// "We updated our Terms" banner for signed-in members: shown for material changes
// published after they joined, until they close it.
import { useEffect, useState } from 'react';
import axios from 'axios';
import { Scale, X } from 'lucide-react';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const day = (iso) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });

export default function LegalNoticeBanner() {
  const [notices, setNotices] = useState([]);
  const token = localStorage.getItem('token');
  const auth = { headers: { Authorization: `Bearer ${token}` } };
  useEffect(() => {
    if (!token) return;
    axios.get(`${API}/legal/notices/current`, auth).then(r => setNotices(r.data.notices || [])).catch(() => {});
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  const close = (id) => {
    setNotices(ns => ns.filter(n => n.id !== id));
    axios.post(`${API}/legal/notices/${id}/dismiss`, {}, auth).catch(() => {});
  };
  if (!notices.length) return null;
  return (
    <div className="space-y-2 mb-5 print:hidden">
      {notices.map(n => (
        <div key={n.id} role="status" className="flex items-start gap-3 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-950">
          <Scale size={17} className="mt-0.5 shrink-0 text-sky-700" />
          <p className="flex-1">
            We updated our <a href={`/legal/${n.slug}`} className="font-semibold underline">{n.title}</a>. Version {n.version} takes effect on {day(n.effective_at)}.
            {n.note && <span className="block text-sky-900/80">What changed: {n.note}</span>}
          </p>
          <button type="button" onClick={() => close(n.id)} aria-label={`Close the notice about the ${n.title}`} className="opacity-60 hover:opacity-100"><X size={16} /></button>
        </div>))}
    </div>
  );
}
