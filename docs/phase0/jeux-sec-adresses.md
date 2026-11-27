# D56 — la SEC range ses jeux récents à une nouvelle adresse

Mesuré le 2026-11-27 vers 22:40 UTC, depuis le poste. Rejouable :
`.venv/Scripts/python -m scripts.measure_jeux_sec_adresses`
(`SEC_EDGAR_USER_AGENT` requise, sortie 3 si une lecture échoue). Relevé brut :
`jeux-sec-adresses.json`.

## 1. Chaque jeu vit à une seule des deux adresses

Racines sous `https://www.sec.gov/files/` : `structureddata` (celle du code) et
`datastandardsinnovation`.

| jeu | `structureddata` | `datastandardsinnovation` |
|---|---|---|
| `2025q4_form345`, `2026q1_form345` | 200 | 404 |
| `2026q2_form345`, `2026q3_form345` | **404** | 200 |
| 13F jusqu'à `01mar2026-31may2026` | 200 | 404 |
| 13F `01jun2026-31aug2026` | **404** | 200 |

Les liens des deux pages officielles disent la même chose. Le code lisait le 404
comme « pas encore publié » et retombait sur le 1ᵉʳ trimestre, sans erreur.

## 2. Les colonnes n'ont pas changé

En-têtes comparés au dernier jeu resté en place : `SUBMISSION`, `REPORTINGOWNER`,
`NONDERIV_TRANS`, `FOOTNOTES` (Form 345) et `SUBMISSION`, `INFOTABLE` (13F).
Aucune colonne ajoutée ni retirée.

## 3. Règle codée

Les deux adresses essayées dans un ordre écrit (la nouvelle d'abord), plutôt que
la page lue : le nom du fichier est le même, seule la racine change. Un 404 aux
**deux** adresses vaut « pas publié » (on recule d'un trimestre) ; tout autre
échec (403, 5xx, réseau) arrête le passage. Avant, il faisait reculer aussi.

## 4. Le code corrigé contre la SEC réelle (lecture seule, aucune écriture)

- Initiés : `2026q4` en 404 aux deux ; `2026q3` lu, dépôts du 2026-07-01 au
  2026-09-30, 1 084 émetteurs acheteurs.
- 13F : `01jun2026-31aug2026` contre `01mar2026-31may2026`, 9 000 déposants
  contre 8 868. EOG : 1 632 institutions contre 1 599. Le 1 599 est celui que
  `ticker_holders` sert aujourd'hui pour `2026-Q1`.

## Limite

Si la SEC range un jour ses jeux à une troisième adresse, le 404 aux deux se
lira de nouveau « pas publié ». L'âge servi dans `/health` reste la garde ; les
achats groupés n'en ont pas encore (D57).
