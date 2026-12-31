from app import db, images, llm


def test_generate_page_renders(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'name="prompt"' in r.text


def test_generate_page_offre_le_stream(client):
    r = client.get("/")
    assert 'data-stream="/generer/stream"' in r.text


def test_pages_servent_des_assets_avec_version(client):
    # Le navigateur ne doit jamais servir un app.js/style.css périmé depuis
    # son cache heuristique : les URLs portent la version (mtime des fichiers).
    r = client.get("/")
    assert "/static/app.js?v=" in r.text
    assert "/static/style.css?v=" in r.text


def test_modifier_page_offre_le_stream(client, make_recipe):
    rid = make_recipe()
    r = client.get(f"/recettes/{rid}/modifier")
    assert f'data-stream="/recettes/{rid}/modifier/stream"' in r.text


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


# ---- Routes stream (issue #2 : retours visuels temps réel) ----


def test_generate_stream_success(client, mock_llm, mock_images):
    r = client.post("/generer/stream", data={"prompt": "un hachis parmentier"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "event: phase" in r.text
    assert "event: token" in r.text
    assert "event: done" in r.text
    assert '"url": "/recettes/' in r.text
    recettes = db.list_recipes()
    assert len(recettes) == 1
    assert recettes[0]["prompt"] == "un hachis parmentier"
    assert recettes[0]["title"] == "Hachis parmentier"


def test_generate_stream_annonce_les_cinq_phases(client, mock_llm, mock_images):
    r = client.post("/generer/stream", data={"prompt": "x"})
    assert r.text.count("event: phase") == 5
    assert '"etape": 5' in r.text


def test_generate_stream_empty_prompt_400(client, mock_llm, mock_images):
    r = client.post("/generer/stream", data={"prompt": "   "})
    assert r.status_code == 400
    assert db.list_recipes() == []


def test_generate_stream_llm_failure_emet_erreur(client, mock_images, monkeypatch):
    def boom(prompt, client=None):
        raise llm.LLMError("modèle mort")
        yield  # pour en faire un générateur

    monkeypatch.setattr(llm, "generate_recipe_stream", boom)
    r = client.post("/generer/stream", data={"prompt": "x"})
    # Le flux SSE est établi avant l'appel au modèle : l'échec voyage dedans.
    assert r.status_code == 200
    assert "event: error" in r.text
    assert "pas répondu de façon exploitable" in r.text
    assert "event: done" not in r.text
    assert db.list_recipes() == []


def test_modify_stream_overwrites(client, make_recipe, mock_llm, mock_images):
    rid = make_recipe()
    r = client.post(f"/recettes/{rid}/modifier/stream",
                    data={"modification": "rends-le végétarien"})
    assert r.status_code == 200
    assert "event: done" in r.text
    assert f'"url": "/recettes/{rid}"' in r.text
    rec = db.get_recipe(rid)
    assert rec["title"] == "Hachis parmentier (modifié)"
    assert rec["prompt"] == "rends-le végétarien"


def test_modify_stream_404_unknown(client, mock_llm):
    r = client.post("/recettes/999/modifier/stream", data={"modification": "x"})
    assert r.status_code == 404


def test_modify_stream_empty_400(client, make_recipe, mock_llm):
    rid = make_recipe()
    r = client.post(f"/recettes/{rid}/modifier/stream", data={"modification": "  "})
    assert r.status_code == 400
    assert db.get_recipe(rid)["title"] == "Hachis parmentier"


def test_modify_stream_llm_failure_keeps_recipe(client, make_recipe, monkeypatch):
    rid = make_recipe()

    def boom(recipe, change_prompt, client=None):
        raise llm.LLMError("boom")
        yield

    monkeypatch.setattr(llm, "modify_recipe_stream", boom)
    r = client.post(f"/recettes/{rid}/modifier/stream", data={"modification": "x"})
    assert "event: error" in r.text
    assert db.get_recipe(rid)["title"] == "Hachis parmentier"

def test_catalogue_groups_by_category(client, make_recipe):
    make_recipe(title="Tarte aux pommes", category="Desserts")
    make_recipe(title="Hachis parmentier", category="Plats principaux")
    r = client.get("/recettes")
    assert r.status_code == 200
    assert r.text.index("Hachis parmentier") < r.text.index("Tarte aux pommes")
    assert "Desserts" in r.text and "Plats principaux" in r.text


def test_catalogue_filter_category(client, make_recipe):
    make_recipe(title="Tarte", category="Desserts")
    make_recipe(title="Hachis", category="Plats principaux")
    r = client.get("/recettes", params={"cat": "Desserts"})
    assert "Tarte" in r.text and "Hachis" not in r.text


def test_catalogue_search(client, make_recipe):
    make_recipe(title="Hachis parmentier")  # ingrédients par défaut : « pommes de terre »
    make_recipe(title="Gratin de courgettes",
                ingredients=[{"quantite": "1", "unite": "", "nom": "courgette"}])
    r = client.get("/recettes", params={"q": "courgette"})
    assert "Gratin de courgettes" in r.text
    assert "Hachis parmentier" not in r.text


def test_catalogue_empty_state(client):
    r = client.get("/recettes")
    assert "Aucune recette" in r.text


def test_detail(client, make_recipe):
    rid = make_recipe()
    r = client.get(f"/recettes/{rid}")
    assert r.status_code == 200
    assert "Hachis parmentier" in r.text
    assert "Éplucher" in r.text


def test_detail_404(client):
    assert client.get("/recettes/999").status_code == 404


def test_delete(client, make_recipe):
    rid = make_recipe()
    r = client.post(f"/recettes/{rid}/supprimer", follow_redirects=False)
    assert r.status_code == 302
    assert db.get_recipe(rid) is None
    assert client.post("/recettes/999/supprimer").status_code == 404


def test_modifier_page(client, make_recipe):
    rid = make_recipe()
    r = client.get(f"/recettes/{rid}/modifier")
    assert r.status_code == 200
    assert "Hachis parmentier" in r.text
    assert 'name="modification"' in r.text


def test_modify_overwrites(client, make_recipe, mock_llm, mock_images):
    rid = make_recipe()
    r = client.post(f"/recettes/{rid}/modifier",
                    data={"modification": "rends-le végétarien"}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == f"/recettes/{rid}"
    rec = db.get_recipe(rid)
    assert rec["title"] == "Hachis parmentier (modifié)"
    assert rec["prompt"] == "rends-le végétarien"


def test_modify_empty_400(client, make_recipe, mock_llm):
    rid = make_recipe()
    r = client.post(f"/recettes/{rid}/modifier", data={"modification": "  "})
    assert r.status_code == 400
    assert db.get_recipe(rid)["title"] == "Hachis parmentier"


def test_modify_llm_failure_502_keeps_recipe(client, make_recipe, monkeypatch):
    rid = make_recipe()
    def boom(recipe, change_prompt, client=None):
        raise llm.LLMError("boom")
    monkeypatch.setattr(llm, "modify_recipe", boom)
    r = client.post(f"/recettes/{rid}/modifier", data={"modification": "x"})
    assert r.status_code == 502
    assert db.get_recipe(rid)["title"] == "Hachis parmentier"


def test_modify_404_unknown(client, mock_llm):
    assert client.post("/recettes/999/modifier", data={"modification": "x"}).status_code == 404


def test_imprimer_pdf(client, make_recipe):
    rid = make_recipe()
    r = client.get(f"/recettes/{rid}/imprimer")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert "inline" in r.headers["content-disposition"]


def test_imprimer_404(client):
    assert client.get("/recettes/999/imprimer").status_code == 404


def test_recherche_api(client, make_recipe):
    make_recipe(title="Hachis parmentier")
    make_recipe(title="Tarte aux pommes", category="Desserts")
    r = client.get("/api/recherche", params={"q": "tarte"})
    assert r.status_code == 200
    data = r.json()
    assert data and data[0]["title"] == "Tarte aux pommes"
    assert set(data[0]) == {"id", "title", "category"}


def test_recherche_vide(client, make_recipe):
    make_recipe()
    assert client.get("/api/recherche", params={"q": ""}).json() == []
    assert client.get("/api/recherche").json() == []


def test_recherche_limite_8(client, make_recipe):
    for i in range(10):
        make_recipe(title=f"Recette test {i}")
    data = client.get("/api/recherche", params={"q": "recette test"}).json()
    assert len(data) == 8


def test_erreur_404_page_html(client):
    r = client.get("/recettes/999")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("text/html")
    assert "Recette introuvable" in r.text


def test_erreur_502_page_html(client, monkeypatch):
    def boom(prompt, client=None):
        raise llm.LLMError("modèle mort")
    monkeypatch.setattr(llm, "generate_recipe", boom)
    r = client.post("/generer", data={"prompt": "x"})
    assert r.status_code == 502
    assert r.headers["content-type"].startswith("text/html")
    assert "pas répondu de façon exploitable" in r.text


def test_erreur_400_page_html(client, mock_llm):
    r = client.post("/generer", data={"prompt": "  "})
    assert r.status_code == 400
    assert r.headers["content-type"].startswith("text/html")
    assert "Le prompt ne peut pas être vide" in r.text
