.pragma library
// Gauge maths shared by VintageGauge.qml. Must match tools/gauges/render.py
// (GaugeSpec.angle / lcd_text); tests/test_gauge_js.py checks it against the
// manifest's samples.

function angle(m, v) {
    var c = Math.min(Math.max(v, m.min), m.max);
    return m.start_deg + (c - m.min) / (m.max - m.min) * m.sweep_deg;
}

function dashes(lcd) {
    return lcd.ghost.replace(/8/g, "-");
}

// Right-aligned DSEG7 text: '!' is a blank cell, '.' takes no cell.
function lcdText(lcd, v) {
    if (v === null || v === undefined || isNaN(v))
        return dashes(lcd);
    var q = Math.floor(Math.abs(v) / lcd.step + 0.5) * lcd.step;   // round half away from zero
    var t = (q === 0 ? 0 : (v < 0 ? -q : q)).toFixed(lcd.decimals);
    var cells = t.replace(".", "").length;
    if (cells > lcd.digits)
        return dashes(lcd);
    return "!".repeat(lcd.digits - cells) + t;
}
