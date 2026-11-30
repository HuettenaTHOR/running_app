<script lang="ts">
  import { strava, type Activity } from '../lib/api';
  import { formatDuration, isoWeek, localDate, paceText, sportLabel } from '../lib/format';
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

  type Week = { key: string; label: string; from: Date; runKm: number; runs: number; other: number; items: Activity[] };

  const weeks = $derived.by(() => {
    const out: Week[] = [];
    for (const a of items) {
      const d = localDate(a.start_date_local);
      const { year, week } = isoWeek(d);
      const key = `${year}-${week}`;
      let w = out.at(-1);
      if (!w || w.key !== key) {
        const from = new Date(d);
        from.setDate(d.getDate() - ((d.getDay() + 6) % 7));
        out.push((w = { key, label: `Woche ${week}`, from, runKm: 0, runs: 0, other: 0, items: [] }));
      }
      if (a.is_run) {
        w.runKm += a.distance_m / 1000;
        w.runs += 1;
      } else {
        w.other += a.moving_time_s;
      }
      w.items.push(a);
    }
    return out;
  });

  const km = (v: number) => v.toLocaleString('de-DE', { maximumFractionDigits: 1 });
  const weekday = (a: Activity) => localDate(a.start_date_local).toLocaleDateString('de-DE', { weekday: 'short' }).replace('.', '');
  const range = (from: Date) => {
    const to = new Date(from);
    to.setDate(from.getDate() + 6);
    const f = (x: Date) => x.toLocaleDateString('de-DE', { day: 'numeric', month: 'short' });
    return `${f(from)} bis ${f(to)}`;
  };
</script>

{#if error}
  <p class="status err">{error}</p>
{:else if !loading && items.length === 0}
  <section class="block">
    <h2>Noch keine Aktivitäten</h2>
    <p class="muted">Verbinde Strava in den <a href="#/einstellungen">Einstellungen</a>, dann erscheinen eure Läufe hier.</p>
  </section>
{/if}

{#each weeks as w (w.key)}
  <section class="block">
    <div class="week-head">
      <div>
        <h2>{w.label}</h2>
        <span class="range muted">{range(w.from)}</span>
      </div>
      <div class="totals">
        {#if w.runs}
          <span><span class="figure">{km(w.runKm)}</span> km in {w.runs} {w.runs === 1 ? 'Lauf' : 'Läufen'}</span>
        {:else}
          <span>Keine Läufe</span>
        {/if}
        {#if w.other > 0}<span class="muted">{km(w.other / 3600)} h andere Sportarten</span>{/if}
      </div>
    </div>

    <div class="panel">
      {#each w.items as a (a.id)}
        <article class="act" class:other={!a.is_run}>
          <span class="date">
            <span class="wd">{weekday(a)}</span>
            <span class="figure dn">{localDate(a.start_date_local).getDate()}</span>
          </span>
          <div class="what">
            <span class="name">{a.name}</span>
            <span class="sub">
              {#if a.is_run}
                <span class:plan={!!a.session_title}>{a.session_title ? `Plan: ${a.session_title}` : 'Ungeplant'}</span>
              {:else}
                <span>{sportLabel(a.sport_type)}</span>
              {/if}
              <span class="num">{formatDuration(a.moving_time_s)}</span>
              {#if a.is_run && a.distance_m > 0}<span class="num">{paceText(a.moving_time_s / (a.distance_m / 1000))} /km</span>{/if}
              {#if a.average_hr}<span class="num">Ø {Math.round(a.average_hr)} Puls</span>{/if}
            </span>
            {#if a.zone_seconds}<ZoneBar seconds={a.zone_seconds} />{/if}
          </div>
          {#if a.distance_m > 0}
            <span class="vol"><span class="figure">{km(a.distance_m / 1000)}</span><small>km</small></span>
          {/if}
        </article>
      {/each}
    </div>
  </section>
{/each}

{#if hasMore}
  <button class="more" disabled={loading} onclick={() => load(items.at(-1)!.start_date_local)}>Ältere Aktivitäten laden</button>
{/if}

<style>
  .week-head { display: flex; justify-content: space-between; align-items: end; gap: 12px; margin-bottom: 8px; }
  .week-head h2 { margin: 0; }
  .range { font-size: var(--t-xs); }
  .totals { display: grid; justify-items: end; font-size: var(--t-xs); color: var(--muted); }
  .totals .figure { font-size: var(--t-xl); color: var(--text); }

  .act {
    display: grid;
    grid-template-columns: 2.4rem 1fr auto;
    gap: 12px;
    align-items: start;
    padding: 12px 0;
    border-bottom: 1px solid var(--line);
  }
  .act:last-child { border-bottom: none; }
  .date { display: grid; justify-items: center; line-height: 1; }
  .wd { font-size: var(--t-xs); color: var(--muted); }
  .dn { font-size: var(--t-xl); }
  .what { display: grid; gap: 5px; min-width: 0; }
  .name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .other .name { font-weight: 500; color: var(--muted); }
  .sub { display: flex; flex-wrap: wrap; gap: 2px 12px; font-size: var(--t-xs); color: var(--muted); }
  .sub .plan { color: var(--text); font-weight: 500; }
  .vol .figure { font-size: var(--t-lg); }
  .vol small { font-size: var(--t-xs); color: var(--muted); margin-left: 2px; }
  .other .vol .figure { color: var(--muted); }
  .more { width: 100%; margin-bottom: 24px; }
</style>
