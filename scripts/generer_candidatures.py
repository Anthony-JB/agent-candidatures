import json
import os
import re
import time
from pathlib import Path
import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv()

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.8-flash")


def read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def deduplicate_offers(offres: list[dict]) -> list[dict]:
    """Fusionne les entrées ayant exactement la même description (ex: liens multiples d'une même newsletter)."""
    unique = []
    seen_descriptions = {}

    for item in offres:
        desc_key = item.get("description", "").strip()[:1000]
        if desc_key and desc_key in seen_descriptions:
            existing = seen_descriptions[desc_key]
            lien = item.get("lien", "")
            if lien and lien != existing.get("lien"):
                existing.setdefault("liens_supplementaires", []).append(lien)
            continue
        copy_item = dict(item)
        if desc_key:
            seen_descriptions[desc_key] = copy_item
        unique.append(copy_item)

    return unique


def generate_stream_with_retry(client: genai.Client, prompt: str, model_name: str, max_retries: int = 3) -> str:
    for attempt in range(max_retries):
        try:
            stream = client.models.generate_content_stream(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.2,
                ),
            )
            chunks = []
            for chunk in stream:
                if chunk.text:
                    chunks.append(chunk.text)
            raw = "".join(chunks).strip()
            if not raw:
                raise httpx.RemoteProtocolError("Réponse vide reçue du serveur.")
            return re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
        except (errors.APIError, httpx.HTTPError) as e:
            code = getattr(e, "code", type(e).__name__)
            is_transient = isinstance(e, httpx.HTTPError) or code in (429, 500, 502, 503, 504)
            if is_transient and attempt < max_retries - 1:
                wait_seconds = 10 * (2 ** attempt)
                print(f"[{model_name} - Tentative {attempt + 1}/{max_retries}] Erreur ({code}). Nouvel essai dans {wait_seconds}s...")
                time.sleep(wait_seconds)
            else:
                raise


def main():
    offres_path = Path("data/offres_du_jour.json")
    if not offres_path.exists():
        print("Aucune offre trouvée, arrêt.")
        return

    data = json.loads(offres_path.read_text(encoding="utf-8"))
    offres = data.get("offres", data) if isinstance(data, dict) else data
    if not offres:
        print("Liste d'offres vide, rien à générer.")
        return

    offres_uniques = deduplicate_offers(offres)
    print(f"Traitement de {len(offres_uniques)} alerte(s) unique(s) (sur {len(offres)} collectées)...")

    agents_rules = read_text("AGENTS.md")
    cv_maitre = read_text("CV_maitre.md")
    modele_mail = read_text("modele_mail.md")

    prompt = f"""
Applique strictement les règles définies dans AGENTS.md pour générer le JSON attendu dans data/candidatures_pretes.json.

CONSIGNES DE TRI ET D'EXTRACTION :
- Certains éléments de data/offres_du_jour.json sont des newsletters groupées contenant plusieurs annonces dans "description" : sépare chaque offre pertinente pour le profil de CV_maitre.md (Data Scientist, Ingénieur IA, Machine Learning, Data Engineer) et élimine les postes hors-sujet ou en doublon.
- Priorise les entreprises de taille petite à moyenne (startups, scale-ups, ESN spécialisées, laboratoires, organismes de santé) qui traitent les candidatures directes, et relègue les très grands groupes (CAC40, banques, défense type Safran/Thales/Accenture) sauf offre IA Santé exceptionnelle.
- Limite la sortie aux 5 meilleures offres maximum (pertinence >= 4).
- Renseigne "email_destinataire" uniquement si une adresse e-mail recruteur/entreprise vérifiée figure dans l'offre ; sinon laisse "".

=== AGENTS.md ===
{agents_rules}

=== CV_maitre.md ===
{cv_maitre}

=== modele_mail.md ===
{modele_mail}

=== data/offres_du_jour.json ===
{json.dumps(offres_uniques, ensure_ascii=False, indent=2)}
"""

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    models_to_try = [PRIMARY_MODEL]
    if FALLBACK_MODEL and FALLBACK_MODEL != PRIMARY_MODEL:
        models_to_try.append(FALLBACK_MODEL)

    raw_output = None
    last_err = None
    for model_name in models_to_try:
        try:
            print(f"Appel API Gemini ({model_name}) en cours...")
            raw_output = generate_stream_with_retry(client, prompt, model_name)
            used_model = model_name
            break
        except Exception as e:
            last_err = e
            print(f"Échec sur {model_name} ({type(e).__name__}), bascule sur le modèle suivant...")

    if raw_output is None:
        raise last_err

    candidatures = json.loads(raw_output)
    Path("data/candidatures_pretes.json").write_text(
        json.dumps(candidatures, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    items = candidatures.get("candidatures", candidatures) if isinstance(candidatures, dict) else candidatures
    print(f"[OK] {len(items)} candidature(s) générée(s) avec succès via {used_model}.")


if __name__ == "__main__":
    main()