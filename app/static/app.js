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

  /* ---- Recherche avec suggestions ----
     Debounce 200 ms, dropdown sous le champ, Entrée → catalogue filtré. */
  var champ = document.getElementById("search-input");
  var dropdown = document.getElementById("search-suggestions");
  if (champ && dropdown) {
    var minuterie = null;

    function fermer() {
      dropdown.hidden = true;
      dropdown.innerHTML = "";
    }

    function afficher(suggestions) {
      dropdown.innerHTML = "";
      if (!suggestions.length) { fermer(); return; }
      suggestions.forEach(function (s) {
        var ligne = document.createElement("button");
        ligne.type = "button";
        ligne.className = "suggestion";
        var titre = document.createElement("span");
        titre.textContent = s.title;
        var badge = document.createElement("span");
        badge.className = "badge";
        badge.textContent = s.category;
        ligne.appendChild(titre);
        ligne.appendChild(badge);
        ligne.addEventListener("click", function () {
          location = "/recettes/" + s.id;
        });
        dropdown.appendChild(ligne);
      });
      dropdown.hidden = false;
    }

    champ.addEventListener("input", function () {
      var valeur = champ.value.trim();
      clearTimeout(minuterie);
      if (!valeur) { fermer(); return; }
      minuterie = setTimeout(function () {
        fetch("/api/recherche?q=" + encodeURIComponent(valeur))
          .then(function (r) { return r.json(); })
          .then(afficher)
          .catch(fermer);
      }, 200);
    });

    champ.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        var valeur = champ.value.trim();
        location = "/recettes" + (valeur ? "?q=" + encodeURIComponent(valeur) : "");
      } else if (e.key === "Escape") {
        fermer();
      }
    });

    document.addEventListener("click", function (e) {
      if (e.target !== champ && !dropdown.contains(e.target)) fermer();
    });
  }
})();