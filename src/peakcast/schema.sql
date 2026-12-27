-- The whole project in one SQLite file. It is rebuilt from the CSV and JSON files in git, so it can
-- be deleted at any time.

CREATE TABLE reports (            -- one line per daily report file published by Grid-India
    date        TEXT NOT NULL,    -- the day the figures describe
    file_id     TEXT NOT NULL,
    path        TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    known_at    TEXT NOT NULL,    -- when the public could first read it
    sha256      TEXT NOT NULL,
    source      TEXT NOT NULL,
    PRIMARY KEY (date, file_id)
);

CREATE TABLE peaks (              -- every state's official daily peak; a re-issued report adds a line
    date        TEXT NOT NULL,
    state       TEXT NOT NULL,
    peak_mw     REAL NOT NULL,
    shortage_mw REAL,
    energy_mu   REAL,
    file_id     TEXT NOT NULL,
    known_at    TEXT NOT NULL,
    source      TEXT NOT NULL,
    PRIMARY KEY (date, state, file_id)
);
CREATE INDEX peaks_known ON peaks (state, known_at);

CREATE TABLE cities (
    city   TEXT PRIMARY KEY,
    state  TEXT NOT NULL,
    lat    REAL NOT NULL,
    lon    REAL NOT NULL,
    weight REAL NOT NULL          -- millions of people living in the region around the city
);

CREATE TABLE weather (            -- forecasts as they stood on run_date, never what really happened
    run_date TEXT NOT NULL,
    city     TEXT NOT NULL REFERENCES cities (city),
    date     TEXT NOT NULL,
    lead     INTEGER NOT NULL,    -- 0 = the day of the run, 1 = the next day, 2 = the day after
    tmax REAL NOT NULL, tmean REAL NOT NULL, tmin REAL NOT NULL, dew REAL NOT NULL,
    rh REAL NOT NULL, cloud REAL NOT NULL, sun REAL NOT NULL, rain REAL NOT NULL, wind REAL NOT NULL,
    known_at TEXT NOT NULL,
    source   TEXT NOT NULL,
    PRIMARY KEY (run_date, city, lead)
);

CREATE TABLE holidays (
    date     TEXT NOT NULL,
    state    TEXT NOT NULL,
    festival TEXT NOT NULL,
    name     TEXT NOT NULL,
    PRIMARY KEY (date, state, festival)
);

CREATE TABLE forecasts (          -- everything we published, one line per state and method
    target_date  TEXT NOT NULL,
    state        TEXT NOT NULL,
    method       TEXT NOT NULL,
    mw           REAL NOT NULL,
    low          REAL NOT NULL,
    high         REAL NOT NULL,
    headline     INTEGER NOT NULL,  -- 1 for the method we ask to be judged on
    status       TEXT NOT NULL,     -- official or rehearsal
    issued_at    TEXT NOT NULL,
    data_through TEXT NOT NULL,     -- newest official figure used
    PRIMARY KEY (target_date, state, method)
);

-- The figure we grade against: Grid-India's first published value, or the public copy if that is
-- all there is.
CREATE VIEW official AS
SELECT date, state, peak_mw, known_at, source
FROM (
    SELECT *, ROW_NUMBER() OVER (
        PARTITION BY date, state
        ORDER BY source LIKE '%copy%', known_at, CAST(file_id AS INTEGER)
    ) AS place
    FROM peaks
)
WHERE place = 1;

-- One weather value per state: its cities, weighted by population.
CREATE VIEW state_weather AS
SELECT w.run_date, w.date, w.lead, c.state, MAX(w.known_at) AS known_at, COUNT(*) AS cities,
       SUM(c.weight * w.tmax)  / SUM(c.weight) AS tmax,
       SUM(c.weight * w.tmean) / SUM(c.weight) AS tmean,
       SUM(c.weight * w.tmin)  / SUM(c.weight) AS tmin,
       SUM(c.weight * w.dew)   / SUM(c.weight) AS dew,
       SUM(c.weight * w.rh)    / SUM(c.weight) AS rh,
       SUM(c.weight * w.cloud) / SUM(c.weight) AS cloud,
       SUM(c.weight * w.sun)   / SUM(c.weight) AS sun,
       SUM(c.weight * w.rain)  / SUM(c.weight) AS rain,
       SUM(c.weight * w.wind)  / SUM(c.weight) AS wind
FROM weather AS w
JOIN cities AS c USING (city)
GROUP BY w.run_date, w.date, w.lead, c.state;

CREATE VIEW scores AS
SELECT f.*, o.peak_mw AS actual,
       f.mw - o.peak_mw AS miss_mw,
       100.0 * ABS(f.mw - o.peak_mw) / o.peak_mw AS miss_pct,
       o.peak_mw BETWEEN f.low AND f.high AS inside
FROM forecasts AS f
JOIN official AS o ON o.date = f.target_date AND o.state = f.state;
