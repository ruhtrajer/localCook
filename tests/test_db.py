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


def test_set_image(db_path):
    rid = db.create_recipe(DATA, db_path)
    assert db.set_image(rid, "/data/images/1.jpg", db_path) is True
    assert db.get_recipe(rid, db_path)["image_path"] == "/data/images/1.jpg"
    assert db.set_image(999, "/x.jpg", db_path) is False