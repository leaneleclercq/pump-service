"""Configuration pytest commune aux tests locaux."""

from unittest.mock import MagicMock, patch

import pytest
from google.api_core.exceptions import AlreadyExists

# main.py crée le client Firestore dès son import (module 5).
# Ce patch le remplace par un faux client avant que les tests importent main :
# les tests locaux tournent sans credentials Google.
patch("google.cloud.firestore.Client", MagicMock()).start()


class FakeSnapshot:
    """Document lu, comme le renvoie Firestore."""

    def __init__(self, data):
        self.exists = data is not None
        self._data = data

    def to_dict(self):
        return dict(self._data) if self._data is not None else None


class FakeDocument:
    """Référence de document, avec create() qui échoue si le document existe."""

    def __init__(self, store, path):
        self.store = store
        self.path = path

    def create(self, data):
        if self.path in self.store:
            raise AlreadyExists(f"Document already exists: {self.path}")
        self.store[self.path] = dict(data)

    def get(self):
        return FakeSnapshot(self.store.get(self.path))

    def update(self, data):
        self.store[self.path].update(data)

    def delete(self):
        self.store.pop(self.path, None)


class FakeCollection:
    def __init__(self, store, path):
        self.store = store
        self.path = path

    def document(self, doc_id):
        return FakeDocument(self.store, f"{self.path}/{doc_id}")


class FakeFirestore:
    """Faux client Firestore : un dictionnaire {chemin du document: données}."""

    def __init__(self):
        self.store = {}

    def collection(self, name):
        return FakeCollection(self.store, name)


@pytest.fixture
def fake_db(monkeypatch):
    """Remplace la base Firestore de main par une base en mémoire, vide."""
    import main

    db = FakeFirestore()
    monkeypatch.setattr(main, "db", db)
    return db