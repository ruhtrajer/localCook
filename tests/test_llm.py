import json

import httpx
import pytest

from app import config, llm

CLEAN = json.dumps({
    "titre": "Hachis parmentier",
    "categorie": "plats principaux",
    "description": "Classique",
    "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"}],
    "etapes": ["Éplucher", "Cuire"],
    "temps_preparation": "20 min",
    "temps_cuisson": "45 min",
    "portions": "4",
})


def test_parse_clean():
    r = llm.parse_recipe_payload(CLEAN)
    assert r["title"] == "Hachis parmentier"
    assert r["category"] == "Plats principaux"
    assert r["steps"] == ["Éplucher", "Cuire"]
    assert r["ingredients"][0]["nom"] == "pommes de terre"


def test_parse_fenced():
    r = llm.parse_recipe_payload("```json\n" + CLEAN + "\n```")
    assert r["title"] == "Hachis parmentier"


def test_parse_prose_around():
    r = llm.parse_recipe_payload("Voici la recette demandée :\n" + CLEAN + "\nBon appétit !")
    assert r["title"] == "Hachis parmentier"


def test_parse_unknown_category_is_autre():
    r = llm.parse_recipe_payload(CLEAN.replace("plats principaux", "tapas"))
    assert r["category"] == "Autre"


@pytest.mark.parametrize("bad", ["pas de json du tout", "{json casse", "{}"])
def test_parse_invalid_raises(bad):
    with pytest.raises(llm.LLMError):
        llm.parse_recipe_payload(bad)


def test_parse_missing_title_raises():
    with pytest.raises(llm.LLMError):
        llm.parse_recipe_payload(json.dumps({"etapes": ["A"]}))


def test_parse_empty_steps_raises():
    with pytest.raises(llm.LLMError):
        llm.parse_recipe_payload(json.dumps({"titre": "X", "etapes": []}))


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _completion(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_generate_recipe_success():
    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == config.LLM_MODEL
        assert body["messages"][0]["role"] == "system"
        assert body["messages"][1]["content"] == "un hachis parmentier"
        return _completion(CLEAN)

    r = llm.generate_recipe("un hachis parmentier", client=_client(handler))
    assert r["title"] == "Hachis parmentier"


def test_generate_recipe_http_error():
    def handler(request):
        return httpx.Response(500, text="boom")

    with pytest.raises(llm.LLMError):
        llm.generate_recipe("x", client=_client(handler))


def test_generate_recipe_timeout():
    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(llm.LLMError):
        llm.generate_recipe("x", client=_client(handler))


def test_modify_recipe_sends_current_recipe_and_change():
    recipe = {"title": "Hachis parmentier", "category": "Plats principaux",
              "description": "d",
              "ingredients": [{"quantite": "", "unite": "", "nom": "bœuf"}],
              "steps": ["s"], "prep_time": "", "cook_time": "", "servings": ""}
    captured = {}

    def handler(request):
        body = json.loads(request.content)
        captured["body"] = body
        return _completion(CLEAN)

    llm.modify_recipe(recipe, "rends-le végétarien", client=_client(handler))
    user_msg = captured["body"]["messages"][1]["content"]
    assert "Hachis parmentier" in user_msg
    assert "rends-le végétarien" in user_msg
    assert captured["body"]["temperature"] == 0.4