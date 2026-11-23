# SEC — Fails-to-Deliver Data (page web, HTML non déposé)

- **URL** : `https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data`
- **Lue le** : 2026-11-23 à 22:30 UTC, depuis le pilote local (contact déclaré
  dans l'en-tête, posé sur le poste : `#339`). Réponse 200, 421 222 octets.
- **SHA-256 du HTML** : `b925e5f9fbeb27f03f85319d422a8a9d36b7434f2db970d75d598f3ec395d841`
- **Date que la page se donne** : « February 2004 - October 2026 » (dernier
  fichier listé : « October 2026, second half », 1.37 MB).
- **Conditions** : document du gouvernement fédéral américain ; la page ne pose
  aucune condition de réutilisation. Elle dit deux fois « We cannot guarantee
  the accuracy of the data » (citée ci-dessous) : à servir telle quelle.

## Les passages utilisés, recopiés

**Calendrier de publication** (bloc « Fails Data Availability ») :

> The first half of a given month is available at the end of the month.
> The second half of a given month is available at about the 15th of the next month.

> We cannot guarantee that the data will be posted by a particular date. We
> cannot guarantee the accuracy of the data.

**Ce qu'une absence veut dire** (« What You Should Know About the Data ») — le
passage qui fait d'une absence un **zéro cité** à partir de 2008 :

> Data on or after September 16, 2008 include all securities with a balance of
> total fails-to-deliver as of a particular settlement date.

> If the aggregate net balance of shares that failed to be delivered is zero as
> of a particular settlement date on or after September 16, 2008, then no record
> will be present in the file for that date.

**Ce que le chiffre est, et n'est pas** :

> The figure is not a daily amount of fails, but a combined figure that includes
> both new fails on the reporting day as well as existing fails. [...] it is
> important to note that the age of fails cannot be determined by looking at
> these numbers.

> Please note that fails-to-deliver can occur for a number of reasons on both
> long and short sales. Therefore, fails-to-deliver are not necessarily the
> result of short selling, and are not evidence of abusive short selling or
> "naked" short selling.

**Le prix** :

> The price field includes the closing price of the security on the previous day
> as long as the price is available and is greater than one penny. When the
> price is not available or is less than a penny, the field is filled with a ".".

**Le format** (« What You Should Know About the Data File ») : texte délimité
par `|`, six champs — `SETTLEMENT DATE` (8 chiffres), `CUSIP` (9 caractères),
`SYMBOL` (10), `QUANTITY (FAILS)` (« TOTAL FAILURE-TO-DELIVER SHARES »),
`DESCRIPTION` (30, « COMPANY NAME »), `PRICE` (« CLOSING PRICE ON PREVIOUS DAY »).

**Relevé hors texte, sur les liens de la page** : 416 fichiers `cnsfails*`, sous
**quatre** préfixes de chemin différents
(`/files/data/fails-deliver-data/` 216, `/files/data/frequently-requested-foia-document-fails-deliver-data/` 191,
`/files/node/add/data_distribution/` 6, `/files/data/other/fails-deliver-data/` 3,
dont `cnsfails202308b_0.zip`). L'adresse d'un fichier **ne se construit donc pas** :
elle se lit sur la page.
