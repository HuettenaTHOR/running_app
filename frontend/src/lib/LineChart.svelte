<script lang="ts" module>
  export type Pt = { x: string; y: number; note?: string }; // x = ISO-Datum
  export type Series = { key: string; name: string; color: string; points: Pt[]; markers?: Pt[] };
</script>

<script lang="ts">
  let {
    series,
    format,
    reference = null,
    xStart,
    xEnd,
    gapDays = 8,
    height = 200,
    caption = '',
    dots = false,
  }: {
    series: Series[];
    format: (y: number) => string;
    reference?: { y: number; label: string } | null;
    xStart: string;
    xEnd: string;
    gapDays?: number; // Linie unterbrechen, wenn Punkte weiter auseinander liegen
    height?: number;
    caption?: string;
    dots?: boolean; // jeden Messpunkt markieren (für lückenhafte Wochenwerte)
  } = $props();

  const M = { top: 12, right: 64, bottom: 22, left: 46 };
  let width = $state(320);
  const t = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00`).getTime();

  const x0 = $derived(t(xStart));
  const x1 = $derived(t(xEnd));
  const allY = $derived([
    ...series.flatMap((s) => [...s.points, ...(s.markers ?? [])].map((p) => p.y)),
    ...(reference ? [reference.y] : []),
  ]);
  const yRange = $derived.by(() => {
    if (!allY.length) return [0, 1];
    const lo = Math.min(...allY);
    const hi = Math.max(...allY);
    const pad = Math.max((hi - lo) * 0.1, 10);
    return [lo - pad, hi + pad];
  });

  const iw = $derived(Math.max(width - M.left - M.right, 50));
  const ih = $derived(height - M.top - M.bottom);
  const sx = (iso: string) => M.left + ((t(iso) - x0) / Math.max(x1 - x0, 1)) * iw;
  // Kleinere Werte (schneller) oben
  const sy = (y: number) => M.top + ((y - yRange[0]) / (yRange[1] - yRange[0])) * ih;

  function segments(points: Pt[]): Pt[][] {
    const out: Pt[][] = [];
    for (const p of points) {
      const last = out.at(-1)?.at(-1);
      if (!last || (t(p.x) - t(last.x)) / 86_400_000 > gapDays) out.push([p]);
      else out.at(-1)!.push(p);
    }
    return out;
  }
  const path = (seg: Pt[]) => seg.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join('');

  const yTicks = $derived.by(() => {
    const [lo, hi] = yRange;
    const steps = [15, 30, 60, 120, 300, 600, 900];
    const step = steps.find((s) => (hi - lo) / s <= 4) ?? 1800;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
    return out;
  });
  const xTicks = $derived.by(() => {
    const out: { x: string; label: string }[] = [];
    const d = new Date(x0);
    d.setDate(1);
    d.setMonth(d.getMonth() + 1);
    while (d.getTime() <= x1) {
      const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`;
      out.push({ x: iso, label: d.toLocaleDateString('de-DE', { month: 'short' }) });
      d.setMonth(d.getMonth() + 1);
    }
    return out;
  });

  // Direkte Beschriftung am letzten Punkt, Überlappung vermeiden
  const endLabels = $derived.by(() => {
    const labels = series
      .filter((s) => s.points.length)
      .map((s) => ({ key: s.key, name: s.name, y: sy(s.points.at(-1)!.y), x: sx(s.points.at(-1)!.x) }))
      .sort((a, b) => a.y - b.y);
    for (let i = 1; i < labels.length; i++) {
      if (labels[i].y - labels[i - 1].y < 13) labels[i].y = labels[i - 1].y + 13;
    }
    return labels;
  });

  // Fadenkreuz: auf das nächste Datum mit Daten einrasten
  const xs = $derived([...new Set(series.flatMap((s) => [...s.points, ...(s.markers ?? [])].map((p) => p.x.slice(0, 10))))].sort());
  let hover = $state<string | null>(null);
  function onMove(e: PointerEvent) {
    const rect = (e.currentTarget as SVGElement).getBoundingClientRect();
    const px = e.clientX - rect.left;
    let best: string | null = null;
    let dist = Infinity;
    for (const x of xs) {
      const d = Math.abs(sx(x) - px);
      if (d < dist) [best, dist] = [x, d];
    }
    hover = dist < 40 ? best : null;
  }
  const at = (s: Series, x: string) =>
    s.markers?.find((p) => p.x.slice(0, 10) === x) ?? s.points.find((p) => p.x.slice(0, 10) === x);
  const tipLeft = $derived(hover ? Math.min(Math.max(sx(hover) - 70, 0), width - 150) : 0);
  const fmtDate = (iso: string) =>
    new Date(`${iso}T00:00:00`).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' });
</script>

