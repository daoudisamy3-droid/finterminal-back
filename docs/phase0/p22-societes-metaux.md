# R172 (P22-19) — les sociétés par métal : quelle classification publiée les range

Rejouable, sans réseau : `python -m scripts.measure_p22_societes_metaux` (puis
`--freeze` → `docs/phase0/p22-societes-metaux.json`) ; `--fetch` relit les sources
depuis le pilote. Critères C1 à C7 dans le docstring, **poussés avant toute lecture**
(commit `0a83f892` de la branche). Gels :

| gel | contenu | origine |
|---|---|---|
| `p22-societes-metaux-mcp.json` | le panel, les effectifs de l'industrie, la réponse segments | MCP FinTerminal, 2027-01-02 vers 18:15 UTC |
| `p22-societes-metaux-segments.json` | membres des axes segment et produit du dernier rapport annuel des dix titres | SEC EDGAR, code du job `revenue_segments` (`sec_read` + `assemble`), 2027-01-02 |
| `p22-societes-metaux-wikidata.json` | P452 (« industry ») des éléments dont le CIK (P5531) est celui du titre, et la phrase de licence | `query.wikidata.org`, 2027-01-02 |
| `p22-societes-metaux-usgs.json` | texte des sept chapitres (les huit métaux, platine et palladium ensemble) | « Mineral Commodity Summaries 2026 », `pubs.usgs.gov/periodicals/mcs2026/mcs2026.pdf`, SHA-256 `595e6e66…c0d391` |

Les huit métaux : cuivre, aluminium, zinc, minerai de fer, nickel, lithium, platine,
palladium (le reste du lot `entreprises_metaux` de R158).

## Le panel (C2)

Les dix premières capitalisations de `screener(industry="Mining & Metals",
country="all", mic="all")` : **SCCO, NEM, FCX, NUE, STLD, ATI, RGLD, RS, CRS, CDE**.
Tous américains : le tri suit la capitalisation calculée, et aucun déposant étranger
(BHP, Rio Tinto, Vale) n'arrive en tête. Cinq des dix ne sont pas des mineurs (aciéristes
et alliages : NUE, STLD, ATI, CRS ; distributeur : RS), un est une société de redevances
(RGLD) : c'est ce que « Mining & Metals » de FinanceDatabase range ensemble.

## Ce que la mesure a tranché

| source | accès et licence (C1) | rangées sur 10 (C3) | verdict |
|---|---|---:|---|
| segments déclarés au rapport annuel (SEC) | dépôts publics, déclarés par la société | **5** | **utilisable**, pour trois métaux seulement |
| Wikidata, P452 | sans clé ; « All data in Wikidata has a CC0 license. » | 0 | écartée |
| USGS, Mineral Commodity Summaries | sans clé ; « Although this report is in the public domain… » | 0 | écartée |

**1. Les segments déclarés rangent, mais trois métaux sur huit.** Ce que les sociétés
écrivent elles-mêmes comme segment ou produit :

| métal | sociétés | libellé déclaré |
|---|---|---|
| cuivre | SCCO, NEM, RGLD, FCX | « Copper » ; FCX : « Atlantic Copper Smelting & Refining » |
| zinc | SCCO, NEM | « Zinc » |
| aluminium | STLD | « Aluminum Operations » |
| minerai de fer, nickel, lithium, platine, palladium | **aucune** | — |

À lire avec leurs limites, que la règle C3 ne trie pas :
- **FCX est rangé par le nom d'une filiale** (sa fonderie espagnole) : ses segments sont
  des mines (Morenci, Cerro Verde…), aucun axe produit « Copper » n'est déclaré ;
- **NEM** déclare cuivre et zinc comme **sous-produits** d'un producteur d'or ;
- **RGLD** déclare des **redevances** sur le cuivre, pas une production ;
- aucun « métal principal » : la règle liste tous les métaux nommés (ni somme ni part).

**2. La source n'atteint que 1,8 % de l'industrie.** Sur 8 451 lignes « Mining & Metals »
du screener (monde), **171** portent un ratio, dont 15 à São Paulo (CVM) : **156 déposants
SEC** avec un ratio. Les déposants étrangers en 20-F ou 40-F (BHP, Rio Tinto, Vale) lisent
aussi leurs segments, mais le screener ne les compte pas dans ces 156 : le chiffre est un
plancher, à recompter en R173. Les milliers d'autres lignes (Canada, Australie, Chine…)
n'ont aucun dépôt SEC. Et l'outil
servi `ticker_revenue_segments` ne lit aujourd'hui que la liste suivie et le portefeuille :
pour SCCO il rend `not_in_dataset`. La mesure a donc rejoué le code du job, sans écrire
en base — écart aux critères, qui citaient l'outil : la lecture et le classement des axes
(`AXIS_CLASS`) sont ceux du job, inchangés.

**3. Wikidata apparie bien, mais ne nomme pas le métal.** 8 des 10 CIK ont un élément
(SCCO et RS n'en ont pas), 7 portent P452 : « mining », « metal », « iron and steel
industry ». Aucun ne dit « copper mining » ni un autre des huit métaux.

**4. L'USGS compte les sociétés sans les nommer.** Les sept chapitres disent « three
companies operated six primary aluminum smelters », « One company in Montana mined and
processed PGMs », « five companies » pour le zinc, et pour le lithium « Domestic
production data were withheld to avoid disclosing company proprietary data ». Aucun des
dix noms n'y figure (recherche en mot entier : au premier passage, « ati » trouvé dans
« estimated » rangeait ATI sous les huit métaux, corrigé et épinglé par un test).

**5. Non lue : l'affectation GICS par société.** Les définitions des sous-industries
(cuivre, aluminium, acier avec minerai de fer, métaux précieux) sont figées par R158 ; la
liste des sociétés rangées dans chacune est vendue par MSCI et S&P, aucune copie gratuite
n'a été lue ici.

## Ce que ça ne fait pas

- Rien dans `app/`, rien de servi de neuf.
- Aucun classement maison : une société sans libellé qui nomme le métal reste « non
  rangée », même quand son nom le porte (Southern **Copper** est rangée par ses segments,
  pas par son nom).
- Le panel est américain par construction (C2) : une règle juste sur lui n'est pas encore
  vraie sur l'industrie (doctrine, R18-0c).

## La suite

Les segments déclarés sont la seule source qui range, et sur un panel où cinq titres sur
dix ne sont pas des mineurs. Avant tout code : **R173**, remesurer la même règle sur les
**156 déposants SEC** de l'industrie (tous, pas un panel), pour compter par métal combien
de sociétés un libellé déclaré range, et séparer production, sous-produit et redevance
si le libellé le dit. Les cinq métaux sans aucune ligne (minerai de fer, nickel,
lithium, platine, palladium) restent sans graphique « entreprises » tant qu'aucune source
publiée ne les nomme.
