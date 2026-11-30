<script lang="ts">
  import type { Block, Goal } from './api';
  import { daysUntil, formatDuration, todayIso } from './format';
  import { app } from './state.svelte';

  let { blocks, goal }: { blocks: Block[]; goal: Goal | null } = $props();

  const t = (iso: string) => new Date(`${iso}T00:00:00`).getTime();
  const start = $derived(blocks.length ? t(blocks[0].start_date) : 0);
  const end = $derived(blocks.length ? t(blocks.at(-1)!.end_date) + 86_400_000 : 1);
  const pct = (ms: number) => ((ms - start) / (end - start)) * 100;
  const today = todayIso();
  const nowPct = $derived(Math.min(Math.max(pct(t(today)), 0), 100));
  const current = $derived(blocks.find((b) => b.start_date <= today && today <= b.end_date));
  const days = $derived(goal ? daysUntil(goal.race_date) : null);
  const dateShort = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('de-DE', { day: 'numeric', month: 'short' });
</script>

<section class="block">
  <div class="head">
    <h2>Bis zum Ziel</h2>
    {#if days !== null}<span class="count"><span class="figure">{days}</span> Tage</span>{/if}
  </div>

  {#if blocks.length}
    <div class="track" aria-label="Trainingsblöcke bis zum Wettkampf">
      {#each blocks as b (b.id)}
        <span
          class="seg"
          class:past={b.end_date < today}
          class:now={b === current}
          style="left: {pct(t(b.start_date))}%; width: calc({pct(t(b.end_date) + 86_400_000) - pct(t(b.start_date))}% - 3px)"
          title="{b.idx + 1}. {b.name}"
        ></span>
      {/each}
      <span class="today" style="left: {nowPct}%"></span>
    </div>
    <div class="ends num">
      <span>{dateShort(blocks[0].start_date)}</span>
      {#if goal}<span>{goal.name}, {dateShort(goal.race_date)}</span>{/if}
    </div>
  {/if}

  {#if current}
    <div class="current">
      <h3>Block {current.idx + 1} von {blocks.length}: {current.name}</h3>
      <p class="muted">{current.focus}</p>
      {#if current.stats.some((s) => s.due > 0)}
        <ul class="stats">
          {#each current.stats as st (st.athlete_id)}
            {@const i = app.athletes.findIndex((a) => a.id === st.athlete_id)}
            <li>
              <i style="background: var(--series-{i + 1})"></i>
              <span>{app.athletes[i]?.name}</span>
              <span class="num">{st.done} von {st.due} erfüllt</span>
              {#if st.partial}<span class="num muted">{st.partial} teilweise</span>{/if}
              {#if st.missed}<span class="num muted">{st.missed} verpasst</span>{/if}
            </li>
          {/each}
        </ul>
      {/if}
    </div>
  {/if}

  {#if goal}
    <dl class="goal">
      <div><dt>Zielzeit</dt><dd class="num">{formatDuration(goal.target_time_s)}</dd></div>
      <div><dt>Pace /km</dt><dd class="num">{formatDuration(goal.target_time_s / (goal.distance_m / 1000))}</dd></div>
      <div><dt>Distanz</dt><dd class="num">{(goal.distance_m / 1000).toLocaleString('de-DE', { maximumFractionDigits: 3 })} km</dd></div>
    </dl>
  {/if}
</section>

<style>
  .head { display: flex; justify-content: space-between; align-items: baseline; }
  .count { color: var(--muted); font-size: var(--t-sm); }
  .count .figure { font-size: var(--t-xl); color: var(--text); margin-right: 2px; }

  .track { position: relative; height: 22px; margin: 6px 0 6px; }
  .seg {
    position: absolute;
    top: 7px;
    height: 8px;
    border-radius: 2px;
    background: var(--line);
  }
  .seg.past { background: var(--muted); }
  .seg.now { background: var(--text); }
  .today {
    position: absolute;
    top: 0;
    width: 3px;
    height: 22px;
    margin-left: -1px;
    border-radius: 2px;
    background: var(--bib);
    outline: 2px solid var(--bg);
  }
  .ends { display: flex; justify-content: space-between; font-size: var(--t-xs); color: var(--muted); }

  .current { margin-top: 16px; }
  .current h3 { margin-bottom: 4px; }
  .current p { font-size: var(--t-sm); }
  .stats { list-style: none; padding: 0; margin: 8px 0 0; display: grid; gap: 4px; font-size: var(--t-sm); }
  .stats li { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .stats i { width: 10px; height: 10px; border-radius: 3px; }
  .stats li > span:nth-child(2) { width: 5.5em; font-weight: 600; }

  .goal { display: flex; flex-wrap: wrap; gap: 8px 28px; margin: 16px 0 0; }
  .goal dt { font-size: var(--t-xs); color: var(--muted); }
  .goal dd { margin: 0; font-weight: 600; }
</style>
