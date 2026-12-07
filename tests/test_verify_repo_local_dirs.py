#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The repository gate must ignore local-only dirs (node_modules, venvs, caches).

Installing the optional web runner (`npm install`) or running pytest creates thousands of
third-party / cache files that are git-ignored and never published. The gate used to scan
them for BOM/CRLF/privacy and failed on files the repo does not own.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("verify_repo", REPO_ROOT / "source-notes" / "verify_repo.py")
verify_repo = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(verify_repo)


class TestGateSkipsLocalOnlyDirs(unittest.TestCase):
    def test_iter_text_files_skips_installed_and_cache_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owned = root / "tools" / "a.mjs"
            owned.parent.mkdir(parents=True)
            owned.write_bytes(b"export const a = 1;\n")
            for local in ("node_modules/playwright/index.js", ".venv/lib/x.py", ".pytest_cache/README.md"):
                p = root / local
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"crlf\r\nfile\r\n")
            original = verify_repo.ROOT
            verify_repo.ROOT = root
            try:
                seen = {p.relative_to(root).as_posix() for p in verify_repo.iter_text_files()}
                errors: list = []
                verify_repo.check_encoding(errors)
            finally:
                verify_repo.ROOT = original
        self.assertEqual(seen, {"tools/a.mjs"})
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
