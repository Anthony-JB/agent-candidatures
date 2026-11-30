---
description: Recherche approfondie des e-mails recruteurs et préparation des brouillons Gmail
---

# Règles d'exécution (Quota minimal, taux de détection maximal)
1. **Périmètre strict :** Lis UNIQUEMENT `data/candidatures_pretes.json`. N'ouvre aucun autre fichier et n'utilise aucun outil MCP.
2. **Gradation des outils (économie de quota, zéro extrait tronqué) :**
   - **Niveau 1 — Recherche web textuelle (prioritaire) :** Lance d'abord les requêtes de recherche. Si l'e-mail apparaît déjà dans les extraits, note-le et passe immédiatement à l'offre suivante.
   - **Niveau 2 — Lecture légère de page (sans navigateur visuel) :** Si la recherche fait ressortir une URL précise (page `/contact`, `/recrutement`, `/mentions-legales` du site officiel ou annonce miroir APEC / France Travail) mais que l'extrait Google coupe le texte, récupère uniquement le texte brut de cette page (via l'outil de lecture d'URL ou via `python -c "import httpx, bs4; ..."` dans le terminal, qui ne consomme pas de quota visuel).
   - **Niveau 3 — Navigateur visuel (dernier recours plafonné) :** N'ouvre le sous-agent navigateur que si la page est rendue en JavaScript pur et que le texte brut est vide, avec un **plafond strict de 2 pages ouvertes maximum par session** — et **jamais** sur les portails ATS des grands groupes (Safran, Thales, Workday, etc.).
3. **Cibles :** Traite jusqu'à **5 candidatures** ayant `"pertinence" >= 4` et `"email_destinataire": ""`.
4. **Stratégie de recherche en 3 passes par offre :**
   - **Passe 1 (Annonce miroir non masquée) :** Recherche `"<intitule_exact>" "<entreprise>" "@"` pour retrouver l'offre republiée sur un autre site (APEC, France Travail, site carrière) où l'e-mail du recruteur apparaît en clair.
   - **Passe 2 (Scan du domaine officiel) :** Identifie le site web officiel de l'entreprise (`domaine.fr` ou `.com`) et lance `site:<domaine> "@"` puis `site:<domaine> recrutement OR carriere OR contact OR mentions-legales`.
   - **Passe 3 (Contact RH / Tech) :** Si rien ne sort, cherche `"<entreprise>" ("talent acquisition" OR "chargé de recrutement" OR "recrutement") "@"` sur le web indexé.
5. **Arbitrage de l'adresse retenue :**
   - Priorité 1 : E-mail nominatif du recruteur ou dédié recrutement (`recrutement@`, `jobs@`, `careers@`, `rh@`) trouvé dans les résultats.
   - Priorité 2 (uniquement pour les PME, startups, labos et cabinets < 250 salariés) : Adresse générale officielle trouvée sur le site (`contact@`, `bonjour@`, `info@`), comme `contact@storm-group.fr`.
   - **Zéro invention :** N'écris jamais une adresse qui n'apparaît pas textuellement dans les extraits de recherche. Si rien n'est indexé (ex: grands groupes type Safran/Thales), laisse `""`.
6. **Finalisation :** Sauvegarde `data/candidatures_pretes.json` sans toucher aux autres champs, puis exécute :
   `python scripts/2_preparer_brouillons.py`