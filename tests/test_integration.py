"""Tests d'integration pour les endpoints API."""

import pytest
import respx
from httpx import Response
from fastapi.testclient import TestClient
import httpx

from main import app, settings


@pytest.fixture
def client():
    """Client de test FastAPI."""
    return TestClient(app)


class TestInjectEndpoint:
    """Tests d'integration pour l'endpoint /inject."""

    @respx.mock
    def test_inject_valid_dose(self, client):
        """Test: Injection d'une dose valide."""
        respx.post(f"{settings.PATIENT_URL}/inject").mock(
            return_value=Response(200, json={"status": "success", "glucose_after": 150.0})
        )

        response = client.post("/inject", json={"dose": 5.0})

        assert response.status_code == 200
        data = response.json()
        assert data["dose"] == 5.0
        assert "Injection de 5.0 unites effectuee" in data["message"]
        assert data["injection_result"]["status"] == "success"

    @respx.mock
    def test_inject_maximum_dose(self, client):
        """Test: Injection de la dose maximale (10 unites)."""
        respx.post(f"{settings.PATIENT_URL}/inject").mock(
            return_value=Response(200, json={"status": "success", "glucose_after": 100.0})
        )

        response = client.post("/inject", json={"dose": 10.0})

        assert response.status_code == 200
        assert response.json()["dose"] == 10.0

    def test_inject_dose_too_high(self, client):
        """Test: Injection d'une dose trop elevee retourne 422."""
        response = client.post("/inject", json={"dose": 15.0})

        assert response.status_code == 422

    def test_inject_dose_zero(self, client):
        """Test: Injection d'une dose zero retourne 422."""
        response = client.post("/inject", json={"dose": 0.0})

        assert response.status_code == 422

    def test_inject_dose_negative(self, client):
        """Test: Injection d'une dose negative retourne 422."""
        response = client.post("/inject", json={"dose": -1.0})

        assert response.status_code == 422

    @respx.mock
    def test_inject_patient_simulator_error(self, client):
        """Test: Erreur du Patient Simulator retourne 502."""
        respx.post(f"{settings.PATIENT_URL}/inject").mock(
            return_value=Response(500, text="Internal Server Error")
        )

        response = client.post("/inject", json={"dose": 5.0})

        assert response.status_code == 502


class TestHealthEndpoint:
    """Tests d'integration pour l'endpoint /health."""

    @respx.mock
    def test_health_check_healthy(self, client):
        """Test: Health check retourne healthy quand Patient Simulator est joignable."""
        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(200, json={"glucose_level": 100.0})
        )

        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "Pump Service"
        assert data["patient_simulator_reachable"] is True

    @respx.mock
    def test_health_check_degraded(self, client):
        """Test: Health check retourne degraded quand Patient Simulator est injoignable."""
        def raise_connect_error(_request):
            raise httpx.ConnectError("Connection refused")

        respx.get(f"{settings.PATIENT_URL}/status").mock(side_effect=raise_connect_error)

        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["patient_simulator_reachable"] is False

    @respx.mock
    def test_health_check_degraded_on_http_error(self, client):
        """Test: Health check retourne degraded sur erreur HTTP."""
        respx.get(f"{settings.PATIENT_URL}/status").mock(
            return_value=Response(503, text="Service Unavailable")
        )

        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["patient_simulator_reachable"] is False