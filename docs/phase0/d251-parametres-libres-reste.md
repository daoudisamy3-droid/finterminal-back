# D251 (reste) — cinq paramètres libres, et ce qu'ils écrivent dans Redis

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

## Ce qui reste de D251

L'audit sécurité du 2026-12-19 (claude-security, commit `70fc5bd`) a relevé
dix constats sous cette dette. Cinq sont livrés (F15, F21, F29, F46, F57).
**Il en reste cinq, et ils ne disent PAS la même chose** — les confondre serait
appliquer le même correctif à quatre problèmes différents :

| constat | ce que l'audit affirme | la famille du défaut |
|---|---|---|
| **F38** | `limit` libre sur `/macro/eu/series` | **cardinalité** du cache |
| **F45** | dates libres sur les séries FRED | **cardinalité** du cache |
| **F59** | `none` écrit dans la recherche de dépôts empoisonne la clé 24 h | **collision** de clé |
| **F66** | companyfacts brut caché 7 jours, ~12 Go sur l'univers | **volume** d'une entrée |
| **F67** | relevé Yahoo vide gardé 7 jours comme « pas de comptes » | **durée** d'une entrée fausse |

Cardinalité, collision, volume, durée : quatre défauts du même objet, et un
correctif qui en viserait un seul laisserait les trois autres.

## Les critères, décidés AVANT la première lecture

### C1 — la collision (F59) : EXISTE-T-ELLE ?

L'affirmation est vérifiable sans réseau. **Critère : trouver au moins un
couple de requêtes, toutes deux légales par la route servie, dont
l'identifiant de cache est octet pour octet identique.** Si aucun couple
n'existe, F59 est RÉFUTÉ et le lot le dira.

Le soupçon porte sur deux mécanismes qui se composent : une interpolation
`f"{valeur}"` rend `None` quand la valeur est absente, et `Cache.build_key`
**met les parts en majuscules**. Un appelant qui cherche le mot `none` et un
appelant qui ne cherche rien tomberaient alors sur la même entrée.

### C2 — la durée d'un vide (F67) : COMBIEN DE TEMPS ?

**Critère : mesurer le TTL réellement appliqué à un relevé vide.** Sous une
heure, F67 est réfuté ; à 24 heures ou plus, il tient.

Et une question que l'audit ne pose pas, à mesurer aussi : **un relevé vide et
un relevé ILLISIBLE produisent-ils le même payload ?** S'ils se confondent,
une panne passagère de la source se cache sous la même entrée qu'une absence
réelle de comptes, et pour la même durée.

### C3 — le volume contre l'économie (F66) : QUE PAIE-T-ON ?

Retirer le cache du brut n'est pas gratuit : trois payloads parsés le lisent
(`fundamentals_long`, `quarters_10q`, la résolution de CIK), chacun sous son
propre cache au MÊME TTL de sept jours. Son unique bénéfice est donc le cas
« un deuxième payload parsé devient froid dans la semaine » : **une lecture SEC
économisée par symbole, contre le brut gardé une semaine.**

**Critère, décidé d'avance et dans les deux sens :**

- si le brut pèse **moins de trois fois** la somme des parsés, le cache se
  garde — l'économie d'appel vaut sa place ;
- s'il pèse **plus de dix fois**, il saute ;
- entre les deux, on garde et on le dit.

Mesuré sur un panel de huit émetteurs, par le chemin du dépôt
(`EDGARService`, `SEC_LIMITER`), **un seul processus**.

### C4 — la cardinalité (F38, F45) : COMBIEN D'ENTRÉES ?

**Critère : compter les identifiants de cache DISTINCTS qu'un appelant peut
produire sur UNE seule série, en ne faisant varier que les paramètres que la
route accepte.** Au-delà de mille, l'écriture doit être bornée ; en deçà, le
constat est réfuté.

Le compte se fait sur les bornes réelles des routes, pas sur une hypothèse :
les énumérations sont fermées, mais les dates et `limit` ne le sont pas.

