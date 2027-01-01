"""Le contrôle qui compare les jobs déclarés aux services qui les lancent.

Un service cron Railway ne se versionne pas (`docs/scheduled-refreshes.md` §6) :
la seule partie de la chaîne qui ne passe par aucune revue de code est celle qui
décide si le code tourne. Mesuré deux fois — le 2026-11-26 sur six jobs, le
2026-12-02 sur deux de plus — et la seconde fois quatre jours après que le trou
ait été bouché.

Ici on teste la partie qui JUGE, pas celle qui parle à Railway : cette suite
tourne en CI, où le dépôt interdit tout secret par décision écrite
(`.github/workflows/tests.yml`).
"""

from __future__ import annotations

from datetime import date

from app.services.scheduled_refresh import WATCHDOG, WITNESS, iter_scheduled
from scripts.check_services import Ecart, comparer, job_de_commande, references


def _job(nom: str, *, cron: str | None, steps: tuple[tuple[str, ...], ...] | None = None):
    """Un `Job` réel, pas un double : la comparaison lit `cron` et `steps`."""
    from app.services.scheduled_refresh import Job

    return Job(
        name=nom,
        dataset=nom,
        steps=steps or ((f"scripts.refresh_{nom}",),),
        min_interval_days=1,
        where="railway",
        cron=cron,
        lock_key=1,
        purpose="test",
        declared_on=date(2026, 11, 24),
    )


def _cmd(nom: str) -> str:
    return f"python -m scripts.scheduled_refresh --job {nom}"


# --------------------------------------------------------------- l'appariement


def test_a_declared_job_with_no_service_is_MANQUANT():
    ecarts = comparer({"tenk_sections": _job("tenk_sections", cron="0 5 * * 6")}, [])
    assert [e.verdict for e in ecarts] == ["MANQUANT"]
    assert ecarts[0].job == "tenk_sections"
    assert ecarts[0].service is None


def test_the_match_is_on_the_JOB_name_never_the_service_name():
    """Le doc §6.c-terdecies prescrivait `cron-insiders` ; le service réellement
    créé s'appelle `cron-discovery-insiders`. Les deux sont justes, et comparer
    les noms de services aurait crié sur un service sain."""
    jobs = {"discovery_insiders": _job("discovery_insiders", cron="0 5 * * 0")}
    services = [("cron-discovery-insiders", _cmd("discovery_insiders"), "0 5 * * 0")]
    assert comparer(jobs, services) == []


def test_a_watcher_is_matched_by_its_MODULE_since_it_carries_no_job_flag():
    """`cron-watchdog` lance `python -m scripts.check_schedules`, sans `--job` :
    les deux veilleurs vivent hors du registre `JOBS`. Sans ce second mode
    d'appariement ils seraient ORPHELINS tous les deux."""
    jobs = {"watchdog": WATCHDOG}
    services = [("cron-watchdog", "python -m scripts.check_schedules", "0 6 * * *")]
    assert comparer(jobs, services) == []


def test_a_command_matching_nothing_is_ORPHELIN():
    """L'erreur réelle du 2026-12-02 : le service du témoin a été créé avec
    `--job watchdog_witness`, un nom que `JOBS.get()` ne résout pas puisque
    WITNESS est déclaré hors du registre. Il aurait échoué à son premier
    passage."""
    services = [("cron-watchdog-witness", _cmd("watchdog_witness"), "0 12 * * *")]
    ecarts = comparer({}, services)
    assert [e.verdict for e in ecarts] == ["ORPHELIN"]
    assert ecarts[0].service == "cron-watchdog-witness"
    assert ecarts[0].job is None


def test_job_de_commande_reads_the_flag_then_the_module_then_gives_up():
    jobs = {"tenk_sections": _job("tenk_sections", cron="0 5 * * 6"), "watchdog": WATCHDOG}
    assert job_de_commande(_cmd("tenk_sections"), jobs) == "tenk_sections"
    assert job_de_commande("python -m scripts.check_schedules", jobs) == "watchdog"
    assert job_de_commande("uvicorn app.main:app", jobs) is None
    assert job_de_commande(None, jobs) is None
    assert job_de_commande("", jobs) is None


# ------------------------------------------------- le piège des non-crons


def test_the_FOUR_non_cron_services_are_never_reported():
    """`finterminal-back`, `finterminal-front`, `Postgres` et `Redis` n'ont pas
    de cadence. Les signaler ORPHELINS serait l'alarme permanente que la spec
    pose en contre-but — et elle partirait chaque jour, sur quatre lignes."""
    services = [
        ("finterminal-back", "uvicorn app.main:app", None),
        ("finterminal-front", None, None),
        ("Postgres", None, None),
        ("Redis", None, None),
    ]
    assert comparer({}, services) == []


