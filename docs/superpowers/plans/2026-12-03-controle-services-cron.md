# Contrôle des services cron — plan d'implémentation

> **Pour un agent exécutant :** SOUS-SKILL REQUIS — utiliser
> `superpowers:subagent-driven-development` (recommandé) ou
> `superpowers:executing-plans` pour implémenter tâche par tâche. Les étapes
> sont des cases à cocher (`- [ ]`).

**But :** qu'un job de rafraîchissement déclaré à cadence sans service Railway
qui le lance soit nommé comme tel, le jour de sa fusion.

**Architecture :** deux contrôles complémentaires. **C** ajoute un verdict au
surveillant du nuage (`check_schedules.py`, 06:00 UTC), qui déduit de la base
qu'un job n'a jamais tourné — filet lent, sans secret. **D** est la vraie
comparaison : un script du dépôt back qui lit le registre des jobs sur
`origin/main` et la liste réelle des services par l'API GraphQL de Railway,
lancé par le pilote local, qui relaie sur Telegram — détecteur précoce, qui
dépend du poste branché.

**Pile :** Python 3.13, `urllib` de la bibliothèque standard (aucune dépendance
neuve), pytest. Dépôts `finterminal-back` et `finterminal-pilote`.

**Spec :** `2026-12-03-controle-services-cron-design.md` (même dossier). Le plan
argumente depuis la spec : les deux voyagent ensemble.

## Contraintes globales

- **Aucune dépendance neuve.** `cron_fields()` existe déjà
  (`app/services/scheduled_refresh.py:127`) et rend
  `tuple[frozenset[int], ...]` ; le dépôt refuse `croniter` pour cinq
  expressions (commentaire l. 75).
- **Aucun secret dans la CI.** `.github/workflows/tests.yml` n'a aucun secret et
  `gh secret list` est vide ; la partie qui parle à Railway n'est donc pas
  testable en CI et doit être séparée de la partie qui juge.
- **D ne lit JAMAIS la valeur d'une variable Railway.** Les valeurs partiraient
  sur Telegram puis sur disque dans `etat-pilote.json.file_sortante`.
  `install_secret_redaction()` protège les journaux, pas le texte relayé.
- **Le jeton** se lit dans `~/.railway/config.json` → `user.token`, en-tête
  `Authorization: Bearer`, sur `https://backboard.railway.com/graphql/v2`.
  Jamais journalisé, jamais dans un message.
- **Les identifiants de projet et d'environnement** sont des arguments, jamais
  des constantes du dépôt back.
- **Le code est la référence, Railway l'écart** : lui seul est relu.
- **Le contrôle ne crée, ne modifie et ne supprime aucun service.** Il nomme le
  geste. (§7 du doc des refresh.)
- **Format FR** dans tout texte servi à Daoudi.
- Aucun outil MCP ajouté, aucun compteur épinglé touché, aucune version de forme
  de cache bumpée, aucune ligne dans le `lifespan`.

## Points de vigilance

Cinq classes d'entrée que la spec implique sans qu'aucune de ses tâches les
exerce, la plus probable d'abord. Chacune reçoit son test dans la tâche qui
possède le code.

1. **Les quatre services qui ne sont pas des crons** (`finterminal-back`,
   `finterminal-front`, `Postgres`, `Redis`) : une règle `ORPHELIN` naïve les
   signalerait tous les quatre, chaque jour — l'alarme permanente que le §3 de
   la spec pose en contre-but. → test en tâche 2.
2. **Deux services qui lancent le MÊME job** : personne n'y a pensé, et l'effet
   est un double passage qui écrit deux fois dans la même table. → verdict
   `EN DOUBLE`, test en tâche 2.
3. **Une cadence illisible servie par Railway** (champ saisi à la main) :
   `cron_fields()` lève, et le contrôle entier tomberait au lieu de signaler ce
   seul service. → test en tâche 2.
4. **Un `startCommand` à `None`** : Railway le sert pour un service qui s'appuie
   sur le `Procfile`. Ne doit ni lever ni devenir un `ORPHELIN` muet. → test en
   tâche 2.
