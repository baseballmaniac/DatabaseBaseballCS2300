import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

# The usual database file, opened when no name is given on the command line.
DEFAULT_DB = Path.home() / "Documents" / "Database" / "ASA Baseball"
APP_DIR = Path(__file__).resolve().parent
# A database with all the tables and no data, kept next to this program.
BLANK_DB = APP_DIR / "blank_baseball.db"
# Where to look for a database named on the command line: here, beside the program, one folder up.
SEARCH_DIRS = (Path.cwd(), APP_DIR, APP_DIR.parent)


def find_database(typed):
    """Return the file the user named, with or without ".db", or None if there is none."""
    path = Path(typed.strip().strip('"')).expanduser()
    names = [path]
    if path.suffix.lower() != ".db":
        names.append(path.with_name(path.name + ".db"))
    for folder in SEARCH_DIRS:
        for name in names:
            if (folder / name).is_file():  # a full path ignores the folder
                return folder / name
    return None


def database_path():
    """Work out which database to open."""
    typed = " ".join(sys.argv[1:])  # so a name with spaces works without quotes
    if typed:
        # A name that was typed is never replaced by a blank database, in case it is a typo.
        found = find_database(typed)
        if found is None:
            seen = sorted({str(f) for folder in SEARCH_DIRS for f in folder.glob("*.db")})
            raise SystemExit(f"Database not found: {typed}\n"
                             + ("Databases that can be opened:\n  " + "\n  ".join(seen) if seen
                                else "There are no .db files in this folder or the program's folders."))
        print(f"Using database: {found}")
        return found
    if not DEFAULT_DB.exists():
        if not BLANK_DB.exists():
            raise SystemExit(f"Database not found: {DEFAULT_DB}")
        # Start from a copy, so the blank file itself stays blank.
        DEFAULT_DB.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BLANK_DB, DEFAULT_DB)
        print(f"No database found, so a blank one was created: {DEFAULT_DB}")
    return DEFAULT_DB


def connect():
    """Open the database and turn on foreign key checking."""
    con = sqlite3.connect(database_path())
    con.execute("PRAGMA foreign_keys = ON")
    return con


def create_player(con):
    """CREATE-PLAYER: add a person, then record them as a player."""
    name = input("Player name: ").strip()
    if not name:
        print("A name is required.")
        return
    dob = input("Date of birth (YYYY-MM-DD, or Enter to skip): ").strip() or None

    with con:  # saves both inserts together, or neither if one fails
        # The next free ID is one more than the largest ID so far.
        person_id = con.execute(
            "SELECT COALESCE(MAX(person_id), 0) + 1 FROM Person"
        ).fetchone()[0]
        # Each ? is filled in, in order, by the values that follow.
        con.execute(
            "INSERT INTO Person (person_id, name, dob) VALUES (?, ?, ?)",
            (person_id, name, dob),
        )
        con.execute("INSERT INTO Player (person_id) VALUES (?)", (person_id,))

    print(f"Added {name} with ID {person_id}.")


def list_players(con):
    """Show every player. This query joins two tables."""
    rows = con.execute(
        """
        SELECT Person.person_id, Person.name, Person.dob
        FROM Player
        JOIN Person ON Person.person_id = Player.person_id
        ORDER BY Person.name
        """
    ).fetchall()
    if not rows:
        print("There are no players yet.")
    for person_id, name, dob in rows:
        print(f"{person_id:>4}  {name}  {dob or ''}")


def blockers(con, checks, value):
    """Run (description, SQL) checks, each taking one ? for the ID; list what still uses it."""
    found = []
    for description, sql in checks:
        count = con.execute(sql, (value,)).fetchone()[0]
        if count:
            found.append(f"{count} {description}")
    return found


def delete_player(con):
    """DELETE-PLAYER: remove a player."""
    person_id = input("Player ID to delete: ").strip()
    row = con.execute(
        "SELECT Person.name FROM Person JOIN Player USING (person_id) WHERE Person.person_id = ?",
        (person_id,),
    ).fetchone()
    if row is None:
        print("No player with that ID.")
        return
    found = blockers(con, [
        ("box score lines", "SELECT COUNT(*) FROM Box_Score WHERE person_id = ?"),
        ("roster entries", "SELECT COUNT(*) FROM Rostered_Players WHERE person_id = ?"),
        ("awards", "SELECT COUNT(*) FROM Player_Recepient WHERE person_id = ?"),
    ], person_id)
    if found:
        print(f"Cannot delete {row[0]}: they still have " + ", ".join(found)
              + ". Remove those first.")
        return
    with con:
        con.execute("DELETE FROM Player WHERE person_id = ?", (person_id,))
        con.execute("DELETE FROM Person WHERE person_id = ?", (person_id,))
    print("Player deleted.")


def modify_player(con):
    """MODIFY-PLAYER: change a player's name or date of birth."""
    person_id = input("Player ID to modify: ").strip()
    row = con.execute(
        """
        SELECT Person.name, Person.dob
        FROM Player
        JOIN Person ON Person.person_id = Player.person_id
        WHERE Person.person_id = ?
        """,
        (person_id,),
    ).fetchone()
    if row is None:
        print("No player with that ID.")
        return

    name, dob = row
    print("Press Enter to keep the current value.")
    # "or name" keeps the old value when the user types nothing.
    new_name = input(f"Name [{name}]: ").strip() or name
    new_dob = input(f"Date of birth [{dob or 'none'}]: ").strip() or dob

    with con:
        con.execute(
            "UPDATE Person SET name = ?, dob = ? WHERE person_id = ?",
            (new_name, new_dob, person_id),
        )
    print("Player updated.")


def show_leagues(con):
    """Print the leagues so the user can pick an ID, and return them."""
    leagues = con.execute(
        "SELECT League_ID, League_Name FROM League ORDER BY League_ID"
    ).fetchall()
    for league_id, league_name in leagues:
        print(f"{league_id:>4}  {league_name}")
    return leagues


def create_team(con):
    """CREATE-TEAM: add a team to a league."""
    leagues = show_leagues(con)
    if not leagues:
        print("Add a league first.")
        return
    league_id = input("League ID: ").strip()
    if league_id not in {str(row[0]) for row in leagues}:
        print("No league with that ID.")
        return
    team_name = input("Team name: ").strip()
    if not team_name:
        print("A team name is required.")
        return
    taken = con.execute(
        "SELECT 1 FROM Team WHERE Team_Name = ? AND league_id = ?",
        (team_name, league_id),
    ).fetchone()
    if taken:
        print("That league already has a team with that name.")
        return

    with con:
        team_id = con.execute(
            "SELECT COALESCE(MAX(team_id), 0) + 1 FROM Team"
        ).fetchone()[0]
        con.execute(
            "INSERT INTO Team (team_id, Team_Name, league_id) VALUES (?, ?, ?)",
            (team_id, team_name, league_id),
        )
    print(f"Added {team_name} with ID {team_id}.")


def list_teams(con):
    """Show every team with its league. This query joins two tables."""
    rows = con.execute(
        """
        SELECT Team.team_id, Team.Team_Name, League.League_Name, Team.Left_Date
        FROM Team
        JOIN League ON League.League_ID = Team.league_id
        ORDER BY League.League_Name, Team.Team_Name
        """
    ).fetchall()
    if not rows:
        print("There are no teams yet.")
    for team_id, team_name, league_name, left_date in rows:
        left = f"  left the league {left_date}" if left_date else ""
        print(f"{team_id:>4}  {team_name}  ({league_name}){left}")


def left_league(con, team_id):
    """Return True, and say so, if the team has been removed from its league."""
    name, left_date = con.execute(
        "SELECT Team_Name, Left_Date FROM Team WHERE team_id = ?", (team_id,)
    ).fetchone()
    if left_date:
        print(f"{name} left the league on {left_date}.")
    return left_date is not None


def remove_team_from_league(con):
    """REMOVE-TEAM: take a team out of its league but keep everything it did."""
    team_id = ask_team_id(con)
    if team_id is None or left_league(con, team_id):
        return
    answer = (
        input("Date it leaves (YYYY-MM-DD, or Enter for today): ").strip()
        or date.today().isoformat()
    )
    try:
        left_date = date.fromisoformat(answer).isoformat()
    except ValueError:
        print("That is not a date in the form YYYY-MM-DD.")
        return
    last_game = con.execute(
        "SELECT MAX(Date) FROM Game WHERE HomeTeam = ?1 OR AwayTeam = ?1", (team_id,)
    ).fetchone()[0]
    if last_game and last_game > left_date:
        print(f"That team has a game on {last_game}. It cannot leave before then.")
        return

    with con:  # all three changes are saved together, or none of them
        con.execute(
            "UPDATE Team SET Left_Date = ? WHERE team_id = ?", (left_date, team_id)
        )
        # Roster spots still running on that date end then (never before they start).
        ended = con.execute(
            "UPDATE Rostered_Players SET end_date = MAX(?1, COALESCE(start_date, ?1)) "
            "WHERE team_id = ?2 AND (end_date IS NULL OR end_date > ?1)",
            (left_date, team_id),
        ).rowcount
        con.execute("UPDATE Stadium SET Home_Team = NULL WHERE Home_Team = ?", (team_id,))
    print(f"The team left the league on {left_date}. Its games and stats are kept. "
          f"Roster entries ended: {ended}.")


