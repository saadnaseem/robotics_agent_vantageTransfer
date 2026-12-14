// Pure logic for media-prep stock-concentration suggestions.
// No DOM access here — usable from both index.html and tests.html.
(function (root) {
  function reachableRange(Cs, Vf, Vmin, Vmax) {
    if (!(Vf > 0)) throw new Error('Vf must be > 0');
    if (!(Vmin > 0) || !(Vmax > Vmin)) throw new Error('Need 0 < Vmin < Vmax');
    if (!(Cs > 0)) throw new Error('Cs must be > 0');
    return [Vmin * Cs / Vf, Vmax * Cs / Vf];
  }

  function volumeFor(Cf, Cs, Vf) {
    if (!(Cs > 0)) throw new Error('Cs must be > 0');
    return Cf * Vf / Cs;
  }

  // Suggest a pair of stock concentrations (low + high) whose union of
  // reachable bands covers [Cmin, Cmax] in the final medium, given the
  // robot's pipetting limits [Vmin, Vmax] and final volume Vf.
  // Strategy: crossover at the geometric mean of the target range; size each
  // stock so its reachable band meets at the crossover with `overlap`-fold
  // overlap (1.0 = bands touch, 1.2 = 20% overlap, etc.).
  function suggestStocks(opts) {
    var Cmin = opts.Cmin, Cmax = opts.Cmax;
    var CsMax = opts.CsMax, Vf = opts.Vf;
    var Vmin = opts.Vmin, Vmax = opts.Vmax;
    var overlap = opts.overlap != null ? opts.overlap : 1.2;

    if (!(Cmin > 0) || !(Cmax >= Cmin)) {
      throw new Error('Need 0 < Cmin <= Cmax');
    }
    if (!(Vf > 0) || !(Vmin > 0) || !(Vmax > Vmin)) {
      throw new Error('Invalid volumes');
    }
    if (CsMax != null && !(CsMax > 0)) {
      throw new Error('CsMax must be > 0 if provided');
    }
    if (!(overlap >= 1)) throw new Error('overlap must be >= 1');

    var warnings = [];
    var singleStockRatio = Vmax / Vmin;
    var targetRatio = Cmax / Cmin;
    var crossover = Math.sqrt(Cmin * Cmax);

    // Degenerate: single-point target.
    if (Cmin === Cmax) {
      var Cs = Cmin * Vf / ((Vmin + Vmax) / 2); // middle-volume hit
      var clipped = false;
      if (CsMax != null && Cs > CsMax) { Cs = CsMax; clipped = true; warnings.push('Solubility-clipped at CsMax.'); }
      var reach = reachableRange(Cs, Vf, Vmin, Vmax);
      return {
        singleStock: true,
        CsLow: Cs, CsHigh: Cs,
        crossover: Cmin,
        reachLow: reach, reachHigh: reach,
        clippedLow: clipped, clippedHigh: clipped,
        warnings: warnings
      };
    }

    // If target range fits inside a single stock's dynamic range, one stock
    // is enough. Center its reachable band (in log space) on the target.
    if (targetRatio <= singleStockRatio) {
      var Cs1 = Math.sqrt(Cmin * Cmax) * Vf / Math.sqrt(Vmin * Vmax);
      var clip1 = false;
      if (CsMax != null && Cs1 > CsMax) {
        Cs1 = CsMax; clip1 = true;
        warnings.push('Solubility-clipped: lowest target conc may need >Vmax volume.');
      }
      var r1 = reachableRange(Cs1, Vf, Vmin, Vmax);
      return {
        singleStock: true,
        CsLow: Cs1, CsHigh: Cs1,
        crossover: crossover,
        reachLow: r1, reachHigh: r1,
        clippedLow: clip1, clippedHigh: clip1,
        warnings: warnings
      };
    }

    // Two stocks. Place crossover at geometric mean; bands overlap by
    // factor `overlap` (split sqrt across the two bands).
    var halfOv = Math.sqrt(overlap);
    var CsLow  = (crossover * halfOv) * Vf / Vmax;
    var CsHigh = (crossover / halfOv) * Vf / Vmin;

    var clipLow = false, clipHigh = false;
    if (CsMax != null && CsHigh > CsMax) { CsHigh = CsMax; clipHigh = true; }
    if (CsMax != null && CsLow > CsMax)  { CsLow  = CsMax; clipLow  = true; }

    var reachLow  = reachableRange(CsLow,  Vf, Vmin, Vmax);
    var reachHigh = reachableRange(CsHigh, Vf, Vmin, Vmax);

    // Only warn about clipping if it actually leaves part of the target uncovered.
    if (clipHigh && reachHigh[1] < Cmax) {
      warnings.push('High stock clipped at CsMax — top of target (above ' + reachHigh[1].toPrecision(4) + ') is unreachable.');
    }
    if (clipLow && reachLow[1] < (reachHigh[0])) {
      warnings.push('Low stock clipped at CsMax — bands no longer meet at the crossover; gap likely.');
    }

    return {
      singleStock: false,
      CsLow: CsLow, CsHigh: CsHigh,
      crossover: crossover,
      reachLow: reachLow, reachHigh: reachHigh,
      clippedLow: clipLow, clippedHigh: clipHigh,
      warnings: warnings
    };
  }

  // Given chosen stocks and target range, compute the merged covered
  // intervals and any uncovered gaps within [Cmin, Cmax].
  function coverage(opts) {
    var Cmin = opts.Cmin, Cmax = opts.Cmax;
    var CsLow = opts.CsLow, CsHigh = opts.CsHigh;
    var Vf = opts.Vf, Vmin = opts.Vmin, Vmax = opts.Vmax;

    var bands = [];
    if (CsLow > 0) bands.push(reachableRange(CsLow, Vf, Vmin, Vmax));
    if (CsHigh > 0 && CsHigh !== CsLow) bands.push(reachableRange(CsHigh, Vf, Vmin, Vmax));

    bands.sort(function (a, b) { return a[0] - b[0]; });
    var merged = [];
    for (var i = 0; i < bands.length; i++) {
      var b = bands[i];
      if (!merged.length || b[0] > merged[merged.length - 1][1]) {
        merged.push([b[0], b[1]]);
      } else {
        merged[merged.length - 1][1] = Math.max(merged[merged.length - 1][1], b[1]);
      }
    }

    var covered = [];
    for (var j = 0; j < merged.length; j++) {
      var lo = Math.max(merged[j][0], Cmin);
      var hi = Math.min(merged[j][1], Cmax);
      if (hi >= lo) covered.push([lo, hi]);
    }

    var gaps = [];
    if (Cmin === Cmax) {
      // Single-point target: covered iff any band contains the point.
      if (covered.length === 0) gaps.push([Cmin, Cmax]);
    } else {
      var cursor = Cmin;
      for (var k = 0; k < covered.length; k++) {
        if (covered[k][0] > cursor) gaps.push([cursor, covered[k][0]]);
        cursor = Math.max(cursor, covered[k][1]);
      }
      if (cursor < Cmax) gaps.push([cursor, Cmax]);
    }

    return { covered: covered, gaps: gaps, bands: merged };
  }

  // Map an arbitrary header string to its canonical key. Lower-cases, trims,
  // replaces spaces/hyphens with underscores, then applies aliases.
  function normHeader(h) {
    var k = String(h || '').trim().toLowerCase().replace(/[\s\-]+/g, '_');
    var aliases = {
      'component': 'component',
      'name': 'component',
      'low_concentration': 'low_final_conc',
      'low_final_conc': 'low_final_conc',
      'low_conc': 'low_final_conc',
      'low': 'low_final_conc',
      'high_concentration': 'high_final_conc',
      'high_final_conc': 'high_final_conc',
      'high_conc': 'high_final_conc',
      'high': 'high_final_conc',
      'units': 'units',
      'unit': 'units',
      'max_stock_conc': 'max_stock_conc',
      'max_stock': 'max_stock_conc',
      'max_solubility': 'max_stock_conc',
      'solubility': 'max_stock_conc',
      'dilution_factor': 'dilution_factor',
      'df': 'dilution_factor'
    };
    return aliases[k] || k;
  }

  // Minimal CSV parser. Supports quoted fields, CRLF, BOM. Header-driven —
  // column order doesn't matter; header names are normalized so "Component",
  // "Low Concentration", "High Concentration", "Dilution Factor" all work.
  function parseCSV(text) {
    if (typeof text !== 'string') throw new Error('CSV must be a string');
    text = text.replace(/^﻿/, '');
    var lines = text.split(/\r\n|\r|\n/).filter(function (l) { return l.trim().length > 0 && !/^\s*#/.test(l); });
    if (lines.length === 0) throw new Error('Empty CSV');

    var header = splitCSVLine(lines[0]).map(normHeader);
    var required = ['component', 'low_final_conc', 'high_final_conc'];
    for (var r = 0; r < required.length; r++) {
      if (header.indexOf(required[r]) === -1) {
        throw new Error('Missing required column: ' + required[r]);
      }
    }
    var iName = header.indexOf('component');
    var iLo   = header.indexOf('low_final_conc');
    var iHi   = header.indexOf('high_final_conc');
    var iU    = header.indexOf('units');
    var iMax  = header.indexOf('max_stock_conc');
    var iDF   = header.indexOf('dilution_factor');

    var rows = [];
    var errors = [];
    for (var i = 1; i < lines.length; i++) {
      var cols = splitCSVLine(lines[i]).map(function (s) { return s.trim(); });
      var name = cols[iName] || '';
      var lo = Number(cols[iLo]);
      var hi = Number(cols[iHi]);
      var units = iU >= 0 && cols[iU] ? cols[iU] : 'mM';
      var CsMax = null;
      if (iMax >= 0 && cols[iMax] !== undefined && cols[iMax] !== '') {
        CsMax = Number(cols[iMax]);
      }
      var DF = null;
      if (iDF >= 0 && cols[iDF] !== undefined && cols[iDF] !== '') {
        DF = Number(cols[iDF]);
      }
      var rowErrs = [];
      if (!name) rowErrs.push('missing component name');
      if (!isFinite(lo) || lo <= 0) rowErrs.push('low_final_conc must be a positive number');
      if (!isFinite(hi) || hi <= 0) rowErrs.push('high_final_conc must be a positive number');
      if (isFinite(lo) && isFinite(hi) && hi < lo) rowErrs.push('high_final_conc < low_final_conc');
      if (CsMax !== null && (!isFinite(CsMax) || CsMax <= 0)) rowErrs.push('max_stock_conc must be a positive number');
      if (DF !== null && (!isFinite(DF) || DF <= 0)) rowErrs.push('dilution_factor must be a positive number');
      if (rowErrs.length) {
        errors.push({ line: i + 1, name: name, errors: rowErrs });
        continue;
      }
      rows.push({ name: name, Cmin: lo, Cmax: hi, units: units, CsMax: CsMax, dilutionFactor: DF });
    }
    return { rows: rows, errors: errors };
  }

  // Build a 24-well stock-plate CSV from the suggested stocks.
  // plate === 'high' lays out CsHigh in rows A then B; 'low' lays out CsLow in
  // rows C then D. Six wells per row. Throws if components exceed 12.
  function buildPlateCSV(components, plate) {
    if (plate !== 'high' && plate !== 'low') throw new Error("plate must be 'high' or 'low'");
    var rowsForPlate = plate === 'high' ? ['A', 'B'] : ['C', 'D'];
    var wellsPerRow = 6;
    var maxN = rowsForPlate.length * wellsPerRow;
    if (components.length > maxN) {
      throw new Error('Too many components for 24-well plate (max ' + maxN + ' for ' + plate + ' plate, got ' + components.length + ').');
    }
    var lines = ['Well,Component,Concentration'];
    for (var i = 0; i < components.length; i++) {
      var c = components[i];
      var rowLetter = rowsForPlate[Math.floor(i / wellsPerRow)];
      var col = (i % wellsPerRow) + 1;
      var well = rowLetter + col;
      var conc = plate === 'high' ? c.CsHigh : c.CsLow;
      lines.push(well + ',' + csvEscape(c.name) + ',' + fmtNum(conc));
    }
    return lines.join('\n') + '\n';
  }

  function csvEscape(s) {
    s = String(s == null ? '' : s);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  // CSV-friendly numeric format: plain decimal, no exponential, ~6 sig figs.
  function fmtNum(x) {
    if (x == null || !isFinite(x)) return '';
    if (x === 0) return '0';
    return Number(Number(x).toPrecision(6)).toString();
  }

  function splitCSVLine(line) {
    var out = [];
    var cur = '';
    var inQ = false;
    for (var i = 0; i < line.length; i++) {
      var c = line[i];
      if (inQ) {
        if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; }
        else if (c === '"') { inQ = false; }
        else cur += c;
      } else {
        if (c === '"') inQ = true;
        else if (c === ',') { out.push(cur); cur = ''; }
        else cur += c;
      }
    }
    out.push(cur);
    return out;
  }

  // Format a number for display with adaptive precision.
  function fmt(x) {
    if (!isFinite(x)) return String(x);
    if (x === 0) return '0';
    var ax = Math.abs(x);
    if (ax >= 1000 || ax < 0.001) return x.toExponential(3);
    if (ax >= 100)   return x.toFixed(1);
    if (ax >= 10)    return x.toFixed(2);
    if (ax >= 1)     return x.toFixed(3);
    if (ax >= 0.1)   return x.toFixed(4);
    return x.toPrecision(3);
  }

  var api = {
    reachableRange: reachableRange,
    volumeFor: volumeFor,
    suggestStocks: suggestStocks,
    coverage: coverage,
    parseCSV: parseCSV,
    splitCSVLine: splitCSVLine,
    normHeader: normHeader,
    buildPlateCSV: buildPlateCSV,
    csvEscape: csvEscape,
    fmtNum: fmtNum,
    fmt: fmt
  };

  root.MediaPrep = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
