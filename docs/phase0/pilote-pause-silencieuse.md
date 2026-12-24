# Le pilote s'est arrêté quatre jours sans que personne le sache

**Incident mesuré le 2026-12-25.** Rapport écrit APRÈS coup : c'est une
autopsie, pas une mesure préparée. Les critères ne pouvaient pas être figés
d'avance puisque l'incident était déjà clos quand il a été découvert — et
c'est précisément le problème qu'il décrit.

## Les faits, dans l'ordre

| quand | quoi |
|---|---|
| **21/12 12:08** | dernière fusion dans `main` (`65c132f1`, R89-1 / `#1321`) |
| 21/12 13:21 | `OSError: [Errno 28] No space left on device` dans `etat.sauver` |
| 21/12 13:21 | `WARNING fil Telegram : [Errno 28]` |
| 21/12 13:22 | `WARNING étape fusion` et `contrôle des services cron`, même erreur |
| 21/12 13:58 → 14:29 | cinq `tour : echec` consécutifs |
| **21/12 14:29** | le moteur **pose lui-même** le fichier `PAUSE` |
| 21/12 14:34 → **25/12 00:45** | `tour : pause`, toutes les cinq minutes, **830 tours pour rien** |

**Le moteur a fait exactement ce qu'il devait faire.** `moteur.py:308` dit
« panne qui dure : on se tait et on s'arrête ». Ce n'est pas lui le défaut.

## Défaut 1 — la file de reprise ne survit pas à la panne qui la déclenche

`ba.py:62` porte une intention explicite et juste :

```python
mid = None if notif.est_calme(self.horloge()) else self._envoyer(texte)
if mid is None:  # nuit ou panne : on garde pour plus tard, rien ne se perd
    self.etat.file_sortante.append(texte)
...
self.sauver()
```

**C'est `self.sauver()` qui a levé l'`OSError`.** L'enchaînement est le
suivant, et il est vicieux :

1. l'envoi Telegram échoue ;
2. le message est ajouté à `file_sortante` — **en mémoire** ;
3. `sauver()` lève, donc la file **n'est jamais écrite** ;
4. l'exception remonte jusqu'à `main`, qui journalise « tour en erreur ».

La garantie « rien ne se perd » ne vaut donc que **tant que le disque
accepte d'écrire**. Quand la panne EST le disque, elle est nulle.

**Et le message perdu est le pire de tous.** `moteur.py:310` émet
*« Encore 3 réveils ratés — je me mets en PAUSE. Supprime le fichier PAUSE
pour reprendre. »* C'est le **seul** message dont la perte soit définitive,
parce que la pause ne se lève que **par une main humaine**. Tous les autres
seraient réémis au tour suivant.

**Vérifié dans l'état du pilote** : `file_sortante: []`,
`echecs_consecutifs: 0`. L'alerte n'est ni en attente, ni perdue en route :
**elle n'existe plus.**

### Ce que l'écriture atomique ne protège pas

`etat.sauver` est déjà **correctement atomique** — fichier `.tmp`, `flush`,
`os.fsync`, puis `os.replace`. Ce n'est pas une faiblesse, c'est la bonne
façon de faire. Mais elle exige d'écrire **une seconde copie entière** avant
de remplacer : disque plein, elle échoue là où une écriture en place aurait
peut-être réussi. **La robustesse à la coupure se paie en espace libre**, et
ce compromis n'était écrit nulle part.

## Défaut 2 — rien ne surveille le disque

Le pilote surveille `HEALTH_URL`, les services cron, le quota, les réveils.
**Il ne surveille pas le disque sous ses propres pieds.** Mesuré :
`shutil` n'est importé que pour `shutil.which("railway")`
(`services.py:144`) ; **`disk_usage` n'apparaît nulle part.**

Un seuil aurait transformé une panne muette de quatre jours en un message
d'avertissement envoyé **pendant qu'il restait de la place pour l'envoyer**.
C'est là tout l'intérêt : le seul moment où l'on peut prévenir d'un disque
plein, c'est **avant** qu'il le soit.

## Ce qu'on ne sait pas, et qu'on n'invente pas

**Ce qui a rempli le disque n'est pas établi.** Au 25/12 il reste 45 Go
libres sur 237 (82 % occupés) : la saturation s'est résorbée seule entre le
21 et le 25. Faute de relevé horodaté de l'espace libre — défaut 2 — la
cause ne peut qu'être supposée, et elle ne sera donc **pas nommée ici**.
C'est une conséquence directe de l'absence de mesure, et un argument de plus
pour la poser.

## Coût

**Quatre jours.** Au 25/12 : 23 lots `PRÊT` et la PR `#1322` — les douze
dettes de l'audit sécurité — attendent un moteur à l'arrêt. Le fichier
`docs/etat-chantiers.json`, la vue du téléphone, date du 21/12 12:08 : elle
n'a pas menti, **elle a simplement cessé de bouger**, et rien ne distingue
un terminal au repos d'un terminal en panne.
