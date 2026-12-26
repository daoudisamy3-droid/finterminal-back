# D258 — la file de reprise Telegram ne survivrait pas à un échec d'écriture

## Le constat, tel que la file le porte

`ba.py:62` garde le message quand l'envoi échoue — « rien ne se perd » — puis
appelle `self.sauver()`. **Si cette écriture lève**, la file reste en mémoire,
l'exception remonte à `main`, et au redémarrage suivant le message est perdu. La
garantie ne vaut que tant que le disque accepte d'écrire.

Et le constat porte déjà sa propre correction, faite le 2026-12-25 : **ce chemin
n'a PAS causé l'incident du 21/12**, contrairement à ce que la première version
du lot affirmait. Il est inscrit pour ce qu'il est — **un chemin jamais
emprunté**.

## Pourquoi il passe APRÈS D256 et D257, et pas avant

C'est l'ordre que l'autopsie a fixé : **un chemin jamais pris se corrige après
ceux qui l'ont été**. D256 (la pause muette) et D257 (le disque) ont été
mesurés *empruntés* — 553 tours de pause sans un mot, 126 « No space left on
device ». Celui-ci ne l'a jamais été, et le corriger en premier aurait été
travailler sur l'hypothèse plutôt que sur la trace.

## Les critères, posés avant toute lecture du code

- **C1 — le chemin est-il vraiment jamais emprunté ?** Le constat l'affirme sur
  un seul relevé (« le dernier `envoi Telegram impossible` date du
  2026-12-16 »). À réfuter sur **tout** le journal disponible, pas sur la
  dernière occurrence. S'il a été emprunté une seule fois, le lot change de
  priorité.
- **C2 — que se passe-t-il EXACTEMENT quand `sauver()` lève ?** À mesurer en le
  faisant lever pour de vrai, pas à déduire de la lecture. Trois choses à
  établir : ce que devient le message, ce que devient le fichier d'état, et où
  l'exception s'arrête.
- **C3 — le correctif ne doit pas aggraver le disque.** `etat.sauver` est
  atomique (`.tmp`, `fsync`, `os.replace`), **donc il écrit une seconde copie
  entière**. D257 a mesuré 40,6 Gio libres et −2,95 Gio/jour : un correctif qui
  multiplierait les écritures se mesure avant d'être retenu. **Si le coût en
  espace dépasse ce que D257 juge tolérable, c'est le correctif qu'on revoit.**
- **C4 — le correctif doit être ÉPROUVÉ, pas seulement écrit.** Un chemin jamais
  emprunté en production ne sera pas davantage emprunté après correction : la
  seule preuve possible est un test qui **force** l'échec d'écriture. Sans ce
  test, le lot ne vaut rien — il remplacerait un chemin latent non testé par un
  autre chemin latent non testé.

## Ce que ce lot ne fera pas

- **Il ne rendra pas le pilote capable d'écrire sur un disque plein.** C'est
  impossible, et le prétendre serait pire que le défaut. L'objectif est que la
  perte soit **bornée et dite**, pas qu'elle soit évitée.
- **Il ne touchera pas à la stratégie d'écriture atomique d'`etat.sauver`**, qui
  est juste. Le compromis « robustesse contre espace libre » sera **écrit**,
  puisque le constat relève qu'il ne l'est nulle part.

## C1 — le constat est RÉFUTÉ : le chemin a été emprunté, et 66 fois

Relevé sur **42 jours** de `logs/moteur.log` (2026-11-15 → 2026-12-26), et non
sur la dernière occurrence comme le faisait le constat.

| ce qu'on cherchait | mesure |
|---|---:|
| la branche qui met le message en file (`envoi Telegram impossible`) | **11 fois** |
| **`sauver()` qui lève** | **66 fois** |
| tracebacks du journal | **66**, tous `OSError: [Errno 28] No space left on device` |
| frame la plus profonde de ces 66 tracebacks | **`sauver`**, 66 sur 66 |
| exception remontée jusqu'à `main` | **ZÉRO** — attrapée un étage plus haut, `ERROR tour en erreur` |
| jours portant À LA FOIS un échec d'envoi et un disque plein | **AUCUN** |

**Les deux moitiés du constat tombent.** « Un chemin de code jamais emprunté » :
il l'a été 66 fois. « L'exception remonte à `main` » : elle est attrapée, et le
pilote n'a pas planté une seule fois pour cette cause — 18 démarrages sur la
période, aucun imputable à celle-ci.

Ce qui est vrai, et c'est tout ce qui reste du constat : la coïncidence n'est
jamais arrivée. Les 11 échecs d'envoi sont des 16, 20 et 22 novembre, 6 et 16
décembre ; les 337 lignes de disque plein des 20, 21 et 22 décembre.
**Aucune intersection.** Le message en file n'a donc jamais été perdu — mais la
garantie « rien ne se perd » reposait sur cette chance-là, et sur rien d'autre.

## C2 — ce que devient le message, mesuré et non déduit

| question | réponse mesurée |
|---|---|
| le fichier d'état est-il corrompu ? | **non** — `etat.sauver` écrit dans un `.tmp`, `flush`, `fsync`, puis `os.replace`. L'échec laisse l'exemplaire précédent intact. Le constat avait raison sur ce point. |
| le message est-il perdu ? | **seulement si le processus s'arrête ensuite**. Il reste en mémoire, la file n'est pas persistée. |
| où s'arrête l'exception ? | au gestionnaire de tour, journalisée avec sa trace. **Pas dans `main`.** |