## La contrainte qui ne se négocie pas

**Un correctif de cache ne doit JAMAIS changer ce qui est SERVI.** Refuser
d'écrire une entrée est permis ; refuser de répondre ne l'est pas. Un plafond
de taille qui renverrait une erreur, ou une normalisation qui changerait les
bornes demandées, transformerait un défaut de mémoire en défaut de donnée.

Corollaire : tout correctif qui change la forme d'un payload caché bumpe sa
version de clé, et la liste des bumps est au procès-verbal.

## Ce que la mesure a trouvé — les quatre critères TIENNENT

### C1 — la collision (F59) : ELLE EXISTAIT

Trois couples de requêtes, toutes légales par la route servie :

| A | B | même clé ? |
|---|---|---|
| aucune phrase, aucune forme | l'appelant cherche le mot `none` | **OUI** |
| phrase `buyback`, forme absente | phrase `buyback`, forme `None` | **OUI** |
| deux CIK fusionnés, pas de phrase | des deux-points écrits dans la phrase | non |

`edgar:FILINGS_SEARCH_BOUNDED:AAPL:NONE:NONE:NONE:NONE:0:0000320193:V1` — la
même chaîne, pour deux questions différentes. **Chercher le mot « none » dans
les dépôts d'Apple servait, et empoisonnait pour vingt-quatre heures, l'entrée
de la recherche SANS phrase.**

Deux mécanismes se composaient : une f-string rend `None` quand la valeur est
absente, et `Cache.build_key` **met les parts en MAJUSCULES**. `None` et
`"none"` deviennent la même chose.

**Et le troisième couple est le plus instructif, parce qu'il ne collisionne
PAS.** Écrire `8-K:None:None:0:1` dans la phrase décale le NOMBRE de champs, et
deux identifiants de longueurs différentes ne se confondent pas. **La faille
n'était donc pas une injection de séparateur** — c'était la confusion entre
l'absence et le mot qui la nomme. Un correctif qui aurait échappé le `:` aurait
fermé un trou inexistant en laissant ouvert celui qui existait.

`json.dumps` tranche les deux d'un coup : un champ absent sérialise en `null`
sans guillemets, la chaîne `"none"` AVEC, et les guillemets survivent au passage
en majuscules. La longueur du tableau est portée par sa propre syntaxe.

### C2 — la durée d'un vide (F67) : SEPT JOURS, et c'est pire que l'énoncé

`CACHE_TTL["fundamentals"] = 604 800 s`. Et la question que l'audit ne posait
pas a rendu le vrai défaut :

| cas | ce que `_df_to_dict` rend |
|---|---|
| relevé **vide** | `{}` |
| relevé **illisible** (exception de parse) | `{}` |
| relevé **absent** | `{}` |

**Les trois sont indiscernables.** L'audit parlait d'un relevé vide ; la mesure
a trouvé qu'une **coupure passagère de la source** devient « cet émetteur ne
publie pas de comptes » **pour une semaine**, sur l'écran des fondamentaux.

`input_unavailable` (600 s) existait déjà et porte exactement ce sens : l'entrée
n'est pas une mesure, c'est une entrée manquante. Rapport de **1 008 fois** entre
les deux TTL.

**Ce que le correctif ne fait PAS** : il ne distingue toujours pas le vide de
l'illisible. Les séparer demanderait de faire remonter une sentinelle à travers
`_get_or_fetch`, donc de changer ce qui est SERVI — et le protocole l'interdit.
Le TTL court referme le dommage des deux cas à la fois.

### C3 — le volume contre l'économie (F66) : x28, donc le cache SAUTE

Panel de huit émetteurs, lu par le chemin du dépôt, un seul processus :

