from app import config


def test_normalize_category_exact():
    assert config.normalize_category("Desserts") == "Desserts"


def test_normalize_category_case_insensitive():
    assert config.normalize_category("PLATS PRINCIPAUX") == "Plats principaux"


def test_normalize_category_accent_insensitive():
    assert config.normalize_category("entrees") == "Entrées"
    assert config.normalize_category("Boissons ") == "Boissons"


def test_normalize_category_unknown_is_autre():
    assert config.normalize_category("salé") == "Autre"
    assert config.normalize_category(None) == "Autre"
    assert config.normalize_category("") == "Autre"


def test_categories_list():
    assert config.CATEGORIES == ["Entrées", "Plats principaux", "Accompagnements",
                                 "Desserts", "Boissons", "Autre"]


def test_paths_relative_to_project_root():
    assert config.PROJECT_ROOT == config.DB_PATH.parent.parent
    assert config.DATA_DIR.name == "data"
    assert config.DB_PATH.name == "localCook.db"
    assert config.IMAGES_DIR == config.DATA_DIR / "images"