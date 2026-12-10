/* eslint-disable react/prop-types -- the project does not use the prop-types package */
import { useEffect, useState } from 'react';
import axios from 'axios';
import { errorText } from '../../lib/session';
import AuthShell, { AsideEyebrow, ErrorNote, Spinner } from './AuthShell';
import { buttonCls, fieldCls, labelCls, linkCls } from './authStyles';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const outlineCls = 'w-full rounded-[10px] border border-[#d6d3cc] bg-white py-3 text-[15px] font-semibold text-[#0b1324] hover:border-[#0b1324] disabled:opacity-60 disabled:cursor-not-allowed transition';

// The three steps of account recovery, shown beside the form and on the "check your email" screen.
const STEPS = [
  ['Enter your email', 'Use the address you sign in with.'],
  ['Open the link we send', 'Subject: "Reset your Baalebos password". It works once and expires in 1 hour.'],
  ['Choose a new password', 'For your security, this signs you out on your other devices.'],
];

function Steps({ current = 0 }) {
  return (
    <ol className="space-y-5">
      {STEPS.map(([title, text], i) => {
        const done = i < current;
        const active = i === current;
        return (
          <li key={title} className="flex gap-4">
            <span aria-hidden="true" className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[13px] font-semibold ${
              done ? 'bg-emerald-700 text-white' : active ? 'bg-[#0b1324] text-white' : 'border border-[#d6d3cc] bg-white text-slate-500'}`}>
              {done ? '✓' : i + 1}
            </span>
            <div>
              <p className={`text-[15px] font-semibold ${active || done ? 'text-[#0b1324]' : 'text-slate-500'}`}>{title}</p>
              <p className="mt-0.5 text-[14px] text-slate-600">{text}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export default function ForgotPassword() {
  const [email, setEmail]     = useState('');
  const [loading, setLoading] = useState(false);
  const [sent, setSent]       = useState(false);
  const [error, setError]     = useState('');
  const [wait, setWait]       = useState(0);      // seconds before "Resend" unlocks
  const [resent, setResent]   = useState(false);

  useEffect(() => {
    if (wait <= 0) return undefined;
    const t = setTimeout(() => setWait(w => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);

  const request = async () => {
    setLoading(true); setError('');
    try {
      await axios.post(`${API_BASE_URL}/auth/forgot-password`, { email: email.trim() });
      setSent(true); setWait(60);
      return true;
    } catch (err) {
      setError(errorText(err, 'Something went wrong. Please try again.'));
      return false;
    } finally { setLoading(false); }
  };
  const handleSubmit = async (e) => { e.preventDefault(); await request(); };
  const resend = async () => { if (await request()) setResent(true); };
  const changeEmail = () => { setSent(false); setResent(false); setError(''); setWait(0); };

  const aside = (
    <>
      <AsideEyebrow>Account recovery</AsideEyebrow>
      <p className="mt-4 mb-10 text-[28px] leading-snug font-semibold tracking-tight">Three short steps and you&apos;re back in.</p>
      <Steps current={sent ? 1 : 0} />
    </>
  );

  if (sent) return (
    <AuthShell title="Check your email" aside={aside}
      intro={<>If an account uses <b className="font-semibold text-[#0b1324] break-all">{email.trim()}</b>, we&apos;ve sent it a link to reset your password.</>}>
      {error && <ErrorNote>{error}</ErrorNote>}
      <div className="rounded-[12px] border border-[#e2ddd2] bg-white p-5 text-[14.5px] text-slate-700">
        <p className="font-semibold text-[#0b1324]">Can&apos;t find it?</p>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li>Give it a minute, then check your spam or promotions folder.</li>
          <li>Make sure you typed the address you sign in with.</li>
          <li>The link works once and expires in 1 hour.</li>
        </ul>
      </div>
      {resent && !error && <p role="status" className="mt-4 text-[14px] text-emerald-800">We sent a new link. Only the newest link works.</p>}
      <div className="mt-6 space-y-3">
        <button type="button" onClick={resend} disabled={wait > 0 || loading} className={outlineCls}>
          {loading ? <><Spinner />Sending…</> : wait > 0 ? `Resend the link in ${wait}s` : 'Resend the link'}
        </button>
        <a href="/login" className={`${buttonCls} block text-center`}>Back to sign in</a>
      </div>
      <p className="mt-6 text-[14.5px] text-slate-600">Wrong address? <button type="button" onClick={changeEmail} className={linkCls}>Use a different email</button></p>
    </AuthShell>
  );

  return (
    <AuthShell title="Reset your password" aside={aside}
      intro="Enter the email you use for Baalebos and we'll send you a link to choose a new password.">
      {error && <ErrorNote>{error}</ErrorNote>}
      <form onSubmit={handleSubmit} className="space-y-5">
        <div>
          <label className={labelCls} htmlFor="forgot-email">Email</label>
          <input id="forgot-email" type="email" required autoComplete="email" autoFocus placeholder="you@example.com" className={fieldCls}
            value={email} onChange={e => setEmail(e.target.value)} />
        </div>
        <button type="submit" disabled={loading} className={buttonCls}>{loading ? <><Spinner />Sending…</> : 'Send reset link'}</button>
      </form>
      <p className="mt-6 text-[14.5px] text-slate-600">Remembered it? <a href="/login" className={linkCls}>Sign in</a></p>
    </AuthShell>
  );
}
