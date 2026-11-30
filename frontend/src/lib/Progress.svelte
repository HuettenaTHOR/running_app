<script lang="ts">
  import { progress as progressApi, type Progress } from './api';
  import { formatDuration, paceText } from './format';
  import LineChart, { type Series } from './LineChart.svelte';
  import { app } from './state.svelte';

  let data = $state<Progress | null>(null);
  let zone = $state<2 | 3 | 4>(2);
  progressApi.get().then((d) => (data = d));

  // Farbe folgt der Person (feste Reihenfolge), nicht der Anzahl sichtbarer Linien
  const colorOf = (athleteId: number) => `var(--series-${app.athletes.findIndex((a) => a.id === athleteId) + 1})`;
  const nameOf = (athleteId: number) => app.athletes.find((a) => a.id === athleteId)?.name ?? '';

  const xStart = $derived(data?.weeks[0] ?? '');
  const xEnd = $derived(data?.weeks.at(-1) ?? '');
  const km = $derived(data?.goal ? (data.goal.distance_m / 1000).toLocaleString('de-DE', { maximumFractionDigits: 1 }) : '');

  const prediction = $derived<Series[]>(
    (data?.athletes ?? [])
      .filter((a) => a.trend.length || a.tests.length)
      .map((a) => ({
        key: String(a.athlete_id),
        name: nameOf(a.athlete_id),
        color: colorOf(a.athlete_id),
        points: a.trend.map((w) => ({ x: w.week_start, y: w.predicted_s, note: w.basis })),
        markers: a.tests.map((p) => ({ x: p.date, y: p.predicted_s, note: p.basis })),
      })),
  );

  const paces = $derived<Series[]>(
    (data?.athletes ?? [])
      .filter((a) => a.zone_pace[zone]?.length)
      .map((a) => ({
        key: String(a.athlete_id),
        name: nameOf(a.athlete_id),
        color: colorOf(a.athlete_id),
        points: a.zone_pace[zone].map((w) => ({ x: w.week_start, y: w.pace_s_km, note: `${w.minutes} min` })),
      })),
  );
</script>

{#if data}
  <section class="block">
    <h2>Prognose für {km} km</h2>
    {#if prediction.length}
      <LineChart
        series={prediction}
        format={formatDuration}
        reference={data.goal ? { y: data.goal.target_time_s, label: `Ziel ${formatDuration(data.goal.target_time_s)}` } : null}
        {xStart}
        {xEnd}
        caption="Beste Leistung der letzten 8 Wochen, auf die Zieldistanz hochgerechnet (Riegel). Punkte sind Testläufe. Bestzeiten aus lockeren Läufen unterschätzen die Form, Testläufe sind aussagekräftiger."
      />
    {:else}
      <p class="muted">Noch keine Bestzeiten oder Testläufe über mindestens 5 km.</p>
    {/if}
  </section>

  <section class="block">
    <div class="head">
      <h2>Pace bei gleichem Puls</h2>
      <div class="seg" role="group" aria-label="Zone">
        {#each [2, 3, 4] as z (z)}
          <button class:on={zone === z} aria-pressed={zone === z} onclick={() => (zone = z as 2 | 3 | 4)}>Z{z}</button>
        {/each}
      </div>
    </div>
    {#if paces.length}
      <LineChart
        series={paces}
        format={(s) => `${paceText(s)}`}
        {xStart}
        {xEnd}
        dots
        gapDays={36}
        caption="Median-Pace pro Woche in Zone {zone} (min/km), ohne die ersten 10 Minuten eines Laufs. Steigt die Linie, läuft man bei gleichem Puls schneller."
      />
    {:else}
      <p class="muted">Zu wenig Zeit in Zone {zone} (mindestens 10 Minuten pro Woche).</p>
    {/if}
  </section>
{/if}

<style>
  .head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; }
  .head h2 { margin: 0; }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 4px; overflow: hidden; }
  .seg button { border: none; border-radius: 0; padding: 3px 10px; font-size: 0.8rem; background: var(--surface); }
  .seg button + button { border-left: 1px solid var(--line); }
  .seg button.on { background: var(--accent); color: var(--on-accent); }
</style>