def delete_team(con):
    """DELETE-TEAM: remove a team from a league."""
    show_leagues(con)
    league_id = input("League ID: ").strip()
    team_name = input("Team name to delete: ").strip()
    row = con.execute(
        "SELECT team_id FROM Team WHERE Team_Name = ? AND league_id = ?",
        (team_name, league_id),
    ).fetchone()
    if row is None:
        print("No team with that name in that league.")
        return

    found = blockers(con, [
        ("games", "SELECT COUNT(*) FROM Game WHERE HomeTeam = ?1 OR AwayTeam = ?1"),
        ("box score lines", "SELECT COUNT(*) FROM Box_Score WHERE team_id = ?"),
        ("roster entries", "SELECT COUNT(*) FROM Rostered_Players WHERE team_id = ?"),
        ("team awards", "SELECT COUNT(*) FROM Team_Recepient WHERE team_id = ?"),
        ("stadiums where it is the home team", "SELECT COUNT(*) FROM Stadium WHERE Home_Team = ?"),
        ("coach assignments (WorksFor)", "SELECT COUNT(*) FROM WorksFor WHERE team_id = ?"),
    ], row[0])
    if found:
        print(f"Cannot delete {team_name}: it still has " + ", ".join(found)
              + ". Remove those first.")
        return

    with con:  # a team's old-name history is deleted along with it
        con.execute("DELETE FROM OldTeamName WHERE Team_ID = ?", (row[0],))
        con.execute("DELETE FROM Team WHERE team_id = ?", (row[0],))
    print(f"Deleted {team_name}.")


def rename_team(con):
    """ALTER-TEAM-NAME: give a team a new name and keep the old one on record."""
    show_leagues(con)
    league_id = input("League ID: ").strip()
    old_name = input("Current team name: ").strip()
    row = con.execute(
        "SELECT team_id FROM Team WHERE Team_Name = ? AND league_id = ?",
        (old_name, league_id),
    ).fetchone()
    if row is None:
        print("No team with that name in that league.")
        return
    team_id = row[0]

    new_name = input("New team name: ").strip()
    if not new_name:
        print("A new name is required.")
        return
    taken = con.execute(
        "SELECT 1 FROM Team WHERE Team_Name = ? AND league_id = ?",
        (new_name, league_id),
    ).fetchone()
    if taken:
        print("That league already has a team with that name.")
        return
    changed_on = (
        input("Date of change (YYYY-MM-DD, or Enter for today): ").strip()
        or date.today().isoformat()
    )

    with con:  # the history row and the new name are saved together
        con.execute(
            "INSERT INTO OldTeamName (Team_ID, Team_Name_Prev, Date_Of_Change) "
            "VALUES (?, ?, ?)",
            (team_id, old_name, changed_on),
        )
        con.execute(
            "UPDATE Team SET Team_Name = ? WHERE team_id = ?", (new_name, team_id)
        )
    print(f"{old_name} is now {new_name}.")


# Each occupation has its own table and its own column in WorksFor.
ROLES = {
    "manager": ("Manager", "manager"),
    "hitting": ("HittingCoach", "hittingCoach"),
    "pitching": ("PitchingCoach", "pitchingCoach"),
}


def ask_occupation():
    """Ask for a coach's occupation; return None if the answer is not valid."""
    answer = input("Occupation (manager / hitting / pitching / none): ").strip().lower()
    if answer != "none" and answer not in ROLES:
        print("Occupation must be manager, hitting, pitching or none.")
        return None
    return answer


def ask_number(label):
    """Ask for a whole number (Enter means 0); return None if it is not one."""
    answer = input(f"{label} [0]: ").strip() or "0"
    if not answer.isdigit():
        print(f"{label} must be a whole number.")
        return None
    return int(answer)


def ask_team_id(con):
    """Show the leagues, ask for a league and a team name, return the team's ID."""
    show_leagues(con)
    league_id = input("League ID: ").strip()
    team_name = input("Team name: ").strip()
    row = con.execute(
        "SELECT team_id FROM Team WHERE Team_Name = ? AND league_id = ?",
        (team_name, league_id),
    ).fetchone()
    if row is None:
        print("No team with that name in that league.")
        return None
    return row[0]


def create_coach(con):
    """CREATE-COACH: add a person, then record them as a coach."""
    name = input("Coach name: ").strip()
    if not name:
        print("A name is required.")
        return
    dob = input("Date of birth (YYYY-MM-DD, or Enter to skip): ").strip() or None
    occupation = ask_occupation()
    wins = ask_number("Wins")
    losses = ask_number("Losses")
    if occupation is None or wins is None or losses is None:
        return

    with con:  # every insert is saved together, or none of them
        person_id = con.execute(
            "SELECT COALESCE(MAX(person_id), 0) + 1 FROM Person"
        ).fetchone()[0]
        con.execute(
            "INSERT INTO Person (person_id, name, dob) VALUES (?, ?, ?)",
            (person_id, name, dob),
        )
        con.execute(
            "INSERT INTO coach (person_id, Occupation, Wins, Loses) "
            "VALUES (?, ?, ?, ?)",
            (person_id, None if occupation == "none" else occupation, wins, losses),
        )
        if occupation in ROLES:  # also record them in their occupation's table
            table = ROLES[occupation][0]
            con.execute(f"INSERT INTO {table} (person_id) VALUES (?)", (person_id,))
    print(f"Added {name} with ID {person_id}.")


def list_coaches(con):
    """Show every coach. This query joins two tables."""
    rows = con.execute(
        """
        SELECT Person.person_id, Person.name, coach.Occupation, coach.Wins, coach.Loses
        FROM coach
        JOIN Person ON Person.person_id = coach.person_id
        ORDER BY Person.name
        """
    ).fetchall()
    if not rows:
        print("There are no coaches yet.")
    for person_id, name, occupation, wins, losses in rows:
        print(f"{person_id:>4}  {name}  {occupation}  {wins}-{losses}")


def works_for_a_team(con, person_id):
    """Return True if some team has this person as manager or coach."""
    return con.execute(
        "SELECT 1 FROM WorksFor WHERE manager = ?1 OR hittingCoach = ?1 OR pitchingCoach = ?1",
        (person_id,),
    ).fetchone() is not None


def modify_coach(con):
    """MODIFY-COACH: change a coach's details."""
    person_id = input("Coach ID to modify: ").strip()
    row = con.execute(
        """
        SELECT Person.name, Person.dob, coach.Occupation, coach.Wins, coach.Loses
        FROM coach
        JOIN Person ON Person.person_id = coach.person_id
        WHERE Person.person_id = ?
        """,
        (person_id,),
    ).fetchone()
    if row is None:
        print("No coach with that ID.")
        return

    name, dob, occupation, wins, losses = row
    print("Press Enter to keep the current value.")
    new_name = input(f"Name [{name}]: ").strip() or name
    new_dob = input(f"Date of birth [{dob or 'none'}]: ").strip() or dob
    new_wins = input(f"Wins [{wins}]: ").strip() or str(wins)
    new_losses = input(f"Losses [{losses}]: ").strip() or str(losses)
    occupation = occupation or "none"  # a coach with no role is stored as NULL
    new_occupation = input(f"Occupation [{occupation}]: ").strip().lower() or occupation
    if not (new_wins.isdigit() and new_losses.isdigit()):
        print("Wins and losses must be whole numbers.")
        return
    if new_occupation != "none" and new_occupation not in ROLES:
        print("Occupation must be manager, hitting, pitching or none.")
        return
    if new_occupation != occupation and works_for_a_team(con, person_id):
        print("That coach is assigned to a team. Remove them from the team first.")
        return

    try:
        with con:
            con.execute(
                "UPDATE Person SET name = ?, dob = ? WHERE person_id = ?",
                (new_name, new_dob, person_id),
            )
            con.execute(
                "UPDATE coach SET Occupation = ?, Wins = ?, Loses = ? "
                "WHERE person_id = ?",
                (None if new_occupation == "none" else new_occupation,
                 int(new_wins), int(new_losses), person_id),
            )
            if new_occupation != occupation:  # move them to the other table
                if occupation in ROLES:
                    old_table = ROLES[occupation][0]
                    con.execute(
                        f"DELETE FROM {old_table} WHERE person_id = ?", (person_id,)
                    )
                if new_occupation in ROLES:
                    new_table = ROLES[new_occupation][0]
                    con.execute(
                        f"INSERT INTO {new_table} (person_id) VALUES (?)", (person_id,)
                    )
    except sqlite3.IntegrityError:
        print("That coach is assigned to a team. Remove them from the team first.")
        return
    print("Coach updated.")


