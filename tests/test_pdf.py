import struct
import zlib

import pymupdf

from app import pdf


def _recipe(**over):
    base = {"id": 1, "title": "Hachis parmentier", "category": "Plats principaux",
            "description": "Un classique familial.",
            "ingredients": [{"quantite": "500 g", "unite": "", "nom": "pommes de terre"},
                            {"quantite": "400 g", "unite": "", "nom": "bœuf haché"}],
            "steps": ["Éplucher les pommes de terre.", "Cuire la viande.",
                      "Monter au plat."],
            "prep_time": "20 min", "cook_time": "45 min", "servings": "4",
            "image_path": None,
            "created_at": "2026-12-28T00:00:00", "updated_at": "2026-12-28T00:00:00"}
    base.update(over)
    return base


def test_render_pdf_normal_is_one_page():
    data = pdf.render_recipe_pdf(_recipe())
    assert data.startswith(b"%PDF")
    assert pymupdf.open(stream=data, filetype="pdf").page_count == 1


def test_render_pdf_dense_is_one_page():
    dense = _recipe(
        ingredients=[{"quantite": "100 g", "unite": "", "nom": f"ingrédient {i}"}
                     for i in range(40)],
        steps=[f"Étape détaillée numéro {i} avec une phrase assez longue "
               f"pour remplir la page." for i in range(30)])
    data = pdf.render_recipe_pdf(dense)
    assert pymupdf.open(stream=data, filetype="pdf").page_count == 1


def test_render_pdf_with_image(tmp_path):
    # petit PNG 1x1 valide, généré sans dépendance externe
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    img = tmp_path / "1.png"
    img.write_bytes(png)
    data = pdf.render_recipe_pdf(_recipe(image_path=str(img)))
    assert pymupdf.open(stream=data, filetype="pdf").page_count == 1