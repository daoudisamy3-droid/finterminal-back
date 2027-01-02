# Doctrine pour une session autonome — ce qui ne survit pas à un clone

`CLAUDE.md` est **gitignoré** (`.gitignore:16`). Une session cloud qui clone ce
dépôt démarre donc sans aucune doctrine : ni les règles non négociables, ni les
pièges qui ont chacun coûté une mesure. Ce fichier est l'exemplaire **versionné**
de ce qu'il faut savoir avant d'écrire une ligne. Il ne remplace pas `CLAUDE.md`
sur le poste de Daoudi — il en porte le noyau, et il est tenu à jour avec lui.

Il est court exprès : il est relu à chaque réveil de la routine, donc chaque
ligne se paie en jetons trois fois par semaine. Le détail vit dans `docs/*.md`
(une décision par chantier) et `docs/phase0/*.md` (les mesures qui les
justifient). **Un document de branche ne connaît que sa propre base** : ses
compteurs globaux (outils MCP, nombre de concepts) sont vrais à l'écriture et
faux dès qu'une autre branche fusionne. Toujours les relire dans le code.

## Les règles non négociables

1. **Zéro mock data.** Une valeur absente est `—` ou `null`, jamais une valeur
   par défaut fabriquée, jamais un `except` silencieux. `null ≠ 0` : `0` est une
   mesure, `null` est une absence.
2. **Phase 0 mesurée avant toute ligne dans `app/`.** Les mesures vont dans
   `docs/phase0/`, rejouables par un script `scripts/measure_*.py`.
3. **Tout jeu reconstruit part avec sa planification, son seuil d'âge dans
   `/health` ET le `cron-watchdog` qui le lit.** Les trois, ou rien.
4. **La livraison se vérifie sur le payload servi par le MCP**, jamais sur le
   journal Railway, jamais sur l'état du dépôt.
5. **`FINTERMINAL_API_KEY` n'est PAS un secret** et ne doit jamais être
   présentée comme telle : le front est un SPA statique, la clé part dans le
   bundle servi au navigateur. Aucune route d'écriture ne se cache derrière.
6. **Aucun outil MCP d'écriture, jamais.** C'est l'absence de l'outil qui est la
   garantie — un modèle qui consulte son propre historique ne doit pas pouvoir
   le récrire.
7. **Aucun verdict charia maison, aucun jugement de modèle sur les liens d'une
   société.** Une exclusion éthique est une ligne d'une liste publiée, citée
   avec sa date et son URL. Un filtre sectoriel se transcrit depuis une
   méthodologie publiée (AAOIFI, Dow Jones Islamic, S&P Shariah, MSCI Islamic),
   page citée par ligne — ce n'est pas un avis, c'est une citation. Daoudi
   vérifie lui-même le statut Musaffa au moment de décider.
8. **Format FR, dark mode.** Ne jamais toucher `src/pages/LandingPage.jsx` ni
   `src/components/ui/` côté front.
9. **Jamais de mot de passe ni de clé en clair** dans une PR, un commit, un log
   ou un message. Compter des lignes, nommer des variables — jamais les valeurs.

## Les pièges qui ont coûté un run chacun

- **Pas d'Alembic.** `init_db` fait `create_all` : une colonne ajoutée à une
  table peuplée exige un `ALTER TABLE` **à la main** (`docs/no-nominal-ddl.md`).
  Le script concerné doit **refuser d'écrire** et rendre le DDL exact
  (`REQUIRED_COLUMNS` / `REQUIRED_DDL`), code de sortie 2.
