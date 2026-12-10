-- CPBL pitcher season stats. Raw numbers only; FIP and friends live in views.

CREATE TABLE IF NOT EXISTS teams (
  team_no TEXT PRIMARY KEY,       -- e.g. AAA011
  name    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
  player_id TEXT PRIMARY KEY,     -- CPBL acnt, e.g. 0000007779
  name      TEXT NOT NULL         -- without the status-mark prefix (# / * / ◎)
);

CREATE TABLE IF NOT EXISTS pitcher_season_stats (
  player_id   TEXT NOT NULL REFERENCES players,
  season      INT  NOT NULL,
  team_no     TEXT NOT NULL REFERENCES teams,  -- team shown at fetch time
  status_mark TEXT,                            -- '#', '*', '◎' or NULL; snapshot at fetch time

  outs INT NOT NULL,                           -- IP 5.1 -> 16
  bf   INT NOT NULL,                           -- plate appearances
  h INT NOT NULL, hr INT NOT NULL, r INT NOT NULL, er INT NOT NULL,
  bb INT NOT NULL, ibb INT NOT NULL, hbp INT NOT NULL, so INT NOT NULL,
  go INT NOT NULL, fo INT NOT NULL,            -- ground outs / fly outs (outs only)

  -- batted-ball mix as published (percent), kept to verify the counts below
  gb_pct NUMERIC, ld_pct NUMERIC, fb_pct NUMERIC,
  -- counts recovered from the percentages; NULL when the site has no data (pre-2018)
  bip INT,                                     -- denominator the percentages use
  bip_gap INT,                                 -- (h+go+fo) - bip; non-zero rows need a look
  bip_ambiguous BOOLEAN,                       -- true: tiny sample, several denominators fit; largest chosen
  gb INT, ld INT, fb INT,

  fip_official NUMERIC,                        -- site's own FIP, for validation only
  fetched_at   TIMESTAMPTZ NOT NULL DEFAULT now(),

  PRIMARY KEY (player_id, season),
  CHECK (gb IS NULL OR gb + ld + fb = bip)
);

CREATE TABLE IF NOT EXISTS etl_runs (
  id            SERIAL PRIMARY KEY,
  started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at   TIMESTAMPTZ,
  rows_upserted INT,
  status        TEXT
);
