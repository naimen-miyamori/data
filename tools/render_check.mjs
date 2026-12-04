// Renders dashboard.html in jsdom for every combination of years and dumps what the page shows.
// Usage: node tools/render_check.mjs dashboard.html out.json      (consumed by tools/verify_dashboard.py)
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(new URL('./node_env/package.json', import.meta.url));
const { JSDOM, VirtualConsole } = require('jsdom');

const [htmlPath, outPath] = process.argv.slice(2);
const errors = [];
const vc = new VirtualConsole();
vc.on('jsdomError', e => errors.push(String(e.stack || e)));
vc.on('error', e => errors.push(String(e)));
const dom = new JSDOM(fs.readFileSync(htmlPath, 'utf8'), { runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: vc });
const { window } = dom, { document } = window;
if (!window.__dashboard) { console.error('dashboard script did not start', errors); process.exit(1); }

const DATA = JSON.parse(document.getElementById('data').textContent);
const years = DATA.years, combos = [];
for (let mask = 1; mask < (1 << years.length); mask++) combos.push(years.filter((_, i) => mask & (1 << i)));

const out = { data: DATA, map: JSON.parse(document.getElementById('map').textContent).regions.map(r => r.name), combos: [] };
let events = 0;
for (const sel of combos) {
  window.__dashboard.setYears(sel);
  window.__dashboard.openTables();
  const checks = {};
  for (const e of document.querySelectorAll('[data-check]')) {
    const k = e.getAttribute('data-check');
    if (k in checks) errors.push(`duplicate data-check ${k}`);
    checks[k] = e.textContent;
  }
  const tables = {};
  const heads = [...document.querySelectorAll('#tables h3')];
  for (const h3 of heads) {
    const t = h3.nextElementSibling.querySelector('table');
    tables[h3.textContent] = [...t.querySelectorAll('tr')].map(tr => [...tr.children].map(td => td.textContent));
  }
  const shaded = [...document.querySelectorAll('#state path.state-shape')].filter(p => !p.classList.contains('nodata')).length;
  const marks = {
    shadedStates: shaded, bubbles: document.querySelectorAll('#state svg circle.bubble').length,
    dots: document.querySelectorAll('#subcat svg circle[fill^="rgb"]').length,
    trendBars: document.querySelectorAll('#trend svg path').length,
    pressed: [...document.querySelectorAll('#years button[aria-pressed="true"]')].map(b => +b.textContent),
  };
  // exercise every hover handler so a broken tooltip cannot hide
  for (const el of document.querySelectorAll('svg rect[fill="transparent"], svg circle[fill="transparent"], path.state-shape, .row')) {
    for (const fx of [0.1, 0.5, 0.9]) {
      el.dispatchEvent(new window.MouseEvent('pointermove', { clientX: 1160 * fx, clientY: 40, bubbles: true }));
      events++;
    }
    el.dispatchEvent(new window.MouseEvent('pointerleave'));
  }
  out.combos.push({ selected: sel, view: window.eval('computeView')(DATA, sel), checks, tables, marks });
}
if (errors.length) { console.error('PAGE ERRORS:\n' + errors.slice(0, 10).join('\n')); process.exit(1); }
fs.writeFileSync(outPath, JSON.stringify(out));
console.log(`rendered ${combos.length} year combinations, ${events} hover events, no page errors`);
