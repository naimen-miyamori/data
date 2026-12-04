// One-off generator for assets/na_map.json (pre-projected SVG paths for US states + Canadian provinces).
// Source geometry: Natural Earth 50m admin-1 states/provinces (public domain).
// Usage: node tools/make_map.mjs <ne_50m_admin_1_states_provinces.geojson> <out.json>
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(new URL('./node_env/package.json', import.meta.url));
const d3 = require('d3-geo');
const { geoProject } = require('d3-geo-projection');
const topoServer = require('topojson-server');
const topoClient = require('topojson-client');
const topoSimplify = require('topojson-simplify');

const [src, out] = process.argv.slice(2);
const W = 520, H = 392;
const RENAME = { 'Québec': 'Quebec' };
const SKIP = new Set(['Alaska', 'Hawaii']);          // no sales in the dataset; far outside the frame

const world = JSON.parse(fs.readFileSync(src, 'utf8'));
const feats = world.features
  .filter(f => ['US', 'CA'].includes(f.properties.iso_a2) && !SKIP.has(f.properties.name))
  .map(f => ({ type: 'Feature', geometry: f.geometry,
               properties: { name: RENAME[f.properties.name] || f.properties.name,
                             country: f.properties.iso_a2 === 'US' ? 'United States' : 'Canada' } }));

// Frame: contiguous US + Canadian provinces up to ~60°N.
const frame = { type: 'MultiPoint', coordinates: [[-124.8, 48.5], [-123, 60], [-96, 60.2], [-64, 60], [-52.8, 47.5], [-80.5, 24.6], [-97.3, 25.9], [-117.2, 32.4]] };
const projection = d3.geoConicEqualArea().parallels([29.5, 49.5]).rotate([96, 0])
  .fitExtent([[4, 4], [W - 4, H - 4]], frame).clipExtent([[0, 0], [W, H]]);

const projected = geoProject({ type: 'FeatureCollection', features: feats }, projection);
projected.features = projected.features.filter(f => f && f.geometry);
let topo = topoServer.topology({ s: projected }, 1e5);
topo = topoSimplify.simplify(topoSimplify.presimplify(topo), 0.35);   // planar px² threshold
topo = topoSimplify.filter(topo, topoSimplify.filterWeight(topo, 1.5));
const fc = topoClient.feature(topo, topo.objects.s);
const path = d3.geoPath().digits(1);

// Tiny features (e.g. District of Columbia) can lose every ring in the island filter: fall back to
// their unsimplified projected outline so no state with data is ever missing from the map.
const present = new Set(fc.features.filter(f => f.geometry && f.geometry.coordinates && f.geometry.coordinates.flat(Infinity).length).map(f => f.properties.name));
fc.features = fc.features.filter(f => present.has(f.properties.name));
for (const f of projected.features) if (!present.has(f.properties.name)) fc.features.push(f);
if (fc.features.length !== feats.length) throw new Error(`lost regions: ${feats.length} in, ${fc.features.length} out`);
const regions = fc.features.map(f => {
  // anchor = centroid of the largest visible polygon (keeps the bubble on the mainland)
  let geom = f.geometry, best = geom;
  if (geom.type === 'MultiPolygon') {
    let a = -1;
    for (const c of geom.coordinates) { const p = { type: 'Polygon', coordinates: c }; const ar = path.area(p); if (ar > a) { a = ar; best = p; } }
  }
  const [cx, cy] = path.centroid(best);
  return { name: f.properties.name, country: f.properties.country, d: path(f.geometry),
           cx: +cx.toFixed(1), cy: +cy.toFixed(1) };
}).sort((a, b) => a.name.localeCompare(b.name));

fs.writeFileSync(out, JSON.stringify({ width: W, height: H,
  source: 'Natural Earth 50m admin-1 (public domain), conic equal-area projection', regions }));
console.log(regions.length, 'regions,', fs.statSync(out).size, 'bytes');
console.log(regions.map(r => r.name).join(', '));
