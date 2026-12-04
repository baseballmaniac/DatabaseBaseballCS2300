"""Fill in the postseason pitching lines that the Season 5 workbook does not have.

Usage:  python3 -I simulate_postseason.py DATABASE_FILE WORKBOOK.xlsx [SEED] [SEASON 5 or 4]

THE NUMBERS THIS WRITES ARE SIMULATED, NOT RECORDED. The workbook has the batting line of every
postseason player but almost no pitching, so this script makes the pitching up, using what the
sheets do tell us:

  * runs allowed       = the other team's score (earned runs: each run is unearned 3.4% of the time,
                         the regular-season rate)
  * hits allowed       = the other team's hits, strikeouts = the other team's K, batters faced =
                         the other team's AB + sacrifice flies + walks. (In all 96 regular-season
                         team games hits allowed and strikeouts match the opposing batting line
                         exactly, and batters faced matches in 85 of them.)
  * innings            = 7 for the home team, and for the visitors 6 if the home team won (the home
                         team does not bat again), else 7. That is what the regular season shows.
  * who pitched        = the pitchers written in the workbook's notes row for each team, in order.
                         The starter gets the biggest share; the rest are split at random.

Only the split between a team's pitchers is random, and it uses a fixed seed, so running this on
the same database gives the same numbers. Pitching already recorded in the sheet is kept.
"""

import os
import random
import re
import sqlite3
import sys
from difflib import get_close_matches

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python -I leaves this out
import import_data

ROUNDS = ("Wild Card", "Semifinal", "Final", "All-Star Game")
UNEARNED_RATE = 0.034  # regular season: 25 unearned runs out of 734

# Spellings in the notes rows that the matcher cannot work out by itself.
NOTE_NAMES = {
    "hideous": "Blue Yoshi",  # "Hideous Creature" is a Yoshi (user); the Rookies' Yoshi is Blue Yoshi
    "hideosu": "Blue Yoshi", "jr": "Junior", "blag": "Blue Mag", "blaggg": "Blue Mag",
    "barbedwire": "Yellow Mag", "barbediwiri": "Yellow Mag",  # Barbed Wire is Yellow Magikoopa (user)
    "britter": "Brown Kritter", "graggle": "Green Mag",  # Graggle is Green Magikoopa (user)
    "rp": "Red Pianta", "yp": "Yellow Pianta", "ypp": "Yellow Pianta", "yppitch": "Yellow Pianta",
}


def clean(text):
    return re.sub(r"[^a-z]", "", text.lower())


def resolve(note, lineup):
    """Which player of the lineup does a note like 'Mariop' or 'larryp' mean? None if unsure."""
    key = clean(note)
    key = re.sub(r"pitch$", "", key)
    if key in NOTE_NAMES and NOTE_NAMES[key] in lineup:
        return NOTE_NAMES[key]
    if key.endswith("p") and len(key) > 2:
        key = key[:-1]
    if key in NOTE_NAMES and NOTE_NAMES[key] in lineup:
        return NOTE_NAMES[key]
    names = {clean(n): n for n in lineup}
    if key in names:
        return names[key]
    for c, n in names.items():
        if c.startswith(key) or key.startswith(c) or (len(key) > 4 and key in c):
            return n
    close = get_close_matches(key, list(names), n=1, cutoff=0.7)
    return names[close[0]] if close else None


def split(total, weights, rng):
    """Hand out `total` whole units at random, each unit going to pitcher i with chance weights[i]."""
    out = [0] * len(weights)
    for _ in range(total):
        out[rng.choices(range(len(weights)), weights)[0]] += 1
    return out


def proportional(total, weights, rng):
    """Share `total` out in proportion to the weights, rounding the leftovers at random."""
    whole = sum(weights)
    exact = [total * w / whole for w in weights]
    out = [int(x) for x in exact]
    left = total - sum(out)
    fractions = [x - int(x) + 0.001 for x in exact]
    for _ in range(left):
        i = rng.choices(range(len(out)), fractions)[0]
        out[i] += 1
        fractions[i] = 0.001
    return out


