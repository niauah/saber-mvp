import Fastify, { type FastifyError } from "fastify";
import type { Pool } from "pg";

export function buildApp(pool: Pool) {
  const app = Fastify({ logger: true });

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
    { schema: { params: { type: "object", properties: { season: { type: "integer" } } } } },
    async (req, reply) => {
      const { rows } = await pool.query<{ season: number; lg_era: number; fip_constant: number }>(
        "SELECT season, lg_era::float8 AS lg_era, fip_constant::float8 AS fip_constant FROM league_constants WHERE season = $1",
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
        params: { type: "object", properties: { season: { type: "integer" } } },
        querystring: {
          type: "object",
          properties: {
            sort: { type: "string", enum: Object.keys(SORT_COLUMN), default: "fip" },
            min_ip: { type: "number", minimum: 0, default: 0 },
            limit: { type: "integer", minimum: 1, default: 20 },
            name: { type: "string" },
          },
        },
      },
    },
    async (req) => {
      const { sort, min_ip, limit, name } = req.query;
      const { rows } = await pool.query<{
        player_id: string; name: string; team_no: string; ip: number; era: number; fip: number; xfip: number | null;
      }>(
        `SELECT player_id, name, team_no, ip::float8 AS ip, era::float8 AS era, fip::float8 AS fip, xfip::float8 AS xfip
         FROM pitcher_metrics
         WHERE season = $1 AND ip >= $2
           AND ($4::text IS NULL OR strpos(name, $4) > 0)
         ORDER BY ${SORT_COLUMN[sort]}, player_id
         LIMIT $3`,
        [req.params.season, min_ip, limit, name ?? null],
      );
      return rows;
    },
  );

  app.get<{ Params: { id: string } }>("/pitchers/:id", async (req, reply) => {
    const { rows } = await pool.query<{
      player_id: string; name: string; season: number; team_no: string; ip: number; era: number; fip: number; xfip: number | null;
    }>(
      `SELECT player_id, name, season, team_no, ip::float8 AS ip, era::float8 AS era, fip::float8 AS fip, xfip::float8 AS xfip
       FROM pitcher_metrics
       WHERE player_id = $1
       ORDER BY season`,
      [req.params.id],
    );
    const first = rows[0];
    if (!first) return reply.code(404).send({ error: "pitcher not found" });
    return {
      player_id: first.player_id,
      name: first.name,
      seasons: rows.map(({ season, team_no, ip, era, fip, xfip }) => ({ season, team_no, ip, era, fip, xfip })),
    };
  });

  return app;
}
