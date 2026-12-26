// Writes src/api/schema.d.ts from the Python code. Run `npm run types` after changing the API.
// The API server and the database do not need to be running.
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";

const python = "import json; from logistics.api.main import app; print(json.dumps(app.openapi()))";
const description = execFileSync("uv", ["run", "--project", "..", "python", "-c", python], { encoding: "utf8" });
mkdirSync("node_modules/.cache", { recursive: true });
writeFileSync("node_modules/.cache/openapi.json", description);
execFileSync("npx", ["openapi-typescript", "node_modules/.cache/openapi.json", "-o", "src/api/schema.d.ts"], { stdio: "inherit" });
