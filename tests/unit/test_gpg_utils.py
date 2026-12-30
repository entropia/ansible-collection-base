from __future__ import absolute_import, division, print_function

from types import SimpleNamespace

from ansible_collections.entropia.base.plugins.module_utils import gpg_utils


class MockGPG:
    SUBKEYS = {"subkey1a": "key1", "subkey1b": "key1", "subkey2": "key2"}

    def __init__(self, **kwargs):
        pass

    def get_recipients(self, message):
        return list(self.SUBKEYS)

    def list_keys(self, keys):
        return SimpleNamespace(fingerprints=[self.SUBKEYS[keys]])


def test_recipients_with_multiple_subkeys_are_listed_once(monkeypatch, tmp_path):
    monkeypatch.setattr(gpg_utils.gnupg, "GPG", MockGPG)
    (tmp_path / "secret.gpg").touch()
    store = gpg_utils.SecretStore(password_store_path=tmp_path)

    assert store.get_recipients_from_encrypted_file("secret") == ["key1", "key2"]
