# Phase 0 — la note du matin, faits seuls

`CLAUDE.md` n'est pas versionné : ce fichier porte les MESURES, et
`docs/note-du-matin.md` la décision qu'elles justifient.

Lot issu de l'artefact Parallèle, onglet Veille, fiche
`docs/parallele/veille/anthropic-financial-services.md` §6 : reprendre l'ordre
de lecture du gabarit `morning-note` d'Anthropic (Apache-2.0) **sans sa colonne
« notre avis »**, en composant ce que nos routes servent déjà.

Tout ce qui suit est mesuré le **samedi 2026-12-12 entre 11:59 et 12:20 UTC**,
sur la production, par les outils MCP — donc sur ce qui est SERVI, pas sur ce
qui est écrit.

## 1. Critères, fixés AVANT la première lecture

| | critère |
|---|---|
| **C1** | chaque bloc vient d'une route EXISTANTE. Un bloc sans route est écarté du lot et nommé comme trou, jamais comblé par une source neuve |
| **C2** | la note tient sous les 200 Ko du plafond MCP et sous les 20 s du front, à froid |
| **C3** | un bloc vide un matin donné doit être DISTINGUABLE d'un bloc en panne |
| **C4** | aucun bloc ne relaie un avis, un classement ou un verdict |
| **D1** | si le coût à froid dépasse 20 s, la note se charge par blocs, comme `/macro/us/extended?groups=` |
| **D2** | une donnée qui demande une clé ou un paiement reste hors du lot |

## 2. Ce qui est mesuré — et qui démonte la promesse de départ

La proposition annonçait « ce qui a bougé pendant la nuit : les résultats
publiés qui ont surpris, les changements d'avis des analystes, le calendrier
du jour ». **Trois de ces blocs sur trois sont vides ce matin**, et pas par
panne :

| bloc | outil | mesure du 2026-12-12 |
|---|---|---|
| résultats à venir | `watchlist_calendar` | 7 titres sur 7 servis, **prochaine publication le 2027-01-27** — la plus proche est à **46 jours** |
| notes d'analystes | `ticker_analyst_actions("MPWR", months=1)` | **0 ligne dans la fenêtre**, pour **253 lignes disponibles** depuis 2012-02-10 |
| agenda macro | `macro_calendar(days=2)` | **`releases: []`**, 36 lignes FRED lues sur 36, `truncated: false` |
| secteurs | `markets_sector_performance` | **11 servis sur 11**, `as_of` = **2026-12-11** |

Et la cause des deux premiers vides n'est pas la même que celle du troisième :
le 2026-12-12 est un **samedi**, la dernière séance complète est le **vendredi
2026-12-11**, et l'horizon « séance » des secteurs compare le **jeudi 10** au
vendredi 11.

**Conséquence tranchée ici : la note du matin n'est PAS un fil d'actualités.**
C'est le **relevé de la dernière séance complète**, plus ce qui vient. Servie
comme un fil, elle serait vide la plupart des matins sur une liste de sept
titres, et un écran vide se lit comme un écran cassé.

## 3. Le vide a deux causes, et les confondre est le défaut à éviter

C'est le critère **C3**, et c'est ce qui fait la valeur du lot. `rows_in_window:
0` avec `rows_available: 253` dit **« il ne s'est rien passé »**. La même liste
vide sans ce compte dirait **« on ne sait pas »**. Deux étiquettes, jamais
mélangées :

- `nothing_in_window` — la source a répondu, la fenêtre est vide. C'est un
  FAIT : aucune note de courtier sur MPWR depuis le 2026-11-12.
- `source_unavailable` — la source est muette. Rappeler plus tard peut servir.

Aucun bloc ne sort une liste vide nue. C'est la doctrine `null ≠ 0` du dépôt,
appliquée à un compte de lignes au lieu d'un montant.

## 4. Une note n'est pas UNE séance, contrairement à une courbe

Le dépôt impose « une courbe est UNE séance » (`/macro/us/curve`,
`/macro/eu/curve`). **Une note du matin ne peut pas tenir cette règle**, et le
mesurer avant de coder évite de la servir à `null` tous les jours :

- les secteurs portent `as_of: 2026-12-11`, séance actions ;
- le change ferme **du vendredi 17:00 au dimanche 17:00 à New York** et
  `markets_forex` écarte déjà une cotation de week-end
  (`change_unavailable_reason: "weekend_quote_discarded"`) — sa dernière ligne
  n'est donc pas celle des actions ;
