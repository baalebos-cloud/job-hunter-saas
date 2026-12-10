import { useEffect, useState } from 'react';
import axios from 'axios';
import PasswordInput from './PasswordInput';
import { errorText } from '../../lib/session';
import AuthShell, { AsideEyebrow, ErrorNote, Spinner } from './AuthShell';
import { buttonCls, fieldCls, hintCls, labelCls, linkCls } from './authStyles';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const MIN = 8;   // matches the API's minimum length

const LEVELS = [
  ['', ''],
  ['Weak', 'bg-rose-500'], ['Fair', 'bg-amber-500'], ['Good', 'bg-yellow-500'],
  ['Strong', 'bg-emerald-600'], ['Very strong', 'bg-emerald-700'],
];

function strengthOf(pwd) {
  let score = 0;
  if (pwd.length >= MIN) score++;
  if (pwd.length >= 12) score++;
  if (/[A-Z]/.test(pwd)) score++;
  if (/[0-9]/.test(pwd)) score++;
  if (/[^A-Za-z0-9]/.test(pwd)) score++;
  return score;
}

const TIPS = [
  `At least ${MIN} characters; 12 or more is better.`,
  'Mix letters, numbers and a symbol.',
  "Don't reuse a password from another site.",
];

export default function ResetPassword() {
  const [token, setToken]     = useState('');
  const [form, setForm]       = useState({ password: '', confirm: '' });
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError]     = useState('');
  const [badLink, setBadLink] = useState(false);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get('token');
    if (!t) { setBadLink(true); setError('This reset link is incomplete. Request a new one below.'); }
    else setToken(t);
  }, []);

  const strength = strengthOf(form.password);
  const [label, color] = LEVELS[strength];
  const mismatch = form.confirm && form.confirm !== form.password;
  const matches = form.confirm && form.confirm === form.password;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (form.password.length < MIN) { setError(`Your password needs at least ${MIN} characters.`); return; }
    if (form.password !== form.confirm) { setError("The two passwords don't match."); return; }
    setLoading(true); setError('');
    try {
      await axios.post(`${API_BASE_URL}/auth/reset-password`, { token, new_password: form.password });
      setSuccess(true);
    } catch (err) {
      // Only the API's "invalid or expired link" answers mean the link is dead. A network
      // blip, rate limit or server error leaves the link usable, so offer a retry instead
      // (requesting a new link would cancel this one).
      const status = err?.response?.status;
      const detail = err?.response?.data?.detail;
      const tokenRejected = status === 400
        || (status === 422 && Array.isArray(detail) && detail.some(d => d?.loc?.includes?.('token')));
      if (tokenRejected) {
        setBadLink(true);
        setError(errorText(err, 'This link has expired or was already used.'));
      } else {
        setBadLink(false);
        setError("Something went wrong and your password wasn't changed. Your link still works: please try again.");
      }
    } finally { setLoading(false); }
  };

  const aside = (
    <>
      <AsideEyebrow>Account recovery</AsideEyebrow>
      <p className="mt-4 text-[28px] leading-snug font-semibold tracking-tight">A strong password keeps your resumes and applications safe.</p>
      <ul className="mt-8 space-y-3 text-[15px] text-slate-700">
        {TIPS.map(t => <li key={t} className="flex gap-3"><span aria-hidden="true" className="text-emerald-700">✓</span>{t}</li>)}
      </ul>
    </>
  );

  if (success) return (
    <AuthShell title="Password updated" aside={aside}
      intro="Your new password is set. For your security, we signed you out on all your devices.">
      <a href="/login" className={`${buttonCls} block text-center`}>Sign in with your new password</a>
    </AuthShell>
  );

  return (
    <AuthShell title="Choose a new password" aside={aside}
      intro="Pick a password you don't use anywhere else.">
      {error && (
        <ErrorNote>
          {error}
          {badLink && <> <a href="/forgot-password" className="font-semibold underline underline-offset-4">Request a new link</a></>}
        </ErrorNote>
      )}
      <form onSubmit={handleSubmit} className="space-y-5">
        <div>
          <label className={labelCls} htmlFor="reset-password">New password</label>
          <PasswordInput id="reset-password" required minLength={MIN} autoComplete="new-password" autoFocus
            placeholder={`At least ${MIN} characters`} className={fieldCls}
            value={form.password} onChange={e => set('password', e.target.value)} />
          {form.password ? (
            <div className="mt-2" aria-live="polite">
              <div className="flex gap-1" aria-hidden="true">
                {[1, 2, 3, 4, 5].map(i => <div key={i} className={`h-1.5 flex-1 rounded-full ${i <= strength ? color : 'bg-[#e7e3da]'}`} />)}
              </div>
              <p className={hintCls}>Strength: <span className="font-semibold text-slate-800">{label}</span></p>
            </div>
          ) : <p className={hintCls}>{TIPS[0]}</p>}
        </div>
        <div>
          <label className={labelCls} htmlFor="reset-confirm">Confirm new password</label>
          <PasswordInput id="reset-confirm" required autoComplete="new-password" placeholder="Type it again"
            className={`${fieldCls} ${mismatch ? '!border-rose-400' : ''}`}
            value={form.confirm} onChange={e => set('confirm', e.target.value)} />
          {mismatch && <p className="mt-1.5 text-[12.5px] text-rose-700">The passwords don&apos;t match yet.</p>}
          {matches && <p className="mt-1.5 text-[12.5px] text-emerald-800">Passwords match.</p>}
        </div>
        <button type="submit" disabled={loading || !token} className={buttonCls}>
          {loading ? <><Spinner />Updating…</> : 'Update password'}
        </button>
      </form>
      <p className="mt-6 text-[14.5px] text-slate-600">Remembered it? <a href="/login" className={linkCls}>Sign in</a></p>
    </AuthShell>
  );
}
