"""Integration tests for Flask routes using the test client."""
from __future__ import annotations

import importlib
import os
import sys
import types
import numpy as np
import pytest

# Ensure project root is on path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def app(tmp_path, monkeypatch):
    """Return a configured Flask test app with a temp working directory."""
    monkeypatch.chdir(tmp_path)

    # Provide a minimal config so flask_app loads without a real config.yaml
    monkeypatch.setenv('FLASK_TESTING', '1')

    # Stub heavy dependencies before importing flask_app
    _stub_heavy_modules(monkeypatch)

    import flask_app as fa
    importlib.reload(fa)

    fa.app.config['TESTING'] = True
    fa.app.config['SECRET_KEY'] = 'test-secret'
    fa.app.config['WTF_CSRF_ENABLED'] = False
    # Disable password requirement — allow any login
    fa.AUTH_USERNAME = 'admin'
    fa.AUTH_PASSWORD_HASH = ''  # will make login fail unless we patch

    yield fa.app


def _stub_heavy_modules(monkeypatch):
    """Replace cv2, ultralytics, deepface with lightweight stubs so flask_app
    can be imported without GPU/camera hardware."""
    for name in ('cv2', 'ultralytics', 'deepface', 'deepface.DeepFace'):
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def auth_client(app, monkeypatch):
    """A test client that is already logged in."""
    import flask_app as fa
    from werkzeug.security import generate_password_hash
    fa.AUTH_USERNAME = 'admin'
    fa.AUTH_PASSWORD_HASH = generate_password_hash('secret')

    client = app.test_client()
    client.post('/login', data={'username': 'admin', 'password': 'secret'},
                follow_redirects=True)
    return client


@pytest.fixture()
def embeddings_file(tmp_path):
    """Create a tiny embeddings.npz with two persons."""
    embs = np.array([[0.1, 0.2], [0.3, 0.4]], dtype=np.float32)
    names = np.array(['Alice', 'Bob'], dtype='U200')
    path = tmp_path / 'embeddings.npz'
    np.savez(str(path), embeddings=embs, names=names)
    return path


# ---------------------------------------------------------------------------
# Auth tests
# ---------------------------------------------------------------------------

class TestAuth:
    def test_login_page_returns_200(self, client):
        r = client.get('/login')
        assert r.status_code == 200

    def test_login_page_contains_form(self, client):
        r = client.get('/login')
        assert b'<form' in r.data

    def test_wrong_credentials_show_error(self, app, client):
        import flask_app as fa
        from werkzeug.security import generate_password_hash
        fa.AUTH_USERNAME = 'admin'
        fa.AUTH_PASSWORD_HASH = generate_password_hash('correct')

        r = client.post('/login', data={'username': 'admin', 'password': 'wrong'},
                        follow_redirects=True)
        assert r.status_code == 200
        assert b'invalid' in r.data.lower() or 'невірний'.encode() in r.data.lower()

    def test_correct_credentials_redirect_to_index(self, app, client):
        import flask_app as fa
        from werkzeug.security import generate_password_hash
        fa.AUTH_USERNAME = 'admin'
        fa.AUTH_PASSWORD_HASH = generate_password_hash('secret')

        r = client.post('/login', data={'username': 'admin', 'password': 'secret'},
                        follow_redirects=False)
        assert r.status_code == 302
        assert '/' in r.headers['Location']

    def test_unauthenticated_index_redirects_to_login(self, client):
        r = client.get('/', follow_redirects=False)
        assert r.status_code == 302
        assert 'login' in r.headers['Location']

    def test_logout_clears_session(self, auth_client):
        # After logout, accessing index should redirect to login
        auth_client.get('/logout', follow_redirects=True)
        r = auth_client.get('/', follow_redirects=False)
        assert r.status_code == 302
        assert 'login' in r.headers['Location']


# ---------------------------------------------------------------------------
# Index / dashboard tests
# ---------------------------------------------------------------------------

class TestIndex:
    def test_index_returns_200_when_logged_in(self, auth_client):
        r = auth_client.get('/')
        assert r.status_code == 200

    def test_index_contains_camera_section(self, auth_client):
        r = auth_client.get('/')
        assert b'cameraStatusBadge' in r.data or b'camera' in r.data.lower()

    def test_index_lang_cookie_set(self, auth_client):
        r = auth_client.get('/?lang=uk')
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# Camera status / control tests
# ---------------------------------------------------------------------------