def delete_coach(con):
    """DELETE-COACH: remove a coach."""
    person_id = input("Coach ID to delete: ").strip()
    row = con.execute(
        "SELECT Occupation FROM coach WHERE person_id = ?", (person_id,)
    ).fetchone()
    if row is None:
        print("No coach with that ID.")
        return
    if works_for_a_team(con, person_id):
        print("That coach is assigned to a team. Remove them from the team first.")
        return

    try:
        with con:  # delete the rows that point to another row first
            if row[0] in ROLES:
                table = ROLES[row[0]][0]
                con.execute(f"DELETE FROM {table} WHERE person_id = ?", (person_id,))
            con.execute("DELETE FROM coach WHERE person_id = ?", (person_id,))
            con.execute("DELETE FROM Person WHERE person_id = ?", (person_id,))
    except sqlite3.IntegrityError:
        print("That coach is assigned to a team. Remove them from the team first.")
        return
    print("Coach deleted.")


def add_coach_to_team(con):
    """ADD-COACH-TO-TEAM: make a coach the team's manager, hitting or pitching coach."""
    team_id = ask_team_id(con)
    if team_id is None or left_league(con, team_id):
        return
    person_id = input("Coach ID: ").strip()
    row = con.execute(
        "SELECT Occupation FROM coach WHERE person_id = ?", (person_id,)
    ).fetchone()
    if row is None:
        print("No coach with that ID.")
        return
    if row[0] not in ROLES:
        print("That coach has no occupation. Set one with Modify a coach.")
        return

    column = ROLES[row[0]][1]  # which WorksFor column this coach fills
    with con:
        # Adds the team's row, or replaces the person already in that role.
        con.execute(
            f"INSERT INTO WorksFor (team_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT(team_id) DO UPDATE SET {column} = excluded.{column}",
            (team_id, person_id),
        )
    print("Coach assigned to the team.")


def remove_coach_from_team(con):
    """REMOVE-COACH-FROM-TEAM: take a coach off a team."""
    team_id = ask_team_id(con)
    if team_id is None:
        return
    person_id = input("Coach ID: ").strip()
    row = con.execute(
        "SELECT Occupation FROM coach WHERE person_id = ?", (person_id,)
    ).fetchone()
    if row is None or row[0] not in ROLES:
        print("No coach with that ID and an occupation.")
        return

    column = ROLES[row[0]][1]
    with con:
        result = con.execute(
            f"UPDATE WorksFor SET {column} = NULL WHERE team_id = ? AND {column} = ?",
            (team_id, person_id),
        )
    if result.rowcount == 0:
        print("That coach does not work for that team.")
    else:
        print("Coach removed from the team.")


def create_league(con):
    """CREATE-LEAGUE: add a league."""
    league_name = input("League name: ").strip()
    if not league_name:
        print("A league name is required.")
        return
    taken = con.execute(
        "SELECT 1 FROM League WHERE League_Name = ?", (league_name,)
    ).fetchone()
    if taken:
        print("There is already a league with that name.")
        return

    with con:
        league_id = con.execute(
            "SELECT COALESCE(MAX(League_ID), 0) + 1 FROM League"
        ).fetchone()[0]
        con.execute(
            "INSERT INTO League (League_ID, League_Name) VALUES (?, ?)",
            (league_id, league_name),
        )
    print(f"Added {league_name} with ID {league_id}.")


def list_leagues(con):
    """Show each league with how many seasons and teams it has (counts)."""
    rows = con.execute(
        """
        SELECT League.League_ID, League.League_Name,
               COUNT(DISTINCT Season.season_id), COUNT(DISTINCT Team.team_id)
        FROM League
        LEFT JOIN Season ON Season.league_id = League.League_ID
        LEFT JOIN Team ON Team.league_id = League.League_ID
        GROUP BY League.League_ID
        ORDER BY League.League_ID
        """
    ).fetchall()
    if not rows:
        print("There are no leagues yet.")
    for league_id, league_name, seasons, teams in rows:
        print(f"{league_id:>4}  {league_name}  (seasons: {seasons}, teams: {teams})")


def delete_league(con):
    """DELETE-LEAGUE: remove a league that has no seasons or teams."""
    league_id = input("League ID to delete: ").strip()
    used = con.execute(
        "SELECT (SELECT COUNT(*) FROM Season WHERE league_id = ?1) "
        "+ (SELECT COUNT(*) FROM Team WHERE league_id = ?1)",
        (league_id,),
    ).fetchone()[0]
    if used:  # deleting the league would take its seasons and teams with it
        print("That league still has seasons or teams. Delete those first.")
        return
    with con:
        result = con.execute("DELETE FROM League WHERE League_ID = ?", (league_id,))
    if result.rowcount == 0:
        print("No league with that ID.")
    else:
        print("League deleted.")


def ask_season(con):
    """Ask for a league and a season number; return both if the season exists."""
    show_leagues(con)
    league_id = input("League ID: ").strip()
    season_id = input("Season number: ").strip()
    found = con.execute(
        "SELECT 1 FROM Season WHERE season_id = ? AND league_id = ?",
        (season_id, league_id),
    ).fetchone()
    if not found:
        print("No such season in that league.")
        return None
    return league_id, season_id


def create_season(con):
    """CREATE-SEASON: add a season to a league."""
    leagues = show_leagues(con)
    if not leagues:
        print("Add a league first.")
        return
    league_id = input("League ID: ").strip()
    if league_id not in {str(row[0]) for row in leagues}:
        print("No league with that ID.")
        return
    season_id = input("Season number: ").strip()
    if not season_id.isdigit():
        print("The season number must be a whole number.")
        return
    taken = con.execute(
        "SELECT 1 FROM Season WHERE season_id = ? AND league_id = ?",
        (season_id, league_id),
    ).fetchone()
    if taken:
        print("That league already has that season.")
        return

    with con:
        con.execute(
            "INSERT INTO Season (season_id, league_id) VALUES (?, ?)",
            (season_id, league_id),
        )
    print("Season added.")


def list_seasons(con):
    """Show every season with its league and number of games (a count)."""
    rows = con.execute(
        """
        SELECT League.League_Name, Season.season_id, COUNT(Game.Game_ID)
        FROM Season
        JOIN League ON League.League_ID = Season.league_id
        LEFT JOIN Game ON Game.Season_ID = Season.season_id
                      AND Game.League_ID = Season.league_id
        GROUP BY Season.season_id, Season.league_id
        ORDER BY League.League_Name, Season.season_id
        """
    ).fetchall()
    if not rows:
        print("There are no seasons yet.")
    for league_name, season_id, games in rows:
        print(f"{league_name}  season {season_id}  ({games} games)")


def delete_season(con):
    """REMOVE-SEASON: remove a season that has no games, rosters or awards."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    awards = con.execute(
        "SELECT (SELECT COUNT(*) FROM Player_Recepient WHERE season_id = ?1 AND league_id = ?2) "
        "+ (SELECT COUNT(*) FROM Team_Recepient WHERE season_id = ?1 AND league_id = ?2)",
        (season_id, league_id),
    ).fetchone()[0]
    if awards:  # deleting the season would take its awards with it
        print(f"That season still has {awards} award(s). Revoke those first.")
        return
    try:
        with con:
            con.execute(
                "DELETE FROM Postseason WHERE Season_ID = ? AND League_ID = ?",
                (season_id, league_id),
            )
            con.execute(
                "DELETE FROM Season WHERE season_id = ? AND league_id = ?",
                (season_id, league_id),
            )
    except sqlite3.IntegrityError:
        print("That season still has games, rosters or awards. Delete those first.")
        return
    print("Season deleted.")


def show_standings(con):
    """Show each team's wins and losses for a season, worked out from the games."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    rows = con.execute(
        """
        SELECT Team.Team_Name,
               SUM(CASE WHEN (Game.HomeTeam = Team.team_id AND Game.Home_Score > Game.Away_Score)
                          OR (Game.AwayTeam = Team.team_id AND Game.Away_Score > Game.Home_Score)
                        THEN 1 ELSE 0 END) AS wins,
               SUM(CASE WHEN (Game.HomeTeam = Team.team_id AND Game.Home_Score < Game.Away_Score)
                          OR (Game.AwayTeam = Team.team_id AND Game.Away_Score < Game.Home_Score)
                        THEN 1 ELSE 0 END) AS losses
        FROM Game
        JOIN Team ON Team.team_id IN (Game.HomeTeam, Game.AwayTeam)
        WHERE Game.Season_ID = ? AND Game.League_ID = ?
          AND (Game.Round IS NULL OR Game.Round = '')
          AND Game.Home_Score IS NOT NULL AND Game.Away_Score IS NOT NULL
        GROUP BY Team.team_id
        ORDER BY wins DESC, losses ASC, Team.Team_Name
        """,
        (season_id, league_id),
    ).fetchall()
    if not rows:
        print("No finished regular season games for that season yet.")
    for team_name, wins, losses in rows:
        print(f"{team_name:<15} {wins:>3} - {losses}")


