Je veux qu'on travaille sur le développement d'un petit logiciel.


## Fonctionnement ##

Ce logiciel doit permettre deux choses :
	- Génerer des recettes de cuisine à partir d'un prompt de l'utilisateur.
	- Stocker et naviguer dans les recettes déjà générées, comme dans un livre de cuisine

Il doit être possible de charger une recette déjà générée pour la modifier (ex : l'utilisateur veut modifier une recette de hachis parmentier pour la rendre végétarienne. Il la charge et décris par son prompt le changement à faire. La recette est modifiée).

Il doit être possible de faire une version imprimable (en une seule page A4) des recettes en cliquant sur un bouton "imprimer".

## Interface ##

Deux pages distinctes, navigables par un menu latéral

La première page présente le champ pour écrire le prompt.

La deuxième page permet de naviguer dans les recettes déjà créées. Le catalogue de recettes doit être structuré.

Dans le menu latéral, il faut une barre de recherche avec des propositions qui s'affichent en dessous pendant que l'utilisateur tape sa requête.

Le style globale de l'interface doit être chaleureux, coloré et minimaliste.


## backend ##

Les prompts de l'utilisateur sont traité par un modèle d'IA local, Qwen4-35B-A3B-GGUF-UD-Q4_K_XL, qui sera servi par lemonade-server à l'adresse 10.192.1.1:13305.

Les recettes doivent être stockées en local sur la machine où sera executé le programme.


## Observation ##

Le modèle pour traiter les prompts est celui utilisé mainteant, pour le développment du logiciel.

Aucuns tests concernant le modèle ne vont donc pouvoir être fais.

Je te laisse faire le développement d'une traite, une fois les questions du brainstorming passées.

A la fin, tu m'indiqueras quels tests sont à effectuer.
