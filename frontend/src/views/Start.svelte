<script lang="ts">
  import { api, plan as planApi, type Goal, type PlannedSession, type WeekSummary } from '../lib/api';
  import Bib from '../lib/Bib.svelte';
  import { todayIso } from '../lib/format';
  import { planStore } from '../lib/plan.svelte';
  import Progress from '../lib/Progress.svelte';
  import Route from '../lib/Route.svelte';
  import SessionCard from '../lib/SessionCard.svelte';
  import { app } from '../lib/state.svelte';

  let goal = $state<Goal | null>(null);
  api.goal().then((g) => (goal = g));
  planStore.load();
  let weekSums = $state<WeekSummary[]>([]);
  planApi.week().then((w) => (weekSums = w));

  const today = todayIso();
  const iso = (x: Date) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;

  // Einheiten bestätigter Blöcke, die das gewählte Profil betreffen
  const sessions = $derived(
    (planStore.data?.blocks ?? [])
      .filter((b) => b.status === 'active')
      .flatMap((b) => b.sessions)
      .filter((x) => x.athlete_id === null || x.athlete_id === app.profile?.id),
  );

  // Startnummer: die heutige Einheit, sonst die nächste
  const featured = $derived.by((): { session: PlannedSession; label: string } | null => {
    const todays = sessions.find((x) => x.date === today);
    if (todays) return { session: todays, label: 'Heute' };
    const next = sessions.find((x) => x.date > today);
    if (!next) return null;
    const day = new Date(`${next.date}T00:00:00`).toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' });
    return { session: next, label: `Heute Ruhetag, nächster Lauf ${day}` };
  });

  const weekDates = $derived.by(() => {
    const d = new Date(`${today}T00:00:00`);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return Array.from({ length: 7 }, (_, i) => {
      const x = new Date(d);
      x.setDate(d.getDate() + i);
      return iso(x);
    });
  });
  const week = $derived(sessions.filter((x) => weekDates[0] <= x.date && x.date <= weekDates[6]));
  const dayLetter = (isoDay: string) => new Date(`${isoDay}T00:00:00`).toLocaleDateString('de-DE', { weekday: 'narrow' });
  const km = (v: number) => v.toLocaleString('de-DE', { maximumFractionDigits: 1 });
</script>

{#if planStore.draft}
  <a class="notice" href="#/plan">
    Block {planStore.draft.idx + 1} „{planStore.draft.name}“ ist geplant und wartet auf eure Bestätigung.
  </a>
{/if}

{#if featured}
  <Bib session={featured.session} label={featured.label} />
{:else if planStore.data && !planStore.data.macro}
  <section class="block empty">
    <h2>Noch kein Trainingsplan</h2>
    <p class="muted">Tragt eure Trainingstage ein und lasst den Plan im Bereich Plan erstellen.</p>
    <a class="cta" href="#/plan">Plan erstellen</a>
  </section>
{/if}

{#if week.length}
  <section class="block">
    <h2>Diese Woche</h2>
    <ol class="strip" aria-label="Wochentage">
      {#each weekDates as day (day)}
        {@const x = week.find((s) => s.date === day)}
        <li class:today={day === today} class:rest={!x}>
          <span class="l">{dayLetter(day)}</span>
          <span class="figure n">{x?.distance_km ? km(x.distance_km) : x?.duration_min ? `${x.duration_min}′` : '–'}</span>
          {#if x}
            <span class="dots">
              {#each x.targets as t (t.athlete_id)}
                {@const i = app.athletes.findIndex((a) => a.id === t.athlete_id)}
                <i class={t.result.status} style="--c: var(--series-{i + 1})"></i>
              {/each}
            </span>
          {/if}
        </li>
      {/each}
    </ol>

    <div class="panel">
      {#each week as x (x.id)}<SessionCard session={x} />{/each}
    </div>

    {#if weekSums.length}
      <ul class="volume">
        {#each weekSums as w (w.athlete_id)}
          {@const i = app.athletes.findIndex((a) => a.id === w.athlete_id)}
          {@const share = w.planned_km ? Math.min(w.run_km / w.planned_km, 1) : 0}
          <li>
            <span class="who">{app.athletes[i]?.name}</span>
            <span class="bar" role="img" aria-label="{km(w.run_km)} von {km(w.planned_km)} km">
              <span style="width: {share * 100}%; background: var(--series-{i + 1})"></span>
            </span>
            <span class="num">{km(w.run_km)} von {km(w.planned_km)} km</span>
            {#if w.extra_km || w.other_hours}
              <span class="extra muted">
                {#if w.extra_km}{km(w.extra_km)} km ungeplant{/if}{#if w.extra_km && w.other_hours}, {/if}{#if w.other_hours}{km(w.other_hours)} h andere Sportarten{/if}
              </span>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
  </section>
{/if}

{#if planStore.data?.macro}
  <Route blocks={planStore.data.blocks} {goal} />
{/if}

<Progress />

<style>
  .notice {
    display: block;
    margin-bottom: 16px;
    padding: 10px 14px;
    border-radius: var(--r-md);
    border: 2px solid var(--warn);
    color: var(--text);
    text-decoration: none;
    font-size: var(--t-sm);
    font-weight: 500;
  }
  .empty .cta {
    display: inline-block;
    margin-top: 6px;
    padding: 10px 16px;
    border-radius: var(--r-md);
    background: var(--accent);
    color: var(--on-accent);
    text-decoration: none;
    font-weight: 600;
  }

  .strip {
    list-style: none;
    margin: 0 0 12px;
    padding: 0;
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
  }
  .strip li {
    display: grid;
    justify-items: center;
    gap: 4px;
    padding: 8px 0 9px;
    border-radius: var(--r-md);
    background: var(--surface);
  }
  .strip li.rest { background: transparent; }
  .strip li.today { background: var(--surface); box-shadow: inset 0 -4px 0 var(--bib); }
  .strip .l { font-size: var(--t-xs); color: var(--muted); }
  .strip .n { font-size: var(--t-md); }
  .strip .rest .n { color: var(--faint); }
  .dots { display: flex; gap: 3px; height: 7px; }
  .dots i { width: 7px; height: 7px; border-radius: 2px; border: 1.5px solid var(--c); }
  .dots i.done { background: var(--c); }
  .dots i.partial { background: linear-gradient(to top, var(--c) 50%, transparent 50%); }
  .dots i.missed { border-color: var(--bad); background: var(--bad); }
  .dots i.skipped { border-color: var(--faint); }

  .volume { list-style: none; padding: 0; margin: 14px 0 0; display: grid; gap: 8px; font-size: var(--t-sm); }
  .volume li { display: grid; grid-template-columns: 5.5em 1fr auto; gap: 4px 12px; align-items: center; }
  .volume .who { font-weight: 600; }
  .bar { height: 6px; border-radius: 3px; background: var(--surface); overflow: hidden; }
  .bar span { display: block; height: 100%; border-radius: 3px; }
  .extra { grid-column: 2 / -1; font-size: var(--t-xs); }
</style>
