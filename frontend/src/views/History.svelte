<script lang="ts">
  import { strava, type Activity } from '../lib/api';
  import { formatDuration, formatPace, isoWeek, localDate, sportLabel } from '../lib/format';
  import { app } from '../lib/state.svelte';
  import ZoneBar from '../lib/ZoneBar.svelte';

  const PAGE = 50;
  let items = $state<Activity[]>([]);
  let loading = $state(true);
  let hasMore = $state(false);
  let error = $state<string | null>(null);

  async function load(before?: string) {
    loading = true;
    try {
      const page = await strava.activities(app.profile!.id, before);
      items = before ? [...items, ...page] : page;
      hasMore = page.length === PAGE;
    } catch (e) {
      error = (e as Error).message;
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    app.profile!.id; // bei Profilwechsel neu laden
    items = [];
    load();
  });

  type Week = { key: string; label: string; runKm: number; runTime: number; other: number; items: Activity[] };

  const weeks = $derived.by(() => {
    const out: Week[] = [];
    for (const a of items) {
      const { year, week } = isoWeek(localDate(a.start_date_local));
      const key = `${year}-${week}`;
      let w = out.at(-1);
      if (!w || w.key !== key) {
        w = { key, label: `KW ${week}`, runKm: 0, runTime: 0, other: 0, items: [] };
        out.push(w);
      }
      if (a.is_run) {
        w.runKm += a.distance_m / 1000;
        w.runTime += a.moving_time_s;
      } else {
        w.other += a.moving_time_s;
      }
      w.items.push(a);
    }
    return out;
  });

  function day(a: Activity) {
    return localDate(a.start_date_local).toLocaleDateString('de-DE', {
      weekday: 'short',
      day: '2-digit',
      month: '2-digit',
    });
  }
</script>

{#if error}
  <section class="block status err">{error}</section>
{:else if !loading && items.length === 0}
  <section class="block">
    <h2>Aktivitäten</h2>
    <p class="muted">Keine Aktivitäten. Strava in den <a href="#/einstellungen">Einstellungen</a> verbinden.</p>
  </section>
{/if}

{#each weeks as w (w.key)}
  <section class="block week">
    <div class="week-head">
      <h2>{w.label}</h2>
      <span class="num muted">
        Lauf {w.runKm.toLocaleString('de-DE', { maximumFractionDigits: 1 })} km · {formatDuration(w.runTime)}
        {#if w.other > 0}· Sonst {formatDuration(w.other)}{/if}
      </span>
    </div>
    {#each w.items as a (a.id)}
      <div class="act" class:other={!a.is_run}>
        <div class="line">
          <span class="day">{day(a)}</span>
          <span class="name">{a.name}</span>
          {#if a.is_run}
            <span class="type" class:extra={!a.session_title}>{a.session_title ?? 'Extra'}</span>
          {:else}
            <span class="type muted">{sportLabel(a.sport_type)}</span>
          {/if}
        </div>
        <div class="line num">
          {#if a.distance_m > 0}<span>{(a.distance_m / 1000).toFixed(2)} km</span>{/if}
          <span>{formatDuration(a.moving_time_s)}</span>
          {#if a.is_run && a.distance_m > 0}<span>{formatPace(a.moving_time_s / (a.distance_m / 1000))}</span>{/if}
          {#if a.average_hr}<span>Ø {Math.round(a.average_hr)} bpm</span>{/if}
        </div>
        {#if a.zone_seconds}<ZoneBar seconds={a.zone_seconds} />{/if}
      </div>
    {/each}
  </section>
{/each}

{#if hasMore}
  <button class="more" disabled={loading} onclick={() => load(items.at(-1)!.start_date_local)}>
    Ältere laden
  </button>
{/if}

<style>
  .week { padding-top: 10px; padding-bottom: 4px; }
  .week-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    font-size: 0.82rem;
  }
  .week-head h2 { margin: 0; }
  .act {
    padding: 8px 0;
    border-top: 1px solid var(--line);
    display: grid;
    gap: 4px;
  }
  .week-head + .act { margin-top: 8px; }
  .line { display: flex; gap: 12px; align-items: baseline; }
  .line.num { font-size: 0.85rem; color: var(--muted); }
  .day { width: 5.5em; flex: none; font-variant-numeric: tabular-nums; color: var(--muted); font-size: 0.85rem; }
  .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .type { font-size: 0.8rem; max-width: 40%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ok); }
  .type.muted { color: var(--muted); }
  .type.extra { color: var(--muted); font-style: italic; }
  .act.other .name { color: var(--muted); }
  .line.num { padding-left: calc(5.5em + 12px); }
  .more { width: 100%; }
</style>
