# P21 — IEX HIST : mesure de la source

Mesuré le **15/12/2026**. Toutes les lignes ci-dessous sont des relevés `curl` faits ce jour.
**Aucun fichier de données n'a été téléchargé** : uniquement des `curl -sSI` (en-têtes) et des GET de pages HTML, toutes < 250 Ko.

---

## 1. Les fichiers sont-ils téléchargeables aujourd'hui ?

**Non. La piste prioritaire est morte.**

| URL | HTTP | Octets reçus | `content-type` | Contenu |
|---|---|---|---|---|
| `https://iextrading.com/api/1.0/hist` | **403** | 146 | `text/html` | page nginx « 403 Forbidden » |
| `https://iextrading.com/api/1.0/hist/` | **403** | 146 | `text/html` | idem |
| `https://api.iextrading.com/1.0/hist` | **403** | 146 | `text/html` | idem |
| `https://api.iextrading.com/1.0/hist?date=20250602` | **403** | 146 | `text/html` | idem |
| `https://storage.googleapis.com/iex/data/feeds/20250602/20250602_IEXTP1_DEEP1.0.pcap.gz` (ancien bucket) | **403** | — (`Content-Length: 410`) | `application/xml` | erreur GCS, plus d'accès anonyme |
| `https://iextrading.com/trading/market-data/` | 200 | 70 118 | `text/html` | la page HIST, voir ci-dessous |
| `https://iextrading.com/build/site/trading-market-data.js` | 200 | 65 908 | `application/javascript` | appelle encore `/api/1.0/hist` → 403 |
| `https://www.iex.io/products/market-data-connectivity` | 200 | 154 049 | `text/html; charset=utf-8` | tableau des flux actuels |

**Rappel de la règle du projet : un 200 ne prouve rien — et ici même le 200 est contre nous.**
Les deux 200 qui comptent servent des pages qui *disent* que la donnée n'est pas téléchargeable.

### Ce que dit la page HIST elle-même

`https://iextrading.com/trading/market-data/` (section « HIST Download », texte extrait du HTML) :

> « **Historical PCAP data is not currently available for direct download.** For questions, please contact Market Operations marketops@iextrading.com. »

Le tableau de téléchargement est **toujours dans le HTML mais mis en commentaire** : les en-têtes `Date / Feed / Version / Protocol / Size` sont suivis immédiatement d'un `-->`. La page a été vidée, pas refaite.
Et le bundle JS de cette même page appelle encore `/api/1.0/hist`, qui répond 403 : la source est coupée en amont, ce n'est pas un simple problème d'affichage.

### Ce que dit la page produits actuelle (relevé du 15/12/2026)

`https://www.iex.io/products/market-data-connectivity` — tableau « Real-time and Historical Data Feeds » :

| Flux | Actif | Profondeur | Timing | Frais |
|---|---|---|---|---|
| Equities TOPS | actions | top of book | temps réel | **Fee-liable** |
| Equities DEEP | actions | aggregated (profondeur par niveau de prix) | temps réel | **Fee-liable** |
| Equities DEEP+ | actions | order-by-order | temps réel | **Fee-liable** |
| Options TOPS / Options DEEP | options | top / order-by-order | temps réel | Fee (gratuit jusqu'au 31/12/2026, −50 % jan→mars 2027) |
| **Options HIST** | options | as captured | T+1 | **« Coming soon » — « Free historical data downloads from IEX options available on a T+1 basis »** (spec : « Coming soon ») |

**Il n'y a plus de ligne HIST actions.** Le seul HIST gratuit annoncé porte sur les **options**, et il n'existe pas encore.
Détail qui compte pour les lecteurs : la colonne Specs des flux options indique **« Options Common Transport Protocol »**, pas IEX-TP. Un parseur IEX-TP/DEEP 1.0 ne lira donc pas les futurs pcap options sans réécriture.

### La promesse d'origine (pour montrer d'où vient le constat de l'artefact)

`https://iextrading.com/trading/alerts/2017/014/` — alerte de lancement de HIST, mai 2017 :

> « HIST is a FREE market data offering from the Exchange. »
> « offers DEEP and TOPS data for download from the IEX website on a **T+1 basis, remaining for the trailing twelve months**. »
> « **No registration is required.** »

C'était exact en 2017. **Ce n'est plus exact en décembre 2026.** L'artefact P21 décrit une offre qui a existé puis a été retirée.
À noter : les pages tierces et les résultats de recherche web continuent de décrire HIST comme gratuit et disponible — c'est de la documentation périmée. Seule la mesure directe tranche.

---

## 2. Profondeur d'archive réelle

**Zéro fichier listé. Ni date la plus ancienne, ni date la plus récente.**
Le listing officiel (`/api/1.0/hist`) répond 403 et le tableau de la page est commenté. Il n'existe aujourd'hui **aucun inventaire public** de l'archive HIST actions.
Les « douze mois glissants » sont une annonce de 2017, pas un relevé de 2026.

---

## 3. Taille par séance

**Non mesuré — non mesurable.** Aucun `Content-Length` d'un fichier DEEP n'a pu être lu : toutes les URL de fichiers répondent 403.
Conformément à la règle du projet, je n'écris donc **aucun chiffre de taille comme mesure**.

Seul ordre de grandeur disponible, **de tierce partie et non vérifié** : VargaLABS, auteur d'un outil de téléchargement en Rust (`https://vargalabs.github.io/iex-download/`, HTTP 200, 30 947 octets, `text/html`), écrit sur sa page :

> « Don't try to pull the entire dataset in one go (**we're talking 13+ TB and counting**). »

