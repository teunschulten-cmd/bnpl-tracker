
"""Tests for the providers module."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import bnpl.db as db
from bnpl.api import create_app
from bnpl.providers.service import calculate_plan_duration


def test_plan_duration():
    assert calculate_plan_duration(4, 14) == 42


def test_single_instalment():
    assert calculate_plan_duration(1, 30) == 0


def test_monthly_instalments():
    assert calculate_plan_duration(3, 30) == 60


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create a fresh test database for each test."""
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(db, "engine", engine)

    with TestClient(create_app()) as client:
        yield client

    engine.dispose()


def test_create_and_get_provider(client):
    provider_data = {
        "name": "Klarna Test",
        "instalments": 3,
        "interval_days": 30,
        "late_fee_rule": "No late fees",
        "fixed_fee": "0.00",
    }

    # CREATE: add a provider
    response = client.post("/api/providers/", json=provider_data)

    assert response.status_code == 201
    provider_id = response.json()["id"]

    # READ: retrieve the provider
    response = client.get(f"/api/providers/{provider_id}")

    assert response.status_code == 200
    assert response.json()["name"] == "Klarna Test"
    assert response.json()["instalments"] == 3



def test_update_and_delete_provider(client):
    provider_data = {
        "name": "Afterpay Test",
        "instalments": 4,
        "interval_days": 14,
        "late_fee_rule": "No late fees",
        "fixed_fee": "0.00",
    }

    # CREATE
    response = client.post("/api/providers/", json=provider_data)
    assert response.status_code == 201
    provider_id = response.json()["id"]

    # UPDATE
    provider_data["name"] = "Afterpay Updated"
    provider_data["fixed_fee"] = "2.50"

    response = client.put(
        f"/api/providers/{provider_id}",
        json=provider_data,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Afterpay Updated"
    assert response.json()["fixed_fee"] == "2.50"

    # DELETE
    response = client.delete(f"/api/providers/{provider_id}")
    assert response.status_code == 204

    # CHECK THAT IT WAS DELETED
    response = client.get(f"/api/providers/{provider_id}")
    assert response.status_code == 404

