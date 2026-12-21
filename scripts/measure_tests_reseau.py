"""D238 — quels tests non marques `network` cherchent a sortir sur internet ?

Critere fixe AVANT lecture : un test compte des qu'il demande la resolution d'un
hote autre que la boucle locale, ou s'y connecte par adresse, que l'appel
aboutisse ou non. Le releve n'empeche rien par defaut ; `--bloquer` leve une
`OSError` a la place, pour voir ce que la suite vaut sans reseau.

    python -m scripts.measure_tests_reseau
    python -m scripts.measure_tests_reseau --bloquer tests/test_governance.py

Sortie : `mesures/tests-reseau.json` ({test: [hotes]}).

Limite : seuls les appels qui passent par `socket` de Python sont vus. Un client
qui porte sa propre pile (`curl_cffi`, donc yfinance) ne l'est pas.

Releve du 2026-12-21, suite entiere avant correction : 6 tests sur 10 569
sortaient, tous vers `www.sec.gov`, tous dans `tests/test_governance.py` par la
meme fabrique `_service`. La file disait la CI sans acces sortant : les machines
GitHub en ont un, et le resultat dependait de la reponse de la SEC.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import sys
from pathlib import Path

import pytest

SORTIE = Path("mesures/tests-reseau.json")


def _local(host: object) -> bool:
    if host in (None, "", "localhost"):
        return True
    texte = host.decode() if isinstance(host, bytes) else str(host)
    try:
        ip = ipaddress.ip_address(texte.split("%")[0])
    except ValueError:
        return texte == "localhost"
    return ip.is_loopback or ip.is_unspecified


class Releve:
    def __init__(self, bloquer: bool) -> None:
        self.bloquer = bloquer
        self.courant = "(hors test)"
        self.vus: dict[str, set[str]] = {}

    def noter(self, host: object) -> None:
        if _local(host):
            return
        texte = host.decode() if isinstance(host, bytes) else str(host)
        self.vus.setdefault(self.courant, set()).add(texte)
        if self.bloquer:
            raise OSError(f"reseau bloque par la mesure : {texte}")

    def installer(self) -> None:
        resoudre = socket.getaddrinfo
        connecter = socket.socket.connect

        def getaddrinfo(host, *args, **kwargs):
            self.noter(host)
            return resoudre(host, *args, **kwargs)

        def connect(sock, address):
            if isinstance(address, tuple):
                self.noter(address[0])
            return connecter(sock, address)

        socket.getaddrinfo = getaddrinfo
        socket.socket.connect = connect

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.courant = item.nodeid
        yield
        self.courant = "(hors test)"


def main(argv: list[str]) -> int:
    bloquer = "--bloquer" in argv
    cibles = [a for a in argv if a != "--bloquer"] or ["tests"]
    releve = Releve(bloquer)
    releve.installer()
    code = pytest.main(
        [*cibles, "-m", "not network", "-q", "-p", "no:cacheprovider"],
        plugins=[releve],
    )
    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(
        json.dumps({k: sorted(v) for k, v in releve.vus.items()}, indent=1),
        encoding="utf-8",
    )
    fichiers = {k.split("::")[0] for k in releve.vus}
    print(f"tests qui sortent : {len(releve.vus)} dans {len(fichiers)} fichiers")
    return int(code)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
