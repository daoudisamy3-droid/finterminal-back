# Phase 0 de R40 — les défauts de livraison (fails-to-deliver)

Feuille : *Défauts de livraison (fails-to-deliver)* (P3 · Fiche ticker › Smart
Money · source SEC).

Protocole écrit et poussé **avant** la sonde (2026-11-23, pilote local, réveil
de 22:24 UTC). Seule la page de la SEC a été lue pour l'écrire : sa
transcription est dans `docs/sources/sec-fails-deliver-2026-11-23.md`.

## 0. Ce qui est déjà servi, et ce que la page tranche sans mesure

- Aucune route, aucun outil MCP ne sert un défaut de livraison :
  `grep -rn -i "fails\|ftd" app/ --include=*.py` ne rend rien. La famille
  voisine est servie (`ticker_short_interest`, `ticker_off_exchange_volume`).
- **Une absence est un zéro CITÉ, mais seulement dans le champ de la SEC.**
  La page : depuis le 2008-09-16, « if the aggregate net balance [...] is zero
  as of a particular settlement date [...] then no record will be present ».
  Donc, pour un titre compensé au CNS et une date de règlement que le fichier
  couvre, pas de ligne = `0`. Pour un titre hors champ (AIXA.DE, 6525.T), pas de
  ligne = **hors couverture**, jamais `0`. C'est la distinction que le lot
  servi devra porter, et que C8 vérifie.
- **Le chiffre n'est pas un flux** (« not a daily amount of fails ») et « not
  evidence of abusive short selling » : ces deux phrases accompagneront le bloc,
  aucun signal n'en sera tiré.
- **L'adresse d'un fichier se lit sur la page** : 416 liens sous quatre préfixes
  de chemin différents. La sonde lit la page, et le job le fera aussi.

## 1. Panel (16 titres)

- **Cotés aux États-Unis (14)** : le portefeuille ouvert et clôturé lu au MCP
  `portfolio_summary` le 2026-11-23 (RIO, EOG, TMDX, TTAN, CRWD, NVO, VOXR), la
  watchlist lue au MCP `watchlist` le même jour (NAVN, RS, MPWR, KEX, ARDX ;
  TTAN y est déjà), et deux témoins très liquides (AAPL, XOM).
- **Hors champ attendu (2)** : AIXA.DE (Xetra) et 6525.T (Tokyo).
- ISIN lus au même `portfolio_summary` pour les sept lignes du portefeuille ;
  pour un ISIN `US`/`CA`, le CUSIP en est les caractères 3 à 11.

## 2. Fenêtre

Les **six derniers fichiers** listés par la page à la lecture (trois mois). Au
2026-11-23 : `202608a` à `202610b`.

## 3. Critères, fixés avant la lecture

| | question | seuil | ce qu'il tranche |
|---|---|---|---|
| C1 | Les six fichiers se lisent-ils (200, zip, un `.txt`, en-tête aux six champs de la page) ? | 6/6 | sinon `BLOQUÉ`, rien à servir |
| C2 | Combien des 14 titres US ont au moins une ligne sur la fenêtre ? | aucun — **compté, pas filtrant** | un titre sans ligne a `0` partout, et c'est une mesure |
| C3 | Le symbole suffit-il à joindre ? Pour chaque titre US présent : un seul CUSIP sur ses lignes, égal à celui de l'ISIN quand on l'a | 0 désaccord | sinon la clé est le CUSIP, pas le symbole |
| C4 | Les dates de règlement couvertes : combien par fichier, et un jour ouvré manque-t-il ? | relevé | définit le « jour couvert » qui rend une absence égale à `0` |
| C5 | Le pire titre du panel, un an de lignes en JSON compact (`separators=(",", ":")`) | < 50 000 octets | sinon pagination |
| C6 | Le volume : lignes par fichier, et lignes sur un an pour tout le marché | relevé | garder tout le marché ou le seul univers |
| C7 | Part des lignes du panel dont le prix est `.` | relevé | le prix se sert `null` dans ce cas, jamais `0` |
| C8 | Les deux titres hors champ : aucune ligne par symbole ; une ligne dont la description porte « AIXTRON » ou « KOKUSAI » est relevée, **pas rattachée** | relevé | une cotation de gré à gré n'est pas le titre suivi : la rattacher serait un choix, pas une mesure |
| C9 | Délai : dernière date de règlement servie contre la date de lecture | relevé | la cadence du job et le seuil d'âge de `/health` |

