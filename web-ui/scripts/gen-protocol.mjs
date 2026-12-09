// 由 agent 匯出的 JSON Schema（../protocol/schema/*.schema.json）產生 src/protocol/generated.ts。
// 若 schema 資料夾尚不存在（agent 尚未匯出），印出說明後正常結束（exit 0）。
import { existsSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve, basename } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const schemaDir = resolve(here, "../../protocol/schema");
const outFile = resolve(here, "../src/protocol/generated.ts");

if (!existsSync(schemaDir)) {
  console.log(`[gen:protocol] 找不到 ${schemaDir}`);
  console.log("[gen:protocol] agent 尚未匯出 JSON Schema（cargo run -p jobs-protocol --bin export-schema）。");
  console.log("[gen:protocol] 目前沿用手寫的 src/protocol/types.ts，略過產生。");
  process.exit(0);
}

const files = readdirSync(schemaDir)
  .filter((f) => f.endsWith(".schema.json") || f.endsWith(".json"))
  .sort();
if (files.length === 0) {
  console.log(`[gen:protocol] ${schemaDir} 內沒有 schema 檔，略過產生。`);
  process.exit(0);
}

const { compileFromFile } = await import("json-schema-to-typescript");

const parts = [
  "/* eslint-disable */",
  "// 此檔由 `npm run gen:protocol` 自動產生，請勿手動修改。",
  `// 來源：protocol/schema/（${files.length} 個檔案）`,
  "",
];
const seen = new Set();
for (const f of files) {
  const ts = await compileFromFile(join(schemaDir, f), {
    bannerComment: "",
    cwd: schemaDir,
    additionalProperties: false,
    style: { singleQuote: false },
  });
  // 不同 schema 可能各自內嵌相同的 definitions；以宣告名稱去重。
  // 先切成「註解」與「export 宣告」片段，再把註解併到其後的宣告，避免去重時註解錯置。
  const chunks = ts.split(/\n(?=\/\*\*|export )/);
  let pendingComment = "";
  for (const chunk of chunks) {
    const c = chunk.trim();
    if (!c) continue;
    if (c.startsWith("/**")) {
      pendingComment = c;
      continue;
    }
    const m = c.match(/^export (?:interface|type|enum|const) (\w+)/);
    const block = pendingComment ? `${pendingComment}\n${c}` : c;
    pendingComment = "";
    if (m) {
      if (seen.has(m[1])) continue;
      seen.add(m[1]);
    }
    parts.push(block, "");
  }
  console.log(`[gen:protocol] ${basename(f)}`);
}
writeFileSync(outFile, parts.join("\n"));
console.log(`[gen:protocol] 已寫入 ${outFile}（${seen.size} 個型別）`);