| émetteur | brut | annuel | trimestres | rapport |
|---|---:|---:|---:|---:|
| JPM | **8,71 Mio** | 70,6 Kio | 81,7 Kio | **x58,6** |
| KO | 5,50 Mio | 99,4 Kio | 88,8 Kio | x29,9 |
| MSFT | 5,22 Mio | 104,7 Kio | 113,9 Kio | x24,4 |
| NVDA | 4,38 Mio | 98,4 Kio | 101,3 Kio | x22,5 |
| AAPL | 4,08 Mio | 106,7 Kio | 103,6 Kio | x19,8 |
| PLD | 3,77 Mio | 59,5 Kio | 77,6 Kio | x28,1 |
| EOG | 3,76 Mio | 84,2 Kio | 97,4 Kio | x21,2 |
| XOM | 0,12 Mio | 4,8 Kio | 4,4 Kio | x13,7 |

**Rapport moyen x28,0, médiane x24,4.** Le critère disait « au-delà de dix, il
saute » : il saute. Extrapolé, chauffer les **7 007 émetteurs du bulk mettrait
30,4 Gio** dans Redis.

*(XOM à 0,12 Mio n'est pas une anomalie : `CLAUDE.md` documente que le ticker
pointe sur une holding neuve de 28 dépôts. La mesure le recoupe.)*

**Et le prix du retrait est chiffré, pas supposé.** Séquence froide complète sur
EOG — `fundamentals_long` puis `quarters_10q` :

| | appels réseau | entrées | Redis |
|---|---:|---:|---:|
| avec le cache du brut | 2 | 4 | **4,16 Mio** |
| sans | **3** | 3 | **0,40 Mio** |

**+1 appel SEC par symbole et par semaine, contre 90,4 % de Redis en moins.** Sur
un budget de six requêtes par seconde, l'arbitrage n'est pas serré.

**Le premier chiffrage disait « +0 appel », et il était faux.** Il comptait les
invocations de `_get`, dont l'une était un **hit de cache**. *C'est le client
httpx qu'il faut instrumenter pour compter du réseau*, jamais la fonction qui le
précède — un compteur posé une couche trop haut mesure les intentions.

### C4 — la cardinalité (F38, F45) : 2,5 × 10^14 pour UNE série

Les énumérations sont fermées (9 unités, 16 fréquences, 3 agrégations). Les
dates et `limit` ne le sont pas :

| borne | compte |
|---|---:|
| jours admissibles sur DGS10 (depuis 1962-01-02) | 23 734 |
| couples (début, fin) légaux | **281 663 245** |
| valeurs de `limit` légales | 100 000 |
| **identifiants distincts, UNE série** | **2,5 × 10^14** |
| séries au registre | 78 |

Une observation FRED pèse **101 octets** sérialisés : 120 points font 12 Kio,
100 000 en font **9,63 Mio**. Le critère de mille est franchi de 2,5 × 10^11 fois.

Le plafond d'écriture est à **1 Mio**, et le chiffre se justifie : le plafond MCP
est de 200 Ko, donc **rien de ce qu'un agent peut recevoir n'est refusé au
cache** ; le tableau de bord écrit 12 Kio, soit 85 fois moins ; et 1 Mio couvre
~10 400 observations, quarante ans de série quotidienne.

**CE QUE LE PLAFOND NE FAIT PAS, et c'est écrit dans le code** : il borne le
VOLUME d'une entrée, pas leur NOMBRE. La cardinalité reste infinie par
construction et ne se borne que par la politique d'éviction de Redis. Un
correctif qui laisserait croire la cardinalité fermée serait pire que pas de
correctif — on cesserait de chercher. **Inscrit comme dette neuve** (D287).

## La décision

| constat | correctif | version bumpée |
|---|---|---|
| F59 | identifiant de cache encodé en JSON, les DEUX familles de recherche | `v1 → v2` |
| F66 | `skip_cache=True` sur les deux portes du companyfacts brut | — |
| F67 | `ttl_key_of` sur les TROIS relevés : 600 s quand il n'y a pas de comptes | — |
| F38, F45 | `payload_exceeds` appelé par les deux clients à paramètres libres | — |

