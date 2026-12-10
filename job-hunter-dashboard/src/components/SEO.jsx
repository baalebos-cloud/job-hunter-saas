/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// =============================================================================
// job-hunter-dashboard/src/components/SEO.jsx
// Per-page <title>, description, canonical address and share tags for the SPA.
// Public pages take their text from src/seo/pages.js, the same list the build
// uses to write per-page HTML and sitemap.xml, so both always agree.
//
// Usage: <SEO path="/pricing" /> for a page in that list, or
//        <SEO path="/x" title="..." description="..." noindex /> otherwise.
// =============================================================================
import { Helmet } from 'react-helmet-async';
import { DEFAULT_DESCRIPTION, PAGES, SITE_URL, fullTitle } from '../seo/pages';

export default function SEO({ title, description, path = '', noindex }) {
  const listed = PAGES.find(p => p.path === path);
  const pageTitle = fullTitle(title ?? listed?.title ?? '');
  const text = description ?? listed?.description ?? DEFAULT_DESCRIPTION;
  const hidden = noindex ?? listed?.noindex ?? false;
  const url = `${SITE_URL}${path || '/'}`;

  return (
    <Helmet>
      <title>{pageTitle}</title>
      <meta name="description" content={text} />
      <meta name="robots" content={hidden ? 'noindex, follow' : 'index, follow'} />
      <link rel="canonical" href={url} />

      <meta property="og:title" content={pageTitle} />
      <meta property="og:description" content={text} />
      <meta property="og:url" content={url} />

      <meta name="twitter:title" content={pageTitle} />
      <meta name="twitter:description" content={text} />
      <meta name="twitter:url" content={url} />
    </Helmet>
  );
}
