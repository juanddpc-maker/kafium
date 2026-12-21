from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import REPO_ROOT
from app.core.migrations import MigrationError, checksum_of, discover, status_from_applied


def test_repository_migrations_are_well_formed() -> None:
    files = discover(REPO_ROOT / "supabase" / "migrations")
    assert [f.filename for f in files][:3] == [
        "0001_schemas_and_grants.sql",
        "0002_context_functions.sql",
        "0003_tenancy_core.sql",
    ]


def test_bad_name_and_duplicate_number(tmp_path: Path) -> None:
    (tmp_path / "0001_ok.sql").write_text("SELECT 1;")
    (tmp_path / "2_bad.sql").write_text("SELECT 1;")
    with pytest.raises(MigrationError, match="Bad migration filename"):
        discover(tmp_path)
    (tmp_path / "2_bad.sql").unlink()
    (tmp_path / "0001_dup.sql").write_text("SELECT 1;")
    with pytest.raises(MigrationError, match="Duplicate migration number"):
        discover(tmp_path)


def test_crlf_and_lf_have_the_same_checksum(tmp_path: Path) -> None:
    a, b = tmp_path / "a.sql", tmp_path / "b.sql"
    a.write_bytes(b"SELECT 1;\nSELECT 2;\n")
    b.write_bytes(b"SELECT 1;\r\nSELECT 2;\r\n")
    assert checksum_of(a) == checksum_of(b)


def test_status_detects_edits_missing_files_and_pending(tmp_path: Path) -> None:
    (tmp_path / "0001_a.sql").write_text("SELECT 1;")
    (tmp_path / "0002_b.sql").write_text("SELECT 2;")
    files = discover(tmp_path)
    st = status_from_applied(files, {"0001_a.sql": files[0].checksum})
    assert st.pending == ["0002_b.sql"] and not st.is_current
    with pytest.raises(MigrationError, match="checksum mismatch"):
        status_from_applied(files, {"0001_a.sql": "deadbeef"})
    with pytest.raises(MigrationError, match="missing on disk"):
        status_from_applied(files, {"0000_gone.sql": "x"})
