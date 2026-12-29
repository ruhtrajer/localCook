from app import db, images, llm


def test_generate_page_renders(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'name="prompt"' in r.text


def test_generate_success_redirects_and_saves(client, mock_llm, mock_images):
    r = client.post("/generer", data={"prompt": "un hachis parmentier"},
                    follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].startswith("/recettes/")
    recipes = db.list_recipes()
    assert len(recipes) == 1
    assert recipes[0]["prompt"] == "un hachis parmentier"


def test_generate_empty_prompt_400(client, mock_llm, mock_images):
    r = client.post("/generer", data={"prompt": "   "})
    assert r.status_code == 400
    assert db.list_recipes() == []


def test_generate_llm_failure_502(client, mock_images, monkeypatch):
    def boom(prompt, client=None):
        raise llm.LLMError("modèle mort")

    monkeypatch.setattr(llm, "generate_recipe", boom)
    r = client.post("/generer", data={"prompt": "x"})
    assert r.status_code == 502
    assert db.list_recipes() == []


def test_generate_image_failure_still_saves(client, mock_llm, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("openverse down")

    monkeypatch.setattr(images, "fetch_recipe_image", boom)
    r = client.post("/generer", data={"prompt": "x"}, follow_redirects=False)
    assert r.status_code == 302
    assert len(db.list_recipes()) == 1
    assert db.list_recipes()[0]["image_path"] is None