"""Tests des commandes reçues par Pub/Sub sur /pubsub/push (module 5).

Firestore est remplacé par une base en mémoire (fixture fake_db de conftest.py),
le Patient Simulator par respx.
"""

import base64
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response
from pydantic import ValidationError

from main import InjectionCommand, app, command_age_minutes, patient_client, settings

INJECT_URL = f"{settings.PATIENT_URL}/inject"


@pytest.fixture
def client():
    """Client de test FastAPI."""
    return TestClient(app)


def make_command(dose=2.4, minutes_ago=1, command_id="demo-patient-20261127T100000Z"):
    timestamp = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return {
        "command_id": command_id,
        "patient_id": "demo-patient",
        "dose": dose,
        "source": "auto-correction",
        "reason": "Hyperglycémie 220 mg/dL (cible: 100)",
        "iob_before": 0.0,
        "iob_after": dose,
        "reading_timestamp": timestamp.isoformat(),
    }


def envelope(command):
    """Corps de la requête que Pub/Sub envoie à /pubsub/push."""
    data = base64.b64encode(json.dumps(command).encode()).decode()
    return {
        "message": {"data": data, "messageId": "1", "publishTime": "2026-11-27T10:00:01Z"},
        "subscription": "projects/test/subscriptions/pump-service-injection-commands-subscription",
    }


class TestInjectionCommandModel:
    """Tests unitaires du modèle de commande et de son âge."""

    def test_valid_command(self):
        command = InjectionCommand(**make_command())
        assert command.dose == 2.4

    def test_dose_above_max_rejected(self):
        with pytest.raises(ValidationError):
            InjectionCommand(**make_command(dose=15.0))

    def test_command_id_required(self):
        data = make_command()
        del data["command_id"]
        with pytest.raises(ValidationError):
            InjectionCommand(**data)

    def test_invalid_patient_id_rejected(self):
        data = make_command()
        data["patient_id"] = "demo patient/../x"
        with pytest.raises(ValidationError):
            InjectionCommand(**data)

    def test_command_age(self):
        timestamp = datetime.now(timezone.utc) - timedelta(minutes=12)
        assert command_age_minutes(timestamp) == pytest.approx(12.0, abs=0.01)


class TestPushEndpoint:
    """Tests d'intégration de /pubsub/push."""

    @respx.mock
    def test_command_executed(self, client, fake_db):
        route = respx.post(INJECT_URL).mock(
            return_value=Response(200, json={"message": "Injection de 2.4 unites"})
        )

        response = client.post("/pubsub/push", json=envelope(make_command()))

        assert response.status_code == 200
        assert response.json()["status"] == "executed"
        assert route.call_count == 1
        assert route.calls[0].request.url.params["patient_id"] == "demo-patient"
        stored = fake_db.store["pump_commands/demo-patient-20261127T100000Z"]
        assert stored["status"] == "terminee"

    @respx.mock
    def test_same_command_twice_injects_once(self, client, fake_db):
        """Une commande livrée deux fois par Pub/Sub : une seule injection."""
        route = respx.post(INJECT_URL).mock(
            return_value=Response(200, json={"message": "Injection de 2.4 unites"})
        )
        body = envelope(make_command())

        first = client.post("/pubsub/push", json=body)
        second = client.post("/pubsub/push", json=body)

        assert first.json()["status"] == "executed"
        assert second.status_code == 200  # 200 : Pub/Sub acquitte le doublon
        assert second.json()["status"] == "duplicate"
        assert route.call_count == 1

    @respx.mock
    def test_command_in_progress_asks_redelivery(self, client, fake_db):
        route = respx.post(INJECT_URL).mock(return_value=Response(200, json={}))
        fake_db.store["pump_commands/demo-patient-20261127T100000Z"] = {"status": "en_cours"}

        response = client.post("/pubsub/push", json=envelope(make_command()))

        assert response.status_code == 409  # 409 : Pub/Sub relivrera plus tard
        assert route.call_count == 0

    @respx.mock
    def test_old_command_not_injected(self, client, fake_db):
        route = respx.post(INJECT_URL).mock(return_value=Response(200, json={}))

        response = client.post("/pubsub/push", json=envelope(make_command(minutes_ago=30)))

        assert response.status_code == 200
        assert response.json()["status"] == "too_old"
        assert route.call_count == 0
        assert fake_db.store == {}

    def test_dose_above_max_rejected_and_acknowledged(self, client, fake_db):
        response = client.post("/pubsub/push", json=envelope(make_command(dose=15.0)))

        assert response.status_code == 200  # acquittée, pour ne pas revenir sans fin
        assert response.json()["status"] == "rejected"
        assert fake_db.store == {}

    @respx.mock
    def test_patient_unreachable_frees_command(self, client, fake_db):
        """Connexion refusée : rien n'est parti, la relivraison pourra injecter."""
        route = respx.post(INJECT_URL).mock(side_effect=httpx.ConnectError("Connection refused"))

        response = client.post("/pubsub/push", json=envelope(make_command()))

        assert response.status_code == 503
        assert route.call_count == 3  # jusqu'à trois tentatives, aucune n'est partie
        assert fake_db.store == {}

        route.side_effect = None
        route.return_value = Response(200, json={"message": "Injection de 2.4 unites"})
        redelivery = client.post("/pubsub/push", json=envelope(make_command()))
        assert redelivery.json()["status"] == "executed"

    @pytest.mark.parametrize("status_code", [403, 429])
    @respx.mock
    def test_patient_refusal_frees_command(self, client, fake_db, status_code):
        """403, patient fermé, ou 429, limite de débit : rien n'est injecté, la relivraison pourra injecter."""
        route = respx.post(INJECT_URL).mock(return_value=Response(status_code))

        response = client.post("/pubsub/push", json=envelope(make_command()))

        assert response.status_code == 503
        assert route.call_count == 1  # pas de nouvelle tentative de la pompe, Pub/Sub relivrera
        assert fake_db.store == {}

        route.return_value = Response(200, json={"message": "Injection de 2.4 unites"})
        redelivery = client.post("/pubsub/push", json=envelope(make_command()))
        assert redelivery.json()["status"] == "executed"

    @respx.mock
    def test_timeout_not_retried(self, client, fake_db):
        """Délai dépassé en attendant la réponse : une seule tentative, pas de relivraison."""
        route = respx.post(INJECT_URL).mock(side_effect=httpx.ReadTimeout("Read timed out"))
        body = envelope(make_command())

        response = client.post("/pubsub/push", json=body)
        again = client.post("/pubsub/push", json=body)

        assert response.status_code == 200
        assert response.json()["status"] == "failed"
        assert again.json()["status"] == "duplicate"
        assert route.call_count == 1


class TestRetryPolicy:
    """La pompe ne renvoie POST /inject que si la requête n'est pas partie."""

    @respx.mock
    @pytest.mark.asyncio
    async def test_retry_on_connect_error(self):
        route = respx.post(INJECT_URL).mock(
            side_effect=[httpx.ConnectError("refused"), Response(200, json={"message": "ok"})]
        )
        result = await patient_client.inject_insulin(2.0)
        assert result == {"message": "ok"}
        assert route.call_count == 2

    @respx.mock
    @pytest.mark.asyncio
    async def test_no_retry_on_read_timeout(self):
        route = respx.post(INJECT_URL).mock(side_effect=httpx.ReadTimeout("timeout"))
        with pytest.raises(httpx.ReadTimeout):
            await patient_client.inject_insulin(2.0)
        assert route.call_count == 1