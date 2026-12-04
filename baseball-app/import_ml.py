"""Load the Minor League (ML) Season 1 workbook into the baseball database.

Usage:  python3 -I import_ml.py DATABASE_FILE WORKBOOK.xlsx

The minor league is a separate league (league 2): its teams, players, managers and coaches are
new rows even when a name is also used in the ASA league. The workbook is different from the ASA ones:

  * every game sheet is a play-by-play of each at-bat (no AB / H summary), so batting is counted
    from the at-bat cells;
  * pitchers have innings, earned runs, strikeouts and walks, but no batters faced, hits allowed
    or runs allowed. Those three are SIMULATED from the other team's batting line and the real score
    (same method as simulate_postseason.py), and the script says so;
  * there are no dates, so the dates come from the league's usual rule (see DATES below).

Everything is loaded in one transaction: if a check fails nothing is written.
"""

import os
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python -I leaves this out
import import_data
from simulate_postseason import proportional, split

LEAGUE_ID, SEASON_ID, LEAGUE_NAME = 2, 1, "Minor League"
ALL_STAR = "All-Star Game"

# Spellings in the game sheets for a player the PLAYER STATS sheet lists under another name.
# Each pair was checked: the two spellings' games add up to the G column of PLAYER STATS and the
# team matches.
ML_ALIASES = {
    "Baby Kong": "Baby DK", "Dixie Kong": "Dixie", "Donkey Kong": "DK", "Funky Kong": "Funky",
    "Tiny Kong": "Tiny", "Petey": "Petey Piranha", "Walu": "Waluigi", "Britter": "Brown Kritter",
    "Kritter": "Green Kritter", "Junior": "Bowser Jr", "Blue DB": "Blue Dry Bones",
    "Blue Bones": "Blue Dry Bones", "Green DB": "Green Dry Bones", "Green Bones": "Green Dry Bones",
    "Monty Mole": "Monty", "Monty Moles": "Monty", "Light Green Toad": "Green Toad",
    "Toad": "Red Toad", "Jake": "Yu Narukami",
}
# Two teams changed their name during the season: Monkeys -> Monarchs (after W2G3) and
# Muscles -> Spitballs (after W3G2; the scoreboard of W3G7 reads "Muscles/Spitballs").
TEAM_NAMES = {"Monkeys": "Monarchs", "Muscles": "Spitballs", "SPITBALLS": "Spitballs", "Spitballs": "Spitballs"}
RENAMES = {"Monarchs": "Monkeys", "Spitballs": "Muscles"}  # current name -> earlier name
# The two all-star teams. The all-star sheet labels them Monsters and Wilds, but the Scores sheet
# calls them First Team (15) and Second Team (6).
ALL_STAR_TEAMS = {"Monsters": "First Team", "Wilds": "Second Team"}
# The field in cell B1 of a game sheet -> a Stadium. Same field written differently is one stadium,
# and fields that ASA already has reuse the ASA Stadium row.
STADIUMS = {
    "Mario": "Mario", "Mario Stadium": "Mario", "Wario": "Wario City", "Wario City": "Wario City",
    "DK Jungle": "Jungle", "Jungle": "Jungle", "DK": "DK", "Daisy Cruiser": "Cruiser",
    "Yoshi": "Park", "Yoshi Park": "Park", "Playroom": "Playroom", "Juniors": "Juniors",
    "Bowser": "Bowser",
}
ML_SHEET = re.compile(r"W\dG\d|All-Star")
STAT_ORDER = ["AB", "H", "HR", "RBI", "K", "DP_Into", "Walks", "SB", "Singles", "Doubles", "Triples",
              "Sacfly", "IP", "BF", "HA", "R", "ER", "SO", "P_Walks", "DP", "TP", "Error"]


def ml_innings(text):
    """ML writes innings as 2.3 for 2 and 1/3 and 2.6 for 2 and 2/3 (like Season 4)."""
    if text == "0.001":  # W1G6: a pitcher who faced batters but got no out; the sheet writes 0.001
        return 0.0
    return import_data.s4_innings(text)