5. **Un service présent dans un AUTRE environnement** que la production : non
   filtré, il ferait passer un cron de pré-production pour le vrai. → test en
   tâche 3.

---

### Task 1: Lot C — le verdict `JAMAIS LANCÉ`

**Fichiers**
- Modifier : `scripts/check_schedules.py`, fonction `_verdict` (branche
  `if observed is False`, vers la l. 275)
- Modifier : `docs/scheduled-refreshes.md` §9 (« Deux motifs d'alerte » devient
  trois)
- Test : `tests/test_scheduled_refresh.py` (à côté des tests de `_verdict`
  existants, l. 1266-1304)

**Interfaces**
- Consomme : rien.
- Produit : rien que D utilise. Les deux lots sont indépendants.

- [ ] **Étape 1 : écrire les trois tests qui échouent**

```python
def test_a_job_that_NEVER_ran_is_named_JAMAIS_LANCE_not_a_missed_run():
    alerts, _, _, _ = check_schedules._verdict({
        "discovery_metrics_insiders": _entry(
            stale=True, observed=False, last_run=None,
            cron="0 5 * * 0", declared_on="2026-11-27",
            last_expected="2026-11-29T05:00:00+00:00"),
    })
    assert len(alerts) == 1
    assert "JAMAIS LANCÉ" in alerts[0]
    assert "déclaré le 2026-11-27" in alerts[0]
    assert "PASSAGE MANQUÉ" not in alerts[0]


def test_a_job_that_ran_ONCE_keeps_PASSAGE_MANQUE():
    """Un service supprimé après avoir tourné est un vrai passage manqué."""
    alerts, _, _, _ = check_schedules._verdict({
        "estimates": _entry(observed=False,
                            last_run={"started_at": "2026-11-30T22:03:49+00:00"}),
    })
    assert "PASSAGE MANQUÉ" in alerts[0]
    assert "JAMAIS LANCÉ" not in alerts[0]


def test_ONE_elapsed_hour_says_suspicion_not_certainty():
    """`proxy_contests` a un service depuis le 26/11 et n'a jamais tourné,
    parce qu'il a été créé après son heure du jeudi. Le verdict ne doit pas
    l'accuser."""
    alerts, _, _, _ = check_schedules._verdict({
        "proxy_contests": _entry(
            observed=False, last_run=None, cron="0 5 * * 4",
            declared_on="2026-11-24",
            last_expected="2026-11-26T05:00:00+00:00"),
    })
    assert "JAMAIS LANCÉ" in alerts[0]
    assert "check_services" in alerts[0]
```

- [ ] **Étape 2 : lancer les trois, vérifier qu'ils échouent**

Lancer : `python -m pytest tests/test_scheduled_refresh.py -k "JAMAIS_LANCE or ran_ONCE or elapsed_hour" -v`
Attendu : ÉCHEC — les trois rendent `PASSAGE MANQUÉ`.

- [ ] **Étape 3 : insérer la branche dans `_verdict`, AVANT `if observed is False`**

Condition : `schedule.get("mode") == "scheduled"` **et** `observed is False`
**et** `(schedule.get("last_run") or None) is None`.

Le nombre d'heures attendues écoulées depuis `declared_on` se compte avec
`next_run_after()` (déjà dans `scheduled_refresh.py`, l. 168) depuis
`declared_on` jusqu'à `last_expected_run_at` — ne rien redater à la main.

Gabarit exact de la ligne :

```
{name} | JAMAIS LANCÉ | déclaré le {declared_on}, cadence « {cron} » | {n} heure(s) attendue(s) écoulée(s), aucune ligne | si son service existe, il a été créé après sa première heure — `scripts.check_services` tranche
```

Code de sortie inchangé : la ligne va dans `alerts`, donc 1.

- [ ] **Étape 4 : lancer les tests de `_verdict` au complet**

