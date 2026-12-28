# localCook — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App web locale mono-utilisateur : générer, stocker, modifier, rechercher et imprimer (A4 1 page) des recettes de cuisine via un LLM local.

**Architecture:** FastAPI + Jinja2 (rendered server-side) + SQLite (stdlib `sqlite3`). Client LLM lemonade (API compatible OpenAI) et Openverse via httpx. PDF A4 via WeasyPrint avec garde-fou 1 page (comptage pymupdf + réduction de police).

**Tech Stack:** Python 3.13, FastAPI, uvicorn, Jinja2, httpx, WeasyPrint, pymupdf, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-localcook-design.md`

## Global Constraints

- LLM : `http://10.192.1.1:13305` (override env `LLM_URL`), modèle `Qwen4-35B-A3B-GGUF-UD-Q4_K_XL` (override env `LLM_MODEL`), endpoint `POST /v1/chat/completions`. Timeout httpx 180 s.
- Catégories fixes exactes : `Entrées`, `Plats principaux`, `Accompagnements`, `Desserts`, `Boissons`, `Autre`. Toute valeur inconnue → `Autre`.
- SQLite via stdlib `sqlite3` uniquement (pas d'ORM) ; `ingredients` et `steps` en JSON TEXT.
- Tous les chemins résolus depuis `PROJECT_ROOT` (= répertoire parent de `app/`) ; données dans `data/` (gitignoré).
- Échec LLM (injoignable, timeout, JSON invalide) → HTTP 502 avec message clair en français ; jamais de 500, jamais de demi-enregistrement.
- Échec image → `image_path=None` + placeholder ; la sauvegarde de la recette a toujours lieu.
- Image : récupération séquentielle, timeout global ≤ 12 s, 3 URLs candidates max. À la modification, l'image existante est conservée.
- Impression : `@page { size: A4; margin: 12mm }` ; si > 1 page, réduction `font-size` ×0.9 par itération, max 5 itérations (comptage via pymupdf).
- Recherche : `LIKE` sur `title` et `ingredients`, insensible à la casse, 8 suggestions max, debounce 200 ms côté client.
- Palette : fond `#FDF6EC`, terracotta `#E07A5F`, olive `#81B29A`, moutarde `#F2CC8F`, texte `#3D405B`.
- **Aucun appel réseau dans les tests** : mocks LLM/Openverse (monkeypatch ou `httpx.MockTransport`).
- Python 3.13.5 sans pip système ni ensurepip : venv `--without-pip` puis bootstrap `get-pip.py`. Dépendances : fastapi, uvicorn, jinja2, httpx, weasyprint, pymupdf, pytest.
- Lancement : `./venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- Modification = écrasement de la recette originale.
- Travail directement sur `main` (décision consignée juin) ; messages de commit en français.
- Les attributs de `config.py` (`DB_PATH`, `IMAGES_DIR`, `LLM_URL`, `LLM_MODEL`) sont lus **au moment de l'appel** (`config.DB_PATH`, pas `from app.config import DB_PATH`) pour que les tests puissent les monkeypatcher.

## Review Focus

Les classes d'entrées les plus susceptibles de mordre un utilisateur, et le test qui les fixe :

1. **Sortie LLM malformée** (fences ```json, prose autour du JSON) → la recette doit quand même être extraite. → Tâche 3 : tests `parse` fenced / prose.
2. **Serveur LLM injoignable ou réponse invalide** → 502 français clair, aucune recette enregistrée. → Tâches 3 + 6 : tests `LLMError` et route 502.
3. **Openverse indisponible ou lent** → recette enregistrée avec placeholder, génération bornée. → Tâches 4 + 6 : tests échec image / « échec image ≠ échec génération ».
4. **Prompt ou demande de modification vide** → 400, aucun appel LLM. → Tâches 6 + 8 : tests 400.
5. **Recette très longue** → l'impression reste sur 1 page A4. → Tâche 5 : test dense.

