import os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.local')
import django
django.setup()

import urllib.request, json
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token

User = get_user_model()
u = User.objects.filter(email='admin@gmail.com').first()
token, _ = Token.objects.get_or_create(user=u)
base = 'http://localhost:5000'

def test(path):
    req = urllib.request.Request(base + path, headers={'Authorization': 'Token ' + token.key})
    try:
        resp = urllib.request.urlopen(req, timeout=15)
        data = json.loads(resp.read().decode())
        if isinstance(data, dict):
            if 'data' in data and isinstance(data['data'], list) and len(data['data']) > 0:
                return f'200 OK - keys: {list(data["data"][0].keys())[:10]}'
            elif 'data' in data:
                return f'200 OK'
            return f'200 OK'
        return f'200 OK - list len={len(data)}'
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:200]
        return f'{e.code} ERROR'
    except Exception as e:
        return f'EXCEPTION: {e}'

print('=== ALL ENDPOINTS ===')
tests = [
    ('stock-movement', '/api/stock-movement?outlet=Northstar+Hub&startDate=2026-01-01&endDate=2026-12-31'),
    ('area-stock-movement (no params)', '/api/area-stock-movement'),
    ('area-stock-movement (ALL)', '/api/area-stock-movement?areaType=ALL&areaValue=ALL&startDate=2026-01-01&endDate=2026-12-31'),
    ('financial-movement', '/api/financial-movement?startDate=2026-01-01&endDate=2026-12-31'),
    ('area-financial-movement', '/api/area-financial-movement?startDate=2026-01-01&endDate=2026-12-31&areaType=Zone&areaValue=North'),
    ('area-options', '/api/area-options'),
    ('get-outlets', '/get-outlets'),
    ('outlet-stock', '/outlet-stock'),
    ('products', '/products'),
    ('categories', '/categories'),
    ('brands', '/brands'),
    ('targets', '/targets'),
    ('categoryTargets', '/categoryTargets'),
    ('brandTargets', '/brandTargets'),
    ('tdda', '/tdda'),
    ('tdda/users', '/tdda/users'),
    ('tdda/admin-report', '/tdda/admin-report'),
    ('detailed-stock-transactions', '/detailed-stock-transactions'),
    ('getAllUser', '/getAllUser'),
    ('pricelevels', '/api/pricelevels'),
]
for name, path in tests:
    print(f'  {name}: {test(path)}')