def simulate_team(rng, pitchers, recorded, target):
    """pitchers: names in order of appearance. recorded/target: {stat: value} for the team.
    Returns {pitcher: {stat: value}} with the recorded values kept and the rest filled in."""
    k = len(pitchers)
    result = {p: {s: recorded.get(p, {}).get(s, 0) for s in target} for p in pitchers}
    for p in recorded:  # a pitcher with something recorded must stay on the list
        assert p in result, p
    left = {s: max(0, target[s] - sum(result[p][s] for p in pitchers)) for s in target}

    # outs: the starter pitches 40-70% of what is left, every pitcher gets at least one out
    outs = left["outs"]
    if k == 1 or outs < k:
        share = [outs] + [0] * (k - 1)
    else:
        starter = round(outs * rng.uniform(0.4, 0.7))
        starter = min(max(starter, 1), outs - (k - 1))
        rest = split(outs - starter - (k - 1), [1.0] * (k - 1), rng) if k > 1 else []
        share = [starter] + [1 + r for r in rest]
    for p, o in zip(pitchers, share):
        result[p]["outs"] += o
    weights = [max(s, 0.01) for s in share]
    # hits, strikeouts and walks follow the innings; runs follow the hits; batters faced follow
    # outs + hits + walks, so a pitcher never faces fewer batters than he put on base or retired
    for stat in ("HA", "SO", "P_Walks"):
        for p, n in zip(pitchers, proportional(left[stat], weights, rng)):
            result[p][stat] += n
    new = lambda p, stat: result[p][stat] - recorded.get(p, {}).get(stat, 0)
    run_weights = [new(p, "HA") + new(p, "P_Walks") + 0.5 for p in pitchers]
    for p, n in zip(pitchers, split(left["R"], run_weights, rng)):
        result[p]["R"] += n
    bf_weights = [o + new(p, "HA") + new(p, "P_Walks") + 0.5 for p, o in zip(pitchers, share)]
    for p, n in zip(pitchers, proportional(left["BF"], bf_weights, rng)):
        result[p]["BF"] += n
    # earned runs: every run the simulation hands out is unearned with the regular-season rate
    for p in pitchers:
        new_runs = result[p]["R"] - recorded.get(p, {}).get("R", 0)
        new_er = sum(1 for _ in range(new_runs) if rng.random() >= UNEARNED_RATE)
        result[p]["ER"] = recorded.get(p, {}).get("ER", 0) + new_er
    return result


# The sheet of each postseason game, in the order the games were loaded (by Game_ID).
SHEETS = {
    5: {"Wild Card": ["WCG1", "WCG2"], "Semifinal": ["SFG1", "SFG2", "SFG3", "SFG4"],
        "Final": ["FG1", "FG2", "FG3"], "All-Star Game": ["ASG"]},
    4: {"Wild Card": ["WCG1", "WCG2"],
        "Semifinal": ["2-3Game1", "2-3Game2", "1-4Game1", "1-4Game2", "1-4 Game3"],
        "Final": ["FinalsG1", "FinalsG2", "FinalsG3"]},
}