# ------------------------------------------------------------- les verdicts


def test_a_service_carrying_the_command_without_a_schedule_is_SANS_HORAIRE():
    """Le §6.c-ter documente l'ordre payé le 2026-10-02 — `startCommand` puis
    `cronSchedule` — qui laisse une fenêtre où le service existe sans heure. Il
    lance la bonne commande et ne se déclenchera jamais."""
    jobs = {"tenk_sections": _job("tenk_sections", cron="0 5 * * 6")}
    services = [("cron-tenk-sections", _cmd("tenk_sections"), None)]
    ecarts = comparer(jobs, services)
    assert [e.verdict for e in ecarts] == ["SANS HORAIRE"]
    assert ecarts[0].job == "tenk_sections"
    assert ecarts[0].service == "cron-tenk-sections"


def test_a_differing_cadence_is_reported_and_the_CODE_is_the_reference():
    """Le code est relu, le champ Railway ne l'est par personne : rien
    aujourd'hui ne garantit que les deux coïncident."""
    jobs = {"tenk_sections": _job("tenk_sections", cron="0 5 * * 6")}
    services = [("cron-tenk-sections", _cmd("tenk_sections"), "0 4 * * 6")]
    ecarts = comparer(jobs, services)
    assert [e.verdict for e in ecarts] == ["CADENCE DIVERGENTE"]
    assert "0 5 * * 6" in ecarts[0].detail


def test_the_SAME_cadence_written_differently_is_not_a_divergence():
    """Comparaison sur les champs normalisés (`cron_fields`), pas sur la chaîne :
    une plage et la liste équivalente sont la même cadence.

    Les noms de jours (`SUN`) ne sont PAS acceptés par le parseur du dépôt, et
    c'est volontaire — `cron_fields` ne lit que du numérique. Posés côté
    Railway ils sortent en `CADENCE ILLISIBLE`, ce qui est le bon signal : il
    faut aller regarder, pas supposer une équivalence."""
    jobs = {"discovery_market": _job("discovery_market", cron="0 23 * * 1-5")}
    services = [("cron-discovery-market", _cmd("discovery_market"), "0 23 * * 1,2,3,4,5")]
    assert comparer(jobs, services) == []


def test_TWO_services_launching_the_same_job_is_EN_DOUBLE():
    """Personne n'y avait pensé, et l'effet est un double passage qui écrit
    deux fois dans la même table."""
    jobs = {"estimates": _job("estimates", cron="0 22 * * *")}
    ecarts = comparer(
        jobs,
        [
            ("cron-estimates", _cmd("estimates"), "0 22 * * *"),
            ("cron-estimates-bis", _cmd("estimates"), "0 22 * * *"),
        ],
    )
    assert [e.verdict for e in ecarts] == ["EN DOUBLE"]
    assert "cron-estimates-bis" in ecarts[0].detail


def test_an_UNREADABLE_cadence_reports_that_service_and_does_not_sink_the_run():
    """`cron_fields` lève sur un champ saisi à la main. Le contrôle entier ne
    doit pas tomber : le service fautif est signalé, et le service sain qui
    suit est jugé normalement."""
    jobs = {
        "estimates": _job("estimates", cron="0 22 * * *"),
        "tenk_sections": _job("tenk_sections", cron="0 5 * * 6"),
    }
    services = [
        ("cron-estimates", _cmd("estimates"), "n'importe quoi"),
        ("cron-tenk-sections", _cmd("tenk_sections"), "0 5 * * 6"),
    ]
    ecarts = comparer(jobs, services)  # ne lève pas
    assert [e.verdict for e in ecarts] == ["CADENCE ILLISIBLE"]
    assert ecarts[0].service == "cron-estimates"


# --------------------------------------------------------------- le périmètre