(En complément : caractères spéciaux en recherche → pas d'erreur SQL, Tâche 2.)

## File Structure

```
localCook/
├── app/
│   ├── __init__.py
│   ├── config.py        # chemins, LLM_URL/LLM_MODEL, CATEGORIES, normalize_category
│   ├── db.py            # sqlite3 : schéma, CRUD, recherche LIKE
│   ├── llm.py           # SYSTEM_PROMPT, parsing défensif, generate/modify via httpx
│   ├── images.py        # Openverse : recherche + téléchargement borné
│   ├── pdf.py           # WeasyPrint : impression.html → PDF A4 1 page
│   ├── main.py          # FastAPI : lifespan (init_db), routes, static
│   ├── templates/       # base, generer, catalogue, detail, modifier, impression
│   └── static/          # style.css, app.js
├── tests/               # conftest.py + test_config, test_db, test_llm, test_images, test_pdf, test_routes
├── data/                # localCook.db, images/ (gitignoré)
├── requirements.txt
├── .gitignore
└── README.md
```

**Forme du dict « recette » (interne, partout)** : `id, title, category, description, prompt, ingredients (list[{quantite, unite, nom}]), steps (list[str]), prep_time, cook_time, servings, image_path (str|None), created_at, updated_at`. `create_recipe` reçoit sans `id`/`image_path`/horodatages.

---

### Task 1: Scaffolding + config

**Files:**
- Create: `.gitignore`, `requirements.txt`, `app/__init__.py`, `app/config.py`, `tests/test_config.py`

**Interfaces:**
- Produces: `config.PROJECT_ROOT`, `config.DATA_DIR`, `config.DB_PATH`, `config.IMAGES_DIR`, `config.TEMPLATES_DIR`, `config.STATIC_DIR`, `config.LLM_URL`, `config.LLM_MODEL`, `config.CATEGORIES` (list), `config.normalize_category(value: str | None) -> str`.

- [ ] **Step 1: Bootstrapper l'environnement**

```bash
cd /home/ruhtrajer/Documents/repo/codageAgentLocal/localCook
python3 -m venv --without-pip venv
curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
./venv/bin/python /tmp/get-pip.py
```

Attendu : `./venv/bin/python -m pip --version` répond.

- [ ] **Step 2: Écrire `requirements.txt` et `.gitignore`**

`requirements.txt` : `fastapi`, `uvicorn`, `jinja2`, `httpx`, `weasyprint`, `pymupdf`, `pytest` (sans version pin). Installer : `./venv/bin/python -m pip install -r requirements.txt`.
`.gitignore` : `venv/`, `data/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`.

- [ ] **Step 3: Écrire le test échouant `tests/test_config.py`**

```python
from app import config

def test_normalize_category_exact():
    assert config.normalize_category("Desserts") == "Desserts"

def test_normalize_category_case_insensitive():
    assert config.normalize_category("PLATS PRINCIPAUX") == "Plats principaux"

def test_normalize_category_accent_insensitive():
    assert config.normalize_category("entrees") == "Entrées"
    assert config.normalize_category("Boissons ") == "Boissons"

def test_normalize_category_unknown_is_autre():
    assert config.normalize_category("salé") == "Autre"
    assert config.normalize_category(None) == "Autre"
    assert config.normalize_category("") == "Autre"

def test_categories_list():
    assert config.CATEGORIES == ["Entrées", "Plats principaux", "Accompagnements",
                                 "Desserts", "Boissons", "Autre"]

def test_paths_relative_to_project_root():
    assert config.PROJECT_ROOT == config.DB_PATH.parent.parent
    assert config.DATA_DIR.name == "data"
    assert config.DB_PATH.name == "localCook.db"
    assert config.IMAGES_DIR == config.DATA_DIR / "images"
```

- [ ] **Step 4: Lancer le test, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_config.py -q`
Expected: FAIL (`ModuleNotFoundError: app.config` ou attribute errors).

- [ ] **Step 5: Implémenter `app/config.py`**

`PROJECT_ROOT = Path(__file__).resolve().parent.parent` ; `DATA_DIR = PROJECT_ROOT / "data"` ; `DB_PATH = DATA_DIR / "localCook.db"` ; `IMAGES_DIR = DATA_DIR / "images"` ; `TEMPLATES_DIR = PROJECT_ROOT / "app" / "templates"` ; `STATIC_DIR = PROJECT_ROOT / "app" / "static"` ; `LLM_URL = os.environ.get("LLM_URL", "http://10.192.1.1:13305")` ; `LLM_MODEL = os.environ.get("LLM_MODEL", "Qwen4-35B-A3B-GGUF-UD-Q4_K_XL")` ; `CATEGORIES` = liste exacte ci-dessus.
`normalize_category(value)` : `None`/vide → `"Autre"` ; sinon retirer les accents (`unicodedata.normalize("NFD", s)`, supprimer les combining marks), `casefold()`, comparer à chaque catégorie normalisée de même manière ; match → la catégorie canonique ; sinon `"Autre"`.
Créer aussi `app/__init__.py` (vide).

- [ ] **Step 6: Lancer le test, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_config.py -q`
Expected: PASS (6 tests).

- [ ] **Step 7: Commit**

```bash
git add .gitignore requirements.txt app/ tests/
git commit -m "feat: scaffolding projet et configuration (chemins, catégories, LLM)"
```

---

### Task 2: Couche base de données

**Files:**
- Create: `app/db.py`, `tests/test_db.py`

**Interfaces:**
- Consumes: `config.DB_PATH`, `config.CATEGORIES`.
- Produces: `init_db(db_path: Path | None = None) -> None` ; `create_recipe(data: dict, db_path: Path | None = None) -> int` ; `get_recipe(recipe_id: int, db_path: Path | None = None) -> dict | None` ; `list_recipes(category: str | None = None, query: str | None = None, limit: int | None = None, db_path: Path | None = None) -> list[dict]` ; `update_recipe(recipe_id: int, data: dict, db_path: Path | None = None) -> bool` ; `delete_recipe(recipe_id: int, db_path: Path | None = None) -> bool`.
- `data` (create/update) : clés `title, category, description, prompt, ingredients (list), steps (list), prep_time, cook_time, servings`. `ingredients`/`steps` sérialisés en JSON TEXT ; `get_recipe`/`list_recipes` les désérialisent en listes.
- `list_recipes` : tri par ordre fixe des catégories (`config.CATEGORIES`), puis `title` ; `query` = LIKE insensible à la casse sur `title` ET `ingredients` ; `category` filtre exact ; `limit` optionnel.
- `update_recipe` écrase tous les champs éditables + `prompt`, remet `updated_at` à maintenant (ISO 8601), conserve `image_path`/`created_at` ; renvoie False si id inconnu.

- [ ] **Step 1: Écrire le test échouant `tests/test_db.py`**

```python
import json
import pytest
from app import db

DATA = dict(title="Hachis parmentier", category="Plats principaux",
            description="Classique.", prompt="un bon hachis",
            ingredients=[{"quantite": "500 g", "unite": "", "nom": "pommes de terre"}],
            steps=["Éplucher", "Cuire"], prep_time="20 min", cook_time="45 min",
            servings="4")

@pytest.fixture
def db_path(tmp_path):
    p = tmp_path / "t.db"
    db.init_db(p)
    return p

def test_create_get_roundtrip(db_path):
    rid = db.create_recipe(DATA, db_path)
    r = db.get_recipe(rid, db_path)
    assert r["title"] == "Hachis parmentier"
    assert r["ingredients"][0]["nom"] == "pommes de terre"
    assert r["steps"] == ["Éplucher", "Cuire"]
    assert r["image_path"] is None
    assert r["created_at"] and r["updated_at"]

def test_get_unknown_returns_none(db_path):
    assert db.get_recipe(999, db_path) is None

def test_list_orders_by_category_then_title(db_path):
    d = dict(DATA, category="Desserts", title="Tarte")
    db.create_recipe(d, db_path)
    db.create_recipe(DATA, db_path)
    ids = [r["id"] for r in db.list_recipes(db_path=db_path)]
    cats = [r["category"] for r in db.list_recipes(db_path=db_path)]
    assert cats == ["Plats principaux", "Desserts"]
    assert ids  # ordre déterministe

def test_list_filter_category(db_path):
    db.create_recipe(dict(DATA, category="Desserts", title="Tarte"), db_path)
    db.create_recipe(DATA, db_path)
    assert [r["title"] for r in db.list_recipes(category="Desserts", db_path=db_path)] == ["Tarte"]

def test_search_on_title_and_ingredients(db_path):
    db.create_recipe(DATA, db_path)
    assert len(db.list_recipes(query="hachis", db_path=db_path)) == 1
    assert len(db.list_recipes(query="pommes", db_path=db_path)) == 1
    assert db.list_recipes(query="inexistant", db_path=db_path) == []

def test_search_special_chars_no_crash(db_path):
    db.create_recipe(DATA, db_path)
    assert db.list_recipes(query="o'clock %_", db_path=db_path) == []

def test_update_overwrites(db_path):
    rid = db.create_recipe(DATA, db_path)
    new = dict(DATA, title="Hachis végétarien", steps=["A"])
    assert db.update_recipe(rid, new, db_path) is True
    r = db.get_recipe(rid, db_path)
    assert r["title"] == "Hachis végétarien"
    assert r["steps"] == ["A"]
    assert db.update_recipe(999, new, db_path) is False

def test_delete(db_path):
    rid = db.create_recipe(DATA, db_path)
    assert db.delete_recipe(rid, db_path) is True
    assert db.get_recipe(rid, db_path) is None
    assert db.delete_recipe(rid, db_path) is False
```

- [ ] **Step 2: Lancer le test, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_db.py -q`
Expected: FAIL (`ModuleNotFoundError: app.db`).

- [ ] **Step 3: Implémenter `app/db.py`**

Connexion `sqlite3.connect(db_path or config.DB_PATH)` à chaque appel (pas de pool) ; `row_factory = sqlite3.Row`. `init_db` crée le dossier parent et la table `recipes` (colonnes du modèle de données, `ingredients TEXT NOT NULL`, `steps TEXT NOT NULL`). `create_recipe` : `json.dumps` pour ingredients/steps, horodatages `datetime.now(timezone.utc).isoformat()`, retourne `lastrowid`. Les fonctions lisent `config.DB_PATH` au moment de l'appel. LIKE : `f"%{query}%"` en paramètre (requêtes paramétrées), `LOWER()` des deux côtés pour l'insensibilité ; recherche aussi dans la colonne JSON `ingredients` (le LIKE porte sur le texte brut — décision juin).

- [ ] **Step 4: Lancer le test, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_db.py -q`
Expected: PASS (8 tests).

- [ ] **Step 5: Commit**

```bash
git add app/db.py tests/test_db.py
git commit -m "feat: couche SQLite (CRUD recettes, recherche LIKE, écrasement)"
```

---

### Task 3: Client LLM + parsing défensif

**Files:**
- Create: `app/llm.py`, `tests/test_llm.py`

**Interfaces:**
- Consumes: `config.LLM_URL`, `config.LLM_MODEL`, `config.normalize_category`.
- Produces: `LLMError(Exception)` ; `SYSTEM_PROMPT: str` ; `parse_recipe_payload(text: str) -> dict` ; `generate_recipe(prompt: str, client: httpx.Client | None = None) -> dict` ; `modify_recipe(recipe: dict, change_prompt: str, client: httpx.Client | None = None) -> dict`.
- `parse_recipe_payload` retourne un dict à clés **anglaises** : `title, category, description, ingredients, steps, prep_time, cook_time, servings` (mapping depuis les clés françaises du JSON LLM : `titre, categorie, description, ingredients, etapes, temps_preparation, temps_cuisson, portions`). `category` normalisée via `normalize_category`. Lève `LLMError` si : aucun JSON extractible, `titre` absent/vide, `etapes` absent/non-liste/vide. `ingredients` absent → `[]` ; chaque ingrédient normalisé en `{quantite, unite, nom}` (chaînes vides par défaut).
- Extraction : retirer les fences ```json/``` ; prendre du premier `{` au dernier `}` ; `json.loads`.

- [ ] **Step 1: Écrire le test échouant `tests/test_llm.py`**

```python
import json
import pytest
import httpx
from app import llm

CLEAN = json.dumps({"titre": "Hachis parmentier", "categorie": "plats principaux",
                    "description": "Classique", "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"}],
                    "etapes": ["Éplucher", "Cuire"], "temps_preparation": "20 min",
                    "temps_cuisson": "45 min", "portions": "4"})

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

def test_generate_recipe_success():
    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == llm_llm_model()
        assert body["messages"][0]["role"] == "system"
        assert body["messages"][1]["content"] == "un hachis parmentier"
        return httpx.Response(200, json={"choices": [{"message": {"content": CLEAN}}]})
    r = llm.generate_recipe("un hachis parmentier", client=_client(handler))
    assert r["title"] == "Hachis parmentier"

def llm_llm_model():
    from app import config
    return config.LLM_MODEL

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
              "description": "d", "ingredients": [{"quantite": "", "unite": "", "nom": "bœuf"}],
              "steps": ["s"], "prep_time": "", "cook_time": "", "servings": ""}
    captured = {}
    def handler(request):
        body = json.loads(request.content)
        captured["body"] = body
        return httpx.Response(200, json={"choices": [{"message": {"content": CLEAN}}]})
    llm.modify_recipe(recipe, "rends-le végétarien", client=_client(handler))
    user_msg = captured["body"]["messages"][1]["content"]
    assert "Hachis parmentier" in user_msg
    assert "rends-le végétarien" in user_msg
    assert captured["body"]["temperature"] == 0.4
```

- [ ] **Step 2: Lancer le test, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_llm.py -q`
Expected: FAIL (`ModuleNotFoundError: app.llm`).

- [ ] **Step 3: Implémenter `app/llm.py`**

`SYSTEM_PROMPT` (texte exact, recopié de la spec) :

> Tu es un chef cuisinier français. Réponds uniquement par un objet JSON strict, sans texte autour, de la forme : {"titre": ..., "categorie": ..., "description": ..., "ingredients": [{"quantite": ..., "unite": ..., "nom": ...}], "etapes": [...], "temps_preparation": ..., "temps_cuisson": ..., "portions": ...}. Choisis la catégorie parmi : Entrées, Plats principaux, Accompagnements, Desserts, Boissons, Autre.

`chat(messages, temperature, client)` : `httpx.Client` fourni sinon client neuf (timeout 180 s) ; `POST {config.LLM_URL}/v1/chat/completions` avec `model=config.LLM_MODEL` ; lit `config.LLM_URL`/`config.LLM_MODEL` au moment de l'appel ; non-200 / `httpx.HTTPError` / JSON de réponse invalide → `LLMError` ; retourne `choices[0].message.content`. `generate_recipe` : temperature 0.7, messages system + user(prompt brut). `modify_recipe` : temperature 0.4, user = « Voici la recette actuelle (JSON) : » + `json.dumps` de la recette (sans `id` ni horodatages) + «\nApplique cette modification : » + change_prompt. Les deux passent le contenu par `parse_recipe_payload`.

- [ ] **Step 4: Lancer le test, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_llm.py -q`
Expected: PASS (11 tests).

- [ ] **Step 5: Commit**

```bash
git add app/llm.py tests/test_llm.py
git commit -m "feat: client LLM lemonade et parsing JSON défensif"
```

---
### Task 4: Images Openverse

**Files:**
- Create: `app/images.py`, `tests/test_images.py`

**Interfaces:**
- Produces: `fetch_recipe_image(title: str, ingredients: list[dict], dest_dir: Path, recipe_id: int, client: httpx.Client | None = None, total_timeout: float = 12.0, max_candidates: int = 3) -> Path | None`.
- Comportement : requête `GET https://api.openverse.org/v1/images/?q=<titre + 3 premiers noms d'ingrédients>&page_size=5` ; pour chaque résultat (max `max_candidates` téléchargements tentés), `GET` de l'URL `thumbnail` puis `url` ; premier téléchargement réussi (200 + octets) écrit dans `dest_dir/<recipe_id>.<ext>` (extension déduite du `Content-Type` : image/jpeg→jpg, image/png→png, défaut jpg) ; retourne le `Path`. Toute erreur (HTTP, réseau, budget temps dépassé via `time.monotonic()`) → `None`, jamais d'exception.

- [ ] **Step 1: Écrire le test échouant `tests/test_images.py`**

```python
import httpx
from pathlib import Path
from app import images

def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))

SEARCH_OK = {"results": [{"thumbnail": "https://img.test/a.jpg", "url": "https://img.test/a.jpg"},
                          {"thumbnail": "https://img.test/b.jpg", "url": "https://img.test/b.jpg"}]}

def test_fetch_success_second_candidate(tmp_path):
    calls = []
    def handler(request):
        calls.append(str(request.url))
        if "openverse" in str(request.url):
            return httpx.Response(200, json=SEARCH_OK)
        if "a.jpg" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, content=b"\xff\xd8fakejpeg", headers={"Content-Type": "image/jpeg"})
    p = images.fetch_recipe_image("Tarte", [{"nom": "pommes"}], tmp_path, 1, client=_client(handler))
    assert p is not None and p.exists() and p.suffix == ".jpg"
    assert p.parent == tmp_path and p.name.startswith("1.")

def test_fetch_all_fail_returns_none(tmp_path):
    def handler(request):
        if "openverse" in str(request.url):
            return httpx.Response(200, json=SEARCH_OK)
        return httpx.Response(500)
    assert images.fetch_recipe_image("X", [], tmp_path, 2, client=_client(handler)) is None

def test_fetch_search_error_returns_none(tmp_path):
    def handler(request):
        return httpx.Response(503)
    assert images.fetch_recipe_image("X", [], tmp_path, 3, client=_client(handler)) is None

def test_fetch_candidate_cap(tmp_path):
    many = {"results": [{"thumbnail": f"https://img.test/{i}.jpg", "url": f"https://img.test/{i}.jpg"} for i in range(5)]}
    downloads = []
    def handler(request):
        if "openverse" in str(request.url):
            return httpx.Response(200, json=many)
        downloads.append(str(request.url))
        return httpx.Response(500)
    images.fetch_recipe_image("X", [], tmp_path, 4, client=_client(handler))
    assert len(downloads) <= 3
```

- [ ] **Step 2: Lancer le test, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_images.py -q`
Expected: FAIL (`ModuleNotFoundError: app.images`).

- [ ] **Step 3: Implémenter `app/images.py`**

`deadline = time.monotonic() + total_timeout` ; à chaque itération vérifier `time.monotonic() < deadline`. Tout dans un `try/except (httpx.HTTPError, OSError, ValueError)` global → `None`. Client fourni sinon client neuf (timeout 10 s par requête). `dest_dir.mkdir(parents=True, exist_ok=True)` avant écriture.

- [ ] **Step 4: Lancer le test, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_images.py -q`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add app/images.py tests/test_images.py
git commit -m "feat: illustrations Openverse avec repli gracieux"
```

---

### Task 5: PDF A4 (WeasyPrint + garde-fou 1 page)

**Files:**
- Create: `app/pdf.py`, `app/templates/impression.html`, `tests/test_pdf.py`

**Interfaces:**
- Consumes: `config.TEMPLATES_DIR`.
- Produces: `render_recipe_pdf(recipe: dict) -> bytes` — `recipe` au format interne (clé `image_path` optionnelle : fichier existant → `<img src="file://...">`, sinon placeholder). Template Jinja2 `impression.html` rendu avec `recipe` + `font_pt` (points) ; CSS `@page { size: A4; margin: 12mm }` ; corps en 2 colonnes (ingrédients | étapes) ; en-tête titre + badges (catégorie, temps, portions) ; pied de page discret. Boucle : `fitz.open(stream=pdf, filetype="pdf").page_count` ; si > 1 page, `font_pt *= 0.9`, re-rendu, max 5 itérations ; retourne les bytes.

- [ ] **Step 1: Écrire le test échouant `tests/test_pdf.py`**

```python
import fitz
from app import pdf

def _recipe(**over):
    base = {"id": 1, "title": "Hachis parmentier", "category": "Plats principaux",
            "description": "Un classique familial.",
            "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"},
                            {"quantite": "400 g", "unite": "", "nom": "bœuf haché"}],
            "steps": ["Éplucher les pommes de terre.", "Cuire la viande.", "Monter au plat."],
            "prep_time": "20 min", "cook_time": "45 min", "servings": "4",
            "image_path": None, "created_at": "2026-12-28T00:00:00", "updated_at": "2026-12-28T00:00:00"}
    base.update(over)
    return base

