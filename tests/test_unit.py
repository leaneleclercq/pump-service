"""Tests unitaires pour les modeles Pydantic."""

import pytest

from main import InsulinDoseRequest, PatientSimulatorError


class TestInsulinDoseRequestModel:
    """Tests unitaires pour le modele InsulinDoseRequest."""

    def test_valid_dose(self):
        """Test: Creation d'une requete avec dose valide."""
        request = InsulinDoseRequest(dose=5.0)
        assert request.dose == 5.0

    def test_dose_at_minimum(self):
        """Test: Dose minimale valide (juste au-dessus de 0)."""
        request = InsulinDoseRequest(dose=0.1)
        assert request.dose == 0.1

    def test_dose_at_maximum(self):
        """Test: Dose maximale valide (10 unites)."""
        request = InsulinDoseRequest(dose=10.0)
        assert request.dose == 10.0

    def test_dose_above_maximum(self):
        """Test: Dose au-dessus du maximum leve une erreur."""
        with pytest.raises(ValueError):
            InsulinDoseRequest(dose=10.1)

    def test_dose_zero(self):
        """Test: Dose zero leve une erreur."""
        with pytest.raises(ValueError):
            InsulinDoseRequest(dose=0.0)

    def test_dose_negative(self):
        """Test: Dose negative leve une erreur."""
        with pytest.raises(ValueError):
            InsulinDoseRequest(dose=-1.0)


class TestPatientSimulatorError:
    """Tests unitaires pour l'exception PatientSimulatorError."""

    def test_error_with_message_only(self):
        """Test: Creation d'erreur avec message uniquement."""
        error = PatientSimulatorError("Test error")
        assert error.message == "Test error"
        assert error.status_code is None

    def test_error_with_status_code(self):
        """Test: Creation d'erreur avec code HTTP."""
        error = PatientSimulatorError("Server error", status_code=500)
        assert error.message == "Server error"
        assert error.status_code == 500

    def test_error_string_representation(self):
        """Test: Representation string de l'erreur."""
        error = PatientSimulatorError("Test error")
        assert str(error) == "Test error"