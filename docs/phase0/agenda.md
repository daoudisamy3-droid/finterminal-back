# Phase 0 — l'agenda unifié (R71)

Mesuré le samedi 2026-12-12 vers 19:55 UTC sur la production, par les outils
MCP des six calendriers déjà servis. Les réponses, abrégées, sont la fixture
`tests/fixtures/agenda/panneaux_2026_12_12.json`. Décision : `docs/agenda.md`.

## Ce que les six calendriers servent

| calendrier | appel MCP | lu | à venir |
|---|---|---|---|
| publications US | `macro_calendar(days=90)` | 11 dates suivies (539 lignes FRED, non tronqué) | 11, **la dernière le 2026-12-31** |
| Fed | `macro_fomc_meetings()` | 57 réunions | 8, la prochaine le 2027-01-27 |
| résultats | `watchlist_calendar()` | 6 titres suivis | 6 : 5 `estimated` à deux dates, 1 `single_source` |
| dividendes | `portfolio_dividends_calendar()` | 6 lignes, 5 cotations | EOG seul : détachement 2027-01-15, paiement 2027-01-29 |
| introductions | `markets_ipo_calendar()` | 0 ligne (Finnhub a répondu) | 0 |
| divisions | `markets_splits_calendar(days=31)` | **180 lignes**, 30 places | 180, **aucune sur un titre détenu ou suivi** |

## Les quatre pièges mesurés

1. **Le calendrier FRED s'arrête au 31 décembre.** Sur 90 jours demandés (au
   2027-03-12), aucune des onze publications suivies n'a de date en janvier, ni
   l'emploi ni le CPI. `truncated` est faux : la source n'a rien daté encore.
   Un agenda qui se tait en janvier se lirait « rien de prévu ».
2. **Aucun titre détenu n'est dans la liste suivie** (BSX, ADBE, PODD, NAVN, RS,
   MPWR contre EOG, RIO, AIXA, TMDX, TTAN). Composer `watchlist/calendar` seul
   annoncerait le dividende d'EOG et tairait ses résultats.
3. **180 divisions noieraient la vingtaine d'autres dates**, et aucune ne
   concerne Daoudi.
4. **À 30 jours, aucun titre de Daoudi n'apparaît** : premier détachement à
   34 jours, premier résultat suivi à 52.

Les fenêtres ne sont pas les mêmes non plus : 90 jours pour FRED, 30 fixes pour
les introductions, 31 au plus pour les divisions, aucune borne ailleurs. Et les
horloges diffèrent : jour local (macro, résultats, introductions), UTC
(dividendes), New York (divisions).

## Coût

Vraie route lancée sur le poste, vrais clients Yahoo et Fed, mêmes onze titres,
sans clé FRED ni Finnhub (donc sans ces deux appels) : **4,31 s à froid**, 2,39 s
au second appel sans Redis, **7 327 octets**. Les cinq titres détenus ont tous
une date de résultats (RIO 2027-02-18, EOG 2027-02-23, TMDX 2027-03-01,
AIXA.DE 2027-03-04, TTAN 2027-03-11). 180 divisions lues, 180 hors périmètre.

**Non mesuré** : la forme d'une ligne d'introduction en bourse — Finnhub n'en
sert aucune ce jour-là. Les champs repris sont lus par leur nom et valent `null`
s'ils manquent.
