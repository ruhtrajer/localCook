"""Couche SQLite de localCook (stdlib sqlite3, pas d'ORM).

`ingredients` et `steps` sont stockés en JSON TEXT et désérialisés en
listes par les fonctions de lecture.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Autre',
    description TEXT,
    prompt TEXT,
    ingredients TEXT NOT NULL,
    steps TEXT NOT NULL,
    prep_time TEXT,
    cook_time TEXT,
    servings TEXT,
    image_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

_EDITABLE = ("title", "category", "description", "prompt",
             "prep_time", "cook_time", "servings")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path if db_path is not None else config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["ingredients"] = json.loads(data["ingredients"])
    data["steps"] = json.loads(data["steps"])
    return data


def init_db(db_path: Path | None = None) -> None:
    path = db_path if db_path is not None else config.DB_PATH
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with _connect(path) as conn:
        conn.execute(_SCHEMA)


def create_recipe(data: dict, db_path: Path | None = None) -> int:
    now = _now()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO recipes
               (title, category, description, prompt, ingredients, steps,
                prep_time, cook_time, servings, image_path, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
            (data["title"], data.get("category", "Autre"), data.get("description"),
             data.get("prompt"), json.dumps(data["ingredients"], ensure_ascii=False),
             json.dumps(data["steps"], ensure_ascii=False),
             data.get("prep_time"), data.get("cook_time"), data.get("servings"),
             now, now),
        )
        return cur.lastrowid


def get_recipe(recipe_id: int, db_path: Path | None = None) -> dict | None:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    return _row_to_dict(row) if row else None


def list_recipes(category: str | None = None, query: str | None = None,
                 limit: int | None = None, db_path: Path | None = None) -> list[dict]:
    sql = "SELECT * FROM recipes"
    clauses, params = [], []
    if category:
        clauses.append("category = ?")
        params.append(category)
    if query:
        clauses.append("LOWER(title) LIKE ? OR LOWER(ingredients) LIKE ?")
        like = f"%{query.lower()}%"
        params.extend([like, like])
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    with _connect(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    recipes = [_row_to_dict(row) for row in rows]
    order = {cat: i for i, cat in enumerate(config.CATEGORIES)}
    recipes.sort(key=lambda r: (order.get(r["category"], len(order)), r["title"]))
    return recipes


def update_recipe(recipe_id: int, data: dict, db_path: Path | None = None) -> bool:
    with _connect(db_path) as conn:
        if conn.execute("SELECT 1 FROM recipes WHERE id = ?", (recipe_id,)).fetchone() is None:
            return False
        conn.execute(
            """UPDATE recipes SET title = ?, category = ?, description = ?, prompt = ?,
               ingredients = ?, steps = ?, prep_time = ?, cook_time = ?, servings = ?,
               updated_at = ?
               WHERE id = ?""",
            (data["title"], data.get("category", "Autre"), data.get("description"),
             data.get("prompt"), json.dumps(data["ingredients"], ensure_ascii=False),
             json.dumps(data["steps"], ensure_ascii=False),
             data.get("prep_time"), data.get("cook_time"), data.get("servings"),
             _now(), recipe_id),
        )
    return True


def set_image(recipe_id: int, image_path: str, db_path: Path | None = None) -> bool:
    """Attache une illustration à une recette ; False si l'id est inconnu.

    Utilisé après `create_recipe` (qui insère `image_path = NULL`) : la
    récupération d'image a lieu APRÈS la sauvegarde (décision juin).
    """
    with _connect(db_path) as conn:
        cur = conn.execute("UPDATE recipes SET image_path = ? WHERE id = ?",
                           (image_path, recipe_id))
    return cur.rowcount > 0


def delete_recipe(recipe_id: int, db_path: Path | None = None) -> bool:
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    return cur.rowcount > 0