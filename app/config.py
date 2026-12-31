"""Configuration de localCook : chemins, LLM, catégories.

Les attributs sont lus au moment de l'appel par les autres modules
(`config.DB_PATH`, pas `from app.config import DB_PATH`) pour que les
tests puissent les monkeypatcher.
"""

import os
import unicodedata
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Charge un fichier .env simple (CLÉ=valeur, une par ligne).

    L'environnement existant gagne toujours ; fichier absent ou illisible :
    silencieux (le repli gracieux de l'app doit primer sur toute config).
    """
    try:
        lignes = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for ligne in lignes:
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, valeur = ligne.partition("=")
        cle = cle.strip()
        valeur = valeur.strip().strip("'\"")
        if cle and cle not in os.environ:
            os.environ[cle] = valeur


_load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "localCook.db"
IMAGES_DIR = DATA_DIR / "images"

TEMPLATES_DIR = PROJECT_ROOT / "app" / "templates"
STATIC_DIR = PROJECT_ROOT / "app" / "static"

LLM_URL = os.environ.get("LLM_URL", "http://10.192.1.1:13305")
LLM_MODEL = os.environ.get("LLM_MODEL", "Qwen4-35B-A3B-GGUF-UD-Q4_K_XL")
# Clé API du serveur lemonade (Bearer). Vide = pas d'en-tête Authorization.
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")

# Clé Pixabay (issue #1) : https://pixabay.com/api/docs/ — sans clé, les
# recettes sont enregistrées sans illustration (repli gracieux).
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "")

CATEGORIES = [
    "Entrées",
    "Plats principaux",
    "Accompagnements",
    "Desserts",
    "Boissons",
    "Autre",
]


def _fold(value: str) -> str:
    """Minuscules sans accents, pour comparer « entrees » à « Entrées »."""
    decomposed = unicodedata.normalize("NFD", value)
    sans_accents = "".join(c for c in decomposed if unicodedata.combining(c) == 0)
    return sans_accents.casefold().strip()


def normalize_category(value: str | None) -> str:
    """Retourne la catégorie canonique, ou « Autre » si inconnue/vide."""
    if not value:
        return "Autre"
    cible = _fold(value)
    for categorie in CATEGORIES:
        if _fold(categorie) == cible:
            return categorie
    return "Autre"