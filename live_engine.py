import html
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import live_api


TIMEZONE = ZoneInfo("Africa/Ouagadougou")
MAX_FIXTURES_PER_CYCLE = 4
MAX_PICKS = 2

LIVE_STATUSES = {"1H", "HT", "2H", "ET", "LIVE"}


def _number(value):
    if value is None:
        return None
    try:
        if isinstance(value, str):
            value = value.replace("%", "").strip()
        return float(value)
    except (ValueError, TypeError):
        return None


def _team_statistics(payload, home_id, away_id):
    response = payload.get("response", [])
    result = {}

    for item in response:
        team = item.get("team") or {}
        team_id = team.get("id")
        stats = item.get("statistics")

        if team_id not in (home_id, away_id) or not isinstance(stats, list):
            continue

        values = {}
        for stat in stats:
            name = stat.get("type")
            if name:
                values[name] = _number(stat.get("value"))

        result[team_id] = values

    if home_id not in result or away_id not in result:
        return None

    required = (
        "Total Shots",
        "Shots on Goal",
        "Ball Possession",
        "Corner Kicks",
        "Red Cards",
    )

    for team_id in (home_id, away_id):
        if any(result[team_id].get(key) is None for key in required):
            return None

    return result


def _analyse_fixture(item):
    fixture = item.get("fixture") or {}
    teams = item.get("teams") or {}
    goals = item.get("goals") or {}

    home = teams.get("home") or {}
    away = teams.get("away") or {}

    fixture_id = fixture.get("id")
    home_id = home.get("id")
    away_id = away.get("id")
    home_name = home.get("name")
    away_name = away.get("name")

    status = (fixture.get("status") or {}).get("short")
    elapsed = (fixture.get("status") or {}).get("elapsed")
    home_goals = goals.get("home")
    away_goals = goals.get("away")

    if not all((fixture_id, home_id, away_id, home_name, away_name)):
        return []

    if status not in LIVE_STATUSES:
        return []

    if not isinstance(elapsed, int) or elapsed < 1:
        return []

    if not isinstance(home_goals, int) or not isinstance(away_goals, int):
        return []

    payload = live_api.get_fixture_statistics(fixture_id)
    if not isinstance(payload, dict):
        return []

    stats = _team_statistics(payload, home_id, away_id)
    if stats is None:
        return []

    hs = stats[home_id]
    aws = stats[away_id]

    # Protection commune : aucun pronostic si un carton rouge est constaté.
    if hs["Red Cards"] != 0 or aws["Red Cards"] != 0:
        return []

    total_shots = hs["Total Shots"] + aws["Total Shots"]
    total_on_target = hs["Shots on Goal"] + aws["Shots on Goal"]
    total_corners = hs["Corner Kicks"] + aws["Corner Kicks"]
    total_goals = home_goals + away_goals

    tiers = {
        "fiable": {"rank": 0, "label": "FIABLE"},
        "modere": {"rank": 1, "label": "RISQUE MODÉRÉ"},
        "eleve": {"rank": 2, "label": "RISQUE ÉLEVÉ"},
    }

    candidates = []

    def ajouter(market, selection, tier, quality):
        candidates.append({
            "fixture_id": fixture_id,
            "home": home_name,
            "away": away_name,
            "home_goals": home_goals,
            "away_goals": away_goals,
            "elapsed": elapsed,
            "league": (item.get("league") or {}).get("name", "Compétition"),
            "statistics": {"home": hs, "away": aws},
            "market": market,
            "selection": selection,
            "quality": quality,
            "risk_level": tier["label"],
            "risk_rank": tier["rank"],
        })

    # Double chance : le leader doit présenter un avantage statistique.
    if home_goals != away_goals:
        if home_goals > away_goals:
            leader, opponent = hs, aws
            selection = "1X"
        else:
            leader, opponent = aws, hs
            selection = "2X"

        shot_advantage = leader["Total Shots"] - opponent["Total Shots"]
        target_advantage = leader["Shots on Goal"] - opponent["Shots on Goal"]
        possession = leader["Ball Possession"]

        if (
            elapsed >= 60
            and shot_advantage > 0
            and target_advantage > 0
            and possession >= 50
        ):
            ajouter(
                "Double chance", selection, tiers["fiable"],
                shot_advantage + target_advantage
            )

        elif (
            elapsed >= 55
            and shot_advantage > 0
            and target_advantage >= 0
            and possession >= 48
        ):
            ajouter(
                "Double chance", selection, tiers["modere"],
                shot_advantage + target_advantage + possession / 10
            )

        elif (
            elapsed >= 45
            and shot_advantage >= 0
            and target_advantage >= 0
            and possession >= 45
        ):
            ajouter(
                "Double chance", selection, tiers["eleve"],
                shot_advantage + target_advantage + possession / 10
            )

    # Plus de 1,5 but : seuils distincts selon le niveau de risque.
    if total_goals < 2:
        if (
            elapsed >= 55
            and total_shots >= 15
            and total_on_target >= 5
            and total_corners >= 5
        ):
            ajouter(
                "Total buts", "+1,5 BUT", tiers["fiable"],
                total_shots + total_on_target + total_corners
            )

        elif (
            elapsed >= 50
            and total_shots >= 12
            and total_on_target >= 4
            and total_corners >= 3
        ):
            ajouter(
                "Total buts", "+1,5 BUT", tiers["modere"],
                total_shots + total_on_target + total_corners
            )

        elif (
            elapsed >= 45
            and total_shots >= 9
            and total_on_target >= 3
            and total_corners >= 2
        ):
            ajouter(
                "Total buts", "+1,5 BUT", tiers["eleve"],
                total_shots + total_on_target + total_corners
            )

    return candidates


