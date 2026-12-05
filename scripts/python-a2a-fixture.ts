// Writes python/tests/fixtures/a2a-from-typescript.json: A2A parts, task statuses and the Agent Card
// extension as the TypeScript SDK makes them, so the Python package's tests can check it reads and
// writes the same JSON. Run with `node scripts/python-a2a-fixture.ts` after changing the A2A binding.
import { readFileSync, writeFileSync } from "node:fs";
import { STATES } from "../packages/core/src/index.ts";
import { agentCardExtension, orderPart, reportPart, reviewPart, taskStatus } from "../packages/core/src/a2a.ts";

const load = (name: string) => JSON.parse(readFileSync(new URL(`../examples/${name}`, import.meta.url), "utf8"));
const order = load("risk-summary.order.json");
const report = { ...load("risk-summary.report.json"), attempt: 1 };

const fixture = {
  parts: [
    orderPart(order),
    { kind: "text", text: "Please take this order." },
    reportPart(report),
    reviewPart({ order_id: order.id, decision: "rework", reason: "Cite the debt note" }),
    reviewPart({ order_id: order.id, decision: "approve", effects: ["gmail/send#4"] }),
  ],
  statuses: Object.fromEntries(STATES.map((state) => [state, taskStatus({ order, state, reports: [], events: [], findings: [] } as never)])),
  agent_card_extension: agentCardExtension(),
};
writeFileSync(new URL("../python/tests/fixtures/a2a-from-typescript.json", import.meta.url), JSON.stringify(fixture, null, 2) + "\n");
