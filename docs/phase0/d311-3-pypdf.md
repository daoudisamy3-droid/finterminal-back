# D311-3 — relever le plancher de pypdf à la version corrigée

Décision de Daoudi, ticket `#1551` (point 3) : « Relève le minimum de pypdf à la
version corrigée. »

## 1. La version corrigée — lue dans l'avis, pas de mémoire

`gh api advisories/GHSA-vxwm-8m4v-3m2w`, lu le 2027-01-01 : « pypdf allows
excessive memory use through crafted CMap entries », CVE-2026-150312, publié le
2026-12-22, versions visées **`< 7.2.0`**, corrigé en **7.2.0**
(GHSA-3mrm-rpjc-6xv3 en est le doublon déclaré). C'est aussi le plus haut
« corrigé en » de tous les avis pypdf publiés (`advisories?affects=pypdf`, vingt
avis : les autres s'arrêtent à 6.21.4). Plancher retenu : **`pypdf>=7.2.0`**,
sans épingle au correctif — une installation neuve prend 7.4.2 (R145), qu'aucun
avis ne vise.

Le poste de Daoudi tenait **7.1.0**, donc dans l'avis ; il est passé à 7.4.2.

## 2. Ce que la montée change à la lecture — mesuré sur les PDF du dépôt

Rejouable : `.venv/Scripts/python -m scripts.measure_d311_3_pypdf` (les trois
`pip install --target` sont dans l'en-tête du script), gel dans
`d311-3-pypdf.json`. Critère fixé avant la lecture : la liste de sociétés que
`parse_ohchr` rend sur le rapport A/HRC/63/20 doit être identique sous 7.1.0,
7.2.0 et 7.4.2 ; le texte des PDF de `docs/sources/` est comparé page par page.

- **Le rapport de l'ONU n'a pas pu être relu** : `--fetch` sort en 3,
  l'OHCHR répond **403 au poste** comme à la production (ticket OHCHR du
  2026-11-27). Aucune copie n'est sur le disque. `ohchr_liste_identique` vaut
  donc `null`, pas `true`. En production le cron échoue déjà au
  téléchargement : la montée ne change rien à ce qu'il sert aujourd'hui.
- **7.2.0 et 7.4.2 extraient exactement le même texte** sur les 18 PDF.
- **7.1.0 → 7.2.0 change le texte de 9 PDF sur 18**, toujours dans le même
  sens : des espaces parasites en moins au milieu des mots (« time s » →
  « times », « ?n atural » → « natural », « ELIMINA TION » → « ELIMINATION »,
  « n o 2047 » → « no 2047 »), les césures collées au trait (« contri - » →
  « contri- »), et quelques lignes recollées (« Form » / « are not required… »
  → une ligne, sur le formulaire 8-K). Rien n'est perdu : l'écart de longueur
  va de 1 à 99 caractères sur des textes de 12 700 à 195 000.

## 3. Les tests qui lisent un PDF

Joués sous 7.2.0 puis sous 7.4.2, chargées à part (`mesures/d311_3_pytest.py`) :
`test_exclusion_sources` (dont les cinq cas OHCHR sur un PDF assemblé à la
main : bornage à l'annexe I, ligne débordante, paragraphes écartés,
numérotation), `test_shariah_activities` (les méthodologies MSCI et S&P lues
page à page), `test_source_form8k`, les quatre `test_measure_*` fiscaux, et les
trois `test_exclusions*` : **182 verts sous 7.4.2, 123 sous 7.2.0** (sans les
trois `test_exclusions*`).

## 4. Ce qui reste non mesuré, et ce qui le rattraperait

Les lignes recollées sont le seul changement qui pourrait toucher
`parse_ohchr`, qui lit ligne à ligne. Il ne perdrait pas une société en
silence : l'extracteur se vérifie contre la numérotation du tableau
(`announced_count`) et compte l'écart dans `discarded.non_extraites_vs_numerotation`,
relevé par le cron dans son rapport. La première relecture réelle du rapport
(quand l'OHCHR répondra, ou si Daoudi dépose le PDF) se compare à 212.

## 5. Le garde-fou

`tests/test_pypdf_pin.py` : le plancher de `requirements.txt` ne redescend pas
sous 7.2.0, il porte sa raison (D311-3, l'avis), et le pypdf **installé** est
hors de l'avis — ce troisième test est tombé sur le poste avant la montée
(7.1.0), il passe après. `tests/test_measure_d311_3_pypdf.py` prouve hors réseau
que la sonde sort en 3 sans rien écrire sur un 403, une page 200 qui n'est pas
un PDF, ou une erreur de transport.
