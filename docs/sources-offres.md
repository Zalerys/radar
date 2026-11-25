# Sources d'offres : notes de test (25/11/2026)

## LinkedIn sans compte (pages publiques)

| Usage | Adresse | Résultat |
|---|---|---|
| Recherche | `https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=...&location=...&f_TPR=r86400&start=0` | 200, 10 offres par page (`<li>`), `start` par pas de 10 |
| Fiche complète | `https://www.linkedin.com/jobs/view/ID` | 200, description dans `show-more-less-html__markup`, « Type d'emploi », secteur |
| Fiche (API guest) | `https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/ID` | 429, bloquée plus de 2 min après la rafale |

Champs de la recherche : titre (`base-search-card__title`), entreprise (`base-search-card__subtitle`), lieu (`job-search-card__location`), date (`datetime=`), lien (`base-card__full-link`, ID = nombre final de l'URL).

- `f_TPR=r86400` = publiées dans les dernières 24 h.
- User-Agent de navigateur nécessaire.
- **Limite** : 429 après environ 4 à 5 requêtes en quelques secondes. Espacer de plusieurs secondes, peu de pages par profil, gérer le 429 (attendre puis réessayer une fois, sinon passer).
- Sans compte : aucun risque pour un compte LinkedIn. Pas de MCP nécessaire.

Essai « développeur web », Paris, 24 h : LITY (fullstack Martech 65-75 k€), BAO, Allianz Partners, Urban Linker, Wezen…

## France Travail

API officielle gratuite (francetravail.io, « Offres d'emploi v2 »), identifiants client à créer par Gustave. Pas encore testée.
