import Fastify, { type FastifyError } from "fastify";
import type { Pool } from "pg";

// Upper bounds keep absurd values from overflowing in the database (which would be a 500).
const SEASON = { type: "integer", minimum: 0, maximum: 9999 };
const MAX_LIMIT = 10_000;

// Metrics are rounded for output only; views and sorting keep full precision.
const METRICS = ["ip", "era", "fip", "xfip"].map((c) => `round(m.${c}::numeric, 3)::float8 AS ${c}`).join(", ");

export function buildApp(pool: Pool, { logger = true } = {}) {
  const app = Fastify({ logger });

  // When the app closes, release the pool's connections too.
  app.addHook("onClose", async () => {
    await pool.end();
  });

  // 4xx (e.g. validation) keep Fastify's default body. Anything else is logged
  // and answered with a generic 500 so internals (host, port, SQL) never leak.
  app.setErrorHandler<FastifyError>((err, req, reply) => {
    if (err.statusCode && err.statusCode < 500) return reply.send(err);
    req.log.error(err);
    return reply.code(500).send({ error: "internal error" });
  });

  // Health check: the process is up and the database answers. 503 on
  // failure; the error detail goes to the log, not to the client.
  app.get("/health", async (_req, reply) => {
    try {
      await pool.query("SELECT 1");
      return { status: "ok" };
    } catch (err) {
      app.log.error(err);
      return reply.code(503).send({ status: "error" });
    }
  });

  app.get<{ Params: { season: number } }>(
    "/seasons/:season/constants",
    { schema: { params: { type: "object", properties: { season: SEASON } } } },
    async (req, reply) => {
      const { rows } = await pool.query<{ season: number; lg_era: number; fip_constant: number }>(
        "SELECT season, round(lg_era::numeric, 3)::float8 AS lg_era, round(fip_constant::numeric, 3)::float8 AS fip_constant FROM league_constants WHERE season = $1",
        [req.params.season],
      );
      const row = rows[0];
      if (!row) return reply.code(404).send({ error: "season not found" });
      return row;
    },
  );

  // Sort keys are whitelisted twice (schema enum + this map) because a column
  // name cannot be a $n parameter and must never come straight from the request.
  const SORT_COLUMN = { fip: "fip", era: "era" };

  app.get<{
    Params: { season: number };
    Querystring: { sort: keyof typeof SORT_COLUMN; min_ip: number; limit: number; name?: string };
  }>(
    "/seasons/:season/pitchers",
    {
      schema: {
        params: { type: "object", properties: { season: SEASON } },
        querystring: {
          type: "object",
          properties: {
            sort: { type: "string", enum: Object.keys(SORT_COLUMN), default: "fip" },
            min_ip: { type: "number", minimum: 0, default: 0 },
            limit: { type: "integer", minimum: 1, maximum: MAX_LIMIT, default: 20 },
            name: { type: "string" },
          },
        },
      },
    },
    async (req) => {
      const { sort, min_ip, limit, name } = req.query;
      const { rows } = await pool.query<{
        player_id: string; name: string; team_no: string; team_name: string; ip: number; era: number; fip: number; xfip: number | null;
      }>(
        `SELECT m.player_id, m.name, m.team_no, t.name AS team_name, ${METRICS}
         FROM pitcher_metrics m
         JOIN teams t USING (team_no)
         WHERE m.season = $1 AND m.ip >= $2
           AND ($4::text IS NULL OR strpos(m.name, $4) > 0)
         ORDER BY m.${SORT_COLUMN[sort]}, m.player_id
         LIMIT $3`,
        [req.params.season, min_ip, limit, name ?? null],
      );
      return rows;
    },
  );

  app.get<{ Params: { id: string } }>("/pitchers/:id", async (req, reply) => {
    const { rows } = await pool.query<{
      player_id: string; name: string; season: number; team_no: string; team_name: string; ip: number; era: number; fip: number; xfip: number | null;
    }>(
      `SELECT m.player_id, m.name, m.season, m.team_no, t.name AS team_name, ${METRICS}
       FROM pitcher_metrics m
       JOIN teams t USING (team_no)
       WHERE m.player_id = $1
       ORDER BY m.season`,
      [req.params.id],
    );
    const first = rows[0];
    if (!first) return reply.code(404).send({ error: "pitcher not found" });
    return {
      player_id: first.player_id,
      name: first.name,
      seasons: rows.map(({ player_id, name, ...stats }) => stats),
    };
  });

  return app;
}