def ask_roster_spot(con):
    """Ask for a team and a season; return (team_id, league_id, season_id)."""
    team_id = ask_team_id(con)
    if team_id is None:
        return None
    league_id = con.execute(
        "SELECT league_id FROM Team WHERE team_id = ?", (team_id,)
    ).fetchone()[0]
    season_id = input("Season number: ").strip()
    found = con.execute(
        "SELECT 1 FROM Season WHERE season_id = ? AND league_id = ?",
        (season_id, league_id),
    ).fetchone()
    if not found:
        print("That league has no such season.")
        return None
    return team_id, league_id, season_id


def add_player_to_team(con):
    """ADD-PLAYER-TO-TEAM: put a player on a team's roster for a season."""
    spot = ask_roster_spot(con)
    if spot is None:
        return
    team_id, league_id, season_id = spot
    if left_league(con, team_id):
        return
    person_id = input("Player ID: ").strip()
    found = con.execute(
        "SELECT 1 FROM Player WHERE person_id = ?", (person_id,)
    ).fetchone()
    if not found:
        print("No player with that ID.")
        return
    jersey = input("Jersey number (or Enter for the team's next number): ").strip() or None
    if jersey is not None and not jersey.isdigit():
        print("The jersey number must be a whole number.")
        return
    if jersey is None:
        # A player keeps the number he already has on this team; a new player
        # gets the next number after the team's highest.
        old = con.execute(
            "SELECT jersey_number FROM Rostered_Players WHERE person_id = ? "
            "AND team_id = ? AND jersey_number IS NOT NULL LIMIT 1",
            (person_id, team_id),
        ).fetchone()
        if old:
            jersey = old[0]
        else:
            jersey = con.execute(
                "SELECT COALESCE(MAX(jersey_number), 0) + 1 FROM Rostered_Players "
                "WHERE team_id = ?",
                (team_id,),
            ).fetchone()[0]
        print(f"Jersey number {jersey}.")
    start_date = input("Start date (YYYY-MM-DD, or Enter to skip): ").strip() or None
    end_date = input("End date (YYYY-MM-DD, or Enter to skip): ").strip() or None
    already = con.execute(
        "SELECT 1 FROM Rostered_Players "
        "WHERE person_id = ? AND team_id = ? AND season_id = ?",
        (person_id, team_id, season_id),
    ).fetchone()
    if already:
        print("That player is already on that team's roster for that season.")
        return

    with con:
        con.execute(
            "INSERT INTO Rostered_Players (person_id, team_id, season_id, league_id, "
            "jersey_number, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (person_id, team_id, season_id, league_id, jersey, start_date, end_date),
        )
    print("Player added to the roster.")


def show_roster(con):
    """Show a team's roster for a season. This query joins two tables."""
    spot = ask_roster_spot(con)
    if spot is None:
        return
    team_id, league_id, season_id = spot
    rows = con.execute(
        """
        SELECT Person.person_id, Person.name, Rostered_Players.jersey_number,
               Rostered_Players.start_date, Rostered_Players.end_date
        FROM Rostered_Players
        JOIN Person ON Person.person_id = Rostered_Players.person_id
        WHERE Rostered_Players.team_id = ? AND Rostered_Players.season_id = ?
        ORDER BY Rostered_Players.jersey_number IS NULL,
                 Rostered_Players.jersey_number, Person.name
        """,
        (team_id, season_id),
    ).fetchall()
    if not rows:
        print("Nobody is on that roster yet.")
    for person_id, name, jersey, start_date, end_date in rows:
        number = f"#{jersey}" if jersey is not None else "-"
        dates = f"{start_date or '?'} to {end_date or 'now'}"
        print(f"{person_id:>4}  {number:<4} {name}  ({dates})")


def remove_player_from_team(con):
    """REMOVE-PLAYER-FROM-TEAM: take a player off a team's roster for a season."""
    spot = ask_roster_spot(con)
    if spot is None:
        return
    team_id, league_id, season_id = spot
    person_id = input("Player ID: ").strip()
    with con:
        result = con.execute(
            "DELETE FROM Rostered_Players "
            "WHERE person_id = ? AND team_id = ? AND season_id = ?",
            (person_id, team_id, season_id),
        )
    if result.rowcount == 0:
        print("That player is not on that roster.")
    else:
        print("Player removed from the roster.")


# The stats on one box score line: (column, what to ask, whole number or decimal).
STATS = [
    ("AB", "At bats", int),
    ("H", "Hits", int),
    ("HR", "Home runs", int),
    ("RBI", "RBIs", int),
    ("K", "Strikeouts (batting)", int),
    ("DP_Into", "Double plays hit into", int),
    ("Walks", "Walks", int),
    ("SB", "Stolen bases", int),
    ("Singles", "Singles", int),
    ("Doubles", "Doubles", int),
    ("Triples", "Triples", int),
    ("Sacfly", "Sacrifice flies", int),
    ("IP", "Innings pitched (2 and 1/3 is 2.333)", float),
    ("BF", "Batters faced", int),
    ("HA", "Hits allowed", int),
    ("R", "Runs allowed", int),
    ("ER", "Earned runs", int),
    ("SO", "Strikeouts (pitching)", int),
    ("P_Walks", "Walks allowed", int),
    ("DP", "Double plays turned", float),
    ("TP", "Triple plays turned", float),
    ("Error", "Errors", int),
]


def find_team(con, team_name, league_id):
    """Return the ID of the team with this name in this league, or None."""
    row = con.execute(
        "SELECT team_id FROM Team WHERE Team_Name = ? AND league_id = ?",
        (team_name, league_id),
    ).fetchone()
    return row[0] if row else None


def ask_optional_int(label, keep=None):
    """Ask for a whole number. Enter gives `keep`. Returns (value, ok)."""
    shown = "skip" if keep is None else keep
    answer = input(f"{label} [{shown}]: ").strip()
    if not answer:
        return keep, True
    if not answer.isdigit():
        print(f"{label} must be a whole number.")
        return None, False
    return int(answer), True


def ask_game(con):
    """Ask for a game ID; return the game's row, or None if there is no such game."""
    game_id = input("Game ID: ").strip()
    row = con.execute(
        "SELECT Game_ID, HomeTeam, AwayTeam, Season_ID, League_ID FROM Game "
        "WHERE Game_ID = ?",
        (game_id,),
    ).fetchone()
    if row is None:
        print("No game with that ID.")
    return row


def add_game(con):
    """ADD-GAME: add a game to a season (scores can be filled in later)."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    home = find_team(con, input("Home team: ").strip(), league_id)
    away = find_team(con, input("Away team: ").strip(), league_id)
    if home is None or away is None:
        print("Both teams must belong to that league.")
        return
    if home == away:
        print("A team cannot play itself.")
        return
    home_score, ok_home = ask_optional_int("Home score")
    away_score, ok_away = ask_optional_int("Away score")
    if not (ok_home and ok_away):
        return
    date_played = input("Date (YYYY-MM-DD): ").strip()
    if not date_played:
        print("A game needs a date.")
        return
    for team_id in (home, away):
        gone = con.execute(
            "SELECT Team_Name, Left_Date FROM Team WHERE team_id = ? AND Left_Date < ?",
            (team_id, date_played),
        ).fetchone()
        if gone:
            print(f"{gone[0]} left the league on {gone[1]}.")
            return
    stadium = input("Stadium address (or Enter to skip): ").strip() or None
    if stadium and not con.execute(
        "SELECT 1 FROM Stadium WHERE Address = ?", (stadium,)
    ).fetchone():
        print("No stadium with that address.")
        return
    round_name = input("Round (for example Final or All-Star Game, or Enter for regular season): ").strip() or None

    with con:
        game_id = con.execute(
            "SELECT COALESCE(MAX(Game_ID), 0) + 1 FROM Game"
        ).fetchone()[0]
        con.execute(
            "INSERT INTO Game (Game_ID, Season_ID, League_ID, Date, Home_Score, "
            "Away_Score, HomeTeam, AwayTeam, Stadium, Round) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (game_id, season_id, league_id, date_played, home_score, away_score,
             home, away, stadium, round_name),
        )
    print(f"Added game {game_id}.")


def list_games(con):
    """Show a season's games with both team names. This query joins three tables."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    rows = con.execute(
        """
        SELECT Game.Game_ID, Game.Date, Home.Team_Name, Game.Home_Score,
               Away.Team_Name, Game.Away_Score, Game.Round
        FROM Game
        JOIN Team AS Home ON Home.team_id = Game.HomeTeam
        JOIN Team AS Away ON Away.team_id = Game.AwayTeam
        WHERE Game.Season_ID = ? AND Game.League_ID = ?
        ORDER BY Game.Game_ID
        """,
        (season_id, league_id),
    ).fetchall()
    if not rows:
        print("There are no games in that season yet.")
    for game_id, played, home, home_score, away, away_score, round_name in rows:
        score = "not played" if home_score is None else f"{home_score}-{away_score}"
        print(f"{game_id:>5}  {played or '-':<10}  {home} vs {away}  {score}  {round_name or ''}")


