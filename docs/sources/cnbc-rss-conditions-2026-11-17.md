# CNBC — les conditions d'usage qui s'appliquent aux flux RSS, lues le 2026-11-17

Transcription des passages dont R28-0 a besoin (critère C7 de
`docs/phase0/flux-cnbc.md`) : **un lecteur personnel peut-il incorporer les
titres et liens des flux RSS de CNBC ?** Le reste des pages n'est pas
transcrit. Les HTML ne sont pas déposés (pages web, pas des documents) ; leurs
empreintes le sont.

Toutes lues le 2026-11-17 vers 02:45 UTC depuis le poste de Daoudi (pilote
local), `curl_cffi` `impersonate="chrome124"`, HTTP 200.

| page | URL | octets | SHA-256 | date que la page se donne |
|---|---|---|---|---|
| page RSS de CNBC | `https://www.cnbc.com/rss-feeds/` | 643 769 | `cc2fe8d393723d3d41d3aadba8fe69166bb6dbafe2be2517249a57bc728c532d` | aucune |
| conditions de CNBC | `https://www.cnbc.com/terms/` | 694 738 | `5780878b689d6cf198236c6eb8191d35b7c6b7fd21a8e67f4723789622b1d268` | « Updated April 28, 2026 » |
| conditions de Versant | `https://versantmedia.com/terms/` (rendue sous `https://www.versantmedia.com/terms`) | 196 979 | `8cf88db413620c42713140e31a395906f34c449f4d097b955b683375215b123d` | « Effective date September 30, 2025 » |
| actions interdites de Versant | `https://www.versantmedia.com/terms/prohibited-actions` | 81 944 | `d3da5b4ac012bf58ce689f02ff318edfb76a5d9f0872989768fe291c87f5380d` | aucune (pied « Copyright © 2026 Versant ») |

## 1. La page RSS ne porte aucune condition

Le texte statique de `https://www.cnbc.com/rss-feeds/` ne contient ni
« personal », ni « commercial », ni « license », ni « syndication » : seul son
pied de page renvoie à « Terms of Service » (`/terms/`). **La note de la feuille
— « RSS publié pour la syndication » — n'est écrite nulle part sur cette
page.** Les flux eux-mêmes ne portent ni `<copyright>` ni lien de conditions
(vérifié sur les huit corps figés de `docs/phase0/flux-cnbc-brut.json`).

## 2. Les conditions de CNBC renvoient à celles de Versant

`https://www.cnbc.com/terms/` (Supplemental Terms) :

> BY USING THE BELOW CNBC SERVICES, YOU ACCEPT AND AGREE TO BE BOUND AND ABIDE
> BY THE APPLICABLE SUPPLEMENTAL TERMS OF SERVICE, WHICH INCORPORATE THE
> VERSANT ToS.

Aucune des rubriques supplémentaires (CNBC+, Investing Club, CNBC Pro, Alexa,
Councils, Events, Media Hub, Make It) ne parle des flux RSS.

## 3. La licence de Versant

`https://versantmedia.com/terms/`, section « Availability of Services » :

> We grant you a limited, non-sublicensable, non-transferable license to
> access and use the Versant Services for your personal and non-commercial use
> only, and only in accordance with these TOS. Except as we speciﬁcally agree
> in writing, no element of the Content may be used or exploited in any way
> other than as part of the authorized Versant Services made available to you.

## 4. Les actions interdites

`https://www.versantmedia.com/terms/prohibited-actions` — la page dit
d'elle-même qu'elle « form[s] part of your Agreement with Versant, including
its brands and affiliates whose Terms of Service link to this policy ».

« No Repurposing of Content. » :

> Except as otherwise authorized in the Terms of Service, you may not
> incorporate Content into, or stream or retransmit the Content via, any
> hardware or software application or make the Versant Services or any Content
> available via frames or in-line links, and you may not otherwise surround or
> obfuscate the Versant Services or Content with any third-party content,
> materials or branding.

« No Data Extraction » :

> You may not use any software robots, spider, crawlers, or other data
> gathering or extraction tools, whether automated or manual, to access,
> acquire, copy, monitor, scrape or aggregate Content or any portion of the
> Versant Services.

« No Commercial Use » :

> You may not resell, redistribute or recirculate or make any other commercial
> use of, or create derivative works or materials utilizing any portion of the
> Versant Services or Content, whether for profit or for no profit.

## Ce qu'on en tire (C7)

**C7 : non.** La licence est personnelle et non commerciale — FinTerminal le
serait — mais elle se borne à l'usage « as part of the authorized Versant
Services », et deux interdictions visent exactement ce que R28-1 ferait : un
programme qui lit les flux et en **incorpore** les titres dans une **autre
application** (« No Repurposing of Content »), par un outil de collecte qui
**agrège** le contenu (« No Data Extraction »), et ce **« whether for profit or
for no profit »**. Aucun texte publié n'autorise les flux RSS par exception :
la page RSS n'en porte aucun. Ce n'est pas un avis juridique ; c'est la
lecture du texte, et le protocole avait écrit d'avance qu'un « non » clôt la
ligne.
