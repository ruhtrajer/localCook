import httpx

from app import images


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


SEARCH_OK = {"results": [
    {"thumbnail": "https://img.test/a.jpg", "url": "https://img.test/a.jpg"},
    {"thumbnail": "https://img.test/b.jpg", "url": "https://img.test/b.jpg"},
]}


def test_fetch_success_second_candidate(tmp_path):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if "openverse" in str(request.url):
            return httpx.Response(200, json=SEARCH_OK)
        if "a.jpg" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, content=b"\xff\xd8fakejpeg",
                                 headers={"Content-Type": "image/jpeg"})

    p = images.fetch_recipe_image("Tarte", [{"nom": "pommes"}], tmp_path, 1,
                                  client=_client(handler))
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
    many = {"results": [{"thumbnail": f"https://img.test/{i}.jpg",
                         "url": f"https://img.test/{i}.jpg"} for i in range(5)]}
    downloads = []

    def handler(request):
        if "openverse" in str(request.url):
            return httpx.Response(200, json=many)
        downloads.append(str(request.url))
        return httpx.Response(500)

    images.fetch_recipe_image("X", [], tmp_path, 4, client=_client(handler))
    assert len(downloads) <= 3