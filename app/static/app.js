/* localCook — interactions côté client (vanilla JS, sans dépendance). */
(function () {
  "use strict";

  /* ---- Spinner pour les formulaires appelant le LLM ----
     L'appel au modèle local est lent (plusieurs dizaines de secondes) :
     on désactive le bouton et on informe l'utilisateur.
     S'applique à tout <form data-attente-llm> (génération, modification). */
  document.querySelectorAll("form[data-attente-llm]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var bouton = form.querySelector("button[type=submit]");
      if (bouton) {
        bouton.disabled = true;
        bouton.textContent = "⏳ Génération…";
      }
      var statut = form.querySelector(".status");
      if (statut) {
        statut.textContent = "Génération en cours… cela peut prendre un moment.";
      }
    });
  });

  /* ---- Recherche avec suggestions (câblage en tâche 9) ----
     Le dropdown reste vide tant que /api/recherche n'existe pas. */
})();