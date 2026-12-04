"""Static checks of migrations/dt_guided_self_repair.sql (tech 9)."""

import re
from pathlib import Path

import pytest

SQL = (Path(__file__).resolve().parent.parent / "migrations" / "dt_guided_self_repair.sql").read_text(encoding="utf-8")
CODE = "\n".join(line.split("--", 1)[0] for line in SQL.splitlines())
TABLES = ("dt_repair_session", "dt_repair_item", "dt_repair_event")


@pytest.mark.parametrize("table", TABLES)
def test_rls_and_revoke(table):
    assert f"CREATE TABLE IF NOT EXISTS public.{table}" in CODE
    assert re.search(rf"ALTER TABLE public\.{table}\s+ENABLE ROW LEVEL SECURITY;", CODE)
    assert re.search(rf"REVOKE ALL ON public\.{table}\s+FROM PUBLIC, anon, authenticated;", CODE)
    assert f"COMMENT ON TABLE public.{table}" in CODE


def test_no_forbidden_statements():
    upper = CODE.upper().replace("ON DELETE CASCADE", "")
    for word in ("DROP ", "DELETE ", "TRUNCATE", "GRANT ", "ALTER COLUMN", "ADD COLUMN", "UPDATE "):
        assert word not in upper, word
    for m in re.finditer(r"ALTER TABLE public\.(\w+)", CODE):
        assert m.group(1) in TABLES
    assert "CREATE TABLE public." not in CODE and "CREATE INDEX idx" not in CODE  # idempotent forms only


@pytest.mark.parametrize("values", [
    ("self_repaired", "repaired_alternative", "answer_shown", "shown_directly", "disputed", "skipped",
     "unsure_revised", "unsure_dismissed", "unsure_skipped"),
    ("asked", "auto_cap", "grader_failed", "budget", "direct"),
    ("none", "due", "resolved", "retired", "expired", "disputed"),
    ("step_opened", "hint_shown", "revision_checked", "answer_shown", "disputed", "kept", "skipped",
     "episode_closed"),
    ("fixed", "no_issue_found", "still_flagged", "error"),
    ("grader_span", "template", "taxonomy_gloss", "type_neutral"),
    ("open", "finished", "bypassed", "abandoned"),
    ("repair", "unsure", "direct"),
    ("repair_pass", "daily_practice"),
])
def test_enums_in_checks(values):
    for v in values:
        assert f"'{v}'" in CODE, v


def test_unique_check_index_and_size_header():
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_dt_repair_event_check" in CODE
    assert "submission_id    bigint NOT NULL UNIQUE" in CODE
    assert "SIZE" in SQL and "RETENTION" in SQL and "VERIFY" in SQL


# --- migrations/dt_repair_drill_event.sql (+ rollback): widen the kind CHECK (tasks TASK-1317) ---

_MIG = Path(__file__).resolve().parent.parent / "migrations"
DRILL_FILES = {"forward": _MIG / "dt_repair_drill_event.sql", "rollback": _MIG / "dt_repair_drill_event_rollback.sql"}
KINDS_EIGHT = ("step_opened", "hint_shown", "revision_checked", "answer_shown", "disputed", "kept", "skipped",
               "episode_closed")
KINDS_NINE = KINDS_EIGHT + ("drill_finished",)
CONSTRAINT = "dt_repair_event_kind_check"


def _drill_code(which):
    text = DRILL_FILES[which].read_text(encoding="utf-8")
    return "\n".join(line.split("--", 1)[0] for line in text.splitlines())


def _statements(code):
    return [s.strip() for s in code.split(";") if s.strip()]


def _check_kinds(code):
    m = re.search(r"CHECK\s*\(\s*kind\s+IN\s*\(([^)]*)\)\s*\)", code)
    assert m, "no CHECK (kind IN (...)) found"
    return re.findall(r"'([^']+)'", m.group(1))


def test_drill_migration_files_exist():
    for path in DRILL_FILES.values():
        assert path.is_file(), path


def test_drill_forward_has_nine_kinds():
    assert _check_kinds(_drill_code("forward")) == list(KINDS_NINE)


def test_drill_rollback_has_eight_kinds():
    kinds = _check_kinds(_drill_code("rollback"))
    assert kinds == list(KINDS_EIGHT)
    assert "drill_finished" not in kinds


@pytest.mark.parametrize("which", ["forward", "rollback"])
def test_drill_constraint_name_matches_original_and_is_guarded(which):
    # the original inline CHECK is unnamed, so PostgreSQL named it <table>_<column>_check
    code = _drill_code(which)
    assert f"DROP CONSTRAINT IF EXISTS {CONSTRAINT}" in code  # second run is harmless
    assert f"ADD CONSTRAINT {CONSTRAINT}" in code
    assert code.index("DROP CONSTRAINT") < code.index("ADD CONSTRAINT")
    assert re.search(rf"VALIDATE CONSTRAINT {CONSTRAINT};", code)
    assert "NOT VALID" in code
    assert code.count("BEGIN;") == 1 and code.count("COMMIT;") == 1
    assert code.index("COMMIT;") < code.index("VALIDATE CONSTRAINT")  # validated outside the lock window


def test_drill_forward_only_changes_the_constraint():
    code = _drill_code("forward")
    allowed = (r"BEGIN", r"COMMIT",
               r"ALTER TABLE public\.dt_repair_event\s+(DROP CONSTRAINT IF EXISTS|ADD CONSTRAINT|VALIDATE CONSTRAINT) "
               + CONSTRAINT)
    stmts = _statements(code)
    assert len(stmts) == 5
    for s in stmts:
        assert any(re.match(a, s) for a in allowed), s
    upper = code.upper()
    for word in ("DELETE ", "UPDATE ", "TRUNCATE", "GRANT ", "REVOKE ", "CREATE ", "DROP TABLE", "ADD COLUMN",
                 "DROP COLUMN", "ALTER COLUMN", "INSERT "):
        assert word not in upper, word


def test_drill_rollback_deletes_drill_rows_first_and_nothing_else():
    code = _drill_code("rollback")
    raw = DRILL_FILES["rollback"].read_text(encoding="utf-8")
    delete = re.search(r"DELETE FROM public\.dt_repair_event\s+WHERE kind = 'drill_finished';", code)
    assert delete, "rollback must delete the drill_finished rows"
    assert delete.start() < code.index("DROP CONSTRAINT") < code.index("ADD CONSTRAINT")
    assert code.count("DELETE ") == 1
    assert "drill_finished" in raw.split("BEGIN;")[0]  # a comment says why the rows go first
    stmts = _statements(code)
    assert len(stmts) == 6  # BEGIN, DELETE, DROP, ADD, COMMIT, VALIDATE
    upper = code.upper()
    for word in ("UPDATE ", "TRUNCATE", "GRANT ", "REVOKE ", "CREATE ", "DROP TABLE", "ADD COLUMN", "DROP COLUMN",
                 "INSERT "):
        assert word not in upper, word


def test_drill_files_touch_only_dt_repair_event():
    for which in DRILL_FILES:
        code = _drill_code(which)
        tables = set(re.findall(r"public\.(\w+)", code))
        assert tables == {"dt_repair_event"}, (which, tables)
