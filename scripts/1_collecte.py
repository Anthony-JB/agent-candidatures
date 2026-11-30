import os
import re
import json
import imaplib
import email
from email.header import decode_header
from datetime import datetime
from urllib.parse import urlparse, urlunparse
import httpx
import gspread
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
SA_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_PASS = os.getenv("GMAIL_APP_PASSWORD").replace(" ", "")
ALERTS_LABEL = os.getenv("GMAIL_ALERTS_LABEL", "Alertes-Emploi")

JOB_URL_PATTERNS = (
    "linkedin.com/jobs/view",
    "linkedin.com/comm/jobs/view",
    "welcometothejungle.com/",
    "apec.fr/",
    "francetravail.fr/offres/recherche/detail",
    "hellowork.com/",
    "cadremploi.fr/",
    "indeed.com/",
)

IGNORED_EMAIL_DOMAINS = (
    "linkedin.com", "hellowork.com", "cadremploi.fr", "apec.fr",
    "francetravail.fr", "indeed.com", "welcometothejungle.com",
    "sentry.io", "example.com", "w3.org", "schema.org",
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}


def normalize_url(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def extract_recruiter_email(text: str) -> str:
    matches = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
    for addr in matches:
        lower = addr.lower()
        if lower.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")):
            continue
        domain = lower.split("@")[-1]
        if not any(ignored in domain for ignored in IGNORED_EMAIL_DOMAINS):
            return lower
    return ""


def fetch_offer_page(client: httpx.Client, raw_url: str) -> dict | None:
    try:
        resp = client.get(raw_url, follow_redirects=True, timeout=10.0)
        final_url = normalize_url(str(resp.url))
        parsed = urlparse(final_url)
        # Ignorer les liens vers la page d'accueil ou les pages de recherche
        if parsed.path.rstrip("/") in ("", "/fr-fr", "/fr", "/jobs"):
            return None
        if resp.status_code != 200:
            return {"lien": final_url, "titre": "", "entreprise": "", "lieu": "", "description": "", "email_contact": ""}

        soup = BeautifulSoup(resp.text, "html.parser")
        title, company, location, desc = "", "", "", ""

        # Extraction JSON-LD JobPosting si disponible (Hellowork, WTTJ, APEC...)
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                ld = json.loads(script.string or "")
                items = ld if isinstance(ld, list) else [ld]
                for obj in items:
                    if isinstance(obj, dict) and obj.get("@type") == "JobPosting":
                        title = obj.get("title", "")
                        org = obj.get("hiringOrganization", {})
                        if isinstance(org, dict):
                            company = org.get("name", "")
                        loc = obj.get("jobLocation", {})
                        if isinstance(loc, list) and loc:
                            loc = loc[0]
                        if isinstance(loc, dict):
                            addr = loc.get("address", {})
                            if isinstance(addr, dict):
                                location = addr.get("addressLocality", "")
                        raw_desc = obj.get("description", "")
                        desc = BeautifulSoup(raw_desc, "html.parser").get_text(" ", strip=True)
                        break
            except Exception:
                continue

        page_text = soup.get_text(" ", strip=True)
        if not desc:
            desc = page_text[:3500]
        else:
            desc = desc[:3500]

        found_email = extract_recruiter_email(page_text)
        return {
            "lien": final_url,
            "titre": title,
            "entreprise": company,
            "lieu": location,
            "description": desc,
            "email_contact": found_email,
        }
    except Exception:
        return {"lien": normalize_url(raw_url), "titre": "", "entreprise": "", "lieu": "", "description": "", "email_contact": ""}


def get_sheet():
    gc = gspread.service_account(filename=SA_FILE)
    return gc.open_by_key(SHEET_ID).worksheet("Candidatures")


def get_existing_urls(ws) -> set[str]:
    records = ws.get_all_records()
    return {
        normalize_url(str(r.get("Lien", ""))).lower()
        for r in records
        if r.get("Lien")
    }


def decode_mime_str(s: str) -> str:
    if not s:
        return ""
    return "".join(
        p.decode(enc or "utf-8", errors="ignore") if isinstance(p, bytes) else p
        for p, enc in decode_header(s)
    )


def collect_email_alerts(existing_urls: set[str]) -> list[dict]:
    offers = []
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    mail.login(GMAIL_USER, GMAIL_PASS)
    status, _ = mail.select(f'"{ALERTS_LABEL}"')
    if status != "OK":
        print(f"[ERREUR] Libellé '{ALERTS_LABEL}' introuvable dans Gmail.")
        mail.logout()
        return offers

    _, msg_nums = mail.search(None, "UNSEEN")
    with httpx.Client(headers=HEADERS) as client:
        for num in msg_nums[0].split()[:15]:
            _, data = mail.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(data[0][1])
            subject = decode_mime_str(msg.get("Subject"))
            sender = decode_mime_str(msg.get("From"))

            html_body, plain_body = "", ""
            for part in msg.walk():
                ctype = part.get_content_type()
                payload = part.get_payload(decode=True)
                if not payload:
                    continue
                if ctype == "text/html" and not html_body:
                    html_body = payload.decode("utf-8", errors="ignore")
                elif ctype == "text/plain" and not plain_body:
                    plain_body = payload.decode("utf-8", errors="ignore")

            raw_links = []
            text_excerpt = ""
            if html_body:
                soup = BeautifulSoup(html_body, "html.parser")
                text_excerpt = soup.get_text(" ", strip=True)[:3500]
                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    if any(pat in href for pat in JOB_URL_PATTERNS) and href not in raw_links:
                        raw_links.append(href)
            else:
                text_excerpt = plain_body[:3500]

            if not raw_links:
                fallback_id = f"mail-alert-{num.decode()}"
                if fallback_id not in existing_urls:
                    existing_urls.add(fallback_id)
                    offers.append({
                        "source": f"Alerte Email ({sender[:40]})",
                        "titre": subject,
                        "entreprise": "À extraire du texte",
                        "lieu": "À extraire du texte",
                        "contrat": "À extraire",
                        "lien": fallback_id,
                        "email_contact": extract_recruiter_email(text_excerpt),
                        "description": text_excerpt,
                    })
                continue

            for raw_link in raw_links[:6]:
                enriched = fetch_offer_page(client, raw_link)
                if not enriched:
                    continue
                clean_link = enriched["lien"]
                if clean_link.lower() in existing_urls:
                    continue
                existing_urls.add(clean_link.lower())

                offers.append({
                    "source": f"Alerte Email ({sender[:40]})",
                    "titre": enriched["titre"] or subject,
                    "entreprise": enriched["entreprise"] or "À extraire du texte",
                    "lieu": enriched["lieu"] or "À extraire du texte",
                    "contrat": "À extraire",
                    "lien": clean_link,
                    "email_contact": enriched["email_contact"] or extract_recruiter_email(text_excerpt),
                    "description": enriched["description"] or text_excerpt,
                })

    mail.logout()
    return offers


def main():
    os.makedirs("data", exist_ok=True)
    ws = get_sheet()
    existing_urls = get_existing_urls(ws)

    all_offers = collect_email_alerts(existing_urls)[:12]

    payload = {
        "date_collecte": datetime.now().strftime("%Y-%m-%d"),
        "nb_offres": len(all_offers),
        "offres": all_offers,
    }
    with open("data/offres_du_jour.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[OK] {len(all_offers)} nouvelles offres enregistrées dans data/offres_du_jour.json")


if __name__ == "__main__":
    main()