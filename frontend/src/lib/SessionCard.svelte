<script lang="ts">
  import { plan as planApi, type Candidate, type PlannedSession, type Target } from './api';
  import { formatDuration, formatShortDate, KIND_LABELS, paceText, todayIso } from './format';
  import { planStore } from './plan.svelte';
  import ResultBadge from './ResultBadge.svelte';
  import { app } from './state.svelte';

  let { session, showDate = true }: { session: PlannedSession; showDate?: boolean } = $props();

  const mine = $derived(session.targets.find((t) => t.athlete_id === app.profile?.id));
  const others = $derived(session.targets.filter((t) => t.athlete_id !== app.profile?.id));
  const soloName = $derived(
    session.athlete_id === null ? null : app.athletes.find((a) => a.id === session.athlete_id)?.name,
  );
  const isPastOrToday = $derived(session.date <= todayIso());
  const nameOf = (id: number) => app.athletes.find((a) => a.id === id)?.name ?? '';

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

  function targetLine(t: Target) {
    const parts = [hrText(t.hr_min, t.hr_max)];
    if (t.pace_fast_s_km && t.pace_slow_s_km) {
      parts.push(`${paceText(t.pace_fast_s_km)}–${paceText(t.pace_slow_s_km)} /km`);
    } else if (t.pace_fast_s_km || t.pace_slow_s_km) {
      parts.push(`${paceText((t.pace_fast_s_km ?? t.pace_slow_s_km)!)} /km`);
    }
    return parts.filter(Boolean).join(' · ') || null;
  }

  function actualLine(t: Target) {
    const r = t.result;
    if (!r.distance_km || !r.moving_time_s) return null;
    const parts = [
      `${r.distance_km.toLocaleString('de-DE')} km`,
      formatDuration(r.moving_time_s),
      `${paceText(r.moving_time_s / r.distance_km)} /km`,
    ];
    if (r.average_hr) parts.push(`Ø ${Math.round(r.average_hr)} bpm`);
    return parts.join(' · ');
  }

  function stepText(st: PlannedSession['steps'][number]) {
    return [st.distance_km ? `${st.distance_km.toLocaleString('de-DE')} km` : null, st.duration_min ? `${st.duration_min} min` : null]
      .filter(Boolean)
      .join(' / ');
  }

  // Verschieben innerhalb des Blocks
  const block = $derived(planStore.data?.blocks.find((b) => b.sessions.some((x) => x.id === session.id)));
  let moving = $state(false);
  let moveError = $state<string | null>(null);

  async function moveTo(date: string) {
    if (!date || date === session.date) return;
    moveError = null;
    try {
      await act(() => planApi.moveSession(session.id, date));
      moving = false;
    } catch (e) {
      moveError = (e as Error).message;
    }
  }

  // Manuelle Korrektur
  let candidates = $state<Candidate[] | null>(null);
  let busy = $state(false);

  async function act(fn: () => Promise<unknown>) {
    busy = true;
    try {
      await fn();
      candidates = null;
      await planStore.load();
    } finally {
      busy = false;
    }
  }

  async function loadCandidates() {
    candidates = await planApi.candidates(session.id, mine!.athlete_id);
  }

  function candidateLabel(c: Candidate) {
    const d = new Date(c.start_date_local);
    return `${d.toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit' })} ${d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} · ${c.distance_km.toLocaleString('de-DE')} km · ${c.name}`;
  }
</script>

