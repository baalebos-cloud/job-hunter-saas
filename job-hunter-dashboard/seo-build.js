// Build step for search engines and link previews (see src/seo/pages.js).
// After the app is built it writes, for each public page, a copy of index.html
// whose title, description, canonical address and share tags belong to that
// page (dist/<page>/index.html), and generates dist/sitemap.xml.
// The app itself is unchanged: every copy loads the same bundle.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { PAGES, SITE_URL, fullTitle } from './src/seo/pages.js';

const esc = (s) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

function setAttr(html, selector, value) {
  // selector: e.g. 'name="description"' or 'property="og:title"'
  const re = new RegExp(`(<meta ${selector} content=")[^"]*(")`);
  if (!re.test(html)) throw new Error(`index.html is missing <meta ${selector}>`);
  return html.replace(re, `$1${esc(value)}$2`);
}

export function pageHtml(base, page) {
  const title = fullTitle(page.title);
  const url = `${SITE_URL}${page.path === '/' ? '/' : page.path}`;
  let html = base.replace(/<title>[^<]*<\/title>/, `<title>${esc(title)}</title>`);
  html = html.replace(/(<link rel="canonical" href=")[^"]*(")/, `$1${url}$2`);
  html = setAttr(html, 'name="description"', page.description);
  html = setAttr(html, 'name="robots"', page.noindex ? 'noindex, follow' : 'index, follow');
  for (const k of ['property="og:title"', 'name="twitter:title"']) html = setAttr(html, k, title);
  for (const k of ['property="og:description"', 'name="twitter:description"']) html = setAttr(html, k, page.description);
  for (const k of ['property="og:url"', 'name="twitter:url"']) html = setAttr(html, k, url);
  return html;
}

export function sitemapXml(pages = PAGES) {
  const urls = pages.filter(p => p.sitemap && !p.noindex)
    .map(p => `  <url><loc>${SITE_URL}${p.path === '/' ? '/' : p.path}</loc></url>`).join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
}

// Vercel serves a page's own HTML only through an explicit rewrite placed
// before the catch-all one; fail the build if a page in the list has none.
export function checkRewrites(vercel, pages = PAGES) {
  const have = new Set((vercel.rewrites || []).map(r => `${r.source}=>${r.destination}`));
  const missing = pages.filter(p => p.path !== '/' && !have.has(`${p.path}=>${p.path}/index.html`)).map(p => p.path);
  if (missing.length) throw new Error(`vercel.json needs a rewrite to <page>/index.html for: ${missing.join(', ')}`);
}

export function publicPages() {
  let outDir = 'dist';
  let root = '.';
  return {
    name: 'baalebos-public-pages',
    apply: 'build',
    configResolved(config) { root = config.root; outDir = resolve(config.root, config.build.outDir); },
    closeBundle() {
      checkRewrites(JSON.parse(readFileSync(join(root, 'vercel.json'), 'utf8')));
      const base = readFileSync(join(outDir, 'index.html'), 'utf8');
      for (const page of PAGES) {
        if (page.path === '/') continue; // dist/index.html already carries the home page details
        const dir = join(outDir, page.path);
        mkdirSync(dir, { recursive: true });
        writeFileSync(join(dir, 'index.html'), pageHtml(base, page));
      }
      writeFileSync(join(outDir, 'sitemap.xml'), sitemapXml());
    },
  };
}
