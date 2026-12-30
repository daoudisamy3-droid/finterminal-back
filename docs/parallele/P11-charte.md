# P11 — la charte d'investissement : BROUILLON à valider par Daoudi (R125)

> **Statut : brouillon, partiellement validé le 2026-12-30.** Daoudi a répondu
> « oui » dans le ticket `#1516` (09:04, `[Daoudi via Telegram] #1516 oui`). Lue
> comme la réponse au bloc 1 de la section 10 (« les règles EN VIGUEUR sont-elles
> bien ce que tu veux ? »), c'est la **seule** lecture que le texte permet : la
> réponse ne tranche ni l'horizon (H1), ni le nombre de lignes (N1), ni aucune
> des neuf cases vides. **Entrent dans la charte les onze règles EN VIGUEUR**
> (R1, U1, U2, P1, P2, E1, E2, S1, S4, S5, D2) : elles existent déjà dans le code
> avec leur test, la validation les constate. **Restent à l'état de brouillon,
> sans aucune autorité** : toutes les règles PROPOSÉES (R2, N1, P4, D1), l'écart
> d'horizon de H1, et les neuf cases vides. Ce document ne conseille aucun achat
> et ne rend aucun verdict : il écrit des limites d'exposition, que quelqu'un
> d'autre applique.

## Comment lire ce brouillon

Chaque règle porte quatre champs : **ce que la règle dit**, **d'où elle vient**,
**le test qui la vérifie**, **ce qui reste à trancher**.

D'où elle vient, trois cas seulement, et le brouillon ne les mélange pas :

- **EN VIGUEUR** : déjà écrite dans le code ou décidée par Daoudi, avec son
  numéro de ticket. Le brouillon la **recopie** ; la valider revient à constater.
- **PROPOSÉE** : une valeur que le dépôt ne fixe nulle part. Elle est donnée
  comme point de départ, **marquée « à trancher »**, et n'a aucune autorité.
- **VIDE** : le dépôt n'a rien et je ne propose rien. Une case vide vaut mieux
  qu'un chiffre inventé.

Le test : soit un test qui **existe déjà** (fichier cité), soit « à écrire » avec
ce qu'il doit prouver. Une règle sans test ne reste pas dans la charte (S7, S8).

## 1. Le partage des rôles (arbitrage n° 1 de `lots.md`)