def read_at_bat(token):
    """One at-bat cell -> (rbi, counts). Counts has the kind of at-bat."""
    words = token.split()
    rbi = 0
    if words and re.fullmatch(r"\d*RBI", words[0]):
        rbi = int(words[0][:-3] or 1)
        words = words[1:]
    text = " ".join(words)
    kind = Counter()
    if "Single" in text:
        kind["Singles"] += 1
    elif "Double" in text:
        kind["Doubles"] += 1
    elif "Triple" in text:
        kind["Triples"] += 1
    elif text.startswith("HR"):
        kind["HR"] += 1
    elif text == "Strikeout":
        kind["K"] += 1
    elif text in ("Walk", "HBP"):  # a hit by pitch puts the batter on base like a walk
        kind["Walks"] += 1
    elif text.startswith("Sacfly"):
        kind["Sacfly"] += 1
    elif text.startswith("Sacbunt"):
        kind["Sacbunt"] += 1
    if text.startswith("DP") or text.startswith("TP"):
        kind["DP_Into"] += 1  # grounded into a double or triple play
    return rbi, kind


def canon(name):
    name = name.rstrip("*").strip()
    return ML_ALIASES.get(name, name)


def read_ml_games(book):
    games, problems = [], []
    for sheet in book:
        if not ML_SHEET.fullmatch(sheet):
            continue
        cells = book[sheet]
        get = lambda r, c: cells.get((r, c))
        is_asg = sheet == "All-Star"
        sides, raw = [], []
        for first in (2, 12):
            team = get(first, 1)
            raw.append(team)
            team = ALL_STAR_TEAMS[team] if is_asg else TEAM_NAMES.get(team, team)
            lines = []
            for r in range(first, first + 9):
                name = canon(get(r, 2) or "")
                counts, rbi, pa = Counter(), 0, 0
                for c in range(3, 9):
                    token = get(r, c)
                    if not token:
                        continue
                    if "missing rbi" in token:  # a note, not an at-bat
                        problems.append(f"{sheet}: {name} has a note that RBIs are missing")
                        continue
                    r_rbi, kind = read_at_bat(token)
                    rbi += r_rbi
                    pa += 1
                    counts.update(kind)
                hits = counts["Singles"] + counts["Doubles"] + counts["Triples"] + counts["HR"]
                stats = {k: 0 for k in STAT_ORDER}
                stats.update(
                    AB=pa - counts["Walks"] - counts["Sacfly"] - counts["Sacbunt"], H=hits,
                    HR=counts["HR"], RBI=rbi, K=counts["K"], DP_Into=counts["DP_Into"],
                    Walks=counts["Walks"], Singles=counts["Singles"], Doubles=counts["Doubles"],
                    Triples=counts["Triples"], Sacfly=counts["Sacfly"],
                    SB=int(import_data.number(get(r, 16))), Error=int(import_data.number(get(r, 15))),
                    DP=import_data.number(get(r, 11)), TP=import_data.number(get(r, 12)),
                    IP=ml_innings(get(r, 9)), P_Walks=int(import_data.number(get(r, 17))),
                    ER=int(import_data.number(get(r, 18))), SO=int(import_data.number(get(r, 19))))
                lines.append((name, stats))
            sides.append((team, lines))
        # the scoreboard rows can be in either order; match them by team name
        score = {}
        for r in (22, 23):
            label = get(r, 1) or ""
            for part in label.split("/"):
                part = ALL_STAR_TEAMS[part] if is_asg else TEAM_NAMES.get(part.strip(), part.strip())
                for team, _ in sides:
                    if part == team:
                        score[team] = int(import_data.number(get(r, 2)))
        (away, away_lines), (home, home_lines) = sides
        if len(score) != 2:
            problems.append(f"{sheet}: cannot tell which score belongs to which team")
            score = {away: 0, home: 0}
        games.append({
            "sheet": sheet, "stadium": STADIUMS[re.sub(r"\s+(Day|Night|D|N|\?)$", "", get(1, 2).strip(),
                                                      flags=re.I)],
            "away_raw": raw[0], "home_raw": raw[1],
            "away": away, "away_lines": away_lines, "away_score": score[away],
            "home": home, "home_lines": home_lines, "home_score": score[home],
            "round": ALL_STAR if is_asg else None, "mvp": get(22, 4) if get(22, 3) == "MVP" else None,
        })
    return games, problems


# ------------------------------------------------------------------ the rest