def test_render_pdf_normal_is_one_page():
    data = pdf.render_recipe_pdf(_recipe())
    assert data.startswith(b"%PDF")
    assert fitz.open(stream=data, filetype="pdf").page_count == 1

def test_render_pdf_dense_is_one_page():
    dense = _recipe(
        ingredients=[{"quantite": "100 g", "unite": "", "nom": f"ingrédient {i}"} for i in range(40)],
        steps=[f"Étape détaillée numéro {i} avec une phrase assez longue pour remplir la page." for i in range(30)])
    data = pdf.render_recipe_pdf(dense)
    assert fitz.open(stream=data, filetype="pdf").page_count == 1

def test_render_pdf_with_image(tmp_path):
    # petit PNG 1x1 valide, généré sans dépendance externe
    import struct, zlib
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    img = tmp_path / "1.png"
    img.write_bytes(png)
    data = pdf.render_recipe_pdf(_recipe(image_path=str(img)))
    assert fitz.open(stream=data, filetype="pdf").page_count == 1
```

- [ ] **Step 2: Lancer le test, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_pdf.py -q`
Expected: FAIL (`ModuleNotFoundError: app.pdf`).

- [ ] **Step 3: Implémenter `app/pdf.py` et `app/templates/impression.html`**

`render_recipe_pdf` : Jinja2 `Environment(loader=FileSystemLoader(config.TEMPLATES_DIR), autoescape=True)` ; `font_pt = 11.0` ; boucle max 6 rendus : `HTML(string=template.render(recipe=recipe, font_pt=font_pt)).write_pdf()` → bytes ; si `page_count == 1` ou 5 réductions effectuées → retour. Template : HTML autonome (pas de base.html), styles inline dans `<style>`, `body { font-size: {{ font_pt }}pt }`, image optionnelle en haut (max-height 90px), 2 colonnes via `display: flex`, ingredients en `<ul>` compact, steps en `<ol>`.