def test_references_covers_the_seventeen_scheduled_jobs_PLUS_the_two_watchers():
    """Le périmètre est l'endroit où ce chantier avait DÉJÀ tort une fois : la
    première version du design oubliait les deux veilleurs, donc la moitié de
    sa propre preuve. L'égalité est exacte et littérale pour qu'ajouter un job
    à cadence sans toucher ce test soit impossible."""
    assert set(references()) == {
        "b3_market_cap",
        "b3_universe",
        "bis",
        "cvm_bresil",
        "discovery_insiders",
        "discovery_market",
        "estimates",
        "eurostat",  # P24 / R130, quotidien 10:30 UTC
        "exclusions",
        "fails_to_deliver",
        "foreign_reports",
        "fund_valuation",
        "imf_fiscal",  # R149-1 / P25, mardi 04:30 UTC
        "insider_lines",  # D299-2a, dimanche 05:30 UTC
        "macro_regime_stress",
        "ofr",
        "presented_statements",
        "proxy_contests",
        "revenue_segments",
        "sector_markets",  # P30 étape 2, séances de Paris 18:15 UTC
        "tenk_sections",
        "thirteenf",
        "treasury_fiscal",
        "universe",
        "valuation_multiples",
        "worldbank_wdi",
        "watchdog",
        "watchdog_witness",
    }
    assert len(references()) == len(list(iter_scheduled())) + 2
    assert references()["watchdog"] is WATCHDOG
    assert references()["watchdog_witness"] is WITNESS


def test_a_job_without_a_cadence_is_out_of_scope():
    """`quarterly_bulk` est manuel par décision écrite (§7) : lui reprocher
    l'absence de service serait réparer une décision."""
    assert "quarterly_bulk" not in references()


def test_the_real_registry_against_the_real_services_is_clean():
    """Le constat du 2026-12-03 : les 19 choses planifiées ont leur service.
    Les cadences viennent du code, les commandes du patron réel."""
    services = [
        (f"cron-{job.name.replace('_', '-')}", _cmd(job.name), job.cron)
        for job in references().values()
        if job.name not in ("watchdog", "watchdog_witness")
    ] + [
        ("cron-watchdog", "python -m scripts.check_schedules", WATCHDOG.cron),
        ("cron-watchdog-witness", "python -m scripts.check_watchdog", WITNESS.cron),
        ("finterminal-back", "uvicorn app.main:app", None),
        ("Postgres", None, None),
    ]
    assert comparer(references(), services) == []


def test_an_Ecart_is_hashable_and_carries_four_fields():
    e = Ecart("MANQUANT", "tenk_sections", None, "détail")
    assert (e.verdict, e.job, e.service, e.detail) == (
        "MANQUANT",
        "tenk_sections",
        None,
        "détail",
    )
    assert e == Ecart("MANQUANT", "tenk_sections", None, "détail")


# ---------------------------------------------------------------------------
# La lecture de Railway et la sortie en ligne de commande
#
# Cette moitié n'est pas testable en CI : elle a besoin d'un jeton, et le dépôt
# interdit tout secret dans son workflow par décision écrite. Elle est donc
# séparée du jugement, et ce qu'on teste ici est tout ce qui peut l'être sans
# réseau — le filtrage d'environnement, les codes de sortie, et le fait que le
# jeton ne sorte jamais.
# ---------------------------------------------------------------------------


def _reponse(*instances: dict) -> dict:
    return {
        "project": {
            "services": {
                "edges": [
                    {
                        "node": {
                            "id": "1",
                            "name": "cron-x",
                            "serviceInstances": {"edges": [{"node": i} for i in instances]},
                        }
                    }
                ]
            }
        }
    }


def test_only_the_asked_environment_is_read(monkeypatch):
    """Un service d'un AUTRE environnement ferait passer un cron de
    pré-production pour le vrai, et le contrôle dirait « tout va bien »."""
    from scripts import check_services

    monkeypatch.setattr(
        check_services,
        "_appel",
        lambda requete, variables, jeton: _reponse(
            {"environmentId": "PROD", "startCommand": "a", "cronSchedule": "0 5 * * 6"},
            {"environmentId": "AUTRE", "startCommand": "b", "cronSchedule": "0 9 * * 6"},
        ),
    )
    services = check_services.lire_services(
        projet="p", environnement="PROD", jeton="t"
    )
    assert services == [("cron-x", "a", "0 5 * * 6")]


def test_an_unreachable_railway_is_code_2_never_code_0(monkeypatch):
    """« Illisible » ne doit jamais se confondre avec « rien à signaler » : un
    contrôle aveugle qui sort en 0 est pire que pas de contrôle."""
    from scripts import check_services

    def _boum(**_):
        raise OSError("réseau coupé")

    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "t")
    monkeypatch.setattr(check_services, "lire_services", _boum)
    assert check_services.main(["--projet", "p", "--environnement", "e"]) == 2