Lancer : `python -m pytest tests/test_scheduled_refresh.py tests/test_saisie_health.py tests/test_watchdog_trace.py tests/test_watchdog_witness.py tests/test_exclusions_source_muette.py -q`
Attendu : PASS, y compris les tests existants qui verrouillent les verdicts
`PASSAGE MANQUÉ`, `JEU PÉRIMÉ`, `ARRIÉRÉ AMONT` et le classement
`INDÉCIDABLE` du témoin — **aucun ne doit changer.**

- [ ] **Étape 5 : écrire la limite nommée dans `docs/scheduled-refreshes.md` §9**

Trois motifs d'alerte au lieu de deux, et la phrase que la spec §6 impose : C
ne couvre pas les deux veilleurs, qui vivent hors du payload `freshness` ; leur
branche `INDÉCIDABLE` est conservée avec sa raison, et c'est D qui s'en charge.

- [ ] **Étape 6 : commit**

```bash
git add scripts/check_schedules.py tests/test_scheduled_refresh.py docs/scheduled-refreshes.md
git commit -m "feat(surveillant): un job jamais lancé ne se confond plus avec un passage manqué"
```

---

### Task 2: Lot D — `comparer()`, la partie qui juge

**Fichiers**
- Créer : `scripts/check_services.py` (la fonction pure et ses types seulement)
- Test : `tests/test_check_services.py`

**Interfaces**
- Consomme : `Job`, `JOBS`, `WATCHDOG`, `WITNESS`, `iter_scheduled`,
  `cron_fields` depuis `app.services.scheduled_refresh`.
- Produit, et les tâches 3 et 4 s'y appuient :

```python
Service = tuple[str, str | None, str | None]   # (nom, startCommand, cronSchedule)

@dataclass(frozen=True)
class Ecart:
    verdict: str          # MANQUANT | SANS HORAIRE | ORPHELIN | CADENCE DIVERGENTE | EN DOUBLE | CADENCE ILLISIBLE
    job: str | None       # None pour ORPHELIN
    service: str | None   # None pour MANQUANT
    detail: str           # phrase FR, sans aucune valeur de variable

def references() -> dict[str, Job]
def job_de_commande(commande: str | None, jobs: dict[str, Job]) -> str | None
def comparer(jobs: dict[str, Job], services: list[Service]) -> list[Ecart]
```

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_declared_job_with_no_service_is_MANQUANT():
    ecarts = comparer({"tenk_sections": _job("tenk_sections", cron="0 5 * * 6")}, [])
    assert [e.verdict for e in ecarts] == ["MANQUANT"]
    assert ecarts[0].job == "tenk_sections"


def test_the_match_is_on_the_JOB_name_never_the_service_name():
    """Le doc prescrivait `cron-insiders`, le service réel s'appelle
    `cron-discovery-insiders`. Les deux sont justes."""
    jobs = {"discovery_insiders": _job("discovery_insiders", cron="0 5 * * 0")}
    services = [("cron-discovery-insiders",
                 "python -m scripts.scheduled_refresh --job discovery_insiders",
                 "0 5 * * 0")]
    assert comparer(jobs, services) == []


def test_a_watcher_is_matched_by_its_MODULE_since_it_carries_no_job_flag():
    """`cron-watchdog` lance `python -m scripts.check_schedules`."""
    jobs = {"watchdog": _job("watchdog", cron="0 6 * * *",
                             steps=(("scripts.check_schedules",),))}
    services = [("cron-watchdog", "python -m scripts.check_schedules", "0 6 * * *")]
    assert comparer(jobs, services) == []


def test_a_command_matching_nothing_is_ORPHELIN():
    """L'erreur réelle du 02/12 : `--job watchdog_witness`, que `JOBS.get()`
    ne résout pas."""
    services = [("cron-watchdog-witness",
                 "python -m scripts.scheduled_refresh --job watchdog_witness",
                 "0 12 * * *")]
    ecarts = comparer({}, services)
    assert [e.verdict for e in ecarts] == ["ORPHELIN"]


def test_the_FOUR_non_cron_services_are_never_reported():
    """finterminal-back, finterminal-front, Postgres et Redis n'ont pas de
    cadence. Les signaler serait l'alarme permanente du contre-but."""
    services = [("finterminal-back", "uvicorn app.main:app", None),
                ("finterminal-front", None, None),
                ("Postgres", None, None),
                ("Redis", None, None)]
    assert comparer({}, services) == []


