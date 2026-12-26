from app.release import BASELINE_REVISION, needs_baseline_stamp


def test_stamps_database_created_by_rails() -> None:
    assert needs_baseline_stamp({"world_heritages", "schema_migrations", "ar_internal_metadata"})


def test_does_not_stamp_database_already_managed_by_alembic() -> None:
    assert not needs_baseline_stamp({"world_heritages", "alembic_version"})


def test_does_not_stamp_empty_database() -> None:
    # Empty database: `alembic upgrade head` creates the table.
    assert not needs_baseline_stamp(set())


def test_baseline_is_the_first_revision() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from app.release import BACKEND_DIR

    script = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    assert script.get_base() == BASELINE_REVISION
