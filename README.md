# Pump Service

Pompe d'injection d'insuline de la boucle de gestion d'insuline, sans calcul de dose.

## Description

Le Pump Service est la pompe de la boucle. Il recoit des demandes d'injection d'insuline et les execute dans le Patient Simulator. Il ne calcule pas les doses, il execute les injections demandees, par curl ou par le Bolus Controller sur `POST /inject`, et par l'Insulin Controller, le controleur de correction, dont Pub/Sub lui pousse les commandes sur `POST /pubsub/push` (module 5).

Chaque commande recue par Pub/Sub porte un identifiant, reserve dans Firestore (collection `pump_commands`) avant l'injection. Une commande livree deux fois n'est injectee qu'une fois. Une commande dont la mesure date de plus de 10 minutes est ignoree. `POST /inject` n'est renvoye au Patient Simulator que si la requete n'est pas partie, connexion refusee ou impossible a etablir. Si le Patient Simulator refuse la commande sans la traiter, `403` ou `429`, l'identifiant est libere et Pub/Sub relivre la commande. Un delai depasse ou une autre erreur marque la commande en `echec`, sans nouvelle injection.

## Endpoints

| Endpoint | Methode | Description |
|----------|---------|-------------|
| `/inject` | POST | Injecte une dose d'insuline (body: `{"dose": 5.0}`) |
| `/pubsub/push` | POST | Recoit une commande du sujet `injection-commands`, poussee par Pub/Sub, et ne l'injecte qu'une fois |
| `/health` | GET | Vérifie la santé du service |
| `/docs` | GET | Documentation Swagger |

## Configuration

Le service utilise Dynaconf pour la configuration. Les paramètres peuvent être surchargés via variables d'environnement préfixées par `PUMP_`.

| Variable | Description | Defaut |
|----------|-------------|--------|
| `PUMP_PATIENT_URL` | URL du Patient Simulator | settings.toml |
| `PUMP_MAX_DOSE` | Dose maximale par injection (unites) | 10.0 |
| `PUMP_RATE_LIMIT` | Limite de requetes | 10/minute |
| `PUMP_FIRESTORE_DATABASE` | Base Firestore des identifiants de commande | patient-simulator-db |
| `PUMP_COMMANDS_COLLECTION` | Collection des identifiants de commande | pump_commands |
| `PUMP_MAX_COMMAND_AGE_MINUTES` | Age maximal d'une commande, compte depuis la mesure | 10 |

## Developpement

### Installation

    git clone https://github.com/VOTRE_USERNAME/pump-service.git
    cd pump-service
    uv sync

### Lancer le service

    uv run uvicorn main:app --reload

### Tests

    # Tests unitaires et integration, commandes Pub/Sub comprises
    uv run pytest tests/test_unit.py tests/test_integration.py tests/test_pubsub.py -v

    # Tests E2E (service deploye)
    PUMP_SERVICE_URL=$(gcloud run services describe pump-service --region=europe-west1 --format='value(status.url)') uv run pytest tests/test_e2e.py -v

## Deploiement

    gcloud run deploy pump-service \
      --source . \
      --region europe-west1 \
      --allow-unauthenticated \
      --set-env-vars="PUMP_PATIENT_URL=$(gcloud run services describe patient-simulator --region=europe-west1 --format='value(status.url)')"

    # Abonnement push du sujet injection-commands (module 5)
    gcloud pubsub subscriptions create pump-service-injection-commands-subscription \
      --topic=injection-commands \
      --push-endpoint="$(gcloud run services describe pump-service --region=europe-west1 --format='value(status.url)')/pubsub/push" \
      --ack-deadline=60 \
      --min-retry-delay=10s \
      --max-retry-delay=60s \
      --expiration-period=never

## Architecture

Le Pump Service communique avec le Patient Simulator pour injecter l'insuline :

    ┌──────────────┐                          ┌───────────────────┐
    │ Pump Service │ ──── POST /inject ─────> │ Patient Simulator │
    └──────────────┘                          └───────────────────┘

L'Insulin Controller (module 5) publie ses commandes sur le sujet `injection-commands`, que Pub/Sub pousse au Pump Service :

    ┌────────────────────┐                           ┌─────────┐                          ┌──────────────┐
    │ Insulin Controller │ ── injection-commands ──> │ Pub/Sub │ ── POST /pubsub/push ──> │ Pump Service │
    └────────────────────┘                           └─────────┘                          └───────┬──────┘
                                                                                                  │
                                                                            reserve l'identifiant │
                                                                                                  ▼
                                                                                        ┌──────────────────┐
                                                                                        │ Firestore        │
                                                                                        │ pump_commands    │
                                                                                        └──────────────────┘

Le Bolus Controller (module 4) orchestre les injections via le Pump Service :

    ┌─────────────────┐                       ┌──────────────┐
    │ Bolus Controller│ ──── POST /inject ──> │ Pump Service │
    └─────────────────┘                       └──────────────┘

## Technologies

- **Framework** : FastAPI (Python 3.11)
- **HTTP Client** : httpx, nouvelles tentatives avec tenacity
- **Configuration** : Dynaconf
- **Messages** : Pub/Sub, abonnement push
- **Identifiants de commande** : Google Cloud Firestore
- **Deploiement** : Google Cloud Run (europe-west1)
- **Observabilite** : Cloud Logging
- **Securite** : Validation Pydantic, limite MAX_DOSE

## Tests

| Type | Fichier | Nombre |
|------|---------|--------|
| Unitaires | test_unit.py | 9 |
| Integration | test_integration.py | 9 |
| Commandes Pub/Sub | test_pubsub.py | 16 |
| E2E | test_e2e.py | 7 |
| **Total** | | **41** |

---
TP Architecture Technique Complexe - Web School Factory