# Made-up staff (the workbook names no managers or coaches): manager, hitting coach, pitching coach.
STAFF = {
    "Wilds": ("Ray Dunmore", "Pete Alvarez", "Hal Winters"),
    "Knights": ("Carl Ibsen", "Troy Mackey", "Dean Ostrow"),
    "Rookies": ("Gil Hammond", "Nate Kessler", "Owen Prather"),
    "Bows": ("Lena Voss", "Abe Tolliver", "Ruth Calder"),
    "Fireballs": ("Marty Quill", "Del Santoro", "Fran Okafor"),
    "Spitballs": ("Otis Grady", "Wes Lindqvist", "Kit Bellamy"),
    "Monsters": ("Barb Hatcher", "Zeke Moreno", "Ira Pennington"),
    "Monarchs": ("Hugo Strand", "Cora Whitlock", "Les Abernathy"),
}
START = date(2026, 4, 6)  # first Monday in April 2026 (the same rule as the ASA seasons)
UNEARNED_BIAS = 0.5


def next_id(con, table, column):
    return con.execute(f"SELECT COALESCE(MAX({column}), 0) + 1 FROM {table}").fetchone()[0]


def game_days(games):
    """One date per game: game days of 4 games on Mondays and Fridays starting on START; the
    all-star game is a game day of its own, in the place it has in the workbook."""
    days, d, step, i, dates = [], START, 0, 0, []
    while i < len(games):
        size = 1 if games[i]["round"] == ALL_STAR else 4
        dates += [d] * size
        i += size
        d += timedelta(days=4 if step % 2 == 0 else 3)  # Monday -> Friday -> Monday
        step += 1
    return dates


def simulate_pitching(rng, games, problems):
    """Fill in BF, HA and R for the pitchers (the sheets have IP, ER, SO and walks only)."""
    for g in games:
        for side, other in (("away", "home"), ("home", "away")):
            lines = g[side + "_lines"]
            opp = g[other + "_lines"]
            pitchers = [s for _, s in lines if s["IP"] or s["ER"] or s["SO"] or s["P_Walks"]]
            if not pitchers:
                problems.append(f"{g['sheet']}: {g[side]} has no pitcher")
                continue
            runs = g[other + "_score"]
            if sum(s["ER"] for s in pitchers) > runs:
                problems.append(f"{g['sheet']}: {g[side]} has more earned runs than runs allowed")
                continue
            hits = sum(s["H"] for _, s in opp)
            faced = sum(s["AB"] + s["Sacfly"] + s["Walks"] for _, s in opp)
            outs = [round(s["IP"] * 3) for s in pitchers]
            ha = proportional(hits, [o / 3 + s["ER"] + 0.3 * s["P_Walks"] + 0.1
                                     for o, s in zip(outs, pitchers)], rng)
            for s, n in zip(pitchers, ha):
                s["HA"] = n
            # every earned run is a run; the unearned ones are shared out by hits and walks
            extra = split(runs - sum(s["ER"] for s in pitchers),
                          [s["HA"] + s["P_Walks"] + UNEARNED_BIAS for s in pitchers], rng)
            for s, n in zip(pitchers, extra):
                s["R"] = s["ER"] + n
            bf = proportional(faced, [o + s["HA"] + s["P_Walks"] + 0.5 for o, s in zip(outs, pitchers)], rng)
            for s, n in zip(pitchers, bf):
                s["BF"] = max(n, s["HA"] + s["P_Walks"])


