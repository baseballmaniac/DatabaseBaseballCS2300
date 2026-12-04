PRAGMA foreign_keys = ON;
CREATE TABLE League (
    League_ID   INT PRIMARY KEY,
    League_Name VARCHAR(80) NOT NULL
);
CREATE TABLE Season (
    season_id INT NOT NULL,
    league_id INT NOT NULL,
    PRIMARY KEY (season_id, league_id),
    FOREIGN KEY (league_id) 
		REFERENCES League (league_id)
		ON DELETE CASCADE
);
CREATE TABLE Team (
	team_id INT PRIMARY KEY,
	Team_Name VARCHAR(80) NOT NULL,
	league_id INT NOT NULL,
	FOREIGN KEY (league_id) 
		REFERENCES League (league_id)
		ON DELETE CASCADE
);
Create Table Person (
	person_id INT PRIMARY KEY,
	name VARCHAR(80) NOT NULL,
	dob DATE
);
CREATE TABLE Player (
    person_id INT PRIMARY KEY,                      
    FOREIGN KEY (person_id) 
		REFERENCES Person (person_id)
		ON DELETE CASCADE
);
CREATE TABLE Rostered_Players (
    person_id INT NOT NULL,
    team_id INT NOT NULL, 
    jersey_number INT,
    start_date DATE,
    end_date DATE,  
    PRIMARY KEY (person_id, team_id),
    FOREIGN KEY (person_id) 
		REFERENCES Player (person_id)
		ON DELETE CASCADE,
    FOREIGN KEY (team_id) 
		REFERENCES Team (team_id)
		ON DELETE CASCADE
);
CREATE TABLE coach (
	person_id INT PRIMARY KEY,
	Occupation VARCHAR(80),
	Wins INT DEFAULT 0,
	Loses INT DEFAULT 0,
	FOREIGN KEY (person_id) 
		REFERENCES Person (person_id)
		ON DELETE CASCADE,
	CONSTRAINT Chk_occupation 
		CHECK (Occupation COLLATE NOCASE IN ('Hitting','Pitching','Manager'))
);
CREATE TABLE Manager (
	person_id INT PRIMARY KEY,
	FOREIGN KEY (person_id) 
		REFERENCES Coach (person_id)
		ON DELETE CASCADE
);
CREATE TABLE HittingCoach (
	person_id INT PRIMARY KEY,
	FOREIGN KEY (person_id) 
		REFERENCES Coach (person_id)
		ON DELETE CASCADE
);
CREATE TABLE PitchingCoach (
	person_id INT PRIMARY KEY,
	FOREIGN KEY (person_id) 
		REFERENCES Coach (person_id)
		ON DELETE CASCADE
);
CREATE TABLE WorksFor (
	team_id INT PRIMARY KEY,
	manager INT,
	hittingCoach INT,
	pitchingCoach INT,
	FOREIGN KEY (team_id) 
		REFERENCES Team (team_id)
		ON DELETE CASCADE,
	FOREIGN KEY (manager) 
		REFERENCES Manager (person_id)
		ON DELETE SET NULL,
	FOREIGN KEY (hittingCoach) 
		REFERENCES HittingCoach (person_id)
		ON DELETE SET NULL,
	FOREIGN KEY (pitchingCoach) 
		REFERENCES PitchingCoach (person_id)
		ON DELETE SET NULL,
	CONSTRAINT Chk_coach_exists 
		CHECK (manager IS NOT NULL OR hittingCoach IS NOT NULL OR pitchingCoach IS NOT NULL)
);
CREATE TABLE Stadium (
	Address VarChar(80) PRIMARY KEY,
	StadiumName VarChar(80),
	Home_Team INT,
	FOREIGN KEY (Home_Team) 
		REFERENCES Team (team_id)
		ON DELETE SET NULL
);
CREATE TABLE Awards (
	Award_ID INT PRIMARY KEY,
	Award_Name VARCHAR(80) NOT NULL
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
	Season_ID INT NOT NULL,
	League_ID INT NOT NULL,
	Date DATE NOT NULL,
	Home_Score INT,
	Away_Score INT,
	HomeTeam INT NOT NULL,
	AwayTeam INT NOT NULL,
	Stadium VARCHAR(80),
	Round VARCHAR(80),
	FOREIGN KEY (HomeTeam) REFERENCES Team (team_id),
	FOREIGN KEY (AwayTeam) REFERENCES Team (team_id),
	FOREIGN KEY (Stadium) REFERENCES Stadium (address),
	FOREIGN KEY (Season_ID, League_ID) REFERENCES Season (season_id, league_id)
);
CREATE TABLE OldTeamName (
	Team_ID INT NOT NULL,
	Team_Name_Prev VARCHAR(80),
	Date_Of_Change DATE NOT NULL,
	PRIMARY KEY (Team_ID, Date_Of_Change),
	FOREIGN KEY (Team_ID) REFERENCES Team (team_id)
);
CREATE TABLE Postseason (
	Postseason_ID INT NOT NULL,
	Season_ID INT NOT NULL,
	League_ID INT NOT NULL,
	PRIMARY KEY (Postseason_ID, Season_ID, League_ID),
	FOREIGN KEY (Season_ID, League_ID) REFERENCES Season (season_id, league_id)
);
CREATE TABLE Box_Score (
    person_id INT NOT NULL,
    Game_ID   INT NOT NULL,
    -- batting
    AB        INT DEFAULT 0,
    H         INT DEFAULT 0,
    HR        INT DEFAULT 0,
    RBI       INT DEFAULT 0,
    K         INT DEFAULT 0,
    DP_Into   INT DEFAULT 0,
    Walks     INT DEFAULT 0,
    SB        INT DEFAULT 0,
    Singles   INT DEFAULT 0,
    Doubles   INT DEFAULT 0,
    Triples   INT DEFAULT 0,
    Sacfly    INT DEFAULT 0,
    -- pitching
    IP        FLOAT DEFAULT 0,
    BF        INT DEFAULT 0,
    HA        INT DEFAULT 0,
    R         INT DEFAULT 0,
    ER        INT DEFAULT 0,
    SO        INT DEFAULT 0,
    P_Walks   INT DEFAULT 0,
    -- fielding
    DP        FLOAT DEFAULT 0,
    TP        FLOAT DEFAULT 0,
    Error     INT DEFAULT 0,
    PRIMARY KEY (person_id, Game_ID),
    FOREIGN KEY (Game_ID) REFERENCES Game (Game_ID),
    FOREIGN KEY (person_id) REFERENCES Player (person_id)
);
INSERT INTO League (league_id, League_Name)
Values (1, 'ASA');
INSERT INTO Season (season_id, league_id)
Values (5,1);




