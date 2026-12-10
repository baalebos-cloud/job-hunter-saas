// Search and share details for the public pages: one list used by the <SEO>
// component in the app and by the build, which writes a small HTML file per
// page (so crawlers and link previews that do not run JavaScript still see the
// right title) and generates sitemap.xml. Plain JS: the Vite config imports it.
// Keep every line factual: it is shown in Google results and share previews.

export const SITE_URL = 'https://www.baalebo.xyz';
export const SITE_NAME = 'Baalebos';
export const OG_IMAGE = `${SITE_URL}/og-image.png`;

export const HOME_TITLE = 'Baalebos — AI resume tailoring that never invents experience';
export const DEFAULT_DESCRIPTION = 'Baalebos tailors your resume to each job using only your real experience, and shows how well you match before you apply. Free plan, no card needed.';

export const fullTitle = (title) => (title ? `${title} | ${SITE_NAME}` : HOME_TITLE);

// sitemap: listed in sitemap.xml. noindex: kept out of search results.
export const PAGES = [
  { path: '/', title: '', description: DEFAULT_DESCRIPTION, sitemap: true },
  { path: '/pricing', title: 'Pricing: Free, Pro and Enterprise',
    description: 'Free: 3 resume scans a month, no card. Pro, $19 a month: unlimited scans and priority processing. Enterprise, $49 a month: up to 10 team seats, bulk tailoring and API access.',
    sitemap: true },
  { path: '/about', title: 'About',
    description: 'Why Baalebos exists: good engineers should not be filtered out by software. How it tailors resumes honestly, and how employers who post on Baalebos review them.',
    sitemap: true },
  { path: '/help', title: 'Help and support',
    description: 'How resume tailoring works, why some skills show as not found, where the jobs come from, missing verification emails, deleting your data, and how to contact support.',
    sitemap: true },
  { path: '/signup', title: 'Create your free account',
    description: 'Sign up free and tailor your resume to your next job. The free plan includes 3 resume scans a month with PDF and Word download, and needs no card.',
    sitemap: true },
  { path: '/developers', title: 'API documentation',
    description: 'Tailor resumes and search the Baalebos job board from your own tools: API keys, endpoints, rate limits and file limits.',
    sitemap: true },
  { path: '/ambassadors', title: 'Campus ambassadors',
    description: 'Apply to be a Baalebos campus ambassador and help students at your school with their job search.',
    sitemap: true },
  { path: '/contact', title: 'Contact',
    description: 'Questions about your account, billing, hiring on Baalebos or your data: write to us and we reply by email.',
    sitemap: true },
  { path: '/login', title: 'Sign in', description: 'Sign in to Baalebos.', sitemap: false, noindex: true },
];
