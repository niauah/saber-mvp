import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import type { Pool } from "pg";
import { buildApp } from "../src/app.js";
import { createPool } from "../src/db.js";

type App = ReturnType<typeof buildApp>;

async function get(app: App, url: string) {
  const res = await app.inject({ method: "GET", url });
  return { status: res.statusCode, body: res.json() };
}

// A pool whose queries always fail: covers request validation and error handling
// without a database.
describe("without a database", () => {
  const brokenPool = {
    query: async () => {
      throw new Error("connect ECONNREFUSED 10.0.0.1:5432");
    },
    end: async () => {},
  } as unknown as Pool;
  let app: App;

  before(() => {
    app = buildApp(brokenPool, { logger: false });
  });
  after(() => app.close());

  test("rejects bad parameters before querying", async () => {
    for (const url of [
      "/seasons/abc/constants",
      "/seasons/99999999999/constants",
      "/seasons/2026/pitchers?sort=name",
      "/seasons/2026/pitchers?limit=0",
      "/seasons/2026/pitchers?limit=10001",
      "/seasons/2026/pitchers?min_ip=-1",
    ]) {
      assert.equal((await get(app, url)).status, 400, url);
    }
  });

  test("/health reports 503", async () => {
    assert.deepEqual(await get(app, "/health"), { status: 503, body: { status: "error" } });
  });

  test("500 responses do not leak internals", async () => {
    assert.deepEqual(await get(app, "/seasons/2026/pitchers"), { status: 500, body: { error: "internal error" } });
  });
});

// Needs DATABASE_URL pointing at a database loaded with the 2026 season.
describe("with a loaded database", { skip: !process.env.DATABASE_URL && "DATABASE_URL not set" }, () => {
  let app: App;

  before(() => {
    app = buildApp(createPool(), { logger: false });
  });
  after(() => app.close());

  const list = async (query = "") => (await get(app, `/seasons/2026/pitchers${query}`)).body;

  test("/health is ok", async () => {
    assert.deepEqual(await get(app, "/health"), { status: 200, body: { status: "ok" } });
  });

  test("season constants", async () => {
    assert.deepEqual(await get(app, "/seasons/2026/constants"), {
      status: 200,
      body: { season: 2026, lg_era: 3.243, fip_constant: 2.869 },
    });
    assert.equal((await get(app, "/seasons/1999/constants")).status, 404);
  });

  test("pitchers default to 20 rows sorted by FIP", async () => {
    const rows = await list();
    assert.equal(rows.length, 20);
    const fips = rows.map((r: { fip: number }) => r.fip);
    assert.deepEqual(fips, [...fips].sort((a, b) => a - b));
  });

  test("sort, min_ip and limit apply together", async () => {
    const rows = await list("?sort=era&min_ip=50&limit=5");
    assert.equal(rows.length, 5);
    const eras = rows.map((r: { era: number }) => r.era);
    assert.deepEqual(eras, [...eras].sort((a, b) => a - b));
    assert.ok(rows.every((r: { ip: number }) => r.ip >= 50));
  });

  test("rows carry the team name and three-decimal metrics", async () => {
    for (const row of await list("?limit=10000")) {
      assert.ok(row.team_name);
      for (const key of ["ip", "era", "fip", "xfip"]) {
        if (row[key] !== null) assert.equal(row[key], Number(row[key].toFixed(3)), `${row.name} ${key}`);
      }
    }
  });

  test("name filter matches part of a name, literally", async () => {
    const encoded = (s: string) => `?name=${encodeURIComponent(s)}`;
    assert.deepEqual((await list(encoded("蔣"))).map((r: { name: string }) => r.name), ["蔣銲"]);
    assert.deepEqual(await list(encoded("%")), []);
  });

  test("single pitcher", async () => {
    const { status, body } = await get(app, "/pitchers/0000007779");
    assert.equal(status, 200);
    assert.equal(body.name, "蔣銲");
    assert.equal(body.seasons[0].season, 2026);
    assert.equal((await get(app, "/pitchers/nope")).status, 404);
  });
});
