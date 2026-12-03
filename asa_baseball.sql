PRAGMA foreign_keys = ON;
CREATE TABLE League (
    League_ID   INT PRIMARY KEY,
    League_Name VARCHAR(80) NOT NULL
);
CREATE TABLE Season (
    season_id INT NOT NULL,
    league_id INT NOT NULL,
    PRIMARY KEY (season_id, league_id),
    FOREIGN KEY (league_id) REFERENCES League (league_id)
);
CREATE TABLE Team (
	team_id INT PRIMARY KEY,
	Team_Name VARCHAR(80) NOT NULL,
	league_id INT NOT NULL,
	FOREIGN KEY (league_id) REFERENCES League (league_id)
);
Create Table Person (
	person_id INT PRIMARY KEY,
	name VARCHAR(80) NOT NULL,
	dob DATE
);
CREATE TABLE Player (
    person_id INT PRIMARY KEY,                      
    FOREIGN KEY (person_id) REFERENCES Person (person_id)    
);
CREATE TABLE Rostered_Players (
    person_id INT NOT NULL,
    team_id INT NOT NULL, 
    jersey_number INT,
    start_date DATE,
    end_date DATE,  
    PRIMARY KEY (person_id, team_id),
    FOREIGN KEY (person_id) REFERENCES Player (person_id),
    FOREIGN KEY (team_id) REFERENCES Team (team_id)     
);
CREATE TABLE coach (
	person_id INT PRIMARY KEY,
	Occupation VARCHAR(80),
	Wins INT DEFAULT 0,
	Loses INT DEFAULT 0,
	FOREIGN KEY (person_id) REFERENCES Person (person_id),
	CONSTRAINT Chk_occupation CHECK (Occupation COLLATE NOCASE IN ('Hitting','Pitching','Manager'))
);
CREATE TABLE Manager (
	person_id INT PRIMARY KEY,
	FOREIGN KEY (person_id) REFERENCES Coach (person_id)
);
CREATE TABLE HittingCoach (
	person_id INT PRIMARY KEY,
	FOREIGN KEY (person_id) REFERENCES Coach (person_id)
);
CREATE TABLE PitchingCoach (
	person_id INT PRIMARY KEY,
	FOREIGN KEY (person_id) REFERENCES Coach (person_id)
);
CREATE TABLE WorksFor (
	team_id INT PRIMARY KEY,
	manager INT,
	hittingCoach INT,
	pitchingCoach INT,
	FOREIGN KEY (team_id) REFERENCES Team (team_id),
	FOREIGN KEY (manager) REFERENCES Manager (person_id),
	FOREIGN KEY (hittingCoach) REFERENCES HittingCoach (person_id),
	FOREIGN KEY (pitchingCoach) REFERENCES PitchingCoach (person_id),
	CONSTRAINT Chk_coach_exists CHECK (manager IS NOT NULL OR hittingCoach IS NOT NULL OR pitchingCoach IS NOT NULL)
);
CREATE TABLE Stadium (
	Address VarChar PRIMARY KEY,
	StadiumName VarChar,
	Home_Team INT,
	FOREIGN KEY (Home_Team) REFERENCES Team (team_id)
);
CREATE TABLE Awards (
	Award_ID INT PRIMARY KEY,
	Award_Name VARCHAR NOT NULL
);
CREATE TABLE Player_Recepient (
	Recepient_ID INT PRIMARY KEY,
	season_id  INT  NOT NULL,
	league_id INT NOT NULL,
	Award_ID INT NOT NULL,
	person_id INT NOT NULL,
	FOREIGN KEY (person_id) REFERENCES Player (person_id),
	FOREIGN KEY (Award_ID) REFERENCES Awards (Award_ID),
	FOREIGN KEY (season_id, league_id) REFERENCES Season (season_id, league_id)
);
CREATE TABLE Team_Recepient (
	Recepient_ID INT PRIMARY KEY,
	season_id  INT  NOT NULL,
	league_id INT NOT NULL,
	Award_ID INT NOT NULL,
	team_id INT NOT NULL,
	FOREIGN KEY (team_id) REFERENCES Team (team_id),
	FOREIGN KEY (Award_ID) REFERENCES Awards (Award_ID),
	FOREIGN KEY (season_id, league_id) REFERENCES Season (season_id, league_id)
);
CREATE TABLE Game (
	Game_ID INT PRIMARY KEY,
	Season_ID INT,
	League_ID INT,
	Date DATE,
	Home_Score INT,
	Away_Score INT,
	HomeTeam INT,
	AwayTeam INT,
	Stadium VARCHAR,
	Round VARCHAR,
	FOREIGN KEY (HomeTeam) REFERENCES Team (team_id),
	FOREIGN KEY (AwayTeam) REFERENCES Team (team_id),
	FOREIGN KEY (Stadium) REFERENCES Stadium (address),
	FOREIGN KEY (Season_ID, League_ID) REFERENCES Season (season_id, league_id)
);
CREATE TABLE OldTeamName (
	Team_ID INT,
	Team_Name_Prev VARCHAR,
	Date_Of_Change DATE,
	PRIMARY KEY (Team_ID, Date_Of_Change),
	FOREIGN KEY (Team_ID) REFERENCES Team (team_id)
);
CREATE TABLE Postseason (
	Postseason_ID INT,
	Season_ID INT,
	League_ID INT,
	PRIMARY KEY (Postseason_ID, Season_ID, League_ID),
	FOREIGN KEY (Season_ID, League_ID) REFERENCES Season (season_id, league_id)
);
CREATE TABLE Box_Score (
    person_id INT,
    Game_ID   INT,
    -- batting
    AB        INT,
    H         INT,
    HR        INT,
    RBI       INT,
    K         INT,
    DP_Into   INT,
    Walks     INT,
    SB        INT,
    Singles   INT,
    Doubles   INT,
    Triples   INT,
    Sacfly    INT,
    -- pitching
    IP        FLOAT,
    BF        INT,
    HA        INT,
    R         INT,
    ER        INT,
    SO        INT,
    P_Walks   INT,
    -- fielding
    DP        FLOAT,
    TP        FLOAT,
    Error     INT,
    PRIMARY KEY (person_id, Game_ID),
    FOREIGN KEY (Game_ID) REFERENCES Game (Game_ID),
    FOREIGN KEY (person_id) REFERENCES Player (person_id)
);
INSERT INTO League (league_id, League_Name)
Values (1, 'ASA');
INSERT INTO Season (season_id, league_id)
Values (5,1);