- [ ] **Step 4: Lancer le test, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_pdf.py -q`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add app/pdf.py app/templates/impression.html tests/test_pdf.py
git commit -m "feat: impression PDF A4 une page avec garde-fou de réduction"
```

---

### Task 6: App FastAPI — squelette, base, flux de génération

**Files:**
- Create: `app/main.py`, `app/templates/base.html`, `app/templates/generer.html`, `app/static/style.css`, `app/static/app.js`, `tests/conftest.py`, `tests/test_routes.py`

**Interfaces:**
- Consumes: `db`, `llm`, `images`, `config`.
- Produces: application FastAPI `app` (mount `/static`, lifespan `init_db`) ; routes `GET /` (page générer) et `POST /generer` (form field `prompt`) ; `base.html` avec bloc `content`, menu latéral (titre, liens Générer/Catalogue, champ recherche `#search-input` + conteneur `#search-suggestions`) — le dropdown est câblé en tâche 9 ; fixtures conftest : `client` (TestClient, DB tmp), `mock_llm`, `mock_images`, fabrique `make_recipe`.
- **Important** : `main.py` importe les modules (`from app import db, llm, images, pdf, config`) et appelle `llm.generate_recipe(...)`, `images.fetch_recipe_image(...)` — jamais `from app.llm import generate_recipe` — pour que le monkeypatch des tests fonctionne.
- `POST /generer` : `prompt = (await request.form()).get("prompt", "")` (urlencoded, pas besoin de python-multipart) ; vide/whitespace → `HTTPException(400, "Le prompt ne peut pas être vide.")` ; `llm.LLMError` → `HTTPException(502, "Génération impossible : le modèle local n'a pas répondu de façon exploitable.")` ; succès → `db.create_recipe` (avec `prompt`), puis `images.fetch_recipe_image` dans un `try/except Exception` → `image_path` ou None ; `RedirectResponse(f"/recettes/{id}", 302)`.

