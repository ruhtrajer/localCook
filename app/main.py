"""App FastAPI de localCook : routes, templates et fichiers statiques.

Les modules sont importés par module (`from app import db, llm, images`)
et appelés via l'attribut (`llm.generate_recipe(...)`) pour que les tests
puissent les monkeypatcher — jamais `from app.llm import generate_recipe`.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import config, db, images, llm

MESSAGE_PROMPT_VIDE = "Le prompt ne peut pas être vide."
MESSAGE_LLM_INDISPONIBLE = ("Génération impossible : le modèle local "
                            "n'a pas répondu de façon exploitable.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Correctif « no such table » : la base doit exister avant la première requête.
    db.init_db()
    config.IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="localCook", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
templates = Jinja2Templates(directory=config.TEMPLATES_DIR)


@app.get("/")
def page_generer(request: Request):
    return templates.TemplateResponse(request, "generer.html")


@app.post("/generer")
async def generer(request: Request):
    form = await request.form()
    prompt = (form.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail=MESSAGE_PROMPT_VIDE)
    try:
        recette = llm.generate_recipe(prompt)
    except llm.LLMError:
        raise HTTPException(status_code=502, detail=MESSAGE_LLM_INDISPONIBLE)
    recette_id = db.create_recipe({**recette, "prompt": prompt})
    # L'échec d'image ne doit jamais empêcher la sauvegarde (décision juin) :
    # la recette est déjà enregistrée, on tente l'illustration ensuite.
    try:
        image = images.fetch_recipe_image(recette["title"], recette["ingredients"],
                                          config.IMAGES_DIR, recette_id)
    except Exception:
        image = None
    if image is not None:
        db.set_image(recette_id, str(image))
    return RedirectResponse(f"/recettes/{recette_id}", status_code=302)