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
