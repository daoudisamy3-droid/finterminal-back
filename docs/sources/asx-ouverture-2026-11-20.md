# ASX — horaires de la séance et calendrier, relus le 2026-11-20 (F11-0b-2)

Lus le 2026-11-20 vers 10:15 UTC depuis le poste de Daoudi (pilote local), par
`curl`, **après** le commit de la règle (`a577f51`, `docs/phase0/seances-places.md`
§7). Les pages HTML ne sont pas déposées (160 Ko de gabarit chacune) : leurs
empreintes suffisent à dire ce qui a été lu.

| page | URL | octets | SHA-256 | date que la page se donne |
|---|---|---|---|---|
| horaires (`asxh`) | https://www.asx.com.au/markets/market-resources/trading-hours-calendar/cash-market-trading-hours | 160 625 | `6a3a777a068b6ba6c3578cfb70f57584e0ec55584bc80d5f12ff898c8c4620df` | `lastModified` 2026-06-17T04:37:41Z |
| calendrier (`asx`) | https://www.asx.com.au/markets/market-resources/trading-hours-calendar/cash-market-trading-hours/trading-calendar | 161 656 | `751dd577f4ad2a5678ee77119c584f1d40b79ffc9a1a1d38456b741457f56bcb` | `lastModified` 2026-09-15T00:26:30Z |

Les empreintes diffèrent de celles du 2026-11-18 (`docs/sources/places-calendriers-2026-11-18.md`) ;
les passages transcrits ci-dessous, eux, disent la même chose qu'alors (la
cause de l'écart d'octets n'a pas été cherchée : seul le texte utilisé compte).

## Passages utilisés — horaires

Tableau « Equity market phases (Sydney times) » :

> 07:00:00 - 09:59:00* Pre-open
> 09:59:00® - 09:59:45* Opening Single Price Auction
> 09:59:45* - 16:00:00 Open/Normal Trading
> 16:00:00 - 16:10:00 Pre CSPA
> 16:10:00^ - 16:11:00 Closing Single Price Auction

> *Random 15 secs ^Random 30 secs ®The OSPA occurs during a 15 second
> randomised window beginning at 9:59:00. The OSPA is a levelling/buffering
> period which will run for a minimum of 30 seconds. It will commence no later
> than 09:59:15. The earliest transition from OPSA to continuous trading (Open)
> will occur at 09:59:45.

> The transition from OSPA to continuous trading (Open) occurs at 09:59:45*
> (randomised 15 seconds).

> During Normal Trading from 09:59:45* (randomised 15 seconds) to 16:00:00,
> Sydney time, […] ASX Trade automatically matches all trades in Price/Time
> Priority on a continuous basis.

Lecture : la séance continue commence **au plus tôt à 09:59:45 et au plus tard
à 10:00:00** (09:59:45 plus un tirage de 15 secondes). Aucune ouverture
échelonnée par groupes de valeurs n'est publiée sur la page (aucune occurrence
de « group » ni « staggered »). Clôture de la séance continue à 16:00:00, sans
tirage.

## Passages utilisés — calendrier

2026 : « CLOSED » jeudi 1er janvier, lundi 26 janvier, vendredi 3 avril, lundi
6 avril, (ANZAC Day samedi 25 avril), lundi 8 juin, vendredi 25 décembre, lundi
28 décembre ; « CLOSE EARLY » jeudi 24 et jeudi 31 décembre, « Normal trading
ceases at 14:10 (Sydney time) ».

2027 : « CLOSED » vendredi 1er janvier, mardi 26 janvier, vendredi 26 mars,
lundi 29 mars, lundi 14 juin, lundi 27 et mardi 28 décembre ; ANZAC Day lundi
26 avril « OPEN » (« Substitute for Sunday 25 April ») ; « CLOSE EARLY »
vendredi 24 et vendredi 31 décembre, 14:10.

Identique, jour pour jour, à la transcription du 2026-11-18
(`docs/phase0/seances-places-temoins.json`, place `XASX`).
