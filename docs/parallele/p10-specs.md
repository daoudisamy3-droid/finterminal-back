# P10 — les huit spécifications du fonds fictif, passées au code (2026-12-15)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la décision.

Les spécifications **S1, S2, S3, S4, S10, S11, S15 et S17** décrivent la discipline
d'exploitation du compte fictif de P10. **Aucune des huit n'avait de ligne dans
`docs/chantiers.md`** — ni comme titre, ni citée dans un corps. Relevé par balayage de la file
entière, et non des seuls titres : le premier passage, limité aux titres, avait faussement
compté P21 et P25 comme orphelins alors qu'ils vivent dans le corps de R102, R111 et R113.

**Ce document ne conclut rien sans avoir ouvert `app/services/`.** C'est la leçon de S8, où
`backtest_family.py` existait déjà quand j'avais écrit le contraire.

## Le verdict, spécification par spécification

| Spéc. | Ce qui existe déjà, mesuré | Verdict |
| --- | --- | --- |
| **S1** capture contrôlée | `fund_journal.validate_proposal` (garde de saisie), `entry_session`, `quantity_for`, `position_status` ; `fund_book` en **écriture une seule fois**, jamais de réécriture | **partiel** |
| **S2** réconciliation et écarts | `dividend_reconciliation.py` — **une seule des quatre vérifications**, et seulement la jambe dividende | **quasi absent** |
| **S3** P&L expliqué | `fund_valuation` sert `value_eur`, `cost_eur`, `pnl_eur` | **absent** (voir ci-dessous) |
| **S4** limites | `fund_limits.check_proposal` → `PASS` / `REVIEW` / `BLOCK`, poids **après l'achat** | **moitié faite** |
| **S10** prix vérifiés | `test_fund_valuation_check.py` | **absent** (voir ci-dessous) |
| **S11** clôture du soir | `FundBookService.run_evening` : entrées, sorties, puis valorisation, **dans cet ordre et justifié** | **fait** |
| **S15** impact d'un ordre | `order_ticket.py`, `volatility_sizing.py`, `fee_schedule.py` | **non mesuré finement** |
| **S17** performance | `fund_scorecard.py`, 651 lignes, avec son refus argumenté d'`alphalens` et d'`empyrical` | **non mesuré finement** |

Deux cases restent **non mesurées** plutôt que devinées, et la note n'est donc pas totalisée :
la règle de P0 vaut ici comme ailleurs.

## Les deux verdicts qui demandent une explication

**S10 n'est pas fait, et le test qui en porte le nom ne le fait pas non plus.**
`test_fund_valuation_check.py` recalcule l'arithmétique de `_append_valuation`
(`value_eur = quantity × close_native × fx_rate_to_eur`) hors base. Il contrôle donc le
**calcul**. S10 demande une vérification **indépendante des prix de clôture** — l'IPV d'un
fonds — c'est-à-dire un **second fournisseur** confronté au premier. Recalculer sa propre
arithmétique ne révèle aucune erreur de source : c'est le faux vert que le dépôt proscrit
partout.

**S4 est fait dans un sens et pas dans l'autre, et S4 nomme lui-même les deux.** La porte
`check_proposal` est *avant* la proposition et calcule `line_after`, le poids après l'achat :
c'est le **dépassement actif, bloqué avant exécution**. Manquent le contrôle du **soir** après
la valorisation S3, le **dépassement passif** — celui qui vient d'un mouvement de cours et se
tolère un délai — et le **registre des dérogations**.

## Ce qui bloque, et ce que ça bloque

**Le capital était contradictoire, d'un facteur dix** — `100 000 €` dans le lot P10 de l'artefact,
`10 000 €` dans la décision `#714` appliquée par `fund_limits.py:15`. Ouvert en arbitrage
`#1160`, parce que le capital du fonds est l'un des sept cas qui demandent le « go » de Daoudi.
**Tranché par Daoudi le 2026-12-15 : 10 000 €.** `fund_limits.py` et `porte-limites.md` n'ont rien
à reprendre ; l'artefact Parallèle (`lots.md`, `specs.md`) est corrigé, titre de P10 compris.

**Et le livre n'a pas de trésorerie.** Trois tables seulement : `fund_proposal`,
`fund_position`, `fund_valuation`. `grep -i "cash\|trésorerie\|liquidit"` sur `fund_book.py` et
`fund_journal.py` ne rend **rien**. Or S1 exige un `cash_impact_eur` signé et le rejet d'un
achat que le cash ne couvre pas, et S2 exige chaque soir « solde stocké contre capital de départ
plus somme des flux ». `app/db/models.py:2245` rappelle qu'ajouter une colonne à une table
peuplée demande une **migration manuelle**, Alembic ayant été retiré : la trésorerie se décide
avant d'être écrite.

**P11, la charte, n'a aucune ligne de file non plus** — et c'est la clef de voûte : S4 lit ses
limites, S7 ses hypothèses, S8 la backteste. Elle est elle aussi dans les sept cas qui demandent
un « go ».

## Ce qui avance sans attendre la réponse

**S3 ne dépend ni du capital ni de la charte.** Sa décomposition est une identité :
`effet_prix = q · (P(t) − P(t−1)) / X(t−1)` et `effet_change = q · P(t) · (1/X(t) − 1/X(t−1))`,
dont la somme doit refermer la variation de valeur à `1e-9 €` près — `residual` est servi comme
un champ, et doit être **nul par construction** sur un compte qui ne détient que des actions au
comptant. Un `residual` non nul est un défaut de code ou de données, à ouvrir comme écart S2.
Elle se construit sur `fund_valuation`, qui existe. **Ligne R115.**

**S10 non plus.** Confronter deux sources sur une clôture ne demande ni capital ni charte, et le
terminal sert déjà plusieurs fournisseurs de prix par sa chaîne de routing. **Ligne R116.**

## Ce qui n'a pas été fait ici

Aucune ligne de code de production n'a été écrite, aucune dépendance installée, aucun dépôt
exécuté. Les lots **P1 à P4** restent hors file à dessein : l'artefact les marque *après*, et
l'Arborescence n'est pas close. **P12** est marqué *bloqué*.
