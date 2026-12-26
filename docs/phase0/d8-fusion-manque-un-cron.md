# D8 — une fusion peut faire manquer un passage de cron

## Pourquoi ce lot commence par un aveu

**J'ai annoncé ce défaut corrigé deux fois, à tort, le 2026-11-15**, et la file
le consigne : essai 1 (`["**", "!docs/**", "!**/*.md"]`) et essai 2 (motifs
positifs). Les deux ont été déclarés bons **avant** d'être mesurés, et les deux
ont redéployé les onze crons sur une PR qui ne touchait que `docs/`.

C'est le défaut que la fiche de ce dépôt nomme comme le mien : **la conclusion
écrite avant la mesure**. Ce protocole part donc avant toute lecture, et il
contient de quoi me contredire.

## Ce que la file sait déjà, et qu'il ne faut pas re-découvrir

| fait | date |
|---|---|
| `#201` fusionnée à 21:24:53, `b3_market_cap` attendu à 21:30, `expected_run_observed: false` | 2026-11-09 |
| `#206` fusionnée à 22:00:51 n'a PAS empêché le passage de 22:00 | 2026-11-09 |
| essai 1 : `#229`, que du `docs/`, a redéployé les onze crons | 2026-11-15 14:07:14 |
| essai 2 : motifs positifs, `#230`, que du `docs/` et `tests/`, idem | 2026-11-15 14:18:05 |
| `b3_market_cap` (21:30) et `discovery_market` (23:00) sans passage constaté | 2026-11-27 |
| les passages démarrent 1 à 5 min après leur minute et durent jusqu'à 6 min | 2026-11-26/28 |

Et surtout, le constat porte sa propre limite, écrite : **« journaux Railway non
lus »**. C'est de là que part ce lot.

## Les critères, posés avant toute lecture

- **C1 — le passage est-il VRAIMENT manqué ?** `expected_run_observed: false`
  vient de **notre propre sonde**, pas de Railway. Il faut le confronter aux
  journaux de déploiement de Railway, qui sont la source primaire. **Si Railway
  montre un passage que notre sonde a déclaré absent, c'est la SONDE qui est en
  cause et le défaut change entièrement de nature.**
- **C2 — la fusion est-elle la cause, ou une coïncidence d'heures ?** Le relevé
  du 27/11 le dit lui-même : « coïncidence d'heures ». À corréler sur plusieurs
  semaines, pas sur deux cas. **S'il existe des passages manqués SANS fusion
  proche, la fusion n'est pas la cause.**
- **C3 — où atterrit la valeur des Watch Paths ?** Lecture seule, par l'API, sur
  les 14 services de cron. L'hypothèse de la file — « le champ lu n'est pas celui
  que `serviceInstanceUpdate` écrit » — est à vérifier **sans rien écrire**.
- **C4 — la règle de fenêtre est-elle correctement bornée ?** Elle dit « dix
  minutes avant la minute, jusqu'à la fin du passage ». La durée réelle d'un
  passage doit être mesurée, par service, et la fenêtre en découler. Une règle
  qui se trompe de borne ne protège pas.

## Ce que ce lot NE fera PAS, et c'est une limite d'autorisation

- **Aucune écriture dans la configuration Railway.** Les deux essais du 15/11 ont
  écrit ; celui-ci ne le fera pas sans un « go » de Daoudi. La configuration
  d'hébergement est l'un des sept cas qui l'exigent.
- **Le pas suivant que la file nomme — poser les Watch Paths à la main dans
  l'écran Railway — n'est pas à ma portée** : c'est une action dans son compte.
  Ce lot prépare cette action en disant exactement quoi regarder après.
- **Il ne réécrira pas la règle de fenêtre sans l'avoir mesurée.** Elle est
  aujourd'hui la seule protection réelle ; la relâcher sur une intuition serait
  la troisième annonce à tort.