def modify_game(con):
    """MODIFY-GAME: change a game's date, score, stadium or round."""
    game = ask_game(con)
    if game is None:
        return
    game_id = game[0]
    date_played, home_score, away_score, stadium, round_name = con.execute(
        "SELECT Date, Home_Score, Away_Score, Stadium, Round FROM Game "
        "WHERE Game_ID = ?",
        (game_id,),
    ).fetchone()
    print("Press Enter to keep the current value.")
    new_date = input(f"Date [{date_played or 'none'}]: ").strip() or date_played
    new_home, ok_home = ask_optional_int("Home score", home_score)
    new_away, ok_away = ask_optional_int("Away score", away_score)
    new_stadium = input(f"Stadium address [{stadium or 'none'}]: ").strip() or stadium
    new_round = input(f"Round [{round_name or 'regular season'}]: ").strip() or round_name
    if not (ok_home and ok_away):
        return
    try:
        with con:
            con.execute(
                "UPDATE Game SET Date = ?, Home_Score = ?, Away_Score = ?, "
                "Stadium = ?, Round = ? WHERE Game_ID = ?",
                (new_date, new_home, new_away, new_stadium, new_round, game_id),
            )
    except sqlite3.IntegrityError:
        print("No stadium with that address.")
        return
    print("Game updated.")


def delete_game(con):
    """REMOVE-GAME: remove a game and its box score lines."""
    game = ask_game(con)
    if game is None:
        return
    with con:  # the box score lines point to the game, so they go first
        con.execute("DELETE FROM Box_Score WHERE Game_ID = ?", (game[0],))
        con.execute("DELETE FROM Game WHERE Game_ID = ?", (game[0],))
    print("Game deleted.")


def ask_stats(current=None):
    """Ask for every stat on a box score line; Enter keeps the current value (or 0)."""
    values = {}
    for column, label, kind in STATS:
        keep = current[column] if current else 0
        answer = input(f"{label} [{keep}]: ").strip()
        if not answer:
            values[column] = keep
            continue
        try:
            number = kind(answer)
        except ValueError:
            print(f"{label} must be a number.")
            return None
        if number < 0:
            print(f"{label} cannot be negative.")
            return None
        values[column] = number
    return values


def add_box_score(con):
    """ADD-GAME (box score part): record one player's stats in one game."""
    game = ask_game(con)
    if game is None:
        return
    game_id, home, away = game[0], game[1], game[2]
    person_id = input("Player ID: ").strip()
    if not con.execute(
        "SELECT 1 FROM Player WHERE person_id = ?", (person_id,)
    ).fetchone():
        print("No player with that ID.")
        return
    side = input("Did the player play for the home or away team? ").strip().lower()
    if side not in ("home", "away"):
        print("Please answer home or away.")
        return
    team_id = home if side == "home" else away
    if con.execute(
        "SELECT 1 FROM Box_Score WHERE person_id = ? AND Game_ID = ?",
        (person_id, game_id),
    ).fetchone():
        print("That player already has a line in this game. Use Edit a box score line.")
        return
    stats = ask_stats()
    if stats is None:
        return

    columns = ", ".join(stats)
    marks = ", ".join("?" for _ in stats)
    with con:
        con.execute(
            f"INSERT INTO Box_Score (person_id, Game_ID, team_id, {columns}) "
            f"VALUES (?, ?, ?, {marks})",
            (person_id, game_id, team_id, *stats.values()),
        )
    print("Box score line added.")


def modify_box_score(con):
    """MODIFY-GAME (box score part): change one player's stats in one game."""
    game = ask_game(con)
    if game is None:
        return
    person_id = input("Player ID: ").strip()
    columns = ", ".join(column for column, _, _ in STATS)
    row = con.execute(
        f"SELECT {columns} FROM Box_Score WHERE person_id = ? AND Game_ID = ?",
        (person_id, game[0]),
    ).fetchone()
    if row is None:
        print("That player has no line in this game.")
        return
    print("Press Enter to keep the current value.")
    current = dict(zip((column for column, _, _ in STATS), row))
    stats = ask_stats(current)
    if stats is None:
        return

    assignments = ", ".join(f"{column} = ?" for column in stats)
    with con:
        con.execute(
            f"UPDATE Box_Score SET {assignments} WHERE person_id = ? AND Game_ID = ?",
            (*stats.values(), person_id, game[0]),
        )
    print("Box score line updated.")


def show_box_score(con):
    """CHECK-BOX-SCORE: show a game's score and every player's line."""
    game = ask_game(con)
    if game is None:
        return
    head = con.execute(
        """
        SELECT Home.Team_Name, Game.Home_Score, Away.Team_Name, Game.Away_Score, Game.Round
        FROM Game
        JOIN Team AS Home ON Home.team_id = Game.HomeTeam
        JOIN Team AS Away ON Away.team_id = Game.AwayTeam
        WHERE Game.Game_ID = ?
        """,
        (game[0],),
    ).fetchone()
    home, home_score, away, away_score, round_name = head
    score = "not played" if home_score is None else f"{home_score}-{away_score}"
    print(f"{home} vs {away}: {score}  {round_name or ''}")
    rows = con.execute(
        """
        SELECT Team.Team_Name, Person.name, Box_Score.AB, Box_Score.H, Box_Score.HR,
               Box_Score.RBI, Box_Score.IP, Box_Score.ER, Box_Score.SO
        FROM Box_Score
        JOIN Person ON Person.person_id = Box_Score.person_id
        JOIN Team ON Team.team_id = Box_Score.team_id
        WHERE Box_Score.Game_ID = ?
        ORDER BY Team.Team_Name, Person.name
        """,
        (game[0],),
    ).fetchall()
    if not rows:
        print("No box score lines have been entered for this game.")
    for team, name, ab, h, hr, rbi, ip, er, so in rows:
        print(f"{team:<12} {name:<18} AB {ab} H {h} HR {hr} RBI {rbi} | IP {fmt_ip(ip)} ER {er} SO {so}")


# ---- Stat lookups. Nothing here is stored: every number is added up from Box_Score. ----

# SQL that adds up every stat over a set of box score lines (one line = one player in one game).
TOTALS_SQL = (
    "COUNT(*), SUM(AB), SUM(H), SUM(HR), SUM(RBI), SUM(K), SUM(Walks), SUM(SB), "
    "SUM(Singles), SUM(Doubles), SUM(Triples), SUM(Sacfly), SUM(IP), SUM(BF), "
    "SUM(HA), SUM(R), SUM(ER), SUM(SO), SUM(P_Walks), SUM(DP), SUM(TP), SUM(Error)"
)

# Stats you can rank by or summarise: menu key -> (column, label). Fixed list, so it is safe in SQL.
RANK_STATS = {
    "1": ("H", "Hits"),
    "2": ("HR", "Home runs"),
    "3": ("RBI", "RBIs"),
    "4": ("SB", "Stolen bases"),
    "5": ("Walks", "Walks"),
    "6": ("K", "Batting strikeouts"),
    "7": ("SO", "Pitching strikeouts"),
    "8": ("IP", "Innings pitched"),
}


def ask_player(con):
    """Ask for a player ID; return (person_id, name) or None."""
    person_id = input("Player ID: ").strip()
    row = con.execute(
        "SELECT Person.person_id, Person.name FROM Player "
        "JOIN Person ON Person.person_id = Player.person_id WHERE Player.person_id = ?",
        (person_id,),
    ).fetchone()
    if row is None:
        print("No player with that ID.")
    return row


