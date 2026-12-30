import httpx
import pytest

from app import config, images

# Réponse Pixabay : https://pixabay.com/api/docs/ — recherche dans "hits".
SEARCH_OK = {"total": 2, "totalHits": 2, "hits": [
    {"webformatURL": "https://img.test/a.jpg",
     "previewURL": "https://img.test/a_prev.jpg"},
    {"webformatURL": "https://img.test/b.jpg",
     "previewURL": "https://img.test/b_prev.jpg"},
]}

JPG = (b"\xff\xd8fakejpeg", {"Content-Type": "image/jpeg"})


@pytest.fixture(autouse=True)
def _cle_test(monkeypatch):
    """Clé factice pour tous les tests de ce module (config lue à l'appel)."""
    monkeypatch.setattr(config, "PIXABAY_API_KEY", "cle-test")


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_success_second_candidate(tmp_path):
    calls = []

    def handler(request):
        url = str(request.url)
        calls.append(url)
        if "pixabay.com/api" in url:
            return httpx.Response(200, json=SEARCH_OK)
        if url == "https://img.test/a.jpg":
            return httpx.Response(404)
        if url.endswith("_prev.jpg"):
            # Les previewURL ne doivent jamais être téléchargées.
            return httpx.Response(500)
        return httpx.Response(200, content=JPG[0], headers=JPG[1])

    p = images.fetch_recipe_image("Tarte", [{"nom": "pommes"}], tmp_path, 1,
                                  client=_client(handler))
    assert p is not None and p.exists() and p.suffix == ".jpg"
    assert p.parent == tmp_path and p.name.startswith("1.")
    # La recherche doit porter la clé et la requête (titre + ingrédients).
    recherche = calls[0]
    assert "key=cle-test" in recherche
    assert "q=Tarte" in recherche and "pommes" in recherche


def test_fetch_all_fail_returns_none(tmp_path):
    def handler(request):
        if "pixabay.com/api" in str(request.url):
            return httpx.Response(200, json=SEARCH_OK)
        return httpx.Response(500)

    assert images.fetch_recipe_image("X", [], tmp_path, 2,
                                     client=_client(handler)) is None


def test_fetch_search_error_returns_none(tmp_path):
    def handler(request):
        return httpx.Response(503)

    assert images.fetch_recipe_image("X", [], tmp_path, 3,
                                     client=_client(handler)) is None


def test_fetch_candidate_cap(tmp_path):
    many = {"total": 5, "hits": [
        {"webformatURL": f"https://img.test/{i}.jpg",
         "previewURL": f"https://img.test/{i}_prev.jpg"} for i in range(5)]}
    downloads = []

    def handler(request):
        if "pixabay.com/api" in str(request.url):
            return httpx.Response(200, json=many)
        downloads.append(str(request.url))
        return httpx.Response(500)

    images.fetch_recipe_image("X", [], tmp_path, 4, client=_client(handler))
    assert len(downloads) <= 3


def test_fetch_empty_hits_returns_none(tmp_path):
    def handler(request):
        return httpx.Response(200, json={"total": 0, "hits": []})

    assert images.fetch_recipe_image("X", [], tmp_path, 5,
                                     client=_client(handler)) is None


def test_fetch_no_api_key_returns_none(tmp_path, monkeypatch):
    """Sans clé configurée, aucun appel réseau : repli gracieux."""
    monkeypatch.setattr(config, "PIXABAY_API_KEY", "")

    def handler(request):
        raise AssertionError("aucun appel réseau attendu sans clé")

    assert images.fetch_recipe_image("X", [], tmp_path, 6,
                                     client=_client(handler)) is None

def test_fetch_requete_bournee_tronquee_a_100(tmp_path):
    """Pixabay rejette q > 100 caractères (HTTP 400) — la requête doit tenir.

    Cause racine de l'issue #1 non soldée : titre + 3 ingrédients avec
    quantités = 110 caractères sur la recette réelle « Quiche brocoli et thon ».
    """
    vu = {}

    def handler(request):
        vu["q"] = request.url.params["q"]
        return httpx.Response(200, json={"total": 0, "hits": []})

    titre = "Poêlée de pommes de terre et haricots verts à l'ail et au persil"
    ings = [{"nom": "haricots verts"}, {"nom": "pommes de terre à chair ferme"},
            {"nom": "oignon"}, {"nom": "gousse d'ail"}]
    images.fetch_recipe_image(titre, ings, tmp_path, 7, client=_client(handler))
    assert len(vu["q"]) <= 100
    assert vu["q"].startswith("Poêlée")          # le titre d'abord
    assert "(" not in vu["q"]                    # mentions entre parenthèses retirées
