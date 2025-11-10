-- Our design separates entities and relationships to remove redundancy and clearly represent the business logic of the Tour de France.
-- Country, Team, Rider, Location, Stage, Result, and Exit are modeled as distinct tables as each represents a different real-world concept with own primary key and attributes.
-- Keeping them separate avoids repeating information such as country or team names in multiple places.

-- Stores all participating countries, ensuring we can record all countries even if they have no teams or riders.
CREATE TABLE Country (
    country_code CHAR(3) PRIMARY KEY,
    country_name VARCHAR(100) NOT NULL
);

-- Foreign keys link related tables (e.g., Team.country_code → Country.country_code), enforcing referential integrity and keeping the schema consistent.
CREATE TABLE Team (
    team_name VARCHAR(100) PRIMARY KEY,
    country_code CHAR(3) NOT NULL,
    FOREIGN KEY (country_code) REFERENCES Country(country_code)
);

-- Contains rider information, allowing riders to have different nationalities from their teams.
CREATE TABLE Rider (
    bib INT PRIMARY KEY,
    rider_name VARCHAR(100) NOT NULL,
    dob DATE,
    country_code CHAR(3),
    team_name VARCHAR(100) NOT NULL,
    FOREIGN KEY (country_code) REFERENCES Country(country_code),
    FOREIGN KEY (team_name) REFERENCES Team(team_name)
);

-- Records location, maintaining the constraint that each location belongs to one country and is utilized as origin, destination, or both.
CREATE TABLE Location (
    location_name VARCHAR(100) PRIMARY KEY,
    country_code CHAR(3) NOT NULL,
    FOREIGN KEY (country_code) REFERENCES Country(country_code)
);

-- Defines race segments with full route details.
CREATE TABLE Stage (
    stage_day DATE PRIMARY KEY,
    start_location VARCHAR(100) NOT NULL,
    finish_location VARCHAR(100) NOT NULL,
    length DECIMAL(8,2) NOT NULL,
    type VARCHAR(50) NOT NULL CHECK (type IN ('flat', 'hilly', 'mountain', 'individual time-trial')),
    FOREIGN KEY (start_location) REFERENCES Location(location_name),
    FOREIGN KEY (finish_location) REFERENCES Location(location_name)
);

-- The relationship is captured through the associative table Result, which stores stage performance details for each rider.
CREATE TABLE Result (
    rider_bib INT NOT NULL,
    stage_day DATE NOT NULL,
    rank INT NOT NULL,
    time INT NOT NULL,
    bonus INT DEFAULT 0,
    penalty INT DEFAULT 0,
    FOREIGN KEY (rider_bib) REFERENCES Rider(bib),
    FOREIGN KEY (stage_day) REFERENCES Stage(stage_day),
    PRIMARY KEY (rider_bib, stage_day)
);

-- The Exit table is also separated, as not all riders withdraw; embedding exit data in Result would create many null values.
CREATE TABLE Exit (
    rider_bib INT NOT NULL,
    stage_no INT NOT NULL,
    reason VARCHAR(255),
	stage_day DATE NOT NULL,
    FOREIGN KEY (rider_bib) REFERENCES Rider(bib),
    FOREIGN KEY (stage_day) REFERENCES Stage(stage_day),
	PRIMARY KEY (rider_bib, stage_day)
);