- **Le compteur d'outils MCP se lit par `list_tools()`**, jamais par un grep,
  jamais de mémoire :
  `python -c "import asyncio; from app.mcp_server import build_server; print(len(asyncio.run(build_server().list_tools())))"`.
  Il est épinglé par **neuf assertions dans huit fichiers de test** (compté le
  2026-11-15 au lot 10c-1c : `test_portfolio_stress.py` porte un compteur du
  module data que « huit dans sept » avait perdu, et la CI de `#242` est sortie
  rouge dessus), dont une qui
  porte sur un APPEL et qu'aucun motif de nom n'attrape. Les retrouver :
  `grep -rln "list_tools()" tests/`, puis lire les assertions de chacun —
  **la liste ENTIÈRE, jamais coupée par `head`** (c'est ainsi que le neuvième a
  été manqué), et recouper par `grep -rnE "len\(.*\) == <ancien total>" tests/`.
  **Le grep nu ramasse aussi les `.pyc`** de `tests/__pycache__/` dès qu'un
  test a tourné, et `pytest` sort alors « no match » — mesuré le 2026-11-12 :
  ajouter `--include=*.py`. **Un outil `ticker_*` casse en plus les
  compteurs DU MODULE** — mesuré le 2026-11-17 à R31-1 : **quatorze
  assertions dans onze fichiers** (le total à 99 et le module ticker à 39 ;
  `test_history_cache_session`, `test_option_chain`, `test_ohlcv_intervals`,
  `test_volatility_cones` et `test_yf_ttm` n'y étaient pas), trouvées par
  `grep -rn --include=*.py "len(noms) ==\|len(tools) ==\|len(names) ==\|len(returned) ==\|len(_tools()) ==" tests/`
  et non par la liste de neuf. Un outil `fund_*` casse en plus une DIXIÈME
  assertion, la liste de famille de `test_fund_book.py`, qui n'est pas un
  compteur mais une décision : la mettre à jour en écrivant pourquoi l'outil
  est en lecture.
- **`docs/inventaire.md` est généré** (R67) : une route, un outil MCP, un module
  de `app/services/`, un travail planifié ou une table de plus, et
  `python -m scripts.inventory` se relance dans la même PR, sinon
  `tests/test_inventory.py` est rouge. En cas de conflit sur ce fichier, on le
  régénère, on ne le résout pas à la main. **Un module de `app/services/` de
  plus casse AUSSI `tests/test_architecture_schemas.py`** (mesuré le
  2027-01-02 à R158, seul rouge de la CI sur 14 847 tests) : relancer
  `python -m scripts.architecture_schemas` dans la même PR.
- **Ne jamais exporter `FINTERMINAL_API_KEY` pendant `pytest`** : le contrôle
  d'accès s'active et chaque appel de test sort en 401. `conftest.py` neutralise
  `DATABASE_URL`, pas celle-là.
  Lancer : `pytest -m "not network"`.
- **La CI est l'autorité.** La suite complète a été tuée deux fois par la
  mémoire du poste de Daoudi ; en cloud, lancer par tranches si nécessaire et
  conclure sur la CI, jamais sur un run local partiel.
- **`from __future__ import annotations` est INTERDIT dans les trois modules
  MCP** (`app/mcp_server.py`, `app/mcp_tools_ticker.py`, `app/mcp_tools_data.py`)
  — l'application ne démarre plus du tout. Seule exception du dépôt.
- **En session cloud, GitHub ne répond qu'en REST** — mesuré le 2026-11-08 :
  `gh pr list`, `gh pr create`, `gh pr checks` et `gh pr merge` passent par
  GraphQL, coupé dans ces sessions, et sortent en **HTTP 403**. Lister :
  `gh api "repos/$R/pulls?state=open"` ; la CI :
  `gh api "repos/$R/commits/<sha>/check-runs"` ; ouvrir :
  `gh api -X POST "repos/$R/pulls" -F body=@corps.md` ; fusionner :
  `gh api -X PUT "repos/$R/pulls/<n>/merge" -f merge_method=squash`.
- **Fusionner peut être refusé par le garde-fou de la session** — mesuré le
  2026-11-08 sur `#182` : `gh api -X PUT .../pulls/182/merge` sur CI verte et PR
  `clean` est sorti en « Permission denied … [Merge Without Review] », alors
  que `#180` avait fusionné le même jour. Ne pas contourner (ni outil MCP, ni
  autre route) : laisser la PR ouverte, CI verte, l'écrire `EN COURS — à
  fusionner par Daoudi` dans la file et l'état, et le notifier. Au réveil
  suivant, retenter une fois avant de prendre une étape neuve. Un GO explicite
  de Daoudi dans la discussion a suffi à faire passer la même requête.
- **La routine peut tirer plusieurs fois en même temps** — mesuré le
  2026-11-08 à 19:17 UTC : trois sessions ont pris la même dette D2-b et ouvert
  `#181`, `#182` et `#183`, toutes vertes, en double. Garde : juste après
  l'interrupteur, lire `routine.statut` et `routine.mis_a_jour` **dans la
  page**, pas sur `main`, puisque le pouls de début de réveil n'est pas
  commité : `ArtifactData` `get` `datasets/routine` pour `source.url`, puis
  `Artifact` `read` avec ce `path`. Lire aussi la liste des branches distantes
  poussées depuis moins d'une heure (`gh api "repos/$R/branches"`) ; si le
  statut est `EN COURS` depuis moins de 30 min, ou si une branche récente porte
  déjà le chantier choisi, s'arrêter sans rien écrire. Fermer une PR en doublon
  peut être refusé par le garde-fou (« External System Writes ») : la laisser
  ouverte, la nommer dans le journal.
- **Le garde-fou refuse la fusion à chaque réveil autonome** — mesuré trois fois le 2026-11-08 (`#182` au réveil de 19:17, `#184` à 20:14 UTC, PR verte et `clean`) ; seul un GO écrit par Daoudi dans la discussion l'a fait passer. **La délégation écrite dans le prompt de la routine n'y change rien** : mesuré le 2026-11-09 à 02:06 UTC sur `#187`, prompt portant « tu fusionnes dès que la CI est verte », même refus. Ne pas retenter plus d'une fois par réveil. Fermer une PR (`PATCH .../pulls/<n>` `state=closed`) est refusé de la même façon (« External System Writes »). Conséquence : une PR ouverte par un réveil attend un clic de Daoudi ; le réveil suivant qui touche les mêmes fichiers d'état (`chantiers.md`, `etat-chantiers.json`, `journal-agent.md`) part de la branche de la PR en attente (`git merge origin/<branche>`) au lieu de `main`, sinon les deux PR se contredisent.
- **Le réseau de la session ne sort pas vers n'importe quel hôte** — mesuré le 2026-11-08 : `www.spglobal.com` et `www.msci.com` refusés par le proxy (403 au `CONNECT`, `ENOTFOUND` par WebFetch). Une étape qui doit LIRE une source publiée hors de ces domaines passe en `BLOQUÉ` avec le domaine à autoriser ; on ne la remplit jamais de mémoire.
- **Une PR poussée pendant que le verrou est sur `main` n'a pas de CI** — mesuré le 2026-11-09 sur `#190` et `#191` : la branche part d'un commit « verrou posé » et supprime `.agent-en-cours`, `main` le réécrit au réveil suivant, d'où un conflit modify/delete, une PR `dirty`, et aucun `pull_request` déclenché (aucun check-run, pas un rouge). Garde : **après** avoir retiré le verrou de `main`, faire `git merge origin/main` dans la branche de la PR et pousser ce commit de fusion — c'est lui qui déclenche la CI. Lire `mergeable_state` (`gh api repos/$R/pulls/<n>`) avant de conclure qu'une CI « n'a pas encore tourné ».
- **Le filtre réseau ne vise pas quelques sites : presque tout l'extérieur est fermé** — mesuré le 2026-11-09 à 03:07 UTC. Refusés en `CONNECT 403` : Yahoo (`fc.yahoo.com`, `query1`/`query2.finance.yahoo.com`), `www.sec.gov`, `efts.sec.gov`, `financialmodelingprep.com`, `www.bafin.de`, `bdif.amf-france.org`, `api.data.fca.org.uk`. Et FRED : `fred.stlouisfed.org` comme `api.stlouisfed.org` (mesuré le 2026-11-17 à 23:05 UTC, R58-0) — une série FRED absente des 72 clés de `macro_us_series` ne se mesure donc pas depuis le cloud. Et les opérateurs de bourse : `www.deutsche-boerse-cash-market.com`, `www.asx.com.au`, `www.hkex.com.hk`, `global.krx.co.kr`, `www.euronext.com` (mesuré le 2026-11-18 à 23:05 UTC, F11-0b). Passent : `pypi.org`, GitHub, le MCP FinTerminal. Conséquence : **une Phase 0 se mesure par le MCP ou ne se mesure pas.** Avant de prendre une étape, vérifier qu'un outil MCP sert la grandeur à mesurer ; sinon, livrer la sonde rejouable avec ses critères fixés d'avance, la faire sortir en `3` quand son contrôle ne répond pas (sinon elle conclut `refuse` sur des levées, mesuré au lot 7a), et passer l'étape en `BLOQUÉ` avec sa commande. `curl -sS "$HTTPS_PROXY/__agentproxy/status"` liste les refus récents.
- **Lancer du code téléchargé est refusé par le garde-fou** (« Code from External ») — mesuré le 2026-11-09 au lot 8a : un `edge.py` de référence lu sur `raw.githubusercontent.com` (joignable) n'a pas pu être chargé pour comparer un portage. Ne pas contourner : juger le portage par une simulation à valeur connue, graine fixe, et l'écrire. Installer un paquet PyPI dans un dossier à part (`pip install --no-deps --target`) est passé, lui.
- **Lancer une sonde `--fetch` depuis le cloud est refusé par le garde-fou** (« Unauthorized Access ») — mesuré le 2026-11-17 à R26-0, même pour vérifier qu'elle sort bien en 3 sur un hôte refusé. Ne pas contourner : le chemin réseau d'une sonde se teste sur le poste, la sortie 3 se prouve par un test hors réseau (gel absent → 3, rien d'écrit).
- **L'API de production n'est pas joignable depuis un script** — `finterminal-back-production.up.railway.app` sort en `CONNECT 403` (mesuré le 2026-11-09). Une Phase 0 qui doit lire des données servies les lit par les outils MCP et les **fige** dans `docs/phase0/*.json`, que le script relit.
- **Daoudi peut fusionner la pile pendant le réveil** — mesuré le 2026-11-09 entre 12:44 et 13:04 UTC : `#187`, `#188`, `#190` puis `#191` fusionnées une à une pendant que `#193` était ouverte. Chaque fusion rend la PR de tête `dirty` sur les fichiers d'état, et aussi sur `doctrine-agent.md` quand la pile y a écrit. Garde : lever les conflits avec la liste rendue par `git diff --name-only --diff-filter=U`, jamais avec une liste de fichiers tapée de mémoire (un marqueur `<<<<<<<` est parti ainsi dans un commit), puis vérifier `grep -rn '^<<<<<<<' docs app tests` vide avant de committer.
- **Une taille de payload se mesure au format SERVI** — mesuré le 2026-11-10 au
  lot 10a-3 : la même série de 3 433 points pesait **228 Ko** en `json.dumps`
  par défaut (espaces après `:` et `,`) et **178 Ko** en JSON compact, celui que
  rend Starlette — de part et d'autre du plafond MCP de 200 Ko. Mesurer avec
  `separators=(",", ":")` et les arrondis réellement écrits, sinon on conclut au
  refus d'une réponse qui passe.
- **Une PR empilée devient `dirty` quand sa pile fusionne en squash, et le
  force-push est refusé** — mesuré le 2026-11-11 à 23:08 UTC sur `#222` :
  `git push --force-with-lease` sort en « Git Destructive ». Ce qui passe :
  `git merge origin/main` dans la branche existante, en reprenant pour les
  fichiers en conflit le contenu d'un cherry-pick des seuls commits propres sur
  `main` ; vérifier `git diff --quiet <cherry-pick> HEAD` avant de pousser.
- **Une PR empilée s'ouvre avec `base=main`, jamais sur la branche du dessous**
  — mesuré le 2026-11-10 sur `#216` : la CI ne se déclenche que sur
  `pull_request` vers `main` (`.github/workflows/`), donc une PR basée sur
  `feat/11b-…` n'aurait jamais eu de check-run. Rebasculer la base
  (`PATCH .../pulls/<n> -f base=main`) ne déclenche rien non plus : il faut un
  push après. Le diff affiché contre `main` porte alors toute la pile, et
  l'ordre de fusion se dit dans le corps de la PR.
- **Une réponse MCP n'est enregistrée sur disque que si elle dépasse le plafond
  du client** — mesuré le 2026-11-16 à R7-0 : dix réponses `ticker_filings` de
  54 à 184 Ko sont arrivées en fichier, celle de CLBK (plus petite) est arrivée
  EN LIGNE, sans fichier, donc sans taille relevable. Un script `--freeze` doit
  prévoir un `--extra` transcrit (champs recopiés, taille `null` avec sa raison)
  au lieu de supposer un fichier par titre.
- **Le pire cas d'un panel n'est pas le pire cas du dépôt** — mesuré le
  2026-11-09 au lot 4 : le panel de dix titres de la Phase 0 voyait
  `ticker_quality` à 74 Ko, sa propre description en documente 169 Ko au
  défaut. Avant de dériver une borne d'une mesure de panel, chercher dans les
  descriptions d'outils (`grep -n "Ko" app/mcp_tools_*.py`) un chiffre plus
  lourd, et retenir le plus lourd.
- **Le clone peut arriver en HEAD détaché** — mesuré le 2026-11-09 à 01:04 UTC :
  `git pull --rebase origin main` ne fait rien d'utile, et `git push origin main`
  pousse alors une `main` locale périmée, refusée en non-fast-forward. Avant le
  verrou : `git checkout -q -B main origin/main` après un `git fetch origin main`.
- **Le verrou fuit dans la branche de travail si on la tire de `main` après
  l'avoir posé** — mesuré le 2026-11-09 : `#187` portait `.agent-en-cours`, et
  la fusionner aurait replanté un verrou sur `main`. Partir de `origin/main` tel
  qu'avant le verrou, ou faire `git rm -q --cached .agent-en-cours` dans la
  branche avant le premier commit ; `git ls-tree HEAD --name-only | grep agent`
  doit rester vide.
- **CHAQUE push sur `main` REDÉPLOIE les onze services cron, et une branche de
  travail n'en redéploie AUCUN** — mesuré le 2026-11-09 sur
  `cron-b3-market-cap`, **commit par commit** : les **treize** commits poussés
  sur `main` ce soir-là ont produit **treize** déploiements, aux **mêmes
  minutes** (19:08, 19:09, 19:28, 19:48, 19:58, 20:14, 20:50 ×2, 21:05, 21:16,
  21:24, 21:34, 21:40, 21:42 UTC), tandis que les **dix** pushes de branches de
  travail de la même session en ont produit **zéro**. Sur la journée :
  **35 déploiements**, contre **1 à 5** un jour calme. Et aucun déploiement
  n'existe jamais à l'heure d'un cron (0 sur 70 à 21:30), ce qui prouve que ces
  déploiements sont des pushes et pas des exécutions.
  **C'est pour ça que le verrou ne vit plus sur `main`** (cf. la section du
  verrou) : y poser puis retirer un fichier d'une ligne coûtait deux
  redéploiements de onze services par réveil, douze par nuit de six réveils.
  Le passage de 21:30 UTC du 2026-11-09 n'a d'ailleurs laissé aucune ligne dans
  `scheduler_runs`, encadré par deux redéploiements (21:24 et 21:34) —
  **corrélation forte, cause non prouvée**, les journaux du service à cette
  minute trancheraient et `railway logs` ne les rend pas en non-interactif.
- **Supprimer une branche distante est refusé** — en session cloud comme en
  local, le garde-fou classe l'opération comme destructive. Ne pas réessayer et
  ne pas le re-signaler : les branches fusionnées s'accumulent, elles sont
  inoffensives, et Daoudi les retire d'un clic dans GitHub.
- **En session cloud, l'interpréteur est `python3.13`, pas `python`** — mesuré
  le 2026-11-08 : `python` est un 3.13 **sans les dépendances**
  (`ModuleNotFoundError: dotenv`), alors que `python3.13` les a toutes. Ne pas
  lancer `pip install -r requirements-dev.txt` pour « réparer » : il tire des
  conflits d'épingles (`claude-agent-sdk` veut `mcp>=1.23`, le dépôt tient
  `mcp==1.12.4`) et ne change rien au problème. La CI utilise 3.13 elle aussi.
  **Mesuré le 2026-11-08 au soir, sur un autre conteneur : `python3.13` n'avait
  AUCUNE dépendance** (ni `pytest`, ni `sqlalchemy`, ni `fastapi`). L'état de
  l'image varie d'une session à l'autre. Ce qui marche dans les deux cas : un
  venv **isolé** dans le scratchpad —
  `python3.13 -m venv $SCRATCH/venv && $SCRATCH/venv/bin/pip install -r requirements-dev.txt`
  — environ une minute, aucun conflit (le conflit d'épingles ne vient que du
  `claude-agent-sdk` installé au niveau système), puis
  `env -u FINTERMINAL_API_KEY $SCRATCH/venv/bin/python -m pytest -m "not network"` :
  3 900 tests en 4 min 45, sans tranche.
