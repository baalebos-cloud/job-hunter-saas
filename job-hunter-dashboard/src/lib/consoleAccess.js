// Any of these opens the Team console. Keep in step with CONSOLE_PERMISSIONS in
// backend/app/dependencies/roles.py; each tab still checks its own permission on the server.
export const CONSOLE_PERMISSIONS = ['admin:access', 'analytics:read', 'growth:read', 'campaigns:read', 'content:read',
  'support:manage', 'users:manage_roles', 'legal:read', 'legal:manage', 'compliance:read', 'privacy:manage', 'matters:read',
  'finance:read', 'marketing:read', 'community:read', 'ambassadors:read', 'partners:read', 'qa:read'];

export const hasConsoleAccess = (profile) => (profile?.permissions || []).some(p => CONSOLE_PERMISSIONS.includes(p));
