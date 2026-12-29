"""App FastAPI de localCook : routes, templates et fichiers statiques.

Les modules sont importés par module (`from app import db, llm, images`)
et appelés via l'attribut (`llm.generate_recipe(...)`) pour que les tests
puissent les monkeypatcher — jamais `from app.llm import generate_recipe`.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config, db, images, llm, pdf

MESSAGE_PROMPT_VIDE = "Le prompt ne peut pas être vide."
MESSAGE_MODIFICATION_VIDE = "La demande de modification ne peut pas être vide."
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
# Illustrations : data/images est créé au démarrage ; check_dir=False pour ne
# pas échouer si le dossier est absent au montage.
app.mount("/images", StaticFiles(directory=config.IMAGES_DIR, check_dir=False),
          name="images")
templates = Jinja2Templates(directory=config.TEMPLATES_DIR)


def image_url(recipe: dict) -> str | None:
    """URL web d'une illustration, ou None si absente/fichier manquant."""
    chemin = recipe.get("image_path")
    if chemin and Path(chemin).exists():
        return "/images/" + Path(chemin).name
    return None


templates.env.globals["image_url"] = image_url


@app.exception_handler(StarletteHTTPException)
async def erreur_http(request: Request, exc: StarletteHTTPException):
    """Page HTML lisible pour les routes utilisateur ; JSON pour l'API."""
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return templates.TemplateResponse(
        request, "error.html",
        {"status_code": exc.status_code, "detail": exc.detail},
        status_code=exc.status_code)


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


@app.get("/recettes")
def catalogue(request: Request, cat: str | None = None, q: str | None = None):
    # Tri catégorie (ordre fixe config.CATEGORIES) puis titre : garanti par db.
    recettes = db.list_recipes(category=cat, query=q)
    groupes = [(categorie, [r for r in recettes if r["category"] == categorie])
               for categorie in config.CATEGORIES]
    if cat:
        groupes = [groupe for groupe in groupes if groupe[0] == cat]
    groupes = [(categorie, of_cat) for categorie, of_cat in groupes if of_cat]
    return templates.TemplateResponse(
        request, "catalogue.html",
        {"groupes": groupes, "categories": config.CATEGORIES, "cat": cat, "q": q or ""})


@app.get("/recettes/{recipe_id:int}")
def detail(request: Request, recipe_id: int):
    recette = db.get_recipe(recipe_id)
    if recette is None:
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    return templates.TemplateResponse(request, "detail.html", {"recipe": recette})


@app.post("/recettes/{recipe_id:int}/supprimer")
def supprimer(recipe_id: int):
    if not db.delete_recipe(recipe_id):
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    return RedirectResponse("/recettes", status_code=302)


@app.get("/recettes/{recipe_id:int}/modifier")
def page_modifier(request: Request, recipe_id: int):
    recette = db.get_recipe(recipe_id)
    if recette is None:
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    return templates.TemplateResponse(request, "modifier.html", {"recipe": recette})


@app.post("/recettes/{recipe_id:int}/modifier")
async def modifier(request: Request, recipe_id: int):
    # Existence vérifiée AVANT l'appel LLM : pas d'appel inutile pour un 404.
    recette = db.get_recipe(recipe_id)
    if recette is None:
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    form = await request.form()
    modification = (form.get("modification") or "").strip()
    if not modification:
        raise HTTPException(status_code=400, detail=MESSAGE_MODIFICATION_VIDE)
    try:
        modifiee = llm.modify_recipe(recette, modification)
    except llm.LLMError:
        # Échec LLM : la recette d'origine est inchangée (écrasement pas fait).
        raise HTTPException(status_code=502, detail=MESSAGE_LLM_INDISPONIBLE)
    # update_recipe conserve image_path et created_at ; prompt mis à jour.
    db.update_recipe(recipe_id, {**modifiee, "prompt": modification})
    return RedirectResponse(f"/recettes/{recipe_id}", status_code=302)


@app.get("/recettes/{recipe_id:int}/imprimer")
def imprimer(recipe_id: int):
    recette = db.get_recipe(recipe_id)
    if recette is None:
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    pdf_bytes = pdf.render_recipe_pdf(recette)
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition":
                             f'inline; filename="recette-{recipe_id}.pdf"'})


@app.get("/api/recherche")
def recherche(q: str | None = None):
    """Suggestions de recherche pour le menu latéral (8 max)."""
    if not q or not q.strip():
        return []
    recettes = db.list_recipes(query=q.strip(), limit=8)
    return [{"id": r["id"], "title": r["title"], "category": r["category"]}
            for r in recettes]