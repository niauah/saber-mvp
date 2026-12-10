import { buildApp } from "./app.js";
import { createPool } from "./db.js";

const app = buildApp(createPool());
const port = Number(process.env.PORT ?? 3000);

try {
  await app.listen({ port, host: "0.0.0.0" });
} catch (err) {
  app.log.error(err);
  process.exit(1);
}
