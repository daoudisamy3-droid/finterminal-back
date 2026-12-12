# Positions vendeuses agrégées hors États-Unis — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures : `docs/phase0/parallele-positions-vendeuses-hors-us.md`
(Royaume-Uni, Allemagne) et `docs/phase0/parallele-positions-vendeuses-asie.md`
(Japon, Hong Kong, Danemark, Canada).

`GET /api/v1/short-positions/aggregated`, outil MCP `short_positions_intl`.

---

## 1. Ce que la famille sert, et la règle qui a dessiné son périmètre

Une **position nette vendeuse agrégée par émetteur, en pourcentage du capital**,
clé par **ISIN**, telle qu'une autorité nationale la publie. Deux registres :

| Registre | Autorité | Émetteurs | Seuil de l'agrégat | Horodatage |
| --- | --- | ---: | --- | --- |
| `uk` | Financial Conduct Authority | 429 | 0,20 % observé | **date seule** |
| `dk` | Finanstilsynet | 50 | **0,10 %** | **à la seconde** |

**Le périmètre n'est pas « l'Europe » ni « hors US » : c'est l'unité.** Cinq
registres ont été mesurés, trois sont délibérément dehors, et aucun ne l'est
pour une raison de difficulté technique :

- **Japon (JPX)** — nominatif, et son ratio est une **fraction** (`0,0174` pour
  1,74 %). Deux conventions d'unité dans une même liste fabriquent un facteur
  100 silencieux. Son fichier est en outre du BIFF `.xls`, qu'`openpyxl` ne lit
  pas : il demanderait `xlrd`, donc **une dépendance de plus, donc un arbitrage
  à rendre** — pas à glisser dans un lot qui parle d'autre chose.
- **Hong Kong (SFC)** — agrégé, mais exprimé en **actions et en dollars de Hong
  Kong**, sans aucun pourcentage. Le servir sous un champ `position_pct` serait
  faux ; le servir avec ce champ vide serait du bruit.
- **Allemagne (Bundesanzeiger)** — nominatif, et son export demande le cookie de
  session de la page publique. Fragile, et surtout : **une somme de positions
  nominatives n'est pas un agrégat** (cf. §3).

C'est la doctrine des vocabulaires du dépôt, appliquée telle quelle. Et la
frontière la plus importante n'est pas entre pays, elle est avec ce que le
dépôt sert **déjà** : **FINRA Reg SHO (`ticker_short_volume`, lot P7) est un
VOLUME échangé dans la séance, jamais une position ouverte.** Les deux se
ressemblent de loin, portent le même mot « short », et ne se comparent pas.
`not_a_volume` le dit dans chaque réponse.

## 2. « Courante » ne veut pas dire « du jour » — le piège principal

Le fichier britannique s'appelle « current » et ses lignes remontent au
**2021-04-26**. Une position reste courante tant qu'elle n'a pas changé.

**Mesuré le 2026-12-12 : 7 lignes sur 429 seulement portent la date la plus
récente du fichier.** Présenter ce registre comme « les positions du jour »
serait donc faux pour **98 %** de ses lignes.

Deux conséquences dans le payload, et elles sont la raison d'être du lot :

1. `position_date` est servie **sur chaque ligne**, jamais au niveau du fichier ;
2. le résumé de chaque registre porte `rows_at_latest_position_date`, le chiffre
   qui rend la lecture fausse impossible.

C'est la même famille de piège que le nom d'URL qui ment : au Royaume-Uni,
`short-positions-daily-update.xlsx` portait encore le 2026-12-12 un
`Last-Modified` du **11 juillet 2026**. Le nom promettait le quotidien, le
fichier avait cinq mois. **Ni le nom d'un fichier ni le mot « courant » ne sont
des affirmations de fraîcheur.**

## 3. Un agrégat n'est PAS une somme de positions nommées

Le seuil de publication **individuelle** est de 0,5 % ; celui de l'agrégat est
plus bas. Donc des positions invisibles une par une entrent dans le total.

- Royaume-Uni : **102 émetteurs sur 429** affichent un agrégat inférieur à
  0,5 %, c'est-à-dire composé uniquement de positions non publiables seules.
- Danemark, et c'est le cas qui tranche parce qu'il porte sur une **ligne
  réellement détenue** : **Novo Nordisk est agrégé à 0,40 %** alors que, dans
  les 9 328 lignes du registre nominatif danois, il n'apparaît que deux fois,
  toutes deux `Historisk`, toutes deux de février 2026. **Aucun détenteur ne
  porte aujourd'hui de position nommée sur Novo Nordisk, et pourtant l'agrégat
  n'est pas nul.**

Un terminal qui ne lirait que les registres **nominatifs** — la forme allemande,
la forme japonaise — conclurait que personne n'est vendeur de Novo Nordisk.
C'est pourquoi la famille sert l'**agrégé** et pas le nominatif, et pourquoi
`aggregate_is_not_a_sum` part dans chaque réponse.

## 4. Un ISIN absent n'est pas une position nulle