- [ ] **Step 1: Écrire `tests/conftest.py`**

```python
import pytest
from fastapi.testclient import TestClient
from app import config, db, llm, images, main

FAKE_RECIPE = {"title": "Hachis parmentier", "category": "Plats principaux",
               "description": "Classique.", 
               "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"}],
               "steps": ["Éplucher", "Cuire"], "prep_time": "20 min", "cook_time": "45 min",
               "servings": "4"}

@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    db.init_db()

@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c

@pytest.fixture
def mock_llm(monkeypatch):
    monkeypatch.setattr(llm, "generate_recipe", lambda prompt, client=None: dict(FAKE_RECIPE))
    def _modify(recipe, change_prompt, client=None):
        out = dict(recipe)
        out["title"] = "Hachis parmentier (modifié)"
        return out
    monkeypatch.setattr(llm, "modify_recipe", _modify)

@pytest.fixture
def mock_images(monkeypatch):
    monkeypatch.setattr(images, "fetch_recipe_image", lambda *a, **k: None)

@pytest.fixture
def make_recipe():
    def _make(**over):
        data = {**FAKE_RECIPE, "prompt": "p", **over}
        return db.create_recipe(data)
    return _make
```

- [ ] **Step 2: Écrire le test échouant `tests/test_routes.py` (partie génération)**

