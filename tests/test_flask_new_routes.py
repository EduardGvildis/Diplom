"""Tests for new routes: /settings, /change_password, /login/verify,
/analytics, /analytics/data, /logs/export."""
from __future__ import annotations

import importlib
import os
import sys
import types
import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


# ── Fixtures (same pattern as test_flask_routes.py) ──────────────────────────

def _stub_heavy_modules(monkeypatch):
    for name in ('cv2', 'ultralytics', 'deepface', 'deepface.DeepFace'):
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('FLASK_TESTING', '1')
    _stub_heavy_modules(monkeypatch)

    import flask_app as fa
    importlib.reload(fa)

    fa.app.config['TESTING'] = True
    fa.app.config['SECRET_KEY'] = 'test-secret'
    yield fa.app


@pytest.fixture()
def auth_client(app, monkeypatch):
    import flask_app as fa
    from werkzeug.security import generate_password_hash
    fa.AUTH_USERNAME = 'admin'
    fa.AUTH_PASSWORD_HASH = generate_password_hash('secret')

    client = app.test_client()
    client.post('/login', data={'username': 'admin', 'password': 'secret'},
                follow_redirects=True)
    return client


@pytest.fixture()
def log_file(tmp_path):
    content = (
        '2024-03-01 09:00:00 - Alice - Entered\n'
        '2024-03-01 09:15:00 - Bob - Entered\n'
        '2024-03-01 09:30:00 - Alice - Left\n'
        '2024-03-02 10:00:00 - Alice - Entered\n'
    )
    p = tmp_path / 'log.txt'
    p.write_text(content, encoding='utf-8')
    return p


# ── /settings ────────────────────────────────────────────────────────────────

class TestSettings:
    def test_get_returns_200(self, auth_client):
        r = auth_client.get('/settings')
        assert r.status_code == 200

    def test_contains_camera_form(self, auth_client):
        r = auth_client.get('/settings')
        assert b'form' in r.data

    def test_post_saves_settings(self, app, monkeypatch):
        import flask_app as fa
        saved = {}
        monkeypatch.setattr(fa, '_save_cfg', lambda cfg: saved.update(cfg) or True)
        monkeypatch.setattr(fa, '_load_cfg', lambda: {
            'camera': {'index': 0, 'width': 640, 'height': 360, 'fps': 30, 'codec': 'AUTO'}
        })
        from werkzeug.security import generate_password_hash
        fa.AUTH_PASSWORD_HASH = generate_password_hash('secret')
        client = app.test_client()
        client.post('/login', data={'username': 'admin', 'password': 'secret'},
                    follow_redirects=True)
        r = client.post('/settings', data={
            'index': '1', 'width': '1280', 'height': '720',
            'fps': '30', 'codec': 'MJPG',
        }, follow_redirects=True)
        assert r.status_code == 200
        assert saved.get('camera', {}).get('codec') == 'MJPG'

    def test_invalid_codec_ignored(self, app, monkeypatch):
        import flask_app as fa
        saved = {}
        monkeypatch.setattr(fa, '_save_cfg', lambda cfg: saved.update(cfg) or True)
        monkeypatch.setattr(fa, '_load_cfg', lambda: {
            'camera': {'index': 0, 'width': 640, 'height': 360, 'fps': 30, 'codec': 'AUTO'}
        })
        from werkzeug.security import generate_password_hash
        fa.AUTH_PASSWORD_HASH = generate_password_hash('secret')
        client = app.test_client()
        client.post('/login', data={'username': 'admin', 'password': 'secret'},
                    follow_redirects=True)
        r = client.post('/settings', data={
            'index': '0', 'width': '640', 'height': '360',
            'fps': '30', 'codec': 'BADCODEC',
        }, follow_redirects=True)
        assert r.status_code == 200
        assert saved.get('camera', {}).get('codec') == 'AUTO'

    def test_requires_auth(self, app):
        r = app.test_client().get('/settings', follow_redirects=False)
        assert r.status_code == 302
        assert 'login' in r.headers['Location']


# ── /change_password ─────────────────────────────────────────────────────────

class TestChangePassword:
    def test_wrong_current_password(self, auth_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / 'config.yaml').write_text('auth:\n  username: admin\n  password_hash: ""\n',
                                               encoding='utf-8')
        r = auth_client.post('/change_password', data={
            'current_password': 'wrongpass',
            'new_password': 'newpassword123',
            'confirm_password': 'newpassword123',
        }, follow_redirects=True)
        assert r.status_code == 200
        assert 'невірний' in r.data.decode('utf-8').lower() or 'incorrect' in r.data.decode().lower()

    def test_password_mismatch(self, auth_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / 'config.yaml').write_text('auth:\n  username: admin\n  password_hash: ""\n',
                                               encoding='utf-8')
        r = auth_client.post('/change_password', data={
            'current_password': 'secret',
            'new_password': 'newpassword1',
            'confirm_password': 'newpassword2',
        }, follow_redirects=True)
        assert r.status_code == 200
        body = r.data.decode('utf-8').lower()
        assert 'match' in body or 'збіга' in body

    def test_password_too_short(self, auth_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / 'config.yaml').write_text('auth:\n  username: admin\n  password_hash: ""\n',
                                               encoding='utf-8')
        r = auth_client.post('/change_password', data={
            'current_password': 'secret',
            'new_password': 'abc',
            'confirm_password': 'abc',
        }, follow_redirects=True)
        assert r.status_code == 200
        assert b'8' in r.data

    def test_successful_change(self, app, tmp_path, monkeypatch):
        import flask_app as fa
        from werkzeug.security import generate_password_hash, check_password_hash

        fa.AUTH_PASSWORD_HASH = generate_password_hash('secret')

        saved_cfg = {}

        def fake_save(cfg):
            saved_cfg.update(cfg)
            return True

        monkeypatch.setattr(fa, '_save_cfg', fake_save)
        monkeypatch.setattr(fa, '_load_cfg', lambda: {
            'auth': {'username': 'admin', 'password_hash': fa.AUTH_PASSWORD_HASH}
        })

        client = app.test_client()
        client.post('/login', data={'username': 'admin', 'password': 'secret'},
                    follow_redirects=True)
        r = client.post('/change_password', data={
            'current_password': 'secret',
            'new_password': 'newsecure123',
            'confirm_password': 'newsecure123',
        }, follow_redirects=True)
        assert r.status_code == 200
        new_hash = saved_cfg.get('auth', {}).get('password_hash', '')
        assert new_hash and check_password_hash(new_hash, 'newsecure123')

    def test_requires_auth(self, app):
        r = app.test_client().post('/change_password', data={
            'current_password': 'x', 'new_password': 'y', 'confirm_password': 'y',
        }, follow_redirects=False)
        assert r.status_code == 302