- l'agenda macro porte des dates À VENIR, pas une séance.

Donc : **l'ancre de la note est la séance ACTIONS** (le bloc secteurs), chaque
bloc porte **sa propre** séance, et un drapeau dit si elle coïncide avec
l'ancre. `sessions_distinct` liste les dates réellement présentes. Forcer une
ancre unique rendrait la note nulle ; la taire ferait lire deux dates comme une
seule.

## 5. Le budget — et pourquoi la note APPELLE les routes au lieu de les recopier

Coûts relevés dans les descriptions d'outils, elles-mêmes mesurées en
production :

| panneau | à froid | à chaud |
|---|---:|---:|
| `watchlist_calendar` (3 à 8 titres) | 1,57 à 1,90 s | 0,16 à 0,46 s |
| `markets_sector_performance` | 11 séries en parallèle **+ 11 secteurs Yahoo en SÉQUENCE** (D22-0 : à froid, onze lectures simultanées rendent 1 à 9 secteurs sur 11, Yahoo répondant 401) | cache 24 h |
| `macro_calendar` | 36 lignes FRED, 3 pages au plus | cache 12 h |
| `ticker_analyst_actions` | brut complet caché 6 h, fenêtre appliquée **après** le cache | 0,3 s |

Deux décisions en découlent :

1. **La note appelle les fonctions de route des panneaux, jamais une recopie de
   leur logique.** C'est le même arbitrage que `earnings_routes.py`, partagé
   entre la fiche titre et le panneau calendrier « pour que le panneau voie
   exactement ce que la fiche sert ». Une recopie ferait diverger la note des
   écrans sans qu'aucun test ne casse. Et ce n'est **pas** le relais
   `mcp_server.relay_get` : celui-là journalise chaque appel dans
   `mcp_call_log` et applique le plafond de 200 Ko — une composition interne
   polluerait le journal des appels de l'agent.
2. **Un panneau muet ne peut pas emporter la note.** Chaque appel est isolé :
   le bloc sort `served: false` avec sa raison, les autres vivent. C'est la
   dégradation gracieuse du dépôt, bloc par bloc au lieu de route par route.

Le coût à froid est la SOMME des panneaux non cachés, dominée par les onze
lectures séquentielles de Yahoo. Les caches en place (24 h, 12 h, 6 h) font
qu'un deuxième appel dans la même matinée est quasi gratuit — mais **le premier
appel de la journée n'est pas borné par construction**, d'où le critère D1 :
la note accepte un paramètre de blocs, et le front charge ce qu'il affiche.

## 6. Le seul trou, et il reste un trou

**Les révisions de prévisions données par les directions d'entreprise**
(« guidance »). Aucune de nos sources ne les publie proprement :
`ticker_analyst_estimates` sert le CONSENSUS DES ANALYSTES, pas la prévision de
l'émetteur, et `ticker_estimate_revisions` sert nos propres captures de ce
consensus. Les deux répondraient à côté de la question.

La case reste donc **absente du payload**, et le trou est nommé ici. Servir le
consensus sous le nom de « prévision de la direction » serait exactement la
provenance fausse que le dépôt proscrit : « un taux revenait juste, sa
provenance revenait fausse — et une provenance fausse ne se remarque pas,
contrairement à une absente ».

## 7. Ce que la note ne sert pas, et pourquoi

- **Aucun avis, aucun classement, aucun « à surveiller ».** Critère C4. Le
  gabarit repris dit l'inverse — « Be opinionated — morning notes that just
  summarize news without a view are useless » (`morning-note`,
  `anthropics/financial-services`, 3 091 octets) — et cette ligne **ne passe
  pas** : elle produirait un verdict d'achat dans un terminal qui n'en sert
  aucun.
- **Aucun titre mis en avant.** Les lignes sortent dans l'ordre de la liste
  suivie, jamais trié par variation : un tri par amplitude EST un avis.
- **Aucune prose générée.** La note est un objet de données. La phrase qui la
  résume, si elle existe un jour, se fabrique à l'écran et porte sa méthode.

## 8. Attribution

Ordre de lecture inspiré de `anthropics/financial-services`, licence
**Apache-2.0**, vérifiée par `gh api` le 2026-12-12 (`.license.spdx_id`).
Aucune ligne de code reprise : seul le plan de lecture l'est, et la colonne
d'opinion est retirée.
