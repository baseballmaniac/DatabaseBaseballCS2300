"""Build the whole database from the three workbooks.

Usage:  python3 -I build_from_excel.py NEW_DATABASE S5.xlsx S4.xlsx MINOR_LEAGUE.xlsx

Starts from blank_baseball.db, runs the importers in order, then adds the things the workbooks do
not contain: stadium names and home stadiums, roster dates, jersey numbers, made-up coaches,
awards for the ASA, "Baseball Island" addresses and the minor league's own names.
"""
import os
import random
import shutil
import sqlite3
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # python -I leaves this out
import import_data
import import_ml
import import_season4
import simulate_postseason

ALL_STAR = "All-Star Game"
# ASA team -> (stadium address as the game sheets write it, stadium name)
HOME_STADIUMS = {
    "Knights": ("The Mansion", "The Mansion"), "Monarchs": ("The Garden", "The Garden"),
    "Wilds": ("Parkway", "Parkway"), "Flowers": ("Cruiser", "The Cruiser"),
    "Rookies": ("Playroom", "The Playplace"), "Eggs": ("Park", "The Park"),
    "Monsters": ("Castle", "The Castle"), "Muscles": ("City", "The City"),
}
COACHES = {  # ASA team: (hitting coach, pitching coach), made up
    "Eggs": ("Marcus Bell", "Ray Ortiz"), "Flowers": ("Dana Whitfield", "Lou Park"),
    "Knights": ("Hank Doyle", "Sam Reyes"), "Monarchs": ("Gus Fontaine", "Ned Calloway"),
    "Monsters": ("Vic Brennan", "Tom Ashby"), "Muscles": ("Ike Rourke", "Ben Salazar"),
    "Rookies": ("Cal Pruitt", "Walt Mercer"), "Wilds": ("Joe Hargrove", "Stan Vickers"),
}
PLAYER_AWARDS = [(4, "Dark Bones"), (5, "DK")]  # MVP: (season, player)
TEAM_AWARDS = [(4, "Muscles"), (4, "Monarchs"), (5, "Wilds")]  # best run differential


def day_after(text):
    return (date.fromisoformat(text) + timedelta(days=1)).isoformat()


def asa_team(con, name):
    return con.execute("SELECT team_id FROM Team WHERE Team_Name = ? AND league_id = 1", (name,)).fetchone()[0]


def team_record(con, team_id, condition=""):
    return con.execute(
        "SELECT SUM((HomeTeam = ?1 AND Home_Score > Away_Score) OR (AwayTeam = ?1 AND Away_Score > Home_Score)), "
        "SUM((HomeTeam = ?1 AND Home_Score < Away_Score) OR (AwayTeam = ?1 AND Away_Score < Home_Score)) "
        f"FROM Game WHERE (HomeTeam = ?1 OR AwayTeam = ?1) {condition}", (team_id,)).fetchone()


def manager_records(con):
    for manager, team in con.execute("SELECT manager, team_id FROM WorksFor WHERE manager IS NOT NULL").fetchall():
        con.execute("UPDATE coach SET Wins = ?, Loses = ? WHERE person_id = ?", (*team_record(con, team), manager))


def season4_unearned_run(con):
    """Game 14042: the team allowed one more run than its pitchers' lines add up to."""
    pitcher = con.execute("SELECT person_id FROM Box_Score WHERE Game_ID = 14042 AND team_id = 2 "
                          "ORDER BY IP DESC, person_id LIMIT 1").fetchone()[0]
    con.execute("UPDATE Box_Score SET R = R + 1 WHERE Game_ID = 14042 AND person_id = ?", (pitcher,))


def home_stadiums(con):
    for team, (address, name) in HOME_STADIUMS.items():
        con.execute("INSERT OR IGNORE INTO Stadium (Address, StadiumName) VALUES (?, ?)", (address, name))
        con.execute("UPDATE Stadium SET StadiumName = ?, Home_Team = ? WHERE Address = ?",
                    (name, asa_team(con, team), address))


