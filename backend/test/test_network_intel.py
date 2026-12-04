"""VPN / hosting network labels and the browser time-zone check on security events."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core import geoip, network_intel
from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.registry import import_all_models
from backend.app.models.security_event import SecurityEvent
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token, hash_password

OWNER = 'owner@baalebos.example'
CANDIDATE = 'candidate@baalebos.example'
# Lookups use fake local readers: nothing leaves the test.
NETWORKS = {
    '45.10.0.7': (60068, 'Datacamp Limited'),
    '102.89.0.9': (29465, 'MTN NIGERIA Communication limited'),
    '105.112.0.4': (36873, 'Airtel Networks Limited Broadband'),
}
COUNTRIES = {'45.10.0.7': ('FR', 'France', 'Paris'), '102.89.0.9': ('NG', 'Nigeria', 'Lagos'),
             '105.112.0.4': ('NG', 'Nigeria', 'Abuja')}


def fake_asn_reader():
    def asn(ip):
        if ip not in NETWORKS:
            raise ValueError('not found')
        number, org = NETWORKS[ip]
        return SimpleNamespace(autonomous_system_number=number, autonomous_system_organization=org)
    return SimpleNamespace(asn=asn)


def fake_city_reader():
    def city(ip):
        code, country, name = COUNTRIES[ip]
        return SimpleNamespace(country=SimpleNamespace(iso_code=code, name=country), city=SimpleNamespace(name=name),
                               subdivisions=None)
    return SimpleNamespace(city=city)


@pytest.fixture(autouse=True)
def readers(monkeypatch):
    network_intel.describe.cache_clear()
    monkeypatch.setattr(network_intel, '_reader', fake_asn_reader)
    monkeypatch.setattr(geoip, '_reader', fake_city_reader)
    yield
    network_intel.describe.cache_clear()


@pytest.fixture
def db(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.add_all([
        User(email=OWNER, full_name='Owner', hashed_password=hash_password('owner-password'),
             is_admin=True, role='super_admin', is_verified=True),
        User(email=CANDIDATE, full_name='Candidate', hashed_password=hash_password('candidate-password'),
             is_verified=True, last_login_ip='45.10.0.7', last_login_location='Paris, France'),
    ])
    session.commit()
    app.dependency_overrides[get_db] = lambda: session
    monkeypatch.setattr(security_events, '_session', Session)
    yield session
    app.dependency_overrides.clear()
    session.close()
    engine.dispose()


def owner_headers():
    return {'Authorization': 'Bearer ' + create_access_token({'sub': OWNER})}


def add_event(db, ip, event='login.success', email=CANDIDATE, tz=None):
    code, country, city = COUNTRIES[ip]
    db.add(SecurityEvent(event=event, email=email, ip=ip, country_code=code, country=country, city=city,
                         details={'tz': tz} if tz else None))
    db.commit()


def test_network_types_from_known_networks_and_owner_names():
    assert network_intel.classify(60068, 'Datacamp Limited') == 'hosting'
    assert network_intel.classify(64500, 'Example Hosting Services') == 'hosting'
    assert network_intel.classify(64501, 'Example VPN Exit') == 'hosting'
    assert network_intel.classify(29465, 'MTN NIGERIA Communication limited') == 'mobile'
    assert network_intel.classify(64502, 'Example Fiber Broadband') == 'isp'
    assert network_intel.classify(16591, 'GOOGLE-FIBER') == 'isp'   # a home ISP, not Google Cloud
    assert network_intel.classify(None, None) is None
    info = network_intel.describe('45.10.0.7')
    assert info == {'asn': 60068, 'org': 'Datacamp Limited', 'type': 'hosting', 'label': 'VPN or hosting'}
    assert network_intel.describe('10.1.2.3') is None and network_intel.describe('nonsense') is None


def test_time_zone_is_compared_with_the_ip_country():
    assert network_intel.tz_country('Africa/Lagos') == 'NG'
    assert network_intel.tz_mismatch('Africa/Lagos', 'FR') is True
    assert network_intel.tz_mismatch('Europe/Paris', 'FR') is False
    assert network_intel.tz_mismatch('Not/AZone', 'FR') is None
    assert network_intel.clean_timezone('Africa/Lagos') == 'Africa/Lagos'
    assert network_intel.clean_timezone('<script>') is None and network_intel.clean_timezone('x' * 80) is None


def test_sign_in_records_the_browser_time_zone_only_when_valid(db):
    client = TestClient(app)
    client.post('/api/v1/auth/login', json={'email': CANDIDATE, 'password': 'candidate-password'},
                headers={'X-Client-Timezone': 'Africa/Lagos'})
    client.post('/api/v1/auth/login', json={'email': CANDIDATE, 'password': 'candidate-password'},
                headers={'X-Client-Timezone': "Robert'); DROP TABLE"})
    db.expire_all()
    rows = db.query(SecurityEvent).filter(SecurityEvent.event == 'login.success').order_by(SecurityEvent.id).all()
    assert rows[0].details['tz'] == 'Africa/Lagos'
    assert not (rows[1].details or {}).get('tz')


def test_event_log_marks_vpn_networks_and_time_zone_mismatch_and_filters_them(db):
    add_event(db, '45.10.0.7', tz='Africa/Lagos')      # VPN exit in Paris, browser in Lagos
    add_event(db, '102.89.0.9', tz='Africa/Lagos')       # mobile network in Nigeria
    client = TestClient(app)
    events = client.get('/api/v1/admin/security/events', headers=owner_headers()).json()['events']
    vpn = next(e for e in events if e['ip'] == '45.10.0.7')
    mobile = next(e for e in events if e['ip'] == '102.89.0.9')
    assert vpn['network']['type'] == 'hosting' and vpn['timezone_mismatch'] is True
    assert mobile['network']['type'] == 'mobile' and mobile['timezone_mismatch'] is False
    only_vpn = client.get('/api/v1/admin/security/events', params={'network': 'hosting'}, headers=owner_headers()).json()
    assert {e['ip'] for e in only_vpn['events']} == {'45.10.0.7'}
    assert client.get('/api/v1/admin/security/events', params={'network': 'other'}, headers=owner_headers()).status_code == 422


def test_ip_review_summary_csv_and_user_list_show_the_network(db):
    add_event(db, '45.10.0.7', event='signup', tz='Africa/Lagos')
    add_event(db, '45.10.0.7', tz='Europe/Paris')
    client = TestClient(app)
    review = client.get('/api/v1/admin/security/ips/45.10.0.7', headers=owner_headers()).json()
    assert review['network']['org'] == 'Datacamp Limited'
    assert {t['timezone']: t['mismatch'] for t in review['timezones']} == {'Africa/Lagos': True, 'Europe/Paris': False}
    summary = client.get('/api/v1/admin/security/summary', headers=owner_headers()).json()
    assert summary['hosting_sign_ups'] == 1 and summary['hosting_sign_ins'] == 1
    csv_text = client.get('/api/v1/admin/security/events.csv', headers=owner_headers()).text
    assert 'network_type' in csv_text.splitlines()[0] and 'VPN or hosting' in csv_text and 'Datacamp Limited' in csv_text
    users = client.get('/api/v1/admin/accounts', headers=owner_headers()).json()['items']
    assert next(u for u in users if u['email'] == CANDIDATE)['last_login_network'] == 'hosting'
