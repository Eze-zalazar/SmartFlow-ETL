"""Fixtures globales de Pytest para aislar las pruebas unitarias de servicios externos."""

import pytest


@pytest.fixture(autouse=True)
def _isolate_external_env(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Desactiva por defecto N8N_WEBHOOK_URL en tests unitarios para evitar esperas de red."""
    if request.node.get_closest_marker("integration") is not None:
        return
    monkeypatch.setenv("N8N_WEBHOOK_URL", "")
