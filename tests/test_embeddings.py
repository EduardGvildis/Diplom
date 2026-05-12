"""Unit tests for utils/embeddings.py"""

import os
import sys
import tempfile

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from utils.embeddings import (
    parse_deepface_rep,
    load_embeddings,
    save_embeddings,
    validate_name,
)


# ── validate_name ─────────────────────────────────────────────────────────────

class TestValidateName:
    def test_normal_name(self):
        assert validate_name('John Doe') == 'John Doe'

    def test_strips_whitespace(self):
        assert validate_name('  Alice  ') == 'Alice'

    def test_unicode_letters(self):
        assert validate_name('Іванов Олег') == 'Іванов Олег'

    def test_hyphen_and_underscore(self):
        assert validate_name('Mary-Jane_2') == 'Mary-Jane_2'

    def test_empty_raises(self):
        with pytest.raises(ValueError, match='empty'):
            validate_name('')

    def test_whitespace_only_raises(self):
        with pytest.raises(ValueError, match='empty'):
            validate_name('   ')

    def test_path_traversal_raises(self):
        with pytest.raises(ValueError):
            validate_name('../../etc/passwd')

    def test_slash_raises(self):
        with pytest.raises(ValueError):
            validate_name('foo/bar')

    def test_backslash_raises(self):
        with pytest.raises(ValueError):
            validate_name('foo\\bar')

    def test_semicolon_raises(self):
        with pytest.raises(ValueError):
            validate_name('name; rm -rf /')

    def test_too_long_raises(self):
        with pytest.raises(ValueError):
            validate_name('a' * 101)

    def test_max_length_ok(self):
        assert len(validate_name('a' * 100)) == 100


# ── parse_deepface_rep ────────────────────────────────────────────────────────

class TestParseDeepfaceRep:
    def test_list_of_dicts(self):
        rep = [{'embedding': [1.0, 2.0, 3.0]}]
        result = parse_deepface_rep(rep)
        assert result is not None
        np.testing.assert_array_equal(result, [1.0, 2.0, 3.0])

    def test_dict_embedding_key(self):
        rep = {'embedding': [0.5, 0.6]}
        result = parse_deepface_rep(rep)
        assert result is not None
        assert len(result) == 2

    def test_dict_represent_key(self):
        rep = {'represent': [1.0, 2.0]}
        result = parse_deepface_rep(rep)
        assert result is not None

    def test_plain_list(self):
        rep = [1.0, 2.0, 3.0, 4.0]
        result = parse_deepface_rep(rep)
        assert result is not None
        assert len(result) == 4

    def test_none_returns_none(self):
        assert parse_deepface_rep(None) is None

    def test_empty_list_returns_none(self):
        assert parse_deepface_rep([]) is None

    def test_result_is_float32(self):
        rep = {'embedding': [1, 2, 3]}
        result = parse_deepface_rep(rep)
        assert result.dtype == np.float32

    def test_dict_no_known_key_returns_none(self):
        assert parse_deepface_rep({'unknown': [1, 2]}) is None


# ── save_embeddings / load_embeddings ────────────────────────────────────────

class TestSaveLoad:
    def _make_data(self):
        embs = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]], dtype='float32')
        names = ['Alice', 'Bob']
        return embs, names

    def test_roundtrip(self, tmp_path):
        path = str(tmp_path / 'test.npz')
        embs, names = self._make_data()
        assert save_embeddings(path, embs, names)
        e2, n2 = load_embeddings(path)
        assert list(n2) == names
        np.testing.assert_array_almost_equal(e2, embs)

    def test_load_nonexistent_returns_none(self, tmp_path):
        e, n = load_embeddings(str(tmp_path / 'nope.npz'))
        assert e is None
        assert n is None

    def test_save_creates_file(self, tmp_path):
        path = str(tmp_path / 'out.npz')
        embs, names = self._make_data()
        save_embeddings(path, embs, names)
        assert os.path.isfile(path)

    def test_names_stored_as_str(self, tmp_path):
        path = str(tmp_path / 'str.npz')
        embs, names = self._make_data()
        save_embeddings(path, embs, names)
        _, n2 = load_embeddings(path)
        assert all(isinstance(n, str) for n in n2)

    def test_unicode_names(self, tmp_path):
        path = str(tmp_path / 'unicode.npz')
        embs = np.array([[1.0, 2.0]], dtype='float32')
        names = ['Іванов Олег']
        save_embeddings(path, embs, names)
        _, n2 = load_embeddings(path)
        assert n2[0] == 'Іванов Олег'

    def test_atomic_write_no_tmp_file_left(self, tmp_path):
        path = str(tmp_path / 'atomic.npz')
        embs, names = self._make_data()
        save_embeddings(path, embs, names)
        assert not os.path.exists(path + '.tmp')
        assert not os.path.exists(path + '.tmp.npz')

    def test_shapes_preserved(self, tmp_path):
        path = str(tmp_path / 'shape.npz')
        embs = np.random.rand(10, 512).astype('float32')
        names = [f'person_{i}' for i in range(10)]
        save_embeddings(path, embs, names)
        e2, n2 = load_embeddings(path)
        assert e2.shape == (10, 512)
        assert len(n2) == 10
