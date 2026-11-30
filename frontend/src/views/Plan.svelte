<script lang="ts">
  import { plan as planApi, type Block, type PlannedSession } from '../lib/api';
  import { formatDateTime, isoWeek, todayIso } from '../lib/format';
  import { planStore } from '../lib/plan.svelte';
  import SessionCard from '../lib/SessionCard.svelte';
  import { app } from '../lib/state.svelte';

  planStore.load();

  const data = $derived(planStore.data);
  const job = $derived(data?.job);
  const today = todayIso();

  let macroFeedback = $state('');
  let blockFeedback = $state<Record<number, string>>({});
  let open = $state<Record<number, boolean>>({});

  // Aktuellen bzw. Entwurfs-Block standardmäßig aufklappen
  $effect(() => {
    const b = planStore.draft ?? planStore.current;
    if (b && open[b.id] === undefined) open[b.id] = true;
  });

  function weeks(b: Block) {
    const out: { label: string; items: PlannedSession[]; km: number }[] = [];
    for (const x of b.sessions) {
      const { week } = isoWeek(new Date(`${x.date}T00:00:00`));
      const label = `Woche ${week}`;
      let w = out.at(-1);
      if (!w || w.label !== label) out.push((w = { label, items: [], km: 0 }));
      w.items.push(x);
      if (x.athlete_id === null) w.km += x.distance_km ?? 0;
    }
    return out;
  }

  const span = (b: Block) => {
    const n = Math.round((new Date(b.end_date).getTime() - new Date(b.start_date).getTime()) / (7 * 86_400_000)) + 1;
    return n === 1 ? '1 Woche' : `${n} Wochen`;
  };
  const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('de-DE', { day: 'numeric', month: 'short' });
  const km = (v: number) => v.toLocaleString('de-DE', { maximumFractionDigits: 1 });

  const STATUS: Record<Block['status'], string> = { planned: 'Noch nicht geplant', draft: 'Entwurf', active: 'Bestätigt' };

  function createMacro() {
    if (data?.macro && !confirm('Bestätigte Blöcke bleiben erhalten, alle folgenden werden neu geplant. Fortfahren?')) return;
    planStore.run(() => planApi.createMacro(macroFeedback.trim() || null));
    macroFeedback = '';
  }

  function generate(b: Block) {
    planStore.run(() => planApi.generateBlock(b.id, blockFeedback[b.id]?.trim() || null));
    blockFeedback[b.id] = '';
  }
</script>

