import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

LOCK_FILE = Path("data/matin_done.txt")


def already_ran_today() -> bool:
    today = datetime.now().strftime("%Y-%m-%d")
    return LOCK_FILE.exists() and LOCK_FILE.read_text(encoding="utf-8").strip() == today


def mark_done_today():
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.write_text(datetime.now().strftime("%Y-%m-%d"), encoding="utf-8")


def run_step(args: list[str]):
    res = subprocess.run([sys.executable, *args])
    if res.returncode != 0:
        print(f"[ERREUR] Échec sur {' '.join(args)} (code {res.returncode})")
        sys.exit(res.returncode)


def main():
    if already_ran_today():
        print("La routine du matin a déjà été exécutée aujourd'hui, arrêt.")
        return

    # 1. Détection des réponses + bilan matin
    run_step(["scripts/4_bilan_matin.py"])

    # 2. Envoi Vague 1
    run_step(["scripts/3_envoyer_et_relancer.py", "1"])

    # 3. Pause adaptée selon l'heure réelle d'exécution
    now = datetime.now()
    wait_seconds = 3600 if now.hour < 10 else 300  # 1h si allumé tôt, 5 min si allumé après 10h
    print(f"Pause de {wait_seconds // 60} min avant la Vague 2 et les relances J+7...")
    time.sleep(wait_seconds)

    # 4. Envoi Vague 2 + relances J+7
    run_step(["scripts/3_envoyer_et_relancer.py", "2"])

    mark_done_today()
    print("[OK] Routine du matin terminée.")


if __name__ == "__main__":
    main()