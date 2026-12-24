// GitHub Pages does not promise to compress .wasm, and DuckDB is 36 MB: ship it packed (8 MB), the browser unpacks it.
import { createHash } from 'node:crypto';
import { createReadStream, createWriteStream, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { pipeline } from 'node:stream/promises';
import { createGzip } from 'node:zlib';

const from = 'node_modules/@duckdb/duckdb-wasm';
const { version } = JSON.parse(readFileSync(`${from}/package.json`, 'utf8'));
// The version in the name lets the browser keep the file until the next upgrade. Not .gz: some servers unpack that themselves.
const file = `public/duckdb/duckdb-eh-${version}.wasm.packed`;
if (!existsSync(file)) {
  rmSync('public/duckdb', { recursive: true, force: true });
  mkdirSync('public/duckdb', { recursive: true });
  await pipeline(createReadStream(`${from}/dist/duckdb-eh.wasm`), createGzip({ level: 9 }), createWriteStream(file));
}

// Parquet support is a separate file that DuckDB would take from extensions.duckdb.org. Ours comes from the site itself,
// so readers' browsers talk to nobody else. After an upgrade take the new version from `SELECT version()` and the new hash.
const extension = 'v1.5.4/wasm_eh/parquet.duckdb_extension.wasm';
const hash = '4845705bbd69fc9ad52878d96a505c73cae4a6c509822079cc2413e5eb437f95';
const target = `public/duckdb/${extension}`;
if (!existsSync(target)) {
  try {
    const r = await fetch(`https://extensions.duckdb.org/${extension}`);
    if (!r.ok) throw new Error(`status ${r.status}`);
    const body = Buffer.from(await r.arrayBuffer());
    if (createHash('sha256').update(body).digest('hex') !== hash) throw new Error('unexpected content');
    mkdirSync(target.slice(0, target.lastIndexOf('/')), { recursive: true });
    writeFileSync(target, body);
  } catch (e) {
    // The site must come out even without DuckDB: it falls back to the usual search.
    console.warn(`::warning::DuckDB на сайті не працюватиме, бо не завантажилося розширення parquet: ${e.message}`);
  }
}