def ask_rank_stat():
    """Show the stat menu; return (column, label) or None."""
    for key, (_, label) in RANK_STATS.items():
        print(f"  {key}. {label}")
    choice = input("Which stat? ").strip()
    if choice not in RANK_STATS:
        print("That is not one of the stats.")
        return None
    return RANK_STATS[choice]


def fmt_ip(ip):
    """Show innings the baseball way: 9 and 1/3 innings is 9.1."""
    thirds = round(ip * 3)
    return f"{thirds // 3}.{thirds % 3}"


def print_totals(totals):
    """Print batting, pitching and fielding totals from one TOTALS_SQL row."""
    (games, ab, h, hr, rbi, k, walks, sb, singles, doubles, triples, sacfly,
     ip, bf, ha, runs, er, so, p_walks, dp, tp, errors) = totals
    average = f"{h / ab:.3f}" if ab else "-"
    # total bases: a single is 1, a double 2, a triple 3, a home run 4
    slugging = f"{(singles + 2 * doubles + 3 * triples + 4 * hr) / ab:.3f}" if ab else "-"
    print(f"  Games {games}")
    print(f"  Batting:  AB {ab}  H {h}  HR {hr}  RBI {rbi}  K {k}  BB {walks}  SB {sb}  "
          f"2B {doubles}  3B {triples}  SF {sacfly}  AVG {average}  SLG {slugging}")
    if ip:
        era = f"{9 * er / ip:.2f}"
        print(f"  Pitching: IP {fmt_ip(ip)}  BF {bf}  H {ha}  R {runs}  ER {er}  SO {so}  "
              f"BB {p_walks}  ERA {era}")
    print(f"  Fielding: DP {dp:g}  TP {tp:g}  Errors {errors}")


def player_season_stats(con):
    """LOOKUP-PLAYER-STATS (one season): a player's totals for one season."""
    player = ask_player(con)
    if player is None:
        return
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    totals = con.execute(
        f"SELECT {TOTALS_SQL} FROM Box_Score "
        "JOIN Game ON Game.Game_ID = Box_Score.Game_ID "
        "WHERE Box_Score.person_id = ? AND Game.Season_ID = ? AND Game.League_ID = ?",
        (player[0], season_id, league_id),
    ).fetchone()
    if totals[0] == 0:
        print(f"{player[1]} has no box score lines in that season.")
        return
    print(f"{player[1]}, season {season_id}:")
    print_totals(totals)


def player_career_stats(con):
    """LOOKUP-PLAYER-STATS (all seasons): season by season, then career totals."""
    player = ask_player(con)
    if player is None:
        return
    by_season = con.execute(
        f"""
        SELECT League.League_Name, Game.Season_ID, {TOTALS_SQL}
        FROM Box_Score
        JOIN Game ON Game.Game_ID = Box_Score.Game_ID
        JOIN League ON League.League_ID = Game.League_ID
        WHERE Box_Score.person_id = ?
        GROUP BY Game.League_ID, Game.Season_ID
        ORDER BY Game.League_ID, Game.Season_ID
        """,
        (player[0],),
    ).fetchall()
    if not by_season:
        print(f"{player[1]} has no box score lines yet.")
        return
    print(f"{player[1]}:")
    for league_name, season_id, *totals in by_season:
        ab, h, hr, ip, er = totals[1], totals[2], totals[3], totals[12], totals[16]
        average = f"{h / ab:.3f}" if ab else "-"
        era = f"{9 * er / ip:.2f}" if ip else "-"
        print(f"  {league_name} season {season_id}: G {totals[0]}  AB {ab}  H {h}  HR {hr}  "
              f"AVG {average}  IP {fmt_ip(ip)}  ERA {era}")
    career = con.execute(
        f"SELECT {TOTALS_SQL} FROM Box_Score WHERE person_id = ?", (player[0],)
    ).fetchone()
    print("Career totals:")
    print_totals(career)


def team_stats(con):
    """LOOKUP-TEAM-STATS: a team's record, runs and player totals for a season."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    team_id = find_team(con, input("Team name: ").strip(), league_id)
    if team_id is None:
        print("No team with that name in that league.")
        return
    wins, losses, scored, allowed = con.execute(
        """
        SELECT
          COALESCE(SUM(CASE WHEN (HomeTeam = :t AND Home_Score > Away_Score)
                              OR (AwayTeam = :t AND Away_Score > Home_Score) THEN 1 ELSE 0 END), 0),
          COALESCE(SUM(CASE WHEN (HomeTeam = :t AND Home_Score < Away_Score)
                              OR (AwayTeam = :t AND Away_Score < Home_Score) THEN 1 ELSE 0 END), 0),
          COALESCE(SUM(CASE WHEN HomeTeam = :t THEN Home_Score ELSE Away_Score END), 0),
          COALESCE(SUM(CASE WHEN HomeTeam = :t THEN Away_Score ELSE Home_Score END), 0)
        FROM Game
        WHERE Season_ID = :s AND League_ID = :l AND :t IN (HomeTeam, AwayTeam)
          AND Home_Score IS NOT NULL AND Away_Score IS NOT NULL
        """,
        {"t": team_id, "s": season_id, "l": league_id},
    ).fetchone()
    totals = con.execute(
        f"SELECT {TOTALS_SQL} FROM Box_Score "
        "JOIN Game ON Game.Game_ID = Box_Score.Game_ID "
        "WHERE Box_Score.team_id = ? AND Game.Season_ID = ? AND Game.League_ID = ?",
        (team_id, season_id, league_id),
    ).fetchone()
    print(f"Record (all games): {wins}-{losses}   Runs scored {scored}   Runs allowed {allowed}")
    if totals[0] == 0:
        print("No box score lines for this team in that season yet.")
        return
    print("Player totals:")
    print_totals(totals)


def season_leaders(con):
    """Top five players in a season for one stat (SUM, grouped by player)."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    stat = ask_rank_stat()
    if stat is None:
        return
    column, label = stat
    rows = con.execute(
        f"""
        SELECT Person.name, SUM(Box_Score.{column}) AS total
        FROM Box_Score
        JOIN Game ON Game.Game_ID = Box_Score.Game_ID
        JOIN Person ON Person.person_id = Box_Score.person_id
        WHERE Game.Season_ID = ? AND Game.League_ID = ?
        GROUP BY Box_Score.person_id
        HAVING total > 0
        ORDER BY total DESC, Person.name
        LIMIT 5
        """,
        (season_id, league_id),
    ).fetchall()
    if not rows:
        print("Nobody has any of that stat yet.")
    for place, (name, total) in enumerate(rows, start=1):
        print(f"{place}. {name:<20} {total:g}")


def stat_summary(con):
    """Sum, average and best single game for one stat across a range of seasons."""
    show_leagues(con)
    league_id = input("League ID: ").strip()
    first = input("First season number: ").strip()
    last = input("Last season number: ").strip()
    if not (first.isdigit() and last.isdigit()) or int(first) > int(last):
        print("Enter two season numbers, the first no bigger than the last.")
        return
    stat = ask_rank_stat()
    if stat is None:
        return
    column, label = stat
    where = "Game.League_ID = ? AND Game.Season_ID BETWEEN ? AND ?"
    params = (league_id, int(first), int(last))
    lines, total, average, best = con.execute(
        f"""
        SELECT COUNT(*), SUM(Box_Score.{column}), AVG(Box_Score.{column}), MAX(Box_Score.{column})
        FROM Box_Score JOIN Game ON Game.Game_ID = Box_Score.Game_ID
        WHERE {where}
        """,
        params,
    ).fetchone()
    if lines == 0:
        print("No box score lines in that range.")
        return
    print(f"{label}, seasons {first}-{last}: total {total:g}, "
          f"average per box score line {average:.3f}, best single game {best:g}")
    holder = con.execute(
        f"""
        SELECT Person.name, Game.Season_ID, Game.Game_ID
        FROM Box_Score
        JOIN Game ON Game.Game_ID = Box_Score.Game_ID
        JOIN Person ON Person.person_id = Box_Score.person_id
        WHERE {where} AND Box_Score.{column} = ?
        ORDER BY Game.Season_ID, Game.Game_ID LIMIT 1
        """,
        (*params, best),
    ).fetchone()
    if best and holder:
        print(f"First to do it: {holder[0]} (season {holder[1]}, game {holder[2]})")


