# Pump Service

Pompe d'injection d'insuline de la boucle de gestion d'insuline, sans calcul de dose.

## Description

Le Pump Service est la pompe de la boucle. Il recoit des demandes d'injection d'insuline et les execute dans le Patient Simulator. Il ne calcule pas les doses, il execute les injections qu'on lui demande.

## Endpoints

| Endpoint | Methode | Description |
|----------|---------|-------------|
| `/inject` | POST | Injecte une dose d'insuline (body: `{"dose": 5.0}`) |
| `/health` | GET | Vérifie la santé du service |
| `/docs` | GET | Documentation Swagger |

## Configuration

Le service utilise Dynaconf pour la configuration. Les paramètres peuvent être surchargés via variables d'environnement préfixées par `PUMP_`.

| Variable | Description | Defaut |
|----------|-------------|--------|
| `PUMP_PATIENT_URL` | URL du Patient Simulator | settings.toml |
| `PUMP_MAX_DOSE` | Dose maximale par injection (unites) | 10.0 |
| `PUMP_RATE_LIMIT` | Limite de requetes | 10/minute |

## Developpement

### Installation

    git clone https://github.com/VOTRE_USERNAME/pump-service.git
    cd pump-service
    uv sync

### Lancer le service

    uv run uvicorn main:app --reload

### Tests

    # Tests unitaires et integration
    uv run pytest tests/test_unit.py tests/test_integration.py -v

    # Tests E2E (service deploye)
    PUMP_SERVICE_URL=$(gcloud run services describe pump-service --region=europe-west1 --format='value(status.url)') uv run pytest tests/test_e2e.py -v

## Deploiement

    gcloud run deploy pump-service \
      --source . \
      --region europe-west1 \
      --allow-unauthenticated \
      --set-env-vars="PUMP_PATIENT_URL=$(gcloud run services describe patient-simulator --region=europe-west1 --format='value(status.url)')"

## Architecture

Le Pump Service communique avec le Patient Simulator pour injecter l'insuline :

    ┌──────────────┐                          ┌───────────────────┐
    │ Pump Service │ ──── POST /inject ─────> │ Patient Simulator │
    └──────────────┘                          └───────────────────┘

## Technologies

- **Framework** : FastAPI (Python 3.11)
- **HTTP Client** : httpx, nouvelles tentatives avec tenacity
- **Configuration** : Dynaconf
- **Deploiement** : Google Cloud Run (europe-west1)
- **Observabilite** : Cloud Logging
- **Securite** : Validation Pydantic, limite MAX_DOSE

## Tests

| Type | Fichier | Nombre |
|------|---------|--------|
| Unitaires | test_unit.py | 9 |
| Integration | test_integration.py | 9 |
| E2E | test_e2e.py | 7 |
| **Total** | | **25** |

---
TP Architecture Technique Complexe - Web School Factory