# Minor league players get random identities, so no name is shared with the ASA.
FIRST_NAMES = """
Aaron Adrian Alden Alicia Amber Andre Anita Arjun Audrey Austin Beatriz Benji Bianca Blake Brandon Bridget Bruno Caleb
Camille Carmen Cedric Celeste Chandra Clara Colin Connor Daria Darnell Declan Delia Derek Diana Dimitri Dominic Edgar
Elena Elliot Emeka Erin Esteban Farah Felix Fiona Gareth Gemma Gideon Grant Greta Hana Harvey Hector Heidi Imani Ingrid
Isaac Ivan Jada Jasper Javier Joelle Jonah Julian Kara Keith Kendra Khalil Kira Lamar Lars Leah Leon Lila Lorenzo Lucia
Malik Marcus Marisol Martin Maya Micah Miriam Nadia Nolan Noor Omar Oscar Paige Pablo Petra Philip Priya Quentin Rafael
Ramona Reggie Renee Ricardo Rosa Rowan Sabrina Samir Selena Shane Simone Spencer Stella Tamika Tanner Teresa Theo Tobias
Trevor Uma Vera Victor Vivian Wade Wendy Xavier Yara Yusuf Zara Zoe
""".split()
LAST_NAMES = """
Abbott Acosta Alvarado Ambrose Archer Ashford Atwood Baird Banerjee Barlow Becker Bellows Benton Bergman Blackwell
Bolton Booker Bradshaw Brennan Briggs Burch Calloway Cardenas Carver Castillo Chambers Chung Clayton Cobb Colvin
Conway Corbett Crane Crosby Dalton Delgado Dempsey Dillard Donovan Doyle Drummond Duarte Eastman Ellison Emery Espinoza
Fairbanks Farrell Fenton Figueroa Finch Fleming Forsythe Gaines Gallagher Garrison Gentry Goddard Granger Greenlee
Guerrero Hadley Hagen Halloran Hartley Hendricks Herrera Holloway Huang Ingram Iverson Jansen Jennings Kaplan Keller
Kimball Kincaid Kowalski Lambert Langford Larkin Ledford Lockhart Lowery Lucero Maddox Mahoney Marlowe Mathis Mercado
Merritt Monroe Nakamura Navarro Newell Noble Norwood Oakes Ochoa Odom Okonkwo Osborne Paxton Pemberton Prescott
Quintero Radford Ramsey Redmond Reyes Ridley Rosales Rutledge Salazar Sandoval Sheffield Slater Sorensen Stafford
Sutter Talbot Thorne Tillman Underwood Valdez Vance Vaughn Villanueva Wainwright Walsh Waverly Whitaker Winslow
Yamada Yates Zamora Ziegler
""".split()


def rename_players(con, league_id, seed=1):
    """Give every player in this league a random name; return (person_id, old, new) rows."""
    players = con.execute(
        "SELECT person_id, name FROM Person WHERE person_id IN "
        "(SELECT person_id FROM Rostered_Players WHERE league_id = ?) ORDER BY person_id",
        (league_id,)).fetchall()
    ids = {pid for pid, _ in players}
    # No new first or last name may appear in the name of anyone else in the database.
    taken = {word.lower() for pid, name in con.execute("SELECT person_id, name FROM Person")
             if pid not in ids for word in name.split()}
    rng = random.Random(f"{seed}-names")
    firsts = rng.sample([n for n in FIRST_NAMES if n.lower() not in taken], len(players))
    lasts = rng.sample([n for n in LAST_NAMES if n.lower() not in taken], len(players))
    changes = [(pid, old, f"{first} {last}") for (pid, old), first, last in zip(players, firsts, lasts)]
    con.executemany("UPDATE Person SET name = ? WHERE person_id = ?", [(new, pid) for pid, _, new in changes])
    return changes


# New minor league names for anything that would otherwise share a name with the ASA,
# including the ASA's earlier team names (Bows, Fireballs).
NEW_TEAM_NAMES = {"Knights": "Otters", "Monsters": "Comets", "Monarchs": "Pelicans", "Rookies": "Badgers",
                  "Wilds": "Thunder", "Bows": "Falcons", "Fireballs": "Lanterns"}
NEW_OLD_TEAM_NAMES = {"Muscles": "Walruses"}  # the Spitballs' earlier name
NEW_STADIUM_NAMES = {"DK": "Harbor Field", "Jungle": "Maple Yard", "Mario": "Cedar Grounds",
                     "The Cruiser": "Granite Bowl", "The Park": "Willow Field", "The Playplace": "Copper Yard",
                     "Stadium": "Beacon Field", "Sundown": "Prairie Grounds", "Bowser": "Summit Field",
                     "Juniors": "River Bend", "Wario City": "Orchard Green"}


