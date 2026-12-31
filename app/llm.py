"""Client LLM lemonade-server et parsing défensif de sa réponse.

Le modèle retourne du JSON, parfois entouré de fences ou de prose :
on extrait du premier `{` au dernier `}`, et toute sortie inexploitable
devient une `LLMError` (jamais une exception brute ni une recette cassée).

Deux modes d'appel : bloquant (`generate_recipe`, `modify_recipe`) et en
flux (`generate_recipe_stream`, `modify_recipe_stream` — issue #2) qui cède
les fragments de texte au fur et à mesure que le modèle les écrit.
"""

import json

import httpx

from app import config

SYSTEM_PROMPT = """Tu es un chef cuisinier français. Réponds uniquement par un objet JSON strict, sans texte autour, de la forme : {"titre": ..., "categorie": ..., "description": ..., "ingredients": [{"quantite": ..., "unite": ..., "nom": ...}], "etapes": [...], "temps_preparation": ..., "temps_cuisson": ..., "portions": ...}. Choisis la catégorie parmi : Entrées, Plats principaux, Accompagnements, Desserts, Boissons, Autre."""


class LLMError(Exception):
    """Serveur LLM injoignable ou réponse inexploitable."""


def parse_recipe_payload(text: str) -> dict:
    """Extrait le JSON de recette d'une réponse modèle, clés anglaises.

    Lève LLMError si aucun JSON extractible, titre vide, ou étapes absentes/vides.
    """
    debut, fin = text.find("{"), text.rfind("}")
    if debut == -1 or fin == -1 or fin <= debut:
        raise LLMError("Aucun JSON dans la réponse du modèle.")
    try:
        data = json.loads(text[debut:fin + 1])
    except ValueError as exc:
        raise LLMError(f"JSON invalide dans la réponse du modèle : {exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("La réponse du modèle n'est pas un objet JSON.")

    titre = str(data.get("titre") or "").strip()
    if not titre:
        raise LLMError("La réponse du modèle n'a pas de titre.")
    etapes = data.get("etapes")
    if not isinstance(etapes, list) or not etapes:
        raise LLMError("La réponse du modèle n'a pas d'étapes.")

    ingredients = []
    brut = data.get("ingredients")
    if isinstance(brut, list):
        for item in brut:
            if isinstance(item, dict):
                ingredients.append({
                    "quantite": str(item.get("quantite") or ""),
                    "unite": str(item.get("unite") or ""),
                    "nom": str(item.get("nom") or ""),
                })

    return {
        "title": titre,
        "category": config.normalize_category(data.get("categorie")),
        "description": str(data.get("description") or ""),
        "ingredients": ingredients,
        "steps": [str(etape) for etape in etapes],
        "prep_time": str(data.get("temps_preparation") or ""),
        "cook_time": str(data.get("temps_cuisson") or ""),
        "servings": str(data.get("portions") or ""),
    }


def _headers() -> dict:
    """En-têtes HTTP ; Authorization Bearer seulement si une clé est fixée."""
    headers = {}
    if config.LLM_API_KEY:
        headers["Authorization"] = f"Bearer {config.LLM_API_KEY}"
    return headers


def _post(messages: list[dict], temperature: float, client: httpx.Client | None) -> str:
    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=180.0)
    try:
        response = client.post(
            f"{config.LLM_URL}/v1/chat/completions",
            json={"model": config.LLM_MODEL, "messages": messages,
                  "temperature": temperature},
            headers=_headers(),
        )
    except httpx.HTTPError as exc:
        raise LLMError(f"Serveur LLM injoignable : {exc}") from exc
    finally:
        if own_client:
            client.close()
    if response.status_code != 200:
        raise LLMError(f"Le serveur LLM a répondu {response.status_code}.")
    try:
        return response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError("Réponse du modèle illisible.") from exc


def _messages_generer(prompt: str) -> list[dict]:
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt}]


def _messages_modifier(recipe: dict, change_prompt: str) -> list[dict]:
    actuelle = {cle: recipe.get(cle) for cle in
                ("title", "category", "description", "ingredients", "steps",
                 "prep_time", "cook_time", "servings")}
    message = ("Voici la recette actuelle (JSON) : "
               + json.dumps(actuelle, ensure_ascii=False)
               + "\nApplique cette modification : " + change_prompt)
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": message}]


def generate_recipe(prompt: str, client: httpx.Client | None = None) -> dict:
    """Génère une recette (clés anglaises) à partir d'un prompt utilisateur."""
    content = _post(_messages_generer(prompt), 0.7, client)
    return parse_recipe_payload(content)


def modify_recipe(recipe: dict, change_prompt: str,
                  client: httpx.Client | None = None) -> dict:
    """Applique une demande de changement à une recette existante (écrasement)."""
    content = _post(_messages_modifier(recipe, change_prompt), 0.4, client)
    return parse_recipe_payload(content)


def _stream_content(messages: list[dict], temperature: float,
                    client: httpx.Client | None = None):
    """Générateur : cède les fragments de texte du modèle au fur et à mesure.

    Envoie la requête avec `stream: true` et consomme les événements au
    format OpenAI (lignes `data: {...}` avec `choices[0].delta.content`,
    terminées par `data: [DONE]`). Tout échec devient une `LLMError`.
    """
    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=180.0)
    try:
        with client.stream(
            "POST",
            f"{config.LLM_URL}/v1/chat/completions",
            json={"model": config.LLM_MODEL, "messages": messages,
                  "temperature": temperature, "stream": True},
            headers=_headers(),
        ) as response:
            if response.status_code != 200:
                raise LLMError(
                    f"Le serveur LLM a répondu {response.status_code}.")
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue  # commentaires keep-alive, autres types d'événement
                payload = line[len("data:"):].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    delta = json.loads(payload)["choices"][0]["delta"]
                    fragment = delta.get("content") if isinstance(delta, dict) else None
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    raise LLMError("Réponse du modèle illisible.") from exc
                if fragment:
                    yield fragment
    except httpx.HTTPError as exc:
        raise LLMError(f"Serveur LLM injoignable : {exc}") from exc
    finally:
        if own_client:
            client.close()


def generate_recipe_stream(prompt: str, client: httpx.Client | None = None):
    """Fragments du texte de la recette pendant que le modèle l'écrit (issue #2)."""
    yield from _stream_content(_messages_generer(prompt), 0.7, client)


def modify_recipe_stream(recipe: dict, change_prompt: str,
                         client: httpx.Client | None = None):
    """Fragments du texte de la recette modifiée, au fil de l'écriture du modèle."""
    yield from _stream_content(_messages_modifier(recipe, change_prompt), 0.4, client)
