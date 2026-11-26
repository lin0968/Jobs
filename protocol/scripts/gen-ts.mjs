// 由 schema/*.json 產生 ts/*.d.ts，並建立 ts/index.d.ts 匯出全部型別。
// 用法：npm run gen:ts（需先 npm install，並先執行 python -m jarvis_protocol.export_schema）
import { compileFromFile } from "json-schema-to-typescript";
import { readdir, writeFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const schemaDir = path.join(root, "schema");
const outDir = path.join(root, "ts");

await mkdir(outDir, { recursive: true });

const files = (await readdir(schemaDir)).filter((f) => f.endsWith(".json")).sort();
const banner = "/* 此檔案由 protocol/scripts/gen-ts.mjs 自動產生，請勿手動修改。 */";

for (const file of files) {
  const ts = await compileFromFile(path.join(schemaDir, file), {
    bannerComment: banner,
    additionalProperties: false,
    cwd: schemaDir,
  });
  const out = path.join(outDir, file.replace(/\.json$/, ".d.ts"));
  await writeFile(out, ts, "utf8");
  console.log(`wrote ${out}`);
}

// 各檔會重複宣告共用型別（例如 RobotState），因此 index 只匯出最完整的兩個入口。
const index = [
  banner,
  'export * from "./server_message";',
  'export type { ClientMessage, HelloMessage, TouchMessage, TextInputMessage, PingMessage, ClientRole, TouchGesture } from "./client_message";',
  "",
].join("\n");
await writeFile(path.join(outDir, "index.d.ts"), index, "utf8");
console.log("wrote ts/index.d.ts");
