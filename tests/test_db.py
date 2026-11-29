import importlib
import sys
from datetime import date
from decimal import Decimal
from typing import get_args

import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

import bnpl.db as db
from bnpl.api import include_module_routers
from bnpl.db import Base, get_session, import_module_if_present, import_module_tables
from bnpl.purchases.router import (
    PurchaseIn,
    SessionDep,
    create_purchase,
    list_purchases,
)


@pytest.fixture
def on_path(tmp_path, monkeypatch):
    """Put a temporary package on sys.path and drop it again after the test."""
    monkeypatch.syspath_prepend(str(tmp_path))
    tops: list[str] = []

    def write(dotted: str, source: str, init: str = "") -> None:
        parts = dotted.split(".")
        directory = tmp_path.joinpath(*parts[:-1])
        directory.mkdir(parents=True, exist_ok=True)
        package = tmp_path
        for part in parts[:-1]:
            package = package / part
            init_file = package / "__init__.py"
            if not init_file.exists():
                init_file.write_text("")
        if init:
            (directory / "__init__.py").write_text(init)
        (directory / f"{parts[-1]}.py").write_text(source)
        tops.append(parts[0])
        importlib.invalidate_caches()

    yield write

    importlib.invalidate_caches()
    for top in tops:
        for key in list(sys.modules):
            if key == top or key.startswith(top + "."):
                del sys.modules[key]


@pytest.fixture
def temp_engine(tmp_path, monkeypatch):
    test_engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", test_engine)
    yield test_engine
    test_engine.dispose()


def test_import_module_if_present_returns_a_module_that_exists():
    module = import_module_if_present("bnpl.purchases.tables")
    assert module is not None
    assert module.PurchaseRow.__tablename__ == "purchases"


def test_import_module_if_present_skips_a_module_that_does_not_exist():
    assert import_module_if_present("bnpl.not_written_yet.tables") is None


def test_import_module_if_present_skips_a_submodule_of_a_plain_module(
    tmp_path, monkeypatch
):
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / "modonly.py").write_text("x = 1\n")
    importlib.invalidate_caches()
    try:
        assert import_module_if_present("modonly.tables") is None
    finally:
        importlib.invalidate_caches()
        sys.modules.pop("modonly", None)


def test_a_module_not_found_error_without_a_name_is_not_treated_as_absent():
    error = ModuleNotFoundError()
    assert db._names_the_missing_module("bnpl.purchases.tables", error) is False


def test_import_module_tables_skips_a_missing_module_and_imports_the_rest(monkeypatch):
    monkeypatch.setattr(
        db,
        "MODULE_TABLES",
        ("bnpl.not_written_yet.tables", "bnpl.purchases.tables"),
    )
    import_module_tables()
    assert "purchases" in Base.metadata.tables


def test_import_module_tables_raises_when_a_present_module_has_a_bad_import(
    on_path, monkeypatch
):
    on_path("brokentables.tables", "import typo_in_the_table_imports\n")
    monkeypatch.setattr(db, "MODULE_TABLES", ("brokentables.tables",))
    with pytest.raises(ModuleNotFoundError, match="typo_in_the_table_imports"):
        import_module_tables()


def test_import_module_tables_raises_on_an_import_error_inside_the_module(
    on_path, monkeypatch
):
    on_path("badname.tables", "from json import not_a_real_name\n")
    monkeypatch.setattr(db, "MODULE_TABLES", ("badname.tables",))
    with pytest.raises(ImportError, match="not_a_real_name"):
        import_module_tables()


def test_a_typo_in_a_package_init_is_not_skipped(on_path):
    on_path(
        "landing.tables",
        "VALUE = 1\n",
        init="import typo_in_the_package_init\n",
    )
    with pytest.raises(ModuleNotFoundError, match="typo_in_the_package_init"):
        import_module_if_present("landing.tables")


def test_include_module_routers_skips_a_missing_module_and_includes_the_rest(
    on_path, monkeypatch
):
    on_path(
        "samplemod.router",
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n"
        "\n"
        "@router.get('/api/sample/')\n"
        "def sample():\n"
        "    return {'ok': True}\n",
    )
    monkeypatch.setattr(
        "bnpl.api.MODULE_ROUTERS",
        ("bnpl.not_written.router", "samplemod.router"),
    )
    app = FastAPI()
    include_module_routers(app)
    assert app.url_path_for("sample") == "/api/sample/"


def test_include_module_routers_raises_when_the_module_has_a_bad_import(
    on_path, monkeypatch
):
    on_path("brokenmod.router", "import typo_in_the_router_imports\n")
    monkeypatch.setattr("bnpl.api.MODULE_ROUTERS", ("brokenmod.router",))
    with pytest.raises(ModuleNotFoundError, match="typo_in_the_router_imports"):
        include_module_routers(FastAPI())


def test_include_module_routers_includes_purchases():
    app = FastAPI()
    include_module_routers(app)
    assert app.url_path_for("list_purchases") == "/api/purchases/"
    assert app.url_path_for("create_purchase") == "/api/purchases/"


def test_purchase_columns_schedule_depends_on_stay_in_place():
    import_module_tables()
    columns = Base.metadata.tables["purchases"].c
    assert columns.id.primary_key
    assert "instalment_count" in columns


def test_purchase_routes_depend_on_get_session():
    dependency = get_args(SessionDep)[1]
    assert dependency.dependency is get_session
    assert create_purchase.__annotations__["session"] is SessionDep
    assert list_purchases.__annotations__["session"] is SessionDep


def _open_session():
    dependency = get_session()
    session = next(dependency)
    return dependency, session


def test_get_session_closes_the_session_after_the_request(temp_engine):
    dependency, session = _open_session()
    assert isinstance(session, Session)
    session.execute(text("SELECT 1"))
    assert session.in_transaction()
    assert temp_engine.pool.checkedout() == 1

    dependency.close()

    assert not session.in_transaction()
    assert temp_engine.pool.checkedout() == 0


def test_get_session_closes_the_session_when_the_request_fails(temp_engine):
    dependency, session = _open_session()
    session.execute(text("SELECT 1"))

    with pytest.raises(RuntimeError, match="nope"):
        dependency.throw(RuntimeError("nope"))

    assert not session.in_transaction()
    assert temp_engine.pool.checkedout() == 0


def test_purchase_routes_commit_and_then_the_session_closes(temp_engine):
    db.create_tables()
    assert temp_engine.pool.checkedout() == 0

    body = PurchaseIn(
        merchant="Zalando",
        provider="Klarna",
        total=Decimal("100.00"),
        purchase_date=date(2026, 11, 25),
        count=3,
        interval_days=30,
    )
    dependency, session = _open_session()
    created = create_purchase(body, session)
    dependency.close()

    assert created.id == 1
    assert created.merchant == "Zalando"
    assert len(created.instalments) == 3
    assert temp_engine.pool.checkedout() == 0

    dependency, session = _open_session()
    listed = list_purchases(session)
    dependency.close()

    assert [item.id for item in listed] == [1]
    assert listed[0].total == Decimal("100.00")
    assert temp_engine.pool.checkedout() == 0
