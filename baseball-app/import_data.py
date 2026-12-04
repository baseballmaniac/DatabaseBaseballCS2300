"""Load season workbooks into the baseball database.

Usage:  python3 -I import_data.py DATABASE_FILE WORKBOOK.xlsx [s5 | s4]

Reads the workbook with Python's standard library only (an .xlsx file is a zip of
XML files), checks that the numbers add up, then loads everything in one
transaction: if anything is wrong nothing is written.

Handles the Season 5 workbook (s5, the default) and the Season 4 workbook (s4), both league 1.
"""

import re
import sqlite3
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, timedelta

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


# ---------------------------------------------------------------- reading xlsx

def load_workbook(path):
    """Return {sheet name: {(row, column): text}} for every sheet."""
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(NS + "si"):
            shared.append("".join(t.text or "" for t in si.iter(NS + "t")))
    rels = {r.get("Id"): r.get("Target")
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    book = {}
    for sheet in ET.fromstring(z.read("xl/workbook.xml")).find(NS + "sheets"):
        target = rels[sheet.get(RID)].lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        cells = {}
        for c in ET.fromstring(z.read(target)).iter(NS + "c"):
            m = re.fullmatch(r"([A-Z]+)(\d+)", c.get("r"))
            col = 0
            for ch in m[1]:
                col = col * 26 + ord(ch) - 64
            v = c.find(NS + "v")
            if c.get("t") == "inlineStr":
                value = "".join(x.text or "" for x in c.iter(NS + "t"))
            elif v is None or v.text is None:
                continue
            elif c.get("t") == "s":
                value = shared[int(v.text)]
            else:
                value = v.text
            if value.strip():
                cells[(int(m[2]), col)] = value.strip()
        book[sheet.get("name")] = cells
    return book


# ------------------------------------------------------- reading Season 5 games

# Sheet header text -> Box_Score column.
STAT_COLUMNS = {
    "AB": "AB", "H": "H", "HR": "HR", "RBI": "RBI", "K": "K", "DP Into": "DP_Into",
    "Walks": "Walks", "SB": "SB", "single": "Singles", "double": "Doubles",
    "triple": "Triples", "sacfly": "Sacfly", "IP": "IP", "BF": "BF", "HA": "HA",
    "R": "R", "ER": "ER", "SO": "SO", "P Walks": "P_Walks", "DP": "DP", "TP": "TP",
    "Error": "Error",
}
ALL_COLUMNS = list(STAT_COLUMNS.values())
# Spellings in the sheets that mean a player who is listed under another name.
# (Ritter = Red Kritter, Blitter = Blue Kritter, Britter = Brown Kritter; Season 4 shows Britter and
# Blue Kritter in the same game, so they are different people.)
NAME_ALIASES = {
    "Ritter": "Red Kritter", "Blitter": "Blue Kritter", "Britter": "Brown Kritter",
    # Season 4 sometimes writes the long name of a player the Stats sheet lists by a short one.
    # Each pair was checked: the two spellings' games add up to the Stats sheet's G column.
    "Blue Dry Bones": "BDB", "Green Dry Bones": "GDB", "Blue Shy Guy": "Blue Guy",
    "Boomerang Bro": "Boomerang", "DZ": "Delta Zulu Mii", "Delta Zulu": "Delta Zulu Mii",
    "Funky Kong": "Funky",
    "Green Magikoopa": "Green Mag", "Hugh Man": "Hugh Mann", "King K Rool": "K Rool",
    "Monty Mole": "Monty", "Mr. Murphy": "Mr Murphy", "Murphy": "Mr Murphy",
    "Petey Piranha": "Petey", "Red Paratroopa": "Red Para", "Tiny Kong": "Tiny",
    "Walu": "Waluigi", "Yu Narukami": "Yu",
}
# The team owners, who count as the teams' managers. Season 4 writes the full team name as
# "<owner> <team>" (Corbin Fireballs, Ciber Knights...) and the Stats sheet's team codes
# (CORB, CIBER...) are the same people. A manager is never the same Person as a player of the
# same name.
MANAGERS = {
    "Muscles": "Corbin", "Knights": "Ciber", "Flowers": "Akamos", "Monsters": "AJ",
    "Wilds": "Deuce", "Eggs": "Delta Zulu", "Rookies": "Spectro", "Monarchs": "WhyGuy",
}
ALL_STAR = "All-Star Game"  # played by two teams made up for the occasion
ROUND_NAMES = {"WCG": "Wild Card", "SFG": "Semifinal", "FG": "Final", "ASG": ALL_STAR}


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def sheet_order(names):
    """Game sheets in playing order: opening night, weeks 1-4, all-star game, week 5,
    closing night, playoffs."""
    ordered = []
    for name in names:
        m = re.fullmatch(r"(ONG|W\dG|CNG|WCG|SFG|FG)(\d+)|(ASG)", name)
        if not m:
            continue  # Stats, Schedule, templates...
        if m[3]:
            ordered.append(((1, 4, 9), name))  # between week 4 and week 5, as in the workbook
            continue
        kind, n = m[1], int(m[2])
        if kind == "ONG":
            key = (0, 0, n)
        elif kind.startswith("W") and kind != "WCG":
            key = (1, int(kind[1]), n)
        else:
            key = ({"CNG": 2, "WCG": 3, "SFG": 4, "FG": 5}[kind], 0, n)
        ordered.append((key, name))
    return [name for _, name in sorted(ordered)]


def stadium_name(raw):
    """'Jungle Night', 'Jungle D' and 'Night Cruiser' are all the same field: drop the time of day."""
    raw = re.sub(r"^(Day|Night)\s+", "", raw.strip())
    return re.sub(r"\s+(Day|Night|D|N)$", "", raw)


def read_season5_games(book):
    """Return one dict per game with both teams' box score lines."""
    games = []
    for sheet in sheet_order(book):
        cells = book[sheet]
        get = lambda r, c: cells.get((r, c))
        header = {get(25, c): c for c in range(1, 40) if get(25, c)}
        lines, side = [[], []], 0
        teams = {get(22, 2), get(23, 2)}  # a row naming one of the two teams is its total row
        for r in range(26, 50):
            name = get(r, 1)
            if name is None:
                continue
            stats = {STAT_COLUMNS[h]: number(get(r, header[h]))
                     for h in STAT_COLUMNS if h in header}
            if name in teams:  # a team's total row ends its lineup
                side += 1
                continue
            if side > 1:
                break
            lines[side].append((NAME_ALIASES.get(name, name), stats))
        kind = re.match(r"[A-Z]+", sheet)[0]
        games.append({
            "sheet": sheet,
            "stadium": stadium_name(get(1, 2)),
            "away": get(22, 2), "away_score": int(number(get(22, 3))), "away_lines": lines[0],
            "home": get(23, 2), "home_score": int(number(get(23, 3))), "home_lines": lines[1],
            "round": ROUND_NAMES.get(kind),
        })
    return games


# ------------------------------------------------------- reading Season 4 games

S4_SHEET = re.compile(r"(ONG|W\dG|WCG|2-3Game|1-4 ?Game|FinalsG)(\d+)")
S4_ROUNDS = {"WCG": "Wild Card", "2-3Game": "Semifinal", "1-4Game": "Semifinal", "FinalsG": "Final"}


def s4_sheet_order(names):
    """Season 4 game sheets in playing order: opening night, weeks 1-6, then the playoffs."""
    keyed = []
    for name in names:
        m = S4_SHEET.fullmatch(name)
        if not m:
            continue  # Stats, Team Stats, Template...
        kind, n = m[1].replace(" ", ""), int(m[2])
        if kind == "ONG":
            key = (0, 0, n)
        elif kind.startswith("W") and kind != "WCG":
            key = (1, int(kind[1]), n)
        else:  # playoffs: wild card, then the two semifinals, then the final
            key = ({"WCG": 2, "2-3Game": 3, "1-4Game": 4, "FinalsG": 5}[kind], 0, n)
        keyed.append((key, name))
    return [name for _, name in sorted(keyed)]


def s4_innings(text):
    """Season 4 writes innings as 2.3 for 2 and 1/3 and 2.6 for 2 and 2/3."""
    if text is None:
        return 0.0
    whole, _, part = text.partition(".")
    thirds = {"": 0, "0": 0, "3": 1, "6": 2}.get(part)
    if thirds is None:
        raise SystemExit(f"Cannot read innings pitched {text!r}")
    return int(whole) + thirds / 3


def s4_plate_appearances(tokens):
    """Count the hits of each kind in one player's plate appearance cells."""
    counts = Counter()
    for token in tokens:
        words = token.split()
        if words and re.fullmatch(r"\d*RBI", words[0]):
            words = words[1:]
        text = " ".join(words)
        if "Single" in text:
            counts["Singles"] += 1
        elif "Double" in text:
            counts["Doubles"] += 1
        elif "Triple" in text:
            counts["Triples"] += 1
        elif text.startswith("HR"):
            counts["HR"] += 1
        elif text.startswith("Sacfly"):
            counts["Sacfly"] += 1
    return counts


def read_season4_games(book):
    """Season 4 sheets: the top block is the play-by-play with each player's pitching and
    fielding, the bottom block is the batting summary. Both list the same 9 players."""
    owner_of = {}  # 'Ciber' -> 'Knights', learned from the full names written elsewhere
    for sheet in s4_sheet_order(book):
        cells = book[sheet]
        for row in (22, 23):
            first, _, rest = (cells.get((row, 2)) or "").partition(" ")
            if rest:
                owner_of[first.lower()] = rest.lower()
    games = []
    for sheet in s4_sheet_order(book):
        cells = book[sheet]
        get = lambda r, c: cells.get((r, c))
        top = {get(1, c): c for c in range(3, 30)
               if get(1, c) and not re.fullmatch(r"[\d.]+", get(1, c))}
        pa_cols = [c for c in range(3, top["IP"]) if re.fullmatch(r"[\d.]+", get(1, c) or "")]
        bottom = {get(25, c): c for c in range(2, 20) if get(25, c)}
        problems = []
        sides = []
        for first_top, first_bottom in ((2, 26), (12, 37)):
            team = get(first_bottom + 9, 1)  # the team's total row follows its 9 players
            lines = []
            for i in range(9):
                tr, br = first_top + i, first_bottom + i
                name = NAME_ALIASES.get(get(br, 1).rstrip("*").strip(), get(br, 1).rstrip("*").strip())
                if (get(tr, 2) or "").rstrip("*").strip().lower() != get(br, 1).rstrip("*").strip().lower():
                    problems.append(f"{sheet}: {team} row {i + 1} is {get(tr, 2)!r} on top but {get(br, 1)!r} below")
                stats = {STAT_COLUMNS[h]: number(get(br, bottom[h]))
                         for h in ("AB", "H", "HR", "RBI", "K", "DP Into")}
                hits = s4_plate_appearances([get(tr, c) for c in pa_cols if get(tr, c)])
                for k in ("Singles", "Doubles", "Triples", "Sacfly"):
                    stats[k] = hits[k]
                if stats["H"] != hits["Singles"] + hits["Doubles"] + hits["Triples"] + hits["HR"]:
                    problems.append(f"{sheet}: {name}'s hits do not add up")
                for h in ("BF", "HA", "DP", "TP", "Error", "SB", "ER", "SO"):
                    stats[STAT_COLUMNS[h]] = number(get(tr, top[h]))
                stats["IP"] = s4_innings(get(tr, top["IP"]))
                stats["Walks"] = 0.0  # the sheets never record walks
                stats["P_Walks"] = number(get(tr, top["Walks"]))
                stats["R"] = stats["ER"]  # runs allowed are not recorded; earned runs are
                lines.append((name, {k: v for k, v in stats.items()}))
            sides.append((team, lines))
        score = {}
        for row in (22, 23):
            text = (get(row, 2) or "").lower()
            for team, _ in sides:
                if team.lower() in text or owner_of.get(text.split()[0]) == team.lower():
                    score[team] = int(number(get(row, 3)))
        if len(score) != 2:
            problems.append(f"{sheet}: cannot tell which score belongs to which team")
            score = {t: 0 for t, _ in sides}
        kind = S4_SHEET.fullmatch(sheet)[1].replace(" ", "")
        (away, away_lines), (home, home_lines) = sides
        games.append({
            "sheet": sheet, "stadium": stadium_name(get(1, 2)),
            "away": away, "away_score": score[away], "away_lines": away_lines,
            "home": home, "home_score": score[home], "home_lines": home_lines,
            "round": S4_ROUNDS.get(kind), "problems": problems,
            "runs_recorded": False,  # pitching runs are copied from earned runs
        })
    return games


def check_games(games, teams):
    """Stop with a message if the sheets contradict each other."""
    problems = []
    for g in games:
        problems.extend(g.get("problems", []))
        for side in ("away", "home"):
            if g[side] not in teams and g["round"] != ALL_STAR:
                problems.append(f"{g['sheet']}: unknown team {g[side]!r}")
            if len(g[side + "_lines"]) != 9:
                problems.append(f"{g['sheet']}: {g[side]} has {len(g[side + '_lines'])} players")
        if g["home_score"] == g["away_score"]:
            problems.append(f"{g['sheet']}: tied score")
        if g["round"] is None and g.get("runs_recorded") is False:
            # earned runs cannot exceed the runs the other side scored (unearned runs may be missing)
            for side, other in (("home", "away"), ("away", "home")):
                if sum(s["ER"] for _, s in g[side + "_lines"]) > g[other + "_score"]:
                    problems.append(f"{g['sheet']}: more earned runs than runs scored")
        elif g["round"] is None:  # regular season sheets record pitching, so runs must match
            allowed_by_home = sum(s["R"] for _, s in g["home_lines"])
            allowed_by_away = sum(s["R"] for _, s in g["away_lines"])
            if (allowed_by_home, allowed_by_away) != (g["away_score"], g["home_score"]):
                problems.append(f"{g['sheet']}: score does not match runs allowed")
    return problems


def read_team_codes(book, games):
    """The Stats sheet gives every rostered player a team code. Work out code -> team."""
    seen = defaultdict(Counter)
    played_for = defaultdict(set)
    for g in games:
        if g["round"] == ALL_STAR:
            continue  # all-star teams are not real teams, so they say nothing about team codes
        for side in ("away", "home"):
            for name, _ in g[side + "_lines"]:
                played_for[name].add(g[side])
    rows = {}
    for (r, c), value in book["Stats"].items():
        if r > 1 and c in (1, 2):
            rows.setdefault(r, {})[c] = value
    for entry in rows.values():
        entry[1] = NAME_ALIASES.get(entry.get(1), entry.get(1))
        for team in played_for.get(entry.get(1), ()):
            seen[entry.get(2)][team] += 1
    code_to_team = {code: counts.most_common(1)[0][0] for code, counts in seen.items()}
    if len(set(code_to_team.values())) != len(code_to_team):
        raise SystemExit(f"Team codes do not line up one-to-one with teams: {code_to_team}")
    return code_to_team, [(e[1], e[2]) for e in rows.values() if 1 in e and 2 in e]


# --------------------------------------------------------------- writing rows

def next_id(con, table, column):
    return con.execute(f"SELECT COALESCE(MAX({column}), 0) + 1 FROM {table}").fetchone()[0]


# Team names that changed: season 4 called Muscles "Fireballs" and Monarchs "Bows".
S4_RENAMES = {"Fireballs": "Muscles", "Bows": "Monarchs"}


def set_dates(con, league_id, season_id):
    """The workbooks have no dates, so games get them from the league's usual rule.

    The season opens on the first Monday of April (season 4 is 2025, season 5 is 2026). A game day
    has four games, game days alternate Monday and Friday, and the all-star game is a day of its own
    after the ninth. The wild card is the next Monday after the regular season, the semifinal that
    Friday and the final the Monday after.
    """
    start = date(2021 + season_id, 4, 1)
    start += timedelta(days=-start.weekday() % 7)
    ids = defaultdict(list)  # round -> game IDs in order
    for game_id, round_name in con.execute(
            "SELECT Game_ID, Round FROM Game WHERE Season_ID = ? AND League_ID = ? ORDER BY Game_ID",
            (season_id, league_id)):
        ids[round_name].append(game_id)
    days = [ids[None][i:i + 4] for i in range(0, len(ids[None]), 4)]
    if ids["All-Star Game"]:
        days.insert(9, ids["All-Star Game"])
    dated = []
    for k, games in enumerate(days):
        day = start + timedelta(weeks=k // 2, days=4 * (k % 2))
        dated += [(day.isoformat(), game_id) for game_id in games]
    monday = day + timedelta(days=1)
    while monday.weekday() != 0:
        monday += timedelta(days=1)
    for round_name, offset in (("Wild Card", 0), ("Semifinal", 4), ("Final", 7)):
        dated += [((monday + timedelta(days=offset)).isoformat(), game_id) for game_id in ids[round_name]]
    con.executemany("UPDATE Game SET Date = ? WHERE Game_ID = ?", dated)


def import_season(con, path, league_id, season_id, read_games, renames=None, managers=True):
    renames = renames or {}
    book = load_workbook(path)
    team_names = {renames.get(v, v) for (r, c), v in book["Team Stats"].items()
                  if r > 1 and c == 1}
    games = read_games(book)
    problems = check_games(games, {v for (r, c), v in book["Team Stats"].items()
                                   if r > 1 and c == 1})
    for g in games:  # from here on use each team's current name
        for side in ("away", "home"):
            g[side] = renames.get(g[side], g[side])
    if problems:
        raise SystemExit("Not importing:\n  " + "\n  ".join(problems))
    code_to_team, stats_rows = read_team_codes(book, games)

    if con.execute("SELECT 1 FROM Game WHERE Season_ID = ? AND League_ID = ?",
                   (season_id, league_id)).fetchone():
        raise SystemExit("That season already has games. Nothing was imported.")

    with con:
        con.execute("INSERT OR IGNORE INTO League (League_ID, League_Name) VALUES (?, 'ASA')", (league_id,))
        con.execute("INSERT OR IGNORE INTO Season (season_id, league_id) VALUES (?, ?)",
                    (season_id, league_id))
        # Teams
        team_id = {}
        all_star_teams = {g[side] for g in games if g["round"] == ALL_STAR
                          for side in ("away", "home")}
        for name in sorted(team_names | all_star_teams):
            row = con.execute("SELECT team_id FROM Team WHERE Team_Name = ? AND league_id = ?",
                              (name, league_id)).fetchone()
            if row is None:
                new_id = next_id(con, "Team", "team_id")
                con.execute("INSERT INTO Team (team_id, Team_Name, league_id) VALUES (?, ?, ?)",
                            (new_id, name, league_id))
                row = (new_id,)
            team_id[name] = row[0]
        for old, new in renames.items():  # season 4 is 2025 and season 5 is 2026: renamed 2026-01-01
            con.execute("INSERT OR IGNORE INTO OldTeamName (Team_ID, Team_Name_Prev, Date_Of_Change) "
                        "VALUES (?, ?, '2026-01-01')", (team_id[new], old))

        # Managers: the owners. A coach is a different Person from a player with the same name.
        for team, name in (MANAGERS.items() if managers else ()):
            if team not in team_id:
                continue
            if con.execute("SELECT 1 FROM WorksFor WHERE team_id = ? AND manager IS NOT NULL",
                           (team_id[team],)).fetchone():
                continue  # this team already has a manager
            row = con.execute("SELECT Person.person_id FROM Person JOIN Manager USING (person_id) "
                              "WHERE Person.name = ?", (name,)).fetchone()
            if row is None:
                new_id = next_id(con, "Person", "person_id")
                con.execute("INSERT INTO Person (person_id, name) VALUES (?, ?)", (new_id, name))
                con.execute("INSERT INTO coach (person_id, Occupation) VALUES (?, 'manager')", (new_id,))
                con.execute("INSERT INTO Manager (person_id) VALUES (?)", (new_id,))
                row = (new_id,)
            # one statement, because a WorksFor row with nobody in it is not allowed
            con.execute("INSERT INTO WorksFor (team_id, manager) VALUES (?, ?) "
                        "ON CONFLICT(team_id) DO UPDATE SET manager = excluded.manager",
                        (team_id[team], row[0]))

        # Players: everyone who played, plus bench players the Stats sheet lists.
        roster = defaultdict(set)  # player name -> teams they were on
        for g in games:
            for side in ("away", "home"):
                for name, _ in g[side + "_lines"]:
                    roster[name].add(g[side])
        for name, code in stats_rows:
            if name not in roster and code in code_to_team:
                roster[name].add(code_to_team[code])
        person_id = {}
        for name in sorted(roster):
            row = con.execute("SELECT Person.person_id FROM Person JOIN Player USING (person_id) "
                              "WHERE Person.name = ?", (name,)).fetchone()
            if row is None:
                new_id = next_id(con, "Person", "person_id")
                con.execute("INSERT INTO Person (person_id, name) VALUES (?, ?)", (new_id, name))
                con.execute("INSERT INTO Player (person_id) VALUES (?)", (new_id,))
                row = (new_id,)
            person_id[name] = row[0]
            for team in sorted(roster[name]):
                con.execute(
                    "INSERT OR IGNORE INTO Rostered_Players "
                    "(person_id, team_id, season_id, league_id) VALUES (?, ?, ?, ?)",
                    (row[0], team_id[team], season_id, league_id))

        # Stadiums
        for name in sorted({g["stadium"] for g in games}):
            con.execute("INSERT OR IGNORE INTO Stadium (Address, StadiumName) VALUES (?, ?)",
                        (name, name))

        # Postseason, games and box scores
        if any(g["round"] not in (None, ALL_STAR) for g in games):
            con.execute("INSERT INTO Postseason (Postseason_ID, Season_ID, League_ID) "
                        "VALUES (1, ?, ?)", (season_id, league_id))
        base = league_id * 10000 + season_id * 1000
        marks = ", ".join("?" for _ in ALL_COLUMNS)
        for n, g in enumerate(games, start=1):
            game_id = base + n
            con.execute(
                "INSERT INTO Game (Game_ID, Season_ID, League_ID, Date, Home_Score, Away_Score, "
                "HomeTeam, AwayTeam, Stadium, Round) VALUES (?, ?, ?, '', ?, ?, ?, ?, ?, ?)",
                (game_id, season_id, league_id, g["home_score"], g["away_score"],
                 team_id[g["home"]], team_id[g["away"]], g["stadium"], g["round"]))
            for side in ("away", "home"):
                for name, stats in g[side + "_lines"]:
                    values = []
                    for column in ALL_COLUMNS:
                        v = stats.get(column, 0.0)
                        if column == "IP":
                            v = round(v * 3) / 3  # 3.3333 and 3.333 both mean 3 and 1/3
                        elif column not in ("DP", "TP"):
                            v = int(v)
                        values.append(v)
                    con.execute(
                        f"INSERT INTO Box_Score (person_id, Game_ID, team_id, "
                        f"{', '.join(ALL_COLUMNS)}) VALUES (?, ?, ?, {marks})",
                        (person_id[name], game_id, team_id[g[side]], *values))
        set_dates(con, league_id, season_id)

    regular = sum(1 for g in games if not g["round"])
    all_star = sum(1 for g in games if g["round"] == ALL_STAR)
    print(f"Imported {len(games)} games ({regular} regular season, {all_star} all-star, "
          f"{len(games) - regular - all_star} postseason), {len(team_id)} teams, "
          f"{len(person_id)} players.")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    which = sys.argv[3] if len(sys.argv) == 4 else "s5"
    seasons = {
        "s5": dict(season_id=5, read_games=read_season5_games),
        "s4": dict(season_id=4, read_games=read_season4_games, renames=S4_RENAMES),
    }
    if which not in seasons:
        raise SystemExit(__doc__)
    connection = sqlite3.connect(sys.argv[1])
    connection.execute("PRAGMA foreign_keys = ON")
    import_season(connection, sys.argv[2], league_id=1, **seasons[which])
    connection.close()
