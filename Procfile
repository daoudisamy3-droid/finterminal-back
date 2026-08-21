# `--forwarded-allow-ips="*"` : Railway termine TLS à son bord et transmet en
# clair au process. Sans ce drapeau, uvicorn ignore les en-têtes transmis (son
# défaut est `127.0.0.1`, et le bord Railway n'est pas localhost), donc le
# process croit parler en `http` — mesuré en production, le `WWW-Authenticate`
# de /mcp sortait avec une URL `http://` que la spec MCP interdit.
#
# Corrigé ICI et non dans le code qui construit l'URL : le défaut n'est pas
# dans cette construction, c'est la vue que le PROCESS a de son propre schéma.
# Le corriger à un endroit laisserait faux tous les autres lecteurs de
# `request.url` — et `request.client.host`, qu'utilise le journal du contrôle
# d'accès, resterait l'IP du bord au lieu de celle de l'appelant.
#
# `"*"` fait confiance à tout proxy qui se présente. Sur Railway le conteneur
# n'est joignable publiquement QUE par le bord, donc le risque est un
# `X-Forwarded-For` falsifié par un service du réseau privé du projet — soit
# une IP fausse dans un log. Aucun contrôle d'accès ne dépend de l'IP.
# L'alternative, énumérer les IP du bord Railway, n'est ni documentée ni stable.
web: uvicorn app.main:app --host 0.0.0.0 --port $PORT --forwarded-allow-ips="*"
