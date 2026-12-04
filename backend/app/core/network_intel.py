"""Who runs an IP address's network, and whether it looks like a VPN.

IP geolocation is approximate: a VPN or cloud server reports the server's city,
not the person's. To make that visible to the owner, each address is labelled
with the network that announces it (MaxMind GeoLite2-ASN, looked up locally so
no IP leaves the server) and a network type:

* ``hosting``: a data centre, cloud or VPN provider. The location is the
  server's, not the user's.
* ``mobile``: a mobile operator. Many users share one address (carrier NAT).
* ``isp``: any other internet provider (home or office broadband).

The type is inferred from the network owner's name and a short list of
well-known hosting networks, so it is indicative, never proof. It is shown to
admins for review and never blocks anyone.

The browser can also report its time zone (``X-Client-Timezone`` on sign-in and
sign-up). A time zone in one country with an IP in another is a common sign of
a VPN; ``tz_mismatch`` compares the two.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import re
from functools import lru_cache

logger = logging.getLogger(__name__)
DEFAULT_ASN_DB_PATH = '/tmp/geoip/GeoLite2-ASN.mmdb'
TYPE_LABELS = {'hosting': 'VPN or hosting', 'mobile': 'Mobile network', 'isp': 'Internet provider'}

# Networks that mostly host servers, clouds, CDNs or VPN exits.
HOSTING_ASNS = frozenset({
    60068, 212238,            # Datacamp / CDN77 (common VPN exits)
    9009,                     # M247
    136787, 207137, 147049,   # VPN exit operators (Tefincom, PacketHub)
    62240,                    # Clouvider
    16509, 14618, 8987,       # Amazon
    15169, 396982, 19527,     # Google (cloud, not Google Fiber)
    8075, 8068,               # Microsoft
    14061,                    # DigitalOcean
    24940, 213230,            # Hetzner
    16276,                    # OVH
    20473,                    # Vultr / Choopa
    63949,                    # Linode (Akamai)
    13335, 209242,            # Cloudflare (incl. WARP)
    31898,                    # Oracle Cloud
    45102, 37963,             # Alibaba
    132203,                   # Tencent
    12876,                    # Scaleway
    51167,                    # Contabo
    60781, 28753, 59253,      # Leaseweb
    21859,                    # Zenlayer
    199524, 202422,           # G-Core
    47583,                    # Hostinger
    8560,                     # IONOS
})
_HOSTING_WORDS = re.compile(
    r'host|server|data ?cent(er|re)|datacamp|cdn|cloud|vpn|vps|colo|m247|ovh|hetzner|digitalocean|amazon|'
    r'microsoft|linode|akamai|vultr|choopa|leaseweb|contabo|scaleway|oracle|alibaba|tencent|packethub|'
    r'clouvider|proton|nord|surfshark|express ?vpn|mullvad|private internet|zenlayer|g-?core|hostinger|'
    r'ionos|quadranet|psychz|xtom|tzulo|limestone|servers\.com', re.I)
_MOBILE_WORDS = re.compile(
    r'mobile|wireless|cellular|\bmtn\b|airtel|globacom|9mobile|emerging markets telecommunication|safaricom|'
    r'vodacom|t-mobile|telkomsel|reliance jio|\bjio\b|telcel|movistar|tigo', re.I)
_NOT_HOSTING = re.compile(r'fiber|fibre|broadband|cable|residential', re.I)
_TZ = re.compile(r'^[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}$')


def asn_db_path() -> str:
    return os.getenv('GEOIP_ASN_DB_PATH', DEFAULT_ASN_DB_PATH)


@lru_cache(maxsize=1)
def _reader():
    path = asn_db_path()
    if not os.path.isfile(path):
        return None
    try:
        import geoip2.database
        return geoip2.database.Reader(path)
    except Exception as exc:  # unreadable database: run without network labels
        logger.warning('geoip_asn_unavailable error_type=%s', type(exc).__name__)
        return None


def available() -> bool:
    return _reader() is not None


def classify(asn: int | None, org: str | None) -> str | None:
    """hosting | mobile | isp, from the network number and owner name; None when unknown."""
    if not asn and not org:
        return None
    name = org or ''
    if asn in HOSTING_ASNS:
        return 'hosting'
    if _MOBILE_WORDS.search(name):
        return 'mobile'
    if _HOSTING_WORDS.search(name) and not _NOT_HOSTING.search(name):
        return 'hosting'
    return 'isp'


@lru_cache(maxsize=4096)
def describe(address: str | None) -> dict | None:
    """{asn, org, type, label} for a public IP, or None when it cannot be looked up."""
    try:
        ip = ipaddress.ip_address((address or '').strip())
    except ValueError:
        return None
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        return None
    reader = _reader()
    if reader is None:
        return None
    try:
        r = reader.asn(str(ip))
    except Exception:  # address not in the database
        return None
    asn, org = r.autonomous_system_number, r.autonomous_system_organization
    kind = classify(asn, org)
    return {'asn': asn, 'org': org, 'type': kind, 'label': TYPE_LABELS.get(kind)} if kind else None


def network_type(address: str | None) -> str | None:
    info = describe(address)
    return info['type'] if info else None


def clean_timezone(value: str | None) -> str | None:
    value = (value or '').strip()
    return value if value and len(value) <= 64 and _TZ.match(value) else None


@lru_cache(maxsize=1)
def _zone_countries() -> dict:
    """IANA time zone -> ISO country code, from zone.tab (tzdata package or the system copy)."""
    paths = []
    try:
        import tzdata
        paths.append(os.path.join(os.path.dirname(tzdata.__file__), 'zoneinfo', 'zone.tab'))
    except ImportError:
        pass
    paths.append('/usr/share/zoneinfo/zone.tab')
    for path in paths:
        try:
            with open(path, encoding='utf-8') as fh:
                return {cols[2]: cols[0] for cols in (line.rstrip('\n').split('\t') for line in fh)
                        if len(cols) >= 3 and not cols[0].startswith('#')}
        except OSError:
            continue
    return {}


def tz_country(tz: str | None) -> str | None:
    return _zone_countries().get(clean_timezone(tz) or '')


def tz_mismatch(tz: str | None, country_code: str | None) -> bool | None:
    """True when the browser's time zone belongs to a different country than the IP; None if unknown."""
    zone_country = tz_country(tz)
    if not zone_country or not country_code:
        return None
    return zone_country.upper() != country_code.upper()
