# Le pilote s'est arrêté quatre jours, et il ne l'a dit qu'une fois

**Incident mesuré le 2026-12-25.** Autopsie écrite APRÈS coup : les critères
ne pouvaient pas être figés d'avance puisque l'incident était clos quand il a
été découvert.

> **Ce document a été corrigé le jour même de sa rédaction.** Sa première
> version affirmait que l'alerte de pause avait été *perdue*. **C'était faux,
> et la mesure qui le prouve est plus bas.** La conclusion avait été écrite
> avant d'avoir vérifié qui vide la file sortante et si un envoi avait
> seulement échoué. Le défaut réel, trouvé en corrigeant, est pire et plus
> simple. La version fautive est conservée dans l'historique git du lot.

## Les faits

| quand | quoi |
|---|---|
| **21/12 12:08** | dernière fusion dans `main` (`65c132f1`, `#1321`) |
| 21/12 13:21 | `OSError: [Errno 28] No space left on device` dans `etat.sauver` |
| 21/12 13:58 → 14:29 | cinq `tour : echec` |
| **21/12 14:29:52** | le moteur pose **lui-même** `PAUSE` et émet son message |
| 22/12 22:54 | le disque est **encore** plein (`fil Telegram : [Errno 28]`) |
| 22/12 23:23 | `VirtualAlloc of 16384 bytes failed with errno=1455` |
| → **25/12 00:45** | `tour : pause`, **830 tours, zéro message** |

**Le moteur a fait exactement ce qu'il devait faire** (`moteur.py:308` :
« panne qui dure : on se tait et on s'arrête »). Ce n'est pas lui le défaut.

## LE défaut — la pause est annoncée une fois, puis plus jamais

La branche de pause de `un_tour` fait **trois lignes** :

```python
def un_tour(self) -> str:
    if self.pause_existe():
        self.dormir(ATTENTE)
        return "pause"
```

**Aucune émission. Aucun rappel. Jamais.** Mesuré : 830 tours entre le 21/12
14:34 et le 25/12 00:45, et pas un seul message.

Or la pause est le seul état du pilote **qu'aucun code ne peut lever** : il
faut une main humaine pour supprimer le fichier. Un état qui ne se termine
que par une intervention extérieure est signalé par **un message unique**,
dans un fil Telegram qui en porte plus de cent cinquante par jour actif. Au
réveil suivant, ce message est hors de l'écran.

**C'est la cause des quatre jours, et elle est entièrement dans cette
asymétrie** : plus la pause dure, moins il y a de raisons d'y penser, et le
pilote ne redit rien. La règle devrait être l'inverse — **une attente qui
exige un humain se rappelle tant qu'elle dure.**

## Ce qui était faux, et comment on le sait

La première version accusait `ba.py:62` d'avoir perdu l'alerte :

```python
if mid is None:  # nuit ou panne : on garde pour plus tard, rien ne se perd
    self.etat.file_sortante.append(texte)
...
self.sauver()
```

Le raisonnement était : l'envoi échoue, le message part en mémoire,
`sauver()` lève sur le disque plein, la file n'est jamais écrite. Et `l'état
montre `file_sortante: []`, donc l'alerte a disparu.

**Trois mesures le démentent :**

1. **Le dernier `envoi Telegram impossible` du journal date du 2026-12-16.**
   C'est `_envoyer` qui écrit cette ligne quand l'envoi échoue. Entre le
   16/12 et le 25/12, **aucun envoi n'a échoué**. Donc à 14:29:52 l'envoi a
   réussi, `mid` n'était pas `None`, et **le message n'est jamais entré dans
   la file.**
2. **14:29 n'est pas dans la plage calme** (`CALME` = 23:00 → 07:00), donc
   `emettre` a bien tenté l'envoi au lieu de mettre de côté.
3. **`vider_file` est appelée par `_boucle_telegram`** (`moteur.py:353`), un
   fil **séparé qui n'est pas soumis au contrôle de pause** — `un_tour` sort
   sur `pause_existe()`, le fil Telegram continue de tourner. Une file vide
   **n'est donc pas une preuve de perte** ; c'est l'inverse qui est probable.

**Daoudi a reçu le message de pause le 21/12 à 14:29.** Ce qu'il n'a plus
jamais reçu, c'est un rappel.

### Le défaut d'écriture reste réel, mais LATENT

Le mécanisme décrit plus haut existe bel et bien dans le code : si l'envoi
échoue **et** que `sauver()` lève, la file reste en mémoire, l'exception
remonte à `main`, et au redémarrage suivant le message est perdu. La
garantie « rien ne se perd » ne vaut que tant que le disque accepte
d'écrire. **Mais ce chemin n'a pas été emprunté ici**, et il ne faut pas
l'inscrire comme s'il l'avait été. Il est inscrit pour ce qu'il est : un
défaut latent, non déclenché, à corriger sans urgence.

À noter, et ce n'est pas un reproche : `etat.sauver` est **déjà correctement
atomique** (`.tmp`, `flush`, `fsync`, `os.replace`). Mais une écriture
atomique exige **une seconde copie entière** avant de remplacer : **la
robustesse à la coupure se paie en espace libre**, compromis écrit nulle
part.

## Second défaut — rien ne surveille le disque

Le pilote surveille `HEALTH_URL`, les services cron, le quota et ses
réveils. **Pas son disque.** Mesuré : `shutil` n'est importé que pour
`shutil.which("railway")` (`services.py:144`) ; **`disk_usage` n'apparaît
nulle part.**

Un seuil aurait averti **pendant qu'il restait de la place pour envoyer
l'avertissement** — le seul moment où l'on peut prévenir d'un disque plein,
c'est avant qu'il le soit.

## Ce qu'on n'invente pas

**Ce qui a rempli le disque n'est pas établi**, et ne le sera pas : faute de
relevé horodaté — le défaut ci-dessus — il n'y a rien à relire. Au 25/12 :
45 Go libres sur 237 (82 %).

Deux faits mesurés élargissent cependant le tableau, et **aucun des deux
n'est expliqué** : le disque était **encore plein le 22/12 à 22:54**, et le
22/12 à 23:23 le journal porte `VirtualAlloc of 16384 bytes failed with
errno=1455` — une saturation de **mémoire**, pas de disque. Le poste a donc
connu une pénurie de ressources plus large que le seul disque, sur plusieurs
jours. **Ce lot ne prétend pas la diagnostiquer.**

## Coût

**23 lots `PRÊT` et la PR `#1322`** — les douze dettes de l'audit sécurité —
attendent un moteur à l'arrêt. `docs/etat-chantiers.json`, la vue du
téléphone, date du 21/12 12:08 : **elle n'a pas menti, elle a cessé de
bouger**, et rien ne distingue un terminal au repos d'un terminal en panne.
