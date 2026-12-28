# localCook — document de conception

Date : 2026-12-28
Auteur : orchestrateur pi (session avec l'utilisateur)
Statut : en attente d'approbation

## Intent et pourquoi

L'utilisateur veut un petit logiciel local « livre de cuisine assisté par IA » :
décrire une recette en langage naturel, la faire générer par un modèle local,
la stocker, la retravailler par prompt (« rends ce hachis parmentier
végétarien »), la parcourir comme un vrai livre de cuisine structuré, et
l'imprimer sur une seule page A4.

Usage : mono-utilisateur, sur sa propre machine, sans cloud. Le modèle
d'inférence est le même que celui qui sert au développement — aucun test
automatisé ne touchera le vrai modèle.

## Goals

1. Générer une recette structurée (titre, catégorie, description, ingrédients,
   étapes, temps, portions) à partir d'un prompt utilisateur, via le LLM local.
2. Stocker les recettes en local (SQLite) et les parcourir dans un catalogue
   structuré par catégories.
3. Modifier une recette existante par prompt : la recette est écrasée par la
   version modifiée (décision utilisateur).
4. Rechercher avec suggestions en direct dans le menu latéral.
5. Produire une version imprimable une seule page A4 via un bouton « Imprimer ».
6. Illustrer les recettes avec des images Openverse (décision utilisateur :
   on garde les illustrations), avec repli gracieux si le service est indisponible.
7. Interface chaleureuse, colorée, minimaliste ; deux pages ; menu latéral.

## Non-goals

- Pas d'authentification ni de multi-utilisateur.
- Pas de LLM distant / cloud ; uniquement lemonade-server local.
- Pas de versioning des recettes (écrasement simple).
- Pas de liste de courses, planning de repas, notation.
- Pas d'app mobile native ; web responsive bureau d'abord.

## Anti-goals

- Pas de dépendance externe obligatoire au démarrage : si Openverse est
  muet, l'app doit rester utilisable (placeholder).
- Pas de sortie LLM non défensive : une réponse malformée ne doit jamais
  corrompre la base ni planter le serveur.
- Pas de PDF qui déborde sur 2 pages pour une recette normale.

## Constraints

- LLM : lemonade-server `http://10.192.1.1:13305`, API compatible OpenAI
  (`/v1/chat/completions`), modèle `Qwen4-35B-A3B-GGUF-UD-Q4_K_XL`.
  Vérifié joignable le 2026-12-28.
- Stockage local sur la machine d'exécution : SQLite (stdlib `sqlite3`, pas
  d'ORM — décision consignée juin) + dossier `data/images/`.
- Impression A4 stricte : WeasyPrint + `@page A4` (décision consignée juin),
  polices emoji via fonts-dejavu.
- Chemins résolus depuis `PROJECT_ROOT` (robuste au cwd de lancement —
  décision consignée juin).
- Config LLM via variables d'environnement `LLM_URL` / `LLM_MODEL` avec les
  valeurs ci-dessus par défaut (décision consignée juin : port et id modèle
  corrigés).
- Machine : Python 3.13.5, pas de pip système ni ensurepip ; PyPI joignable ;
  libs Pango/HarfBuzz présentes (WeasyPrint faisable). Setup venv :
  `python3 -m venv --without-pip venv` puis bootstrap `get-pip.py`.

## Approaches

Trois façons de construire l'app ont été envisagées :

1. **SPA React + backend Node/Python** — écartée : surdimensionnée pour un
   usage mono-utilisateur local ; ajoute un build front sans benefit visible.
2. **Front statique pur (JS + localStorage)** — écartée : appels LLM depuis
   le navigateur (CORS vers 10.192.1.1), stockage fragile, recherche et
   PDF A4 plus pénibles.
3. **App web serveur FastAPI + Jinja2 (rendered server-side) + SQLite** —
   retenue : même stack que la version juin (décisions consignées réutilisables),
   minimale, un seul processus, PDF via WeasyPrint côté serveur.

**Reconstruction from scratch** : le code de la version juin n'est pas
récupérable (remote GitHub limité à `README.md` + `prompt.md` ; ancienne
machine inaccessible). On reconstruit depuis zéro selon l'architecture ci-dessous,
en réutilisant les décisions consignées de juin comme contraintes.

## Décisions utilisateur (2026-12-28)

1. **Modification = écrasement** de la recette originale (pas de versions).
2. **Illustrations conservées** (Openverse, comme la version juin).

## Architecture

```
localCook/
├── app/
│   ├── main.py          # FastAPI : lifespan (init_db), routes, static
│   ├── db.py            # sqlite3 stdlib : schéma, CRUD, recherche LIKE
│   ├── llm.py           # client lemonade (httpx) + parsing défensif JSON
│   ├── images.py        # recherche/téléchargement Openverse, repli None
│   ├── pdf.py           # WeasyPrint : HTML impression → PDF A4 1 page
│   ├── config.py        # LLM_URL, LLM_MODEL, chemins, catégories
│   ├── templates/       # base, generer, catalogue, detail, modifier, impression
│   └── static/          # style.css, app.js (recherche+suggestions, spinner)
├── tests/               # pytest — mocks LLM et Openverse
├── data/                # localCook.db, images/  (gitignoré)
├── requirements.txt
├── venv/
└── README.md
```

## Modèle de données

Table `recipes` :

| colonne      | type   | note                                              |
|--------------|--------|---------------------------------------------------|
| id           | INTEGER PK | autoincrement                                  |
| title        | TEXT NOT NULL |                                               |
| category     | TEXT NOT NULL | une des catégories fixes, défaut « Autre »     |
| description  | TEXT   |                                                   |
| prompt       | TEXT   | prompt ayant généré/modifié pour la dernière fois |
| ingredients  | TEXT NOT NULL | JSON `[{quantite, unite, nom}]` (décision juin) |
| steps        | TEXT NOT NULL | JSON `["étape…", …]`                         |
| prep_time    | TEXT   | ex. « 15 min »                                    |
| cook_time    | TEXT   |                                                   |
| servings     | TEXT   | ex. « 4 »                                         |
| image_path   | TEXT   | NULL = placeholder (décision juin)                |
| created_at   | TEXT NOT NULL | ISO 8601                                      |
| updated_at   | TEXT NOT NULL | ISO 8601                                      |

Catégories fixes (décision juin, repli « Autre ») :
`Entrées`, `Plats principaux`, `Accompagnements`, `Desserts`, `Boissons`, `Autre`.
Normalisation défensive : insensible à la casse/accents ; toute valeur inconnue
→ « Autre ».

## Routes et comportement

| Route | Méthode | Comportement |
|---|---|---|
| `/` | GET | Page « Générer » : zone de prompt + bouton |
| `/generer` | POST | prompt → LLM → sauvegarde → image (séquentielle, timeout global ≤ 12 s, échec toléré) → 302 vers `/recettes/<id>` |
| `/recettes` | GET | Catalogue groupé par catégories ; filtre `?q=` |
| `/recettes/<id>` | GET | Fiche détail |
| `/recettes/<id>/modifier` | GET | Fiche + champ « Décris la modification » |
| `/recettes/<id>/modifier` | POST | recette actuelle + prompt de changement → LLM → écrasement → 302 fiche |
| `/recettes/<id>/supprimer` | POST | Suppression (décision builder : UX minimale d'un livre de cuisine ; hors spec stricte) |
| `/recettes/<id>/imprimer` | GET | PDF A4 (WeasyPrint), servi inline dans un nouvel onglet |
| `/api/recherche?q=` | GET | JSON suggestions (8 max) pour le menu latéral |
| `/data/images/…` | GET | Statique : illustrations |

Erreurs : LLM injoignable ou JSON invalide → HTTP 502 avec message clair en
français (décision juin). Échec image → recette quand même enregistrée,
`image_path=None` + placeholder (décision juin).

## Intégration LLM

- `POST {LLM_URL}/v1/chat/completions`, `model=LLM_MODEL`, messages system+user.
- SYSTEM_PROMPT (français) : « Tu es un chef cuisinier français. Réponds
  uniquement par un objet JSON strict, sans texte autour, de la forme :
  `{"titre": ..., "categorie": ..., "description": ..., "ingredients":
  [{"quantite": ..., "unite": ..., "nom": ...}], "etapes": [...],
  "temps_preparation": ..., "temps_cuisson": ..., "portions": ...}`.
  Choisis la catégorie parmi : Entrées, Plats principaux, Accompagnements,
  Desserts, Boissons, Autre. »
- Génération : user message = prompt brut.
- Modification : user message = recette actuelle sérialisée en JSON +
  « Applique cette modification : <prompt utilisateur> » ; mêmes schéma et
  parsing ; écrasement de la ligne existante (`updated_at` rafraîchi,
  `prompt` mis à jour).
- Parsing défensif (décision juin) : retirer fences ```json, extraire du
  premier `{` au dernier `}` ; validation des champs requis ; sinon 502.
- Timeout httpx généreux (180 s) : un modèle local 35B peut être lent.
- `temperature` 0.7 (génération), 0.4 (modification — plus près de la
  demande).

## Images (Openverse)

- Récupération **séquentielle dans la requête** (pas de BackgroundTasks ni de
  polling) : le timeout global est borné à **12 s** pour **3 URLs candidates
  maximum** ; au-delà ou en cas d'échec, `image_path=None`. Décision
d'orchestrateur (relecture builder) : l'appel LLM dure déjà plusieurs dizaines
de secondes, ≤ 12 s de plus est acceptable et évite une UX de rafraîchissement.
- Toujours **après** la sauvegarde de la recette (l'échec image ne doit pas
  empêcher la sauvegarde — décision juin).
- `GET https://api.openverse.org/v1/images/?q=<titre + ingrédients
  principaux>&page_size=5` ; téléchargement de la première image dont l'URL
  répond dans `data/images/<id>.<ext>` (extension d'origine conservée).
- Échec (réseau, 404, timeout global) → `image_path=None`, placeholder coloré
  avec initiale de la recette dans l'UI et le PDF.
- **Modification** : l'image existante est conservée (pas de re-récupération).

## Recherche et suggestions

- Menu latéral : champ de recherche permanent.
- Saisie → debounce 200 ms → `GET /api/recherche?q=` → dropdown sous le champ :
  lignes « titre — catégorie », clic → fiche recette ; Entrée →
  `/recettes?q=…` (catalogue filtré).
- SQL : `LIKE` sur `title` et `ingredients` (décision juin : le LIKE porte
  aussi sur les ingrédients), insensible à la casse, 8 résultats max.
- Catalogue `?q=` : mêmes filtres, regroupement par catégories conservé.

## Impression A4 (1 page)

- Template HTML dédié `impression.html` : en-tête (titre, catégorie, temps,
  portions), corps en 2 colonnes (ingrédients | étapes), image optionnelle
  petite, pied de page discret.
- CSS `@page { size: A4; margin: 12mm }` (décision juin) ; fonts-dejavu pour
  les emoji (décision juin).
- Garde-fou 1 page : `pdf.py` compte les pages via pymupdf ; si > 1, réduction
  progressive du `font-size` (×0.9, max 5 itérations) puis re-rendu. Au-delà,
  le PDF est quand même servi (recette très longue = cas limite documenté).

## Interface et style

Palette chaleureuse minimaliste : fond crème `#FDF6EC`, accent terracotta
`#E07A5F`, vert olive `#81B29A`, moutarde `#F2CC8F`, texte `#3D405B`.
Cartes arrondies, ombres douces, beaucoup d'espace blanc, polices système,
emoji en accents. Menu latéral fixe (~260 px) : titre « localCook », liens
« Générer » / « Catalogue », barre de recherche + dropdown.

Page « Générer » :

```
┌────────────┬───────────────────────────────────────┐
│  localCook │   Générer une recette                 │
│  Générer   │  ┌─────────────────────────────────┐  │
│  Catalogue │  │ Décris la recette que tu veux…  │  │
│  🔍        │  └─────────────────────────────────┘  │
│  [sugg.]   │  [ 🍳 Générer ]   (spinner pendant)   │
└────────────┴───────────────────────────────────────┘
```

Page « Catalogue » : puces de catégories cliquables (filtre), grille de cartes
(image ou placeholder, titre, catégorie, temps) ; vide → message d'invitation
à générer la première recette.

Fiche recette : titre, image, badges (catégorie, temps, portions), description,
liste d'ingrédients, étapes numérotées, boutons « Modifier », « Imprimer »,
« Supprimer » (avec confirmation JS).

Page « Modifier » : résumé de la recette + champ « Décris la modification
souhaitée » + bouton « Appliquer les modifications ».

## Lancement

`./venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000` (même commande
que la version juin). Setup venv : `python3 -m venv --without-pip venv` puis
bootstrap pip via `get-pip.py` (pip/ensurepip absents du système).

## Catalogue — filtres

Puces de catégories cliquables (`?cat=<catégorie>`) indépendantes de la
recherche plein texte (`?q=`) ; les deux se combinent. Décision builder
(relecture), notée ici pour cohérence.

## Tests

Automatisés (pytest, mocks systématiques de `llm.py` et `images.py` — aucun
appel réseau dans les tests) :

- `db` : CRUD, round-trip JSON ingrédients/étapes, recherche LIKE, écrasement.
- `llm` : parsing JSON propre / fences / prose autour / invalide → 502 ;
  normalisation catégorie → « Autre ».
- `routes` : génération (mock LLM+image, redirection, enregistrement) ;
  échec LLM → 502 ; échec image → enregistrement quand même ; modification
  (écrasement effectif, `updated_at`/`prompt` mis à jour) ; catalogue
  groupement + filtre `q` ; `/api/recherche` (suggestions, vide) ;
  suppression ; route impression (PDF généré, 1 page sur contenu normal).
- `pdf` : template rendu, boucle de réduction si contenu dense.

Manuels (liste remise à l'utilisateur à la fin, non automatisables car le
vrai modèle ne peut pas être testé automatiquement) : génération réelle,
modification réelle, recherche avec suggestions, impression A4, hors-ligne
Openverse.

## Ce qui reste au builder

- Ordre d'implémentation et découpage des commits.
- Détails CSS fins (espacements, breakpoints).
- Intitulés exacts des messages d'erreur UI.
- Gestion du debounce et de l'accessibilité clavier du dropdown de recherche.