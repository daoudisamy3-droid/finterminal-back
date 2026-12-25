# D243 — une séance sans fixing BCE n'immobilise plus la ligne

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25, rejouables par `d243_mesure.py`.

## Le défaut

`entry_session` rend la première séance dont la clôture suit la proposition :
**la même séance à chaque passage**. Quand la BCE ne publie aucun taux ce
jour-là, `_fx_to_eur` rend `None`, la ligne reste `fx_rate_unavailable`, et le
passage du lendemain repose exactement la même question. La ligne attend donc
pour toujours. Même chose à la sortie, sans même un motif servi.

## Étape 1 — combien de séances sont concernées

Critères posés **avant** toute lecture : une séance est *bloquée* si une bourse
américaine a coté ce jour-là et qu'aucun taux de référence EUR/USD n'est publié.
Le calendrier américain est **mesuré** — les jours où une clôture existe dans la
série d'un titre liquide — et non tabulé : un férié oublié dans une table se
lirait comme une séance bloquée, et aucune table n'est à prolonger chaque année.

| 2015-01-01 → 2026-12-25 | |
|---|---:|
| séances américaines mesurées (SPY) | 3 013 |
| fixings BCE EUR/USD publiés | 3 068 |
| **séances bloquées** | **27** |
| part | **0,896 %** |
| fréquence | **~2,25 par an** |

### Trois causes, et l'hypothèse posée avant lecture se vérifie

L'hypothèse écrite avant de lire : *« les jours bloqués sont les fériés TARGET
qui ne sont pas fériés à New York — le 1er mai, le lundi de Pâques, le
26 décembre — et rien d'autre »*.

| cause | cas |
|---|---:|
| lundi de Pâques | **12** |
| 1er mai | **9** |
| 26 décembre | **6** |
| autre | **0** |

Les douze « autres » du premier relevé étaient tous des lundis de fin mars ou
d'avril : c'est Pâques, que la table de fériés de nommage ne portait pas parce
que c'est une fête mobile. Le Vendredi saint n'apparaît pas — New York est
fermé aussi.

### Le contre-contrôle, dans l'autre sens

**82 jours ouvrés portent un fixing sans qu'une clôture existe** : ce sont les
fériés américains. Là, c'est la **clôture** qui manque, pas le taux, et aucune
règle de change n'y peut rien.

### Le retard qu'impose la règle

| | |
|---|---:|
| rattrapage à **+1 jour civil** | 23 cas |
| rattrapage à **+3 jours civils** | 3 cas (férié un vendredi) |
| **maximum** | **3 jours** |
| médiane | 1 jour |

`FIXING_LOOKAHEAD_DAYS = 10` laisse donc **trois fois** le pire cas mesuré, pour
le coût d'**un** appel de plage par séance bloquée — deux fois par an.

## Étape 2 — la règle

**La première séance qui a LES DEUX, clôture et fixing.** Jamais de report du
taux de la veille : un euro converti au taux d'un autre jour est un chiffre faux
qui ressemble à un chiffre juste, et c'est déjà ce que `_fx_to_eur` refuse.

### Le report ne peut pas se faire le soir même, et ce n'est pas un défaut

La série servie un soir est bornée à la séance valorisée ce soir-là
(`parse_closes(..., until=session_date)`). Le 2026-05-04 **n'existe pas** dans la
série le 1er mai. La ligne attend donc **un passage**, puis se pose — ce qui est
exactement le retard de +3 jours mesuré sur ce cas, et non plus une attente sans
fin. Fabriquer la séance serait dater une entrée d'un jour dont aucune clôture
n'a été servie.

## LE DISCRIMINANT ÉCRIT POUR CE LOT ÉTAIT DU CODE MORT

C'est le point le plus instructif, et il a été trouvé par un défi.

La moitié du lot semblait être de distinguer « ce jour n'a pas de fixing » de
« la BCE ne répond pas » : `get_reference_rates` rend `None` dans les deux cas,
et avancer la séance sur une panne poserait l'entrée bien plus loin que sa vraie
séance, en silence. Le discriminant écrit était : **une absence est acquise
quand un jour postérieur porte un fixing**.

**Le supprimer ne faisait tomber aucun test.** La relecture a dit pourquoi : la
fenêtre commence à `day`, dont on sait déjà qu'il n'a pas de fixing ; elle ne
peut donc contenir que des jours **postérieurs**, et elle est vide exactement
quand aucun postérieur n'est publié — cas où la boucle ne trouve rien de toute
façon. Du code mort sous un commentaire rassurant, ce qui est pire que pas de
code du tout.

**La garde qui tient vraiment est structurelle** : on ne se déplace que sur une
séance **dont le fixing a été LU**, jamais sur la séance suivante au prétexte
qu'elle suit. Une BCE muette rend une fenêtre vide, donc aucune séance ne
qualifie, donc on attend. Deux tests la verrouillent, dont un où la BCE sert la
fenêtre mais pas la séance de repli : la ligne attend, bien que cette séance
existe et suive le trou.

## Ce qui n'est PAS fait, et pourquoi

**La jambe de sortie ne sert toujours aucun motif d'attente.** `pending_reason`
est gardé par `entry_price IS NULL` et ne peut pas en porter un second ; servir
ce motif demande une colonne, donc un `ALTER TABLE` sur une table peuplée — ce
que le dépôt ne sait pas faire sans Alembic, et qui demande un go. Inscrit à
part. Ce qui est corrigé ici est l'immobilisation elle-même, identique aux deux
jambes.

## Vérification

| contrôle | résultat |
|---|---:|
| `tests/test_d243_seance_sans_fixing.py` | **16 tests** |
| périmètre large, `-m "not network"` | **2 034 passés, 13 ignorés, 0 échec** |

### Huit défis, tous tombent

| défi | tombés |
|---|---:|
| aucun rattrapage : on reste sur la séance bloquée | 6 |
| la séance de repli est prise **sans lire son fixing** | 3 |
| le report de la veille revient | 1 |
| la fenêtre est réduite à un jour | 6 |
| le report n'est plus compté dans le compte-rendu | 1 |
| la sortie perd son rattrapage | 1 |
| une ligne en euros passe par la lecture de plage | 28 |
| **contre-test** : toute entrée est reportée d'une séance | 28 |

Le deuxième défi est celui qui remplace le discriminant mort. Dans sa première
forme — « le discriminant saute » — **il tombait à zéro**, et c'est ce zéro qui a
fait relire le code et trouver que la branche ne pouvait pas s'exécuter.

**Troisième lot de suite où un défi tombe à zéro, et la cause change à chaque
fois** : en D239 c'était un scénario manquant, en D275 un branchement non
vérifié, ici **du code qui ne pouvait pas s'exécuter**. La question à poser
reste la même, et la réponse n'est jamais la même : *est-ce le test qui est
faible, le scénario qui manque, ou le code qui ne sert à rien ?*

## Scripts de mesure

- `d243_mesure.py` — les 27 séances, leurs causes, le retard, le contre-contrôle
- `d243_defis.py` — les huit défis
