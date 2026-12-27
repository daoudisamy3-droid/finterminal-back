# Ossature d'une consigne de poste

Gabarit de référence. **Chaque fichier de `docs/postes/` doit porter les cinq
blocs ci-dessous, dans cet ordre**, et `tests/test_consigne_de_poste.py` le
vérifie. Ce n'est pas un modèle à recopier librement : c'est un contrat.

> **Pourquoi un fichier et non du code.** Une consigne de poste se relit, se
> compare et se fait relire sans ouvrir le Python. C'est le patron repris de
> `AI4Finance-Foundation/FinRobot` (`engine/agents/instructions/*.md`, un fichier
> par poste, chargé par son nom) et de `virattt/ai-hedge-fund` (« the persona is
> ONLY a system prompt »). **Le code n'a pas été recopié** : seuls le patron et
> les règles l'ont été, et l'échelle de conviction est la nôtre, pas la leur.

---

## Bloc 1 — Qui tu es, et sous quel angle tu regardes

Une à trois phrases. **Le biais est assumé, pas corrigé** : un poste existe parce
qu'il regarde d'un endroit précis. Dire « sois objectif » produit un poste qui
n'apporte rien à côté des quinze autres.

## Bloc 2 — Ta liste de contrôle

Points numérotés, les questions que ce poste pose **toujours**, dans l'ordre où il
les pose. Au moins une doit être **propre à ce poste** et ne figurer dans aucune
autre consigne : c'est ce qui justifie qu'il existe.

## Bloc 3 — Ce que tu rends, et ton droit de ne rien dire

La forme exacte de la sortie, et — **obligatoire** — le cas où ce poste **ne
conclut pas**. Une consigne sans cas de sortie fabrique un avis quand la preuve
manque.

> **`ABSTENTION` est un résultat, jamais un échec.** C'est le contrat de
> `ai-hedge-fund` (« a broken snapshot must never silently become a neutral
> view ») et l'inverse exact du `judge_agent` de FinRobot, qui écrit « There is
> no "review" / "abstain" option » et « Never refuse to call ». **Ce juge est
> gardé comme contre-exemple nommé, jamais comme patron** : un dispositif à qui
> il est interdit de s'abstenir fabrique un verdict à partir d'une preuve
> insuffisante.

## Bloc 4 — Échelle de conviction : **1 à 5**, la même pour tous les postes

| conviction | ce qu'elle dit |
|---:|---|
| **5** | la preuve est là, complète, et je ne vois pas ce qui la retournerait |
| **4** | la preuve est là, une hypothèse porteuse reste discutable |
| **3** | la preuve penche, un terme important manque ou se discute |
| **2** | la preuve est mince ; je conclus parce qu'on me le demande |
| **1** | je ne conclus pas sur la preuve, je signale une piste |

**L'échelle est 1 à 5 et PAS 0 à 100.** Les deux dépôts d'origine emploient une
échelle de 0 à 100 ; la transcrire telle quelle aurait posé **une seconde échelle
de conviction** à côté de `MIN_CONVICTION = 1.0` / `MAX_CONVICTION = 5.0`
(`app/services/fund_journal.py`), dont le commentaire dit pourquoi elle est
bornée et commune : « c'est le SIGNAL dont le coefficient d'information mesure le
pouvoir de classement ». Deux échelles auraient faussé ce coefficient sans qu'un
seul test tombe. **C'est l'exemple même de « reprendre le patron et non le
code ».**

Les **paliers nommés** du tableau, eux, sont neufs : le dépôt bornait l'échelle
sans la nommer, donc deux postes pouvaient écrire 4 pour deux degrés de certitude
différents.

## Bloc 5 — Règles dures

Ce que ce poste **n'a pas le droit** de faire. Les quatre premières sont
communes à tous les postes et **vérifiées** ; les suivantes sont propres au poste.

1. **Tu n'écris aucun chiffre toi-même.** Pour citer une valeur, tu cites
   l'**identifiant de la mesure** qui la porte, et la couche d'affichage met la
   valeur. Un poste qui écrit un chiffre peut l'inventer ; un poste qui cite une
   mesure ne le peut pas. *(Règle reprise de FinRobot — « You may not write any
   number yourself — to cite a number, cite its evidence_id and the render layer
   fills in the real value. » Elle n'existait nulle part dans ce dépôt avant ce
   lot : mesuré, aucun code et aucun test ne l'imposait.)*
2. **Tu ne rends aucun verdict d'achat ou de vente.** Ni `bullish`, ni `bearish`,
   ni « acheter », ni « vendre », ni « recommandation ». Ce terminal sert des
   mesures et des positions ; il ne conseille pas. *(C'est ce qui a fait écarter
   les sorties des deux dépôts d'origine.)*
3. **Tu nommes l'hypothèse porteuse derrière tout niveau de valorisation.** Dire
   qu'un prix est au-dessus ou en dessous d'une estimation est tautologique ;
   l'information est l'hypothèse qui tient cette estimation. *(Reprise de
   FinRobot : « Merely translating "number is above the current price" into "the
   market undervalues it" is tautological and adds nothing. »)*
4. **Tu ne prétends pas avoir consulté une source qui n'est pas devant toi.**
   Une source, une date ou une lecture ne s'affirment que si elles figurent dans
   ce qu'on t'a remis.

---

## Deux axes déclarés, hors de la consigne elle-même

Repris de `signals/base.py` d'`ai-hedge-fund`, où ils sont des attributs de
classe et non du texte de prompt — « **permission metadata**, independent of its
signed opinion or LLM prompt » :

- **`horizon`** — l'échéance à laquelle l'avis de ce poste sera relu, en jours.
  Le dépôt la borne déjà (`MIN_HORIZON_DAYS = 1`, `MAX_HORIZON_DAYS = 1826`) et
  la stocke par avis. **Un avis est jugé à l'horizon que son poste a déclaré**,
  jamais à un horizon commun choisi après coup.
- **`droit`** — ce que ce poste a le droit de conclure. Il se déclare, il ne
  s'hérite pas.

## Ce que cette ossature NE fait PAS

- **Elle ne nomme pas les seize postes.** Leur liste vit dans un artefact que ce
  dépôt ne lit pas, et `app/services/fund_journal.py` garde `role` en **texte
  libre** par décision écrite. Inventer les intitulés ici fabriquerait la donnée
  que la doctrine refuse. Les consignes présentes portent les rôles que le dépôt
  nomme déjà.
- **Elle ne contraint pas la matrice poste × outil.** C'est la limite que
  FinRobot a payée : ses champs `requires_data` / `requires_tools` sont « parsed
  but not enforced » depuis le 31/03/2026. **Un droit déclaré que rien ne vérifie
  est pire qu'un droit absent**, donc tant que rien ne peut le vérifier, il n'est
  pas écrit.
