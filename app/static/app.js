/* localCook — interactions côté client (vanilla JS, sans dépendance). */
(function () {
  "use strict";

  /* ---- Spinner de génération ----
     L'appel au modèle local est lent (plusieurs dizaines de secondes) :
     on désactive le bouton et on informe l'utilisateur. */
  var form = document.getElementById("form-generer");
  if (form) {
    form.addEventListener("submit", function () {
      var bouton = form.querySelector("button[type=submit]");
      if (bouton) {
        bouton.disabled = true;
        bouton.textContent = "⏳ Génération…";
      }
      var statut = document.getElementById("gen-status");
      if (statut) {
        statut.textContent = "Génération en cours… cela peut prendre un moment.";
      }
    });
  }

  /* ---- Recherche avec suggestions (câblage en tâche 9) ----
     Le dropdown reste vide tant que /api/recherche n'existe pas. */
})();