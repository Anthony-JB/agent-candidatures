# Agent Candidatures — Pipeline Automatisé de Recherche d'Emploi

Pipeline hybride combinant **Python**, l'**API Gemini** et **Antigravity Automations** pour collecter des alertes e-mail, filtrer les offres pertinentes, enrichir les contacts recruteurs, générer des CV PDF adaptés, préparer les brouillons Gmail, orchestrer les vagues d'envoi et suivre les relances à J+7 dans Google Sheets.

## Architecture du pipeline

1. **Routine du soir (17h00 — Antigravity Automation)**
   - `scripts/1_collecte.py` : lit les alertes non lues du libellé Gmail `Alertes-Emploi` via IMAP, suit les liens des annonces, extrait le texte brut (JSON-LD `JobPosting` / HTML) et dédoublonne par rapport au Google Sheet.
   - `scripts/generer_candidatures.py` : filtre les offres pertinentes via l'API Gemini (streaming + retry + modèle de secours) et génère le contenu personnalisé (CV et e-mail) dans `data/candidatures_pretes.json`.
   - **Enrichissement web (Antigravity)** : recherche les adresses e-mail directes des recruteurs/entreprises pour les offres sans contact explicite (sans inventer d'adresse).
   - `scripts/2_preparer_brouillons.py` : compile le CV PDF sur mesure via Jinja2 + xhtml2pdf, crée les brouillons Gmail pour les offres avec e-mail, ou marque les offres portail en statut `A COMPLETER` dans Google Sheets.

2. **Routine du matin (07h50 — Planificateur de tâches Windows)**
   - `scripts/routine_matin.py` orchestre séquentiellement (avec verrou journalier anti-doublon) :
     - `scripts/4_bilan_matin.py` : détecte les réponses reçues via IMAP, met à jour le suivi et envoie un récapitulatif quotidien par e-mail.
     - `scripts/3_envoyer_et_relancer.py 1` : envoie la première vague de brouillons.
     - Pause automatique (1h avant 10h00, 5 min en cas de démarrage tardif).
     - `scripts/3_envoyer_et_relancer.py 2` : envoie la seconde vague et déclenche les relances automatiques à J+7.

## Structure du projet

```text
├── .agent/workflows/emails.md           # Workflow d'extraction d'e-mails
├── credentials/                         # Clé JSON du compte de service Google (ignoré par Git)
├── data/                                # Fichiers JSON intermédiaires et verrou journalier (ignoré par Git)
├── output/                              # CV PDF générés (ignoré par Git)
├── scripts/
│   ├── 1_collecte.py                    # Collecte IMAP et scraping léger des alertes
│   ├── generer_candidatures.py          # Filtrage et rédaction IA via Gemini API
│   ├── routine_collecte_ia.py           # Enchaînement collecte + génération IA
│   ├── 2_preparer_brouillons.py         # Compilation PDF, brouillons Gmail et écriture Sheets
│   ├── 3_envoyer_et_relancer.py         # Envoi par vagues et relances J+7
│   ├── 4_bilan_matin.py                 # Détection des réponses et rapport matinal
│   └── routine_matin.py                 # Orchestrateur séquentiel du matin
├── templates/
│   ├── cv_template.html                 # Gabarit HTML personnel du CV (ignoré par Git)
│   └── cv_template.example.html         # Gabarit HTML anonymisé
├── AGENTS.md                            # Règles métier privées (ignoré par Git)
├── AGENTS.example.md                    # Modèle de règles métier
├── CV_maitre.md                         # Base source personnelle du CV (ignoré par Git)
├── CV_maitre.example.md                 # Modèle de CV source
├── modele_mail.md                       # Gabarits personnels d'e-mails (ignoré par Git)
├── modele_mail.example.md               # Modèles d'e-mails anonymisés
├── .env.example                         # Modèle de variables d'environnement
├── .gitignore
└── requirements.txt
```

## Installation et configuration

1. **Cloner le dépôt et installer les dépendances :**
   ```bash
   pip install -r requirements.txt
   ```

2. **Initialiser les fichiers de configuration locaux :**
   ```bash
   cp .env.example .env
   cp AGENTS.example.md AGENTS.md
   cp CV_maitre.example.md CV_maitre.md
   cp modele_mail.example.md modele_mail.md
   cp templates/cv_template.example.html templates/cv_template.html
   ```

3. **Renseigner `.env` et vos fichiers personnels :**
   - Compléter `SENDER_NAME`, `GMAIL_USER`, `GMAIL_APP_PASSWORD` (mot de passe d'application Google à 16 caractères), `GOOGLE_SHEET_ID` et `GEMINI_API_KEY`.
   - Personnaliser `CV_maitre.md`, `modele_mail.md`, `AGENTS.md` et `templates/cv_template.html`.

4. **Configurer Google Sheets :**
   - Activer l'**API Google Sheets** sur le projet Google Cloud associé.
   - Placer la clé JSON du compte de service dans `credentials/service_account.json`.
   - Partager le Google Sheet (onglet `Candidatures`) en mode **Éditeur** avec l'adresse `client_email` du compte de service.

5. **Planification :**
   - **Antigravity Automations :** programmer la tâche quotidienne du soir à `17h00` pour exécuter `scripts/routine_collecte_ia.py`, enrichir les e-mails manquants dans `data/candidatures_pretes.json`avec /emails et lancer `scripts/2_preparer_brouillons.py`.
   - **Planificateur de tâches Windows :** programmer une tâche quotidienne à `07h50` exécutant `scripts/routine_matin.py` (avec l'option *« Exécuter la tâche dès que possible si un démarrage planifié est manqué »* activée).