def test_the_token_never_reaches_the_output(monkeypatch, caplog):
    """Un message d'erreur de l'API peut contenir le jeton : il est retiré avant
    toute sortie. `install_secret_redaction()` protège les journaux du dépôt,
    pas une chaîne qu'on formate soi-même."""
    import logging

    from scripts import check_services

    def _boum(**_):
        raise RuntimeError("401 pour le jeton SECRET-XYZ")

    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "SECRET-XYZ")
    monkeypatch.setattr(check_services, "lire_services", _boum)
    with caplog.at_level(logging.INFO):
        assert check_services.main(["--projet", "p", "--environnement", "e"]) == 2
    tout = "\n".join(r.getMessage() for r in caplog.records)
    assert "SECRET-XYZ" not in tout
    assert "***" in tout


def test_a_MANQUANT_names_the_exact_command_and_only_variable_REFERENCES():
    """Le geste de réparation ne contient que des EXPRESSIONS DE RÉFÉRENCE :
    une valeur lue chez Railway finirait dans un message Telegram puis sur le
    disque dans `etat-pilote.json`."""
    from scripts.check_services import geste

    detail = geste("tenk_sections", "0 5 * * 6")
    assert "python -m scripts.scheduled_refresh --job tenk_sections" in detail
    assert "0 5 * * 6" in detail
    assert "${{Postgres.DATABASE_URL}}" in detail
    assert "postgres://" not in detail
    assert "RAILPACK" in detail and "NEVER" in detail


def test_main_is_quiet_and_returns_0_when_the_two_lists_agree(monkeypatch, caplog):
    import logging

    from scripts import check_services

    bons = [
        (f"cron-{j.name}", f"python -m scripts.scheduled_refresh --job {j.name}", j.cron)
        for j in check_services.references().values()
        if j.name not in ("watchdog", "watchdog_witness")
    ] + [
        ("cron-watchdog", "python -m scripts.check_schedules", "0 6 * * *"),
        ("cron-watchdog-witness", "python -m scripts.check_watchdog", "0 12 * * *"),
    ]
    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "t")
    monkeypatch.setattr(check_services, "lire_services", lambda **k: bons)
    with caplog.at_level(logging.INFO):
        assert check_services.main(["--projet", "p", "--environnement", "e"]) == 0
    assert "aucun écart" in "\n".join(r.getMessage() for r in caplog.records)


def test_the_token_is_read_from_the_railway_config(tmp_path):
    from scripts.check_services import jeton_du_poste

    conf = tmp_path / "config.json"
    conf.write_text('{"user": {"token": "abc123"}}', encoding="utf-8")
    assert jeton_du_poste(conf) == "abc123"


def test_a_config_without_a_token_raises_rather_than_returning_empty(tmp_path):
    """Rendre une chaîne vide enverrait un appel non authentifié, dont le 401
    ressemblerait à une panne de Railway."""
    import pytest

    from scripts.check_services import jeton_du_poste

    conf = tmp_path / "config.json"
    conf.write_text('{"user": {}}', encoding="utf-8")
    with pytest.raises(RuntimeError):
        jeton_du_poste(conf)


# ---------------------------------------------------------------------------
# Revue finale — les trous que les tests de la première passe ne voyaient pas
# ---------------------------------------------------------------------------


def test_the_REAL_registry_catches_the_command_the_CLI_CANNOT_resolve():
    """**L'erreur réelle du 2026-12-02, avec le VRAI registre.**

    Le premier test de ce défaut passait `comparer({}, …)` — un dictionnaire
    vide, qui n'est jamais l'appel de production. Avec `references()`, qui
    contient `watchdog_witness`, la commande fautive s'appariait et le contrôle
    rendait « aucun écart » : il ne détectait pas la panne qui l'a motivé.

    `scripts/scheduled_refresh.py` résout `--job` par `JOBS.get()`, et `JOBS`
    ne contient NI `watchdog` NI `watchdog_witness`. Un service qui les nomme
    par `--job` échoue donc à chaque passage.
    """
    ecarts = comparer(
        references(),
        [
            (
                "cron-watchdog-witness",
                "python -m scripts.scheduled_refresh --job watchdog_witness",
                "0 12 * * *",
            )
        ],
    )
    verdicts = [e.verdict for e in ecarts]
    assert "COMMANDE NON RÉSOLUE" in verdicts
    faute = next(e for e in ecarts if e.verdict == "COMMANDE NON RÉSOLUE")
    assert faute.service == "cron-watchdog-witness"
    assert "scripts.check_watchdog" in faute.detail
    # et le job reste sans service qui le lance vraiment
    assert "MANQUANT" in verdicts


def test_the_same_trap_on_the_other_watcher():
    ecarts = comparer(
        references(),
        [("cron-watchdog", "python -m scripts.scheduled_refresh --job watchdog", "0 6 * * *")],
    )
    faute = next(e for e in ecarts if e.verdict == "COMMANDE NON RÉSOLUE")
    assert "scripts.check_schedules" in faute.detail


