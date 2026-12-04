// Renders dashboard.html in jsdom for many filter scenarios, drives the UI with real click / key events,
// and dumps what the page computes and shows.  Consumed by tools/verify_dashboard.py.
// Usage: node tools/render_check.mjs dashboard.html out.json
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
const app = window.__dashboard;
if (!app) { console.error('dashboard script did not start', errors); process.exit(1); }
const DATA = JSON.parse(document.getElementById('data').textContent);
const D = DATA.dims;

/* ------------------------------------------------------------------ scenarios */
const years = DATA.years, scenarios = [];
const add = (name, spec) => scenarios.push({ name, spec: Object.assign({ years: [], sel: {}, customer: null, page: 0 }, spec) });
for (let mask = 1; mask < (1 << years.length); mask++) add('years', { years: years.filter((_, i) => mask & (1 << i)) });
for (const v of D.region) add('region', { sel: { region: [{ region: v }] } });
for (const v of D.category) add('category', { sel: { category: [{ category: v }] } });
for (const v of D.subcat) add('subcat', { sel: { subcat: [{ subcat: v }] } });
for (const v of D.segment) add('segment', { sel: { segment: [{ segment: v }] } });
for (const v of D.state) add('state', { sel: { state: [{ state: v }] } });
app.setState({});
for (const m of app.view().mfr.rows) add('mfr', { sel: { mfr: [{ mfr: m.name }] } });
add('region+month', { sel: { region: [{ region: 'West', month: '2025-12' }] } });
add('trend month', { sel: { trend: [{ category: 'Furniture', month: '2024-11' }, { category: 'Technology', month: '2026-03' }] } });
add('subcat month', { sel: { subcat: [{ subcat: 'Phones', month: '2023-03' }, { subcat: 'Copiers' }] } });
add('week', { sel: { banner: [{ week: '2025-03-16' }] } });
add('weeks', { years: [2026], sel: { banner: [{ week: '2026-11-29' }, { week: '2026-12-06' }] } });
add('multi region', { sel: { region: [{ region: 'West' }, { region: 'East' }] } });
add('multi state', { sel: { state: [{ state: 'California' }, { state: 'New York' }, { state: 'Texas' }] } });
add('multi segment', { years: [2024, 2025], sel: { segment: [{ segment: 'Corporate' }, { segment: 'Home Office' }] } });
add('combo 1', { years: [2025], sel: { state: [{ state: 'California' }], category: [{ category: 'Technology' }] } });
add('combo 2', { years: [2023, 2026], sel: { segment: [{ segment: 'Corporate' }], mfr: [{ mfr: 'Hon' }], subcat: [{ subcat: 'Chairs' }] } });
add('combo 3', { years: [2024], sel: { region: [{ region: 'South' }], trend: [{ category: 'Furniture', month: '2024-11' }] } });
add('combo 4', { sel: { mfr: [{ mfr: 'Other' }], region: [{ region: 'Central', month: '2023-09' }], segment: [{ segment: 'Consumer' }] } });
add('canada', { sel: { state: [{ state: 'Ontario' }, { state: 'Alberta' }] } });
add('empty result', { years: [2023], sel: { state: [{ state: 'Prince Edward Island' }], subcat: [{ subcat: 'Copiers' }] } });
add('customer', { customer: 'Sean Miller' });
add('customer+filters', { years: [2025, 2026], customer: 'Emily Phan', sel: { category: [{ category: 'Office Supplies' }] } });
add('orders page 3', { page: 2, years: [2026] });
add('orders last page', { page: 9999 });
add('invalid input ignored', { years: [1999, 2025], sel: { state: [{ state: 'Atlantis' }], region: [{ colour: 'red' }], nope: [{ region: 'West' }] }, customer: 'Nobody' });

const out = { data: DATA, map: JSON.parse(document.getElementById('map').textContent).regions.map(r => r.name), scenarios: [] };
let hoverEvents = 0;
app.openTables();
for (const sc of scenarios) {
  app.setState(sc.spec);
  const view = JSON.parse(JSON.stringify(app.view(), (k, v) => k === '_allLines' ? undefined : v));
  const checks = {};
  for (const e of document.querySelectorAll('[data-check]')) {
    const k = e.getAttribute('data-check');
    if (k in checks) errors.push(`${sc.name}: duplicate data-check ${k}`);
    checks[k] = e.textContent;
  }
  const tables = {};
  for (const h3 of document.querySelectorAll('#tables h3')) {
    tables[h3.textContent] = [...h3.nextElementSibling.querySelectorAll('tr')].map(tr => [...tr.children].map(td => td.textContent));
  }
  const orderRows = [...document.querySelectorAll('#orders-table tr')].map(tr => [...tr.children].map(td => td.textContent));
  const marks = {
    shadedStates: [...document.querySelectorAll('#state path.state-shape')].filter(p => !p.classList.contains('nodata')).length,
    dimStates: document.querySelectorAll('#state path.state-shape.dim').length,
    bubbles: document.querySelectorAll('#state svg circle.bubble').length,
    dots: document.querySelectorAll('#subcat svg circle[fill^="rgb"]').length,
    trendBars: document.querySelectorAll('#trend svg path').length,
    dimRows: Object.fromEntries(['region', 'category', 'segment', 'mfr'].map(c => [c, document.querySelectorAll(`#${c} .row.dim`).length])),
    pressed: [...document.querySelectorAll('#years button[aria-pressed="true"]')].map(b => +b.textContent),
  };
  for (const el of document.querySelectorAll('svg rect[fill="transparent"], svg circle[fill="transparent"], path.state-shape, .row')) {
    for (const fx of [0.1, 0.5, 0.9]) { el.dispatchEvent(new window.MouseEvent('pointermove', { clientX: 1160 * fx, clientY: 40, bubbles: true })); hoverEvents++; }
    el.dispatchEvent(new window.MouseEvent('pointerleave'));
  }
  const rec = { name: sc.name, input: sc.spec, view, checks, tables, orderRows, marks };
  if (view.orders.lines <= 2500 || sc.name === 'years' && sc.spec.years.length === years.length) rec.csv = app.csv();
  out.scenarios.push(rec);
}

