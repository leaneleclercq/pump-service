"""Tests End-to-End pour le Pump Service deploye.

Ces tests s'executent contre un service reel deploye sur Google Cloud Run.
Ils necessitent la variable d'environnement PUMP_SERVICE_URL.

Usage:
    PUMP_SERVICE_URL=$(gcloud run services describe pump-service --region=europe-west1 --format='value(status.url)') uv run pytest tests/test_e2e.py -v
"""

import os

import httpx
import pytest

# URL du service deploye (requise)
SERVICE_URL = os.getenv("PUMP_SERVICE_URL")


@pytest.fixture
def service_url():
    """Retourne l'URL du service deploye."""
    if not SERVICE_URL:
        pytest.skip("PUMP_SERVICE_URL non definie - tests E2E ignores")
    return SERVICE_URL


class TestInjectEndpointE2E:
    """Tests E2E pour l'endpoint /inject."""

    def test_inject_returns_valid_response(self, service_url):
        """Test: L'endpoint /inject retourne une reponse valide."""
        response = httpx.post(
            f"{service_url}/inject",
            json={"dose": 1.0},
            timeout=10.0,
        )

        # Le service peut retourner 200 (succes) ou 502 (Patient Simulator indisponible)
        assert response.status_code in [200, 502]

        if response.status_code == 200:
            data = response.json()
            assert "message" in data
            assert "dose" in data
            assert data["dose"] == 1.0

    def test_inject_validates_dose(self, service_url):
        """Test: L'endpoint /inject valide la dose."""
        response = httpx.post(
            f"{service_url}/inject",
            json={"dose": 15.0},  # Trop eleve
            timeout=10.0,
        )

        assert response.status_code == 422

    def test_inject_response_time(self, service_url):
        """Test: L'endpoint /inject repond en moins de 10 secondes."""
        import time

        start = time.time()
        response = httpx.post(
            f"{service_url}/inject",
            json={"dose": 1.0},
            timeout=15.0,
        )
        elapsed = time.time() - start

        assert response.status_code in [200, 502]
        assert elapsed < 10.0, f"Temps de reponse trop long: {elapsed:.2f}s"


class TestHealthEndpointE2E:
    """Tests E2E pour l'endpoint /health."""

    def test_health_check_returns_valid_response(self, service_url):
        """Test: L'endpoint /health retourne une reponse valide."""
        response = httpx.get(f"{service_url}/health", timeout=10.0)

        assert response.status_code == 200
        data = response.json()

        assert data["status"] in ["healthy", "degraded"]
        assert data["service"] == "Pump Service"
        assert "version" in data
        assert "patient_simulator_url" in data
        assert "patient_simulator_reachable" in data

    def test_health_check_status_consistency(self, service_url):
        """Test: Le status est coherent avec patient_simulator_reachable."""
        response = httpx.get(f"{service_url}/health", timeout=10.0)

        assert response.status_code == 200
        data = response.json()

        if data["patient_simulator_reachable"]:
            assert data["status"] == "healthy"
        else:
            assert data["status"] == "degraded"


class TestOpenAPIE2E:
    """Tests E2E pour la documentation OpenAPI."""

    def test_openapi_docs_available(self, service_url):
        """Test: La documentation Swagger est accessible."""
        response = httpx.get(f"{service_url}/docs", timeout=10.0)
        assert response.status_code == 200

    def test_openapi_json_available(self, service_url):
        """Test: Le schema OpenAPI JSON est accessible."""
        response = httpx.get(f"{service_url}/openapi.json", timeout=10.0)
        assert response.status_code == 200
        data = response.json()
        assert "paths" in data
        assert "/inject" in data["paths"]
        assert "/health" in data["paths"]