def coach_lookup(con):
    """LOOKUP-COACH-STATS: a coach's record and the teams they work for."""
    person_id = input("Coach ID: ").strip()
    row = con.execute(
        "SELECT Person.name, coach.Occupation, coach.Wins, coach.Loses FROM coach "
        "JOIN Person ON Person.person_id = coach.person_id WHERE coach.person_id = ?",
        (person_id,),
    ).fetchone()
    if row is None:
        print("No coach with that ID.")
        return
    name, occupation, wins, losses = row
    print(f"{name} ({occupation or 'no role'}): record {wins or 0}-{losses or 0}")
    teams = con.execute(
        """
        SELECT Team.Team_Name, League.League_Name FROM WorksFor
        JOIN Team ON Team.team_id = WorksFor.team_id
        JOIN League ON League.League_ID = Team.league_id
        WHERE WorksFor.manager = :p OR WorksFor.hittingCoach = :p
           OR WorksFor.pitchingCoach = :p
        """,
        {"p": person_id},
    ).fetchall()
    if not teams:
        print("Not assigned to a team.")
    for team_name, league_name in teams:
        print(f"  Works for {team_name} ({league_name})")


# ---- Awards: an award is a name; giving it records who got it in which season. ----

def show_awards(con):
    """Print every award with how many times it has been given. Returns the rows."""
    rows = con.execute(
        """
        SELECT Awards.Award_ID, Awards.Award_Name,
               (SELECT COUNT(*) FROM Player_Recepient WHERE Award_ID = Awards.Award_ID)
             + (SELECT COUNT(*) FROM Team_Recepient WHERE Award_ID = Awards.Award_ID)
        FROM Awards ORDER BY Awards.Award_ID
        """
    ).fetchall()
    for award_id, name, given in rows:
        print(f"{award_id:>4}  {name}  (given {given} time{'s' if given != 1 else ''})")
    return rows


def list_awards(con):
    if not show_awards(con):
        print("There are no awards yet.")


def ask_award(con):
    """Show the awards, ask which one; return (Award_ID, Award_Name) or None."""
    if not show_awards(con):
        print("Add an award first.")
        return None
    award_id = input("Award ID: ").strip()
    row = con.execute(
        "SELECT Award_ID, Award_Name FROM Awards WHERE Award_ID = ?", (award_id,)
    ).fetchone()
    if row is None:
        print("No award with that ID.")
    return row


def add_award(con):
    """ADD-AWARD: create a new award."""
    name = input("Award name: ").strip()
    if not name:
        print("The award needs a name.")
        return
    if con.execute(
        "SELECT 1 FROM Awards WHERE lower(Award_Name) = lower(?)", (name,)
    ).fetchone():
        print("There is already an award with that name.")
        return
    with con:
        award_id = con.execute(
            "SELECT COALESCE(MAX(Award_ID), 0) + 1 FROM Awards"
        ).fetchone()[0]
        con.execute("INSERT INTO Awards (Award_ID, Award_Name) VALUES (?, ?)", (award_id, name))
    print(f"Added award {award_id}.")


def delete_award(con):
    """REMOVE-AWARD: delete an award nobody has received."""
    award = ask_award(con)
    if award is None:
        return
    given = con.execute(
        "SELECT (SELECT COUNT(*) FROM Player_Recepient WHERE Award_ID = ?) "
        "+ (SELECT COUNT(*) FROM Team_Recepient WHERE Award_ID = ?)",
        (award[0], award[0]),
    ).fetchone()[0]
    if given:
        print(f"{award[1]} has been given {given} time(s). Revoke those first.")
        return
    with con:
        con.execute("DELETE FROM Awards WHERE Award_ID = ?", (award[0],))
    print("Award deleted.")


def give_player_award(con):
    """GIVE-AWARD (player): record that a player won an award in a season."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    award = ask_award(con)
    if award is None:
        return
    player = ask_player(con)
    if player is None:
        return
    if con.execute(
        "SELECT 1 FROM Player_Recepient WHERE season_id = ? AND league_id = ? "
        "AND Award_ID = ? AND person_id = ?",
        (season_id, league_id, award[0], player[0]),
    ).fetchone():
        print("That player already has this award for that season.")
        return
    with con:
        recepient_id = con.execute(
            "SELECT COALESCE(MAX(Recepient_ID), 0) + 1 FROM Player_Recepient"
        ).fetchone()[0]
        con.execute(
            "INSERT INTO Player_Recepient (Recepient_ID, season_id, league_id, Award_ID, person_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (recepient_id, season_id, league_id, award[0], player[0]),
        )
    print(f"Gave {award[1]} to {player[1]}.")


def give_team_award(con):
    """GIVE-AWARD (team): record that a team won an award in a season."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    award = ask_award(con)
    if award is None:
        return
    team_name = input("Team name: ").strip()
    team_id = find_team(con, team_name, league_id)
    if team_id is None:
        print("No team with that name in that league.")
        return
    if con.execute(
        "SELECT 1 FROM Team_Recepient WHERE season_id = ? AND league_id = ? "
        "AND Award_ID = ? AND team_id = ?",
        (season_id, league_id, award[0], team_id),
    ).fetchone():
        print("That team already has this award for that season.")
        return
    with con:
        recepient_id = con.execute(
            "SELECT COALESCE(MAX(Recepient_ID), 0) + 1 FROM Team_Recepient"
        ).fetchone()[0]
        con.execute(
            "INSERT INTO Team_Recepient (Recepient_ID, season_id, league_id, Award_ID, team_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (recepient_id, season_id, league_id, award[0], team_id),
        )
    print(f"Gave {award[1]} to {team_name}.")


def revoke_player_award(con):
    """REVOKE-AWARD (player): take an award back from a player."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    award = ask_award(con)
    if award is None:
        return
    player = ask_player(con)
    if player is None:
        return
    with con:
        removed = con.execute(
            "DELETE FROM Player_Recepient WHERE season_id = ? AND league_id = ? "
            "AND Award_ID = ? AND person_id = ?",
            (season_id, league_id, award[0], player[0]),
        ).rowcount
    print("Award revoked." if removed else "That player does not have this award for that season.")


def revoke_team_award(con):
    """REVOKE-AWARD (team): take an award back from a team."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    award = ask_award(con)
    if award is None:
        return
    team_id = find_team(con, input("Team name: ").strip(), league_id)
    if team_id is None:
        print("No team with that name in that league.")
        return
    with con:
        removed = con.execute(
            "DELETE FROM Team_Recepient WHERE season_id = ? AND league_id = ? "
            "AND Award_ID = ? AND team_id = ?",
            (season_id, league_id, award[0], team_id),
        ).rowcount
    print("Award revoked." if removed else "That team does not have this award for that season.")


def show_season_awards(con):
    """Show who won what in a season (players and teams together)."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    rows = con.execute(
        """
        SELECT Awards.Award_Name, Person.name, 'player'
        FROM Player_Recepient
        JOIN Awards ON Awards.Award_ID = Player_Recepient.Award_ID
        JOIN Person ON Person.person_id = Player_Recepient.person_id
        WHERE Player_Recepient.season_id = ? AND Player_Recepient.league_id = ?
        UNION ALL
        SELECT Awards.Award_Name, Team.Team_Name, 'team'
        FROM Team_Recepient
        JOIN Awards ON Awards.Award_ID = Team_Recepient.Award_ID
        JOIN Team ON Team.team_id = Team_Recepient.team_id
        WHERE Team_Recepient.season_id = ? AND Team_Recepient.league_id = ?
        ORDER BY 1, 2
        """,
        (season_id, league_id, season_id, league_id),
    ).fetchall()
    if not rows:
        print("No awards have been given for that season.")
    for award_name, winner, kind in rows:
        print(f"{award_name:<25} {winner} ({kind})")


# ---- Stadiums ----

def ask_stadium(con):
    """Ask for a stadium address; return (Address, StadiumName) or None."""
    address = input("Stadium address: ").strip()
    row = con.execute(
        "SELECT Address, StadiumName FROM Stadium WHERE Address = ?", (address,)
    ).fetchone()
    if row is None:
        print("No stadium with that address.")
    return row


def add_stadium(con):
    """ADD-STADIUM: add a stadium, optionally with its home team."""
    address = input("Stadium address: ").strip()
    if not address:
        print("The stadium needs an address.")
        return
    if con.execute("SELECT 1 FROM Stadium WHERE Address = ?", (address,)).fetchone():
        print("There is already a stadium at that address.")
        return
    name = input("Stadium name: ").strip() or None
    home_team = None
    team_name = input("Home team name (or Enter to skip): ").strip()
    if team_name:
        show_leagues(con)
        home_team = find_team(con, team_name, input("League ID: ").strip())
        if home_team is None:
            print("No team with that name in that league.")
            return
        if left_league(con, home_team):
            return
    with con:
        con.execute(
            "INSERT INTO Stadium (Address, StadiumName, Home_Team) VALUES (?, ?, ?)",
            (address, name, home_team),
        )
    print("Stadium added.")


def list_stadiums(con):
    """Show every stadium with its home team. This query joins two tables."""
    rows = con.execute(
        """
        SELECT Stadium.Address, Stadium.StadiumName, Team.Team_Name
        FROM Stadium LEFT JOIN Team ON Team.team_id = Stadium.Home_Team
        ORDER BY Stadium.Address
        """
    ).fetchall()
    if not rows:
        print("There are no stadiums yet.")
    for address, name, team in rows:
        print(f"{address}  {name or '(no name)'}  home team: {team or 'none'}")


def delete_stadium(con):
    """REMOVE-STADIUM: delete a stadium that no game was played in."""
    stadium = ask_stadium(con)
    if stadium is None:
        return
    games = con.execute(
        "SELECT COUNT(*) FROM Game WHERE Stadium = ?", (stadium[0],)
    ).fetchone()[0]
    if games:
        print(f"{games} game(s) were played there. Change those games first.")
        return
    with con:
        con.execute("DELETE FROM Stadium WHERE Address = ?", (stadium[0],))
    print("Stadium deleted.")


def change_home_stadium(con):
    """CHANGE-HOME-STADIUM: make a stadium a team's home (a team has one home)."""
    team_id = ask_team_id(con)
    if team_id is None or left_league(con, team_id):
        return
    stadium = ask_stadium(con)
    if stadium is None:
        return
    with con:
        con.execute("UPDATE Stadium SET Home_Team = NULL WHERE Home_Team = ?", (team_id,))
        con.execute(
            "UPDATE Stadium SET Home_Team = ? WHERE Address = ?", (team_id, stadium[0])
        )
    print("Home stadium changed.")