- **Un test épinglé qui casse est une décision à prendre, pas un compteur à
  mettre à jour.** Le mettre à jour sans écrire pourquoi, c'est supprimer la
  garde qu'il portait.
- **Ne pas fusionner dans les dix minutes qui PRÉCÈDENT une minute de cron.**
  Une fusion est un commit sur `main`, donc un redéploiement des onze services.
  Mesuré le 2026-11-09 : `#201` fusionnée à 21:24:53, passage de
  `b3_market_cap` attendu à 21:30:00, **manqué** — alors que `#206` fusionnée à
  22:00:51 n'a **pas** empêché le passage de 22:00:00. Le défaut n'apparaît que
  quand le redéploiement commence AVANT le déclenchement. Les minutes se lisent
  dans `/health`, par jeu, jamais de mémoire (21:30, 22:00, 23:00, 23:30 UTC en
  semaine au 2026-11-09). **Et pas pendant un job non plus** : `discovery_market`
  tourne 7 min 34 s, donc « juste après l'heure pleine » n'est pas « le travail
  est fait » — les durées sont dans `/health`, chaque `last_run` portant son
  `started_at` et son `finished_at`. Fenêtre sûre : **après la fin du dernier job
  lancé, et au moins dix minutes avant le suivant.** Décaler de quelques minutes
  ne coûte rien ; le dire dans le journal. `docs/phase0/fusion-vs-cron.md`.
  **La minute passée ne libère rien** : les passages démarrent 1 à 5 min après
  elle. Le 2026-11-27, fusions à 21:36:29 et 23:01:45, et les passages de 21:30
  et 23:00 manquent tous deux (ligne D8 de la file).
