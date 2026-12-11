import os
import math
import time
import threading
import requests
from datetime import date, timedelta
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

API_KEY = os.getenv("FOOTBALL_DATA_TOKEN")
BASE_URL = "https://api.football-data.org/v4"


_TEAM_MATCHES_CACHE = {}
_TEAM_MATCHES_CACHE_TTL = 1800
_TEAM_MATCHES_CACHE_MAXSIZE = 128

_API_REQUEST_LOCK = threading.Lock()
_LAST_API_REQUEST = 0.0
_API_MIN_INTERVAL = 6.0


def get_last_matches(team_id):
    global _LAST_API_REQUEST

    if not API_KEY:
        raise RuntimeError("Clé API absente du fichier .env")

    now = time.monotonic()
    cached = _TEAM_MATCHES_CACHE.get(team_id)

    if cached is not None and now - cached[0] < _TEAM_MATCHES_CACHE_TTL:
        return cached[1]

    with _API_REQUEST_LOCK:
        now = time.monotonic()
        cached = _TEAM_MATCHES_CACHE.get(team_id)

        if cached is not None and now - cached[0] < _TEAM_MATCHES_CACHE_TTL:
            return cached[1]

        for attempt in range(3):
            elapsed = time.monotonic() - _LAST_API_REQUEST
            if elapsed < _API_MIN_INTERVAL:
                time.sleep(_API_MIN_INTERVAL - elapsed)

            _LAST_API_REQUEST = time.monotonic()

            response = requests.get(
                f"{BASE_URL}/teams/{team_id}/matches",
                headers={"X-Auth-Token": API_KEY},
                params={
                    "status": "FINISHED",
                    "dateFrom": (date.today() - timedelta(days=120)).isoformat(),
                    "dateTo": date.today().isoformat(),
                    "limit": 20
                },
                timeout=30
            )

            if response.status_code == 429:
                if attempt == 2:
                    response.raise_for_status()

                try:
                    wait = float(response.headers.get("Retry-After", 0))
                except (ValueError, TypeError):
                    wait = 0

                if wait <= 0:
                    wait = 30 * (attempt + 1)

                print(f"Football-Data limite les requêtes. Nouvelle tentative dans {wait:g} secondes.")
                time.sleep(min(wait, 120))
                continue

            response.raise_for_status()
            matches = response.json().get("matches", [])
            matches.sort(key=lambda m: m["utcDate"], reverse=True)
            matches = matches[:20]

            if len(_TEAM_MATCHES_CACHE) >= _TEAM_MATCHES_CACHE_MAXSIZE:
                oldest = min(
                    _TEAM_MATCHES_CACHE,
                    key=lambda key: _TEAM_MATCHES_CACHE[key][0]
                )
                del _TEAM_MATCHES_CACHE[oldest]

            _TEAM_MATCHES_CACHE[team_id] = (time.monotonic(), matches)
            return matches

    raise RuntimeError("Impossible de récupérer les statistiques de l'équipe.")
TEAM_STATS_CACHE = {}
TEAM_STATS_CACHE_TTL = 1800
TEAM_STATS_CACHE_MAXSIZE = 128


def team_stats(team_id, venue=None):
    now = time.monotonic()
    cache_key = (team_id, venue)
    cached = TEAM_STATS_CACHE.get(cache_key)

    if cached is not None and now - cached[0] < TEAM_STATS_CACHE_TTL:
        return cached[1]

    matches = get_last_matches(team_id)

    if venue == "home":
        venue_matches = [
            m for m in matches if m["homeTeam"]["id"] == team_id
        ]
    elif venue == "away":
        venue_matches = [
            m for m in matches if m["awayTeam"]["id"] == team_id
        ]
    else:
        venue_matches = matches

    use_venue = venue is not None and len(venue_matches) >= 4
    selected_matches = venue_matches if use_venue else matches

    wins = draws = losses = 0
    goals_for = goals_against = 0

    for match in selected_matches:
        score = match["score"]["fullTime"]
        home_goals = score["home"]
        away_goals = score["away"]

        if home_goals is None or away_goals is None:
            continue

        if match["homeTeam"]["id"] == team_id:
            scored, conceded = home_goals, away_goals
        else:
            scored, conceded = away_goals, home_goals

        goals_for += scored
        goals_against += conceded

        if scored > conceded:
            wins += 1
        elif scored == conceded:
            draws += 1
        else:
            losses += 1

    total = wins + draws + losses

    if total == 0:
        result = None
    else:
        result = {
            "matches": total,
            "wins": wins,
            "draws": draws,
            "losses": losses,
            "goals_for": goals_for,
            "goals_against": goals_against,
            "average_scored": goals_for / total,
            "average_conceded": goals_against / total,
            "points": wins * 3 + draws,
            "venue_matches": len(venue_matches),
            "venue_specific": use_venue
        }

    if len(TEAM_STATS_CACHE) >= TEAM_STATS_CACHE_MAXSIZE:
        oldest_key = min(
            TEAM_STATS_CACHE,
            key=lambda key: TEAM_STATS_CACHE[key][0]
        )
        del TEAM_STATS_CACHE[oldest_key]

    TEAM_STATS_CACHE[cache_key] = (now, result)
    return result


