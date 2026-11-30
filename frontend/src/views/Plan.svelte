<script lang="ts">
  import { plan as planApi, type Block, type PlannedSession } from '../lib/api';
  import { formatDateTime, formatShortDate, isoWeek, todayIso } from '../lib/format';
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
      const label = `KW ${week}`;
      let w = out.at(-1);
      if (!w || w.label !== label) out.push((w = { label, items: [], km: 0 }));
      w.items.push(x);
      if (x.athlete_id === null) w.km += x.distance_km ?? 0;
    }
    return out;
  }

  function weeksBetween(a: string, b: string) {
    return Math.round((new Date(b).getTime() - new Date(a).getTime()) / (7 * 86_400_000));
  }

  const STATUS: Record<Block['status'], string> = { planned: 'offen', draft: 'Entwurf', active: 'aktiv' };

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
  <section class="block banner">
    <strong>{job.label} …</strong>
    <span class="muted">Das dauert etwa 1–3 Minuten.</span>
  </section>
{:else if job?.error}
  <section class="block banner err">{job.error}</section>
{/if}
{#if planStore.error}<section class="block status err">{planStore.error}</section>{/if}

{#if data && !data.macro}
  <section class="block">
    <h2>Makroplan</h2>
    <p>
      Claude teilt die Zeit bis zum Wettkampf in Trainingsblöcke und plant danach den ersten Block im Detail.
      Grundlage sind Ziel, Trainingszeiten und die Strava-Daten der letzten 6 Monate.
    </p>
    <label class="field">
      Anmerkungen (optional)
      <textarea bind:value={macroFeedback} placeholder="z. B. Im Januar zwei Wochen Urlaub ohne Laufen"></textarea>
    </label>
    <button class="primary" disabled={job?.running} onclick={createMacro}>Makroplan erstellen</button>
  </section>
{/if}

{#if data?.macro}
  <section class="block">
    <h2>Strategie</h2>
    <p class="summary">{data.macro.summary}</p>
    <p class="muted small">Erstellt {formatDateTime(data.macro.created_at)}</p>
  </section>

  {#each data.blocks as b (b.id)}
    {@const isCurrent = b.start_date <= today && today <= b.end_date}
    <section class="block blk" class:current={isCurrent} class:draft={b.status === 'draft'}>
      <button class="head" onclick={() => (open[b.id] = !open[b.id])} aria-expanded={!!open[b.id]}>
        <span class="idx num">{b.idx + 1}</span>
        <span class="name">{b.name}</span>
        <span class="badge {b.status}">{STATUS[b.status]}</span>
      </button>
      <div class="sub num muted">
        {formatShortDate(b.start_date)} – {formatShortDate(b.end_date)} · {weeksBetween(b.start_date, b.end_date) + 1 > 1
          ? `${weeksBetween(b.start_date, b.end_date) + 1} Wochen`
          : '1 Woche'}
        {#if b.weekly_km_start}· {b.weekly_km_start}–{b.weekly_km_end} km/Woche{/if}
        {#each b.stats.filter((s) => s.due > 0 && s.athlete_id === app.profile?.id) as st (st.athlete_id)}
          · erfüllt {st.done}/{st.due}
        {/each}
      </div>

      {#if open[b.id]}
        <p class="focus">{b.focus}</p>
        <ul class="objectives">
          {#each b.objectives as o, i (i)}<li>{o}</li>{/each}
        </ul>

        {#if b.plan_notes}<p class="notes muted">{b.plan_notes}</p>{/if}

        {#each weeks(b) as w (w.label)}
          <div class="week-head">
            <h2>{w.label}</h2>
            <span class="num muted">{w.km.toLocaleString('de-DE', { maximumFractionDigits: 1 })} km gemeinsam</span>
          </div>
          {#each w.items as x (x.id)}<SessionCard session={x} />{/each}
        {/each}

        {#if b.status !== 'active'}
          <div class="actions">
            {#if b.status === 'draft'}
              <button class="primary" disabled={job?.running} onclick={() => planStore.run(() => planApi.confirmBlock(b.id))}>
                Block übernehmen
              </button>
            {/if}
            <label class="field">
              {b.status === 'draft' ? 'Neu planen mit Anmerkung (optional)' : 'Anmerkung (optional)'}
              <textarea bind:value={blockFeedback[b.id]} placeholder="z. B. Intervalle lieber donnerstags"></textarea>
            </label>
            <button disabled={job?.running} onclick={() => generate(b)}>
              {b.status === 'draft' ? 'Neu planen' : 'Block jetzt planen'}
            </button>
          </div>
        {/if}
      {/if}
    </section>
  {/each}

  <details class="block redo">
    <summary class="muted">Makroplan neu erstellen</summary>
    <p class="muted small">Zum Beispiel nach einer Zieländerung. Bestätigte Blöcke bleiben erhalten.</p>
    <label class="field">
      Anmerkungen (optional)
      <textarea bind:value={macroFeedback}></textarea>
    </label>
    <button disabled={job?.running} onclick={createMacro}>Neu erstellen</button>
  </details>
{/if}

<style>
  .banner { display: grid; gap: 2px; border-left: 3px solid var(--accent); }
  .banner.err { border-left-color: var(--bad); color: var(--bad); }
  .summary { margin: 0 0 6px; }
  .small { font-size: 0.8rem; margin: 0; }
  .blk.current { border-left: 3px solid var(--accent); }
  .blk.draft { border-left: 3px solid var(--warn); }
  .head {
    all: unset;
    display: flex;
    gap: 10px;
    align-items: baseline;
    width: 100%;
    cursor: pointer;
  }
  .idx { color: var(--muted); width: 1.2em; }
  .name { flex: 1; font-weight: 600; }
  .badge {
    font-size: 0.72rem;
    border: 1px solid var(--line);
    border-radius: 3px;
    padding: 1px 5px;
    color: var(--muted);
  }
  .badge.active { color: var(--ok); border-color: var(--ok); }
  .badge.draft { color: var(--warn); border-color: var(--warn); }
  .sub { font-size: 0.82rem; margin: 2px 0 0 calc(1.2em + 10px); }
  .focus { margin: 10px 0 4px; }
  .objectives { margin: 0 0 8px; padding-left: 20px; font-size: 0.9rem; }
  .notes { font-size: 0.88rem; }
  .week-head {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-top: 12px;
    font-size: 0.82rem;
  }
  .week-head h2 { margin: 0 0 4px; }
  .actions { margin-top: 12px; display: grid; gap: 8px; justify-items: start; }
  .actions .field { width: 100%; margin: 0; }
  .redo summary { cursor: pointer; }
  .redo[open] summary { margin-bottom: 10px; }
</style>
