def evaluate_market(selection, home_goals, away_goals):
    if home_goals is None or away_goals is None:
        return None

    total = home_goals + away_goals

    if selection == "1X":
        return home_goals >= away_goals

    if selection == "2X":
        return away_goals >= home_goals

    if selection == "+1,5 BUT":
        return total >= 2

    if selection == "+2,5 BUT":
        return total >= 3

    if selection == "OUI":
        return home_goals >= 1 and away_goals >= 1

    if selection == "NON":
        return home_goals == 0 or away_goals == 0

    return None