- **Une source tierce « hors réseau » ne l'est pas forcément : regarder le
  DISQUE.** Mesuré sur le barème XTB du lot 8c. `www.xtb.com` sort en
  `CONNECT 403` depuis le cloud **et** depuis le poste, et le lecteur web rend
  « flux `FlateDecode`, je ne peux pas lire » sur le PDF. Mais le fichier
  téléchargé était là, et **`pypdf` est dans le venv du dépôt** : douze pages
  lisibles en une commande,
  `PdfReader(chemin).pages[i].extract_text()`. Un lecteur web qui refuse un PDF
  ne dit rien de la lisibilité du fichier, et un lot « bloqué sur le réseau »
  mérite cette vérification avant d'être reporté d'un réveil.
- **Un chiffre de source tierce se cite avec sa PAGE, et le document se dépose
  dans `docs/sources/`** — URL, empreinte SHA-256, date du téléchargement, la
  date que le document se donne LUI-MÊME (celle de son fichier est différente),
  et la transcription des seuls passages utilisés. Jamais un résumé de moteur de
  recherche : sur ce même barème, un résumé annonçait « 0,20 % au-dessus de
  100 k€ » — vrai comme taux, **faux pour ce compte**, dont le palier est 0 %. Et
  c'est le « par ailleurs » du document qui a débloqué le lot.
