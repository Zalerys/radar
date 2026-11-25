"""Journal horodaté sur la sortie standard (lu par `docker logs` et le dashboard)."""
import re
import sys
from datetime import datetime

_JETON = re.compile(r"bot\d+:[A-Za-z0-9_-]{20,}")


def log(*parties):
    texte = " ".join(str(p) for p in parties)
    texte = _JETON.sub("bot***", texte)
    print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {texte}", file=sys.stdout, flush=True)
