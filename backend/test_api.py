from fastapi.testclient import TestClient
import main

def test_health():
    c=TestClient(main.app)
    r=c.get('/health')
    assert r.status_code==200 and r.json()['ok'] is True

def test_config():
    c=TestClient(main.app)
    d=c.get('/config').json()
    assert d['auto_lock_minutes']==10