Et une contrainte tenue partout : **un correctif de cache refuse d'écrire,
jamais de répondre.** Les trois tailles testées sur FRED (120, 8 000, 30 000
observations) servent toutes leur réponse ; seule la troisième n'entre pas en
cache.

## Deux faux pas, tous deux instructifs

**1. Le plafond a d'abord été écrit en PARAMÈTRE de `Cache.set`, et il a cassé
54 tests d'un coup.** Chaque doublure de cache des tests réimplémente `set` avec
sa propre signature, et aucune ne connaissait le mot-clé. Un paramètre ajouté à
une méthode que des dizaines de doublures redéfinissent est un changement de
contrat pour toutes. Refait en **fonction pure appelée avant `set`**, qui ne
demande rien à personne. *Avant d'élargir la signature d'une méthode doublée
partout, compter les doublures.*

**2. Un `NameError` s'est déguisé en panne de fournisseur.** La constante du
plafond n'avait pas été importée — `app/services/fred.py` emploie un import
parenthésé, et un `str.replace` sur le préfixe `from app.config import CACHE_TTL`
**n'a rien matché et n'a rien dit**. Le `except Exception` de
`get_series_observations` a avalé le `NameError` et la route a servi
`source: "none"` : **une erreur de code indiscernable d'une coupure FRED**.
Inscrit comme dette neuve (D288). Et la leçon d'outillage : `str.replace`
silencieux sur zéro occurrence est le piège que l'assertion de compte existe
pour attraper — elle était écrite pour les autres remplacements de ce lot, pas
pour celui-là.

## Défis — douze, et le huitième est tombé à ZÉRO

| défi | tests qui tombent |
|---|---:|
| 1. la clé de recherche revient à la f-string ambiguë | 2 |
| 2. seule la recherche bornée est corrigée | 1 |
| 3. la version de clé ne bouge pas | 1 |
| 4. le companyfacts brut retourne en cache (par symbole) | 1 |
| 5. le brut par CIK retourne en cache | 1 |
| 6. le relevé Yahoo vide reprend ses sept jours | 1 |
| 7. le TTL court n'est posé que sur un relevé sur trois | 1 |
| **8. le plafond d'écriture disparaît chez FRED** | **0 → 3** |
| 9. le plafond passe à cent mégaoctets | 3 |
| 10. le plafond devient général, dans `Cache.set` | 1 |
| 11. le commentaire tait ce que le plafond ne fait pas | 1 |
| 12. la docstring du brut ne dit plus son prix | 1 |

**Retirer purement et simplement le plafond de FRED ne cassait rien**, parce que
les tests interrogeaient `payload_exceeds` et la constante — **jamais les deux
clients qui doivent les appeler**. C'est la même leçon qu'en D283, rencontrée
une seconde fois en deux lots : *un test de fonction pure ne prouve pas son
câblage.* Fermé en exerçant `FredClient._get` sur trois tailles avec un cache
espion, et en vérifiant que les deux clients IMPORTENT la constante au lieu de
la redéfinir.

## Vérifications

| contrôle | résultat |
|---|---|
| `tests/test_d251_parametres_libres_reste.py` | **29 passés** |
| douze défis, après révision | 2,1,1,1,1,1,1,**3**,3,1,1,1 — **tous tombent** |
| périmètre edgar / yfinance / FRED / BCE / macro / cache / MCP | **1 457 passés, 11 ignorés, 0 échec** |
| appels SEC de la mesure | **8 (panel) + 5 (coût)**, un seul processus |
| fins de ligne | tous les fichiers touchés **0 LF nu** |

## Ce qui reste ouvert

- **D287** — la cardinalité de cache n'est bornée que par Redis. Politique
  d'éviction à régler sur Railway : **attend un go**.
- **D288** — un `NameError` dans `FredClient` sort en `source: "none"`. Le
  `except Exception` des clients macro ne distingue pas une panne de
  fournisseur d'une erreur de code.
- **F36** (D252) — toujours aucun limiteur Yahoo, et c'est structurel :
  `yfinance` émet ses propres requêtes par `curl_cffi`.
