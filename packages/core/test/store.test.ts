import { after, describe, test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { join } from "node:path";
import { PGlite } from "@electric-sql/pglite";
import pg from "pg";
import { FileStore, MemoryStore, PostgresStore, SqliteStore, WorkDesk } from "../src/index.ts";
import type { DeskStore, OrderRecord, PostgresClient } from "../src/index.ts";
import { MANAGER, WORKER, order, orderInput, rejectsWith, tempDir } from "./helpers.ts";

const record = (id = "wo_1"): OrderRecord => ({
  order: order({ id }),
  state: "offered",
  reports: [],
  events: [{ seq: 1, at: "2026-01-01T09:00:00Z", actor: MANAGER, action: "create", from: null, to: "offered" }],
  findings: [],
});

const advanced = (r: OrderRecord): OrderRecord => ({
  ...r,
  state: "accepted",
  events: [...r.events, { seq: 2, at: "2026-01-01T09:01:00Z", actor: WORKER, action: "accept", from: "offered", to: "accepted" }],
});

// PostgreSQL: PGlite (Postgres in WebAssembly, in this process) always, and a real server through `pg`
// when AWL_TEST_POSTGRES_URL is set, as in CI. Each store gets its own table.
const pglite = new PGlite();
const pool = process.env.AWL_TEST_POSTGRES_URL ? new pg.Pool({ connectionString: process.env.AWL_TEST_POSTGRES_URL }) : undefined;
after(async () => {
  await pglite.close();
  await pool?.end();
});
let tables = 0;
async function postgres(client: PostgresClient = pglite): Promise<PostgresStore> {
  const store = new PostgresStore(client, { table: `awl_test_${process.pid}_${++tables}` });
  await store.migrate();
  return store;
}

// Every DeskStore must pass the same contract.
const stores: [string, () => DeskStore | Promise<DeskStore>][] = [
  ["MemoryStore", () => new MemoryStore()],
  ["FileStore", () => new FileStore(tempDir())],
  ["SqliteStore", () => new SqliteStore()],
  ["PostgresStore (PGlite)", () => postgres()],
  ...(pool ? [["PostgresStore (pg)", () => postgres(pool)] as [string, () => Promise<DeskStore>]] : []),
];

for (const [name, make] of stores) {
  describe(`${name} contract`, () => {
    test("reads back what was inserted", async () => {
      const store = await make();
      await store.insert(record());
      assert.deepEqual(await store.read("wo_1"), record());
    });

    test("returns null for an unknown id", async () => {
      assert.equal(await (await make()).read("missing"), null);
    });

    test("refuses a duplicate insert", async () => {
      const store = await make();
      await store.insert(record());
      await rejectsWith(store.insert(record()), "ALREADY_EXISTS");
    });

    test("updates when the expected seq matches", async () => {
      const store = await make();
      await store.insert(record());
      await store.update(advanced(record()), 1);
      assert.equal((await store.read("wo_1"))!.state, "accepted");
    });

    test("refuses an update from a stale read", async () => {
      const store = await make();
      await store.insert(record());
      await store.update(advanced(record()), 1);
      await rejectsWith(store.update(advanced(record()), 1), "CONFLICT");
    });

    test("refuses to update a missing record", async () => {
      await rejectsWith((await make()).update(record(), 1), "NOT_FOUND");
    });

    test("lists every record", async () => {
      const store = await make();
      await store.insert(record("wo_a"));
      await store.insert(record("wo_b"));
      assert.deepEqual((await store.list()).map((r) => r.order.id).sort(), ["wo_a", "wo_b"]);
    });

    test("lists nothing when empty", async () => {
      assert.deepEqual(await (await make()).list(), []);
    });

    test("isolates stored data from caller mutations", async () => {
      const store = await make();
      const r = record();
      await store.insert(r);
      r.state = "approved";
      const read = (await store.read("wo_1"))!;
      read.state = "cancelled";
      assert.equal((await store.read("wo_1"))!.state, "offered");
    });
  });
}

describe("FileStore", () => {
  for (const id of ["../escape", "a/b", "", "x".repeat(129), "white space"]) {
    test(`refuses unsafe id ${JSON.stringify(id.slice(0, 20))}`, async () => {
      await rejectsWith(new FileStore(tempDir()).read(id), "BAD_REQUEST");
    });
  }

  test("two stores on one folder share orders", async () => {
    const dir = tempDir();
    const manager = new WorkDesk({ store: new FileStore(dir) });
    const worker = new WorkDesk({ store: new FileStore(dir) });
    const { order } = await manager.create(orderInput({ deadline: "2999-01-01T00:00:00Z" }), MANAGER);
    await worker.accept(order.id, WORKER);
    assert.equal((await manager.get(order.id)).state, "accepted");
  });

  test("concurrent writes to one order: exactly one wins, the rest conflict", async () => {
    const dir = tempDir();
    const store = new FileStore(dir);
    await store.insert(record());
    const results = await Promise.allSettled(Array.from({ length: 10 }, () => store.update(advanced(record()), 1)));
    assert.equal(results.filter((r) => r.status === "fulfilled").length, 1);
    for (const r of results) if (r.status === "rejected") assert.equal(r.reason.code, "CONFLICT");
    const inserts = await Promise.allSettled([store.insert(record("wo_2")), store.insert(record("wo_2"))]);
    assert.deepEqual(inserts.map((r) => r.status).sort(), ["fulfilled", "rejected"]);
    assert.deepEqual(readdirSync(join(dir, "orders")).sort(), ["wo_1.json", "wo_2.json"]);
  });

  test("leaves no temporary files behind", async () => {
    const dir = tempDir();
    const store = new FileStore(dir);
    await store.insert(record());
    await store.update(advanced(record()), 1);
    assert.deepEqual(readdirSync(join(dir, "orders")), ["wo_1.json"]);
  });

  test("ignores files that are not orders", async () => {
    const dir = tempDir();
    const store = new FileStore(dir);
    await store.insert(record());
    const { writeFileSync } = await import("node:fs");
    writeFileSync(join(dir, "orders", "notes.txt"), "hello");
    assert.equal((await store.list()).length, 1);
  });
});

describe("SqliteStore", () => {
  test("two stores on one file share orders", async () => {
    const file = join(tempDir(), "desk.db");
    const manager = new WorkDesk({ store: new SqliteStore(file) });
    const worker = new WorkDesk({ store: new SqliteStore(file) });
    const { order } = await manager.create(orderInput({ deadline: "2999-01-01T00:00:00Z" }), MANAGER);
    await worker.accept(order.id, WORKER);
    assert.equal((await manager.get(order.id)).state, "accepted");
  });

  test("keeps orders after the database is reopened", async () => {
    const file = join(tempDir(), "desk.db");
    const first = new SqliteStore(file);
    await first.insert(record());
    first.close();
    assert.deepEqual(await new SqliteStore(file).read("wo_1"), record());
  });

  test("a stale update from another connection conflicts", async () => {
    const file = join(tempDir(), "desk.db");
    const a = new SqliteStore(file);
    const b = new SqliteStore(file);
    await a.insert(record());
    await a.update(advanced(record()), 1);
    await rejectsWith(b.update(advanced(record()), 1), "CONFLICT");
  });
});

describe("PostgresStore", () => {
  const clients: [string, () => PostgresClient][] = [["PGlite", () => pglite], ...(pool ? [["pg", () => pool] as [string, () => PostgresClient]] : [])];
  for (const [name, client] of clients) {
    test(`${name}: concurrent writes to one order: exactly one wins, the rest conflict`, async () => {
      const store = await postgres(client());
      await store.insert(record());
      const results = await Promise.allSettled(Array.from({ length: 10 }, () => store.update(advanced(record()), 1)));
      assert.equal(results.filter((r) => r.status === "fulfilled").length, 1);
      for (const r of results) if (r.status === "rejected") assert.equal(r.reason.code, "CONFLICT");
      const inserts = await Promise.allSettled([store.insert(record("wo_2")), store.insert(record("wo_2"))]);
      assert.deepEqual(inserts.map((r) => r.status).sort(), ["fulfilled", "rejected"]);
    });

    test(`${name}: two desks on one table share orders`, async () => {
      const first = await postgres(client());
      const second = new PostgresStore(client(), { table: first.table });
      const manager = new WorkDesk({ store: first });
      const worker = new WorkDesk({ store: second });
      const { order } = await manager.create(orderInput({ deadline: "2999-01-01T00:00:00Z" }), MANAGER);
      await worker.accept(order.id, WORKER);
      assert.equal((await manager.get(order.id)).state, "accepted");
    });
  }

  test("checks rev as well as seq, for writes that record no event", async () => {
    const store = await postgres();
    await store.insert(record());
    await store.update({ ...record(), rev: 1 }, 1, 0);
    await rejectsWith(store.update({ ...record(), rev: 1 }, 1, 0), "CONFLICT");
    await store.update({ ...record(), rev: 2 }, 1, 1);
    assert.equal((await store.read("wo_1"))!.rev, 2);
  });

  test("keeps a record's exact text, including \\u0000 and key order", async () => {
    const store = await postgres();
    const r = { ...record(), order: { ...order(), goal: "nul \u0000 here", metadata: { z: 1, a: 2 } } };
    await store.insert(r);
    const { rows } = await pglite.query<{ record: unknown }>(`SELECT record::text AS record FROM ${store.table}`);
    assert.equal(rows[0]!.record, JSON.stringify(r));
    assert.deepEqual(await store.read("wo_1"), r);
  });

  test("migrate is safe to run again, and the table can be schema-qualified", async () => {
    await pglite.query("CREATE SCHEMA IF NOT EXISTS awl");
    const store = new PostgresStore(pglite, { table: "awl.orders" });
    await store.migrate();
    await store.migrate();
    await store.insert(record());
    assert.equal((await store.list()).length, 1);
  });

  test("refuses a table name that is not a plain identifier", () => {
    for (const table of ["orders; DROP TABLE x", "Orders", "a.b.c", "", "1orders"]) {
      assert.throws(() => new PostgresStore(pglite, { table }), /table/);
    }
    assert.match(PostgresStore.schema(), /CREATE TABLE IF NOT EXISTS awl_orders/);
  });
});
