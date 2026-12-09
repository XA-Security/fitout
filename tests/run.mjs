#!/usr/bin/env node
// Runs every test even when one fails, then prints one line per suite.
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const suites = [
  ['python3', 'test_exports.py', 'DXF and takeoff'],
  ['python3', 'test_robustness.py', 'awkward rooms, broken inputs'],
  ['node', 'test_viewer.mjs', 'walkthrough builder'],
  ['python3', 'test_formats.py', 'scan formats round-trip'],
  ['python3', 'test_redact.py', 'redacted slices'],
];
const results = [];
for (const [cmd, file, what] of suites) {
  console.log(`\n=== ${file} (${what})`);
  const t = Date.now();
  const r = spawnSync(cmd, [join(here, file)], { stdio: 'inherit' });
  results.push([file, r.status === 0 ? 'pass' : r.error ? `could not run (${r.error.code})` : 'FAIL', ((Date.now() - t) / 1000).toFixed(0)]);
}
console.log('\nsummary');
for (const [f, s, sec] of results) console.log(`  ${s.padEnd(6)} ${f.padEnd(22)} ${sec} s`);
const bad = results.filter(r => r[1] !== 'pass').length;
console.log(bad ? `\n${bad} of ${results.length} suites failed` : `\nall ${results.length} suites passed`);
process.exit(bad ? 1 : 0);
