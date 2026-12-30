from __future__ import absolute_import, division, print_function

import pytest
from git import Repo

from ansible_collections.entropia.base.plugins.module_utils import store_repo
from ansible_collections.entropia.base.plugins.module_utils.store_repo import (
    StoreRepo,
    StoreRepoError,
    default_store_path,
)


def commit(repo, name, content):
    (repo.path / name).write_text(content)
    repo.repo.index.add(name)
    repo.repo.index.commit(name)


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")


@pytest.fixture
def store(tmp_path):
    """Returns a function opening one of several clones of the same store"""
    remote = Repo.init(tmp_path / "remote.git", bare=True, initial_branch="main")
    seed = Repo.init(tmp_path / "seed", initial_branch="main")
    seed.index.commit("seed")
    seed.git.push(remote.git_dir, "main")

    def open_store(name):
        repo = StoreRepo(remote.git_dir, tmp_path / name)
        # Let the test use several clones at once
        repo._lock.release()
        return repo

    return open_store


@pytest.mark.parametrize(
    "url",
    [
        "git@example.com:some/repo.git",
        "ssh://git@example.com:22/some/repo.git",
        "https://example.com/some/repo",
    ],
)
def test_default_path_ignores_protocol(monkeypatch, tmp_path, url):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert (
        default_store_path(url)
        == store_repo.user_data_path("entropia-secretstore") / "example.com/some/repo"
    )


def test_changes_reach_other_clones(store):
    b = store("b")
    a = store("a")
    commit(a, "secret", "1")
    a.push()
    assert not (b.path / "secret").exists()
    assert (store("b").path / "secret").read_text() == "1"


def test_local_commits_are_rebased(store):
    a, b = store("a"), store("b")
    commit(a, "secret-a", "1")
    a.push()
    commit(b, "secret-b", "2")
    b = store("b")
    assert (b.path / "secret-a").exists()
    assert (b.path / "secret-b").exists()


def test_conflicts_leave_the_clone_alone(store):
    a, b = store("a"), store("b")
    commit(a, "secret", "1")
    a.push()
    commit(b, "secret", "2")
    head = b.repo.head.commit
    with pytest.raises(StoreRepoError):
        store("b")
    assert b.repo.head.commit == head
    assert (b.path / "secret").read_text() == "2"


def test_rejected_changes_are_dropped(store):
    a, b = store("a"), store("b")
    commit(a, "secret", "1")
    a.push()
    commit(b, "secret", "2")
    with pytest.raises(StoreRepoError):
        b.push()
    assert not (b.path / "secret").exists()
    assert (store("b").path / "secret").read_text() == "1"


def test_uncommitted_changes_are_an_error(store):
    a = store("a")
    (a.path / "secret").write_text("1")
    with pytest.raises(StoreRepoError):
        store("a")


def test_unreachable_remote_is_read_only(store, tmp_path):
    store("a")
    (tmp_path / "remote.git").rename(tmp_path / "gone.git")
    a = store("a")
    assert a.fetch_error
    with pytest.raises(StoreRepoError):
        a.ensure_current()