def test_a_service_carrying_the_command_without_a_schedule_is_SANS_HORAIRE():
    jobs = {"tenk_sections": _job("tenk_sections", cron="0 5 * * 6")}
    services = [("cron-tenk-sections",
                 "python -m scripts.scheduled_refresh --job tenk_sections", None)]
    ecarts = comparer(jobs, services)
    assert [e.verdict for e in ecarts] == ["SANS HORAIRE"]


def test_a_differing_cadence_is_reported_and_the_CODE_is_the_reference():
    jobs = {"tenk_sections": _job("tenk_sections", cron="0 5 * * 6")}
    services = [("cron-tenk-sections",
                 "python -m scripts.scheduled_refresh --job tenk_sections",
                 "0 4 * * 6")]
    ecarts = comparer(jobs, services)
    assert [e.verdict for e in ecarts] == ["CADENCE DIVERGENTE"]
    assert "0 5 * * 6" in ecarts[0].detail   # le code, nommé comme la référence


def test_the_SAME_cadence_written_differently_is_not_a_divergence():
    jobs = {"discovery_insiders": _job("discovery_insiders", cron="0 5 * * 0")}
    services = [("cron-discovery-insiders",
                 "python -m scripts.scheduled_refresh --job discovery_insiders",
                 "0 5 * * SUN")]
    assert comparer(jobs, services) == []


def test_TWO_services_launching_the_same_job_is_EN_DOUBLE():
    jobs = {"estimates": _job("estimates", cron="0 22 * * *")}
    cmd = "python -m scripts.scheduled_refresh --job estimates"
    ecarts = comparer(jobs, [("cron-estimates", cmd, "0 22 * * *"),
                             ("cron-estimates-bis", cmd, "0 22 * * *")])
    assert [e.verdict for e in ecarts] == ["EN DOUBLE"]
    assert "cron-estimates-bis" in ecarts[0].detail


def test_an_UNREADABLE_cadence_reports_that_service_and_does_not_sink_the_run():
    jobs = {"estimates": _job("estimates", cron="0 22 * * *")}
    services = [("cron-estimates",
                 "python -m scripts.scheduled_refresh --job estimates", "n'importe quoi"),
                ("cron-tenk-sections",
                 "python -m scripts.scheduled_refresh --job tenk_sections", "0 5 * * 6")]
    ecarts = comparer(jobs, services)      # ne lève pas
    assert [e.verdict for e in ecarts] == ["CADENCE ILLISIBLE"]


def test_references_covers_the_sixteen_jobs_PLUS_the_two_watchers():
    noms = set(references())
    assert "watchdog" in noms and "watchdog_witness" in noms
    assert all(j.scheduled or j.name in ("watchdog", "watchdog_witness")
               for j in references().values())
