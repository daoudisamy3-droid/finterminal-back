# P21 — Carnet d'ordres : DÉCISION

Arbitrage du 15/12/2026, sur mesure. Lot P21 de l'artefact « Parallèle », demande du 13/12/2026.

---

## La décision

**NON. On renonce à l'écran de carnet d'ordres. Le lot P21 est fermé, sans source de repli.**

Le chiffre qui porte la décision : **403**.
C'est le code HTTP que renvoie `https://iextrading.com/api/1.0/hist`, pour **146 octets** de `text/html` (une page d'erreur nginx) — le listing officiel de l'archive HIST d'IEX, celui-là même que la page de téléchargement d'IEX appelle encore dans son JavaScript. Le même 403 sur `api.iextrading.com`, le même 403 sur l'ancien bucket Google Storage. Et sur la page publique, en toutes lettres : *« Historical PCAP data is not currently available for direct download. »*

**La piste prioritaire n'est pas chère ni lourde : elle n'existe plus.**

---

## Pourquoi, en trois points mesurés

### 1. IEX HIST actions est fermé — porte A close, sans discussion

| Ce que l'artefact annonçait | Ce que la mesure dit (15/12/2026) |
|---|---|
| « téléchargeables le lendemain, sans compte ni clé » | `/api/1.0/hist` → **403, 146 octets, `text/html`**. Bucket GCS → **403, `application/xml`**. Page officielle : « not currently available for direct download ». |
| « douze mois glissants » | **Zéro fichier listé.** Ni date la plus ancienne, ni la plus récente : il n'existe plus aucun inventaire public. Les « douze mois » viennent de l'alerte de lancement de **2017**. |
| « fichiers de plusieurs gigaoctets » | **Non mesuré, non mesurable** : aucun `Content-Length` de séance DEEP n'est lisible, tout répond 403. |

La page produits actuelle d'IEX (`https://www.iex.io/products/market-data-connectivity`, HTTP 200, 154 049 octets) confirme le retrait par omission : **aucune ligne HIST actions**. Les trois flux actions — TOPS, DEEP, DEEP+ — y sont tous marqués **« Fee-liable »**. Le seul HIST gratuit encore annoncé est **« Options HIST — Coming soon — Free historical data downloads from IEX options available on a T+1 basis »** : des **options**, pas des actions, sans date, sans spec publiée, et sur un transport différent (« Options Common Transport Protocol », pas IEX-TP) qu'aucun des quatre lecteurs ne décoderait.

Ce n'est pas une question de conditions d'usage : celles-ci seraient tenables. Les *IEX Historical Data Terms of Use* (`https://www.iex.io/legal/hist-data-terms`, HTTP 200, 84 745 octets, © 2026) n'interdisent pas la reprise, elles imposent une attribution — clause 01, texte imposé : *« Data provided for free by IEX. By accessing or using IEX Historical Data, you agree to the IEX Historical Data Terms of Use. »* Et leur clause 10 dit, avec les mots d'IEX, exactement ce que l'artefact posait déjà : la donnée est *« intended to provide you with a reference point only, rather than as a basis for making trading decisions »*.

**La porte A est fermée par l'absence de fichier, pas par le contrat.** Le seul chemin restant est un e-mail à `marketops@iextrading.com` : une négociation commerciale, pas une source.

### 2. Aucune des deux autres pistes ne remplit la case

- **Alpaca, compte gratuit — porte A ouverte, porte B fermée.**
  La carte bancaire : **non exigée**. `https://docs.alpaca.markets/us/docs/paper-trading.md` : *« All you need to do is sign up with your email address »*, compte Paper Only ouvert mondialement, sans mention d'identité ni de carte. Le plan Basic est à 0 $ (`https://docs.alpaca.markets/docs/about-market-data-api`), limité aux données IEX (*« for equities only the IEX exchange »*), 30 symboles en WebSocket, 200 appels/min, historique *« limited to the latest 15 minutes »*.
  **Mais il ne sert pas de carnet.** Les canaux actions relevés sur `https://docs.alpaca.markets/docs/real-time-stock-pricing-data` sont : trades, quotes, bars, dailyBars, updatedBars, corrections, cancelErrors, lulds, statuses, imbalances. **Aucun canal `orderbook` pour les actions**, et le schéma `quote` ne porte **qu'un bid et qu'un ask**. C'est le haut de livre, soit exactement ce que le terminal sert déjà avec les cours. Zéro profondeur, zéro apport.

- **Databento — écarté d'avance par la règle du projet, non mesuré.**
  125 $ de crédits mais **carte bancaire exigée à l'inscription** : porte A fermée par la règle « rien de payant, aucune clé qui demande une carte ». Conformément à la consigne, je ne l'ai pas mesuré.

### 3. Les quatre lecteurs : tous écartés, et le langage en sortait déjà trois

| Dépôt | Langage | Licence | Dernier commit (branche principale) | Tests / CI | Verdict |
|---|---|---|---|---|---|
| `rob-blackbourn/iex_parser` | **Python** | Apache-2.0 | 2022-01-22 | aucun / aucune | **Note non totalisée** (coût réseau non mesuré) — 11/19 sur les critères mesurés → zone « s'inspirer ». Écarté : plus de source. |
| `rosskidson/IEX_pcap` *(nom corrigé)* | C++ | MIT | 2018-11-01 | 1 fichier / aucune | **Porte B fermée — langage.** S'inspirer au mieux. |
| `timpalpant/go-iex` | Go | **LGPL-3.0** | 2019-01-19 | oui / Travis (mort) | **Portes B et C fermées** — langage + copyleft. S'inspirer au mieux. |
| `WojciechZankowski/iextrading4j-hist` | Java | Apache-2.0 *(annonce exacte)* | 2022-01-04 | **88 tests / Actions + SonarCloud** | **Porte B fermée — langage.** S'inspirer au mieux. |