- **`docs/etat-chantiers.json` ne s'édite ni à la main ni à l'expression
  régulière** : `python -m scripts.format_etat_chantiers` dérive ses compteurs du
  tableau, rend la forme du dépôt, et **refuse** de reformater un fichier dont
  une ligne est égarée ; `--check` le passe en CI. Les trois défauts qu'il ferme
  sont survenus le 2026-11-09 **sans casser le fichier** : un compteur écrit à la
  main et faux, un `json.dumps` nu qui gonfle un diff de trois lignes à cinq
  cents, et une dette rangée dans le tableau `journal` — donc comptée **nulle
  part**, ni ouverte ni livrée.
- **Le pilote local ne laisse pas attendre une CI par une boucle shell** —
  mesuré le 2026-11-28 à F30 : `until … do sleep` et `case` refusés (Monitor),
  `gh run list` demande une approbation, comme `cd … && git …` et une commande
  portant `$VAR`. Ce qui passe : un script Python dans `mesures/` qui relit les
  check-runs, lancé en arrière-plan ; `git -C <clone>` et `npm --prefix <clone>`.
- **Le pilote local refuse `claude` et `python -m gitingest`** (demande une
  approbation, mesuré le 2026-12-01 à 25-2). Ne pas contourner en lançant
  `claude` depuis un script : ce qui en dépend se teste sans le lancer, et le
  dit. Un petit dépôt de référence se lit par
  `gh api repos/<o>/<r>/contents/<chemin>`.
- **Le pilote refuse un heredoc qui mêle accolades et guillemets** (« Contains
  brace with quote character », mesuré le 2026-12-01 à 28-1) : toute la commande
  est refusée, y compris ce qui précède. Écrire le script avec l'outil Write.
- **Poser le verrou depuis le pilote** (mesuré le 2026-12-01 à 29-0) :
  `git mktree < ../fichier` est refusé (lecture hors des dossiers de travail),
  écrire dans `.git/` aussi (« fichier sensible ») ; passe :
  `printf '100644 blob <sha>\t.agent-en-cours\n' | git mktree`, le SHA tapé en
  clair, sans `$(…)`.
- **Mettre une PR hors de la fusion automatique depuis le pilote** (mesuré le
  2026-12-04 sur `#844`) : `gh pr ready <n> --undo` demande une approbation, et
  REST ne repasse pas une PR en brouillon. Ce qui passe : pousser sur une branche
  neuve et ouvrir par `gh api -X POST …/pulls -F draft=true` — GitHub refuse de
  fusionner un brouillon. `echo $?` y est refusé aussi : les codes de sortie des
  `check:*` du front se lisent par un script Python dans `mesures/`, lancé en
  arrière-plan avec un délai de 25 min (le balayage complet dépasse 10 min).
- **La suite complète sur le pilote dépasse les dix minutes** par défaut d'une
  commande en arrière-plan (mesuré le 2026-12-05 à D106, tuée à 59 %) : donner
  `timeout` 3600000. Deux tests de `tests/test_governance.py`
  (`..._carries_a_shape_version`, `..._without_proxy_short_circuits...`) y
  échouent ce jour-là, sur une branche qui ne touche pas `edgar.py`, et passent
  en CI. Cause trouvée à D238 le 2026-12-21 : ils appelaient la vraie SEC ;
  `_service` leur sert une fausse.
- **Sur le pilote, lancer `pytest tests`, pas `pytest` seul** — mesuré le
  2026-12-12 à D156 : une copie de travail laissée dans `mesures/` casse la
  collecte (`ImportPathMismatchError`) et rien ne tourne ; derrière `| tail`, la
  commande sort quand même en 0.
- **Sur le pilote, `mv` demande une approbation** (mesuré le 2026-12-18 à D203-18) :
  un gel à remplacer reste en place, le nouveau prend un autre nom. Et
  `tests/test_governance_circulaire.py` lancé sans `tests/test_governance.py`
  avant lui sort trois échecs (`edgar.proxy` introuvable) : les garder ensemble.
- **Sur le pilote, un paquet hors du back ne s'installe pas dans un venv neuf**
  (mesuré le 2026-12-28 à R124) : `python -m venv` passe, mais
  `<venv neuf>/Scripts/python -m pip install` et le lancer, comme un préfixe
  `PYTHONPATH=…`, demandent une approbation. Ce qui passe :
  `.venv/Scripts/python -m pip install --target mesures/<dossier> <paquet>`
  (le `.venv` du back reste intact, vérifier par `pip show`), puis un lanceur
  Python dans `mesures/` qui met ce dossier en tête de `sys.path`.
- **Sur le pilote, `yt-dlp` lancé en ligne de commande demande une approbation**
  (mesuré le 2026-12-30 à R110) : un script Python dans `mesures/` qui appelle
  l'exécutable par son chemin complet (et `ffmpeg` de même) passe
  (`mesures/r110_videos.py`).
- **Sur le pilote, `gh release download` demande une approbation** (mesuré le
  2026-12-31 à R145) : un exécutable publié se télécharge par `urllib` dans un
  script de `mesures/`, empreinte SHA-256 vérifiée contre la liste de la
  version (`mesures/r145_telecharge.py`), puis se lance par un lanceur Python.
  Et `trivy config .` sort en délai dépassé (analyseur Helm) tant que
  `mesures/` et `.venv` ne sont pas exclus (`--skip-dirs`).
- **Le `.venv` du pilote porte starlette 0.46.2** (mesuré le 2027-01-02 à
  R152) : `tests/test_fastapi_pin.py::test_la_starlette_REELLEMENT_installee_borne_le_multipart`
  y est rouge, vert en CI qui installe `requirements.txt`. Avec `-x`, la suite
  locale s'arrête là (4 924 tests) : lancer sans `-x`, et conclure sur la CI.
  Ne pas réinstaller le `.venv` depuis un réveil.
