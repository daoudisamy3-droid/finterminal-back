# Rapports annuels européens (ESEF) — servir ce qui existe, nommer ce qui manque

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Mesures : `docs/phase0/r91-esef-filings.md` (R91) et
> `docs/phase0/filings-xbrl.md` (R80, Phase 0 de la source).

Trois routes, trois outils MCP, aucune clé, aucun changement de schéma.

| route | clé | sert |
|---|---|---|
| `GET /api/v1/markets/esef-filings/{lei}` | LEI | les dépôts d'un émetteur |
| `GET /api/v1/ticker/{symbol}/esef-filings` | ticker | les mêmes, par `ticker → ISIN → LEI` |
| `GET /api/v1/markets/esef-coverage` | — | la couverture pays, mesurée et datée |

## La décision de fond : une liste vide ne veut rien dire toute seule

`filings.xbrl.org` **déclare lui-même ne pas être complet** :

> « Although we aim to include as many filings as possible, the repository is
> not complete. These countries include: Germany Ireland »

Tout le reste en découle. Un émetteur absent de l'index l'est pour **quatre
raisons différentes**, et aucune ne se devine :

| `issuer_coverage.state` | sens |
|---|---|
| `indexed` | des dépôts existent |
| `country_not_collected` | **propriété du dépôt, pas de l'émetteur** (DE, IE) |
| `country_coverage_stopped` | le pays l'était et ne l'est plus (7 pays) |
| `country_coverage_collapsing` | encore collecté, sous le dixième de son pic (LU, UA) |
| `issuer_not_indexed` | **le seul cas où « on ne sait pas » est la bonne réponse** |

`window.empty_means_unknown` et `issuer_coverage.means_no_filing_published` sont
dans le payload pour que l'appelant ne puisse pas conclure à tort.

**Le quatrième état a été NOMMÉ plutôt que rangé dans le plus proche.** Le
protocole en prévoyait trois et exigeait cela si une quatrième situation
apparaissait. L'Ukraine passe de 2 624 dépôts à 5 : la déclarer arrêtée serait
faux, elle dépose encore ; la ranger avec le Royaume-Uni (548) le serait tout
autant.

## La dernière année n'est JAMAIS jugée

Le délai médian entre la clôture d'exercice et l'indexation va de **119 à
137 jours**. Donc 2026 est à zéro ou presque **pour tous les pays** — le
Royaume-Uni y compte 167 dépôts contre 548 en 2025. Lire ce zéro comme un arrêt
aurait classé **vingt-huit pays sur vingt-huit** comme arrêtés. Le payload porte
`last_year_not_judged_reason: "within_median_indexing_delay"` et le délai mesuré.

## Le document est LIÉ, jamais servi ; aucun montant n'est servi

Le xBRL-JSON de RIO 2025 pèse **5,4 Mo**. Chaque ligne porte son lien et
`document_served: false`. Un extrait d'un document de 5,4 Mo ressemble trait pour
trait à un document complet — même règle que le plafond MCP, qui refuse au lieu
de tronquer. Et R80 a mesuré la **présence** des concepts XBRL, jamais leur
exactitude : servir un chiffre d'affaires depuis cette source serait une
conclusion posée avant la mesure.

## La juridiction vient de GLEIF, jamais du préfixe de l'ISIN

Mesuré sur notre propre ligne : **Rio Tinto plc dépose en `GB` et porte l'ISIN
`US7672041008`** (un ADR). Déduire le pays du préfixe l'aurait classée
américaine, donc « pays absent de l'index », donc **un trou inventé là où il y a
cinq dépôts**.

## Trois sauts, et chacun rend sa propre raison

`ticker → ISIN` (notre `universe`) `→ LEI` (GLEIF) `→ dépôts`. Le bloc
`resolution` nomme l'étage où la chaîne s'est rompue : « rien trouvé » ne veut
pas dire la même chose selon qu'on n'a pas l'ISIN, pas le LEI, ou pas le dépôt.
La colonne `isin` couvre **74,54 %** des lignes ; un ISIN qui désigne
**plusieurs** fiches LEI ne rend **aucun** LEI — servir le premier venu donnerait
les dépôts d'une entité pour une autre, et le payload serait bien formé.

## La clé du LEI est vérifiée, pas sa forme

`XXXXXXXXXXXXXXXXXXXX` fait vingt caractères alphanumériques et passait la garde
de forme. `is_valid_lei` contrôle la clé **mod-97 d'ISO 17442**, exactement comme
`app/utils/isin.py` contrôle Luhn : deux chiffres intervertis passent toutes les
gardes de forme et n'échouent que là.

## Deux fournisseurs, deux limiteurs, un en-tête générique

`ESEF_LIMITER` et `GLEIF_LIMITER`, jamais celui de la SEC, de FINRA, de la CFTC,
de la Bundesbank ni de Dartmouth. **Aucun des deux fournisseurs ne chiffre de
plafond** — la page « about » se réserve seulement d'en poser — d'où 1 req/s et
rafale 2.

**R80 relevait que le site demande un contact aux usagers réguliers et laissait
la décision ouverte : elle est tranchée ici.** Un nom de client générique, et
rien de personnel — un contact n'est pas exigé pour lire, et une adresse ne
s'écrit pas dans une requête sortante. Un test interdit `@` dans le module.

## La source a cessé de répondre pendant le lot

Après sept lectures espacées de 2 s, `filings.xbrl.org` n'achevait plus la
poignée de main TLS. **Rien n'a été contourné, et rien n'a été réessayé.** Ce que
l'incident a montré vaut mieux qu'une mesure de plus : la route a rendu **200**
avec `source: "none"` et sa raison nommée, et **aucun test du lot ne touche le
réseau** — décision prise avant de savoir, payée le jour même.

## Ce que ce lot ne dit pas

- La part réellement couverte des sociétés cotées d'un pays : les effectifs sont
  des comptes, pas des taux, aucun dénominateur n'est lu.
- L'exactitude des montants : aucun recoupement, donc aucun montant servi.
- La couverture de la colonne `isin` sur **nos** lignes : les 74,54 % sont la
  mesure du lot de novembre sur l'univers entier, non rejouée ici.
