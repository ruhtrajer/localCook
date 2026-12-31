"""App FastAPI de localCook : routes, templates et fichiers statiques.

Les modules sont importés par module (`from app import db, llm, images`)
et appelés via l'attribut (`llm.generate_recipe(...)`) pour que les tests
puissent les monkeypatcher — jamais `from app.llm import generate_recipe`.
"""

from contextlib import asynccontextmanager
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config, db, images, llm, pdf

MESSAGE_PROMPT_VIDE = "Le prompt ne peut pas être vide."
MESSAGE_MODIFICATION_VIDE = "La demande de modification ne peut pas être vide."
MESSAGE_LLM_INDISPONIBLE = ("Génération impossible : le modèle local "
                            "n'a pas répondu de façon exploitable.")

# Phases annoncées au navigateur pendant une génération/modification (issue #2).
PHASES_GENERATION = [
    "Le modèle local réfléchit…",
    "Le modèle rédige la recette…",
    "Mise en forme de la recette…",
    "Enregistrement dans le livre de cuisine…",
    "Recherche d'une illustration…",
]
PHASES_MODIFICATION = [
    "Le modèle local réfléchit…",
    "Le modèle réécrit la recette…",
    "Mise en forme de la recette…",
    "Enregistrement des modifications…",
]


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


def _version_statique() -> str:
    """Version des assets statiques servie aux templates.

    Le navigateur peut mettre en cache app.js/style.css (pas de Cache-Control
    de la part de StaticFiles) et servir une version périmée après une
    mise à jour du code — d'où un `?v=` calculé sur le mtime des fichiers :
    il change à chaque modification, le cache est alors contourné.
    """
    return str(max(fichier.stat().st_mtime
                   for fichier in (config.STATIC_DIR / "app.js",
                                   config.STATIC_DIR / "style.css")))


templates.env.globals["version_statique"] = _version_statique()


@app.exception_handler(StarletteHTTPException)
async def erreur_http(request: Request, exc: StarletteHTTPException):
    """Page HTML lisible pour les routes utilisateur ; JSON pour l'API."""
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return templates.TemplateResponse(
        request, "error.html",
        {"status_code": exc.status_code, "detail": exc.detail},
        status_code=exc.status_code)


def _sse(event: str, data: dict) -> str:
    """Formate un Server-Sent Event (convention : `event:` + `data:`, double saut)."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _entetes_flux() -> dict:
    return {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _etape_modele(stream, phases: list[str]):
    """Générateur SSE commun aux appels du modèle (issue #2).

    Cède les événements `phase` (1 à 3), les fragments `token` au fil de
    l'écriture, puis **retourne** la recette parsée — ou `None` si le modèle
    a échoué (un événement `error` est alors émis). La phase « rédaction »
    n'est annoncée qu'au premier fragment reçu : le modèle peut mettre
    plusieurs secondes à démarrer.
    """
    total = len(phases)
    yield _sse("phase", {"etape": 1, "total": total, "message": phases[0]})
    fragments: list[str] = []
    redaction_annoncee = False
    try:
        for fragment in stream:
            if not redaction_annoncee:
                redaction_annoncee = True
                yield _sse("phase", {"etape": 2, "total": total,
                                     "message": phases[1]})
            fragments.append(fragment)
            yield _sse("token", {"texte": fragment})
    except llm.LLMError:
        yield _sse("error", {"message": MESSAGE_LLM_INDISPONIBLE})
        return None
    yield _sse("phase", {"etape": 3, "total": total, "message": phases[2]})
    try:
        return llm.parse_recipe_payload("".join(fragments))
    except llm.LLMError:
        yield _sse("error", {"message": MESSAGE_LLM_INDISPONIBLE})
        return None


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


@app.post("/generer/stream")
async def generer_stream(request: Request):
    """Génération avec retour en temps réel (issue #2) : Server-Sent Events.

    Phases (barre de progression) + fragments de texte écrits par le modèle,
    puis `done` avec l'URL de la recette. La route classique `/generer` reste
    le repli sans JavaScript.
    """
    form = await request.form()
    prompt = (form.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail=MESSAGE_PROMPT_VIDE)

    def flux():
        recette = yield from _etape_modele(llm.generate_recipe_stream(prompt),
                                           PHASES_GENERATION)
        if recette is None:
            return  # un événement error a déjà été émis
        yield _sse("phase", {"etape": 4, "total": len(PHASES_GENERATION),
                             "message": PHASES_GENERATION[3]})
        recette_id = db.create_recipe({**recette, "prompt": prompt})
        yield _sse("phase", {"etape": 5, "total": len(PHASES_GENERATION),
                             "message": PHASES_GENERATION[4]})
        # L'échec d'image ne doit jamais empêcher la sauvegarde (décision juin).
        try:
            image = images.fetch_recipe_image(recette["title"], recette["ingredients"],
                                              config.IMAGES_DIR, recette_id)
        except Exception:
            image = None
        if image is not None:
            db.set_image(recette_id, str(image))
        yield _sse("done", {"url": f"/recettes/{recette_id}"})

    return StreamingResponse(flux(), media_type="text/event-stream",
                             headers=_entetes_flux())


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


@app.post("/recettes/{recipe_id:int}/modifier/stream")
async def modifier_stream(request: Request, recipe_id: int):
    """Modification avec retour en temps réel (issue #2), même mécanique
    que `/generer/stream` ; la recette d'origine n'est écrasée qu'après
    une réponse exploitable du modèle.
    """
    # Existence vérifiée AVANT l'appel LLM : pas d'appel inutile pour un 404.
    recette = db.get_recipe(recipe_id)
    if recette is None:
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    form = await request.form()
    modification = (form.get("modification") or "").strip()
    if not modification:
        raise HTTPException(status_code=400, detail=MESSAGE_MODIFICATION_VIDE)

    def flux():
        modifiee = yield from _etape_modele(
            llm.modify_recipe_stream(recette, modification), PHASES_MODIFICATION)
        if modifiee is None:
            return  # un événement error a déjà été émis ; recette inchangée
        yield _sse("phase", {"etape": 4, "total": len(PHASES_MODIFICATION),
                             "message": PHASES_MODIFICATION[3]})
        db.update_recipe(recipe_id, {**modifiee, "prompt": modification})
        yield _sse("done", {"url": f"/recettes/{recipe_id}"})

    return StreamingResponse(flux(), media_type="text/event-stream",
                             headers=_entetes_flux())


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
