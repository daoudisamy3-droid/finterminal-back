# La vue détaillée d'un indice de cours — la route et l'outil (R89-1c)

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures : `docs/phase0/detail-indice.md` (R89-1, protocole C0 à C5) et
`docs/phase0/r89-1b-decoupage-detail-indice.md` (R89-1b, le découpage).

R89-1 a mesuré, R89-1b a découpé, R89-1c sert. Ce document ne refait aucune
mesure : il dit ce qui a été **décidé** en écrivant la route, et pourquoi.

## 1. Le calcul est EXTRAIT, pas recopié

En relisant `sector_detail.build` avant d'écrire quoi que ce soit : **tout son
calcul est générique.** Il reçoit un symbole et des séances ; ni les rendements
mensuels, ni les rendements glissants, ni les baisses, ni la saisonnalité, ni la
distribution ne connaissent les ETF. Seul l'**assemblage final** était propre aux
secteurs, sur quatre champs.

Recopier le module aurait donné deux implémentations du même calcul, qui
divergeraient un jour sur un cas limite sans qu'aucun test ne casse. Le dépôt
l'interdit déjà pour la reconstruction du rendement total : « interdiction de
recopier la reconstruction ailleurs ». D'où `app/services/market_detail.py`, et
deux modules qui ne font plus qu'assembler.

**La condition posée d'avance, et tenue : le payload des secteurs ne bouge pas
d'un bit.** Empreintes sha256 des onze ETF × deux bases de clôture, relevées sur
les 1 187 fins de mois de `^GSPC` avant puis après l'extraction : **22 payloads,
0 écart**, ordre des clés compris. Ce contrôle n'est pas rejouable — le code
d'avant n'existe plus — donc il n'est pas dans la suite ; ce qu'elle verrouille,
c'est l'ordre des clés, l'égalité des blocs calculés entre les deux familles, et
**l'absence de calcul recopié** dans l'un des deux modules (un test lit la
source et refuse d'y trouver `drawdown_block(` ou `statistics.median`).

**Aucun test n'a été réécrit pour accommoder le déplacement.** C'était la
seconde condition, et c'est le critère C4 du dépôt : « si un seul test doit être
réécrit pour accommoder le correctif, c'est le correctif qu'on revoit ».
`tests/test_r89_1b_decoupage_indice.py` lit encore `sd._month`, `sd._index`,
`sd._rolling` et `sd._series` : ces noms sont **réexportés**, comme
`risk_metrics` réexporte la reconstruction du rendement total.

## 2. La base de clôture n'est PAS celle des ETF, et c'est le piège

R89-1 l'avait repéré avant d'écrire une ligne de route, et c'est la décision la
plus importante de ce lot. Le gabarit de R79 écrit « rendement, distributions
réinvesties » dès que la clôture est ajustée. Sur un indice de cours, **cette
phrase serait fausse** : `^GSPC` ne réinvestit rien, son total return est une
autre série (`^SP500TR`), que cette route ne sert pas.

C0 l'a vérifié plutôt que supposé, en comparant `auto_adjust=True` et
`auto_adjust=False` séance par séance : **24 850 séances comparées sur `^GSPC`,
0 écart, pire écart 0,0**. Ajusté et non ajusté coïncident parce qu'il n'y a
rien à ajuster.

Deux conséquences dans le payload :

- `basis` vaut **« cours de l'indice, dividendes non réinvestis »**, servi sans
  condition ;
- **il n'y a pas de `basis_unavailable_reason`.** Un ETF servi sur sa clôture
  brute perd son étiquette de rendement et le dit ; un indice n'a pas cet état.
  Servir la clé à `null` laisserait croire qu'un état dégradé existe.

## 3. La note de saisonnalité sert un NOMBRE, pas une phrase rassurante

R79 sert « un ETF sur onze s'écarte du hasard, ce que onze essais produisent
souvent ». Hériter de cette phrase aurait nommé une population jamais testée.

C4 a mesuré : **six indices sur douze** sous 5 % (`^GSPC`, `^DJI`, `^FCHI`,
`^GDAXI`, `^FTSE`, `^AXJO`). Le protocole disait d'avance que « la note servira
ce nombre, et non la phrase "ne se distinguent pas du hasard" ». Elle le sert,
avec la réserve qui compte : **ces douze essais ne sont pas indépendants**, les
indices bougeant ensemble, donc six sur douze ne vaut pas six preuves.

## 4. Le panel : douze, `^VIX` écarté, et épinglé par test

`^VIX` est le treizième de `YAHOO_INDICES` et il est écarté **d'avance et sans
mesure** : c'est une volatilité implicite, pas le prix d'un panier — un
« rendement mensuel » ou une « baisse depuis le plus haut » n'y ont aucun sens.
Il est refusé en 422 comme n'importe quel symbole hors panel, pas servi à
moitié.

Le panel est écrit en clair dans `index_detail` plutôt que dérivé, pour ne pas
importer `YFinanceService` — et donc yfinance — dans un module pur. **Un test
l'épingle à `YAHOO_INDICES` moins `^VIX`** : un indice ajouté au snapshot fera
donc échouer la suite au lieu d'entrer en silence dans une vue qui demande une
Phase 0 par famille. Même doctrine que `US_ONLY_TOOLS`, dont « la source de
vérité est le test, jamais le chiffre écrit ».

## 5. Le symbole s'écrit avec ou sans son accent circonflexe

`/api/v1/markets/indices/%5EGSPC` et `/api/v1/markets/indices/GSPC` servent la
même chose. La normalisation ajoute le `^` quand il manque, et elle est **sans
ambiguïté** : aucun des douze ne porte un nom qui collisionnerait avec un autre
une fois le `^` retiré. Imposer un caractère encodé dans une URL n'apporterait
rien à personne.

L'outil MCP, lui, expose les douze symboles **avec** leur `^`, pour rester dans
le vocabulaire de Yahoo que le reste du dépôt emploie, et retire l'accent au
moment de relayer.

## 6. Le poids tient, et c'est R89-1b qui l'avait rendu possible

R89-1 avait **manqué son propre C5** : le gabarit de R79 appliqué tel quel pèse
265 790 octets sur `^GSPC`, et 172 922 une fois les baisses passées au mois,
pour un plafond de 102 400. Son protocole interdisait d'ouvrir l'étape suivante
avant qu'un autre découpage soit mesuré — c'était R89-1b, qui a ramené `^GSPC` à
**92 799 octets**.

Mesuré ici : l'assemblage des indices pèse **9 octets de MOINS** que celui des
secteurs sur la même série, donc `^GSPC` sort à ~92 790, sous le plafond, et
très au-dessous des 200 Ko du transport MCP. Aucun `narrow_with` n'est donc
nécessaire sur cet outil.

## Ce qui reste ouvert

- **Les trois autres familles de R89 attendent leur Phase 0** : une devise
  (R89-2), une matière première (R89-3), les séries macro (R89-4). Le moteur
  est maintenant partagé, mais chacune devra trancher sa propre base — une
  devise n'a pas de « baisse depuis le plus haut » au même sens, et une série de
  taux n'a pas de niveau base 100 qui veuille dire quelque chose. **Le moteur ne
  doit pas leur être appliqué sans mesure**, sous peine de refaire exactement
  l'erreur que ce lot a évitée sur la base de clôture.
- **`^SP500TR` n'est pas servi.** Un indice de total return existe pour le S&P
  500 et pour quelques autres ; l'ajouter demanderait de mesurer lesquels des
  douze en ont un, et de décider s'ils entrent comme symboles à part ou comme
  second bloc. Nommé, pas fait.