def analyse_live_matches():
    payload = live_api.get_live_fixtures()

    if not isinstance(payload, dict):
        return {"picks": [], "matches_examined": 0}

    fixtures = payload.get("response")
    if not isinstance(fixtures, list):
        return {"picks": [], "matches_examined": 0}

    examined = 0
    candidates = []

    for item in fixtures:
        if examined >= MAX_FIXTURES_PER_CYCLE:
            break

        fixture = item.get("fixture") or {}
        status = (fixture.get("status") or {}).get("short")

        if status not in LIVE_STATUSES:
            continue

        examined += 1

        try:
            candidates.extend(_analyse_fixture(item))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue

    # Priorité globale : fiable, puis modéré, puis élevé.
    if candidates:
        best_rank = min(item["risk_rank"] for item in candidates)
        candidates = [
            item for item in candidates
            if item["risk_rank"] == best_rank
        ]

    candidates.sort(key=lambda item: item["quality"], reverse=True)

    selected = []
    used_ids = set()

    for candidate in candidates:
        if candidate["fixture_id"] in used_ids:
            continue

        selected.append(candidate)
        used_ids.add(candidate["fixture_id"])

        if len(selected) >= MAX_PICKS:
            break

    return {
        "picks": selected,
        "matches_examined": examined,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "publication_date": datetime.now(TIMEZONE).date().isoformat(),
    }


def build_live_message(result):
    picks = result.get("picks", [])

    lines = [
        "🔴 <b>JPRONO — ANALYSE LIVE</b>",
        "",
    ]

    if not picks:
        lines.extend([
            "Aucune opportunité LIVE défendable n'a été retenue.",
            "",
            "Les matchs examinés ne présentent pas suffisamment "
            "d'éléments statistiques pour justifier une sélection.",
        ])
    else:
        for index, pick in enumerate(picks, 1):
            home = html.escape(str(pick["home"]))
            away = html.escape(str(pick["away"]))
            league = html.escape(str(pick["league"]))

            hs = pick["statistics"]["home"]
            aws = pick["statistics"]["away"]

            lines.extend([
                f"<b>{index}. {home} 🆚 {away}</b>",
                f"🏆 {league}",
                (
                    f"⚽ <b>SCORE : {pick['home_goals']} - "
                    f"{pick['away_goals']}</b>"
                ),
                f"⏱️ {pick['elapsed']}'",
                "",
                "<b>📊 STATISTIQUES LIVE</b>",
                "<pre>",
                f"{'Statistique':<18} {'DOM':>5} {'EXT':>5}",
                f"{'Tirs':<18} {hs['Total Shots']:>5.0f} {aws['Total Shots']:>5.0f}",
                f"{'Tirs cadrés':<18} {hs['Shots on Goal']:>5.0f} {aws['Shots on Goal']:>5.0f}",
                f"{'Possession':<18} {hs['Ball Possession']:>4.0f}% {aws['Ball Possession']:>4.0f}%",
                f"{'Corners':<18} {hs['Corner Kicks']:>5.0f} {aws['Corner Kicks']:>5.0f}",
                "</pre>",
                "",
                f"🟢 <b>SÉLECTION RETENUE : {html.escape(pick['selection'])}</b>",
                f"🎯 Marché : {html.escape(pick['market'])}",
                f"⚠️ Niveau : <b>{html.escape(pick.get('risk_level', 'NON PRÉCISÉ'))}</b>",
                "",
                "━━━━━━━━━━━━━━━━━━",
                "",
            ])

    lines.extend([
        "⚠️ Pronostics indicatifs. Le sport comporte des risques.",
        "",
        "<b>JPRONO — ANALYSE &amp; PRONOSTICS</b>",
    ])

    return "\n".join(lines)


def creer_enregistrements_live(result):
    """Prépare les enregistrements LIVE sans toucher aux pronostics pré-match."""
    records = {}

    for pick in result.get("picks", []):
        fixture_id = pick.get("fixture_id")
        if fixture_id is None:
            continue

        key = str(fixture_id) + "_" + result.get("publication_date", "")

        records[key] = {
            "provider": "api-football",
            "fixture_id": fixture_id,
            "home": pick["home"],
            "away": pick["away"],
            "published": False,
            "published_at": None,
            "publication_date": result.get("publication_date"),
            "scheduled_slot": "20:30",
            "home_goals_at_publication": pick["home_goals"],
            "away_goals_at_publication": pick["away_goals"],
            "elapsed_at_publication": pick["elapsed"],
            "market": pick["market"],
            "selection": pick["selection"],
            "risk_level": pick.get("risk_level", "NON PRÉCISÉ"),
            "settled": False,
            "reported": False,
        }

    return records