```

- [ ] **Étape 2 : lancer, vérifier l'échec**

Lancer : `python -m pytest tests/test_check_services.py -v`
Attendu : ÉCHEC — `ModuleNotFoundError: scripts.check_services`.

- [ ] **Étape 3 : implémenter `Ecart`, `references()`, `job_de_commande()` et `comparer()`**

`references()` = `{j.name: j for j in iter_scheduled()}` plus `WATCHDOG` et
`WITNESS`, nommés explicitement.

`job_de_commande()` : deux modes, dans cet ordre — `--job <nom>` présent et
connu ; sinon `python -m <module>` apparié au job dont `steps[0][0]` est ce
module. Rend `None` si la commande est `None`, vide, ou n'apparie rien.

**La règle qui évite le piège n°1** : un service n'est candidat à `ORPHELIN` que
s'il porte **une cadence** (`cronSchedule` non vide) ou une commande appariée.
Un service sans cadence et sans commande appariée n'est pas un cron et sort du
périmètre.

`CADENCE ILLISIBLE` : `cron_fields()` est appelée sous `try/except Exception`
par service, jamais autour de la boucle.

Ordre de sortie : `MANQUANT`, `SANS HORAIRE`, `EN DOUBLE`,
`CADENCE DIVERGENTE`, `CADENCE ILLISIBLE`, `ORPHELIN` — le plus actionnable
d'abord.

- [ ] **Étape 4 : lancer, vérifier le vert**

Lancer : `python -m pytest tests/test_check_services.py -v`
Attendu : PASS, 11 tests.

- [ ] **Étape 5 : commit**

```bash
git add scripts/check_services.py tests/test_check_services.py
git commit -m "feat(services): comparer les jobs déclarés aux services qui les lancent"
```

---

### Task 3: Lot D — la lecture de Railway et la sortie en ligne de commande

**Fichiers**
- Modifier : `scripts/check_services.py` (ajout de l'E/S et de `main`)
- Modifier : `docs/scheduled-refreshes.md` (nouveau §10)
- Test : `tests/test_check_services.py` (ajouts)

**Interfaces**
- Consomme : `comparer`, `references`, `Ecart`, `Service` (tâche 2).
- Produit, et la tâche 4 s'y appuie :

```python
def lire_services(*, projet: str, environnement: str, jeton: str) -> list[Service]
def jeton_du_poste(chemin: Path | None = None) -> str
def geste(job: str) -> str       # la phrase de réparation, sans aucune valeur
def main(argv: list[str] | None = None) -> int   # 0 rien | 1 écart(s) | 2 Railway illisible
```

Ligne de commande :
`python -m scripts.check_services --projet <id> --environnement <id>`

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_only_the_asked_environment_is_read():
    """Un service d'un autre environnement ferait passer un cron de
    pré-production pour le vrai."""
    reponse = {"data": {"project": {"name": "p", "services": {"edges": [
        {"node": {"id": "1", "name": "cron-x", "serviceInstances": {"edges": [
            {"node": {"environmentId": "PROD", "startCommand": "a", "cronSchedule": "0 5 * * 6"}},
            {"node": {"environmentId": "AUTRE", "startCommand": "b", "cronSchedule": "0 9 * * 6"}},
        ]}}},
    ]}}}}
    services = _lire_avec(reponse, environnement="PROD")
    assert services == [("cron-x", "a", "0 5 * * 6")]


def test_an_unreachable_railway_is_code_2_never_code_0(monkeypatch):
    """Illisible ne doit jamais se confondre avec « tout va bien »."""
    monkeypatch.setattr(check_services, "lire_services",
                        lambda **k: (_ for _ in ()).throw(OSError("réseau")))
    assert check_services.main(["--projet", "p", "--environnement", "e"]) == 2


def test_the_token_never_reaches_the_output(capsys, monkeypatch):
    monkeypatch.setattr(check_services, "jeton_du_poste", lambda *a, **k: "SECRET-XYZ")
    monkeypatch.setattr(check_services, "lire_services",
                        lambda **k: (_ for _ in ()).throw(OSError("échec SECRET-XYZ")))
    check_services.main(["--projet", "p", "--environnement", "e"])
    assert "SECRET-XYZ" not in capsys.readouterr().err


def test_a_MANQUANT_names_the_exact_command_and_only_variable_REFERENCES():
    ecart = Ecart("MANQUANT", "tenk_sections", None, geste("tenk_sections"))
    assert "python -m scripts.scheduled_refresh --job tenk_sections" in ecart.detail
    assert "${{Postgres.DATABASE_URL}}" in ecart.detail
    assert "postgres://" not in ecart.detail      # jamais une valeur
```

- [ ] **Étape 2 : lancer, vérifier l'échec**

Lancer : `python -m pytest tests/test_check_services.py -k "environment or unreachable or token or MANQUANT" -v`
Attendu : ÉCHEC.

- [ ] **Étape 3 : implémenter l'E/S, `geste()` et `main`**

`lire_services` : requête `project(id) → services → serviceInstances`, filtrée
sur `environmentId == environnement`. `urllib.request` seulement.