def test_two_jobs_sharing_a_first_MODULE_need_their_arguments():
    """`scripts.refresh_discovery_metrics` est le premier pas de DEUX jobs à
    cadence — `discovery_market` (`--stage market`) et `discovery_insiders`
    (`--stage insiders`). Apparier sur le module seul donnait le premier des
    deux dans l'ordre du dictionnaire : un job déclaré sain et l'autre
    MANQUANT, pour un seul service, et le résultat dépendait de l'ordre de
    déclaration."""
    jobs = references()
    assert (
        job_de_commande("python -m scripts.refresh_discovery_metrics --stage insiders", jobs)
        == "discovery_insiders"
    )
    assert (
        job_de_commande("python -m scripts.refresh_discovery_metrics --stage market", jobs)
        == "discovery_market"
    )
    # ambigu : deux candidats, aucun argument pour trancher → on n'apparie pas
    assert job_de_commande("python -m scripts.refresh_discovery_metrics", jobs) is None


def test_reading_ZERO_services_is_code_2_never_nineteen_MANQUANT(monkeypatch):
    """La pire alarme que ce contrôle puisse produire. Déclencheur réaliste :
    `RAILWAY_ENV` périmé après recréation de l'environnement, ou une faute de
    frappe — personne ne relit ce fichier. « Lu, mais vide » n'est pas « tout
    est manquant »."""
    from scripts import check_services

    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "t")
    monkeypatch.setattr(check_services, "lire_services", lambda **k: [])
    assert check_services.main(["--projet", "p", "--environnement", "e"]) == 2


def test_services_that_match_NOTHING_at_all_is_also_code_2(monkeypatch):
    from scripts import check_services

    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "t")
    monkeypatch.setattr(
        check_services,
        "lire_services",
        lambda **k: [("truc", "uvicorn app.main:app", None), ("bidule", None, None)],
    )
    assert check_services.main(["--projet", "p", "--environnement", "e"]) == 2


def test_ONE_missing_job_among_matched_ones_is_still_code_1(monkeypatch, caplog):
    """Le garde-fou ci-dessus ne doit pas avaler un vrai MANQUANT."""
    import logging

    from scripts import check_services

    jobs = check_services.references()
    bons = [
        (f"cron-{j.name}", f"python -m scripts.scheduled_refresh --job {j.name}", j.cron)
        for j in jobs.values()
        if j.name not in ("watchdog", "watchdog_witness", "tenk_sections")
    ] + [
        ("cron-watchdog", "python -m scripts.check_schedules", "0 6 * * *"),
        ("cron-watchdog-witness", "python -m scripts.check_watchdog", "0 12 * * *"),
    ]
    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "t")
    monkeypatch.setattr(check_services, "lire_services", lambda **k: bons)
    with caplog.at_level(logging.INFO):
        assert check_services.main(["--projet", "p", "--environnement", "e"]) == 1
    tout = "\n".join(r.getMessage() for r in caplog.records)
    assert "MANQUANT" in tout and "tenk_sections" in tout


def test_an_ORPHELIN_detail_NEVER_echoes_the_start_command():
    """Un `startCommand` Railway s'écrit à la main dans l'interface, et le
    détail d'un écart part sur Telegram. Recopier la commande y poserait en
    clair, et pour toujours, une valeur que personne n'a relue."""
    secret = "FRED_API_KEY=cle-en-clair-0123456789 python -m scripts.inconnu"
    ecarts = comparer({}, [("cron-bidon", secret, "0 3 * * *")])
    assert [e.verdict for e in ecarts] == ["ORPHELIN"]
    detail = ecarts[0].detail
    assert "cle-en-clair-0123456789" not in detail
    assert "FRED_API_KEY" not in detail
    # ce qu'on garde : le module, qui est l'information utile
    assert "python -m scripts.inconnu" in detail


def test_an_ORPHELIN_without_a_readable_module_says_so_rather_than_showing_it():
    ecarts = comparer({}, [("cron-bidon", "bash -c 'curl -H x:SECRET'", "0 3 * * *")])
    assert "SECRET" not in ecarts[0].detail
    assert "aucun module" in ecarts[0].detail


def test_an_ORPHELIN_with_no_command_at_all_is_still_readable():
    ecarts = comparer({}, [("cron-bidon", None, "0 3 * * *")])
    assert [e.verdict for e in ecarts] == ["ORPHELIN"]
    assert "Aucune commande" in ecarts[0].detail
