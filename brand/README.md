# Baalebos brand

## Primary logo: the Keyhole figure

One shape, two readings: a keyhole and a person. The emerald head is the
candidate; the keyhole is the opening, for job seekers and employers alike.
The name is set in wide capitals (Manrope ExtraBold, tracked 0.2em) and
outlined to paths, so the files need no font.

| File | Use |
|---|---|
| `baalebos-logo.svg` | Logo on light backgrounds |
| `baalebos-logo-reverse.svg` | Logo on navy or dark backgrounds |
| `baalebos-mark.svg` / `baalebos-mark-reverse.svg` | The figure alone |
| `baalebos-icon.svg` | App icon and favicon (navy circle) |
| `baalebos-icon-small.svg` | 16 px favicon, simplified shapes |
| `baalebos-icon-square.svg` | Full-bleed square (Apple touch icon; iOS rounds the corners) |
| `favicon.ico` | 16, 32 and 48 px |
| `png/` | Apple touch icon, 192/512 icons, email logos (2x), share image (1200x630) |

In the dashboard, use `src/components/brand/BrandLogo.jsx`
(`<BrandLogo height={28} />`, add `reverse` on dark backgrounds).
Emails use `brand_logo_html()` in `backend/app/utils/email.py`, which points
at `/brand/logo-email*.png` on the website.

## Colours

| | Hex |
|---|---|
| Navy | `#0F172A` |
| Emerald (on light) | `#059669` |
| Emerald (on dark) | `#10B981` |

Keep clear space around the logo of at least the head's diameter. Do not
recolour, stretch, add effects, or put the figure inside a rounded square.

## Alternate: the Key seal (kept for later)

`alternates/key-seal.svg`: a round badge with BAALEBOS across the top,
JOBS · HIRING along the bottom, and a key with emerald teeth in the centre
("baalebos" is the master of the house, who holds the keys). Not in use yet.
Its ring lettering is live text in Manrope; outline it before using the seal
anywhere outside a browser.

Run a trademark check before using either design publicly.
