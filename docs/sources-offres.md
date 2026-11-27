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

## France Travail (site public, branché le 25/11/2026)

L'API officielle « Offres d'emploi v2 » a été retirée du catalogue francetravail.io en 2026 (« le temps d'une analyse des modalités de distribution », d'après data.gouv.fr) : les identifiants sont acceptés mais le scope `api_offresdemploiv2` est refusé (`Unknown/invalid scope(s)`). Les MCP France Travail existants (JoJoLaBagarre, mohamed-amine-ben-mallessa) passent par cette même API : ils sont bloqués aussi. L'ancienne source (`app/sources/francetravail.py`) reste en place, coupée (`francetravail.actif: false`) : la repasser à `true` si l'accès revient.

À la place, non officiel, sans compte (`app/sources/francetravail_site.py`, bloc `francetravail_site` de la config) :
- recherche : `GET https://candidat.francetravail.fr/offres/recherche?motsCles=…&lieux=<INSEE>&rayon=20&tri=1&emission=<jours>&offresPartenaires=true&range=0-19`, page HTML, 20 cartes `<li data-id-offre=…>` (titre, entreprise, lieu, contrat, « Publié il y a N jours »), 2 pages au plus, 3 s entre deux requêtes ;
- fiche : `GET https://candidat.francetravail.fr/api-descriptifoffre/offre/<id>` (JSON utilisé par le site lui-même) : description complète, contrat, salaire, compétences. Lue seulement pour les meilleures pistes.
Essai « développeur web », Lyon, 3 jours : 18 offres. HTTP 403/429 : la source se coupe pour la nuit.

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

## Profilculture (branché le 27/11/2026)

Non officiel, sans compte (`app/sources/profilculture.py`, bloc `profilculture` de la config) : site des métiers de la culture et des médias.
- liste : `GET https://www.profilculture.com/annonce/index/liste/motcle/<mots-séparés-par-des-tirets>/region/<slug>-<n>/page/<N>`, page HTML, 30 cartes `<a class="link_offre">` (titre `h6`, structure + lieu dans `.entity small`, contrat et date `jj/mm/aa` en `<span>` sans classe), les plus récentes d'abord, 2 pages au plus, 3 s entre deux requêtes. Pas de recherche par rayon : on filtre par la région du département de l'ami, le filtre de distance fait le reste. La recherche par mots-clés est large (des postes voisins remontent) : c'est le tri qui choisit.
- fiche : `GET https://www.profilculture.com/annonce/<slug>-<id>.html`, sections `h4.desc_poste / desc_profil / desc_ets` et `h4.renum` (rémunération). Lue seulement pour les meilleures pistes.
Essai « chargé de production », Paris, 7 jours : 28 offres ; « chargé de communication », Grand Est : 2.

## Emploi Culture Grand Est (branché le 27/11/2026)

Site WordPress (WP Job Manager) des offres de la culture en Grand Est (`app/sources/emploiculture_ge.py`). Flux RSS public de la recherche : `GET https://emploiculturegrandest.fr/?feed=job_feed&search_keywords=…&posts_per_page=50` ; chaque `<item>` donne titre, lien, date, description complète (`content:encoded`), `job_listing:company`, `job_listing:location` (adresse complète, réduite à « CP Ville »), `job_listing:job_type`. Pas de fiche à lire. Interrogé seulement si la ville de l'ami est dans un département du Grand Est (08, 10, 51, 52, 54, 55, 57, 67, 68, 88).
Essai « communication », 7 jours : 1 offre (17 sur toute la durée de mise en ligne) : petit volume.

Les deux sites culture ne sont interrogés que pour un profil de la culture : `texte.profil_culture` cherche dans le métier, les autres intitulés et les mots-clés des mots comme culturel, spectacle, théâtre, musée, patrimoine, régisseur, billetterie, publics… (au 27/11 : Zoé oui, Léa non).

## Choisir le service public (branché le 27/11/2026)

Site officiel des offres des trois fonctions publiques (`app/sources/servicepublic.py`, bloc `servicepublic`), pages publiques sans compte, pour tous les profils.
- liste : `GET https://choisirleservicepublic.gouv.fr/nos-offres/filtres/mot-cles/<intitulé>/localisation/<id>[-<id>…]/date-de-publication/<dernieres_48_heures|7_derniers_jours|14_derniers_jours>/[page/N/]`, 20 cartes par page (`.fr-card__title`, champs `sr-only` Localisation / Employeur, « En ligne depuis le … »), 3 pages au plus, 3 s entre deux requêtes ; 404 = aucune offre. Les identifiants de département sont dans `LOCALISATION` (lus dans le formulaire). Paris et la petite couronne (75, 92, 93, 94) sont cherchés ensemble.
- la recherche par mots-clés est très large (« visuel merchandising » remonte des infirmiers) : on ne garde que les titres qui partagent un mot utile avec l'intitulé (`proche`).
- lieu : « Paris » ou « Département (NN) » ; un département seul est jugé vague par `geo.analyser_lieu` (l'offre reste, sans distance).
- employeur parfois réduit à « Communes » : le nom est alors pris en fin de titre (« … - Mairie du Vésinet »).
- fiche : `GET …/offre-emploi/<slug>/`, JSON-LD `JobPosting` (description, employeur) + « Nature de l'emploi » (titulaires / contractuels). Lue pour les meilleures pistes.
- le site est parfois lent (délais de 30 s) : un second essai, puis on passe.
Essai Paris, 7 jours : « Médiateur culturel » 5, « Responsable développement des publics » 12, « Chef de projet » 34, « chargé de communication » 8, « visuel merchandising » 1.

## Station F (branché le 27/11/2026)

Offres des start-up du campus (`app/sources/stationf.py`, bloc `stationf`), pour tous les profils. Site « career site » Welcome Kit : même moteur Algolia que WTTJ (app `CSEKHVMS53`, index `wk_cms_jobs_production_careers`), avec une clé de recherche publique restreinte au site Station F, lue à chaque tournée dans `https://jobs.stationf.co/search` (`input#algolia_api_key`) car elle peut changer.
- une requête par intitulé : `query`, `aroundLatLng` (centre de la ville) + `aroundRadius` (rayon de l'ami) + `aroundPrecision` égal au rayon (sinon le tri se fait par distance et non par pertinence), 100 résultats ; pas de filtre de date dans l'index : on garde `published_at` dans la fenêtre.
- conversion par `wttj.convertir` ; lien `https://jobs.stationf.co/companies/<organisation>/jobs/<slug>`.
- recherche très large : titres filtrés par `texte.titre_proche` (au moins un mot utile commun avec l'intitulé), comme Choisir le service public.
- fiche : JSON-LD `JobPosting` (à lire avec `strict=False`, retours à la ligne bruts).
- environ 630 offres, 400 à Paris (L'Oréal et Walter Learning en font un tiers), beaucoup de stages ; environ 60 % sont aussi sur WTTJ (fusionnées par la tournée).
Essai Paris, 30 jours : « Chef de projet » 2, « chargé de communication » 3 (stages), « chef de projet influence », « visuel merchandising », « médiateur culturel » 0.
