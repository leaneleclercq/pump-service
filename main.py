"""Pump Service - Pompe d'injection d'insuline.

Service FastAPI pour injecter l'insuline dans le Patient Simulator.
Pompe sans decision : ne calcule pas les doses, execute les injections demandees.
"""

import logging
import sys
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Optional

import httpx
from dynaconf import Dynaconf
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

# ============================================================================
# CONFIGURATION (Dynaconf)
# ============================================================================

settings = Dynaconf(
    settings_files=["settings.toml"],
    envvar_prefix="PUMP",  # Variables d'env: PUMP_PATIENT_URL, PUMP_MAX_DOSE, etc.
)

# ============================================================================
# LOGGING
# ============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# ============================================================================
# SCHEMAS PYDANTIC
# ============================================================================


class InsulinDoseRequest(BaseModel):
    """Requete d'injection d'insuline."""

    dose: float = Field(
        ...,
        gt=0,
        le=settings.MAX_DOSE,
        description="Dose d'insuline en unites (0 < dose <= MAX_DOSE)",
    )

    @field_validator("dose")
    @classmethod
    def validate_dose_range(cls, v: float) -> float:
        """Valide que la dose est dans la plage acceptable."""
        if v <= 0:
            raise ValueError("La dose doit être strictement positive")
        if v > settings.MAX_DOSE:
            raise ValueError(
                f"Dose maximale depassee : {v} > {settings.MAX_DOSE} UI"
            )
        return v


class InjectionResponse(BaseModel):
    """Reponse d'injection d'insuline."""

    message: str = Field(..., description="Message de confirmation")
    dose: float = Field(..., description="Dose injectee en unites")
    injection_result: dict = Field(..., description="Resultat du Patient Simulator")


class HealthStatus(BaseModel):
    """Modele de statut de sante du service."""

    status: str = Field(..., description="Statut du service (healthy/degraded)")
    service: str = Field(..., description="Nom du service")
    version: str = Field(..., description="Version du service")
    patient_simulator_url: str = Field(..., description="URL du Patient Simulator")
    patient_simulator_reachable: bool = Field(
        ..., description="Connectivite avec le Patient Simulator"
    )


# ============================================================================
# EXCEPTIONS
# ============================================================================


class PatientSimulatorError(Exception):
    """Exception pour les erreurs du Patient Simulator."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)

# ============================================================================
# CLIENT PATIENT SIMULATOR
# ============================================================================


class PatientSimulatorClient:
    """Client pour le Patient Simulator avec retries automatiques."""

    def __init__(self, base_url: Optional[str] = None):
        self.base_url = base_url or settings.PATIENT_URL
        self.timeout = httpx.Timeout(
            settings.HTTP_TIMEOUT_TOTAL,
            connect=settings.HTTP_TIMEOUT_CONNECT,
        )

    @retry(
        stop=stop_after_attempt(settings.RETRY_ATTEMPTS),
        wait=wait_exponential(
            multiplier=settings.RETRY_MULTIPLIER,
            min=settings.RETRY_MIN_WAIT,
            max=settings.RETRY_MAX_WAIT,
        ),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError)),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def inject_insulin(self, dose: float) -> dict:
        """Injecte l'insuline dans le Patient Simulator."""
        logger.info("Injection demandee : %s unites vers %s/inject", dose, self.base_url)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(
                    f"{self.base_url}/inject",
                    json={"dose": dose},
                )
            except httpx.TimeoutException:
                logger.error("Timeout lors de l'injection vers le Patient Simulator")
                raise
            except httpx.ConnectError:
                logger.error("Erreur de connexion au Patient Simulator")
                raise

            return self._parse_injection_response(response, dose)

    def _parse_injection_response(self, response: httpx.Response, dose: float) -> dict:
        """Parse et valide la reponse du Patient Simulator."""
        if response.status_code != HTTPStatus.OK:
            logger.error(
                "Patient Simulator a retourne un status %d: %s",
                response.status_code,
                response.text,
            )
            raise PatientSimulatorError(
                f"Patient Simulator indisponible (HTTP {response.status_code})",
                status_code=response.status_code,
            )

        try:
            data = response.json()
        except ValueError:
            logger.error("Reponse JSON invalide du Patient Simulator")
            raise PatientSimulatorError("Reponse JSON invalide du Patient Simulator")

        logger.info("Injection reussie : %s unites - Resultat: %s", dose, data)
        return data

    async def check_health(self) -> bool:
        """Vérifie la connectivité avec le Patient Simulator."""
        try:
            timeout = httpx.Timeout(settings.HEALTH_CHECK_TIMEOUT)
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(f"{self.base_url}/status")
                return response.status_code == HTTPStatus.OK
        except (httpx.TimeoutException, httpx.ConnectError, httpx.HTTPError) as e:
            logger.warning("Health check: Patient Simulator non joignable: %s", e)
            return False


# Instance globale du client
patient_client = PatientSimulatorClient()


# ============================================================================
# APPLICATION FASTAPI
# ============================================================================

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Gestion du cycle de vie de l'application."""
    # Startup
    logger.info("Demarrage du Pump Service")
    logger.info("Patient Simulator URL: %s", settings.PATIENT_URL)
    logger.info("Max dose: %s UI", settings.MAX_DOSE)
    yield
    # Shutdown
    logger.info("Arret du Pump Service")


app = FastAPI(
    title=settings.SERVICE_NAME,
    version=settings.SERVICE_VERSION,
    description="Service d'injection d'insuline (pompe, sans calcul de dose).",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ============================================================================
# ENDPOINTS
# ============================================================================


@app.post("/inject", response_model=InjectionResponse)
@limiter.limit(settings.RATE_LIMIT)
async def inject(request: Request, dose_request: InsulinDoseRequest) -> InjectionResponse:
    """Injecte une dose d'insuline dans le Patient Simulator.

    Pompe sans decision : accepte une dose et l'injecte sans calcul.
    La dose est validee par Pydantic (0 < dose <= MAX_DOSE).
    """
    logger.info("Requete POST /inject recue - Dose: %s unites", dose_request.dose)

    try:
        result = await patient_client.inject_insulin(dose_request.dose)
    except PatientSimulatorError as e:
        logger.error("Erreur Patient Simulator: %s", e.message)
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail=e.message,
        )
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        logger.error("Patient Simulator injoignable apres les retries: %s", e)
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail="Patient Simulator injoignable",
        )

    logger.info("Reponse envoyee : Injection de %s unites effectuee", dose_request.dose)
    return InjectionResponse(
        message=f"Injection de {dose_request.dose} unites effectuee",
        dose=dose_request.dose,
        injection_result=result,
    )


@app.get("/health", response_model=HealthStatus)
async def health_check() -> HealthStatus:
    """Endpoint de verification de sante du service."""
    patient_reachable = await patient_client.check_health()

    status = "healthy" if patient_reachable else "degraded"
    logger.info(
        "Health check: %s, Patient Simulator reachable: %s",
        status,
        patient_reachable,
    )

    return HealthStatus(
        status=status,
        service=settings.SERVICE_NAME,
        version=settings.SERVICE_VERSION,
        patient_simulator_url=settings.PATIENT_URL,
        patient_simulator_reachable=patient_reachable,
    )

# ============================================================================
# EXCEPTION HANDLERS
# ============================================================================


@app.exception_handler(Exception)
async def global_exception_handler(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    """Gestionnaire global d'exceptions non gerees."""
    logger.exception("Erreur non geree: %s", exc)
    return JSONResponse(
        status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
        content={"detail": "Erreur interne du service"},
    )