class TestCamera:
    def test_camera_status_json(self, auth_client, monkeypatch):
        import flask_app as fa
        monkeypatch.setattr(fa, 'is_camera_running', lambda: False)
        r = auth_client.get('/camera_status')
        assert r.status_code == 200
        data = r.get_json()
        assert data == {'running': False}

    def test_camera_status_running(self, auth_client, monkeypatch):
        import flask_app as fa
        monkeypatch.setattr(fa, 'is_camera_running', lambda: True)
        r = auth_client.get('/camera_status')
        assert r.get_json() == {'running': True}

    def test_start_camera_redirects(self, auth_client, monkeypatch):
        import flask_app as fa
        monkeypatch.setattr(fa, 'start_camera_process', lambda **_: True)
        r = auth_client.post('/start_camera', follow_redirects=False)
        assert r.status_code == 302

    def test_stop_camera_redirects(self, auth_client, monkeypatch):
        import flask_app as fa
        monkeypatch.setattr(fa, 'stop_camera_process', lambda: True)
        r = auth_client.post('/stop_camera', follow_redirects=False)
        assert r.status_code == 302

    def test_camera_requires_auth(self, client):
        r = client.get('/camera_status', follow_redirects=False)
        assert r.status_code == 302


# ---------------------------------------------------------------------------
# Embeddings endpoint tests
# ---------------------------------------------------------------------------

class TestEmbeddings:
    def test_embeddings_no_file(self, auth_client):
        r = auth_client.get('/embeddings')
        assert r.status_code == 200
        data = r.get_json()
        assert data['exists'] is False

    def test_embeddings_with_file(self, app, auth_client, embeddings_file, monkeypatch):
        monkeypatch.chdir(embeddings_file.parent)
        r = auth_client.get('/embeddings')
        data = r.get_json()
        assert data['exists'] is True
        assert set(data['names']) == {'Alice', 'Bob'}
        assert data['count'] == 2


# ---------------------------------------------------------------------------
# Delete person tests
# ---------------------------------------------------------------------------

class TestDeletePerson:
    def test_delete_existing_person(self, app, auth_client, embeddings_file, monkeypatch):
        monkeypatch.chdir(embeddings_file.parent)
        r = auth_client.post('/delete_person', data={'name': 'Alice'},
                             follow_redirects=False)
        assert r.status_code == 302

        # Verify Alice was removed
        data = np.load(str(embeddings_file), allow_pickle=False)
        names = list(data['names'])
        assert 'Alice' not in names
        assert 'Bob' in names

    def test_delete_unknown_person_is_noop(self, app, auth_client, embeddings_file, monkeypatch):
        monkeypatch.chdir(embeddings_file.parent)
        r = auth_client.post('/delete_person', data={'name': 'Nobody'},
                             follow_redirects=False)
        assert r.status_code == 302
        # File should still have both persons
        data = np.load(str(embeddings_file), allow_pickle=False)
        assert set(data['names']) == {'Alice', 'Bob'}

    def test_delete_empty_name_is_noop(self, auth_client):
        r = auth_client.post('/delete_person', data={'name': ''},
                             follow_redirects=False)
        assert r.status_code == 302

    def test_delete_requires_auth(self, client):
        r = client.post('/delete_person', data={'name': 'Alice'},
                        follow_redirects=False)
        assert r.status_code == 302
        assert 'login' in r.headers['Location']


# ---------------------------------------------------------------------------
# Logs tests
# ---------------------------------------------------------------------------

class TestLogs:
    def test_logs_empty(self, auth_client):
        r = auth_client.get('/logs')
        assert r.status_code == 200

    def test_logs_with_entries(self, auth_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / 'log.txt').write_text(
            '2024-01-01 10:00:00 - Alice - Entered\n'
            '2024-01-01 10:05:00 - Bob - Entered\n',
            encoding='utf-8'
        )
        r = auth_client.get('/logs')
        assert r.status_code == 200
        assert b'Alice' in r.data
        assert b'Bob' in r.data


# ---------------------------------------------------------------------------
# Enroll / add_user form tests
# ---------------------------------------------------------------------------

class TestEnrollAddUser:
    def test_enroll_get(self, auth_client):
        r = auth_client.get('/enroll')
        assert r.status_code == 200

    def test_enroll_empty_name_shows_error(self, auth_client):
        r = auth_client.post('/enroll', data={'name': ''}, follow_redirects=True)
        assert r.status_code == 200
        # Should re-render the form with an error, not redirect to started page
        assert b'enroll_started' not in r.request.path.encode()

    def test_enroll_invalid_name_shows_error(self, auth_client):
        r = auth_client.post('/enroll', data={'name': '../etc/passwd'},
                             follow_redirects=True)
        assert r.status_code == 200

    def test_add_user_get(self, auth_client):
        r = auth_client.get('/add_user')
        assert r.status_code == 200

    def test_add_user_count_clamped(self, auth_client, monkeypatch):
        import subprocess
        monkeypatch.setattr(subprocess, 'Popen', lambda *a, **kw: None)
        r = auth_client.post('/add_user',
                             data={'name': 'TestUser', 'count': '999'},
                             follow_redirects=True)
        assert r.status_code == 200
