"""Impression des recettes : HTML → PDF A4 tenant sur une seule page.

WeasyPrint rend le template `impression.html` ; pymupdf compte les pages ;
si le débordement, la police est réduite (×0.9) et le document re-rendu,
jusqu'à 5 réductions maximum.
"""

from pathlib import Path

import pymupdf
from jinja2 import Environment, FileSystemLoader
from weasyprint import HTML

from app import config

_environment = Environment(loader=FileSystemLoader(config.TEMPLATES_DIR),
                          autoescape=True)


def render_recipe_pdf(recipe: dict) -> bytes:
    """Rend une recette (dict interne) en PDF A4, une seule page si possible."""
    template = _environment.get_template("impression.html")
    image_uri = None
    chemin_image = recipe.get("image_path")
    if chemin_image and Path(chemin_image).exists():
        image_uri = Path(chemin_image).resolve().as_uri()

    font_pt = 11.0
    pdf_bytes = b""
    for _ in range(6):  # rendu initial + 5 réductions possibles
        html = template.render(recipe=recipe, font_pt=font_pt, image_uri=image_uri)
        pdf_bytes = HTML(string=html, base_url=str(config.TEMPLATES_DIR)).write_pdf()
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
            if document.page_count == 1:
                break
        font_pt *= 0.9
    return pdf_bytes