def separate_names(con, league_id):
    """Rename minor league teams, stadiums and awards so none is shared with another league."""
    for old, new in NEW_TEAM_NAMES.items():
        con.execute("UPDATE Team SET Team_Name = ? WHERE Team_Name = ? AND league_id = ?", (new, old, league_id))
    for old, new in NEW_OLD_TEAM_NAMES.items():
        con.execute("UPDATE OldTeamName SET Team_Name_Prev = ? WHERE Team_Name_Prev = ? AND Team_ID IN "
                    "(SELECT team_id FROM Team WHERE league_id = ?)", (new, old, league_id))

    # stadiums: one that another league also uses gets a separate copy for this league
    stadiums = con.execute(
        "SELECT Address, StadiumName, Home_Team FROM Stadium WHERE "
        "Address IN (SELECT Stadium FROM Game WHERE League_ID = ?1) OR "
        "Home_Team IN (SELECT team_id FROM Team WHERE league_id = ?1) ORDER BY rowid", (league_id,)).fetchall()
    numbers = [int(m.group(1)) for (a,) in con.execute("SELECT Address FROM Stadium")
               if (m := re.fullmatch(r"Baseball Island (\d+)", a))]
    for address, name, home in stadiums:
        new_name = NEW_STADIUM_NAMES[name]
        shared = con.execute(
            "SELECT EXISTS (SELECT 1 FROM Game WHERE Stadium = ?1 AND League_ID <> ?2) OR "
            "EXISTS (SELECT 1 FROM Stadium s JOIN Team t ON t.team_id = s.Home_Team "
            "WHERE s.Address = ?1 AND t.league_id <> ?2)", (address, league_id)).fetchone()[0]
        if not shared:
            con.execute("UPDATE Stadium SET StadiumName = ? WHERE Address = ?", (new_name, address))
            continue
        if numbers:
            numbers.append(max(numbers) + 1)
            new_address = f"Baseball Island {numbers[-1]}"
        else:
            new_address = new_name
        ours = home is not None and con.execute(
            "SELECT 1 FROM Team WHERE team_id = ? AND league_id = ?", (home, league_id)).fetchone()
        if ours:
            con.execute("UPDATE Stadium SET Home_Team = NULL WHERE Address = ?", (address,))
        con.execute("INSERT INTO Stadium (Address, StadiumName, Home_Team) VALUES (?, ?, ?)",
                    (new_address, new_name, home if ours else None))
        con.execute("UPDATE Game SET Stadium = ? WHERE Stadium = ? AND League_ID = ?",
                    (new_address, address, league_id))

    # awards: one that another league also gives gets a separate minor league award
    tables = ("Player_Recepient", "Team_Recepient")
    union = " UNION ".join(f"SELECT Award_ID, league_id FROM {t}" for t in tables)
    shared_awards = con.execute(
        f"SELECT Award_ID, Award_Name FROM Awards WHERE "
        f"Award_ID IN (SELECT Award_ID FROM ({union}) WHERE league_id = ?1) AND "
        f"Award_ID IN (SELECT Award_ID FROM ({union}) WHERE league_id <> ?1) ORDER BY Award_ID",
        (league_id,)).fetchall()
    for award_id, name in shared_awards:
        new_id = next_id(con, "Awards", "Award_ID")
        con.execute("INSERT INTO Awards (Award_ID, Award_Name) VALUES (?, ?)", (new_id, f"{LEAGUE_NAME} {name}"))
        for table in tables:
            con.execute(f"UPDATE {table} SET Award_ID = ? WHERE Award_ID = ? AND league_id = ?",
                        (new_id, award_id, league_id))


