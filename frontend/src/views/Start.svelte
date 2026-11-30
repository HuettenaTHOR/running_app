<script lang="ts">
  import { api, type Goal } from '../lib/api';
  import { daysUntil, formatDate, formatDuration, formatKm, formatPace, todayIso } from '../lib/format';
  import { planStore } from '../lib/plan.svelte';
  import SessionCard from '../lib/SessionCard.svelte';
  import { app } from '../lib/state.svelte';

  let goal = $state<Goal | null | undefined>(undefined);
  api.goal().then((g) => (goal = g));
  planStore.load();

  const days = $derived(goal ? daysUntil(goal.race_date) : 0);
  const today = todayIso();

  // Einheiten aus bestätigten Blöcken, die das gewählte Profil betreffen
  const sessions = $derived(
    (planStore.data?.blocks ?? [])
      .filter((b) => b.status === 'active')
      .flatMap((b) => b.sessions)
      .filter((x) => x.athlete_id === null || x.athlete_id === app.profile?.id),
  );
  const todays = $derived(sessions.filter((x) => x.date === today));

  const weekDates = $derived.by(() => {
    const d = new Date(`${today}T00:00:00`);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return Array.from({ length: 7 }, (_, i) => {
      const x = new Date(d);
      x.setDate(d.getDate() + i);
      return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
    });
  });
  const week = $derived(sessions.filter((x) => weekDates[0] <= x.date && x.date <= weekDates[6]));
  const block = $derived(planStore.current);
</script>

{#if planStore.draft}
  <section class="block banner">
    Block {planStore.draft.idx + 1} „{planStore.draft.name}“ wartet auf Bestätigung.
    <a href="#/plan">Zum Plan</a>
  </section>
{/if}

<section class="block">
  <h2>Heute</h2>
  {#if todays.length}
    {#each todays as x (x.id)}<SessionCard session={x} showDate={false} />{/each}
  {:else if planStore.data?.macro}
    <p class="muted">Kein Training geplant.</p>
  {:else}
    <p class="muted">Noch kein Trainingsplan. <a href="#/plan">Plan erstellen</a></p>
  {/if}
</section>

{#if week.length}
  <section class="block">
    <h2>Diese Woche</h2>
    {#each week as x (x.id)}<SessionCard session={x} />{/each}
  </section>
{/if}

{#if block}
  <section class="block">
    <h2>Block {block.idx + 1} von {planStore.data?.blocks.length}</h2>
    <h3 class="goal">{block.name}</h3>
    <p class="muted focus">{block.focus}</p>
  </section>
{/if}

<section class="block">
  <h2>Ziel</h2>
  {#if goal === undefined}
    <p class="muted">Lädt …</p>
  {:else if goal === null}
    <p class="muted">Kein Ziel gesetzt. <a href="#/einstellungen">Ziel festlegen</a></p>
  {:else}
    <h3 class="goal">{goal.name}</h3>
    <dl class="kv">
      <dt>Datum</dt>
      <dd>{formatDate(goal.race_date)}</dd>
      <dt>Distanz</dt>
      <dd>{formatKm(goal.distance_m)}</dd>
      <dt>Zielzeit</dt>
      <dd>{formatDuration(goal.target_time_s)}</dd>
      <dt>Zielpace</dt>
      <dd>{formatPace(goal.target_time_s / (goal.distance_m / 1000))}</dd>
      <dt>Verbleibend</dt>
      <dd>{days} Tage · {Math.floor(days / 7)} Wochen</dd>
    </dl>
  {/if}
</section>

<style>
  .goal { font-size: 1rem; margin-bottom: 8px; }
  .focus { margin: 0; font-size: 0.9rem; }
  .banner { border-left: 3px solid var(--warn); }
</style>