Chaque registre ne couvre que son marché : **Novo Nordisk est absent du registre
britannique, Rio Tinto du danois**, et AIXTRON des deux. Une absence de ligne
n'est donc pas une position de zéro — `null ≠ 0` appliqué à son cas le plus
discret. La route ne fabrique aucune ligne vide, et `registers[*].covers` dit ce
que chaque registre couvre.

## 5. Pourquoi pas sous `/ticker/{symbol}/…`

La clé des deux registres est l'**ISIN**, et le dépôt a déjà mesuré que son
univers **ne résout pas** un ISIN de façon fiable (`docs/phase0/isin-ticker.md`
§4 : RIO, ADR, n'y figure pas sous le sien ; AIXA.DE s'y partage entre Xetra et
Vienne). Servir cette famille sous un chemin ticker obligerait à deviner l'ISIN,
et **une position vendeuse attribuée au mauvais émetteur est exactement le genre
d'erreur qui ne se voit pas**. D'où un préfixe propre et un filtre `isin`
répétable.

C'est aussi la seule famille du dépôt dont l'absence de gate `_require_us_coverage`
est la raison d'être : elle ne couvre QUE des titres hors États-Unis.

## 6. Transport — à la demande, cache d'une heure, deux budgets propres

**Pas d'ingestion**, même arbitrage que le short interest FINRA : les deux
fichiers pèsent ensemble ~116 Ko, un appel chacun, et le registre danois est
révisé **plusieurs fois par jour** — une table ingérée se périmerait en silence
entre deux passages de cron.

**TTL d'une heure, calé sur la fréquence de CHANGEMENT et non de publication.**
Le registre danois a bougé quatre fois dans la journée du 2026-12-11 (09:16,
10:24, 12:48, 18:31). Un TTL quotidien servirait la position de la veille.

**Deux limiteurs, un par autorité** — `FCA_LIMITER` et `FINANSTILSYNET_LIMITER`,
jamais `SEC_LIMITER`, `FINRA_LIMITER` ni `CFTC_LIMITER`. Aucune des deux ne
publie de plafond : même prudence que `BUNDESBANK_LIMITER`, une sanction inconnue
se paie plus cher qu'un débit bridé.

**Un registre muet n'emporte pas l'autre** : il sort en `status: "unavailable"`
avec sa raison, et les lignes du vivant sont servies. Les deux muets → **200**
avec `source: "none"` et `unavailable_reason`, jamais 500.

## 7. Trois détails de format qui cassent un parseur naïf

- Le CSV britannique commence par un **BOM UTF-8** (`ef bb bf`). Décodé en
  `utf-8` simple, le premier en-tête porte un caractère invisible et la lecture
  par en-tête rend une liste vide — **sans erreur**.
- Ses dates sont **jour d'abord** (`26/11/2026`). Lues mois d'abord, une date sur
  deux reste plausible et fausse.
- Le tableau danois écrit ses nombres **à la virgule** (`9,73`) et ses dates en
  `JJ-MM-AAAA HH:MM:SS`.

Et une règle qui vaut au-delà : **les colonnes se trouvent par MOTS-CLÉS, jamais
par position.** Les deux autorités écrivent des en-têtes longs qu'elles
reformuleront un jour ; une lecture positionnelle survivrait au renommage et
servirait la mauvaise colonne en silence. Un test permute les colonnes exprès.

## 8. Ce que ça change pour le portefeuille

| Ligne | Place | Avant | Après |
| --- | --- | --- | --- |
| **RIO** | Londres | rien | **0,40 % au 03/12/2026** (FCA) |
| **NVO** | Copenhague | rien | **0,40 % au 11/12/2026 09:16:26** (Finanstilsynet) |
| AIXA.DE | Francfort | rien | rien — registre nominatif, hors périmètre (§1) |
| EOG, CRWD | États-Unis | FINRA, déjà servi | inchangé — **volume**, pas position |
| VOXR | Canada | rien | rien — registre CIRO en **403**, non contourné |

## 9. Deux URL devinées, deux 404 — et la leçon est la même qu'au Danemark

L'agrégat de la FCA vit sous **`/publication/documents/`** et non sous
`/publication/data/` ; les trois chemins danois devinés avaient déjà répondu 404
lors de la mesure. **Deviner une URL est l'ornière à éviter : on lit la page.**

Et le corollaire, payé trois fois : **une recherche web donne un pointeur,
jamais un fait.** La recherche annonçait le registre danois « mis à jour environ
une fois par mois » et citait Netcompany à 8,94 % ; la lecture du jour donne
quatre révisions dans la même journée et **9,73 %**.

## 10. Ce qui reste ouvert

- **Japon** — demande `xlrd` ; arbitrage de dépendance à rendre.
- **Hong Kong** — servirait des actions et des dollars, donc une **autre
  famille**, pas celle-ci.
- **Allemagne** — nominatif ; exigerait de servir le couple détenteur-émetteur,
  et donc un vocabulaire de plus.
- **Un panneau portefeuille** qui rapproche ces positions des lignes détenues :
  la route est prête, la jointure sur `transactions.isin` reste à écrire.