/* ------------------------------------------------------------------ UI behaviour: real events -> expected state */
const click = (el, opts = {}) => el.dispatchEvent(new window.MouseEvent('click', Object.assign({ bubbles: true, cancelable: true }, opts)));
const state = () => app.getState();
const canon = v => Array.isArray(v) ? v.map(canon) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map(k => [k, canon(v[k])])) : v;
const expect = (label, got, want) => { if (JSON.stringify(canon(got)) !== JSON.stringify(canon(want))) errors.push(`UI ${label}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`); };
const yearBtn = y => [...document.querySelectorAll('#years button')].find(b => b.textContent === String(y));
const rowNamed = (id, name) => [...document.querySelectorAll(`#${id} .row`)].find(r => r.querySelector('.name') && r.querySelector('.name').textContent === name);
let uiChecks = 0;
const ui = (label, fn, want) => { try { fn(); } catch (e) { errors.push(`UI ${label}: ${e.message}`); uiChecks++; return; } expect(label, want.length ? want.map(k => state()[k[0]]) : null, want.map(k => k[1])); uiChecks++; };

app.setState({});
ui('click 2025', () => click(yearBtn(2025)), [['years', [2025]]]);
ui('ctrl-click 2026', () => click(yearBtn(2026), { ctrlKey: true }), [['years', [2025, 2026]]]);
ui('click 2025 alone', () => click(yearBtn(2025)), [['years', [2025]]]);
ui('click 2025 again clears', () => click(yearBtn(2025)), [['years', []]]);
ui('click category', () => click(rowNamed('category', 'Technology')), [['sel', { category: [{ category: 'Technology' }] }]]);
ui('ctrl-click category', () => click(rowNamed('category', 'Furniture'), { metaKey: true }), [['sel', { category: [{ category: 'Technology' }, { category: 'Furniture' }] }]]);
ui('click empty space clears chart', () => click(document.querySelector('section[data-chart="category"] .sec-title')), [['sel', {}]]);
ui('click map state', () => click([...document.querySelectorAll('#state path.state-shape')].find(p => p.getAttribute('fill') && p.getAttribute('d') === JSON.parse(document.getElementById('map').textContent).regions.find(r => r.name === 'Texas').d)), [['sel', { state: [{ state: 'Texas' }] }]]);
ui('click segment', () => click(rowNamed('segment', 'Corporate')), [['sel', { state: [{ state: 'Texas' }], segment: [{ segment: 'Corporate' }] }]]);
ui('grand total clears segment', () => click(rowNamed('segment', 'Grand Total')), [['sel', { state: [{ state: 'Texas' }] }]]);
ui('click manufacturer', () => click(rowNamed('mfr', 'Hon')), [['sel', { state: [{ state: 'Texas' }], mfr: [{ mfr: 'Hon' }] }]]);
ui('chip x removes one filter', () => click(document.querySelector('[data-check="chip|state"] button')), [['sel', { mfr: [{ mfr: 'Hon' }] }]]);
const westLabel = document.querySelector('#region .row [role="button"]');
ui('Enter on region label', () => westLabel.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true })),
   [['sel', { mfr: [{ mfr: 'Hon' }], region: [{ region: westLabel.querySelector('.name').textContent }] }]]);
ui('Escape clears all', () => document.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true })), [['sel', {}]]);
ui('same click twice toggles off', () => { click(rowNamed('mfr', 'Canon')); click(rowNamed('mfr', 'Canon')); }, [['sel', {}]]);
app.openOrders(true);
const cust = document.getElementById('cust');
ui('customer search', () => { cust.value = 'Sean Miller'; cust.dispatchEvent(new window.Event('change', { bubbles: true })); }, [['customer', 'Sean Miller']]);
expect('customer rows', [...new Set([...document.querySelectorAll('#orders-table tbody tr')].map(tr => tr.children[1].textContent))], ['Sean Miller']);
ui('unknown customer ignored', () => { cust.value = 'Not A Customer'; cust.dispatchEvent(new window.Event('change', { bubbles: true })); }, [['customer', null]]);
ui('pager older', () => click([...document.querySelectorAll('#pager button')].find(b => b.textContent.includes('Older'))), [['page', 1]]);
ui('pager newer', () => click([...document.querySelectorAll('#pager button')].find(b => b.textContent.includes('Newer'))), [['page', 0]]);
expect('csv header', app.csv().split('\r\n')[0], 'Order ID,Customer Name,Segment,Order Date,State/Province,Postal Code,Category,Ship Date,Days to Ship,Quantity,Sales');

fs.writeFileSync(outPath, JSON.stringify(out));
if (errors.length) { console.error('PAGE ERRORS:\n' + errors.slice(0, 15).join('\n')); process.exit(1); }
console.log(`rendered ${scenarios.length} filter scenarios, ${hoverEvents} hover events, ${uiChecks} UI interaction checks; no page errors`);