def main(db_path, workbook_path, seed, season=5):
    book = import_data.load_workbook(workbook_path)
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    # the postseason and the all-star game each have their own random stream, so adding one later
    # never changes the numbers already written for the other
    tag = "" if season == 5 else f"-season{season}"  # season 5 keeps the streams it was run with
    streams = {"post": random.Random(seed if season == 5 else f"{seed}{tag}"),
               "asg": random.Random(f"{seed}-all-star{tag}")}
    regular_ip = dict(con.execute(
        "SELECT person_id, SUM(IP) FROM Box_Score b JOIN Game g USING (Game_ID) "
        "WHERE g.Round IS NULL AND g.Season_ID = ? GROUP BY person_id", (season,)))
    sheets = SHEETS[season]
    sheet_for = {}
    for rnd, names in sheets.items():
        games = [r[0] for r in con.execute(
            "SELECT Game_ID FROM Game WHERE Round = ? AND Season_ID = ? AND League_ID = 1 "
            "ORDER BY Game_ID", (rnd, season))]
        sheet_for.update(zip(games, names))
    todo = con.execute(
        "SELECT Game_ID, HomeTeam, AwayTeam, Home_Score, Away_Score, Round FROM Game "
        "WHERE Round IN (?, ?, ?, ?) AND Season_ID = ? AND League_ID = 1 "
        "ORDER BY Round = 'All-Star Game', Game_ID", (*ROUNDS, season)).fetchall()
    if not todo:
        raise SystemExit("No postseason games in this database.")
    rows_changed = 0
    with con:
        for game_id, home, away, home_score, away_score, round_name in todo:
            sheet = book[sheet_for[game_id]]
            rng = streams["asg" if round_name == "All-Star Game" else "post"]
            for team, other, own_score, other_score, note_row in (
                    (away, home, away_score, home_score, 11), (home, away, home_score, away_score, 21)):
                lineup = dict((name, pid) for pid, name in con.execute(
                    "SELECT p.person_id, p.name FROM Box_Score b JOIN Person p USING (person_id) "
                    "WHERE b.Game_ID = ? AND b.team_id = ?", (game_id, team)))
                notes = [sheet.get((note_row, c)) for c in range(1, 8)]
                pitchers = []
                for note in filter(None, notes):
                    name = resolve(note, lineup)
                    if name and name not in pitchers:
                        pitchers.append(name)
                    elif not name:
                        print(f"  {sheet_for[game_id]}: could not match the note {note!r}")
                # pitching already recorded for this team in this game must be kept
                recorded = {}
                for name, pid in lineup.items():
                    r = con.execute("SELECT IP, BF, HA, R, ER, SO, P_Walks FROM Box_Score "
                                    "WHERE person_id = ? AND Game_ID = ?", (pid, game_id)).fetchone()
                    if any(r):
                        recorded[name] = {"outs": round(r[0] * 3), "BF": r[1], "HA": r[2],
                                          "R": r[3], "ER": r[4], "SO": r[5], "P_Walks": r[6]}
                        if name not in pitchers:
                            pitchers.append(name)
                if not pitchers:  # nobody named: pick by regular-season innings
                    pool = [(n, regular_ip.get(pid, 0)) for n, pid in lineup.items()]
                    pool = [x for x in pool if x[1] > 0] or [(n, 1) for n in lineup]
                    pitchers = [rng.choices([n for n, _ in pool], [w for _, w in pool])[0]]
                    print(f"  {sheet_for[game_id]}: no pitcher named for team {team}; picked {pitchers[0]}")
                home_won = home_score > away_score
                innings = 7 if team == home else (6 if home_won else 7)
                if (con.execute("SELECT COALESCE(SUM(IP), 0) FROM Box_Score WHERE Game_ID = ? "
                                "AND team_id = ?", (game_id, team)).fetchone()[0] >= innings - 0.01):
                    continue  # this team's pitching was already filled in by an earlier run
                opp = con.execute(
                    "SELECT SUM(AB), SUM(H), SUM(K), SUM(Walks), SUM(Sacfly) FROM Box_Score "
                    "WHERE Game_ID = ? AND team_id = ?", (game_id, other)).fetchone()
                target = {"outs": innings * 3, "R": other_score, "HA": opp[1], "SO": opp[2],
                          "P_Walks": opp[3], "BF": opp[0] + opp[4] + opp[3]}
                result = simulate_team(rng, pitchers, recorded, target)
                for name, stats in result.items():
                    con.execute(
                        "UPDATE Box_Score SET IP = ?, BF = ?, HA = ?, R = ?, ER = ?, SO = ?, P_Walks = ? "
                        "WHERE person_id = ? AND Game_ID = ?",
                        (stats["outs"] / 3, stats["BF"], stats["HA"], stats["R"], stats["ER"],
                         stats["SO"], stats["P_Walks"], lineup[name], game_id))
                    rows_changed += 1
    print(f"Simulated pitching for the {len(todo)} postseason and all-star games ({rows_changed} pitcher lines), seed {seed}.")
    con.close()


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4, 5):
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) >= 4 else 1,
         int(sys.argv[4]) if len(sys.argv) == 5 else 5)
