"""D254 — ce que le journal MCP et le cache disque accumulent VRAIMENT.

Rejouable, sans reseau, sans base, sans production. Deux sections :

1. **F26** — le budget du journal `mcp_call_log`, depuis les volumes deja
   mesures en 23-0 ; et la contrainte que l'audit n'a pas vue : la table est
   EN AJOUT SEUL par trigger, donc la purge qu'il propose n'est pas applicable
   sans toucher a la piste d'audit.
2. **F249** — ce que le cache disque d'edgartools contient sur CETTE machine,
   par repertoire. Les fichiers ne sont JAMAIS deserialises : un pickle est du
   code, et le deserialiser serait executer ce que la SEC a servi.

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d254_journal_et_cache
"""

from __future__ import annotations

import collections
import pathlib

# Mesures de la Phase 0 du journal (`docs/phase0/journal-mcp.md`), recopiees
# ici pour que le budget se recalcule sans relire le document.
APPELS_MEDIANE_PAR_JOUR = 37
APPELS_PIC_PAR_JOUR = 476
REPONSE_MEDIANE_OCTETS = 6_461
REPONSE_MAX_OCTETS = 194_066
PLAFOND_TRANSPORT_OCTETS = 200 * 1024


def mesure_budget_du_journal() -> None:
    print("=== F26 — ce que le journal coute par jour, puis par an ===")
    print()
    print(f"{'regime':<34}{'par jour':>14}{'par an':>14}")
    cas = (
        ("mediane (37 appels x 6 461 o)", APPELS_MEDIANE_PAR_JOUR, REPONSE_MEDIANE_OCTETS),
        ("pic d'appels, reponse mediane", APPELS_PIC_PAR_JOUR, REPONSE_MEDIANE_OCTETS),
        ("pic d'appels, reponse maximale", APPELS_PIC_PAR_JOUR, REPONSE_MAX_OCTETS),
    )
    for nom, appels, octets in cas:
        jour = appels * octets
        print(
            f"{nom:<34}{jour / 1024 / 1024:>11.2f} Mo"
            f"{jour * 365 / 1024 / 1024 / 1024:>11.2f} Go"
        )
    print()
    print("Le pire cas absolu n'est pas le regime courant : il suppose 476 appels")
    print("servant chacun 194 Ko. Le regime courant tient dans 87 Mo par an.")
    print("Mais RIEN ne borne le pire cas, et c'est ce que le constat nomme.")


def mesure_contrainte_ajout_seul() -> None:
    print()
    print("=== F26 bis — la contrainte que l'audit n'a pas vue ===")
    print()
    chemin = pathlib.Path("app/db/models.py")
    texte = chemin.read_text(encoding="utf-8")
    debut = texte.find("class McpCallLog")
    bloc = texte[debut : debut + 2000] if debut >= 0 else ""
    ajout_seul = "audit_append_only" in bloc
    hors_chaine = "HORS de `audit_chain`" in bloc
    print(f"table en ajout seul par trigger : {ajout_seul}")
    print(f"hors de la chaine d'audit       : {hors_chaine}")
    print()
    print("L'audit propose « quota par appelant et budget d'octets par jour sur le")
    print("journal », puis une purge. Deux obstacles, mesures et non supposes :")
    print()
    print("  1. IL N'Y A PAS D'APPELANT. Le journal n'a aucune colonne d'appelant,")
    print("     et le serveur MCP n'en distingue qu'un : la cle partagee. Un quota")
    print("     « par appelant » n'est pas exprimable sur ce schema.")
    print("  2. LA PURGE CONTREDIT LE TRIGGER. `audit_append_only` interdit le")
    print("     DELETE par construction, et c'est voulu. Purger demanderait de")
    print("     lever la garantie d'ajout seul d'une piste d'audit — une decision")
    print("     qui ne se prend pas au detour d'un correctif de volume.")
    print()
    print("Le seul levier licite sans toucher ni au schema ni au trigger est donc")
    print("A L'ECRITURE : cesser de garder le CORPS au-dela d'un budget, en gardant")
    print("chemin, taille et empreinte. Mais `body = NULL` porte DEJA deux sens")
    print("(refus au-dessus du plafond, octets non textuels) : un troisieme sens")
    print("sous le meme NULL serait l'ambiguite que ce depot proscrit partout.")
    print("Distinguer demande une COLONNE, donc un ALTER sur une table peuplee,")
    print("donc une migration a la main — ce que ce depot ne sait pas faire seul.")


def mesure_cache_disque() -> None:
    print()
    print("=== F249 — ce que le cache disque d'edgartools contient ===")
    print()
    try:
        import edgar
    except Exception as erreur:  # pragma: no cover - edgartools absent
        print(f"edgartools absent : {type(erreur).__name__}")
        return

    print(f"edgartools                      : {getattr(edgar, '__version__', '?')}")
    print(f"stockage local actif            : {edgar.is_using_local_storage()}")
    print(f"stockage nuage actif            : {edgar.is_cloud_storage_enabled()}")
    repertoire = pathlib.Path(str(edgar.get_cache_directory()))
    print(f"repertoire                      : {repertoire}")
    if not repertoire.exists():
        print("n'existe pas : rien a mesurer sur cette machine.")
        return

    comptes: collections.Counter[str] = collections.Counter()
    poids: collections.Counter[str] = collections.Counter()
    for fichier in repertoire.rglob("*"):
        if fichier.is_file():
            dossier = fichier.parent.relative_to(repertoire).as_posix() or "(racine)"
            comptes[dossier] += 1
            poids[dossier] += fichier.stat().st_size
    print()
    print(f"{'dossier':<24}{'fichiers':>10}{'poids':>12}{'moyenne':>12}")
    for dossier, nombre in comptes.most_common(10):
        print(
            f"{dossier:<24}{nombre:>10}{poids[dossier] / 1024:>9.2f} Ko"
            f"{poids[dossier] / nombre:>9.0f} o"
        )
    print()
    print("Le constat annonce « des soumissions SGML entieres, sans plafond ».")
    print("Ce n'est pas ce que cette installation ecrit : le stockage local, qui")
    print("garde les soumissions, est ETEINT. Ce qui grossit est le cache")
    print("d'ancres de `edgar.proxy.html_extractor` — notre chemin gouvernance —")
    print("et ce sont des marqueurs de quelques dizaines d'octets.")
    print()
    print("Ce qui reste reel n'est donc pas le POIDS mais le NOMBRE de fichiers :")
    print("rien ne le borne, et il grandit a chaque document lu. Eteindre ce cache")
    print("ferait relire le HTML a chaque lecture de gouvernance — un echange, pas")
    print("un correctif gratuit, et son cout n'est pas mesure ici.")


def main() -> None:
    mesure_budget_du_journal()
    mesure_contrainte_ajout_seul()
    mesure_cache_disque()


if __name__ == "__main__":
    main()
