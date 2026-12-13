# R81 (P7-2) — un flux hors bourse presque en direct : ce qui existe

Relevé le 2026-12-13, pages publiques et dépôts GitHub. **Aucun compte créé,
aucune clé, aucune carte, aucun contournement.** Rien dans `app/`, donc pas de
script : il n'y a pas un nombre à rejouer sans clé.

## Verdict

**Une piste gratuite existe, différée de 15 minutes, mais aucune n'est
affichable dans FinTerminal tel qu'il est.** Les contrats lus réservent ces
données au seul abonné ; la clé de FinTerminal est publique
(`docs/doctrine-agent.md`, règle 5), donc tout ce qu'il sert est à la portée de
tiers. Décision soumise à Daoudi : ticket `#1084`, défaut « on s'arrête là ».

## Les sources

| source | prix | retard | transactions hors bourse reconnaissables | condition |
|---|---|---|---|---|
| Alpaca, plan Basic | 0 $ | historique SIP au-delà de 15 min | **non établi** : champ `x` par transaction, table des codes non publiée sur les pages lues | compte à créer |
| Massive, Stocks Developer | 79 $/mois | 15 min | oui : place `4` + `trf_id` | usage individuel |
| Massive, Stocks Advanced | 199 $/mois | direct | idem | usage individuel |
| Massive Basic / Starter | 0 $ / 29 $ | — | transactions non incluses | — |
| Databento | au Go, 125 $ de crédit offert | non relevé | non relevé (page des prix en JavaScript) | carte exigée ou non : non relevé |
| FINRA | — | — | aucune source gratuite transaction par transaction trouvée sur la page TRF | — |

Sources : `docs.alpaca.markets/us/docs/about-market-data-api`,
`.../market-data-faq`, `.../paper-trading` ; `massive.com/stocks`,
`massive.com/docs/rest/stocks/trades-quotes/trades`,
`massive.com/knowledge-base/article/does-massive-offer-dark-pool-data` ;
`databento.com/docs/faqs/usage-pricing-and-data-credits` ;
`finra.org/filing-reporting/trade-reporting-facility-trf`.

**La contradiction d'Alpaca.** La FAQ : « the `end` parameter must be at least
15 minutes old to query SIP data without a subscription ». La page du compte
d'essai : « As an Alpaca Paper Only Account holder, you are only entitled to
receive and make use of IEX market data » — IEX est une seule bourse, sans le
hors bourse. Seule une clé tranche.

## Les contrats

- **Alpaca**, Market Data (PDF lié depuis `alpaca.markets/disclosures`) :
  « “Redistribute” and “Redistribution” mean to make Market Data (including in
  any derived, delayed or reformatted form) available, by any means, to any
  person or system other than you and your Authorized Users within your own
  systems, including by display, data feed, API, file, website, application or
  Machine Context Interface. » Et, sauf autorisation écrite : « you may not
  Redistribute Market Data ».
- **Nasdaq**, accord d'abonné (PDF lié au même endroit) : « Subscriber may not
  sell, lease, furnish or otherwise permit or provide access to the Information
  to any other Person ».
- **Massive**, `massive.com/legal/market-data-terms-of-service` § 1 : « This
  license does not permit you to share Information with anyone else » ;
  § 5(c) excepte les analyses qui ne contiennent pas la donnée et ne permettent
  pas de la recréer ; § 8 : suppression sous 30 jours quand l'abonnement finit.

Le retard de 15 minutes ne change rien : « derived, delayed or reformatted »
est nommé. Un agrégat calculé (part des gros blocs du jour) n'est pas tranché
ici : c'est une lecture de contrat, pas une mesure.

## Les dépôts qui extraient des blocs

| dépôt | licence | dernier commit | ce qu'il fait | dépend de |
|---|---|---|---|---|
| `Joevue123/dark-pool-tracker` | **absente** (idée seulement) | 2026-07-13 | bloc = transaction avec `trf_id` ≥ 5 fois la moyenne des autres de la fenêtre | Massive payant |
| `joemccann/radon` | MIT ou Apache-2.0 (fichiers ; GitHub dit `NOASSERTION`) | 2026-12-13 | terminal d'options, flux hors bourse compris | Unusual Whales, Interactive Brokers |
| `franciscoa19/stonkmonitor` | **absente** | 2026-12-11 | signaux, flux hors bourse désactivable | Unusual Whales payant |
| `erikmaday/unusual-whales-mcp` | MIT | 2026-12-13 | passerelle vers Unusual Whales | Unusual Whales payant |

Aucun n'apporte la donnée : tous la louent. Lus par `gh api` (gitingest est
refusé sur le pilote) ; GitDiagram rend 404 sur les deux premiers.

**Ce qu'on ne reprendra pas, même avec la donnée** : le premier classe un bloc
« bull » ou « bear » selon son prix face au prix moyen. Le flux ne dit ni
acheteur ni vendeur : ce serait un verdict fabriqué. Sa seule idée saine est le
seuil relatif au titre (taille face à la moyenne des autres), pas un nombre
d'actions fixe.

## Ce qui n'est pas mesuré

- aucune transaction réelle n'a été lue : ni le volume d'un appel, ni la
  latence, ni la marque du hors bourse chez Alpaca ;
- ordre de grandeur, tiré de ce qui est déjà servi
  (`ticker_off_exchange_volume`, EOG, semaine du 2026-11-16) : 119 879
  transactions hors bourse sur cinq séances, soit environ **24 000 par jour** ;
- la redevance des bourses au-delà du prix de l'abonnement, pour un résident
  français.

## Le test, si Daoudi pose une clé Alpaca (option 2)

Fixé d'avance, sur EOG, une séance passée, `feed=sip` :

1. l'appel répond (sinon le compte ne donne que IEX : refus, on s'arrête) ;
2. la table des codes de place nomme FINRA pour au moins un code ;
3. le volume de ce code sur une semaine tombe à moins de 5 % de la somme ATS +
   gré à gré que FINRA publie pour la même semaine.

Les trois passent : la donnée est la bonne, et la question qui reste est celle
de l'accès public à FinTerminal. Un échoue : R81 se clôt.

## Décision de Daoudi (2026-12-13, ticket `#1084`)

On s'arrête là : ni compte, ni abonnement. Pour un horizon long, un flux différé
de 15 minutes n'apporte rien ; le volume hors bourse hebdomadaire et le volume
short quotidien, déjà servis, couvrent le besoin. **Databento** est la piste à
regarder si un backtest demande un jour du tick hors bourse (citée par Daoudi, non
mesurée ici).
