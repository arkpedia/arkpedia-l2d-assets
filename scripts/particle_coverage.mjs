#!/usr/bin/env node
// The particle coverage of every model folder under a root (the repository, or a trial export): how many of
// the systems the game draws each export carries (scripts/particles.mjs particleCoverage), checked against
// the baseline in particle-coverage.json; `--write` records the root's counts as the baseline (the folders it
// has; others are kept); `--add` records only the folders the baseline has no entry for, and never changes
// one it has (the sync runs it after writing folders: a new bundle's first export becomes its baseline, and
// the validator, which requires an entry for every folder with particles, holds every later export to it, or
// to the entry's `reexport` from that layersVersion on: scripts/particles.mjs coverageEntry).
//
//   node scripts/particle_coverage.mjs [<root with models/>] [--write | --add]
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkCoverage, COVERAGE_FILE, coverageEntry, particleCoverage, PARTICLES_FILE } from './particles.mjs';

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const root = path.resolve(args.find((a) => !a.startsWith('--')) ?? repo);
const baselinePath = path.join(repo, COVERAGE_FILE);
const baseline = existsSync(baselinePath) ? JSON.parse(readFileSync(baselinePath, 'utf8')) : { models: {} };

/** { folder: counts } for every folder under root/models whose layers.json lists its particles (an export with
 *  them), and { `<folder>/entrance`: counts } for its entrance's. */
export function coverageOf(base, versions = {}) {
  const out = {};
  const models = path.join(base, 'models');
  for (const slug of existsSync(models) ? readdirSync(models).sort() : []) {
    for (const version of readdirSync(path.join(models, slug)).sort()) {
      for (const folder of [`models/${slug}/${version}`, `models/${slug}/${version}/entrance`]) {
        const layersPath = path.join(base, folder, 'layers.json');
        if (!existsSync(layersPath)) continue;
        const layers = JSON.parse(readFileSync(layersPath, 'utf8'));
        if (!Object.hasOwn(layers, 'particles')) continue;
        const particles = layers.particles ? JSON.parse(readFileSync(path.join(base, folder, PARTICLES_FILE), 'utf8')) : null;
        out[folder] = particleCoverage(layers, particles);
        // An entrance's layers are in its model folder's layersVersion.
        versions[folder] = JSON.parse(readFileSync(path.join(base, 'models', slug, version, 'model.json'), 'utf8')).layersVersion ?? 1;
      }
    }
  }
  return out;
}

/** `--write`: the found counts over the baseline's; an entry keeps its `reexport` while its folder is older than it. */
export function written(models, found, versions) {
  const out = { ...models };
  for (const [folder, counts] of Object.entries(found)) {
    const waiting = models[folder]?.reexport;
    out[folder] = waiting && versions[folder] < waiting.layersVersion ? { ...counts, reexport: waiting } : counts;
  }
  return out;
}

/** The baseline's models with an entry added for each folder of `found` it has none for; existing entries stay. */
export function addMissing(models, found) {
  const added = Object.keys(found).filter((folder) => !Object.hasOwn(models, folder));
  return { models: { ...models, ...Object.fromEntries(added.map((folder) => [folder, found[folder]])) }, added };
}

function save(models) {
  const sorted = Object.fromEntries(Object.keys(models).sort().map((k) => [k, models[k]]));
  writeFileSync(baselinePath, `${JSON.stringify({ schemaVersion: 1, totals: totals(sorted), models: sorted }, null, 1)}\n`);
}

export function totals(models) {
  const sum = { drawn: 0, exported: 0, v1: 0 };
  for (const counts of Object.values(models)) for (const key of Object.keys(sum)) sum[key] += counts[key];
  return sum;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const versions = {};
  const found = coverageOf(root, versions);
  let below = 0;
  for (const [folder, counts] of Object.entries(found)) {
    try {
      checkCoverage(counts, coverageEntry(baseline.models[folder], versions[folder]), folder);
    } catch (error) {
      below++;
      console.log(error.message);
    }
  }
  const sum = totals(found);
  const share = (n) => (sum.drawn ? `${(100 * n / sum.drawn).toFixed(1)}%` : '-');
  console.log(`${Object.keys(found).length} folders with particles: ${sum.drawn} systems drawn, ${sum.exported} exported (${share(sum.exported)}), ${sum.v1} for the first release (${share(sum.v1)}); ${below} below the baseline`);
  if (args.includes('--write')) {
    save(written(baseline.models, found, versions));
    console.log(`wrote ${COVERAGE_FILE}`);
  } else if (args.includes('--add')) {
    // Below-baseline folders are the validator's to fail; this only records folders without an entry.
    const { models, added } = addMissing(baseline.models, found);
    if (added.length) save(models);
    console.log(`${COVERAGE_FILE}: ${added.length} new entries${added.length ? ` (${added.join(', ')})` : ''}`);
  } else if (below) {
    process.exit(1);
  }
}
