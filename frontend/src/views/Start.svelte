<script lang="ts">
  import { api, type Goal } from '../lib/api';
  import { daysUntil, formatDate, formatDuration, formatKm, formatPace } from '../lib/format';

  let goal = $state<Goal | null | undefined>(undefined);
  api.goal().then((g) => (goal = g));

  const days = $derived(goal ? daysUntil(goal.race_date) : 0);
</script>

<section class="block">
  <h2>Heute</h2>
  <p class="muted">Noch kein Trainingsplan vorhanden.</p>
</section>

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
</style>