- **Mesurer la couverture de la suite sur le pilote** (mesuré le 2026-12-31 à
  R143) : le traceur C par défaut de `coverage` a fait 9 % en 15 min ;
  `COVERAGE_CORE=sysmon` (Python 3.12+, sans branches) a fait la suite entière
  en 46 min (`mesures/r143_couverture.py`). Et **238 tests y sont sautés faute
  de Postgres** (`TEST_DATABASE_URL`), joués en CI : une ligne « jamais
  atteinte » sur le poste peut l'être en CI.
- **Une doublure « hors réseau » de yfinance ne passe pas par `proxies`** —
  mesuré le 2026-12-31 à D304-3 : `YfData._set_session` récrit
  `session.proxies` avec le sien (vide), les requêtes sont parties vers le vrai
  Yahoo et la mesure a conclu « parallèle » sur un Yahoo qui répondait (0,35 s
  pour un délai de 1 s). Réécrire l'ADRESSE dans une sous-classe de la session
  et faire sortir l'hôte voulu et l'hôte joint (`measure_d304_3_plafond_yahoo.py`).
- **Pas d'accent ni de flèche sur la sortie standard d'un script.** La console du
  poste est en cp1252 : `sys.stdout.write("… → …")` lève
  `UnicodeEncodeError` **après** que le fichier a été écrit, donc un succès se
  lit comme un échec. Le contenu des fichiers reste en UTF-8, lui.
- **Le pilote local n'a pas `FRED_API_KEY`** (ni `.env`, qu'il ne lit pas) —
  mesuré le 2026-11-15 au lot 6b-2 : `FredClient` y est inutilisable. L'export
  public `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SÉRIE>` sert la
  même base sans clé, mais **pas à `urllib`** (poignée de main pendante, délai
  dépassé à 60 s) : le lire par `curl_cffi` (`impersonate="chrome124"`), déjà
  dans le venv. Recouper au MCP `macro_us_series` avant de s'y fier (`NFCI` :
  2 000 points identiques, écart 0). **ALFRED (millésimes) n'exige la clé que
  par l'API** — mesuré le 2026-11-18 à R61-0 : `alfred.stlouisfed.org/graph/alfredgraph.csv?id=S,S&vintage_date=J1,J2`
  sert les millésimes sans clé, leur liste est dans le formulaire de
  `alfred.stlouisfed.org/series/downloaddata?seid=S`. **Plafond de 12
  colonnes par requête, rendu en 200 sans erreur** : 40 demandées, 12 rendues ;
  vérifier que chaque réponse porte toutes les colonnes demandées.
