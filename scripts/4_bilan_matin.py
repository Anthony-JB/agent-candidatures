import os
import imaplib
import smtplib
from email.mime.text import MIMEText
from datetime import datetime
import gspread
from dotenv import load_dotenv

load_dotenv()

SENDER_NAME = os.getenv("SENDER_NAME", "").strip()
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
SA_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_PASS = (os.getenv("GMAIL_APP_PASSWORD") or "").replace(" ", "")


def main():
    today_fr = datetime.now().strftime("%d/%m/%Y")
    gc = gspread.service_account(filename=SA_FILE)
    ws = gc.open_by_key(SHEET_ID).worksheet("Candidatures")
    records = ws.get_all_records()

    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(GMAIL_USER, GMAIL_PASS)
    imap.select("INBOX")

    reponses_detectees = []
    a_completer = []
    pretes_envoi = 0
    relances_jour = 0

    try:
        for idx, row in enumerate(records, start=2):
            statut = row.get("Statut", "")
            if statut == "Validée":
                pretes_envoi += 1
            elif statut == "A COMPLETER":
                a_completer.append(f"- {row.get('Entreprise')} — {row.get('Intitulé du poste')} : {row.get('Lien')}")
            elif statut == "Envoyée":
                if str(row.get("Date de relance", "")).strip() == today_fr and row.get("Réponse") in ("", "Aucune"):
                    relances_jour += 1
                next_step = str(row.get("Prochaine étape", ""))
                if "Dest:" in next_step and row.get("Réponse") in ("", "Aucune"):
                    dest = next_step.split("Dest:")[-1].strip().lower()
                    if "@" in dest:
                        domain = dest.split("@")[-1]
                        _, nums = imap.search(None, f'(UNSEEN FROM "{domain}")')
                        if nums[0].split():
                            ws.update_cell(idx, 13, "Automatique")
                            ws.update_cell(idx, 14, today_fr)
                            ws.update_cell(idx, 15, "Nouveau mail reçu — vérifier dans Gmail")
                            reponses_detectees.append(f"- {row.get('Entreprise')} ({row.get('Intitulé du poste')})")
    finally:
        imap.logout()

    greeting = f"Bonjour {SENDER_NAME}," if SENDER_NAME else "Bonjour,"

    body = (
        f"{greeting}\n\n"
        f"Voici le bilan quotidien de ton agent de candidatures au {today_fr} :\n\n"
        f"1. RÉPONSES DÉTECTÉES DANS GMAIL ({len(reponses_detectees)})\n"
        + ("\n".join(reponses_detectees) if reponses_detectees else "- Aucune nouvelle réponse détectée.")
        + f"\n\n2. PROGRAMME DU JOUR\n"
        f"- Candidatures validées prêtes à partir (vagues 08h30 et 10h30) : {pretes_envoi}\n"
        f"- Relances automatiques prévues à J+7 : {relances_jour}\n\n"
        f"3. PORTAILS À COMPLÉTER MANUELLEMENT ({len(a_completer)})\n"
        + ("\n".join(a_completer[:10]) if a_completer else "- Aucun portail en attente.")
        + f"\n\nRegistre Google Sheets : https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit\n"
    )

    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = GMAIL_USER
    msg["To"] = GMAIL_USER
    msg["Subject"] = f"Bilan Candidatures – {today_fr}"

    smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465)
    smtp.login(GMAIL_USER, GMAIL_PASS)
    smtp.sendmail(GMAIL_USER, [GMAIL_USER], msg.as_bytes())
    smtp.quit()
    print("[OK] Mail de bilan matinal envoyé.")


if __name__ == "__main__":
    main()