def import_league(con, path, seed=1, separate=True):
    book = import_data.load_workbook(path)
    games, problems = read_ml_games(book)
    problems = [p for p in problems if "RBIs are missing" not in p]  # the scoreboard covers them
    for g in games:
        for side in ("away", "home"):
            if len(g[side + "_lines"]) != 9:
                problems.append(f"{g['sheet']}: {g[side]} has {len(g[side + '_lines'])} players")
        if g["home_score"] == g["away_score"]:
            problems.append(f"{g['sheet']}: tied score")
    rng = random.Random(f"{seed}-ml1")
    simulate_pitching(rng, games, problems)
    if con.execute("SELECT 1 FROM League WHERE League_ID = ?", (LEAGUE_ID,)).fetchone():
        problems.append("League 2 already exists")
    if problems:
        raise SystemExit("Not importing:\n  " + "\n  ".join(problems))
    dates = game_days(games)
    season_first = min(d for d, g in zip(dates, games) if not g["round"])
    season_last = max(d for d, g in zip(dates, games) if not g["round"])
    asg_date = next((d for d, g in zip(dates, games) if g["round"]), None)

    with con:
        con.execute("INSERT INTO League (League_ID, League_Name) VALUES (?, ?)", (LEAGUE_ID, LEAGUE_NAME))
        con.execute("INSERT INTO Season (season_id, league_id) VALUES (?, ?)", (SEASON_ID, LEAGUE_ID))
        # teams
        names = sorted({g[s] for g in games for s in ("away", "home")})
        team_id = {}
        for name in names:
            team_id[name] = next_id(con, "Team", "team_id")
            con.execute("INSERT INTO Team (team_id, Team_Name, league_id) VALUES (?, ?, ?)",
                        (team_id[name], name, LEAGUE_ID))
        # players: all new people (the minor league does not share people with ASA)
        played = defaultdict(set)  # name -> teams
        for g in games:
            for s in ("away", "home"):
                for name, _ in g[s + "_lines"]:
                    played[name].add(g[s])
        person_id = {}
        for name in sorted(played):
            person_id[name] = next_id(con, "Person", "person_id")
            con.execute("INSERT INTO Person (person_id, name) VALUES (?, ?)", (person_id[name], name))
            con.execute("INSERT INTO Player (person_id) VALUES (?)", (person_id[name],))
        # stadiums
        for st in sorted({g["stadium"] for g in games}):
            con.execute("INSERT OR IGNORE INTO Stadium (Address, StadiumName) VALUES (?, ?)", (st, st))
        # games and box scores
        base = LEAGUE_ID * 10000 + SEASON_ID * 1000
        marks = ", ".join("?" for _ in STAT_ORDER)
        last_game = defaultdict(dict)  # name -> {team: [first date, last date]}
        for n, (g, d) in enumerate(zip(games, dates), start=1):
            g["id"], g["date"] = base + n, d
            con.execute(
                "INSERT INTO Game (Game_ID, Season_ID, League_ID, Date, Home_Score, Away_Score, HomeTeam, "
                "AwayTeam, Stadium, Round) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (g["id"], SEASON_ID, LEAGUE_ID, d.isoformat(), g["home_score"], g["away_score"],
                 team_id[g["home"]], team_id[g["away"]], g["stadium"], g["round"]))
            for s in ("away", "home"):
                for name, st in g[s + "_lines"]:
                    values = [round(st[c] * 3) / 3 if c == "IP" else (st[c] if c in ("DP", "TP") else int(st[c]))
                              for c in STAT_ORDER]
                    con.execute(f"INSERT INTO Box_Score (person_id, Game_ID, team_id, {', '.join(STAT_ORDER)}) "
                                f"VALUES (?, ?, ?, {marks})", (person_id[name], g["id"], team_id[g[s]], *values))
                    if not g["round"]:
                        span = last_game[name].setdefault(g[s], [d, d])
                        span[0], span[1] = min(span[0], d), max(span[1], d)
        # old team names: the day after the last game played under the old name
        for new, old in RENAMES.items():
            last_old = max(d for d, g in zip(dates, games) if old in (g["away_raw"], g["home_raw"]))
            con.execute("INSERT INTO OldTeamName (Team_ID, Team_Name_Prev, Date_Of_Change) VALUES (?, ?, ?)",
                        (team_id[new], old, (last_old + timedelta(days=1)).isoformat()))

        # rosters: a player is on a team from the day after his last game for the old team
        asg_names = {g[s] for g in games if g["round"] for s in ("away", "home")}
        rows = defaultdict(list)  # team -> [(start, name, end)]
        for name in played:
            seq = sorted((g["date"], g["id"], g[s]) for g in games if not g["round"]
                         for s in ("away", "home") for n, _ in g[s + "_lines"] if n == name)
            runs = []  # consecutive stretches with one team: [team, last date]
            for d, _, t in seq:
                if runs and runs[-1][0] == t:
                    runs[-1][1] = d
                else:
                    runs.append([t, d])
            span = {}
            for i, (t, last) in enumerate(runs):
                start = season_first if i == 0 else runs[i - 1][1] + timedelta(days=1)
                end = season_last if i == len(runs) - 1 else last
                span[t] = [start, end] if t not in span else [span[t][0], end]
            for t, (a, b) in span.items():
                rows[t].append((a, name, b))
        for g in games:
            if g["round"]:
                for s in ("away", "home"):
                    for name, _ in g[s + "_lines"]:
                        rows[g[s]].append((g["date"], name, g["date"]))
        for t, entries in rows.items():
            # jersey numbers: the opening roster alphabetically, anyone who joins later takes the next number
            for number_, (a, name, b) in enumerate(sorted(entries), start=1):
                con.execute("INSERT INTO Rostered_Players (person_id, team_id, season_id, league_id, jersey_number, "
                            "start_date, end_date) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (person_id[name], team_id[t], SEASON_ID, LEAGUE_ID, number_, a.isoformat(), b.isoformat()))

        # made-up staff: manager, hitting coach and pitching coach; their record is the team's
        record = defaultdict(lambda: [0, 0])
        for g in games:
            if not g["round"]:
                win, lose = (g["home"], g["away"]) if g["home_score"] > g["away_score"] else (g["away"], g["home"])
                record[win][0] += 1
                record[lose][1] += 1
        for team, people in STAFF.items():
            ids = []
            for name, kind, table in zip(people, ("manager", "hitting", "pitching"),
                                         ("Manager", "HittingCoach", "PitchingCoach")):
                pid = next_id(con, "Person", "person_id")
                ids.append(pid)
                con.execute("INSERT INTO Person (person_id, name) VALUES (?, ?)", (pid, name))
                con.execute("INSERT INTO coach (person_id, Occupation, Wins, Loses) VALUES (?, ?, ?, ?)",
                            (pid, kind, *record[team]))
                con.execute(f"INSERT INTO {table} (person_id) VALUES (?)", (pid,))
            con.execute("INSERT INTO WorksFor (team_id, manager, hittingCoach, pitchingCoach) VALUES (?, ?, ?, ?)",
                        (team_id[team], *ids))

        # awards: winners only (the sheet also lists runners-up and votes), plus the computed team award
        sheet = book["MINOR LEAGUE AWARDS"]
        ordinals = {"2nd", "3rd", "4th", "5th"}
        award_ids = {n: i for i, n in con.execute("SELECT Award_ID, Award_Name FROM Awards")}
        for label_col, name_col in ((1, 2), (5, 6)):
            for r in range(1, 50):
                label, winner = sheet.get((r, label_col)), sheet.get((r, name_col))
                if not label or label in ordinals or not winner:
                    continue
                key = canon(winner)
                if key not in person_id:  # e.g. "Exciting Whites", Mii OTY: nobody in the games has that name
                    print(f"  Skipped the {label} award: {winner!r} is not a player in the games.")
                    continue
                if label not in award_ids:
                    award_ids[label] = next_id(con, "Awards", "Award_ID")
                    con.execute("INSERT INTO Awards (Award_ID, Award_Name) VALUES (?, ?)", (award_ids[label], label))
                con.execute("INSERT INTO Player_Recepient (Recepient_ID, season_id, league_id, Award_ID, person_id) "
                            "VALUES (?, ?, ?, ?, ?)", (next_id(con, "Player_Recepient", "Recepient_ID"),
                                                       SEASON_ID, LEAGUE_ID, award_ids[label], person_id[key]))
        diff = defaultdict(int)
        for g in games:
            if not g["round"]:
                diff[g["home"]] += g["home_score"] - g["away_score"]
                diff[g["away"]] += g["away_score"] - g["home_score"]
        best = max(diff.values())
        for team, value in diff.items():
            if value == best:
                con.execute("INSERT INTO Team_Recepient (Recepient_ID, season_id, league_id, Award_ID, team_id) "
                            "VALUES (?, ?, ?, ?, ?)", (next_id(con, "Team_Recepient", "Recepient_ID"), SEASON_ID,
                                                       LEAGUE_ID, award_ids["Best Run Differential"], team_id[team]))
        # last, because the sheets use the original names
        if separate:
            rename_players(con, LEAGUE_ID, seed)
            separate_names(con, LEAGUE_ID)
    print(f"Imported {len(games)} games (28 regular season + all-star), {len(team_id)} teams, "
          f"{len(person_id)} players, {len(STAFF) * 3} made-up staff. First game {season_first}, last {season_last}, "
          f"all-star game {asg_date}. Pitching BF, HA and R are simulated (seed {seed}).")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    connection = sqlite3.connect(sys.argv[1])
    connection.execute("PRAGMA foreign_keys = ON")
    import_league(connection, sys.argv[2])
    connection.close()
