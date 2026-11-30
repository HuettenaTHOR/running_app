<script lang="ts">
  import type { PlannedSession } from './api';
  import { formatShortDate, KIND_LABELS, paceText } from './format';
  import { app } from './state.svelte';

  let { session, showDate = true }: { session: PlannedSession; showDate?: boolean } = $props();

  const mine = $derived(session.targets.find((t) => t.athlete_id === app.profile?.id));
  const soloName = $derived(
    session.athlete_id === null ? null : app.athletes.find((a) => a.id === session.athlete_id)?.name,
  );

  const volume = $derived(
    [session.distance_km ? `${session.distance_km.toLocaleString('de-DE')} km` : null, session.duration_min ? `${session.duration_min} min` : null]
      .filter(Boolean)
      .join(' · '),
  );

  function hrText(min: number | null, max: number | null) {
    if (min && max) return `HF ${min}–${max}`;
    if (max) return `HF ≤ ${max}`;
    if (min) return `HF ≥ ${min}`;
    return null;
  }

  const targetLine = $derived.by(() => {
    if (!mine) return null;
    const parts = [hrText(mine.hr_min, mine.hr_max)];
    if (mine.pace_fast_s_km && mine.pace_slow_s_km) {
      parts.push(`${paceText(mine.pace_fast_s_km)}–${paceText(mine.pace_slow_s_km)} /km`);
    } else if (mine.pace_fast_s_km || mine.pace_slow_s_km) {
      parts.push(`${paceText((mine.pace_fast_s_km ?? mine.pace_slow_s_km)!)} /km`);
    }
    return parts.filter(Boolean).join(' · ') || null;
  });

  function stepText(st: PlannedSession['steps'][number]) {
    const v = [st.distance_km ? `${st.distance_km.toLocaleString('de-DE')} km` : null, st.duration_min ? `${st.duration_min} min` : null]
      .filter(Boolean)
      .join(' / ');
    return v;
  }
</script>

<details class="session" class:test={session.is_test || session.kind === 'race'} class:foreign={soloName && !mine}>
  <summary>
    {#if showDate}<span class="date num">{formatShortDate(session.date)}</span>{/if}
    <span class="time num muted">{session.time}</span>
    <span class="title">
      {session.title}
      {#if soloName}<span class="tag">Solo {soloName}</span>{/if}
    </span>
    <span class="meta num">
      {#if session.hr_zone}<i class="zone" style="background: var(--z{session.hr_zone})">Z{session.hr_zone}</i>{/if}
      {volume}
    </span>
  </summary>
  <div class="body">
    <p class="muted kind">{KIND_LABELS[session.kind] ?? session.kind}</p>
    {#if session.description}<p>{session.description}</p>{/if}
    {#if targetLine}<p class="target num">{app.profile?.name}: {targetLine}</p>{/if}
    {#if mine?.note}<p class="muted">{mine.note}</p>{/if}
    {#if session.steps.length > 1}
      <ol class="steps">
        {#each session.steps as st, i (i)}
          <li>
            {#if st.hr_zone}<i class="zone" style="background: var(--z{st.hr_zone})">Z{st.hr_zone}</i>{/if}
            <span>{st.label}</span>
            <span class="num muted">{stepText(st)}</span>
          </li>
        {/each}
      </ol>
    {/if}
  </div>
</details>

<style>
  .session { border-top: 1px solid var(--line); }
  summary {
    display: grid;
    grid-template-columns: auto auto 1fr auto;
    gap: 8px;
    align-items: baseline;
    padding: 8px 0;
    cursor: pointer;
    list-style: none;
  }
  summary::-webkit-details-marker { display: none; }
  .date { font-size: 0.85rem; color: var(--muted); width: 5.2em; }
  .time { font-size: 0.8rem; }
  .title { min-width: 0; }
  .test .title { font-weight: 600; }
  .foreign { opacity: 0.6; }
  .tag {
    font-size: 0.72rem;
    color: var(--muted);
    border: 1px solid var(--line);
    border-radius: 3px;
    padding: 0 4px;
    margin-left: 4px;
    white-space: nowrap;
  }
  .meta { font-size: 0.82rem; color: var(--muted); white-space: nowrap; }
  .zone {
    font-style: normal;
    font-size: 0.7rem;
    font-weight: 600;
    color: #fff;
    border-radius: 3px;
    padding: 1px 4px;
    margin-right: 4px;
  }
  .body { padding: 0 0 10px; font-size: 0.9rem; }
  .body p { margin: 4px 0; }
  .kind { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; }
  .target { font-weight: 600; }
  .steps { margin: 6px 0 0; padding-left: 20px; }
  .steps li { margin: 2px 0; }
  .steps li span + span { margin-left: 6px; }
</style>