<details class="session" class:test={session.is_test || session.kind === 'race'} class:foreign={soloName && !mine}>
  <summary>
    {#if showDate}<span class="date num">{formatShortDate(session.date)}</span>{/if}
    <span class="title">
      {session.title}
      {#if soloName}<span class="tag">Solo {soloName}</span>{/if}
    </span>
    <span class="meta num">
      {#if mine && mine.result.status !== 'planned'}
        <ResultBadge status={mine.result.status} />
      {:else}
        {#if session.hr_zone}<i class="zone" style="background: var(--z{session.hr_zone})">Z{session.hr_zone}</i>{/if}
        {volume}
      {/if}
    </span>
  </summary>
  <div class="body">
    <p class="muted kind">
      {KIND_LABELS[session.kind] ?? session.kind}
      {#if mine && mine.result.status !== 'planned'}· Soll {volume}{/if}
    </p>
    {#if session.description}<p>{session.description}</p>{/if}
    {#if mine && targetLine(mine)}<p class="target num">{app.profile?.name}: {targetLine(mine)}</p>{/if}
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

    {#if block}
      <div class="move">
        {#if moving}
          <label class="row">
            <span class="muted small">Neuer Tag</span>
            <input
              type="date"
              value={session.date}
              min={block.start_date}
              max={block.end_date}
              onchange={(e) => moveTo(e.currentTarget.value)}
            />
            <button onclick={() => (moving = false)}>Abbrechen</button>
          </label>
        {:else}
          <button class="link" onclick={() => (moving = true)}>Verschieben</button>
        {/if}
        {#if moveError}<p class="status err">{moveError}</p>{/if}
      </div>
    {/if}

    {#if isPastOrToday && mine}
      <div class="ist">
        <h4>Ist {app.profile?.name}</h4>
        {#if actualLine(mine)}<p class="num">{actualLine(mine)}</p>{/if}
        {#if mine.result.volume_pct !== null || mine.result.quality_pct !== null}
          <p class="num muted">
            {#if mine.result.volume_pct !== null}Umfang {mine.result.volume_pct} %{/if}
            {#if mine.result.quality_pct !== null}· {mine.result.quality_label} {mine.result.quality_pct} %{/if}
          </p>
        {/if}
        {#if mine.result.status === 'missed'}<p class="muted">Kein passender Lauf gefunden.</p>{/if}
        {#if mine.result.manual}<p class="muted small">Manuell gesetzt.</p>{/if}

        <div class="row actions">
          {#if mine.result.status !== 'skipped'}
            <button disabled={busy} onclick={() => act(() => planApi.setResult(session.id, mine!.athlete_id, { skipped: true }))}>
              Ausgelassen
            </button>
          {/if}
          <button disabled={busy} onclick={loadCandidates}>Lauf zuordnen</button>
          {#if mine.result.manual}
            <button disabled={busy} onclick={() => act(() => planApi.resetResult(session.id, mine!.athlete_id))}>Automatisch</button>
          {/if}
        </div>
        {#if candidates}
          {#if candidates.length}
            <ul class="cands">
              {#each candidates as c (c.id)}
                <li>
                  <button
                    disabled={busy || c.id === mine.result.activity_id}
                    onclick={() => act(() => planApi.setResult(session.id, mine!.athlete_id, { activity_id: c.id }))}
                  >
                    {candidateLabel(c)}
                  </button>
                </li>
              {/each}
            </ul>
          {:else}
            <p class="muted small">Keine Läufe ±3 Tage um den Termin.</p>
          {/if}
        {/if}
      </div>
      {#each others as o (o.athlete_id)}
        {#if o.result.status !== 'planned'}
          <p class="other num"><ResultBadge status={o.result.status} label={nameOf(o.athlete_id)} /> {actualLine(o) ?? ''}</p>
        {/if}
      {/each}
    {/if}
  </div>
</details>

<style>
  .session { border-top: 1px solid var(--line); }
  summary {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 8px;
    align-items: baseline;
    padding: 8px 0;
    cursor: pointer;
    list-style: none;
  }
  summary::-webkit-details-marker { display: none; }
  .date { font-size: 0.85rem; color: var(--muted); width: 5.2em; }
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
  .ist { margin-top: 10px; padding-top: 8px; border-top: 1px dashed var(--line); }
  h4 { margin: 0 0 4px; font-size: 0.8rem; color: var(--muted); font-weight: 500; }
  .actions { margin-top: 8px; flex-wrap: wrap; }
  .actions button { font-size: 0.82rem; padding: 5px 9px; }
  .cands { list-style: none; padding: 0; margin: 8px 0 0; display: grid; gap: 4px; }
  .cands button { width: 100%; text-align: left; font-size: 0.82rem; }
  .small { font-size: 0.8rem; }
  .other { margin-top: 8px; font-size: 0.85rem; color: var(--muted); }
  .move { margin-top: 8px; }
  .move input { padding: 4px 6px; }
  .move button { font-size: 0.82rem; padding: 4px 9px; }
  button.link { border: none; background: none; padding: 0; color: var(--accent); text-decoration: underline; }
</style>
