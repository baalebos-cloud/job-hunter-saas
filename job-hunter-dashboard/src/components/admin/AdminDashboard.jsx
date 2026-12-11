import { useCallback, useEffect, useState } from 'react';
import { Activity, BadgeCheck, BarChart3, GraduationCap, Briefcase, Handshake, ClipboardCheck, Building2, FlaskConical, CalendarRange, Contact, FolderLock, Globe2, Cpu, Crown, Database, Hash, LayoutDashboard, LifeBuoy, LockKeyhole, Megaphone, MessagesSquare, Play, RefreshCw, Rocket, Scale, ScrollText, ShieldAlert, TrendingUp, UserCog, Users, Wallet } from 'lucide-react';
import { adminGet, adminPost, ago, message, needsMfaEnrollment } from './adminApi';
import MfaSetup from './MfaSetup';
import { Banner, Button, ConfirmDialog, Spinner } from './ui';
import OverviewTab from './tabs/OverviewTab';
import SecurityTab from './tabs/SecurityTab';
import EmployersTab from './tabs/EmployersTab';
import UsersTab from './tabs/UsersTab';
import JobsTab from './tabs/JobsTab';
import OperationsTab from './tabs/OperationsTab';
import AuditTab from './tabs/AuditTab';
import SupportTab from './tabs/SupportTab';
import SlackTab from './tabs/SlackTab';
import AnalyticsTab from './tabs/AnalyticsTab';
import GrowthTab from './tabs/GrowthTab';
import ContentTab from './tabs/ContentTab';
import AccessTab from './tabs/AccessTab';
import LegalTab from './tabs/LegalTab';
import ComplianceTab from './tabs/ComplianceTab';
import SignoffsTab from './tabs/SignoffsTab';
import PrivacyTab from './tabs/PrivacyTab';
import MattersTab from './tabs/MattersTab';
import SummaryTab from './tabs/SummaryTab';
import FinanceTab from './tabs/FinanceTab';
import TeamTab from './tabs/TeamTab';
import CampaignsTab from './tabs/CampaignsTab';
import CommunityTab from './tabs/CommunityTab';
import AmbassadorsTab from './tabs/AmbassadorsTab';
import PartnershipsTab from './tabs/PartnershipsTab';
import PerformanceTab from './tabs/PerformanceTab';
import ContractHubTab from './tabs/ContractHubTab';
import QaTab from './tabs/QaTab';