def roster_dates(con):
    """A player on one team has the whole season; a mover starts the day after leaving the last team."""
    all_star_teams = {r[0] for r in con.execute(
        "SELECT HomeTeam FROM Game WHERE Round = ?1 UNION SELECT AwayTeam FROM Game WHERE Round = ?1", (ALL_STAR,))}
    all_star_day = con.execute("SELECT Date FROM Game WHERE Round = ?", (ALL_STAR,)).fetchone()[0]
    update = ("UPDATE Rostered_Players SET start_date = ?, end_date = ? "
              "WHERE person_id = ? AND team_id = ? AND season_id = ? AND league_id = 1")
    for season in (4, 5):
        first, last = con.execute("SELECT MIN(Date), MAX(Date) FROM Game WHERE Season_ID = ? AND League_ID = 1",
                                  (season,)).fetchone()
        rows = con.execute("SELECT person_id, team_id FROM Rostered_Players "
                           "WHERE season_id = ? AND league_id = 1", (season,)).fetchall()
        teams = {}
        for person, team in rows:
            if team not in all_star_teams:
                teams.setdefault(person, []).append(team)
        for person, team in rows:
            if team in all_star_teams:
                con.execute(update, (all_star_day, all_star_day, person, team, season))
            elif len(teams[person]) == 1:
                con.execute(update, (first, last, person, team, season))
        # movers
        first, last = con.execute("SELECT MIN(Date), MAX(Date) FROM Game WHERE Season_ID = ? AND League_ID = 1 "
                                  "AND (Round IS NULL OR Round <> ?)", (season, ALL_STAR)).fetchone()
        movers = con.execute("SELECT DISTINCT person_id FROM Rostered_Players WHERE season_id = ? "
                             "AND league_id = 1 AND start_date IS NULL", (season,)).fetchall()
        for (person,) in movers:
            runs = []  # consecutive stretches with one team: [team, first day, last day]
            for day, team in con.execute(
                    "SELECT g.Date, b.team_id FROM Box_Score b JOIN Game g USING (Game_ID) WHERE b.person_id = ? "
                    "AND g.Season_ID = ? AND g.League_ID = 1 AND (g.Round IS NULL OR g.Round <> ?) "
                    "ORDER BY g.Date, g.Game_ID", (person, season, ALL_STAR)):
                if not runs or runs[-1][0] != team:
                    runs.append([team, day, day])
                else:
                    runs[-1][2] = day
            spans = {}  # a team the player left and came back to keeps one row
            for i, (team, _, until) in enumerate(runs):
                start = first if i == 0 else day_after(runs[i - 1][2])
                end = last if i == len(runs) - 1 else until
                if team in spans:
                    spans[team][1] = end
                else:
                    spans[team] = [start, end]
            for team, (start, end) in spans.items():
                con.execute(update + " AND start_date IS NULL", (start, end, person, team, season))


def asa_coaches(con):
    person = con.execute("SELECT MAX(person_id) FROM Person").fetchone()[0]
    for team, names in COACHES.items():
        team_id = asa_team(con, team)
        record = team_record(con, team_id)
        ids = []
        for name, kind, table in zip(names, ("hitting", "pitching"), ("HittingCoach", "PitchingCoach")):
            person += 1
            ids.append(person)
            con.execute("INSERT INTO Person (person_id, name) VALUES (?, ?)", (person, name))
            con.execute("INSERT INTO coach (person_id, Occupation, Wins, Loses) VALUES (?, ?, ?, ?)",
                        (person, kind, *record))
            con.execute(f"INSERT INTO {table} (person_id) VALUES (?)", (person,))
        con.execute("UPDATE WorksFor SET hittingCoach = ?, pitchingCoach = ? WHERE team_id = ?", (*ids, team_id))


def jersey_numbers(con):
    """Per team: the first roster alphabetically, later arrivals take the next number and keep it."""
    all_star_teams = {r[0] for r in con.execute(
        "SELECT HomeTeam FROM Game WHERE Round = ?1 UNION SELECT AwayTeam FROM Game WHERE Round = ?1", (ALL_STAR,))}
    season_first = dict(con.execute("SELECT Season_ID, MIN(Date) FROM Game WHERE League_ID = 1 GROUP BY Season_ID"))
    first_game = {(p, t, s): d for p, t, s, d in con.execute(
        "SELECT b.person_id, b.team_id, g.Season_ID, MIN(g.Date) FROM Box_Score b JOIN Game g USING (Game_ID) "
        "GROUP BY 1, 2, 3")}
    rows = con.execute(
        "SELECT r.person_id, p.name, r.team_id, r.season_id FROM Rostered_Players r "
        "JOIN Person p USING (person_id) WHERE r.league_id = 1").fetchall()
    teams = {}  # (person, season) -> the regular teams that season
    for person, _, team, season in rows:
        if team not in all_star_teams:
            teams.setdefault((person, season), set()).add(team)
    arrivals = {}
    for person, name, team, season in rows:
        if team not in all_star_teams and len(teams[person, season]) == 1:
            joined = season_first[season]
        else:
            joined = first_game.get((person, team, season), "9999")
        arrivals.setdefault(team, []).append((season, joined, name, person))
    for team, entries in arrivals.items():
        numbers = {}
        for season, _, _, person in sorted(entries):
            numbers.setdefault(person, len(numbers) + 1)
            con.execute("UPDATE Rostered_Players SET jersey_number = ? WHERE person_id = ? AND team_id = ? "
                        "AND season_id = ? AND league_id = 1", (numbers[person], person, team, season))


