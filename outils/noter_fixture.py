"""Note les offres de tests/fixtures/linkedin_recherche.html pour un profil (sans réseau)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.score import score_mots  # noqa: E402
from app.sources.linkedin import analyser_recherche  # noqa: E402

page = (Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "linkedin_recherche.html").read_text()
profil = {"metier": sys.argv[1], "mots": sys.argv[2].split(",") if len(sys.argv) > 2 else [], "contrats": []}
for o in analyser_recherche(page):
    print(*score_mots(o, profil), "|", o["title"])
