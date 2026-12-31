import json

import pytest
from fastapi.testclient import TestClient

from app import config, db, images, llm, main

FAKE_RECIPE = {"title": "Hachis parmentier", "category": "Plats principaux",
               "description": "Classique.",
               "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"}],
               "steps": ["Éplucher", "Cuire"], "prep_time": "20 min",
               "cook_time": "45 min", "servings": "4"}

# Réponse brute du modèle (clés françaises) pour les tests des routes stream.
MODEL_REPONSE = json.dumps({
    "titre": "Hachis parmentier",
    "categorie": "Plats principaux",
    "description": "Classique.",
    "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"}],
    "etapes": ["Éplucher", "Cuire"],
    "temps_preparation": "20 min",
    "temps_cuisson": "45 min",
    "portions": "4",
}, ensure_ascii=False)

MODEL_REPONSE_MODIFIEE = json.dumps({
    **json.loads(MODEL_REPONSE),
    "titre": "Hachis parmentier (modifié)",
}, ensure_ascii=False)


@pytest.fixture
def _tmp_db(tmp_path, monkeypatch):
    """Base SQLite isolée dans tmp_path.

    Non-autouse (décision : l'automatique cassait tests/test_config.py qui
    vérifie les chemins réels de config) ; les fixtures `client` et
    `make_recipe` en dépendent, ce qui couvre tous les tests de routes.
    """
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    db.init_db()


@pytest.fixture
def client(_tmp_db):
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def mock_llm(monkeypatch):
    monkeypatch.setattr(llm, "generate_recipe",
                        lambda prompt, client=None: dict(FAKE_RECIPE))

    def _modify(recipe, change_prompt, client=None):
        out = dict(recipe)
        out["title"] = "Hachis parmentier (modifié)"
        return out

    monkeypatch.setattr(llm, "modify_recipe", _modify)

    # Versions stream (issue #2) : un seul fragment = toute la réponse modèle.
    def _stream_generer(prompt, client=None):
        yield MODEL_REPONSE

    def _stream_modifier(recipe, change_prompt, client=None):
        yield MODEL_REPONSE_MODIFIEE

    monkeypatch.setattr(llm, "generate_recipe_stream", _stream_generer)
    monkeypatch.setattr(llm, "modify_recipe_stream", _stream_modifier)


@pytest.fixture
def mock_images(monkeypatch):
    monkeypatch.setattr(images, "fetch_recipe_image", lambda *a, **k: None)


@pytest.fixture
def make_recipe(_tmp_db):
    def _make(**over):
        data = {**FAKE_RECIPE, "prompt": "p", **over}
        return db.create_recipe(data)

    return _make
