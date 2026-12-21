# R111 — les quatorze notions du tri : CRITÈRES, figés avant toute lecture

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. **Écrit et poussé le 2026-12-21 AVANT d'avoir téléchargé, ouvert ou
transcrit la moindre vidéo.** R112 a dû avouer l'ordre inverse ; ici l'ordre est
vérifiable dans l'historique du dépôt.

## Le périmètre, relevé avant de commencer

`veille.md` donne **dix-sept** liens pour les quatorze notions annoncées par
R102 — douze *reels* Instagram et cinq vidéos YouTube :

| | liens | ce que la file en attend |
|---|---|---|
| Instagram | IG-4, IG-5, IG-7, IG-8, IG-10, IG-11, IG-56, IG-65, IG-68, IG-82, IG-86, IG-90 | des notions : bêta instable, risque de base, surajustement, carnet d'ordres, *footprint* |
| YouTube | YT-1 à YT-4 (tutoriels **officiels** du terminal Bloomberg), YT-12 (présentation d'Anthropic) | ce qu'un terminal professionnel fait vraiment ; `PORT` recoupe l'attribution de Brinson |

## LES DEUX PORTES QUI PEUVENT TOUT ARRÊTER, écrites d'avance

1. **Aucun contournement d'accès, et ce lot y est exposé plus que les autres.**
   Si Instagram exige une connexion, des témoins de session, ou refuse notre
   client, **on s'arrête et on l'écrit**. Pas de compte, pas de témoins
   empruntés, pas d'en-tête maquillé pour passer un contrôle. Le tri avait déjà
   relevé que **quatre liens sont refusés par Instagram** et les avait comptés
   comme *inconnus* plutôt que comme écartés : c'est la bonne convention et
   elle est reprise ici.
2. **Rien de payant.** `claude-watch` transcrit par les sous-titres, et retombe
   sinon sur l'API Whisper — **qui exige une clé payante**. Donc : **une vidéo
   sans sous-titres n'est PAS transcrite**, le trou est compté, et il n'est
   jamais comblé par un appel payant. Un *reel* vertical sans sous-titres est
   le cas le plus probable du lot.

## Ce qu'une notion doit produire pour être dite « passée »

Trois éléments, et l'absence du troisième rend le lot inutile :

1. **ce que la vidéo affirme**, en une phrase, avec son horodatage ;
2. **si le terminal le sert déjà** — vérifié dans le code ou par un appel, pas
   de mémoire ;
3. **une décision** : retenue (et pour quel lot), écartée (et pourquoi), ou
   **déjà servie**.

## Les deux recoupements à faire, nommés avant de regarder

- **IG-86** est soupçonné d'être un **doublon de `ticker_implied_volatility`**,
  déjà servi. S'il l'est, la conclusion est « déjà servi » et non « à faire » —
  et c'est un résultat, pas un échec.
- **IG-68**, après R112 (`#1311`), ne pose plus qu'une question étroite :
  `ffn` fournit deux diagnostics de surajustement (PBO et Sharpe dégonflé),
  mais **aucun ne rebat l'ORDRE de transactions existantes**. La seule chose
  que cette vidéo peut encore apporter est **cette méthode-là**. Si elle décrit
  en réalité le PBO, la conclusion est « déjà couvert par `ffn` ».

## Critères de réussite, chiffrés d'avance

- **C1** — le nombre de liens réellement lisibles est **mesuré et publié**, y
  compris s'il vaut zéro. Un lot qui ne lirait rien reste un lot livré, à
  condition de dire pourquoi.
- **C2** — toute notion lue porte ses trois éléments ci-dessus. Une notion sans
  sa vérification dans le code est **non traitée**, pas « probablement déjà
  servie ».
- **C3** — aucune décision d'achat, aucun palmarès, aucun seuil présenté comme
  un verdict : ces vidéos sont des légendes de réseau social, et le terminal
  n'en sert aucune conclusion.
- **C4** — les tutoriels Bloomberg (YT-1 à YT-4) ne servent qu'à **lister des
  fonctions**, jamais à copier une interface ni un contenu sous droits. Le
  terminal n'imite pas Bloomberg, il mesure ce qu'un professionnel attend.
- **C5** — si une vidéo contredit une mesure déjà faite dans le dépôt, **c'est
  la mesure du dépôt qui gagne**, et la contradiction est écrite.

## Ce qui serait un échec de méthode

Conclure qu'une notion est « déjà servie » **sans l'avoir cherchée dans le
code**. C'est le défaut que le Parallèle a vu quatre fois en un mois — la
conclusion écrite avant la mesure — et ce lot y est particulièrement exposé,
puisque chaque notion ressemble à quelque chose que le terminal fait déjà.