# ---- Postseason: the bracket is worked out from the games that have a Round. ----

def create_postseason(con):
    """CREATE-POSTSEASON: give a season a postseason."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    if con.execute(
        "SELECT 1 FROM Postseason WHERE Season_ID = ? AND League_ID = ?",
        (season_id, league_id),
    ).fetchone():
        print("That season already has a postseason.")
        return
    with con:
        con.execute(
            "INSERT INTO Postseason (Postseason_ID, Season_ID, League_ID) VALUES (1, ?, ?)",
            (season_id, league_id),
        )
    print("Postseason created. Add its games with a Round name such as Semifinal or Final.")


def delete_postseason(con):
    """REMOVE-POSTSEASON: delete a season's postseason if no round has games."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    games = con.execute(
        "SELECT COUNT(*) FROM Game WHERE Season_ID = ? AND League_ID = ? "
        "AND Round IS NOT NULL AND Round NOT IN ('', 'All-Star Game')",
        (season_id, league_id),
    ).fetchone()[0]
    if games:
        print(f"{games} postseason game(s) exist. Delete them or clear their Round first.")
        return
    with con:
        removed = con.execute(
            "DELETE FROM Postseason WHERE Season_ID = ? AND League_ID = ?",
            (season_id, league_id),
        ).rowcount
    print("Postseason removed." if removed else "That season has no postseason.")


def show_bracket(con):
    """Show a season's postseason round by round, with each round's winner."""
    chosen = ask_season(con)
    if chosen is None:
        return
    league_id, season_id = chosen
    if not con.execute(
        "SELECT 1 FROM Postseason WHERE Season_ID = ? AND League_ID = ?",
        (season_id, league_id),
    ).fetchone():
        print("That season has no postseason. Create one first.")
        return
    rounds = con.execute(
        "SELECT Round FROM Game WHERE Season_ID = ? AND League_ID = ? "
        "AND Round IS NOT NULL AND Round NOT IN ('', 'All-Star Game') "
        "GROUP BY Round ORDER BY MIN(Game_ID)",
        (season_id, league_id),
    ).fetchall()
    if not rounds:
        print("No postseason games have been added yet.")
        return
    champion = None
    for (round_name,) in rounds:
        games = con.execute(
            """
            SELECT Game.Game_ID, Home.Team_Name, Game.Home_Score, Away.Team_Name, Game.Away_Score
            FROM Game
            JOIN Team AS Home ON Home.team_id = Game.HomeTeam
            JOIN Team AS Away ON Away.team_id = Game.AwayTeam
            WHERE Game.Season_ID = ? AND Game.League_ID = ? AND Game.Round = ?
            ORDER BY Game.Game_ID
            """,
            (season_id, league_id, round_name),
        ).fetchall()
        print(round_name)
        # A round can hold several series (two semifinals): group the games by which two teams played.
        series = {}
        for game in games:
            series.setdefault(frozenset((game[1], game[3])), []).append(game)
        winners = []
        for matchup, series_games in series.items():
            wins = {}
            for game_id, home, home_score, away, away_score in series_games:
                if home_score is None or away_score is None:
                    print(f"  {home} vs {away}  not played")
                    continue
                print(f"  {home} {home_score} - {away_score} {away}")
                if home_score != away_score:
                    top = home if home_score > away_score else away
                    wins[top] = wins.get(top, 0) + 1
            ranked = sorted(wins.items(), key=lambda item: -item[1])
            if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]):
                low = min(wins.get(team, 0) for team in matchup)
                print(f"    Winner: {ranked[0][0]} ({ranked[0][1]}-{low})")
                winners.append(ranked[0][0])
            else:
                print("    Winner: undecided")
        champion = winners[0] if len(series) == 1 and len(winners) == 1 else None
    if champion:
        print(f"Champion: {champion}")


# To add a method: write a function above, then give it a line here.
MENU = {
    "1": ("Add a player", create_player),
    "2": ("List players", list_players),
    "3": ("Delete a player", delete_player),
    "4": ("Modify a player", modify_player),
    "5": ("Add a team", create_team),
    "6": ("List teams", list_teams),
    "7": ("Delete a team", delete_team),
    "8": ("Rename a team", rename_team),
    "9": ("Add a coach", create_coach),
    "10": ("List coaches", list_coaches),
    "11": ("Modify a coach", modify_coach),
    "12": ("Delete a coach", delete_coach),
    "13": ("Assign a coach to a team", add_coach_to_team),
    "14": ("Remove a coach from a team", remove_coach_from_team),
    "15": ("Add a league", create_league),
    "16": ("List leagues", list_leagues),
    "17": ("Delete a league", delete_league),
    "18": ("Add a season", create_season),
    "19": ("List seasons", list_seasons),
    "20": ("Delete a season", delete_season),
    "21": ("Season standings", show_standings),
    "22": ("Add a player to a team", add_player_to_team),
    "23": ("Show a team's roster", show_roster),
    "24": ("Remove a player from a team", remove_player_from_team),
    "25": ("Add a game", add_game),
    "26": ("List a season's games", list_games),
    "27": ("Modify a game", modify_game),
    "28": ("Delete a game", delete_game),
    "29": ("Add a box score line", add_box_score),
    "30": ("Edit a box score line", modify_box_score),
    "31": ("Show a game's box score", show_box_score),
    "32": ("Player stats for a season", player_season_stats),
    "33": ("Player stats, season by season and career", player_career_stats),
    "34": ("Team stats for a season", team_stats),
    "35": ("Season leaders for a stat", season_leaders),
    "36": ("Stat summary over a range of seasons", stat_summary),
    "37": ("Look up a coach", coach_lookup),
    "38": ("Add an award", add_award),
    "39": ("List awards", list_awards),
    "40": ("Delete an award", delete_award),
    "41": ("Give an award to a player", give_player_award),
    "42": ("Give an award to a team", give_team_award),
    "43": ("Revoke a player's award", revoke_player_award),
    "44": ("Revoke a team's award", revoke_team_award),
    "45": ("Show a season's awards", show_season_awards),
    "46": ("Add a stadium", add_stadium),
    "47": ("List stadiums", list_stadiums),
    "48": ("Delete a stadium", delete_stadium),
    "49": ("Change a team's home stadium", change_home_stadium),
    "50": ("Create a postseason", create_postseason),
    "51": ("Delete a postseason", delete_postseason),
    "52": ("Show a postseason bracket", show_bracket),
    "53": ("Remove a team from its league (keeps its history)", remove_team_from_league),
}


def main():
    con = connect()
    try:
        while True:
            print()
            for key, (label, _) in MENU.items():
                print(f"{key}. {label}")
            print("0. Quit")
            choice = input("Choose: ").strip()
            if choice == "0":
                break
            if choice not in MENU:
                print("That is not an option.")
            else:
                try:
                    MENU[choice][1](con)
                except sqlite3.Error as error:
                    print(f"Database error: {error}")
            # Wait, so the menu does not push the result off the screen.
            input("\nPress Enter to return to the menu...")
    finally:
        con.close()


if __name__ == "__main__":
    main()