const GRAFANA_URL = import.meta.env.VITE_GRAFANA_URL || '';
const TAB_ALIASES = { hr: 'employers', stats: 'overview', apps: 'jobs', automation: 'ops', ai: 'ops' };
const has = (perms, ...wanted) => wanted.some(p => perms.includes(p));
// Each tab shows only for the permission that its API requires (the server checks again).
const TABS = [
  ['overview', 'Overview', LayoutDashboard, p => has(p, 'admin:access', 'analytics:read')],
  // Marketing department: one group in the menu.
  ['campaigns', 'Campaigns', Rocket, p => has(p, 'marketing:read'), 'Marketing'],
  ['community', 'Community', MessagesSquare, p => has(p, 'community:read'), 'Marketing'],
  ['ambassadors', 'Ambassadors', GraduationCap, p => has(p, 'ambassadors:read'), 'Marketing'],
  ['partners', 'Partnerships', Handshake, p => has(p, 'partners:read'), 'Marketing'],
  ['performance', 'Performance', BarChart3, p => has(p, 'growth:read'), 'Marketing'],
  ['growth', 'Growth', TrendingUp, p => has(p, 'growth:read', 'campaigns:read'), 'Marketing'],
  ['content', 'Content', Megaphone, p => has(p, 'content:read'), 'Marketing'],
  ['security', 'Security', ShieldAlert, p => has(p, 'admin:access')],
  ['employers', 'Employers', Building2, p => has(p, 'admin:access')],
  ['users', 'Users', Users, p => has(p, 'admin:access')],
  ['jobs', 'Jobs & applications', Briefcase, p => has(p, 'admin:access')],
  ['contracthub', 'Contract work hub', Globe2, p => has(p, 'admin:access')],
  ['support', 'Support', LifeBuoy, p => has(p, 'support:manage')],
  ['slack', 'Slack', Hash, p => has(p, 'support:manage')],
  ['ops', 'Operations', Cpu, p => has(p, 'admin:access')],
  ['audit', 'Audit log', ScrollText, p => has(p, 'admin:access')],
  ['access', 'Access control', UserCog, p => has(p, 'users:manage_roles')],
  ['legal', 'Legal', Scale, p => has(p, 'legal:read', 'legal:manage')],
  ['compliance', 'Compliance', ClipboardCheck, p => has(p, 'compliance:read')],
  ['signoffs', 'Sign-offs', BadgeCheck, p => has(p, 'compliance:read')],
  ['privacy', 'Privacy requests', LockKeyhole, p => has(p, 'privacy:manage')],
  ['matters', 'Legal matters', FolderLock, p => has(p, 'matters:read')],
  ['legalsummary', 'Monthly summary', CalendarRange, p => has(p, 'legal:read', 'compliance:read')],
  ['finance', 'Finance', Wallet, p => has(p, 'finance:read')],
  ['qa', 'AI Evaluation & QA', FlaskConical, p => has(p, 'qa:read')],
  ['team', 'My team', Contact, p => p.length > 0],
];
const ROLE_LABELS = { super_admin: 'Admin', product_manager: 'Product manager', social_media_manager: 'Social media manager', legal_counsel: 'Legal counsel',
  general_counsel: 'General Counsel', privacy_officer: 'Privacy & Data Protection Officer', legal_viewer: 'Legal viewer', compliance_officer: 'Compliance officer',
  finance_manager: 'Finance manager', finance_analyst: 'Finance analyst', head_of_marketing: 'Head of Marketing',
  marketing_manager: 'Marketing manager', community_manager: 'Community manager', ambassador_lead: 'Ambassador programme lead',
  partnerships_manager: 'Partnerships manager', growth_analyst: 'Growth analyst', qa_analyst: 'AI evaluation & QA analyst' };
// One cheap call per first tab to learn whether two-step verification is still needed.
const PROBE = { overview: '/console/analytics', campaigns: '/console/marketing', community: '/console/community', ambassadors: '/console/ambassadors', partners: '/console/partners', performance: '/console/performance', contracthub: '/console/contract-hub', growth: '/console/campaigns', content: '/console/content', support: '/support/admin/slack', slack: '/support/admin/slack', legal: '/console/legal', compliance: '/console/compliance/register', signoffs: '/console/compliance/signoffs', privacy: '/console/privacy/requests', matters: '/console/matters', legalsummary: '/console/legal-summary', finance: '/console/finance', qa: '/console/qa', team: '/console/team' };

// A small heading before the first tab of a department group (for example Marketing).
// eslint-disable-next-line react/prop-types
function GroupLabel({ group, previous }) {
  if (!group || group === previous) return null;
  return <span className="ml-1 mr-0.5 text-[11px] font-semibold text-slate-400 whitespace-nowrap">{group}</span>;
}

function initialTab(allowed) {
  const requested = new URLSearchParams(window.location.search).get('tab') || '';
  const id = TAB_ALIASES[requested] || requested;
  return allowed.some(([t]) => t === id) ? id : allowed[0]?.[0];
}

