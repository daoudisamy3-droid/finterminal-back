"""R137 — l'inventaire des travaux planifiés : source, cadence, seuil, dernier succès, action en cas d'échec.

Deux temps, rejouables, sans réseau ni base.

    # 1. relire le bloc `freshness` du MCP `health` et le recopier (a la main,
    #    champs listes dans `docs/phase0/inventaire-travaux-health.json`)
    # 2. croiser avec le code et rendre l'inventaire
    .venv/Scripts/python -m scripts.measure_inventaire_travaux

Ce qui est lu, et où :

* les travaux : `JOBS`, `WITNESS` et `WATCHDOG` de `app.services.scheduled_refresh`
  (cadence, `min_interval_days`, lieu, étapes) — pas `docs/inventaire.md`, qui
  n'en est qu'une copie ;
* les seuils : `config.FRESHNESS_MAX_AGE_DAYS`, et l'écart maximal entre deux
  déclenchements par `max_interval_between_runs` ;
* ce que le surveillant juge : `_FRESHNESS_SOURCES` de `app.routes.health`, que
  `scripts.check_schedules` lit par `_freshness()` ;
* le dernier succès : le gel du MCP `health`, jamais un journal Railway.

Critère fixé d'avance : **chaque jeu servi a une cadence (ou une décision écrite
qui dit pourquoi il n'en a pas), un seuil, et un surveillant** (règle 3 de la
doctrine). Les trous se nomment, ils ne se comblent pas dans ce lot. Le script
sort en 1 quand un jeu manque de seuil ou de surveillant sans décision écrite,
quand une décision écrite ne tient plus (l'étape citée a disparu du travail
parent), ou quand le gel de `health` ne porte pas les mêmes jeux que le code ;
en 0 sinon, trous nommés compris.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE0 = ROOT / "docs" / "phase0"
GEL_HEALTH = PHASE0 / "inventaire-travaux-health.json"
SORTIE_JSON = PHASE0 / "inventaire-travaux.json"
SORTIE_MD = PHASE0 / "inventaire-travaux.md"

# Jeux écrits par une SECONDE étape d'un travail déjà planifié : ils n'ont pas
# de cadence propre, la décision est écrite dans `app/config.py` (commentaire de
# leur seuil). `(travail parent, module de l'étape)` : le script vérifie que
# l'étape figure bien dans le parent, sinon la décision ne tient plus.
SECONDE_ETAPE: dict[str, tuple[str, str]] = {
    "yahoo_line_watch": ("estimates", "scripts.watch_yahoo_lines"),
    "offexchange_short_share": (
        "discovery_market",
        "scripts.refresh_offexchange_short_share",
    ),
    "fund_close_check": ("fund_valuation", "scripts.check_fund_closes"),
    "eia_coal": ("worldbank_wdi", "scripts.refresh_eia_coal"),
    "climat_oni": ("bis", "scripts.refresh_climat_oni"),
    # R152 : TROISIÈME étape de `bis` ; le contrôle est le même (l'étape
    # figure dans le parent), le nom du dictionnaire date d'avant.
    "fao_food_prices": ("bis", "scripts.refresh_fao_food_prices"),
    # R154 : QUATRIÈME étape de `bis`, même contrôle.
    "faostat_production": ("bis", "scripts.refresh_faostat_production"),
    # R162 : TROISIÈME étape de `worldbank_wdi`, même contrôle.
    "usgs_minerals": ("worldbank_wdi", "scripts.refresh_usgs_minerals"),
    # R171 : SECONDE étape de `valuation_multiples`, même contrôle.
    "futures_curve": ("valuation_multiples", "scripts.refresh_futures_curve"),
}
# Saisie à la main par Daoudi, par construction : aucun cron n'a de sens.
SAISIE_HUMAINE = {"transactions_entry"}
# Écrits par le service API LUI-MÊME, à chaque heure pleine (D310-2a) : leur
# compteur vit dans la mémoire de ce processus, aucun cron ne peut le lire.
ECRIT_PAR_LE_SERVICE = {"source_call_hours": "app/services/source_call_hours.py"}
# Jeux entrés dans le code APRÈS le gel de `health` : le gel est un relevé de
# production, on n'y invente pas une ligne que la production ne sert pas
# encore. Nommés en constat ; le gel relu après déploiement, on les retire ici.
HORS_GEL = {
    "source_call_hours": "D310-2a, entre apres le gel",
    "imf_fiscal": "R149-1, entre apres le gel ; son service cron reste a creer",
    "eia_coal": "R149-5b, entre apres le gel ; seconde etape de worldbank_wdi",
    "climat_oni": "R151, entre apres le gel ; seconde etape de bis",
    "fao_food_prices": "R152, entre apres le gel ; troisieme etape de bis",
    "faostat_production": "R154, entre apres le gel ; quatrieme etape de bis",
    "usgs_minerals": "R162, entre apres le gel ; troisieme etape de worldbank_wdi",
    "futures_curve": "R171, entre apres le gel ; seconde etape de valuation_multiples",
}


def _jours(ecart) -> int | None:
    return None if ecart is None else ecart.days


def construire() -> dict:
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from app.services.scheduled_refresh import (
        JOBS,
        WATCHDOG,
        WITNESS,
        max_interval_between_runs,
    )

    gel = json.loads(GEL_HEALTH.read_text(encoding="utf-8"))
    sante = gel["freshness"]
    seuils = config.FRESHNESS_MAX_AGE_DAYS
    par_jeu = {j.dataset: j for j in JOBS.values()}
    problemes: list[str] = []

    ecarts = (set(sante) ^ set(_FRESHNESS_SOURCES)) - (
        set(HORS_GEL) - set(sante)
    )
    if ecarts:
        problemes.append(
            "le gel de `health` et `_FRESHNESS_SOURCES` ne portent pas les memes jeux : "
            f"{sorted(ecarts)}"
        )
    for jeu in sorted(set(HORS_GEL) & set(sante)):
        problemes.append(f"{jeu} : present dans le gel, le retirer de HORS_GEL")

    lignes = []
    for jeu in sorted(set(seuils) | set(par_jeu)):
        job = par_jeu.get(jeu)
        vu = sante.get(jeu, {})
        seuil = seuils.get(jeu)
        surveille = jeu in _FRESHNESS_SOURCES
        decision = None
        if job is None:
            if jeu in SECONDE_ETAPE:
                parent, etape = SECONDE_ETAPE[jeu]
                etapes = [e[0] for e in JOBS[parent].steps]
                if etape in etapes:
                    decision = f"seconde etape de `{parent}` (`{etape}`)"
                else:
                    problemes.append(f"{jeu} : l'etape `{etape}` n'est plus dans `{parent}`")
            elif jeu in SAISIE_HUMAINE:
                decision = "saisie humaine : aucun cron n'a de sens"
            elif jeu in ECRIT_PAR_LE_SERVICE:
                decision = (
                    "ecrit par le service API a chaque heure pleine "
                    f"(`{ECRIT_PAR_LE_SERVICE[jeu]}`)"
                )
        elif job.cron is None:
            decision = (
                f"manuel, sur le {job.where}, au moins tous les {job.min_interval_days} j"
            )
        ecart = _jours(max_interval_between_runs(job.cron)) if job and job.cron else None
        derniere = vu.get("last_run")
        ligne = {
            "jeu": jeu,
            "travail": job.name if job else None,
            "cron": job.cron if job else None,
            "ou": job.where if job else None,
            "min_interval_days": job.min_interval_days if job else None,
            "ecart_max_jours": ecart,
            "seuil_jours": seuil,
            "surveille_par_le_surveillant": surveille,
            "decision_ecrite": decision,
            "age_jours": vu.get("age_days"),
            "perime": vu.get("stale"),
            "raison_absence": vu.get("unavailable_reason"),
            "passage_attendu_constate": vu.get("expected_run_observed"),
            "dernier_passage": derniere,
            "declare_le": job.declared_on.isoformat() if job and job.declared_on else None,
        }
        trous = []
        if seuil is None:
            trous.append("sans seuil")
        if not surveille:
            trous.append("hors surveillant")
        if job is None and decision is None:
            trous.append("sans cadence ni decision ecrite")
        if ecart is not None and seuil is not None and seuil <= ecart:
            trous.append(f"seuil {seuil} j <= ecart max {ecart} j entre deux passages")
        ligne["trous"] = trous
        lignes.append(ligne)
        problemes += [f"{jeu} : {t}" for t in trous]

    surveillants = []
    for job in (WATCHDOG, WITNESS):
        vu = gel[job.name]
        surveillants.append(
            {
                "travail": job.name,
                "cron": job.cron,
                "passage_attendu_constate": vu["expected_run_observed"],
                "dernier_passage": vu["last_run"],
            }
        )

    constats = [
        f"`{jeu}` : absent du gel de `health` ({raison}), a relire au MCP apres deploiement"
        for jeu, raison in sorted(HORS_GEL.items())
        if jeu not in sante
    ]
    for l in lignes:
        d = l["dernier_passage"]
        if d and d["outcome"] == "failed":
            constats.append(
                f"`{l['jeu']}` : dernier passage en ECHEC (code {d['exit_code']}, "
                f"{d['started_at']}), age {l['age_jours']} j pour un seuil de {l['seuil_jours']} j"
            )
        if l["passage_attendu_constate"] is False:
            constats.append(
                f"`{l['jeu']}` : le passage attendu n'est PAS constate "
                f"(dernier : {d['started_at'] if d else 'aucun'})"
            )
        if l["perime"]:
            constats.append(
                f"`{l['jeu']}` : perime ({l['age_jours']} j > {l['seuil_jours']} j)"
            )
        if l["raison_absence"] == "no_rows" and l["dernier_passage"] is None and l["cron"]:
            constats.append(
                f"`{l['jeu']}` : aucune ligne servie et aucun passage journalise "
                f"(travail declare le {l['declare_le']} : normal tant que le premier "
                "passage attendu n'a pas eu lieu)"
            )
    return {
        "lu_le": gel["lu_le"],
        "nb_jeux": len(lignes),
        "nb_travaux_planifies": sum(1 for l in lignes if l["cron"]),
        "lignes": lignes,
        "surveillants": surveillants,
        "constats": constats,
        "problemes": problemes,
    }


def rendre_md(m: dict) -> str:
    def cel(v):
        return "—" if v is None else str(v)

    out = [
        "# R137 — l'inventaire des travaux planifiés",
        "",
        f"Dérivé de `app.services.scheduled_refresh` et de `config.FRESHNESS_MAX_AGE_DAYS`, "
        f"croisé avec le bloc `freshness` du MCP `health` lu le {m['lu_le']} "
        "(`docs/phase0/inventaire-travaux-health.json`). Rejouable : "
        "`.venv/Scripts/python -m scripts.measure_inventaire_travaux`. Lecture seule.",
        "",
        f"**{m['nb_jeux']} jeux surveillés, dont {m['nb_travaux_planifies']} avec un cron Railway.** "
        f"Critère (règle 3 de la doctrine) : cadence ou décision écrite, seuil, surveillant → "
        f"**{len(m['problemes'])} trou(s)** à ce relevé.",
        "",
        "## Un jeu par ligne",
        "",
        "| Jeu | Travail | Cron (UTC) | Écart max | Seuil | Âge | Dernier passage | Attendu constaté | Décision écrite |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for l in m["lignes"]:
        d = l["dernier_passage"]
        dernier = f"{d['outcome']} {d['started_at'][:16]}" if d else "—"
        age = cel(l["age_jours"]) + (" ⚠" if l["perime"] else "")
        if l["raison_absence"]:
            age = l["raison_absence"]
        ecart = "—" if l["ecart_max_jours"] is None else f"{l['ecart_max_jours']} j"
        out.append(
            f"| `{l['jeu']}` | {cel(l['travail'])} | {cel(l['cron'])} | {ecart} | "
            f"{cel(l['seuil_jours'])} j | {age} | {dernier} | {cel(l['passage_attendu_constate'])} | "
            f"{cel(l['decision_ecrite'])} |"
        )
    out += ["", "## Les surveillants", ""]
    for s in m["surveillants"]:
        d = s["dernier_passage"]
        out.append(
            f"* `{s['travail']}` (`{s['cron']}`) : attendu constaté = {s['passage_attendu_constate']} ; "
            f"dernier passage {d['outcome']} le {d['started_at']}, code de sortie {d['exit_code']}"
            + (f" — {d['reason']}" if d.get("reason") else "")
        )
    out += [
        "",
        "**Ce que fait le surveillant en cas d'échec** (`scripts/check_schedules.py`) : il sort en "
        "code 1 quand un jeu est périmé, jamais lancé, ou qu'un passage attendu manque ou a échoué ; "
        "le service Railway passe alors au rouge. L'arriéré amont sort en 0, compté et nommé. Le "
        "témoin de 12:00 UTC rougit si le surveillant s'est tu. **Aucun code d'`app/` ni des "
        "scripts de travaux n'envoie de message** (recherche `telegram|smtplib|webhook` : "
        "seuls `scripts/check_services.py` et `scripts/report_output.py` en parlent, et "
        "l'envoi appartient au pilote du poste) : un service rouge ne prévient personne "
        "qui ne regarde pas Railway.",
        "",
        "## Ce que ce relevé trouve",
        "",
    ]
    out += [f"* {c}" for c in m["constats"]] or ["* rien"]
    out += [
        "",
        "## Décisions qui ne sont pas à l'agent",
        "",
        "* **Une alerte qui sorte de Railway** (courriel, Telegram) : aujourd'hui seul un service rouge "
        "dans l'interface signale une panne. Un jeton Railway en lecture ou un envoi sortant est une "
        "décision de Daoudi : ticket `arbitrage`.",
        "* Aucun trou n'est comblé dans ce lot ; ils sont nommés ci-dessus.",
        "",
    ]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    m = construire()
    SORTIE_JSON.write_text(
        json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    SORTIE_MD.write_text(rendre_md(m), encoding="utf-8")
    sys.stdout.write(
        f"{m['nb_jeux']} jeux, {m['nb_travaux_planifies']} planifies, "
        f"{len(m['constats'])} constats, {len(m['problemes'])} trous\n"
    )
    for p in m["problemes"]:
        sys.stdout.write(f"TROU : {p}\n")
    return 1 if m["problemes"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
