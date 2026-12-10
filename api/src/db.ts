import pg from "pg";

// A Pool keeps several connections open and hands them out per query,
// so requests don't each pay for a new TCP + auth handshake.
export function createPool(): pg.Pool {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    throw new Error("DATABASE_URL is not set");
  }
  return new pg.Pool({ connectionString });
}
