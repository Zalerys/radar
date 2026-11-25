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

## Indeed (branché le 25/11/2026)

Non officiel : API GraphQL de l'appli mobile, `POST https://apis.indeed.com/graphql`, en-têtes `indeed-api-key` (clé publique de l'appli, dans `config.json`), `indeed-co: FR`, `indeed-locale: fr-FR`, User-Agent iPhone.
`jobSearch(what, location{where, radius, radiusUnit:KILOMETERS}, sort:DATE, filters{date{field:"dateOnIndeed", start:"Nd"}})` renvoie la description complète, l'entreprise, le lieu et parfois le salaire. Une requête par intitulé. Essai « développeur web », Lyon, 3 jours : 50 offres.
Si la clé change (HTTP 401/403), la source se coupe pour la nuit : récupérer la nouvelle clé dans l'appli ou dans JobSpy (github.com/speedyapply/JobSpy, `jobspy/indeed/constant.py`).

## Welcome to the Jungle (branché le 25/11/2026)

Non officiel : index Algolia public du site (`wttj_jobs_production_fr`, App ID et clé de recherche visibles dans la page, recopiés dans `config.json`). Recherche autour du centre de la commune (geo.api.gouv.fr), filtre `published_at_timestamp`. Champs : `name`, `organization`, `offices`, `contract_type`, `salary_minimum/maximum`, `summary`, `key_missions`, `profile`, `remote`.
Essai « développeur web », Lyon 20 km, 3 jours : une poignée d'offres (site surtout startups/tech).

## HelloWork (branché le 25/11/2026)

Page publique `https://www.hellowork.com/fr-fr/emploi/recherche.html?k=…&l=…&ray=…&st=date` : 24 cartes (`data-cy="serpCard"`), âge « il y a N heures ». Fiche `…/emplois/ID.html` avec un JSON-LD `JobPosting` (description complète), lue seulement pour les meilleures pistes. 4 s entre deux pages.

## APEC (non branchée)

`POST https://www.apec.fr/cms/webservices/rechercheOffre` : bloquée par l'anti-robot DataDome (403), même avec les en-têtes du site. Seuls des services payants (Apify) contournent ça.

## Serveurs MCP trouvés (25/11/2026)

Pas utilisés directement : le bot tourne seul la nuit, sans assistant IA pour appeler un MCP. On a repris leurs méthodes dans le code.
- France Travail : github.com/JoJoLaBagarre/france-travail-mcp et github.com/mohamed-amine-ben-mallessa/francetravail-mcp (API officielle, mêmes identifiants que nous).
- JobSpy : github.com/speedyapply/JobSpy (`uvx mcp-jobspy`), non officiel, LinkedIn + Indeed + Glassdoor + HelloWork… ; variantes andrijdavid/jobspy-mcp, borgius/jobspy-mcp-server.
- Welcome to the Jungle : github.com/clement-igonet/wttj-mcp (non officiel).
- Apify (payant à l'usage) : acteurs MCP pour WTTJ, HelloWork, APEC, « france-jobs-scraper ».