def poisson_probabilities(expected_goals, max_goals=10):
    expected_goals = max(0.05, expected_goals)

    probabilities = [
        math.exp(-expected_goals)
        * expected_goals ** goals
        / math.factorial(goals)
        for goals in range(max_goals + 1)
    ]

    total = sum(probabilities)
    return [p / total for p in probabilities]


def calculate_markets(home_stats, away_stats):
    home_expected = (
        home_stats["average_scored"]
        + away_stats["average_conceded"]
    ) / 2

    away_expected = (
        away_stats["average_scored"]
        + home_stats["average_conceded"]
    ) / 2

    home_probs = poisson_probabilities(home_expected)
    away_probs = poisson_probabilities(away_expected)

    home_win = 0
    draw = 0
    away_win = 0
    over_15 = 0
    over_25 = 0
    btts_yes = 0

    for h, ph in enumerate(home_probs):
        for a, pa in enumerate(away_probs):
            probability = ph * pa

            if h > a:
                home_win += probability
            elif h == a:
                draw += probability
            else:
                away_win += probability

            if h + a >= 2:
                over_15 += probability

            if h + a >= 3:
                over_25 += probability

            if h >= 1 and a >= 1:
                btts_yes += probability

    chance_1x = home_win + draw
    chance_2x = away_win + draw

    if chance_1x >= chance_2x:
        double_chance = "1X"
        double_probability = chance_1x
    else:
        double_chance = "2X"
        double_probability = chance_2x

    btts_selection = "OUI" if btts_yes >= 0.5 else "NON"
    btts_probability = (
        btts_yes if btts_selection == "OUI"
        else 1 - btts_yes
    )

    def market(selection, probability):
        return {
            "selection": selection,
            "probability": round(probability * 100),
            "interesting": probability >= 0.65
        }

    return {
        "expected_home_goals": round(home_expected, 2),
        "expected_away_goals": round(away_expected, 2),
        "double_chance": market(double_chance, double_probability),
        "over_15": market("+1,5 BUT", over_15),
        "over_25": market("+2,5 BUT", over_25),
        "btts": market(btts_selection, btts_probability)
    }


def analyze_match(match):
    home = match["homeTeam"]
    away = match["awayTeam"]

    home_stats = team_stats(home["id"], venue="home")
    away_stats = team_stats(away["id"], venue="away")

    if not home_stats or not away_stats:
        return "Données insuffisantes pour une analyse fiable."

    markets = calculate_markets(home_stats, away_stats)

    return {
        "home": home["name"],
        "away": away["name"],
        "home_stats": home_stats,
        "away_stats": away_stats,
        "markets": markets,
        "tendency": (
            "Double chance " +
            markets["double_chance"]["selection"]
        ),
        "warning": (
            "Estimations statistiques indicatives, "
            "aucun résultat garanti."
        )
    }


if __name__ == "__main__":
    from sports import get_matches

    matches = get_matches(1)

    if not matches:
        print("Aucun match disponible pour le test.")
    else:
        for match in matches[:5]:
            print(
                "\nAnalyse :",
                match["homeTeam"]["name"],
                "contre",
                match["awayTeam"]["name"]
            )

            try:
                result = analyze_match(match)

                if isinstance(result, dict):
                    print("Double chance :", result["markets"]["double_chance"])
                    print("+1,5 but :", result["markets"]["over_15"])
                    print("+2,5 buts :", result["markets"]["over_25"])
                    print("Deux équipes marquent :", result["markets"]["btts"])
                else:
                    print(result)

            except Exception as error:
                print("Erreur :", error)