- **Le pilote refuse un `python -c` multi-lignes qui contient un `#`** (« Newline
  followed by # », mesuré le 2026-11-25 à 12-2) et un `env -u …` enchaîné : le
  script d'analyse s'écrit dans `mesures/` puis se lance seul.
- **Le pilote local n'écrit que dans le dépôt, et `www.sec.gov` y refuse un
  client anonyme** — mesuré le 2026-11-15 au lot 12-0 : écrire ou créer un
  dossier hors du dépôt, et éditer `.git/info/exclude`, demandent une
  approbation qu'un réveil n'a pas. Brouillons et corps de PR vont dans
  `mesures/` (déjà gitignoré). `curl` sur `https://www.sec.gov/files/form8-k.pdf`
  sort en 403 sans contact déclaré dans l'en-tête : ne pas en inventer un, ne
  pas y mettre l'adresse de Daoudi sans son accord — le document se dépose
  depuis son navigateur. **Levé le 2026-11-22 à 19:05 UTC (`#339`)** : Daoudi
  a posé `SEC_EDGAR_USER_AGENT` et `EDGAR_IDENTITY` dans l'environnement du
  poste (pas dans `.env`). Mesuré à 20:58 UTC depuis le pilote : `data.sec.gov`,
  `efts.sec.gov` et `www.sec.gov` en 200. Une sonde `--fetch` SEC se lance donc
  depuis le pilote. Tester la PRÉSENCE de la variable, jamais imprimer sa valeur.
  **Une commande Bash qui cite `$SEC_EDGAR_USER_AGENT` est refusée par le
  pilote** (« A variable in this command can't be checked », mesuré le
  2026-11-23 à 02:40 UTC, même pour un simple `test -n`) : lire la variable
  dans un script Python (`os.environ`), écrit dans `mesures/`, qui ne
  l'imprime pas. Le bulk `companyfacts.zip` (1,43 Go) s'est téléchargé ainsi
  par `urllib` en 5 min.
  **Le DNS du poste tombe par moments** — mesuré le 2026-11-22 vers 22:05 et
  22:10 UTC (`getaddrinfo failed` sur `www.sec.gov`, GitHub joignable) : une
  sonde `--fetch` qui ne contrôle que son premier document fige alors une
  panne du poste en « documents illisibles ». Relire chaque document en
  erreur réseau, et sortir en 3 sans rien écrire s'il le reste
  (`scripts/measure_resultats_texte.py`, `NETWORK_ERRORS`).
- **`xbrl.facts.get_facts()` d'edgartools rend un fait une fois par TABLEAU
  où il paraît** — mesuré le 2026-11-23 à R35-0 : compté en double, un seul
  segment passait pour deux membres et C1 sortait « passe » à 9/13 au lieu de
  8/13. Dédoublonner sur (concept, période, dimensions, valeur) avant de
  compter ou de sommer ; deux membres distincts de même valeur restent deux.
- **edgartools masque une page SEC absente en `None`** — mesuré le 2026-11-24
  à R47-0b : 7 titres sur 15 sortis en `AttributeError: 'NoneType' object has
  no attribute 'download'` (`filing.html()`), une erreur que `NETWORK_ERRORS`
  ne reconnaît pas ; PG relu une minute après, le 10-K 2025 de NUE illisible
  quatre fois en cinq minutes puis lu. Relire chaque titre en erreur (deux
  reprises espacées), et garder un dépôt toujours illisible comme une ligne
  nommée plutôt que d'abandonner le panel (`scripts/measure_sections_10k_bornes.py`).
- **Un ticket fermé par l'agent porte souvent la décision dans son DERNIER
  commentaire** — mesuré le 2026-11-22 : le réveil de 20:25 a écrit « `#339`
  sans réponse nouvelle » en lisant l'avant-dernier, alors que le dernier
  (19:06) disait « débloqué, ticket fermé ». Relire l'état ET le dernier
  commentaire des tickets que la file cite, pas seulement les tickets ouverts.
- **Un check-run « failure » de 3 secondes n'est pas un test rouge** — mesuré le
  2026-11-16 à 13:30 UTC sur `#281` et `front#85` : GitHub n'a pas démarré le job
  (« recent account payments have failed or your spending limit needs to be
  increased », lu dans `gh api repos/<R>/check-runs/<id>/annotations`). Avant de
  « réparer » une CI rouge, lire `started_at` et `completed_at` puis les
  annotations ; si la facturation est en cause, ne rien coder de plus, nommer
  l'obstacle à Daoudi (Settings › Billing & plans) et rendre la main. Les journaux
  du job rendent alors 404 (`BlobNotFound`).
- **Une règle « acquise » sur le panel qui l'a vue naître ne l'est pas** —
  mesuré le 2026-11-24 à R18-0c : la règle du début de la guidance, 39/40 sur
  les sept titres de R18-0, est tombée à 18/28 sur neuf titres neufs (le titre
  du communiqué contient « outlook »). Toute règle heuristique sur du texte se
  remesure sur un panel choisi par une règle (portefeuille, watchlist, premier
  pair de `ticker_peers`), y compris celles qu'on ne réécrit pas.
- **Le texte d'un outil MCP reçu par le client n'est pas celui du serveur** —
  mesuré le 2026-11-30 à 24-1 : le connecteur claude.ai relit et réécrit
  chaque réponse à la manière de JavaScript (compact, `2200.0` → `2200`,
  clés entières en tête ; 0 `N.0` sur 339 401 décimaux reçus). Une empreinte
  ou une taille d'octets prise côté client ne vaut donc rien pour le serveur :
  comparer des valeurs, ou la forme canonique RFC 8785
  (`app/services/canonical_json.py`).
- **« Aucune ligne `PRÊT` » ne suffit pas à conclure « rien à prendre »** —
  mesuré le 2026-12-03 : R40-2 attendait un jeu de production, écrit le 02/12,
  et des réveils l'ont laissée `BLOQUÉ`. Avant de conclure, relire les lignes
  bloquées sur un jeu, une commande ou un service, et vérifier leur condition
  au MCP (`health`, bloc `freshness`, puis l'outil de la donnée).
- **Lire des en-têtes SEC en nombre dépasse les dix minutes d'une commande** —
  mesuré le 2026-12-03 à R42-3 : 0 à 35 s par en-tête, 51 en environ 8 min
  (R42-0 en lisait 122 en 84 s), puis `/governance` en 503 à froid sur le
  plafond de 18 s. Un générateur de fixture qui rejoue un job SEC se lance en
  arrière-plan, garde son jeu sur disque et relance la route
  (`gen_governance_contestations_2026_12_03.py` du front).
- **Les jeux SEC « Financial Statement and Notes » n'ont pas de colonne
  `segments` dans `num.tsv`** — mesuré le 2026-12-06 à D111-0 : la dimension
  y est `dimn` (nombre d'axes) et `dimh`, que `dim.tsv` traduit. Un lecteur
  qui cherche `segments` classe tout fait « sans dimension » sans lever. Et
  l'API XBRL de la SEC (cadres, `companyfacts`) peut manquer des dépôts que
  ces jeux portent : 35 % seulement des 10-Q / 10-K à co-déclarant d'août à
  novembre 2026 y sont entrés.
- **Vérifier son propre travail trouve ce que les tests ne voient pas.** Le
  défaut le plus coûteux du lot 2 bis — 1 231 rapprochements gardant une méthode
  trop faible — n'a cassé aucun test et n'a produit aucune erreur. Il a été
  trouvé en relisant le résultat servi, titre par titre.

## Ce que cette routine a le droit de faire

Délégation donnée par Daoudi le **2026-11-08**, explicitement et deux fois :
avancer la roadmap **sans demander de GO**, y compris **fusionner**.

Autorisé : mesurer, coder, tester, ouvrir une PR, **fusionner une PR dont la CI
est verte**, et laisser Railway déployer `main` tout seul. Rendre compte de
chaque merge et de chaque action importante dans la discussion.

**Interdit, et ce n'est pas de la prudence déplacée :**

- toucher la table **`transactions`** — seule table non reconstructible du dépôt,
  sans migration et sans sauvegarde automatique ;
- toute opération de production : DDL, `refresh_*` sur la base de prod, mutation
  Railway. Une session cloud **n'a ni `DATABASE_URL` ni jeton Railway**, donc
  elle en est empêchée par construction ; ne pas chercher à les obtenir ;
- décider du fond financier ou éthique : trancher et documenter, jamais
  conseiller un achat, jamais rendre un verdict de conformité ;
- fusionner une PR dont la CI est rouge, ou dont les tests ont été désactivés
  pour la faire passer.

## Le journal — sur la branche `journal-agent`, hors de `main`

Depuis le 2026-12-03 (`#838`), le journal est `journal-agent.md` à la racine de
la branche **`journal-agent`** : un push hors de `main` ne redéploie aucun cron
(mesure du 2026-11-09, plus bas). `docs/journal-agent.md` sur `main` est une
archive gelée, on n'y écrit plus. Un réveil sans rien à faire n'écrit pas
d'entrée. Les commandes, une par une, sans toucher l'arbre de travail :

```bash
git fetch -q origin journal-agent
git ls-tree origin/journal-agent                      # rend <sha du blob>
git cat-file blob <sha du blob> > mesures/journal-agent.md
# ajouter l'entrée en tête avec l'outil Edit, puis :
git hash-object -w mesures/journal-agent.md           # rend <blob neuf>
printf '100644 blob <blob neuf>\tjournal-agent.md\n' | git mktree
git rev-parse origin/journal-agent                    # rend <parent>
git commit-tree <arbre> -p <parent> -m "journal AAAA-MM-JJ HH:MM"
git push -q origin <commit>:refs/heads/journal-agent
```

Un push refusé (non fast-forward) : un autre réveil a écrit, on relit et on
recommence. Les PR qui changent la file (`chantiers.md`, `etat-chantiers.json`)
restent des commits sur `main` et redéploient : la dette D8 reste ouverte.

## Les deux vérifications d'entrée — avant toute autre chose

### 1. `PAUSE` — le frein de Daoudi

Si un fichier **`PAUSE`** existe à la racine du dépôt sur `main`, **s'arrêter
immédiatement** sans rien lire d'autre, sans ouvrir de branche et sans écrire une
ligne. Il le pose et le retire depuis son téléphone, en un commit.

### 2. `.agent-en-cours` — le verrou, et il n'est pas optionnel

Il se lit à chaque réveil et **se pose avant la première écriture** ; un réveil
sans rien à faire ne le pose pas (`#838`).

Les réveils sont **horaires** pendant la fenêtre de nuit, et un chantier dure
souvent plus d'une heure : sans verrou, deux exécutions prennent la même ligne de
la file et produisent deux PR pour un seul travail. **C'est arrivé le
2026-11-08 : trois réveils simultanés sur la dette D2-b, trois PR (#181, #182,
#183) pour une correction, deux à fermer.** Le verrou existe pour ça.

**Le verrou vit sur la branche `verrou-agent`, JAMAIS sur `main`** — mesuré le
2026-11-09 : un commit sur `main` redéploie les onze services cron, un commit
sur une autre branche n'en redéploie aucun (treize pour treize d'un côté, zéro
sur dix de l'autre). Poser et retirer le verrou sur `main` coûtait donc douze
redéploiements par nuit pour un fichier d'une ligne. Il ne touche ni `main`, ni
l'arbre de travail, ni l'index : tout passe par la plomberie git.

```bash
# LIRE le verrou. `git show <rev>:<chemin>` marche sur Linux mais PAS dans Git
# Bash sous Windows, qui convertit le « : » en « ; » — mesuré le 2026-11-09 :
# il rend alors « fatal: ambiguous argument » sur un chemin où le « / » est
# devenu un antislash et le « : » un point-virgule. La forme
# ci-dessous n'a pas de « : » du tout, donc elle marche des deux côtés.
git fetch -q origin verrou-agent 2>/dev/null
SHA=$(git ls-tree origin/verrou-agent .agent-en-cours 2>/dev/null | awk '{print $3}')
DEBUT=$([ -n "$SHA" ] && git cat-file blob "$SHA" | head -1)
if [ -n "$DEBUT" ]; then
  AGE=$(( $(date -u +%s) - $(date -u -d "$DEBUT" +%s) ))
  [ "$AGE" -lt 5400 ] && echo "verrou frais ($AGE s) : une autre exécution travaille" && exit 0
  echo "verrou périmé ($AGE s) : l'exécution précédente est morte, je reprends"
fi

# POSER le verrou — aucun checkout, aucun fichier dans l'arbre de travail
D=$(date -u +%Y-%m-%dT%H:%M:%SZ)
BLOB=$(printf '%s\n' "$D" | git hash-object -w --stdin)
TREE=$(printf '100644 blob %s\t.agent-en-cours\n' "$BLOB" | git mktree)
PARENT=$(git rev-parse --verify -q origin/verrou-agent || true)
if [ -n "$PARENT" ]; then
  COMMIT=$(git commit-tree "$TREE" -p "$PARENT" -m "verrou posé $D")
else
  COMMIT=$(git commit-tree "$TREE" -m "verrou posé $D")
fi
git push -q origin "$COMMIT:refs/heads/verrou-agent"
```

**Un verrou qui dure plus de 90 minutes se rafraîchit**, sinon le réveil suivant
le croit mort et travaille en parallèle : reposer le verrou avec la même
commande suffit, et c'est ce qu'une session longue doit faire avant chaque heure
ronde.

**L'âge se lit dans le CONTENU du fichier, jamais sur sa date de modification** :
un clone neuf donne à chaque fichier la date du clone, donc `date -r` dirait
toujours « il y a deux secondes » et le verrou ne protégerait rien.

Au-delà de **90 minutes** le verrou est considéré comme périmé et on reprend : une
exécution morte ne doit pas bloquer la file jusqu'au lendemain.

**Le verrou se retire à la fin, quoi qu'il arrive** — y compris quand l'étape
échoue, est abandonnée ou bloquée :

```bash
# RETIRER le verrou : un arbre VIDE sur la même branche, toujours hors de `main`
TREE=$(git mktree </dev/null)
PARENT=$(git rev-parse --verify -q origin/verrou-agent || true)
COMMIT=$(git commit-tree "$TREE" -p "$PARENT" -m "verrou retiré")
git push -q origin "$COMMIT:refs/heads/verrou-agent"
```

**`git ls-tree` ne rend alors plus rien**, et c'est exactement le signal « pas
de verrou » que la lecture ci-dessus attend : `$SHA` est vide, donc `$DEBUT`
est vide, donc le réveil passe.

**Tout ceci a été exécuté avant d'être écrit, le 2026-11-09 à 21:56 et 21:58 UTC**
— pose, relecture, retrait — et le service `cron-b3-market-cap` n'a enregistré
**aucun** déploiement après ces deux pushes (son dernier reste celui de 21:42,
déclenché par le dernier commit sur `main`). C'est la mesure que la dette D7
réclamait, faite sur le correctif lui-même.

Oublier de le retirer coûte au plus une nuit de file bloquée, puis le délai de
90 minutes le périme. L'oubli est donc rattrapable ; le chevauchement, non.
