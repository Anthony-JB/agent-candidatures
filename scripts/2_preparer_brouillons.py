import os
import json
import imaplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
import gspread
from jinja2 import Environment, FileSystemLoader
from xhtml2pdf import pisa
from dotenv import load_dotenv

load_dotenv()

SENDER_NAME = os.getenv("SENDER_NAME", "Candidat").strip()
SAFE_SENDER_NAME = "".join(c for c in SENDER_NAME if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_")
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
SA_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_PASS = (os.getenv("GMAIL_APP_PASSWORD") or "").replace(" ", "")


def find_drafts_folder(imap):
    _, folders = imap.list()
    for f in folders:
        decoded = f.decode("utf-8", errors="ignore")
        if "\\Drafts" in decoded:
            return decoded.split(' "/" ')[-1].strip('"')
    return "[Gmail]/Brouillons"


def render_cv_pdf(cv_data, output_path):
    env = Environment(loader=FileSystemLoader("templates"))
    template = env.get_template("cv_template.html")
    lang = cv_data.get("lang", "fr")
    labels = (
        {
            "label_exp": "Expériences Professionnelles",
            "label_proj": "Projets Techniques & Académiques",
            "label_edu": "Formation Académique",
            "label_skills": "Stack Technique, Certifications & Langues",
        }
        if lang == "fr"
        else {
            "label_exp": "Professional Experience",
            "label_proj": "Key Technical & Academic Projects",
            "label_edu": "Education",
            "label_skills": "Technical Stack, Certifications & Languages",
        }
    )
    html_out = template.render(**cv_data, **labels)
    with open(output_path, "wb") as pdf_file:
        pisa.CreatePDF(html_out, dest=pdf_file)


def create_gmail_draft(imap, drafts_folder, to_email, subject, body, pdf_path):
    msg = MIMEMultipart()
    msg["From"] = f"{SENDER_NAME} <{GMAIL_USER}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    with open(pdf_path, "rb") as f:
        part = MIMEApplication(f.read(), Name=os.path.basename(pdf_path))
    part["Content-Disposition"] = f'attachment; filename="{os.path.basename(pdf_path)}"'
    msg.attach(part)

    imap.append(drafts_folder, "\\Draft", None, msg.as_bytes())


def main():
    if not os.path.exists("data/candidatures_pretes.json"):
        print("[ERREUR] data/candidatures_pretes.json introuvable.")
        return

    with open("data/candidatures_pretes.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    today_iso = datetime.now().strftime("%Y-%m-%d")
    today_fr = datetime.now().strftime("%d/%m/%Y")
    out_dir = os.path.join("output", today_iso)
    os.makedirs(out_dir, exist_ok=True)

    gc = gspread.service_account(filename=SA_FILE)
    ws = gc.open_by_key(SHEET_ID).worksheet("Candidatures")

    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(GMAIL_USER, GMAIL_PASS)
    drafts_folder = find_drafts_folder(imap)

    rows_to_append = []

    try:
        for item in data.get("candidatures", []):
            score = int(item.get("pertinence", 0))
            entreprise = item.get("entreprise", "Entreprise")
            safe_name = "".join(c for c in entreprise if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_")

            if score < 4:
                rows_to_append.append([
                    today_fr, item.get("intitule", ""), entreprise, item.get("ville", ""),
                    item.get("type", "Offre publiée"), item.get("source", ""), item.get("lien", ""),
                    score, "Repérée", "", "", "", "Aucune", "", "Écartée (note < 4)", "", item.get("justification", "")
                ])
                continue

            pdf_path = os.path.join(out_dir, f"CV_{SAFE_SENDER_NAME}_{safe_name}.pdf")
            render_cv_pdf(item["cv_adapte"], pdf_path)

            dest = str(item.get("email_destinataire", "")).strip()
            if dest and "@" in dest:
                create_gmail_draft(imap, drafts_folder, dest, item["objet_mail"], item["corps_mail"], pdf_path)
                statut = "Validée"
                next_step = f"Envoi auto prévu (brouillon créé) | Dest: {dest}"
            else:
                statut = "A COMPLETER"
                next_step = f"Soumettre sur portail (CV prêt : {pdf_path})"

            rows_to_append.append([
                today_fr, item.get("intitule", ""), entreprise, item.get("ville", ""),
                item.get("type", "Offre publiée"), item.get("source", ""), item.get("lien", ""),
                score, statut, "", pdf_path, "", "Aucune", "", next_step, "", item.get("justification", "")
            ])

        if rows_to_append:
            ws.append_rows(rows_to_append, value_input_option="USER_ENTERED")
    finally:
        imap.logout()

    print(f"[OK] {len(rows_to_append)} lignes traitées et ajoutées au Google Sheet.")


if __name__ == "__main__":
    main()