# ── /login/verify (2FA) ───────────────────────────────────────────────────────

class TestLoginVerify:
    def test_redirects_without_pending_session(self, app):
        r = app.test_client().get('/login/verify', follow_redirects=False)
        assert r.status_code == 302
        assert 'login' in r.headers['Location']

    def test_shows_form_with_pending_session(self, app):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess['awaiting_2fa'] = True
        r = client.get('/login/verify')
        assert r.status_code == 200
        assert b'code' in r.data.lower() or b'form' in r.data

    def test_wrong_totp_code_shows_error(self, app, monkeypatch):
        import flask_app as fa
        import pyotp
        secret = pyotp.random_base32()
        fa.TOTP_SECRET = secret
        fa.TOTP_ENABLED = True

        client = app.test_client()
        with client.session_transaction() as sess:
            sess['awaiting_2fa'] = True
        r = client.post('/login/verify', data={'code': '000000'},
                        follow_redirects=True)
        assert r.status_code == 200
        assert 'invalid' in r.data.decode().lower() or 'невірний' in r.data.decode('utf-8').lower()

    def test_correct_totp_code_logs_in(self, app, monkeypatch):
        import flask_app as fa
        import pyotp
        secret = pyotp.random_base32()
        fa.TOTP_SECRET = secret
        fa.TOTP_ENABLED = True

        client = app.test_client()
        with client.session_transaction() as sess:
            sess['awaiting_2fa'] = True
            sess['2fa_next'] = '/'

        valid_code = pyotp.TOTP(secret).now()
        r = client.post('/login/verify', data={'code': valid_code},
                        follow_redirects=False)
        assert r.status_code == 302

        with client.session_transaction() as sess:
            assert sess.get('logged_in') is True
            assert 'awaiting_2fa' not in sess


# ── /analytics & /analytics/data ─────────────────────────────────────────────

class TestAnalytics:
    def test_analytics_page_returns_200(self, auth_client):
        r = auth_client.get('/analytics')
        assert r.status_code == 200

    def test_analytics_data_empty_log(self, auth_client):
        r = auth_client.get('/analytics/data')
        assert r.status_code == 200
        data = r.get_json()
        assert data['total'] == 0
        assert data['unique_persons'] == 0

    def test_analytics_data_with_log(self, auth_client, log_file, monkeypatch):
        monkeypatch.chdir(log_file.parent)
        r = auth_client.get('/analytics/data')
        data = r.get_json()
        assert data['total'] == 4
        assert data['unique_persons'] == 2
        assert data['most_frequent'] == 'Alice'
        assert 'Alice' in data['per_person']
        assert 'Bob' in data['per_person']

    def test_analytics_per_day_has_30_entries(self, auth_client):
        r = auth_client.get('/analytics/data')
        data = r.get_json()
        assert len(data['per_day']) == 30

    def test_analytics_requires_auth(self, app):
        r = app.test_client().get('/analytics', follow_redirects=False)
        assert r.status_code == 302

    def test_analytics_data_requires_auth(self, app):
        r = app.test_client().get('/analytics/data', follow_redirects=False)
        assert r.status_code == 302


# ── /logs/export ─────────────────────────────────────────────────────────────

class TestLogsExport:
    def test_export_csv_empty(self, auth_client):
        r = auth_client.get('/logs/export?format=csv')
        assert r.status_code == 200
        assert b'timestamp' in r.data
        assert 'csv' in r.headers['Content-Type']

    def test_export_csv_with_data(self, auth_client, log_file, monkeypatch):
        monkeypatch.chdir(log_file.parent)
        r = auth_client.get('/logs/export?format=csv')
        assert r.status_code == 200
        text = r.data.decode('utf-8')
        assert 'Alice' in text
        assert 'Bob' in text
        assert 'timestamp,name,event' in text

    def test_export_txt_with_data(self, auth_client, log_file, monkeypatch):
        monkeypatch.chdir(log_file.parent)
        r = auth_client.get('/logs/export?format=txt')
        assert r.status_code == 200
        assert b'Alice' in r.data
        assert 'text/plain' in r.headers['Content-Type']

    def test_export_csv_filename_header(self, auth_client):
        r = auth_client.get('/logs/export?format=csv')
        assert 'log.csv' in r.headers.get('Content-Disposition', '')

    def test_export_txt_filename_header(self, auth_client):
        r = auth_client.get('/logs/export?format=txt')
        assert 'log.txt' in r.headers.get('Content-Disposition', '')

    def test_export_requires_auth(self, app):
        r = app.test_client().get('/logs/export', follow_redirects=False)
        assert r.status_code == 302
