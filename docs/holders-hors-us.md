# `/holders` sert l'étranger — lot 7b

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Mesures : `docs/phase0/inities-hors-us.md` §5 et sa trace
`docs/phase0/inities-hors-us-mesure.md`, rejouables par
`python -m scripts.measure_inities_hors_us`.

## Ce qui change

`GET /api/v1/ticker/{symbol}/holders` répondait **404 `out_of_coverage`** sur
tout symbole hors US. Il répond désormais **200**, et son payload nomme ce que
la breadth 13F ne peut pas dire :

| | hors US | US sans ligne 13F | US avec ligne |
|---|---|---|---|
| `source` | `yfinance` | `yfinance` | `sec_bulk` |
| `data.breadth_unavailable_reason` | **`out_of_us_coverage`** | **`no_breadth_row`** | `null` |
| `signal.verdict` | `null` | `null` | `BREADTH_*` |
| `top_holders`, `top_mutual_funds`, `institutional_ownership_pct` | **servis** | servis | servis |

## Pourquoi la grille tombe, et pourquoi ce n'est pas un assouplissement

**Les trois jambes de cet endpoint étaient déjà yfinance.** Le code appelait
`get_institutional_holders`, `get_mutualfund_holders` et
`info["heldPercentInstitutions"]` — aucune ne touche la SEC. Seule la breadth
(nombre d'institutions détentrices) vient des jeux 13F. La grille fermait donc
trois jambes servables pour protéger une quatrième qui, elle, n'existe pas hors
US.

Et « servables » est une mesure, pas une impression. Mesuré le **2026-11-09**
sur 31 cotations locales hors US, 5 ADR et 7 témoins US :

- `institutional_holders` : **27/30**, âge médian **40 jours** ;
- `mutualfund_holders` : **27/30**, âge médian **40 jours** ;
- `major_holders` (d'où vient le pourcentage institutionnel) : **30/30** ;
- `heldPercentInstitutions` relu directement : **7/7** des titres sondés, dont
  `AIXA.DE` 62,7 %, `RIO.L` 48,9 %, `7203.T` 26,3 %.

C'est **exactement** le précédent de `/fundamentals/long` et `/quality`, sortis
de la même grille le 2026-10-25 : *« Hériter d'une gate n'est plus un raccourci
valable : la fermeture se justifie par la donnée, pas par la provenance du
payload. »* Troisième fois que `US_ONLY_TOOLS` maigrit, et chaque fois sur une
mesure.

## L'absence est NOMMÉE, et c'est la moitié de la décision

Sans `breadth_unavailable_reason`, un titre étranger ressemblerait **trait pour
trait** à un titre US dont le trimestre n'est pas ingéré : même `source`
(`yfinance`), même `verdict` (`null`), mêmes `sources` par champ à `null`. Deux
états qui ne se réparent pas de la même façon :

- **`out_of_us_coverage`** est **définitif**. Un 13F est déposé *par* un gérant
  américain et liste *ses* positions ; un émetteur étranger n'y est jamais
  compté. Aucun `refresh_13f` n'y changera quoi que ce soit.
- **`no_breadth_row`** se répare : `python -m scripts.refresh_13f`.

Même doctrine que `stale` contre `abandoned_slices` sur `universe`, et que
`degraded_reason` sur `/ownership-filings` : on ne fait pas porter deux faits
par un seul `null`.

La raison est décidée dans **`build_payload`**, la fonction pure, et non dans la
route : la forme du payload et la raison de ses trous se décident au même
endroit, et deux tests l'épinglent sans HTTP. La couverture est lue par
`app.routing.is_us_ticker` — la **même** regex que la grille des endpoints
EDGAR, jamais une seconde définition de « ticker US ».

## Le prix, nommé

- **`_CACHE_KEY_VERSION` passe `v3` → `v4`.** La forme change, donc la clé
  change : sans ce bump, tout ticker déjà chaud aurait servi l'ancienne forme
  pendant les 7 jours du TTL `holders` — le cas exact de la PR #18.
- **Un rechargement unique par symbole**, assumé, 7 jours de TTL.
- **Aucun outil MCP ajouté** : `ticker_holders` existait déjà, sa description
  change et sort de `US_ONLY_TOOLS` (13 → 12 outils fermés).
- **La couverture hors US n'est pas la couverture US** : 27 sur 30, et les 3
  absences rendent un cadre **vide**, jamais des zéros. `VOXR.DE` lève sur les
  six attributs de la sonde — une levée n'est pas une absence, et ce titre du
  portefeuille réel ne sera pas servi par cette jambe.

## Ce que ce lot ne fait PAS

- **`/insiders` reste fermé hors US, et sur une mesure.** Le cadre d'initiés de
  Yahoo ne répond que **12 fois sur 30** hors US, et le verdict de flux de cet
  endpoint est bâti sur les codes P/S du Form 4, qui n'existent pas hors US. Y
  brancher une source couverte à 40 % fabriquerait un `ACCUMULATION` sur du
  vide. Les deux cadres `partiel` (`insider_roster_holders`,
  `insider_transactions`) restent une étape à part, avec leur couverture à
  servir dans le payload.
- **`insider_purchases` n'est servi nulle part, et ne doit pas l'être hors
  US** : 0 cadre non nul sur 30 cotations locales **et 0 sur 5 ADR**, contre
  7/7 aux US. Yahoo y rend « Purchases 0, Net 0 » là où il n'a aucune source :
  un zéro qui est une absence.
- **Aucune source réglementaire** (MAR art. 19 : BaFin, AMF BDIF, FCA NSM) :
  arbitrage de périmètre, un parseur par régulateur, à poser par ticket si la
  couverture mesurée ne suffit pas à l'usage.
- **Aucun verdict de breadth fabriqué hors US.** `signal.verdict` reste `null`,
  et sa source est `yfinance` — jamais `sec_bulk`, qui n'a rien fourni.