**R40-1 (la route, l'outil MCP, le job) s'ouvre si C1, C3 et C5 passent.** Si
C3 échoue, R40-1 s'ouvre quand même, avec le CUSIP pour clé.

## 4. Rejouer

    python -m scripts.measure_fails_deliver --fetch   # lit la page et les six fichiers, fige le panel
    python -m scripts.measure_fails_deliver           # relit le gel, rend C1-C9

`--fetch` sort en 3 sans rien écrire si aucun contact SEC n'est posé
(`EDGAR_IDENTITY` ou `SEC_EDGAR_USER_AGENT`), ou si un fichier reste en erreur
réseau. Le gel ne garde que les lignes du panel et les comptes du marché entier
(lignes, dates, octets), pas les fichiers eux-mêmes (1 à 1,6 Mo chacun).

## 5. Résultats

Lu le 2026-11-23 à 22:27 UTC depuis le pilote (`--fetch`, code 0). Gel :
`fails-to-deliver-brut.json` (44 Ko, les seules lignes du panel) ;
résultats : `fails-to-deliver.json`. 416 fichiers listés par la page.

| | résultat | verdict |
|---|---|---|
| C1 | **6/6** lus (`202608a` à `202610b`), 1,14 à 1,51 Mo zippés, un seul `.txt` chacun, en-tête aux six champs exact | **passe** |
| C2 | **14/14** titres US ont au moins une ligne. De 4 jours avec défaut (KEX) à 41 (AAPL) sur 63 jours couverts ; maximum de la fenêtre : NVO 637 798 titres, AAPL 898 701 | compté |
| C3 | **0 désaccord** : un seul CUSIP par symbole sur trois mois, et les sept CUSIP tirés des ISIN du portefeuille (VOXR, canadien, compris) sont ceux du fichier | **passe** — clé : le symbole, CUSIP servi à côté |
| C4 | 9 à 12 dates par fichier, 63 en tout ; deux jours ouvrés absents : 2026-09-07 (Labor Day) et **2026-10-12** (Columbus Day : Bourse ouverte, banques fermées, donc aucun règlement) | le calendrier est celui des **règlements**, pas de la Bourse : un jour « couvert » se lit dans le fichier, jamais dans un calendrier boursier |
| C5 | pire titre AAPL : 41 lignes, 2 597 octets compacts sur trois mois, **≈ 10 Ko sur un an** | **passe** (seuil 50 000) |
| C6 | 50 332 à 66 693 lignes par fichier (12 633 à 13 395 symboles) ; **≈ 1,41 million de lignes par an** pour tout le marché | à trancher en R40-1 : l'univers suivi suffit au bloc |
| C7 | **0/288** prix « . » sur le panel | le cas existe ailleurs (page) : `null`, jamais `0` |
| C8 | 0 ligne sous AIXA.DE ou 6525.T. Par le nom : `AIIXY` « AIXTRON SE ADR (DEU) » (CUSIP 009606203) et `TOK` « ISHARES MSCI KOKUSAI ETF » | **ni l'un ni l'autre n'est le titre suivi** — l'ADR est un autre instrument, l'ETF un faux ami. Hors champ = `out_of_coverage`, jamais `0`, et aucun rattachement par le nom |
| C9 | dernière date de règlement servie : **2026-10-30**, lue le 2026-11-23 : **24 jours** | conforme à la page (« about the 15th of the next month ») ; la première moitié de novembre est attendue fin novembre |

**Trouvé en lisant les fichiers, hors critères :**

- **Chaque fichier se termine par deux lignes de contrôle** : « Trailer record
  count 63157 » et « Trailer total quantity of shares 2664792363 ». Le compte
  égale les lignes lues (63 157 pour `202610b`) : **le job pourra refuser un
  fichier tronqué** en comparant les deux, au lieu de le croire complet.
- Le CUSIP de XOM sur la fenêtre est `30233Q108`, libellé « EXXONMOBIL HLDGS
  CORPORATION » : une société de tête différente de la société historique. Un
  historique long d'un même symbole peut donc **traverser un changement de
  CUSIP**. R40-1 garde les deux colonnes et le dit ; un symbole réattribué à un
  autre émetteur se verrait au même endroit.
- Les fichiers sont en `latin-1` (l'en-tête et les libellés le lisent sans
  erreur sur les six).

**Conclusion : C1, C3 et C5 passent, R40-1 s'ouvre** — un jeu reconstruit
depuis les fichiers bimensuels (adresses lues sur la page, contrôle de la
queue), une route et un outil `ticker_*` en lecture, avec trois états
distincts : un nombre (défaut publié), `0` (date couverte, titre du champ, pas
de ligne : la page le cite) et `out_of_coverage` (titre hors champ). Les deux
phrases de la page accompagnent la réponse (« not a daily amount », « not
evidence of [...] naked short selling »).

## 6. Un an de fichiers, avant d'écrire le jeu (R40-1a)

Lu le 2026-11-23 vers 22:55 UTC depuis le pilote, les 24 derniers fichiers
listés par la page (`202511a` à `202610b`), tout le marché :

    python -m scripts.refresh_fails_to_deliver --dry-run --symbols RIO,EOG,...   # contrôles, panel
    python -m scripts.measure_fails_deliver_annee                                # ce qui casserait la clé

- **Les deux contrôles de queue tiennent sur 24 fichiers sur 24** : le compte
  de lignes ET la quantité totale (« Trailer total quantity of shares »)
  égalent ce qui est lu. Le job refuse donc un fichier où l'un des deux manque
  ou ne tient pas.
- **Panel sur un an : 1 312 lignes** (AAPL 179, NVO 143, XOM 148, KEX 26),
  0 pour AIXA.DE et 6525.T.
- **XOM change de CUSIP dans l'année** : `30231G102` du 2025-11-06 au
  2026-07-02 (94 lignes), `30233Q108` du 2026-07-06 au 2026-10-30 (54). Les
  treize autres titres US du panel gardent un seul CUSIP.
- **Quatre couples (symbole, date) portent deux lignes** sur tout le marché :
  TTE le 2025-12-08, AZN le 2026-02-02, PSQH le 2026-07-13, HCWC le
  2026-08-31. **La clé de la table porte donc le CUSIP** : sans lui, le jeu
  entier aurait été refusé le jour où un titre suivi tombe dans ce cas. Que
  faire de deux lignes un même jour (les servir côte à côte, jamais les
  sommer) se décide à R40-1b.
- 3 lignes sans symbole ; plus grande quantité 496 037 937 (sous 2³¹, gardée
  en `BigInteger`).

**Décisions de R40-1a** : périmètre = titres suivis (watchlist et positions
ouvertes, comme R34-1a) ; fenêtre = 24 fichiers ; jeu remplacé entier en une
transaction, ce qui garantit que toutes les dates couvertes ont été lues pour
tous les symboles de `symbols` — la condition du zéro cité ; job hebdomadaire
(mercredi 05:00 UTC), la SEC ne garantissant aucune date de publication.
