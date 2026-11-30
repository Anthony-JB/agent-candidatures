import subprocess
import sys

for script in ["scripts/1_collecte.py", "scripts/generer_candidatures.py"]:
    res = subprocess.run([sys.executable, script])
    if res.returncode != 0:
        sys.exit(res.returncode)