pour l'archive complète TOPS + DEEP + DEEP+ depuis 2016, soit ~2 300 séances. Cela place l'ordre de grandeur à **plusieurs gigaoctets par séance tous flux confondus**. C'est cohérent avec la limite annoncée dans l'artefact, mais ce n'est **pas une mesure** : c'est une affirmation d'un tiers que je n'ai pas pu recouper, puisque les fichiers sont injoignables.

**Ce que ça impliquerait si les fichiers revenaient** : le projet a déjà écarté GDELT pour ~538 Mo par jour. Une séance DEEP de plusieurs Go, c'est **un ordre de grandeur au-dessus du seuil déjà jugé rédhibitoire**, sur un back Railway dont le disque et la bande passante sont facturés. Même en ne gardant qu'un titre après filtrage, il faut faire transiter et décompresser la séance entière, parce que le pcap n'est pas indexé par symbole : le coût réseau est payé avant le filtrage, pas après.

---

## 4. Conditions d'usage

### IEX Historical Data Terms of Use — `https://www.iex.io/legal/hist-data-terms`
HTTP 200, 84 745 octets, `text/html; charset=utf-8`, mention « © 2026 IEX Group, Inc. » (document à jour).

> **01** « If you distribute, sell, lease, furnish, or otherwise permit or provide access to Investors' Exchange LLC ("IEX") historical data, you must cite IEX as the source with the following text and link: "Data provided for free by IEX. By accessing or using IEX Historical Data, you agree to the IEX Historical Data Terms of Use." »

> **03** « As between IEX and you, IEX has the exclusive proprietary rights in and to the IEX historical data. »

> **08 / 10** « such securities information **does not reflect trading activity on markets other than IEX**, and is **intended to provide you with a reference point only, rather than as a basis for making trading decisions**. »

**La redistribution n'est pas interdite : elle est conditionnée à une attribution au texte imposé.** C'est une condition tenable.
Et la clause 08/10 dit exactement, avec les mots d'IEX, ce que l'artefact P21 posait déjà : c'est un point de repère, pas une base de décision.

### Terms of Use du site — `https://www.iex.io/legal/terms`
HTTP 200, 15 125 caractères de texte extrait.

> « The Content is for Customer's **personal use**, and IEX is not soliciting any action based upon its provision. »
> « Using, copying, downloading, reformatting or storing any portion of the Website for **other than personal, noncommercial use**, unless such use constitutes "fair use" … without the prior written consent of IEX … » (prohibé)

**Verdict conditions** : pour un terminal personnel non commercial, les conditions **ne ferment pas la porte A**. Aucune détection de robot rencontrée, aucun compte, aucune clé, aucune carte.
**La porte A est fermée par un fait plus bête : il n'y a plus de fichier.**

---

## 5. Grille P0 appliquée à la source IEX HIST (actions)

- **Porte A — Accès : FERMÉE.** Pas par les conditions, pas par une carte, pas par un robot-check : par l'absence de donnée. 403 sur le listing, 403 sur le bucket, et la page officielle qui écrit « not currently available for direct download ». Le seul chemin restant est un e-mail à `marketops@iextrading.com`, c'est-à-dire une négociation, pas une source.
- Portes B et C : **non notées.** Une porte fermée décide seule.
- **Note : aucune.** On ne note pas ce qu'une porte a fermé.

### La seule piste IEX encore vivante
**Options HIST**, annoncé gratuit en T+1 sur `https://www.iex.io/products/market-data-connectivity`, statut « Coming soon », spec « Coming soon ». À reprendre quand il ouvre — mais :
1. c'est de l'**options**, pas de l'action : ça ne remplit pas la case « carnet d'ordres sur un titre » du lot P21 ;
2. le transport annoncé est **Options Common Transport Protocol**, donc aucun des quatre lecteurs de la liste ne le lira sans réécriture ;
3. « Coming soon » sans date ni spec publiée ne se mesure pas.
