-- Derived metrics. Raw numbers stay in pitcher_season_stats; everything here is computed.
-- BB is the site's 四壞 column as-is (it includes intentional walks): that is what
-- reproduces the published FIP constant and per-pitcher FIP.

-- League totals over every pitcher of the season, and the FIP constant that makes
-- league FIP equal league ERA.
CREATE OR REPLACE VIEW league_constants AS
WITH t AS (
  SELECT season,
         sum(outs) / 3.0 AS ip,
         sum(er) AS er, sum(hr) AS hr, sum(bb) AS bb, sum(hbp) AS hbp, sum(so) AS so,
         sum(fb) AS fb, sum(hr) FILTER (WHERE fb IS NOT NULL) AS hr_with_fb
  FROM pitcher_season_stats
  GROUP BY season
)
SELECT season, ip, er, hr, bb, hbp, so,
       9 * er / ip AS lg_era,
       9 * er / ip - (13 * hr + 3 * (bb + hbp) - 2 * so) / ip AS fip_constant,
       -- league HR per fly ball (all fly balls, FanGraphs-style); NULL before 2018
       hr_with_fb::numeric / NULLIF(fb, 0) AS lg_hr_per_fb
FROM t;

CREATE OR REPLACE VIEW pitcher_metrics AS
SELECT
  s.player_id, p.name, s.season, s.team_no, s.outs,
  b.ip,
  9 * s.er / b.ip AS era,
  (13 * s.hr + 3 * (s.bb + s.hbp) - 2 * s.so) / b.ip + c.fip_constant AS fip,
  s.fip_official,
  -- xFIP: FIP with HR replaced by fly balls * league HR/FB; same constant as FIP
  (13 * s.fb * c.lg_hr_per_fb + 3 * (s.bb + s.hbp) - 2 * s.so) / b.ip + c.fip_constant AS xfip
FROM pitcher_season_stats s
JOIN players p USING (player_id)
JOIN league_constants c USING (season)
CROSS JOIN LATERAL (SELECT NULLIF(s.outs, 0) / 3.0 AS ip) b;
