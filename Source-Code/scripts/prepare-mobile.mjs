import { mkdir, copyFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const mobileWebRoot = path.join(projectRoot, "www");
const assets = [
  "index.html",
  "styles.css",
  "app.js",
  "icon.svg",
  "manifest.webmanifest",
  "service-worker.js",
];

await mkdir(mobileWebRoot, { recursive: true });
await Promise.all(
  assets.map((asset) =>
    copyFile(path.join(projectRoot, asset), path.join(mobileWebRoot, asset)),
  ),
);
console.log(`Prepared Capacitor web assets in ${mobileWebRoot}`);
