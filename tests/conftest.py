"""Fixtures globales de Pytest para aislar las pruebas de notificaciones externas."""

import pytest


@pytest.fixture(autouse=True)
def _isolate_external_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Desactiva por defecto N8N_WEBHOOK_URL en todos los tests para evitar envíos reales."""
    monkeypatch.setenv("N8N_WEBHOOK_URL", "")
