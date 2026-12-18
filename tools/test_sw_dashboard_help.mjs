import assert from 'node:assert/strict';
import fs from 'node:fs';
const source = fs.readFileSync('xas_sw_cfdi/static/src/js/dashboard_help_utils.js', 'utf8');
const { swGaugeGeometry, swChartHelp } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
for (const [width,height] of [[490,260],[900,600],[160,130]]) {
    const low=swGaugeGeometry(width,height,0), high=swGaugeGeometry(width,height,100);
    assert.equal(low.segments.length,3);
    assert.deepEqual(low.segments.map(s=>s.color),['#e36b68','#e7bb56','#16b98a']);
    assert.ok(low.marker.x < width/2 && high.marker.x > width/2);
    for (const value of [-10,0,20,50,69,100,150]) {
        const face=swGaugeGeometry(width,height,value);
        assert.ok(face.marker.x>=0 && face.marker.x<=width);
        assert.ok(face.marker.y>=0 && face.marker.y<=height);
        assert.ok(face.segments.every(s=>!s.d.includes('NaN')));
    }
    assert.deepEqual(swGaugeGeometry(width,height,-10).marker,low.marker);
    assert.deepEqual(swGaugeGeometry(width,height,150).marker,high.marker);
}
assert.equal(swGaugeGeometry(0,0,50),null);
for (const environment of ['test','production']) {
    const dashboard=JSON.parse(fs.readFileSync(`xas_sw_cfdi/data/files/dashboard_${environment}.json`));
    const summary=dashboard.sheets[0];
    assert.equal(summary.figures.length,16);
    for(const f of summary.figures) assert.ok(swChartHelp(f.data).length>65, f.data.title?.text);
    assert.ok(summary.merges.includes('D90:H90'));
    assert.ok(summary.merges.includes('D91:H91'));
    assert.equal(summary.cells.D91,'=ODOO.LIST(2,1,"xas_reference")');
    assert.equal(summary.cells.A22,undefined);
    assert.ok(summary.cells.A21.includes('Disponibilidad'));
    const data=dashboard.sheets.find(s=>s.id==='sw_data');
    assert.ok(data.cells.B15.startsWith('=B9-B10-'));
}
console.log('SW_HELP_GAUGE_BANDS_MARKER_PURCHASE_REFERENCE_LAYOUT_OK');
