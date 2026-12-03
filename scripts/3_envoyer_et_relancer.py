import os
import sys
import imaplib
import smtplib
import email
from email.header import decode_header
from email.mime.text import MIMEText
from datetime import datetime
import gspread
from dotenv import load_dotenv

load_dotenv()

SENDER_NAME = os.getenv("SENDER_NAME", "Candidat").strip()
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")
SA_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_PASS = (os.getenv("GMAIL_APP_PASSWORD") or "").replace(" ", "")
DAILY_CAP = int(os.getenv("DAILY_SEND_CAP", "4"))


def find_drafts_folder(imap):
    _, folders = imap.list()
    for f in folders:
        decoded = f.decode("utf-8", errors="ignore")
        if "\\Drafts" in decoded:
            return decoded.split(' "/" ')[-1].strip('"')
    return "[Gmail]/Brouillons"


def decode_str(s):
    if not s:
        return ""
    return "".join(
        p.decode(enc or "utf-8", errors="ignore") if isinstance(p, bytes) else p
        for p, enc in decode_header(s)
    )


def has_reply_from_domain(imap, domain):
    imap.select("INBOX")
    _, nums = imap.search(None, f'(FROM "{domain}")')
    return len(nums[0].split()) > 0


def main():
    wave = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    wave_limit = max(1, DAILY_CAP // 2)
    today_fr = datetime.now().strftime("%d/%m/%Y")

    gc = gspread.service_account(filename=SA_FILE)
    ws = gc.open_by_key(SHEET_ID).worksheet("Candidatures")
    records = ws.get_all_records()

    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(GMAIL_USER, GMAIL_PASS)
    drafts_folder = find_drafts_folder(imap)

    # Indexer les brouillons existants par destinataire
    imap.select(drafts_folder)
    _, draft_nums = imap.search(None, "ALL")
    drafts_by_to = {}
    for num in draft_nums[0].split():
        _, msg_data = imap.fetch(num, "(RFC822)")
        raw = msg_data[0][1]
        msg = email.message_from_bytes(raw)
        to_addr = email.utils.parseaddr(msg.get("To", ""))[1].lower()
        if to_addr:
            drafts_by_to[to_addr] = (num, raw, msg)

    smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465)
    smtp.login(GMAIL_USER, GMAIL_PASS)

    sent_count = 0

    try:
        # 1. Envoi des candidatures Validées
        for idx, row in enumerate(records, start=2):
            if sent_count >= wave_limit:
                break
            if row.get("Statut") != "Validée":
                continue

            next_step = str(row.get("Prochaine étape", ""))
            dest = ""
            if "Dest:" in next_step:
                dest = next_step.split("Dest:")[-1].strip().lower()

            if not dest or dest not in drafts_by_to:
                ws.update_cell(idx, 9, "Repérée")
                ws.update_cell(idx, 15, "Annulée manuellement (brouillon supprimé)")
                continue

            num, raw_bytes, msg = drafts_by_to[dest]
            smtp.sendmail(GMAIL_USER, [dest], raw_bytes)

            # Supprimer le brouillon après envoi réussi
            imap.select(drafts_folder)
            imap.store(num, "+FLAGS", "\\Deleted")
            imap.expunge()

            ws.update_cell(idx, 9, "Envoyée")
            ws.update_cell(idx, 10, today_fr)
            ws.update_cell(idx, 15, "Attente réponse (relance auto à J+7)")
            sent_count += 1

        # 2. Relances à J+7 (uniquement lors de la vague 2)
        if wave == 2 and sent_count < wave_limit:
            for idx, row in enumerate(records, start=2):
                if sent_count >= wave_limit:
                    break
                if (
                    row.get("Statut") == "Envoyée"
                    and str(row.get("Date de relance", "")).strip() == today_fr
                    and row.get("Réponse") in ("", "Aucune")
                    and "Relancée" not in str(row.get("Prochaine étape", ""))
                ):
                    next_step = str(row.get("Prochaine étape", ""))
                    dest = next_step.split("Dest:")[-1].strip().lower() if "Dest:" in next_step else ""
                    if not dest or "@" not in dest:
                        continue
                    domain = dest.split("@")[-1]
                    if has_reply_from_domain(imap, domain):
                        ws.update_cell(idx, 13, "Automatique")
                        ws.update_cell(idx, 15, "Réponse détectée dans Gmail — relance annulée")
                        continue

                    # Retrouver le message envoyé pour répondre dans le même fil
                    imap.select('"[Gmail]/Messages envoyés"')
                    _, sent_nums = imap.search(None, f'(TO "{dest}")')
                    if not sent_nums[0].split():
                        continue
                    last_num = sent_nums[0].split()[-1]
                    _, sdata = imap.fetch(last_num, "(RFC822)")
                    orig_msg = email.message_from_bytes(sdata[0][1])
                    orig_subj = decode_str(orig_msg.get("Subject", ""))
                    orig_id = orig_msg.get("Message-ID", "")

                    date_envoi = row.get("Date d'envoi", "")
                    intitule_poste = row.get("Intitulé du poste", "")
                    entreprise = row.get("Entreprise", "")

                    followup_body = (
                        f"Bonjour,\n\n"
                        f"Je me permets de revenir vers vous au sujet de ma candidature envoyée le {date_envoi} "
                        f"pour le poste de {intitule_poste} au sein de {entreprise}. "
                        f"Je reste très intéressé par vos projets et me tiens à votre disposition pour en discuter.\n\n"
                        f"Bien cordialement,\n{SENDER_NAME}"
                    )
                    reply = MIMEText(followup_body, "plain", "utf-8")
                    reply["From"] = f"{SENDER_NAME} <{GMAIL_USER}>"
                    reply["To"] = dest
                    reply["Subject"] = f"Re: {orig_subj}" if not orig_subj.startswith("Re:") else orig_subj
                    if orig_id:
                        reply["In-Reply-To"] = orig_id
                        reply["References"] = orig_id

                    smtp.sendmail(GMAIL_USER, [dest], reply.as_bytes())
                    ws.update_cell(idx, 15, f"Relancée le {today_fr}")
                    sent_count += 1
    finally:
        smtp.quit()
        imap.logout()

    print(f"[OK] Vague {wave} terminée : {sent_count} mail(s) envoyé(s).")


if __name__ == "__main__":
    main()