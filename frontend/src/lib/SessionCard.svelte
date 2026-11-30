<script lang="ts">
  import { plan as planApi, type Candidate, type PlannedSession, type Target } from './api';
  import { formatDuration, KIND_LABELS, paceText, todayIso } from './format';
  import PersonMark from './PersonMark.svelte';
  import { planStore } from './plan.svelte';
  import { app } from './state.svelte';

  let { session, showDate = true }: { session: PlannedSession; showDate?: boolean } = $props();

  const mine = $derived(session.targets.find((t) => t.athlete_id === app.profile?.id));
  const others = $derived(session.targets.filter((t) => t.athlete_id !== app.profile?.id));
  const soloName = $derived(
    session.athlete_id === null ? null : app.athletes.find((a) => a.id === session.athlete_id)?.name,
  );
  const today = todayIso();
  const isToday = $derived(session.date === today);
  const isPastOrToday = $derived(session.date <= today);
  const indexOf = (id: number) => app.athletes.findIndex((a) => a.id === id);
  const nameOf = (id: number) => app.athletes.find((a) => a.id === id)?.name ?? '';

  const d = $derived(new Date(`${session.date}T00:00:00`));
  const weekday = $derived(d.toLocaleDateString('de-DE', { weekday: 'short' }).replace('.', ''));
  const km = (v: number) => v.toLocaleString('de-DE', { maximumFractionDigits: 1 });

  function hrText(t: Target) {
    if (t.hr_min && t.hr_max) return `${t.hr_min}–${t.hr_max}`;
    if (t.hr_max) return `bis ${t.hr_max}`;
    if (t.hr_min) return `ab ${t.hr_min}`;
    return null;
  }
  function paceRange(t: Target) {
    if (!t.pace_fast_s_km && !t.pace_slow_s_km) return null;
    const f = t.pace_fast_s_km ?? t.pace_slow_s_km!;
    const s = t.pace_slow_s_km ?? t.pace_fast_s_km!;
    return f === s ? paceText(f) : `${paceText(f)}–${paceText(s)}`;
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

  function candidateDay(c: Candidate) {
    const x = new Date(c.start_date_local);
    return `${x.toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit' })}, ${x.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}`;
  }

  const STATUS_TEXT = { planned: 'Geplant', done: 'Erfüllt', partial: 'Teilweise', missed: 'Verpasst', skipped: 'Ausgelassen' };
</script>

<details class="session" class:today={isToday} class:key={session.is_test || session.kind === 'race'} class:foreign={soloName && !mine}>
  <summary>
    {#if showDate}
      <span class="date">
        <span class="wd">{weekday}</span>
        <span class="figure dn">{d.getDate()}</span>
      </span>
    {/if}
    <span class="what">
      <span class="title">{session.title}</span>
      <span class="sub">
        {#if session.hr_zone}<i class="zone" style="background: var(--z{session.hr_zone})"></i>Z{session.hr_zone}{/if}
        <span>{KIND_LABELS[session.kind] ?? session.kind}</span>
        {#if soloName}<span>nur {soloName}</span>{/if}
      </span>
    </span>
    <span class="right">
      <span class="vol">
        {#if session.distance_km}<span class="figure">{km(session.distance_km)}</span><small>km</small>
        {:else if session.duration_min}<span class="figure">{session.duration_min}</span><small>min</small>{/if}
      </span>
      <span class="marks">
        {#each session.targets as t (t.athlete_id)}
          <PersonMark status={t.result.status} color="var(--series-{indexOf(t.athlete_id) + 1})" name={nameOf(t.athlete_id)} />
        {/each}
      </span>
    </span>
  </summary>

  <div class="body">
    {#if session.description}<p>{session.description}</p>{/if}

    {#if mine && (hrText(mine) || paceRange(mine) || (session.distance_km && session.duration_min))}
      <dl class="facts">
        {#if hrText(mine)}<div><dt>Puls {app.profile?.name}</dt><dd class="num">{hrText(mine)}</dd></div>{/if}
        {#if paceRange(mine)}<div><dt>Pace /km</dt><dd class="num">{paceRange(mine)}</dd></div>{/if}
        {#if session.distance_km && session.duration_min}<div><dt>Dauer</dt><dd class="num">{session.duration_min} min</dd></div>{/if}
      </dl>
    {/if}
    {#if mine?.note}<p class="muted">{mine.note}</p>{/if}

    {#if session.steps.length > 1}
      <ol class="steps">
        {#each session.steps as st, i (i)}
          <li>
            <span>{#if st.hr_zone}<i class="zone" style="background: var(--z{st.hr_zone})"></i>{/if}{st.label}</span>
            <span class="num muted">
              {#if st.distance_km}{km(st.distance_km)} km{/if}
              {#if st.distance_km && st.duration_min}/{/if}
              {#if st.duration_min}{st.duration_min} min{/if}
            </span>
          </li>
        {/each}
      </ol>
    {/if}

    {#if isPastOrToday && mine && mine.result.status !== 'planned'}
      <div class="ist">
        <h4>{STATUS_TEXT[mine.result.status]}{mine.result.manual ? ', von Hand gesetzt' : ''}</h4>
        {#if mine.result.distance_km && mine.result.moving_time_s}
          <dl class="facts">
            <div><dt>Gelaufen</dt><dd class="num">{km(mine.result.distance_km)} km</dd></div>
            <div><dt>Zeit</dt><dd class="num">{formatDuration(mine.result.moving_time_s)}</dd></div>
            <div><dt>Pace /km</dt><dd class="num">{paceText(mine.result.moving_time_s / mine.result.distance_km)}</dd></div>
            {#if mine.result.average_hr}<div><dt>Ø Puls</dt><dd class="num">{Math.round(mine.result.average_hr)}</dd></div>{/if}
            {#if mine.result.volume_pct !== null}<div><dt>Umfang</dt><dd class="num">{mine.result.volume_pct} %</dd></div>{/if}
            {#if mine.result.quality_pct !== null}<div><dt>{mine.result.quality_label}</dt><dd class="num">{mine.result.quality_pct} %</dd></div>{/if}
          </dl>
        {:else if mine.result.status === 'missed'}
          <p class="muted">Kein Lauf an diesem Tag gefunden.</p>
        {/if}
      </div>
    {/if}

    {#each others as o (o.athlete_id)}
      {#if o.result.status !== 'planned'}
        <p class="other">
          <PersonMark status={o.result.status} color="var(--series-{indexOf(o.athlete_id) + 1})" name={nameOf(o.athlete_id)} />
          {nameOf(o.athlete_id)}: {STATUS_TEXT[o.result.status].toLowerCase()}{#if o.result.distance_km}, {km(o.result.distance_km)} km{/if}
        </p>
      {/if}
    {/each}

    <div class="actions">
      {#if block && !moving}<button class="link" onclick={() => (moving = true)}>Verschieben</button>{/if}
      {#if isPastOrToday && mine}
        <button class="link" disabled={busy} onclick={loadCandidates}>Lauf zuordnen</button>
        {#if mine.result.status !== 'skipped'}
          <button class="link" disabled={busy} onclick={() => act(() => planApi.setResult(session.id, mine!.athlete_id, { skipped: true }))}>
            Als ausgelassen markieren
          </button>
        {/if}
        {#if mine.result.manual}
          <button class="link" disabled={busy} onclick={() => act(() => planApi.resetResult(session.id, mine!.athlete_id))}>
            Automatisch zuordnen
          </button>
        {/if}
      {/if}
    </div>

    {#if moving && block}
      <label class="move">
        <span>Neuer Tag</span>
        <input type="date" value={session.date} min={block.start_date} max={block.end_date} onchange={(e) => moveTo(e.currentTarget.value)} />
        <button onclick={() => (moving = false)}>Abbrechen</button>
      </label>
    {/if}
    {#if moveError}<p class="status err">{moveError}</p>{/if}

    {#if candidates}
      {#if candidates.length}
        <ul class="cands">
          {#each candidates as c (c.id)}
            <li>
              <button
                disabled={busy || c.id === mine?.result.activity_id}
                onclick={() => act(() => planApi.setResult(session.id, mine!.athlete_id, { activity_id: c.id }))}
              >
                <span class="num">{candidateDay(c)}</span>
                <span class="num">{km(c.distance_km)} km</span>
                <span class="muted">{c.name}</span>
              </button>
            </li>
          {/each}
        </ul>
      {:else}
        <p class="muted small">Keine Läufe drei Tage vor oder nach dem Termin.</p>
      {/if}
    {/if}
  </div>
</details>

<style>
  .session { border-bottom: 1px solid var(--line); }
  .session:last-child { border-bottom: none; }
  summary {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 12px;
    align-items: center;
    padding: 12px 0;
    cursor: pointer;
    list-style: none;
  }
  summary::-webkit-details-marker { display: none; }
  .foreign summary { opacity: 0.55; }

  .date { display: grid; justify-items: center; width: 2.4rem; line-height: 1; }
  .wd { font-size: var(--t-xs); color: var(--muted); }
  .dn { font-size: var(--t-xl); }
  .today .date { color: var(--text); }
  .today .dn { box-shadow: inset 0 -5px 0 var(--bib); }

  .what { display: grid; gap: 2px; min-width: 0; }
  .title { font-weight: 600; overflow: hidden; text-overflow: ellipsis; }
  .key .title { font-weight: 700; }
  .sub { display: flex; gap: 10px; align-items: center; font-size: var(--t-xs); color: var(--muted); flex-wrap: wrap; }
  .zone { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }

  .right { display: grid; justify-items: end; gap: 5px; }
  .vol .figure { font-size: var(--t-lg); }
  .vol small { font-size: var(--t-xs); color: var(--muted); margin-left: 2px; }
  .marks { display: flex; gap: 4px; }

  .body { padding: 0 0 14px calc(2.4rem + 12px); font-size: var(--t-sm); }
  .body p { margin: 0 0 8px; }
  .facts { display: flex; flex-wrap: wrap; gap: 8px 22px; margin: 0 0 10px; }
  .facts dt { font-size: var(--t-xs); color: var(--muted); }
  .facts dd { margin: 0; font-weight: 600; font-size: var(--t-base); }
  .steps { margin: 0 0 10px; padding-left: 18px; display: grid; gap: 3px; }
  .steps li { padding-left: 2px; }
  .steps li > span + span { margin-left: 8px; }
  .ist { border-top: 1px solid var(--line); padding-top: 10px; margin-top: 4px; }
  h4 { margin: 0 0 6px; font-size: var(--t-sm); }
  .other { display: flex; gap: 8px; align-items: center; color: var(--muted); }

  .actions { display: flex; flex-wrap: wrap; gap: 4px 18px; margin-top: 6px; }
  button.link {
    border: none;
    padding: 4px 0;
    background: none;
    color: var(--text);
    text-decoration: underline;
    text-underline-offset: 3px;
    text-decoration-color: var(--faint);
    font-size: var(--t-sm);
  }
  .move { display: flex; gap: 8px; align-items: center; margin-top: 10px; color: var(--muted); }
  .move input { padding: 6px 8px; }
  .move button { padding: 6px 10px; font-size: var(--t-sm); }
  .cands { list-style: none; padding: 0; margin: 10px 0 0; display: grid; gap: 6px; }
  .cands button { width: 100%; display: grid; grid-template-columns: auto auto 1fr; gap: 12px; text-align: left; font-size: var(--t-sm); }
  .cands .muted { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .small { font-size: var(--t-xs); }
</style>
