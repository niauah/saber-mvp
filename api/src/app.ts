import Fastify from "fastify";
import type { Pool } from "pg";

export function buildApp(pool: Pool) {
  const app = Fastify({ logger: true });

  // When the app closes, release the pool's connections too.
  app.addHook("onClose", async () => {
    await pool.end();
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

  return app;
}
