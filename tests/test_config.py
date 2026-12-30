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

def test_load_dotenv(tmp_path, monkeypatch):
    """Un fichier .env simple (CLÉ=valeur) alimente os.environ sans écraser."""
    import os

    from app import config

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# commentaire\n"
        "PIXABAY_API_KEY=abc123\n"
        "EXISTANTE='valeur entre quotes'\n",
        encoding="utf-8",
    )
    faux_env = {"EXISTANTE": "deja-definie"}
    monkeypatch.setattr(os, "environ", faux_env)
    config._load_dotenv(env_file)
    assert faux_env["PIXABAY_API_KEY"] == "abc123"
    assert faux_env["EXISTANTE"] == "deja-definie"  # l'environnement gagne


def test_load_dotenv_fichier_absent_ne_plante_pas(tmp_path):
    from app import config

    config._load_dotenv(tmp_path / "absent.env")  # pas d'exception
