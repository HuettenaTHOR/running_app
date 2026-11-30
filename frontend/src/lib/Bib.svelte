<script lang="ts">
  import type { PlannedSession } from './api';
  import { KIND_LABELS, paceText } from './format';
  import PersonMark from './PersonMark.svelte';
  import { app } from './state.svelte';

  let { session, label }: { session: PlannedSession; label: string } = $props();

  const mine = $derived(session.targets.find((t) => t.athlete_id === app.profile?.id));

  // Die große Zahl: Distanz, sonst Dauer
  const figure = $derived(
    session.distance_km
      ? { value: session.distance_km.toLocaleString('de-DE', { maximumFractionDigits: 1 }), unit: 'km' }
      : session.duration_min
        ? { value: String(session.duration_min), unit: 'min' }
        : { value: KIND_LABELS[session.kind] ?? session.title, unit: '' },
  );

  const hr = $derived.by(() => {
    if (!mine || (!mine.hr_min && !mine.hr_max)) return null;
    if (mine.hr_min && mine.hr_max) return `${mine.hr_min}–${mine.hr_max}`;
    return mine.hr_max ? `bis ${mine.hr_max}` : `ab ${mine.hr_min}`;
  });
  const pace = $derived.by(() => {
    if (!mine?.pace_fast_s_km && !mine?.pace_slow_s_km) return null;
    const f = mine.pace_fast_s_km ?? mine.pace_slow_s_km!;
    const s = mine.pace_slow_s_km ?? mine.pace_fast_s_km!;
    return f === s ? paceText(f) : `${paceText(f)}–${paceText(s)}`;
  });
  const solo = $derived(session.athlete_id === null ? null : app.athletes.find((a) => a.id === session.athlete_id)?.name);
</script>

<article class="bib" aria-label="{label}: {session.title}">
  <span class="pin tl"></span><span class="pin tr"></span><span class="pin bl"></span><span class="pin br"></span>

  <header>{label}</header>

  <div class="figure-row">
    <span class="figure big">{figure.value}</span>
    {#if figure.unit}<span class="unit">{figure.unit}</span>{/if}
  </div>

  <h2 class="title">{session.title}{#if solo}<small> nur {solo}</small>{/if}</h2>

  {#if session.hr_zone || pace}
    <dl class="targets">
      {#if session.hr_zone}
        <div>
          <dt>Zone</dt>
          <dd><i class="z" style="background: var(--z{session.hr_zone})"></i>Z{session.hr_zone}</dd>
        </div>
      {/if}
      {#if hr}
        <div><dt>Puls</dt><dd class="num">{hr}</dd></div>
      {/if}
      {#if pace}
        <div><dt>Pace /km</dt><dd class="num">{pace}</dd></div>
      {/if}
      {#if session.distance_km && session.duration_min}
        <div><dt>Dauer</dt><dd class="num">{session.duration_min} min</dd></div>
      {/if}
      <div class="marks">
        {#each session.targets as t (t.athlete_id)}
          {@const i = app.athletes.findIndex((a) => a.id === t.athlete_id)}
          <PersonMark status={t.result.status} color="var(--series-{i + 1})" name={app.athletes[i]?.name ?? ''} />
        {/each}
      </div>
    </dl>
  {/if}
  {#if mine?.note}<p class="note">{mine.note}</p>{/if}
</article>

<style>
  .bib {
    position: relative;
    background: var(--bib);
    color: var(--bib-ink);
    border-radius: var(--r-md);
    padding: 18px 26px 20px;
    margin-bottom: 28px;
  }
  /* Löcher der Sicherheitsnadeln */
  .pin {
    position: absolute;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--bg);
    box-shadow: inset 0 1px 1px rgb(0 0 0 / 0.25);
  }
  .tl { top: 10px; left: 10px; }
  .tr { top: 10px; right: 10px; }
  .bl { bottom: 10px; left: 10px; }
  .br { bottom: 10px; right: 10px; }

  header { font-size: var(--t-sm); font-weight: 600; }
  .marks { display: flex; gap: 5px; margin-left: auto; align-self: end; padding-bottom: 6px; }

  .figure-row { display: flex; align-items: baseline; gap: 8px; margin: 6px 0 4px; }
  .big { font-size: clamp(5rem, 26vw, 7.5rem); letter-spacing: -0.01em; }
  .unit { font-family: var(--font-display); font-weight: 600; font-size: var(--t-xl); }

  .title { font-size: var(--t-lg); margin: 0 0 12px; }
  .title small { font-family: var(--font-text); font-size: var(--t-sm); font-weight: 500; margin-left: 8px; }

  .targets {
    display: flex;
    flex-wrap: wrap;
    gap: 10px 22px;
    margin: 0;
    padding-top: 10px;
    border-top: 2px solid var(--bib-ink);
  }
  .targets dt { font-size: var(--t-xs); opacity: 0.75; }
  .targets dd { margin: 0; font-weight: 700; font-size: var(--t-md); display: flex; align-items: center; gap: 6px; }
  .z { width: 10px; height: 10px; border-radius: 2px; display: inline-block; outline: 1px solid rgb(0 0 0 / 0.25); }
  .note { margin: 10px 0 0; font-size: var(--t-sm); }
</style>
