# yfinance : pourquoi le plafond `<0.3` reste, et ce qu'il garde

**Arbitrage rendu le 2026-10-04.** Mesures :
[`docs/phase0/yfinance-pandas3-bascule.md`](phase0/yfinance-pandas3-bascule.md).

L'arborescence des sources portait un élément P1 de socle :
« **Passer yfinance en 1.x, ou corriger la compatibilité pandas 3** —
`repair=True` plante avec pandas 3.0.5 (ValueError) ; la branche 0.2 n'est plus
maintenue. »

## La décision

**On ne bascule pas, et la case reste OUVERTE.** Elle change seulement de teneur :
ce n'est pas une montée de version, c'est « reconstruire la détection d'absence
avant de pouvoir basculer ».

Le plafond `yfinance>=0.2.50,<0.3` de `requirements.txt` cesse d'être un
héritage : il devient une garde, avec sa raison écrite à côté et deux tests qui
la verrouillent (`tests/test_yfinance_pin.py`).

## Les trois mesures qui mènent là

### 1. Le défaut est réel, et il ne sert aucune donnée

`repair=True` échoue **10 fois sur 10** sur la pile de production
(`ValueError: output array is read-only`, 5 cotations × 2 intervalles). Pandas 3
rend le tableau numpy non inscriptible, yfinance 0.2.x y écrit en place.

Mais `grep -rn "repair" app/ scripts/` rend **0 occurrence**. Le chemin est mort.
Aucune donnée servie n'en dépend — d'où une production saine, qui n'est pas une
contradiction avec la mesure mais sa conséquence.

**Une case cochée ici aurait été fausse dans les deux sens** : fausse en affirmant
le défaut corrigé, fausse en affirmant qu'il nous coûte quelque chose.

### 2. La bascule corrige le défaut, et la compatibilité est bonne

`yfinance[repair]==1.7.0` + pandas 3.0.5 : **32 cas sur 32 passent, 0 échec**.
`repair` y est devenu un extra optionnel (`scipy`, `scikit-learn`) ; sans l'extra
le `ValueError` devient un `ModuleNotFoundError`, donc une montée de version
sèche ne corrige rien.

Et la surface d'API tient : **34 entrées sur 34 présentes à l'identique**, y
compris les deux attributs privés dont le dépôt dépend
(`Ticker._analysis._earnings_trend`, `._analysis._fetch`), le module interne
`screener.screener.PREDEFINED_SCREENER_QUERIES`, les 159 libellés d'états
financiers et la distinction d'index tz-aware / naïf. `curl_cffi` 0.16.3 — imposé
par 1.7.0 contre le `==0.7.4` du dépôt — accepte nos deux cibles d'imitation.
**La bascule n'est pas bloquée par un détail technique.**

### 3. Ce qu'elle casse ne crie pas, et c'est pour ça qu'on ne la fait pas

Un symbole inconnu (`ZZZZ`) sur la pile de production **lève**, et le code
**404** survit dans `__context__` sous la forme d'un `HTTPError` de `curl_cffi`.
C'est la seule chose sur laquelle `_http_status`
(`app/services/yfinance_service.py:236-267`) s'appuie pour rendre
`TickerNotFoundError`, donc un 404 propre.

En 1.7.0, le même symbole **ne lève plus du tout** : `.info` rend un dict d'une
clé, `.history` un DataFrame de 0 ligne, `.calendar` un dict vide. yfinance 1.x a
corrigé son propre gestionnaire d'erreur — et **ce correctif emporte notre
détection avec lui**.

Nos routes ne tomberaient donc pas en panne : elles rendraient **200 avec un
payload creux** là où elles rendent 404. Un symbole inexistant deviendrait
indiscernable d'un symbole sans données.

**C'est la classe de défaut que ce dépôt traque partout ailleurs** : B3 qui ne
dit jamais « inconnu » et répond 200 avec la fiche d'un autre émetteur ; le pied
de page du screener qui criait à la panne dès qu'il ne reconnaissait pas une
source (front #65) ; l'écran qui affirmait un univers devenu faux (front #64).
Échanger une exception contre un vide plausible, c'est fabriquer exactement ce
qu'on passe notre temps à démonter.

Ajoutons que le gain réel serait nul : l'option qu'on débloquerait n'est appelée
nulle part, et son activation coûterait scipy + scikit-learn compilés dans
l'image.

## Ce que la mesure corrige dans l'arborescence

**« Les quatre P1 Yahoo dépendent de ce socle » est FAUX.** `calendar` et
`funds_data` — les deux seules surfaces dont ces quatre éléments ont besoin —
fonctionnent sur la pile de production. Le seul endroit où la version change le
résultat est `ISDW.L calendar`, qui lève en 0.2.66 et rend `{}` en 1.7.0 ; or le
calendrier de résultats d'un ETF n'a pas d'objet, et `YFinanceService` sait déjà
classer cette levée. **Les quatre éléments sont livrables sans toucher au socle,
et ils le sont.**

« Ou corriger la compatibilité pandas 3 » est par ailleurs hors de notre portée :
le correctif est une ligne de `yfinance/scrapers/history.py`, dans la
bibliothèque, sur une branche que personne ne maintient plus.

## Les conditions d'une bascule future

Dans cet ordre — l'inverse livre le faux vert en production :

1. **Reconstruire la détection « symbole introuvable » sans exception.** En 1.x
   le signal est la forme du payload, pas un code HTTP. Critère à mesurer sur un
   panel, en distinguant « symbole inexistant » de « symbole réel sans
   données » — `ISDW.L` est le témoin de ce second cas.
2. Vérifier que `TickerNotFoundError`, `RateLimitError` et
   `SourceUnavailableError` restent distinguables : `_http_status` rendant
   `None` partout, tout tomberait en 503.
3. Rejouer `tests/test_never_a_500.py`, `tests/test_quote_hygiene.py`,
   `tests/test_source_resilience.py`.
4. Trancher l'extra `repair` : s'il reste écarté, la bascule ne corrige plus rien
   du défaut d'origine et doit se justifier autrement.

## Ce qui est verrouillé

`tests/test_yfinance_pin.py`, deux tests hors réseau :

- **le plafond `<0.3` existe et cite ce document** — une contrainte posée sans sa
  raison est levée par la première personne qui ne connaît pas la mesure.
  C'est la leçon de la PR #139 (`sqlalchemy[asyncio]`), payée dans l'autre sens :
  là il manquait une déclaration, ici il manquait une raison ;
- **`repair=True` n'est passé nulle part** dans `app/` ni `scripts/` — pour que
  l'ajouter redevienne un acte délibéré. Le test cherche l'argument et non le
  mot, afin qu'on puisse continuer à documenter le refus.