`geste(job)` : la phrase de réparation — commande exacte, cadence, et le profil
de variables pris dans une **table figée d'expressions de référence**
(`${{Postgres.DATABASE_URL}}`, `${{Redis.REDIS_URL}}`,
`${{finterminal-back.EDGAR_IDENTITY}}`,
`${{finterminal-back.SEC_EDGAR_USER_AGENT}}`). Jamais une valeur lue chez
Railway.

`main` : `install_secret_redaction()` en premier ; toute exception de
`lire_services` devient le code 2 avec un message dont le jeton est retiré.

- [ ] **Étape 4 : lancer la suite du fichier, puis le contrôle en vrai**

Lancer : `python -m pytest tests/test_check_services.py -q` → PASS (15 tests).
Puis, sur le poste, contre le vrai projet :
`python -m scripts.check_services --projet eb0789e6-2aa3-4e3b-8368-4e38906260ed --environnement 6228e00f-354f-451a-99c4-5bb787613374`
Attendu : **code 0 et aucun écart** — les 19 jobs et les 19 services
coïncident depuis la correction du 03/12. Un écart ici signale une vraie
divergence, à lire avant d'aller plus loin.

- [ ] **Étape 5 : écrire le §10 de `docs/scheduled-refreshes.md`**

Ce que le contrôle compare, ses six verdicts, ses trois codes de sortie, la
raison de l'API plutôt que du CLI (`depot/` non lié), et la raison de lire
`origin/main` plutôt que l'arbre de travail.

- [ ] **Étape 6 : commit**

```bash
git add scripts/check_services.py tests/test_check_services.py docs/scheduled-refreshes.md
git commit -m "feat(services): lire la liste réelle des services et nommer le geste de réparation"
```

---

### Task 4: Le branchement dans le pilote

**Fichiers**
- Modifier : `pilote/config.py` (constante `DEPOT_CONTROLE =
  Path(r"C:\Users\daoud\dev\finterminal-back")` — le clone remis sur
  `origin/main`, distinct de `DEPOT` que le réveil utilise)
- Modifier : `pilote/etat.py` (trois champs)
- Modifier : `pilote/moteur.py`, `un_tour()` (après `_annoncer_livres()`)
- Modifier : `pilote/notif.py` (un gabarit)
- Créer : `pilote/services.py` (le lanceur et la décision de parler)
- Test : `tests/test_services.py` ; ajouts dans `tests/test_etat.py`

**Interfaces**
- Consomme : `scripts/check_services.py` par sous-processus, dans le clone
  `C:\Users\daoud\dev\finterminal-back` remis sur `origin/main` — **jamais**
  dans `depot/`, qui porte la branche de travail du réveil.
- Produit : `controler(etat, maintenant, lanceur) -> str | None` — le texte à
  émettre, ou `None` s'il n'y a rien à dire.

Trois champs neufs dans `Etat` (`charger()` filtre les clés inconnues, donc
l'ajout est compatible avec l'état existant) :

```python
empreinte_services: str | None = None
empreinte_services_illisible: str | None = None
dernier_controle_services: float | None = None
```

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_first_divergence_speaks():
    texte = controler(Etat(), T0, lanceur=_faux(1, "MANQUANT | tenk_sections | …"))
    assert texte is not None and "MANQUANT" in texte


def test_the_SAME_divergence_does_not_speak_twice():
    """Sans ça, la même alerte repart chaque jour jusqu'au geste humain."""
    e = Etat()
    sortie = _faux(1, "MANQUANT | tenk_sections | …")
    controler(e, T0, lanceur=sortie)
    assert controler(e, T0 + 3600, lanceur=sortie) is None


def test_a_CHANGED_divergence_speaks_again():
    e = Etat()
    controler(e, T0, lanceur=_faux(1, "MANQUANT | tenk_sections | …"))
    assert controler(e, T0 + 3600, lanceur=_faux(1, "MANQUANT | proxy_contests | …"))


def test_code_2_speaks_on_its_OWN_fingerprint():
    """Une coupure réseau ne doit pas se confondre avec « rien à signaler »."""
    e = Etat()
    controler(e, T0, lanceur=_faux(1, "MANQUANT | tenk_sections | …"))
    texte = controler(e, T0 + 3600, lanceur=_faux(2, "Railway illisible"))
    assert texte is not None and "illisible" in texte