**L'artefact se trompait sur un nom : `iex-cppparser` n'existe pas sur GitHub.** `gh search repos "iex-cppparser"` ne renvoie qu'un dépôt tiers qui *cite* « cppparser lib » dans sa description ; `q=cppparser+in:name` ne renvoie que des parseurs de code C++ sans rapport avec IEX. Le lecteur C++ réel est `rosskidson/IEX_pcap`. À corriger — ou, plus simplement, à retirer, puisque la porte est fermée de toute façon.

**Et il faut le dire franchement, comme l'arbitrage 5 le demande : `rosskidson/IEX_pcap` (C++), `timpalpant/go-iex` (Go) et `iextrading4j-hist` (Java) n'entrent pas.** Le back est en Python. Ces trois-là existent pour gagner des microsecondes de décodage — une grandeur sans le moindre effet sur un portefeuille tenu 3 à 10 ans — et chacun ferait entrer un écosystème complet à maintenir dans l'image Railway : une toolchain C++, un binaire Go, ou une JVM. Le cas le plus dur à écrire est le Java : `iextrading4j-hist` a **88 fichiers de test**, de la couverture JaCoCo, une analyse SonarCloud et une CI programmée tous les jours — le meilleur dossier technique des quatre. **La qualité ne rouvre pas une porte que le langage a fermée.**

Note méthodologique : **aucun des quatre n'a de note totalisée**, parce que le critère « Coût réseau /1 » est **non mesuré** pour tous — les fichiers dont dépend ce coût sont injoignables. La règle P0 interdit de totaliser une note dont un critère n'est pas mesuré ; je ne l'ai donc fait pour aucun.

**GitDiagram : non obtenu pour les quatre dépôts.** `WebFetch` répond HTTP 404 ; `curl` répond HTTP 200 (51 à 52 Ko) mais la page ne contient que des marqueurs « Loading » — le diagramme est généré côté navigateur. La structure de chaque dépôt vient de l'ingest Gitingest à la place, et chaque fiche le dit.

---

## Réponses aux quatre questions posées

**Est-ce qu'on fait l'écran de carnet ?** Non.
**Avec quelle source ?** Aucune. IEX HIST est fermé, Alpaca ne sert que le haut de livre, Databento est hors règle.
**À quel retard ?** Sans objet.
**À quel coût de stockage par séance ?** **Non mesuré, et ce n'est pas la raison du refus.** Le refus ne vient pas d'un volume : il vient d'un 403. Si la source rouvrait un jour, le coût redeviendrait le critère décisif, et l'ordre de grandeur disponible — une affirmation tierce non vérifiée de VargaLABS, « 13+ TB and counting » pour l'archive complète depuis 2016, soit plusieurs Go par séance tous flux confondus — le placerait **un ordre de grandeur au-dessus des ~538 Mo/jour pour lesquels le projet a déjà écarté GDELT**. Avec un détail aggravant : le pcap n'étant pas indexé par symbole, il faut faire transiter et décompresser la séance entière **avant** de filtrer un titre. Le coût réseau se paie avant le filtrage, jamais après.

---

## Ce qu'on fait à la place

**Rien, et c'est volontaire.** Le constat de départ de l'artefact tenait déjà : sur un horizon de 3 à 10 ans, le carnet est un outil de compréhension du marché, pas une aide à la décision. IEX l'écrit désormais lui-même dans ses conditions (« a reference point only, rather than as a basis for making trading decisions »). On ne construit pas un écran à plusieurs gigaoctets par séance pour une donnée que son propre éditeur qualifie de point de repère.

**Trois choses à inscrire dans l'artefact, sans en faire un chantier :**

1. **Corriger le constat P21.** « IEX publie gratuitement chaque jour la profondeur complète de son carnet » était vrai en 2017 et est **faux depuis** : mesuré 403 le 15/12/2026, page officielle à l'appui. Les pages tierces et les résultats de recherche continuent de décrire l'offre d'origine — c'est de la documentation périmée, et c'est précisément le piège « une feuille n'est pas la ligne de la file » appliqué à une source externe.
2. **Corriger le nom `iex-cppparser`**, qui n'existe pas (→ `rosskidson/IEX_pcap`), ou le retirer.
3. **Poser un seul point de veille, sans travail associé** : « Options HIST » annoncé gratuit en T+1 sur `https://www.iex.io/products/market-data-connectivity`, statut « Coming soon ». À revérifier d'un `curl` quand on repassera par là. Réserve explicite : c'est de l'**options**, donc ça ne remplit pas la case P21 ; et son transport annoncé (Options Common Transport Protocol) n'est décodé par **aucun** des quatre lecteurs.

**Et si la case « carnet » devait un jour rouvrir**, le point de départ serait `rob-blackbourn/iex_parser` — Python, Apache-2.0, le bon message (`price_level_update` : côté, prix, taille, microseconde), un filtre par ticker. Avec ses trois dettes connues d'avance : `scapy` à embarquer sur un back qui n'a aucune raison de lire des paquets réseau, zéro test, zéro CI, et un dernier commit en janvier 2022.