def asa_awards(con):
    con.execute("INSERT INTO Awards (Award_ID, Award_Name) VALUES (1, 'MVP'), (2, 'Best Run Differential')")
    for n, (season, name) in enumerate(PLAYER_AWARDS, start=1):
        person = con.execute("SELECT person_id FROM Person JOIN Player USING (person_id) WHERE name = ?",
                             (name,)).fetchone()[0]
        con.execute("INSERT INTO Player_Recepient (Recepient_ID, season_id, league_id, Award_ID, person_id) "
                    "VALUES (?, ?, 1, 1, ?)", (n, season, person))
    for n, (season, team) in enumerate(TEAM_AWARDS, start=1):
        con.execute("INSERT INTO Team_Recepient (Recepient_ID, season_id, league_id, Award_ID, team_id) "
                    "VALUES (?, ?, 1, 2, ?)", (n, season, asa_team(con, team)))


def island_addresses(con):
    """Every stadium's address becomes Baseball Island 1, 2, ... in order of stadium name."""
    con.execute("PRAGMA foreign_keys = OFF")  # games point at the address, so both change together
    rows = con.execute("SELECT Address FROM Stadium ORDER BY StadiumName, Address").fetchall()
    with con:
        for n, (old,) in enumerate(rows, start=1):
            new = f"Baseball Island {n}"
            con.execute("UPDATE Stadium SET Address = ? WHERE Address = ?", (new, old))
            con.execute("UPDATE Game SET Stadium = ? WHERE Stadium = ?", (new, old))
    con.execute("PRAGMA foreign_keys = ON")


def minor_league_homes(con):
    """Give each minor league team a home stadium nobody has, chosen at random (fixed seed)."""
    teams = [r[0] for r in con.execute(
        "SELECT team_id FROM Team WHERE league_id = 2 AND Team_Name NOT IN ('First Team', 'Second Team') "
        "ORDER BY Team_Name")]
    free = [r[0] for r in con.execute("SELECT Address FROM Stadium WHERE Home_Team IS NULL ORDER BY Address")]
    random.Random("ml-home-stadiums").shuffle(free)
    for team, address in zip(teams, free):
        con.execute("UPDATE Stadium SET Home_Team = ? WHERE Address = ?", (team, address))


def build(path, season5, season4, minor):
    for book in (season5, season4, minor):
        if not os.path.exists(book):
            raise SystemExit(f"Workbook not found: {book}")
    if os.path.exists(path):
        raise SystemExit(f"{path} already exists. Choose a new file name.")
    shutil.copyfile(os.path.join(HERE, "blank_baseball.db"), path)
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")

    print("Season 5")
    # the managers are added with season 4, after the players, which keeps everyone's ID the same
    import_data.import_season(con, season5, league_id=1, season_id=5, read_games=import_data.read_season5_games,
                              managers=False)
    simulate_postseason.main(path, season5, 1, 5)
    print("Season 4")
    import_season4.import_season4(con, season4)
    simulate_postseason.main(path, season4, 1, 4)
    print("ASA rosters, coaches, stadiums and awards")
    with con:
        manager_records(con)
        season4_unearned_run(con)
        home_stadiums(con)
        roster_dates(con)
        asa_coaches(con)
        jersey_numbers(con)
        asa_awards(con)
    print("Minor League")
    import_ml.import_league(con, minor, separate=False)
    island_addresses(con)
    with con:
        minor_league_homes(con)
        import_ml.rename_players(con, 2)
        import_ml.separate_names(con, 2)

    problems = con.execute("PRAGMA foreign_key_check").fetchall()
    health = con.execute("PRAGMA integrity_check").fetchone()[0]
    con.close()
    if problems or health != "ok":
        raise SystemExit(f"The database failed its checks: {health} {problems[:5]}")
    print(f"Done: {path}")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    build(*sys.argv[1:])