<div class="chart">
  {#if series.length > 1}
    <div class="legend">
      {#each series as s (s.key)}
        <span><i style="background: {s.color}"></i>{s.name}</span>
      {/each}
      {#if series.some((s) => s.markers?.length)}<span><b class="dot"></b>Testlauf</span>{/if}
    </div>
  {/if}

  <div class="plot" bind:clientWidth={width}>
    <svg {width} {height} role="img" aria-label={caption} onpointermove={onMove} onpointerleave={() => (hover = null)}>
      {#each yTicks as v (v)}
        <line class="grid" x1={M.left} x2={M.left + iw} y1={sy(v)} y2={sy(v)} />
        <text class="tick" x={M.left - 6} y={sy(v)} dy="0.32em" text-anchor="end">{format(v)}</text>
      {/each}
      {#each xTicks as tk (tk.x)}
        <text class="tick" x={sx(tk.x)} y={height - 6} text-anchor="middle">{tk.label}</text>
      {/each}

      {#if reference}
        <line class="ref" x1={M.left} x2={M.left + iw} y1={sy(reference.y)} y2={sy(reference.y)} />
        <text class="tick" x={M.left + iw + 4} y={sy(reference.y)} dy="0.32em">{reference.label}</text>
      {/if}

      {#each series as s (s.key)}
        {#each segments(s.points) as seg, i (i)}
          {#if seg.length > 1}
            <path d={path(seg)} fill="none" stroke={s.color} stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
          {:else if !dots}
            <circle class="marker" cx={sx(seg[0].x)} cy={sy(seg[0].y)} r="4" fill={s.color} />
          {/if}
        {/each}
        {#if dots}
          {#each s.points as p (p.x)}
            <circle class="marker" cx={sx(p.x)} cy={sy(p.y)} r="4" fill={s.color} />
          {/each}
        {/if}
        {#each s.markers ?? [] as m (m.x)}
          <circle class="marker" cx={sx(m.x)} cy={sy(m.y)} r="4.5" fill={s.color} />
        {/each}
      {/each}

      {#each endLabels as l (l.key)}
        <text class="end" x={l.x + 6} y={l.y} dy="0.32em">{l.name}</text>
      {/each}

      {#if hover}
        <line class="cross" x1={sx(hover)} x2={sx(hover)} y1={M.top} y2={M.top + ih} />
      {/if}
    </svg>

    {#if hover}
      <div class="tip" style="left: {tipLeft}px">
        <div class="tip-date">{fmtDate(hover)}</div>
        {#each series as s (s.key)}
          {@const p = at(s, hover)}
          <div class="tip-row">
            <i style="background: {s.color}"></i>
            <strong class="num">{p ? format(p.y) : '–'}</strong>
            <span>{s.name}{p?.note ? ` · ${p.note}` : ''}</span>
          </div>
        {/each}
      </div>
    {/if}
  </div>

  {#if caption}<p class="caption">{caption}</p>{/if}

  {#if xs.length}
    <details class="table">
      <summary>Als Tabelle</summary>
      <table class="grid-table num">
        <thead>
          <tr><th>Datum</th>{#each series as s (s.key)}<th>{s.name}</th>{/each}</tr>
        </thead>
        <tbody>
          {#each [...xs].reverse() as x (x)}
            <tr>
              <td>{fmtDate(x)}</td>
              {#each series as s (s.key)}
                {@const p = at(s, x)}
                <td>{p ? format(p.y) : '–'}</td>
              {/each}
            </tr>
          {/each}
        </tbody>
      </table>
    </details>
  {/if}
</div>

<style>
  .chart { position: relative; }
  .legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 0.8rem; color: var(--muted); margin-bottom: 4px; }
  .legend i { display: inline-block; width: 14px; height: 2px; vertical-align: middle; margin-right: 5px; }
  .legend .dot {
    display: inline-block; width: 8px; height: 8px; border-radius: 50%;
    background: var(--muted); vertical-align: middle; margin-right: 5px;
  }
  .plot { position: relative; width: 100%; touch-action: pan-y; }
  svg { display: block; overflow: visible; }
  .grid { stroke: var(--line); stroke-width: 1; }
  .tick { fill: var(--muted); font-size: 10.5px; font-variant-numeric: tabular-nums; }
  .ref { stroke: var(--muted); stroke-width: 1; stroke-dasharray: 4 3; }
  .end { fill: var(--text); font-size: 11px; }
  .marker { stroke: var(--surface); stroke-width: 2; }
  .cross { stroke: var(--muted); stroke-width: 1; }
  .tip {
    position: absolute;
    top: 0;
    width: 150px;
    pointer-events: none;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 4px;
    padding: 5px 7px;
    font-size: 0.78rem;
    box-shadow: 0 2px 6px rgb(0 0 0 / 0.12);
  }
  .tip-date { color: var(--muted); margin-bottom: 2px; }
  .tip-row { display: flex; gap: 5px; align-items: baseline; }
  .tip-row i { display: inline-block; width: 10px; height: 2px; align-self: center; flex: none; }
  .tip-row span { color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .caption { font-size: 0.78rem; color: var(--muted); margin: 6px 0 0; }
  .table summary { font-size: 0.78rem; color: var(--muted); cursor: pointer; margin-top: 6px; }
  .grid-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; margin-top: 4px; }
  .grid-table th, .grid-table td { text-align: right; padding: 3px 4px; border-bottom: 1px solid var(--line); }
  .grid-table th:first-child, .grid-table td:first-child { text-align: left; }
  .grid-table th { color: var(--muted); font-weight: 500; }
</style>
