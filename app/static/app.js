/* localCook — interactions côté client (vanilla JS, sans dépendance). */
(function () {
  "use strict";

  /* ---- Attente LLM : streaming temps réel + barre de progression (issue #2) ----
     Un formulaire portant `data-stream` intercepte la soumission et consomme
     la route Server-Sent Events : phases (barre de progression) + fragments
     de texte écrits en direct par le modèle, puis redirection vers la fiche.
     Sans fetch, ou si le flux échoue : soumission classique du formulaire
     (le simple spinner prend alors le relais). */
  document.querySelectorAll("form[data-attente-llm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var urlStream = form.getAttribute("data-stream");
      if (urlStream && window.fetch && window.ReadableStream) {
        e.preventDefault();
        lancerStream(form, urlStream);
      } else {
        afficherAttente(form);
      }
    });
  });

  function afficherAttente(form) {
    var bouton = form.querySelector("button[type=submit]");
    if (bouton) {
      bouton.disabled = true;
      bouton.textContent = "⏳ Génération…";
    }
    var statut = form.querySelector(".status");
    if (statut) {
      statut.textContent = "Génération en cours… cela peut prendre un moment.";
    }
  }

  /* Panneau de suivi (barre + flux), créé à la volée après le formulaire. */
  function creerSuivi(form) {
    var existant = form.nextElementSibling;
    if (existant && existant.classList && existant.classList.contains("suivi")) {
      return existant;
    }
    var suivi = document.createElement("div");
    suivi.className = "suivi card";
    suivi.innerHTML =
      '<p class="suivi-message" role="status" aria-live="polite"></p>' +
      '<div class="barre" role="progressbar" aria-valuemin="0" aria-valuemax="100"' +
      ' aria-valuenow="0" aria-label="Progression de la génération">' +
      '<div class="barre-remplissage"></div></div>' +
      '<pre class="flux-llm" hidden></pre>';
    form.insertAdjacentElement("afterend", suivi);
    return suivi;
  }

  function lancerStream(form, url) {
    var bouton = form.querySelector("button[type=submit]");
    var texteBouton = bouton ? bouton.textContent : "";
    var suivre = creerSuivi(form);
    var messageEl = suivre.querySelector(".suivi-message");
    var barre = suivre.querySelector(".barre");
    var remplissage = suivre.querySelector(".barre-remplissage");
    var fluxEl = suivre.querySelector(".flux-llm");
    var termine = false;
    var fluxEtabli = false;

    if (bouton) {
      bouton.disabled = true;
      bouton.textContent = "⏳ Génération…";
    }
    var ancienneErreur = suivre.querySelector(".erreur");
    if (ancienneErreur) { ancienneErreur.remove(); }
    fluxEl.textContent = "";
    fluxEl.hidden = true;
    remplissage.style.width = "0%";
    remplissage.classList.remove("actif");
    barre.setAttribute("aria-valuenow", "0");
    messageEl.textContent = "Démarrage de la génération…";

    function restaurerBouton() {
      if (!bouton) { return; }
      bouton.disabled = false;
      bouton.textContent = texteBouton;
    }

    function afficherErreur(message) {
      if (termine) { return; }
      termine = true;
      remplissage.classList.remove("actif");
      messageEl.textContent = "";
      var erreur = document.createElement("div");
      erreur.className = "erreur";
      erreur.textContent = message;
      suivre.appendChild(erreur);
      restaurerBouton();
    }

    function traiterEvenement(event, data) {
      if (termine) { return; }
      if (event === "phase") {
        var pourcentage = Math.round((data.etape / data.total) * 100);
        remplissage.style.width = pourcentage + "%";
        barre.setAttribute("aria-valuenow", String(pourcentage));
        messageEl.textContent = data.message;
      } else if (event === "token") {
        if (fluxEl.hidden) {
          fluxEl.hidden = false;
          remplissage.classList.add("actif");  /* rayures animées pendant l'écriture */
        }
        fluxEl.textContent += data.texte;
        fluxEl.scrollTop = fluxEl.scrollHeight;
      } else if (event === "done") {
        termine = true;
        remplissage.classList.remove("actif");
        remplissage.style.width = "100%";
        barre.setAttribute("aria-valuenow", "100");
        messageEl.textContent = "Terminé ! Redirection…";
        setTimeout(function () { location = data.url; }, 450);
      } else if (event === "error") {
        afficherErreur(data.message);
      }
    }

    /* Un bloc SSE = lignes `event:`/`data:` séparées par une ligne vide. */
    function traiterBloc(bloc) {
      var event = "message";
      var data = "";
      bloc.split("\n").forEach(function (ligne) {
        ligne = ligne.replace(/\r$/, "");
        if (ligne.indexOf("event:") === 0) {
          event = ligne.slice(6).trim();
        } else if (ligne.indexOf("data:") === 0) {
          data += ligne.slice(5).trim();
        }
      });
      if (!data) { return; }
      try {
        traiterEvenement(event, JSON.parse(data));
      } catch (err) {
        /* événement illisible : ignoré, le flux continue */
      }
    }

    fetch(url, {
      method: "POST",
      body: new FormData(form),
      headers: { "Accept": "text/event-stream" }
    }).then(function (reponse) {
      if (!reponse.ok || !reponse.body) {
        /* 400/404/502 ou flux non supporté : soumission classique (repli). */
        restaurerBouton();
        form.submit();
        return;
      }
      fluxEtabli = true;
      var lecteur = reponse.body.getReader();
      var decodeur = new TextDecoder();
      var accumulate = "";

      function lire() {
        return lecteur.read().then(function (resultat) {
          if (resultat.done) {
            if (accumulate.trim()) { traiterBloc(accumulate); }
            if (!termine) {
              afficherErreur("Connexion au serveur interrompue pendant la génération.");
            }
            return;
          }
          accumulate += decodeur.decode(resultat.value, { stream: true });
          var position = accumulate.indexOf("\n\n");
          while (position !== -1) {
            traiterBloc(accumulate.slice(0, position));
            accumulate = accumulate.slice(position + 2);
            position = accumulate.indexOf("\n\n");
          }
          return lire();
        });
      }
      return lire();
    }).catch(function () {
      if (fluxEtabli) {
        /* Rupture en cours de flux : pas de renvoi (risque de doublon),
           on informe l'utilisateur. */
        afficherErreur("Connexion au serveur interrompue pendant la génération.");
      } else {
        /* Serveur injoignable : soumission classique (comportement d'avant l'issue #2). */
        restaurerBouton();
        form.submit();
      }
    });
  }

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
