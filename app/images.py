"""Illustrations de recette via Pixabay, avec repli gracieux.

L'appel suit la documentation référencée dans l'issue #1
(https://github.com/dderevjanik/pixabay-api, simple wrapper du REST
`https://pixabay.com/api/`) : `GET https://pixabay.com/api/?key=...&q=...`,
résultats dans `hits[].webformatURL`. Toute erreur (réseau, HTTP, budget
temps, clé absente) retourne `None` : l'échec d'une image ne doit jamais
empêcher la sauvegarde d'une recette.
"""

import time
from pathlib import Path

import httpx

from app import config

SEARCH_URL = "https://pixabay.com/api/"

_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def fetch_recipe_image(title: str, ingredients: list[dict], dest_dir: Path,
                       recipe_id: int, client: httpx.Client | None = None,
                       total_timeout: float = 12.0,
                       max_candidates: int = 3) -> Path | None:
    """Cherche une illustration et l'enregistre dans `dest_dir/<recipe_id>.<ext>`.

    `max_candidates` borne le nombre total de téléchargements tentés ;
    `total_timeout` borne la durée totale. Retourne le chemin ou `None`.
    """
    api_key = config.PIXABAY_API_KEY
    if not api_key:
        return None

    deadline = time.monotonic() + total_timeout
    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=10.0)
    try:
        mots = [title] + [i.get("nom", "") for i in ingredients[:3] if i.get("nom")]
        requete = " ".join(mots).strip() or "recette"
        try:
            reponse = client.get(SEARCH_URL, params={
                "key": api_key,
                "q": requete,
                "image_type": "photo",
                "safesearch": "true",
                "per_page": 5,
            })
            if reponse.status_code != 200:
                return None
            resultats = reponse.json().get("hits", [])
        except (httpx.HTTPError, ValueError):
            return None

        tentatives = 0
        for item in resultats:
            if tentatives >= max_candidates or time.monotonic() >= deadline:
                break
            url = item.get("webformatURL") or item.get("previewURL")
            if not url:
                continue
            tentatives += 1
            try:
                image = client.get(url)
            except httpx.HTTPError:
                continue
            if image.status_code != 200 or not image.content:
                continue
            type_image = image.headers.get("Content-Type", "").split(";")[0].strip()
            extension = _EXTENSIONS.get(type_image, ".jpg")
            Path(dest_dir).mkdir(parents=True, exist_ok=True)
            chemin = Path(dest_dir) / f"{recipe_id}{extension}"
            chemin.write_bytes(image.content)
            return chemin
        return None
    except (httpx.HTTPError, OSError, ValueError):
        return None
    finally:
        if own_client:
            client.close()