## C3 — le coût, et il renverse la lecture du défaut

L'état mesuré : **12 910 octets**, 21 clés, dominé par `refs_annoncees`
(7 690 o, 59,6 %) et `messages_vers_ticket` (1 434 o, 11,1 %). `file_sortante`
pèse **2 octets** aujourd'hui (une liste vide).

> Une sauvegarde atomique demande donc **25 820 octets libres pour persister
> 2 octets de file** — l'état, plus sa copie `.tmp`.

Et comme `emettre` appelle `sauver()` à chaque message, le coût d'une file qui
se remplit est **quadratique** :

| messages en file | état final | **écrit sur la période** | pour persister |
|---:|---:|---:|---:|
| 18 | 61 Kio | **1,3 Mio** | 47,5 Kio |
| 40 | 121 Kio | **5,2 Mio** | 105,5 Kio |
| 104 | 294 Kio | **30,7 Mio** | 274,2 Kio |

**La file qui existe pour survivre à une panne d'écriture est donc ce qui fait
grossir le fichier dont l'écriture finit par échouer.** Le défaut n'est pas
seulement que la file ne survit pas à un échec : c'est qu'elle y contribue.

### Et ici j'ai mesuré un régime qui n'existe pas

J'ai dimensionné le plafond sur « une nuit entière de messages » **avant de
vérifier que la nuit existait**. Elle n'existe pas : `config.CALME is None`
depuis le 2026-11-15, **choix explicite de Daoudi** — messages 24 h/24 — et le
commentaire de la constante conserve même la ligne qui rétablirait le silence.

Le régime réel, re-mesuré : la file n'est alimentée que par les **échecs
d'envoi**.

| séries d'échecs (écart ≤ 30 min) | 7 |
|---|---:|
| la plus longue | **3 messages** (2026-11-16, 17:48 → 17:55) |
| poids correspondant | **~8 Kio** |

**Le plafond n'a jamais été frôlé, et ne le sera pas dans ce régime.** Il reste,
et il est posé pour celui que `config.py` invite à rétablir en une ligne : les
18,5 messages par nuit en moyenne et 104 la pire sont le volume qui
**s'accumulerait** alors. C'est donc une **garde posée d'avance**, pas la
correction d'un débordement observé — et c'est assumé, parce que la ligne qui
rétablirait le silence de nuit ne porte, elle, aucun avertissement sur ce que la
file coûterait. Un test rejoue ce régime (`monkeypatch` sur `CALME`) plutôt que
de laisser ce chemin sans aucun test : ce serait reproduire, sur la correction,
le défaut que la correction traite.

## Le correctif, et pourquoi c'est celui-là

**1. Le journal d'abord, la file ensuite.** C'est le cœur du lot, et il tient en
une ligne. Pendant la fenêtre du 20 au 22/12, **le journal a accepté 337
écritures pendant que la sauvegarde atomique en échouait 66**. Un ajout coûte sa
propre taille, une fois ; l'écriture atomique demande deux copies entières. Le
journal est le seul support qui ait tenu quand l'autre a lâché, et c'est une
mesure, pas une intuition.

**2. Un plafond en octets, 64 Kio, et ce qui déborde part au journal en
entier.** En octets et non en nombre de messages, parce que c'est la taille qui
coûte. Les **plus anciens** sont écartés — Daoudi lit ce fil pour savoir où en
est le travail. Et la file n'est **jamais vidée** : un message seul plus gros que
le plafond reste, sinon `vider_file` ne tenterait plus rien et il n'aurait plus
aucune chance de partir.

## Ce que le lot ne fait pas, comme le protocole l'écrivait

- **Il ne rend pas le pilote capable d'écrire sur un disque plein.** Impossible,
  et le prétendre serait pire que le défaut.
- **L'exception de `sauver()` remonte encore, délibérément.** La masquer ferait
  croire que l'état a été sauvé. Elle est journalisée par le gestionnaire de
  tour, et elle l'a été 66 fois sans que le pilote s'arrête.
- **Il ne touche pas à l'écriture atomique**, qui est juste. Le compromis que le
  constat relevait comme écrit nulle part l'est maintenant, chiffré : **la
  robustesse à la coupure se paie en espace libre, à raison de deux copies
  entières par sauvegarde.**

## Ce qui reste, et c'est plus gros que ce lot

**`file_sortante` vit dans le gros fichier d'état, et c'est la vraie cause du
coût quadratique.** La sortir dans un fichier propre ramènerait le coût d'un
message mis en file de `2 × (12 910 + n × 2 700)` à `2 × (n × 2 700)`, et
surtout cesserait de réécrire 12,9 Kio d'état sans rapport à chaque message. Ce
n'est pas fait ici : c'est un **changement de schéma d'état sur un processus qui
tourne**, et il mérite son protocole. Inscrit en **D295**.

## Vérifications

| contrôle | résultat |
|---|---|
| suite du pilote | **203 passent**, dont 12 neufs |
| onze défis | **tous tombent** |
| défi 8, au premier tour | **0 échec** — il supprimait la phrase portant la mesure de la pire nuit, et le test cherchait les chiffres n'importe où dans le module, où le tableau de coût les reporte. Resserré sur la phrase. Même défaut, et même correction, que les tests de document de D289 et D290. |
