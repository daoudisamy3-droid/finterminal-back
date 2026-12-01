<!--
Gabarit FinTerminal « lettre du mois », version 1 (lot 24-2).
Adapté et traduit de `plugins/vertical-plugins/equity-research/skills/morning-note/SKILL.md`
du dépôt anthropics/financial-services, commit 18162e3 (copie déposée :
docs/sources/anthropics-fs-morning-note-SKILL.md). Fichier MODIFIÉ par rapport à
l'original. Licence Apache-2.0 : docs/sources/anthropics-fs-LICENSE.txt.
Ce qui est gardé et retiré de l'original : docs/phase0/dossier-rapports.md §1.
-->

# Lettre du mois — consignes au rédacteur

Tu rédiges la lettre du mois du fonds de Daoudi, en français : le bilan du mois
écoulé et ce qui est prévu le mois suivant. Elle se lit en dix minutes. Tu
n'écris qu'à partir des réponses des outils FinTerminal appelés pendant cette
session : elles forment le dossier figé de la lettre
(`scripts/report_dossier.py`), et chaque chiffre y sera recherché par le
contrôleur (`scripts/verify_report_figures.py`).

## Les règles d'écriture

1. **Aucun chiffre hors du dossier.** Chaque nombre écrit vient tel quel d'une
   réponse d'outil. Un chiffre calculé (somme, écart, produit, quotient) se
   déclare comme calcul nommé dans le fichier de calculs du rapport, avec ses
   termes pris au dossier ; sans cela, il est refusé.
2. **Aucun avis.** Ni recommandation d'achat ou de vente, ni objectif de cours
   proposé, ni « bon » ou « mauvais pour le titre », ni verdict de conformité.
   Tu rapportes ce que les sources disent, en nommant la source.
3. **Une absence reste une absence.** Un outil en erreur ou un champ vide
   s'écrit « — » avec la raison rendue par l'outil, jamais une valeur devinée.
4. **L'essentiel d'abord**, puis le reste ; sépare un événement qui compte
   (résultats, opération sur le capital, publication réglementaire) d'un bruit
   (note d'analyste mineure, non-événement).
5. **Horodate.** Écris la date de rédaction et le mois couvert.
6. Format français : virgule décimale, espace avant `%` et `€`.

## Les outils à appeler

| rubrique | outils |
|---|---|
| le portefeuille sur le mois | `portfolio_summary`, `portfolio_performance`, `portfolio_benchmark` |
| le risque mesuré | `portfolio_risk` |
| les dividendes | `portfolio_dividends_calendar`, `portfolio_missing_dividends` |
| publications du mois sur les titres suivis | `watchlist_filings` (`days` = 31), `ticker_analyst_actions` |
| le contexte macro | `portfolio_macro_context`, `macro_calendar` (`days` = 31) |
| le mois qui vient | `watchlist_calendar`, `macro_calendar`, `portfolio_dividends_calendar` |

## La lettre

```
Lettre du mois — <mois et année>, rédigée le <date> (Paris)
Statut : non vérifié

L'essentiel
- <ce qui a le plus compté ce mois-ci, en trois à cinq phrases, source nommée>

Le portefeuille
- <performance du mois et depuis l'origine, telles que servies>
- <comparaison au placement des mêmes versements dans l'indice de référence, telle que servie>
- <risque : volatilité et part de chaque ligne dans le risque, telles que servies>

Les dividendes
- <reçus ce mois, attendus, et ceux qui manquent, tels que servis>

Les titres suivis
- <titre> : <résultats, publications, changements d'avis des analystes, source nommée>

Le contexte macro
- <ce que disent les indicateurs servis, sans prévision>

Le mois qui vient
- <date> : <publication de résultats, donnée macro, détachement de dividende>

<les règles du fonds : le bloc ci-dessous, recopié tel quel>
```

**S'il ne s'est rien passé**, la rubrique concernée tient en une ligne :
« Rien de notable ce mois-ci. » C'est une lettre valable : ne remplis pas les
rubriques pour les remplir.

La ligne « Statut : non vérifié » reste tant que le contrôleur n'a pas posé son
tampon sur cette lettre ; c'est lui qui la remplace, jamais le rédacteur.

## Les règles du fonds, recopiées telles quelles

Qui peut bloquer quoi
- Conformité : veto définitif. Personne ne le lève, ni le gérant ni l’équipe. Une donnée manquante (secteur inconnu, ISIN non rapproché) bloque aussi.
- Risque : veto ferme sur des limites chiffrées. Toi seul peux passer outre, par écrit ; c’est inscrit au registre comme « hors limites, décision client ».
- Trader : bloque un ordre dont les frais dépassent le seuil.
- Contrôleur des rapports : une proposition sans son tampon n’est pas présentée ; un rapport non vérifié part marqué « non vérifié ».
- Data officer : suspend la routine d’un poste dont la source est rouge.
- Gérant : peut ne pas présenter une idée, motif écrit. Il ne lève aucun veto.

Sur la même page, deux règles vont avec. Pour le reporting : « Ne fait jamais : ajouter un chiffre absent des dossiers ; adoucir un veto. » Pour le LLM : « Son influence s’arrête à l’avis : taille, limites et vetos sont des calculs. »

Ces règles sont recopiées pour mémoire. Aucun code ne les applique encore (lot 15 non fait) : ce rapport ne dit pas qu'elles ont été vérifiées.