export default function AdminDashboard() {
  const [profile, setProfile] = useState(null);
  const perms = profile?.permissions || [];
  const isAdmin = perms.includes('admin:access');
  const tabs = TABS.filter(([, , , allowed]) => allowed(perms));
  const [tab, setTab] = useState(null);
  const [focus, setFocus] = useState(null);
  const [overview, setOverview] = useState(null);
  const [security, setSecurity] = useState(null);
  const [gate, setGate] = useState(null);          // 'mfa' | 'denied'
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [dialog, setDialog] = useState(null);
  const [scraping, setScraping] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const handle = useCallback((err, fallback) => {
    if (needsMfaEnrollment(err)) setGate('mfa');
    else if (err?.response?.status === 403) setGate('denied');
    else if (err?.response?.status === 401) window.location.href = '/login';
    else setError(message(err, fallback));
  }, []);

  const loadOverview = useCallback(async () => {
    try { setOverview(await adminGet('/admin/overview')); setGate(null); }
    catch (err) { handle(err, 'Could not load the Owner console.'); }
  }, [handle]);
  const loadSecurity = useCallback(async () => {
    try { setSecurity(await adminGet('/admin/security/summary')); }
    catch (err) { handle(err, 'Could not load security data.'); }
  }, [handle]);

  useEffect(() => {
    if (!localStorage.getItem('token')) { window.location.href = '/login'; return; }
    adminGet('/auth/me').then(me => {
      setProfile(me);
      const p = me.permissions || [];
      const allowed = TABS.filter(([, , , ok]) => ok(p));
      if (!allowed.length) { setGate('denied'); return; }
      setTab(initialTab(allowed));
      if (p.includes('admin:access')) { loadOverview(); return; }
      const probe = PROBE[allowed[0][0]];
      if (probe) adminGet(probe).catch(err => { if (needsMfaEnrollment(err)) setGate('mfa'); });
    }).catch(err => handle(err, 'Could not load your account.'));
  }, [loadOverview, handle]);
  const staffError = useCallback((err) => {
    if (needsMfaEnrollment(err)) { setGate('mfa'); return true; }
    return false;
  }, []);
  useEffect(() => { if (tab === 'security' && !gate) loadSecurity(); }, [tab, gate, loadSecurity]);
  useEffect(() => { if (!toast) return undefined; const t = setTimeout(() => setToast(''), 6000); return () => clearTimeout(t); }, [toast]);

  const goTo = (next, why = null) => {
    setTab(next); setFocus(why);
    const url = new URL(window.location.href);
    url.searchParams.set('tab', next);
    window.history.replaceState(null, '', url);
  };
  const refresh = async () => { setRefreshing(true); await Promise.all([isAdmin ? loadOverview() : null, tab === 'security' ? loadSecurity() : null]); setRefreshing(false); };
  const scrape = async () => {
    setScraping(true);
    try {
      const r = await adminPost('/admin/scrape', {}, { timeout: 600000 });
      setToast(`Scrape ${r.status || 'finished'}: ${r.total_saved ?? 0} new jobs saved.`);
      loadOverview();
    } catch (err) { setError(message(err, 'The scrape failed. Check Operations for source results.')); }
    finally { setScraping(false); }
  };

  if (gate === 'denied') return (
    <div className="max-w-lg mx-auto mt-16"><Banner>You do not have access to the Owner console. <a href="/" className="font-semibold underline">Back to dashboard</a></Banner></div>
  );
  if (gate === 'mfa') return (
    <div className="max-w-3xl mx-auto py-10 px-4 space-y-4">
      <div><h2 className="text-xl font-semibold tracking-tight text-slate-900">Set up two-step verification</h2>
        <p className="text-sm text-slate-600 mt-1">Staff accounts must use two-step verification. Set it up once to continue; you will be asked for a code each time you sign in.</p></div>
      <MfaSetup required onEnabled={() => { setGate(null); if (isAdmin) loadOverview(); }} />
    </div>
  );
  if (!profile || !tab) return error ? <div className="max-w-xl mx-auto mt-16"><Banner>{error}</Banner></div> : <Spinner />;
  if (!isAdmin) return <TeamConsole profile={profile} tabs={tabs} tab={tab} goTo={goTo} toast={toast} setToast={setToast}
    staffError={staffError} dialog={dialog} setDialog={setDialog} />;
  if (!overview) return error ? <div className="max-w-xl mx-auto mt-16"><Banner>{error} <button type="button" onClick={loadOverview} className="font-semibold underline">Retry</button></Banner></div> : <Spinner />;

  const sys = overview.system;
  const attention = Object.fromEntries(overview.attention.map(a => [a.kind, a]));
  const counts = {
    security: (security?.suspicious_ips?.length ?? (attention.suspicious_ips ? parseInt(attention.suspicious_ips.title, 10) : 0)) || 0,
    employers: overview.mix.employers_pending,
  };
  const duplicateCount = attention.duplicates ? parseInt(attention.duplicates.title, 10) : 0;
  const grafana = GRAFANA_URL || sys.grafana_url;

  return (
    <div className="-m-5 md:-m-9 min-h-full bg-slate-50 text-slate-900" style={{ fontFamily: "'Inter', sans-serif" }}>
      <header className="bg-white border-b border-slate-200 px-4 sm:px-8 pt-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <h2 className="text-lg font-semibold tracking-tight">Platform control centre</h2>
              <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-semibold text-violet-700 ring-1 ring-violet-200"><Crown size={12} />Admin</span>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-slate-500">
              <span className="flex items-center gap-1.5"><span className={`w-2 h-2 rounded-full ${sys.error_rate > 5 ? 'bg-rose-500' : 'bg-emerald-500'}`} />
                API {sys.error_rate > 5 ? 'degraded' : 'healthy'}{sys.p95_ms != null ? ` · ${Math.round(sys.p95_ms)} ms p95` : ''}</span>
              {sys.db_pool_pct != null && <span className="flex items-center gap-1.5"><Database size={13} />DB pool {sys.db_pool_pct}%</span>}
              <span className="flex items-center gap-1.5"><RefreshCw size={13} />Last scrape {sys.last_scrape ? ago(sys.last_scrape.started_at) : 'not recorded'}</span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button icon={RefreshCw} busy={refreshing} onClick={refresh} aria-label="Refresh">Refresh</Button>
            {grafana && <a href={grafana} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-sm font-semibold rounded-lg px-3.5 py-2 border border-slate-200 bg-white hover:bg-slate-50"><Activity size={16} />Grafana</a>}
            <Button variant="primary" icon={Play} busy={scraping} onClick={scrape}>{scraping ? 'Scraping…' : 'Run scraper'}</Button>
          </div>
        </div>
        <nav className="mt-5 flex items-center gap-1 overflow-x-auto pb-3" aria-label="Owner console sections">
          {tabs.map(([id, label, Icon, , group], i) => (
            <span key={id} className="flex items-center gap-1">
              <GroupLabel group={group} previous={tabs[i - 1]?.[4]} />
              <button type="button" onClick={() => goTo(id)} aria-current={tab === id ? 'page' : undefined}
                className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition-colors ${
                  tab === id ? 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'}`}>
                <Icon size={16} />{label}
                {counts[id] > 0 && <span className="ml-0.5 text-[11px] font-bold px-1.5 rounded-full bg-rose-100 text-rose-700">{counts[id]}</span>}
              </button>
              {group && tabs[i + 1]?.[4] !== group && <span className="mx-1 h-5 w-px bg-slate-200" aria-hidden="true" />}
            </span>
          ))}
        </nav>
      </header>

      <main className="px-4 sm:px-8 py-6 space-y-4">
        {toast && <Banner tone="green" onClose={() => setToast('')}>{toast}</Banner>}
        {error && <Banner onClose={() => setError('')}>{error}</Banner>}
        {tab === 'overview' && <OverviewTab data={overview} goTo={goTo} />}
        {tab === 'security' && (security ? <SecurityTab summary={security} reload={() => { loadSecurity(); loadOverview(); }}
          notify={setToast} confirm={setDialog} focus={focus} /> : <Spinner />)}
        {tab === 'employers' && <EmployersTab notify={setToast} confirm={setDialog} onChanged={loadOverview} />}
        {tab === 'users' && <UsersTab notify={setToast} confirm={setDialog} focus={focus} duplicateCount={duplicateCount} onChanged={loadOverview} />}
        {tab === 'jobs' && <JobsTab notify={setToast} confirm={setDialog} />}
        {tab === 'contracthub' && <ContractHubTab notify={setToast} confirm={setDialog} />}
        {tab === 'ops' && <OperationsTab system={sys} grafanaUrl={grafana} notify={setToast} onScrape={scrape} scraping={scraping} />}
        {tab === 'support' && <SupportTab notify={setToast} />}
        {tab === 'slack' && <SlackTab notify={setToast} />}
        {tab === 'audit' && <AuditTab />}
        {tab === 'campaigns' && <CampaignsTab notify={setToast} />}
        {tab === 'community' && <CommunityTab notify={setToast} />}
        {tab === 'ambassadors' && <AmbassadorsTab notify={setToast} />}
        {tab === 'partners' && <PartnershipsTab notify={setToast} />}
        {tab === 'qa' && <QaTab notify={setToast} />}
        {tab === 'performance' && <PerformanceTab />}
        {tab === 'growth' && <GrowthTab permissions={perms} />}
        {tab === 'content' && <ContentTab />}
        {tab === 'access' && <AccessTab notify={setToast} confirm={setDialog} />}
        {tab === 'legal' && <LegalTab notify={setToast} confirm={setDialog} />}
        {tab === 'compliance' && <ComplianceTab notify={setToast} />}
        {tab === 'signoffs' && <SignoffsTab notify={setToast} confirm={setDialog} />}
        {tab === 'privacy' && <PrivacyTab notify={setToast} confirm={setDialog} />}
        {tab === 'matters' && <MattersTab notify={setToast} confirm={setDialog} />}
        {tab === 'legalsummary' && <SummaryTab />}
        {tab === 'finance' && <FinanceTab />}
        {tab === 'team' && <TeamTab />}
      </main>
      <ConfirmDialog dialog={dialog} onClose={() => setDialog(null)} />
    </div>
  );
}


/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// The console for product and marketing staff: only their tabs, no platform controls.
function TeamConsole({ profile, tabs, tab, goTo, toast, setToast, staffError, dialog, setDialog }) {
  const growthLabel = (profile.permissions || []).includes('growth:read') ? 'Growth' : 'Campaign results';
  return (
    <div className="-m-5 md:-m-9 min-h-full bg-slate-50 text-slate-900" style={{ fontFamily: "'Inter', sans-serif" }}>
      <header className="bg-white border-b border-slate-200 px-4 sm:px-8 pt-6">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-semibold tracking-tight">Team console</h2>
          <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-semibold text-violet-700 ring-1 ring-violet-200">
            {ROLE_LABELS[profile.role] || profile.role}</span>
        </div>
        <p className="mt-1 text-[13px] text-slate-500">Signed in as {profile.full_name || profile.email}. You see the sections your role allows.</p>
        <nav className="mt-5 flex items-center gap-1 overflow-x-auto pb-3" aria-label="Team console sections">
          {tabs.map(([id, label, Icon, , group], i) => (
            <span key={id} className="flex items-center gap-1">
              <GroupLabel group={group} previous={tabs[i - 1]?.[4]} />
              <button type="button" onClick={() => goTo(id)} aria-current={tab === id ? 'page' : undefined}
                className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition-colors ${
                  tab === id ? 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'}`}>
                <Icon size={16} />{id === 'growth' ? growthLabel : label}
              </button>
              {group && tabs[i + 1]?.[4] !== group && <span className="mx-1 h-5 w-px bg-slate-200" aria-hidden="true" />}
            </span>))}
        </nav>
      </header>
      <main className="px-4 sm:px-8 py-6 space-y-4">
        {toast && <Banner tone="green" onClose={() => setToast('')}>{toast}</Banner>}
        {tab === 'overview' && <AnalyticsTab onError={staffError} />}
        {tab === 'campaigns' && <CampaignsTab notify={setToast} />}
        {tab === 'community' && <CommunityTab notify={setToast} />}
        {tab === 'ambassadors' && <AmbassadorsTab notify={setToast} />}
        {tab === 'partners' && <PartnershipsTab notify={setToast} />}
        {tab === 'qa' && <QaTab notify={setToast} />}
        {tab === 'performance' && <PerformanceTab onError={staffError} />}
        {tab === 'growth' && <GrowthTab permissions={profile.permissions || []} onError={staffError} />}
        {tab === 'content' && <ContentTab />}
        {tab === 'support' && <SupportTab notify={setToast} />}
        {tab === 'slack' && <SlackTab notify={setToast} />}
        {tab === 'legal' && <LegalTab notify={setToast} confirm={setDialog} />}
        {tab === 'compliance' && <ComplianceTab notify={setToast} />}
        {tab === 'signoffs' && <SignoffsTab notify={setToast} confirm={setDialog} />}
        {tab === 'privacy' && <PrivacyTab notify={setToast} confirm={setDialog} />}
        {tab === 'matters' && <MattersTab notify={setToast} confirm={setDialog} />}
        {tab === 'legalsummary' && <SummaryTab />}
        {tab === 'finance' && <FinanceTab onError={staffError} />}
        {tab === 'team' && <TeamTab onError={staffError} />}
      </main>
      <ConfirmDialog dialog={dialog} onClose={() => setDialog(null)} />
    </div>
  );
}