```python
from app import db, llm

def test_generate_page_renders(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'name="prompt"' in r.text

def test_generate_success_redirects_and_saves(client, mock_llm, mock_images):
    r = client.post("/generer", data={"prompt": "un hachis parmentier"}, follow_redirects=False)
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
```

- [ ] **Step 3: Lancer le test, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: FAIL (`ModuleNotFoundError: app.main`).

- [ ] **Step 4: Implémenter `app/main.py`, templates et static**

`main.py` : `app = FastAPI(lifespan=lifespan)` ; lifespan appelle `db.init_db()` AU DÉMARRAGE (le correctif de juin : sans cela, « no such table ») ; `Jinja2Templates(config.TEMPLATES_DIR)` ; `app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")`. Routes de cette tâche : `GET /` → `TemplateResponse("generer.html")` ; `POST /generer` selon l'interface ci-dessus.
`base.html` : layout 2 colonnes (aside fixe + main), `{% block content %}`, liens `/` et `/recettes`, champ recherche + `#search-suggestions` (vide pour l'instant), `{% block head %}` pour les styles.
`generer.html` : étend base, `<h1>Générer une recette</h1>`, `<form method="post" action="/generer">` avec `<textarea name="prompt" required>` et bouton `🍳 Générer`, `<div id="gen-status">` pour le spinner.
`app.js` : au submit du formulaire de génération, désactiver le bouton et afficher « Génération en cours… » dans `#gen-status`.
`style.css` : variables CSS de la palette (`--fond:#FDF6EC; --terracotta:#E07A5F; --olive:#81B29A; --moutarde:#F2CC8F; --texte:#3D405B`), layout sidebar/main, cartes de base, boutons arrondis, typographie système.

- [ ] **Step 5: Lancer le test, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: PASS (5 tests).

- [ ] **Step 6: Commit**

```bash
git add app/main.py app/templates/ app/static/ tests/
git commit -m "feat: app FastAPI, menu latéral et flux de génération"
```

---

### Task 7: Catalogue, fiche détail, suppression

**Files:**
- Create: `app/templates/catalogue.html`, `app/templates/detail.html`
- Modify: `app/main.py` (routes), `app/static/style.css` (cartes, badges, puces), `tests/test_routes.py` (ajouts)

**Interfaces:**
- Consumes: `db.list_recipes`, `db.get_recipe`, `db.delete_recipe`.
- Produces: routes `GET /recettes` (params optionnels `cat`, `q`), `GET /recettes/{recipe_id:int}`, `POST /recettes/{recipe_id:int}/supprimer`.
- `GET /recettes` : toutes les recettes groupées par catégorie dans l'ordre `config.CATEGORIES` (seules les catégories non vides, sauf si filtre `cat`), filtres combinables `cat` (exact) et `q` (LIKE via `db.list_recipes`). Si `cat` fournie : n'afficher que cette catégorie.
- `GET /recettes/{id}` : 404 (`HTTPException(404, "Recette introuvable.")`) si absente.
- `POST /recettes/{id}/supprimer` : suppression, 404 si absente, sinon `RedirectResponse("/recettes", 302)`.
- `catalogue.html` : puces de catégories (liens `?cat=…`, active si filtre), grille de cartes (image si `image_path` sinon placeholder coloré avec l'initiale du titre, titre, badge catégorie, temps de préparation), état vide « Aucune recette pour l'instant — génère la première ! ».
- `detail.html` : image ou placeholder, titre, badges (catégorie, temps prépa, temps cuisson, portions), description, `<ul>` ingrédients (quantité + unité + nom), `<ol>` étapes, boutons « ✏️ Modifier » (lien `/recettes/{id}/modifier`), « 🖨️ Imprimer » (lien `/recettes/{id}/imprimer`, nouvelle tab), « 🗑️ Supprimer » (form POST + `onsubmit="return confirm(...)"`).

- [ ] **Step 1: Ajouter les tests échouants à `tests/test_routes.py`**

```python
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
```

- [ ] **Step 2: Lancer les tests, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: FAIL (404 sur les nouvelles routes).

- [ ] **Step 3: Implémenter routes + templates + styles**

Grouper côté route : `db.list_recipes(category=cat, query=q)` puis construire un dict `{catégorie: [recettes]}` dans l'ordre `config.CATEGORIES` pour le template (le tri par catégorie puis titre est déjà garanti par `db.list_recipes`). Le LIKE sur les ingrédients est déjà couvert en tâche 2 (`test_search_on_title_and_ingredients`) ; `test_catalogue_search` teste le filtre bout-en-bout.

- [ ] **Step 4: Lancer les tests, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: PASS (12 tests au total).

- [ ] **Step 5: Commit**

```bash
git add app/main.py app/templates/ app/static/ tests/test_routes.py
git commit -m "feat: catalogue structuré, fiche recette et suppression"
```

---

### Task 8: Modification par prompt

**Files:**
- Create: `app/templates/modifier.html`
- Modify: `app/main.py`, `tests/test_routes.py` (ajouts)

**Interfaces:**
- Consumes: `db.get_recipe`, `db.update_recipe`, `llm.modify_recipe`.
- Produces: routes `GET /recettes/{recipe_id:int}/modifier` (formulaire) et `POST /recettes/{recipe_id:int}/modifier` (form field `modification`).
- `GET` : 404 si absente ; rendu `modifier.html` avec résumé de la recette + `<textarea name="modification" required>`.
- `POST` : `modification` vide/whitespace → 400 ; 404 si recette absente ; `llm.LLMError` → 502 (recette inchangée) ; succès → `db.update_recipe(rid, parsed, ...)` où `parsed` provient de `llm.modify_recipe` (clés anglaises) + `prompt=modification` ; `image_path` conservé (update_recipe ne le touche pas) ; `RedirectResponse(f"/recettes/{rid}", 302)`.

- [ ] **Step 1: Ajouter les tests échouants à `tests/test_routes.py`**

```python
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
```

- [ ] **Step 2: Lancer les tests, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: FAIL (404 sur les routes modifier).

- [ ] **Step 3: Implémenter routes + `modifier.html`**

`modifier.html` étend `base.html` : résumé (titre, catégorie), `<form method="post">` avec textarea `modification` (placeholder « Décris la modification souhaitée, ex : rends cette recette végétarienne ») et bouton « Appliquer les modifications ». Ordre dans la route POST : vérifier l'existence de la recette (404) AVANT d'appeler le LLM ; appeler `llm.modify_recipe(rec, modification)` ; sur succès `db.update_recipe(rid, {**parsed, "prompt": modification})`.

- [ ] **Step 4: Lancer les tests, vérifier le succès**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: PASS (17 tests au total).

- [ ] **Step 5: Commit**

```bash
git add app/main.py app/templates/ tests/test_routes.py
git commit -m "feat: modification de recette par prompt (écrasement)"
```

---

### Task 9: Impression PDF + recherche avec suggestions + finitions

**Files:**
- Modify: `app/main.py` (routes imprimer + api recherche), `app/static/app.js` (dropdown recherche), `app/static/style.css` (dropdown, finitions), `tests/test_routes.py` (ajouts)

**Interfaces:**
- Consumes: `pdf.render_recipe_pdf`, `db.list_recipes`.
- Produces: routes `GET /recettes/{recipe_id:int}/imprimer` et `GET /api/recherche`.
- `/imprimer` : 404 si absente ; sinon `Response(pdf_bytes, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="recette-{id}.pdf"'})`.
- `/api/recherche?q=` : `q` vide → `[]` ; sinon `db.list_recipes(query=q, limit=8)` → JSON `[{id, title, category}]`.

- [ ] **Step 1: Ajouter les tests échouants à `tests/test_routes.py`**

```python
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
```

- [ ] **Step 2: Lancer les tests, vérifier l'échec**

Run: `./venv/bin/python -m pytest tests/test_routes.py -q`
Expected: FAIL (404 sur les nouvelles routes).

- [ ] **Step 3: Implémenter routes + JS recherche + finitions CSS**

Routes dans `main.py` selon l'interface. `app.js` : écoute `input` sur `#search-input`, debounce 200 ms (`setTimeout`/`clearTimeout`), `fetch("/api/recherche?q=...")`, rendu du dropdown dans `#search-suggestions` (une ligne par suggestion : titre + badge catégorie ; clic → `location = "/recettes/" + id` ; `Escape`/clic ailleurs → fermer) ; touche Entrée sur le champ → `location = "/recettes?q=" + encodeURIComponent(value)`. Finitions `style.css` : dropdown positionné sous le champ (fond blanc, ombre, arrondi), espacements finitions des pages vides/erreurs, hover des cartes.

- [ ] **Step 4: Lancer la suite complète**

Run: `./venv/bin/python -m pytest tests/ -q`
Expected: PASS (tous les tests, ~45).

- [ ] **Step 5: Commit**

```bash
git add app/main.py app/static/ tests/test_routes.py
git commit -m "feat: impression A4, recherche avec suggestions et finitions"
```

---

### Task 10: README + vérification finale

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: tout le projet.

- [ ] **Step 1: Réécrire `README.md` (français)**

Sections : présentation (livre de cuisine assisté par IA local) ; prérequis (Python 3.13+, lemonade-server joignable) ; installation (`python3 -m venv --without-pip venv`, bootstrap get-pip, `pip install -r requirements.txt`) ; configuration (`LLM_URL`, `LLM_MODEL` optionnels) ; lancement (`./venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000`) ; tests (`./venv/bin/python -m pytest tests/ -q`) ; utilisation (générer, catalogue, modifier, imprimer).

- [ ] **Step 2: Vérification finale complète**

```bash
./venv/bin/python -m pytest tests/ -q
./venv/bin/python -c "from app.main import app; print('app OK')"
git status --short
```

Attendu : suite verte, import OK, arbre propre (seuls les fichiers suivis).

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: README d'installation et d'utilisation"
```

---

## Notes d'exécution

- Ordre strict des tâches (dépendances d'interfaces).
- Chaque tâche se termine par un commit vert.
- Les tests n'effectuent AUCUN appel réseau : `httpx.MockTransport` (llm, images), monkeypatch (routes), fichiers tmp (db, pdf).
- WeasyPrint nécessite les libs Pango/HarfBuzz du système (présentes, vérifié le 2026-12-28).
- À la fin : remettre à l'utilisateur la liste des tests manuels (vrai LLM, vraie recherche, impression A4, Openverse hors-ligne).
