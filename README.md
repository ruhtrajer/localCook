# localCook

Livre de cuisine assisté par IA **locale** : décrivez une recette en langage
naturel, un modèle local la rédige, l'illustre et la range dans votre
catalogue. Modifiez une recette existante par prompt (« rends ce hachis
parmentier végétarien »), parcourez vos recettes par catégories et imprimez
en **une seule page A4**.

Tout tourne en local : aucune donnée ne quitte votre machine (à l'exception
de l'illustration, récupérée sur [Pixabay](https://pixabay.com) via une clé
`PIXABAY_API_KEY` — et le service peut être muet ou la clé absente, l'app
reste utilisable avec un placeholder).

## Prérequis

- Python 3.13+
- [lemonade-server](https://lemonade-server.ai) joignable, servant un modèle
  compatible API OpenAI (par défaut `Qwen4-35B-A3B-GGUF-UD-Q4_K_XL`)
- Libs système pour WeasyPrint (Pango, HarfBuzz) — présentes sous la plupart
  des distributions récentes

## Installation

```bash
cd localCook
python3 -m venv --without-pip venv
curl -sS https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
./venv/bin/python /tmp/get-pip.py
./venv/bin/python -m pip install -r requirements.txt
```

## Configuration

Deux variables d'environnement optionnelles pour le LLM, une pour les images
(valeurs par défaut ci-dessous) :

| Variable          | Défaut                                      | Rôle                    |
|-------------------|---------------------------------------------|-------------------------|
| `LLM_URL`         | `http://10.192.1.1:13305`                   | serveur lemonade        |
| `LLM_MODEL`       | `Qwen4-35B-A3B-GGUF-UD-Q4_K_XL`             | identifiant du modèle   |
| `PIXABAY_API_KEY` | *(vide)*                                    | clé [Pixabay](https://pixabay.com/api/docs/) ; sans elle, pas d'illustration |

Exemple :

```bash
LLM_URL=http://localhost:13305 LLM_MODEL=mon-modele ./venv/bin/uvicorn app.main:app
```

## Lancement

```bash
./venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Puis ouvrez <http://localhost:8000>.

## Utilisation

- **Générer** : décrivez la recette voulue, patientez le temps du modèle
  local (la recette est enregistrée même si l'illustration échoue).
- **Catalogue** : vos recettes groupées par catégories ; puces cliquables
  pour filtrer ; recherche avec suggestions en direct dans le menu latéral.
- **Fiche** : ingrédients, étapes, badges (catégorie, temps, portions) ;
  boutons Modifier, Imprimer (PDF A4, un onglet), Supprimer.
- **Modifier** : décrivez le changement ; la recette est réécrite par le
  modèle (écrasement simple, l'image est conservée).

Les données (base SQLite et images) vivent dans `data/` (gitignoré).

## Tests

```bash
./venv/bin/python -m pytest tests/ -q
```

Les tests n'effectuent aucun appel réseau : le LLM et Pixabay sont mockés.