{#if job?.running}
  <p class="job" role="status"><strong>{job.label}</strong> Das dauert etwa ein bis drei Minuten.</p>
{:else if job?.error}
  <p class="job err" role="alert">{job.error}</p>
{/if}
{#if planStore.error}<p class="status err">{planStore.error}</p>{/if}

{#if data && !data.macro}
  <section class="block">
    <h2>Plan erstellen</h2>
    <p>
      Claude teilt die Zeit bis zum Wettkampf in Trainingsblöcke und plant danach den ersten Block im Detail. Grundlage
      sind euer Ziel, eure Trainingstage und die Strava-Daten der letzten sechs Monate.
    </p>
    <label class="field">
      Hinweise für die Planung (optional)
      <textarea bind:value={macroFeedback} placeholder="z. B. Im Januar zwei Wochen Urlaub ohne Laufen"></textarea>
    </label>
    <button class="primary" disabled={job?.running} onclick={createMacro}>Plan erstellen</button>
  </section>
{/if}

{#if data?.macro}
  <details class="strategy">
    <summary>
      <h2>Strategie</h2>
      <span class="muted">{data.macro.summary.split('. ')[0]}.</span>
    </summary>
    <p>{data.macro.summary}</p>
    <p class="muted small">Erstellt am {formatDateTime(data.macro.created_at)}</p>
  </details>

  <ol class="timeline">
    {#each data.blocks as b (b.id)}
      {@const isCurrent = b.start_date <= today && today <= b.end_date}
      {@const mine = b.stats.find((s) => s.athlete_id === app.profile?.id)}
      <li class="blk {b.status}" class:current={isCurrent} class:past={b.end_date < today}>
        <span class="node figure">{b.idx + 1}</span>
        <button class="head" onclick={() => (open[b.id] = !open[b.id])} aria-expanded={!!open[b.id]}>
          <h3>{b.name}</h3>
          <span class="dates num">{day(b.start_date)} bis {day(b.end_date)}, {span(b)}</span>
          <span class="meta">
            <span class="state">{STATUS[b.status]}</span>
            {#if b.weekly_km_start}<span class="num">{b.weekly_km_start} bis {b.weekly_km_end} km pro Woche</span>{/if}
            {#if mine && mine.due > 0}<span class="num">{mine.done} von {mine.due} erfüllt</span>{/if}
          </span>
        </button>

        {#if open[b.id]}
          <div class="detail">
            <p class="focus">{b.focus}</p>
            {#if b.objectives.length}
              <ul class="objectives">
                {#each b.objectives as o, i (i)}<li>{o}</li>{/each}
              </ul>
            {/if}
            {#if b.plan_notes}
              <details class="notes">
                <summary>Begründung</summary>
                <p>{b.plan_notes}</p>
              </details>
            {/if}

            {#each weeks(b) as w (w.label)}
              <div class="week-head">
                <h4>{w.label}</h4>
                <span class="num muted"><span class="figure">{km(w.km)}</span> km gemeinsam</span>
              </div>
              <div class="panel">
                {#each w.items as x (x.id)}<SessionCard session={x} />{/each}
              </div>
            {/each}

            {#if b.status !== 'active'}
              <div class="actions">
                {#if b.status === 'draft'}
                  <button class="primary" disabled={job?.running} onclick={() => planStore.run(() => planApi.confirmBlock(b.id))}>
                    Block übernehmen
                  </button>
                {/if}
                <label class="field">
                  {b.status === 'draft' ? 'Lieber anders? Hinweis für die neue Planung (optional)' : 'Hinweis für die Planung (optional)'}
                  <textarea bind:value={blockFeedback[b.id]} placeholder="z. B. Intervalle lieber donnerstags"></textarea>
                </label>
                <button disabled={job?.running} onclick={() => generate(b)}>
                  {b.status === 'draft' ? 'Neu planen' : 'Block jetzt planen'}
                </button>
              </div>
            {/if}
          </div>
        {/if}
      </li>
    {/each}
  </ol>

  <details class="redo">
    <summary>Plan neu erstellen</summary>
    <p class="muted small">Zum Beispiel nach einer Zieländerung. Bestätigte Blöcke bleiben erhalten.</p>
    <label class="field">
      Hinweise für die Planung (optional)
      <textarea bind:value={macroFeedback}></textarea>
    </label>
    <button disabled={job?.running} onclick={createMacro}>Plan neu erstellen</button>
  </details>
{/if}

<style>
  .job {
    padding: 10px 14px;
    border-radius: var(--r-md);
    border: 2px solid var(--line);
    font-size: var(--t-sm);
  }
  .job strong { margin-right: 6px; }
  .job.err { border-color: var(--bad); color: var(--bad); }
  .small { font-size: var(--t-xs); }

  .strategy { margin-bottom: 24px; }
  .strategy summary { list-style: none; cursor: pointer; }
  .strategy summary::-webkit-details-marker { display: none; }
  .strategy summary h2 { margin-bottom: 4px; }
  .strategy summary .muted { font-size: var(--t-sm); display: block; }
  .strategy summary .muted::after { content: ' Weiterlesen'; color: var(--text); text-decoration: underline; text-underline-offset: 3px; }
  .strategy[open] summary .muted { display: none; }
  .strategy p { max-width: 68ch; }

  /* Zeitleiste der Blöcke: Reihenfolge ist Inhalt, daher nummeriert */
  .timeline { list-style: none; margin: 0 0 24px; padding: 0; }
  .blk { position: relative; padding: 0 0 22px 44px; }
  .blk::before {
    content: '';
    position: absolute;
    left: 15px;
    top: 30px;
    bottom: 0;
    width: 2px;
    background: var(--line);
  }
  .blk:last-child::before { display: none; }
  .node {
    position: absolute;
    left: 0;
    top: 0;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    display: grid;
    place-items: center;
    font-size: var(--t-md);
    background: var(--surface);
    color: var(--muted);
    border: 2px solid var(--line);
  }
  .blk.active .node { border-color: var(--text); color: var(--text); }
  .blk.past .node { background: var(--text); color: var(--bg); border-color: var(--text); }
  .blk.current .node { background: var(--bib); color: var(--bib-ink); border-color: var(--bib); }
  .blk.draft .node { border-color: var(--warn); color: var(--warn); }

  .head {
    all: unset;
    display: grid;
    gap: 2px;
    width: 100%;
    cursor: pointer;
    padding-top: 3px;
  }
  .head:focus-visible { outline: 2px solid var(--focus); outline-offset: 4px; border-radius: 4px; }
  .head h3 { font-size: var(--t-lg); }
  .dates { font-size: var(--t-sm); color: var(--muted); }
  .meta { display: flex; flex-wrap: wrap; gap: 2px 14px; font-size: var(--t-xs); color: var(--muted); }
  .blk.draft .state { color: var(--warn); font-weight: 600; }
  .blk.active .state { color: var(--text); }

  .detail { margin-top: 12px; }
  .focus { font-weight: 500; }
  .objectives { margin: 0 0 10px; padding-left: 18px; font-size: var(--t-sm); display: grid; gap: 2px; }
  .notes { font-size: var(--t-sm); margin-bottom: 8px; }
  .notes summary { cursor: pointer; color: var(--muted); }
  .notes p { margin-top: 6px; color: var(--muted); max-width: 68ch; }

  .week-head { display: flex; justify-content: space-between; align-items: baseline; margin: 18px 0 6px; }
  h4 { margin: 0; font-family: var(--font-display); font-weight: 600; font-size: var(--t-md); }
  .week-head .figure { font-size: var(--t-md); color: var(--text); }
  .week-head .muted { font-size: var(--t-xs); }

  .actions { margin-top: 16px; display: grid; gap: 10px; justify-items: start; }
  .actions .field { width: 100%; margin: 0; }

  .redo { margin-bottom: 24px; font-size: var(--t-sm); }
  .redo summary { cursor: pointer; color: var(--muted); margin-bottom: 8px; }
</style>