def test_after_TWO_days_without_a_completed_run_it_speaks_anyway():
    """Une fois l'empreinte posée, un contrôle aveugle est muet comme un
    contrôle satisfait."""
    e = Etat()
    sortie = _faux(1, "MANQUANT | tenk_sections | …")
    controler(e, T0, lanceur=sortie)
    assert controler(e, T0 + 2 * 86400 + 1, lanceur=sortie) is not None


def test_nothing_to_report_stays_silent_and_stamps_the_run():
    e = Etat()
    assert controler(e, T0, lanceur=_faux(0, "")) is None
    assert e.dernier_controle_services == T0


def test_it_runs_at_most_once_a_day():
    e = Etat()
    controler(e, T0, lanceur=_faux(0, ""))
    appels = []
    controler(e, T0 + 3600, lanceur=_compteur(appels))
    assert appels == []
```

- [ ] **Étape 2 : lancer, vérifier l'échec**

Lancer : `python -m pytest tests/test_services.py -v`
Attendu : ÉCHEC — `pilote.services` n'existe pas.

- [ ] **Étape 3 : implémenter `pilote/services.py` et le gabarit de `notif.py`**

`controler(etat, maintenant, lanceur)` : plafond d'un passage par jour, sauf si
`dernier_controle_services` date de plus de deux jours ; empreinte = hachage du
texte des écarts ; empreinte du code 2 tenue à part. Le `lanceur` par défaut
fait `git fetch origin main && git checkout --detach origin/main` puis
`subprocess.run([...], cwd=DEPOT_CONTROLE)` sur le modèle de
`pilote/front.py:_smoke` (rend `(code, sortie)`).

`notif.py` : `services_cron(lignes: list[str]) -> str`, préfixe `🛑 BLOCAGE` —
cf. `notif.blocage`.

- [ ] **Étape 4 : brancher dans `un_tour()`, dans son PROPRE `try/except`**

Après `_annoncer_livres()`, **hors** du `try` de la fusion : celui-ci avale tout
dans `log.warning("étape fusion : %s", e)`, et un contrôle qui y planterait
rendrait le même silence qu'un contrôle qui ne trouve rien — le défaut qu'on
traite, un cran plus haut. Le texte rendu part par `self.ba.emettre(...)`, donc
par la file sortante : si Telegram est coupé, rien ne se perd.

- [ ] **Étape 5 : lancer les suites des deux dépôts**

Lancer, dans `finterminal-pilote` : `python -m pytest -q`
Attendu : PASS, y compris `tests/test_moteur.py` et `tests/test_etat.py`.

- [ ] **Étape 6 : commit**

```bash
git add pilote/services.py pilote/etat.py pilote/moteur.py pilote/notif.py tests/test_services.py tests/test_etat.py
git commit -m "feat(pilote): relayer le contrôle des services cron sur Telegram"
```

---

## Ce que ce plan ne fait PAS

- **Aucune protection de branche**, aucun secret posé dans la CI.
- **Aucune création automatique de service.**
- **Pas de déclencheur « après une fusion touchant `scheduled_refresh.py` »** :
  `pilote/github.py` n'a pas la lecture des fichiers d'une PR, et la passe
  quotidienne rattrape de toute façon les fusions faites hors du pilote. À
  ajouter ensuite si le délai d'un jour se révèle trop long.
- **Aucune ligne dans `scheduler_runs`** pour D : cette table distingue « le
  service a parlé » de « le service est mort » pour les jobs du nuage, qui n'ont
  que le rouge de Railway. D tourne sur le poste et a Telegram. À rouvrir s'il
  migre.
- **Pas de dictionnaire d'exceptions déclarées** (un job à cadence qui ne doit
  légitimement pas avoir de service) : il n'y en a aucun aujourd'hui, les 19
  jobs ayant tous leur service depuis le 03/12. Le poser à vide serait du code
  que rien n'exerce ; la spec §9 le laisse au constructeur, à ajouter à côté de
  `NOT_SCHEDULED` avec son test de contenu le jour où le premier cas existe.