| | Compte fictif (P10) | Compte réel |
|---|---|---|
| Qui décide | L'équipe, seule, y compris l'exécution (c'est le but du test) | **Daoudi, seul** |
| Qui passe l'ordre | le script de saisie du livre fictif | Daoudi, chez son courtier |
| Ce que l'équipe produit | une proposition chiffrée, avec ses raisons pour et contre | une fiche d'ordre à lire (`order_ticket`), jamais un ordre transmis |

- **R1 — Aucun poste ne conseille un achat ni ne passe un ordre réel.**
  EN VIGUEUR (règle non négociable n° 6 et 7 de `doctrine-agent.md`, consignes de
  poste, `docs/postes/mo-risque.md` bloc 5). Test : `tests/test_consigne_de_poste.py`
  (les consignes interdisent le verdict). **Aucun outil MCP d'écriture** : la
  garantie est l'absence de l'outil, vérifiée par les compteurs d'outils.
- **R2 — En réel, la charte filtre et informe ; elle ne décide pas.**
  PROPOSÉE, à trancher : la formulation exacte que l'équipe porte quand une
  proposition « passe » la charte ne doit pas se lire comme un feu vert.
  Test à écrire : le texte servi par la fiche d'ordre ne contient aucun mot de la
  liste « achète / vends / recommande ».

## 2. L'univers

- **U1 — Uniquement des titres que Daoudi a vérifiés lui-même sur Musaffa.**
  EN VIGUEUR (règle non négociable n° 7 : le dépôt ne rend aucun verdict de
  conformité, Daoudi vérifie le statut au moment de décider). Le dépôt n'écrit
  « conforme » nulle part. Test : `tests/` pose déjà qu'aucune route ne sert un
  champ de verdict ; à écrire : un test unique qui parcourt les schémas servis
  par le MCP et échoue si un champ se nomme `compliant` / `halal_verdict`.
- **U2 — Exclusions éthiques : une ligne d'une liste publiée, citée avec sa date
  et son URL.** EN VIGUEUR (même règle). Test : les tests des listes d'exclusions
  existants (outils `exclusions_*`).
- **U3 — Places et devises admises.** VIDE. Le portefeuille détient aujourd'hui
  des lignes en euros et en dollars ; le dépôt ne dit pas si d'autres devises
  sont admises. À trancher par Daoudi : la liste, ou « toute place où XTB
  exécute ».
- **U4 — Nature des instruments (actions, ETF, autres).** VIDE. À trancher.

## 3. Horizon et nombre de lignes

- **H1 — Horizon revendiqué par proposition : de 1 jour à 1 826 jours (5 ans).**
  EN VIGUEUR comme **borne technique** (`MIN_HORIZON_DAYS`, `MAX_HORIZON_DAYS`
  dans `fund_journal.py` : au-delà, l'horizon dépasse la durée de vie du
  dispositif qui le juge). Test : `tests/test_fund_journal.py`.
  **Écart à trancher** : `lots.md` parle d'un horizon de **3 à 10 ans** pour la
  charte, la borne technique est de 5 ans. Deux lectures, que Daoudi tranche :
  (a) la charte vise 3 à 10 ans et le plafond de 5 ans du journal est relevé ;
  (b) la charte vise 3 à 5 ans, ce que le fictif peut juger.
- **N1 — Nombre de lignes.** PROPOSÉE, à trancher : 5 à 10 lignes. Source de la
  fourchette : rejeu de la décision `#714` (« rejouée sur dix propositions : neuf
  admises, chaque ligne à 10,0-10,1 %, la dixième bloquée faute de liquidités »,
  `docs/phase0/porte-limites.md` §7) ; **dix lignes à 10 % est ce que la
  limite actuelle autorise**, rien de plus. Test à écrire : au-delà du maximum
  retenu, la porte rend `BLOCK` (`check_proposal`).

## 4. Poids maximaux

Assiette de tous les poids, décidée par Daoudi le 2026-11-29 (`#714`) : **valeur
du fonds fictif = positions au prix du marché + liquidités**, capital de départ
fictif **10 000 €**, contrôle **après l'achat, frais de 1 % compris**.

- **P1 — Poids maximal par ligne : 20 %.** EN VIGUEUR
  (`LIMITS["max_line_weight"]`, `fund_limits.py`). Test : `tests/test_fund_limits.py`.
  Une ligne qui monte au-delà n'est **jamais vendue** par la porte : plus aucun
  achat sur elle (état `REDUCING`).
- **P2 — Poids maximal par secteur : 40 %.** EN VIGUEUR
  (`LIMITS["max_sector_weight"]`). Test : `tests/test_fund_limits.py`.
- **P3 — Poids maximal par pays et par devise.** VIDE : la porte actuelle ne
  contrôle ni l'un ni l'autre, alors que S4 (`specs.md`) les prévoit. À trancher :
  un plafond, ou aucun. Test à écrire une fois la valeur donnée.
- **P4 — Écart actif / passif.** PROPOSÉE d'après S4 : un dépassement **actif**
  (né d'une opération) est bloqué avant exécution ; un dépassement **passif** (né
  d'un mouvement de cours) est toléré un délai que Daoudi fixe, puis corrigé.
  Aujourd'hui la porte tolère le passif sans délai (état `REDUCING`).
  **Délai à trancher** (VIDE). Test à écrire : un dépassement causé par une
  hausse de cours est détecté, une proposition aggravante est bloquée.
- **P5 — Risque de courtier.** VIDE : tout le compte réel est chez un seul
  courtier. À trancher : une limite d'exposition par courtier, ou la mention
  écrite que le risque est accepté.

## 5. Liquidités

- **L1 — Poche de liquidités minimale et maximale.** VIDE. Ce qui existe : le
  fictif ne peut pas acheter sans liquidités (la dixième ligne du rejeu est
  « bloquée faute de liquidités »), donc le plancher est **0 € après frais**, pas
  un pourcentage. À trancher : un plancher en pourcentage du fonds, et un plafond.
  Test à écrire : un achat qui ferait passer sous le plancher est bloqué.

## 6. Règles d'entrée, de renforcement et de sortie

- **E1 — Frais : un ordre dont les frais dépassent 1 % de son montant passe en
  `REVIEW`, jamais en `BLOCK`.** EN VIGUEUR (`fee_review_ratio` = 0,01, égal à
  `order_ticket.FEE_LIMIT_RATIO`, épinglé par test). Test :
  `tests/test_fund_limits.py`, `tests/test_order_ticket.py`.
- **E2 — Hypothèse de frais du fictif : 1 % à l'achat et 1 % à la vente, sur le
  montant de l'ordre.** EN VIGUEUR (`assumed_fee_rate`, étendu à la vente par
  `#1317`, Daoudi, 2026-12-22). Test : `tests/test_fund_cash_flows.py`,
  `tests/test_d275_commission_et_base_du_stop.py`.
- **S1 — Stop par ligne : −15 % depuis le prix d'entrée, lu en prix natif, frais
  exclus.** EN VIGUEUR (`LIMITS["stop_loss"]`, `#714`, base nommée par D275). Le
  stop **sert** et fait passer un achat sur la ligne en `REVIEW` ; **il ne
  vend rien**. Test : `tests/test_fund_limits.py`,
  `tests/test_d275_commission_et_base_du_stop.py`.
- **S2 — Règle de renforcement.** VIDE. À trancher : renforcer une ligne qui
  baisse est-il admis, et jusqu'où.
- **S3 — Règle de sortie hors stop** (objectif atteint, thèse invalidée, horizon
  écoulé). VIDE. Le journal porte déjà un horizon par proposition et le tableau
  de bord juge le rendement « à l'horizon revendiqué » ; ce qui n'existe pas,
  c'est ce que la charte exige **à l'échéance** (revue obligatoire ? sortie ?).
  À trancher.
- **S4 — Une proposition vient avec une conviction de 1 à 5, un horizon en jours
  et les identifiants des mesures citées.** EN VIGUEUR (`MIN/MAX_CONVICTION`,
  `docs/postes/_ossature.md`). Test : `tests/test_fund_journal.py`.
- **S5 — Le poste risque a un droit de veto sur une ligne, jamais d'initiative.**
  EN VIGUEUR (`docs/postes/mo-risque.md`). Il s'abstient quand l'historique est
  trop court ou la devise non comparable : il **ne remplace jamais** une mesure
  absente par une hypothèse. Test : `tests/test_consigne_de_poste.py`.

## 7. Rythme de rééquilibrage

- **B1 — Rythme.** VIDE. Rien dans le dépôt ne rééquilibre : la porte ne vend
  jamais. À trancher : aucun rééquilibrage automatique (cohérent avec S1 et P1),
  ou une revue à date fixe. Si une revue : mensuelle, trimestrielle ?
  Test à écrire une fois choisi.

## 8. Dérogations

- **D1 — Une dérogation vient de Daoudi seul : écrite, datée, avec une
  échéance, inscrite dans un registre.** PROPOSÉE d'après S4. Le registre
  n'existe pas encore (lot 16-2, `compliance_override`, BLOQUÉ au découpage).
  Test à écrire avec le registre.
- **D2 — Le fichier de limites est unique et en lecture seule** : changer une
  limite est un commit, jamais un argument du script. EN VIGUEUR
  (`LIMITS` est un `MappingProxyType`). Test : `tests/test_fund_limits.py`.

## 9. Ce que cette charte ne fait pas

- Elle ne fixe aucune valeur sur U3, U4, P3, P4 (délai), P5, L1, S2, S3, B1 :
  **neuf cases vides** que Daoudi remplit ou raye.
- Elle ne rend aucun verdict de conformité charia (règle non négociable n° 7).
- Elle ne lance pas S8 (backtest de la charte) : celui-ci attend des données
  point-in-time (R121) et une charte validée.

## 10. Ce que je demande à Daoudi

Trois blocs, dans l'ordre où ils bloquent le plus :

1. **Valider le constat** : les règles « EN VIGUEUR » (R1, U1, U2, P1, P2, E1, E2,
   S1, S4, S5, D2) sont-elles bien ce que tu veux ? (Elles existent déjà ; les
   valider les fait entrer dans la charte.)
2. **Trancher l'écart d'horizon** (H1, deux lectures) et le nombre de lignes (N1).
3. **Remplir ou raturer les neuf cases vides** de la section 9. Une case que tu
   ne veux pas fixer s'écrit « aucune limite », et c'est une réponse.

Dès la validation écrite : un lot de tests par règle (une ligne `R…` par bloc),
puis S8.
