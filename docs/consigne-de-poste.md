# La consigne de poste — décision

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la décision. Mesures : `docs/phase0/r105-ossature-consigne-poste.md`.

Lot **R105** (P8-3). Reprise du patron de deux dépôts **déjà mesurés et retenus**
le 2026-12-15 : `virattt/ai-hedge-fund` (18/20, MIT) et
`AI4Finance-Foundation/FinRobot` (17/20, Apache-2.0). **Le code n'a pas été
recopié.**

## Ce qui est livré

| fichier | rôle |
|---|---|
| `docs/postes/_ossature.md` | le gabarit : cinq blocs, l'échelle, les quatre règles dures |
| `docs/postes/fo-analyste-actions.md` | instance, rôle que le dépôt nomme déjà |
| `docs/postes/mo-risque.md` | instance, rôle que le dépôt nomme déjà |
| `tests/test_consigne_de_poste.py` | **le contrôle**, 18 tests |

## Les trois décisions, et pourquoi elles sont dans cet ordre

### 1. Une consigne est un FICHIER, pas du code

Elle se relit, se compare et se fait relire sans ouvrir le Python. C'est le
patron des deux dépôts, et il n'a aucun coût chez nous :
`app/services/fund_journal.py` garde déjà `role` en **texte libre**, par décision
écrite — figer les intitulés obligerait à déployer pour renommer un poste.

### 2. L'échelle de conviction est **1 à 5**, celle du dépôt, et PAS 0 à 100

**C'est la décision la plus importante du lot, et c'est celle qu'une reprise
naïve aurait manquée.** Les deux dépôts notent de 0 à 100. Transcrire ce chiffre
aurait posé une **seconde échelle** à côté de `MIN_CONVICTION = 1.0` /
`MAX_CONVICTION = 5.0`, dont le commentaire du dépôt dit pourquoi elle est bornée
et commune : « c'est le SIGNAL dont le coefficient d'information mesure le
pouvoir de classement ».

Le coefficient aurait mélangé des 4 et des 80, **sans qu'un seul test tombe** :
rien ne compare les deux. C'est exactement ce que veut dire « reprendre le patron
et non le code » — le patron (une échelle bornée, commune, déclarée) se reprend,
le chiffre ne se reprend pas.

Deux tests verrouillent les deux sens : l'un refuse « 0 à 100 » dans une
consigne, l'autre **relit les bornes dans `fund_journal.py`** pour que l'ossature
cesse de passer si le code en change. Sans le second, le gabarit annoncerait
« 1 à 5 » pour l'éternité.

### 3. L'ossature est un CONTRÔLE, pas un gabarit

**Un droit déclaré que rien ne vérifie est pire qu'un droit absent : il rassure à
tort.** C'est la leçon que la fiche FinRobot tire de son propre `spec.py`, dont
les champs `requires_data` / `requires_tools` / `requires_skills` sont « parsed
but not enforced » depuis le 31/03/2026.

Donc un fichier de `docs/postes/` qui ne porte pas ses blocs, qui saute son cas
de sortie, qui introduit une seconde échelle ou qui emploie un mot de verdict
**fait échouer la suite**. Et ce qui n'est pas contrôlable n'est pas écrit dans
l'ossature : **mieux vaut quatre blocs tenus que cinq dont un décoratif.**

## Les quatre règles dures communes

1. **Aucun chiffre écrit par le poste** : il cite l'identifiant de la mesure, la
   couche d'affichage met la valeur. *Mesuré : cette règle n'existait nulle part
   dans le dépôt avant ce lot.*
2. **Aucun verdict d'achat ou de vente.** Ni `bullish`, ni `bearish`, ni
   « acheter », ni « recommandation ».
3. **L'hypothèse porteuse est nommée** derrière tout niveau de valorisation.
   « Le prix est au-dessus de l'estimation » est tautologique.
4. **Aucune source affirmée qui ne soit devant le poste.**

## Ce qui est écarté, et le contre-exemple qu'on garde

- **Les sorties `bullish` / `bearish`** des deux dépôts : conseil d'achat.
- **Leurs couches de données** : clés payantes des deux côtés.
- **Le `judge_agent` de FinRobot** — « There is no "review" / "abstain" option »,
  « Never refuse to call ». C'est **l'inverse exact de nos deux vetos**. Gardé
  comme **contre-exemple nommé** : un dispositif à qui il est interdit de
  s'abstenir fabrique un verdict à partir d'une preuve insuffisante. D'où
  `ABSTENTION`, exigée dans chaque consigne par un test.
- **Les compétences de méthode de FinRobot** : elles viennent
  d'`anthropics/financial-services` sous MIT — **à prendre en amont, pas via
  FinRobot**.

## Ce que ce lot NE livre PAS, et c'est une décision

**Les seize consignes.** La liste des seize postes vit dans un artefact que ce
dépôt ne lit pas, et `role` est du texte libre par décision. Les inventer aurait
fabriqué la donnée que la doctrine refuse. Les deux consignes livrées portent les
rôles **relevés dans le code et les tests**.

**La matrice poste × outil.** Voir la décision 3 : rien ne peut encore la
vérifier chez nous.

## Limites

- **Le contrôle vérifie la forme, jamais la qualité du contenu.** Une consigne
  peut porter ses cinq blocs et rester creuse.
- **Aucune de ces consignes n'est branchée sur quoi que ce soit.** Le jour où un
  dispositif les charge, c'est lui qui devra prouver qu'il les a lues — et cette
  vérification n'existe pas encore.
- **Dix-sept fichiers de `tests/` portent déjà leur propre liste de vocabulaire
  proscrit**, sous cinq noms de constante, sans source commune. **Non corrigé
  ici**, et la raison est mesurée : chaque liste est taillée pour son payload.
  Ce qui est fait : la liste des consignes vit en **un seul** endroit, pour ne
  pas en ajouter une dix-huitième.
