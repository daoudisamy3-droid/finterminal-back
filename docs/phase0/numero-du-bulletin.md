# D212-7 — la résolution numérotée par la ligne du bulletin (« ITEM 1 ON THE PROXY CARD »)

Sonde : `python -m scripts.measure_numero_du_bulletin` (rejoue la règle sur les textes gardés
dans `mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf11` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-17, **avant** la lecture du panel `neuf11`.

## 1. Ce qui est relevé

`ticker_governance("HD")`, relu au MCP le 2026-12-17 vers 03:45 UTC : **trois résolutions servies
sur douze**, la n° 1 sans intitulé, la n° 2 sous « ON THE PROXY CARD) The Audit Committee is
directly responsible for… ». La circulaire titre « ELECTION OF DIRECTORS (ITEM 1 ON THE PROXY
CARD) ». Une liste partielle se lit comme complète : c'est ce qui fait passer cette dette avant
D203-5, D208-3, D210-6 et D212-5, dont les blocs sortent vides.

Sur les 1 072 circulaires des onze panels déjà lus, 15 écrivent cette forme (16 avec `HD`).
Treize l'écrivent à côté d'un autre numéro et sont déjà lues. **Trois perdent des résolutions** :
`HD` (9 sur 12), Dollar General (7 sur 7), Singularity Future Technology (2 sur 4).

Le piège : chez Fifth Third (`FITB`), « Proposal 1 » est l'« Item 2 on Proxy Card ».

## 2. Règle

1. « (Item N on the proxy card) » ou « on the ballot », entre parenthèses et en fin de ligne,
   donne un titre, comme « (Proposal N) » depuis D212-6, avec les mêmes gardes sur l'intitulé.
2. Un intitulé coupé en deux (« Advisory Vote to Approve Named Executive Officer / Compensation »)
   reprend sa première ligne, seulement si celle-ci commence comme un intitulé de résolution.
3. **La forme entière est écartée** si la circulaire donne un autre numéro, « Proposal M », à un
   seul des titres qui la portent (`FITB`).
4. « ON THE PROXY CARD) … » n'est jamais un intitulé.
5. Elle ne sert que pour un numéro que la lecture d'avant n'a pas nommé (D212-6, règle 2).

## 3. Critères

- **C0** : `HD` sert douze résolutions, Dollar General sept, Singularity quatre, aux intitulés de
  la circulaire ; `FITB` ne change pas.
- **C1** : chaque résolution ajoutée au panel neuf, ou dont l'intitulé change, est relue contre le
  texte : le bon sujet sous le bon numéro, sans exception.
- **C2** : aucune résolution retirée, sur le panel neuf comme sur les onze d'avant.
- **C3** : chaque avis du conseil ajouté ou changé est celui que le texte donne à ce numéro.
- **C4** : au moins huit sur dix des circulaires du panel neuf qui ne numérotent leurs titres que
  par cette forme sont servies entières.
- Panel `neuf11` : les circulaires `DEF 14A` de **2026** que la recherche plein texte de la SEC
  rend pour « Item 1 on the proxy card » et « Item 1 on the ballot », moins celles déjà lues,
  ouvert une fois. Un tirage au hasard donnerait un ou deux cas sur 300. Un critère manqué est
  écrit ici, pas contourné.

## 4. Panel `neuf11`, ouvert une fois : C1 et C3 manqués

28 circulaires. Au premier passage, aucune résolution retirée (C2), mais :

- **C1 manqué** chez Dollar General 2026 : les n° 4 à 6 prenaient pour intitulé l'argument du
  conseil (« Proposal 5 Incorrectly Posits That We Do Not Already Have… »). Le titre du bulletin
  passe maintenant devant.
- **C3 manqué** chez Mammoth (`TUSK`) : « FOR the option of “every year” » sortait « pour ». Une
  fréquence choisie n'est ni pour ni contre ; même défaut, déjà servi, chez Blue Ridge
  Bankshares. Teradata l'avait montré sur les panels déjà lus.
- Vu au passage : Chevron (`CVX`) servait six résolutions **sans intitulé**, ses titres étant en
  minuscules sur plusieurs lignes ; Waste Management (`WM`) n° 1 et Horizon Bancorp n° 3, une
  phrase du mode d'emploi (« To be elected, a director must… », « To avoid a broker non-vote… »).

La règle 2 devient : l'intitulé est relu sur quatre lignes au plus, depuis celle qui commence
comme une résolution ; seul au-dessus de son numéro, il peut être en minuscules. Corrigée en
regardant ce panel, la règle se juge sur un second, `neuf12` : mêmes deux phrases, années
**2024 et 2025**, mêmes critères C1 à C4, ouvert une fois.

## 5. Panel `neuf12`, ouvert une fois : C1 manqué sur un intitulé

42 circulaires de 2024 et 2025, 27 résolutions ajoutées, 15 intitulés changés.

- **C1 manqué, un intitulé sur quarante-deux** : Milestone Scientific 2025 n° 2 perdait « VOTE TO
  APPROVE AN AMENDMENT TO THE RESTATED CERTIFICATE… » pour un fragment, « COMMON STOCK FROM
  100,000,000 TO 125,000,000 ». Un titre du bulletin ne passe plus devant les autres que s'il
  commence comme une résolution : la garde ne peut que retirer, aucun troisième panel n'est ouvert.
- **C2 tenu** : aucune résolution retirée, ni ici ni sur les douze panels d'avant.
- **C3 tenu** : les avis ajoutés sont ceux des phrases du conseil, relues dans le texte. Plusieurs
  restent `null` quand le conseil l'écrit autrement (« WE RECOMMEND », Home Depot n° 1).
- **C4 tenu, 10 sur 10** (Cintas, Chevron, Home Depot, Mammoth, SharpLink, Daily Journal, Yum,
  Unum, Abbott, Bath & Body Works). Sur `neuf11`, 7 sur 7 après correction.
- **C0 tenu** : `HD` 12, Dollar General 7 (2025) et 6 (2026), Singularity 4, `FITB` inchangé.

Limites : les mêmes émetteurs reviennent d'une année à l'autre, donc `neuf12` compte surtout des
dépôts neufs, pas des sociétés neuves ; SharpLink garde son chiffre romain (« II. APPROVAL OF… »).
Coût : 0,15 s de plus au pire sur les six textes les plus lourds (1 à 1,8 million de caractères).

Vu et laissé à **D212-8** : Tenon Medical 2026, six résolutions, aucune servie ; un « pour » servi
sur un vote de fréquence chez Riley Permian et PBF 2025.
