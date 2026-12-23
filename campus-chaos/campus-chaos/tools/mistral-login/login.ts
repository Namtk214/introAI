// Đăng nhập Mistral bằng trình duyệt, lưu API key vào .env của dự án. Không in key ra màn hình.
// mistral-oauth.ts và type-guards.ts chép từ 5omeOtherGuy/pi-mistral-subscription v0.3.1 (MIT, xem LICENSE).
import { execFile } from "node:child_process";
import { chmodSync, existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { mistralOAuth } from "./mistral-oauth.ts";

const root = fileURLToPath(new URL("../../", import.meta.url));
const envPath = `${root}.env`;

const credentials = await mistralOAuth.login({
  onAuth: ({ url }: { url: string }) => {
    console.log(`Mở link này để đăng nhập:\n${url}`);
    if (process.platform === "darwin") execFile("open", [url], (error) => error && console.log("Không tự mở được trình duyệt, hãy bấm link ở trên."));
  },
  onProgress: (message: string) => console.log(message),
} as never);

const lines = readFileSync(existsSync(envPath) ? envPath : `${root}.env.example`, "utf8").trimEnd().split("\n");
const entry = `MODEL_API_KEY=${credentials.access}`;
const at = lines.findIndex((line) => line.startsWith("MODEL_API_KEY="));
if (at === -1) lines.push(entry);
else lines[at] = entry;

const temporary = `${envPath}.tmp`;
writeFileSync(temporary, `${lines.join("\n")}\n`, { mode: 0o600 });
chmodSync(temporary, 0o600);
renameSync(temporary, envPath);
console.log("Đăng nhập xong. Key đã lưu vào .env.");
