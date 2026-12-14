import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(frontendRoot, "..");
const python = path.join(repoRoot, ".venv", "bin", "python");
const suite = path.join(repoRoot, "backend", "tests", "test_performance.py");

const result = spawnSync(python, [suite], {
  cwd: path.join(repoRoot, "backend"),
  stdio: "inherit",
  env: {
    ...process.env,
    GIST_RUN_PERFORMANCE: "1",
    GIST_PERFORMANCE_PREVIEW_ONLY: "1",
  },
});

process.exit(result.status ?? 1);
