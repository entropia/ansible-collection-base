#!/usr/bin/env python
# -*- coding: utf-8 -*-

# GNU Affero General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/agpl-3.0.txt)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import hashlib
from pathlib import Path
from urllib.parse import urlsplit

try:
    from filelock import FileLock
except ImportError as imp_exc:
    FILELOCK_IMPORT_ERROR = imp_exc
else:
    FILELOCK_IMPORT_ERROR = None

try:
    from git import GitCommandError, Repo
except ImportError as imp_exc:
    GIT_IMPORT_ERROR = imp_exc
else:
    GIT_IMPORT_ERROR = None

try:
    from platformdirs import user_data_path
except ImportError as imp_exc:
    PLATFORMDIRS_IMPORT_ERROR = imp_exc
else:
    PLATFORMDIRS_IMPORT_ERROR = None


def check_store_repo_import_errors():
    errors = {
        "filelock": FILELOCK_IMPORT_ERROR,
        "GitPython": GIT_IMPORT_ERROR,
        "platformdirs": PLATFORMDIRS_IMPORT_ERROR,
    }
    return {lib: error for lib, error in errors.items() if error}


class StoreRepoError(Exception):
    pass


def default_store_path(url: str) -> Path:
    """Path in the user's data directory, the same for all URLs of a repo"""
    if "://" not in url and ":" in url:
        # scp-like, git@example.com:some/repo.git
        url = "ssh://" + url.replace(":", "/", 1)
    parsed = urlsplit(url)
    return (
        user_data_path("entropia-secretstore")
        / (parsed.hostname or "")
        / parsed.path.strip("/").removesuffix(".git")
    )


class StoreRepo:
    """Clone of a password store that never keeps changes its remote rejected"""

    def __init__(self, url: str, path: str = None):
        self.path = Path(path).expanduser() if path else default_store_path(url)
        self.fetch_error = None
        # Held until the process exits, so that nobody else changes the store
        # between fetching and pushing
        self._lock = FileLock(
            (Path("/tmp/") / hashlib.md5(url.encode()).hexdigest()).as_posix()
        )
        self._lock.acquire()

        try:
            if self.path.exists():
                self.repo = Repo(self.path)
                if self.repo.is_dirty(untracked_files=True):
                    raise StoreRepoError(f"{self.path} has uncommitted changes")
                self._update()
            else:
                self.repo = Repo.clone_from(url, self.path)
        except GitCommandError as e:
            raise StoreRepoError(f"Can not update {self.path}: {e.stderr}")
        self._synced_head = self.repo.head.commit

    def _update(self):
        try:
            self.repo.git.fetch()
        except GitCommandError as e:
            self.fetch_error = e.stderr.strip()
            return
        if self.repo.git.rev_list("HEAD..@{upstream}"):
            try:
                self.repo.git.rebase("@{upstream}")
            except GitCommandError:
                self.repo.git.rebase("--abort", with_exceptions=False)
                raise

    def ensure_current(self):
        if self.fetch_error:
            raise StoreRepoError(
                f"Can not change secrets without fetching the store: {self.fetch_error}"
            )

    def push(self):
        if self.repo.head.commit == self._synced_head:
            return
        try:
            self.repo.git.push("origin", "HEAD")
        except GitCommandError as e:
            self.repo.git.reset("--hard", self._synced_head)
            raise StoreRepoError(
                f"Dropped the changes to {self.path}, can not push them: {e.stderr}"
            )
