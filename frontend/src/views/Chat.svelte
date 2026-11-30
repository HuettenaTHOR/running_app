<script lang="ts">
  import { tick } from 'svelte';
  import { chat, type ChatMessage, type PlanChangeView } from '../lib/api';
  import { formatDateTime } from '../lib/format';
  import { planStore } from '../lib/plan.svelte';
  import { app } from '../lib/state.svelte';

  let messages = $state<ChatMessage[]>([]);
  let text = $state('');
  let sending = $state(false);
  let error = $state<string | null>(null);
  let bottom: HTMLDivElement | undefined = $state();

  const hasActiveBlock = $derived(planStore.data?.blocks.some((b) => b.status === 'active') ?? false);
  const nameOf = (id: number | null) => app.athletes.find((a) => a.id === id)?.name ?? '';

  async function scrollDown() {
    await tick();
    bottom?.scrollIntoView({ block: 'end' });
  }

  async function load() {
    messages = await chat.history();
    scrollDown();
  }

  load();
  planStore.load();

  async function send() {
    const t = text.trim();
    if (!t || sending) return;
    sending = true;
    error = null;
    // Nachricht sofort anzeigen, Antwort dauert einige Sekunden
    const pending: ChatMessage = {
      id: -1,
      created_at: new Date().toISOString(),
      athlete_id: app.profile!.id,
      role: 'user',
      content: t,
      change: null,
    };
    messages = [...messages, pending];
    text = '';
    scrollDown();
    try {
      const added = await chat.send(app.profile!.id, t);
      messages = [...messages.filter((m) => m.id !== -1), ...added];
    } catch (e) {
      messages = messages.filter((m) => m.id !== -1);
      text = t;
      error = (e as Error).message;
    } finally {
      sending = false;
      scrollDown();
    }
  }

  async function decide(c: PlanChangeView, apply: boolean) {
    error = null;
    try {
      const updated = apply ? await chat.apply(c.id) : await chat.reject(c.id);
      messages = messages.map((m) => (m.change?.id === c.id ? { ...m, change: updated } : m));
      if (apply) planStore.load();
    } catch (e) {
      error = (e as Error).message;
      load();
    }
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send();
    }
  }

  const STATUS: Record<PlanChangeView['status'], string> = {
    proposed: '',
    applied: 'Übernommen',
    rejected: 'Verworfen',
    superseded: 'Durch einen neueren Vorschlag ersetzt',
  };
</script>

<div class="chat">
  {#if !messages.length}
    <section class="block intro">
      <p>Fragen zum Plan oder kleine Anpassungen, zum Beispiel:</p>
      <ul class="muted">
        <li>„Den langen Lauf diese Woche auf Sonntag.“</li>
        <li>„Hannah ist bis Mittwoch krank.“</li>
        <li>„Warum ist die Einheit am Freitag so kurz?“</li>
      </ul>
      {#if !hasActiveBlock}<p class="muted">Änderungen sind möglich, sobald ein Block übernommen ist.</p>{/if}
    </section>
  {/if}

  {#each messages as m (m.id)}
    <div class="msg {m.role}" class:me={m.role === 'user' && m.athlete_id === app.profile?.id}>
      <div class="meta muted">
        <strong>{m.role === 'user' ? nameOf(m.athlete_id) : 'Claude'}</strong> {formatDateTime(m.created_at)}
      </div>
      <div class="text">{m.content}</div>
      {#if m.change}
        <div class="change" class:open={m.change.status === 'proposed'}>
          <div class="change-head">{m.change.summary}</div>
          <ul>
            {#each m.change.preview as line, i (i)}<li class="num">{line}</li>{/each}
          </ul>
          {#if m.change.status === 'proposed'}
            <div class="row">
              <button class="primary" onclick={() => decide(m.change!, true)}>Änderung übernehmen</button>
              <button onclick={() => decide(m.change!, false)}>Verwerfen</button>
            </div>
          {:else}
            <div class="muted small">{STATUS[m.change.status]}</div>
          {/if}
        </div>
      {/if}
    </div>
  {/each}

  {#if sending}<div class="msg assistant"><div class="meta muted">Claude antwortet …</div></div>{/if}
  {#if error}<p class="status err">{error}</p>{/if}
  <div bind:this={bottom}></div>
</div>

<form class="composer" onsubmit={(e) => (e.preventDefault(), send())}>
  <textarea
    bind:value={text}
    onkeydown={onKey}
    rows="2"
    placeholder="Nachricht als {app.profile?.name}"
    disabled={sending}
  ></textarea>
  <button class="primary" type="submit" disabled={sending || !text.trim()}>Senden</button>
</form>

<style>
  .chat { display: grid; gap: 14px; padding-bottom: 100px; }
  .intro ul { margin: 6px 0; padding-left: 20px; font-size: 0.9rem; }
  .intro p { margin: 0 0 4px; }
  .msg { max-width: 92%; }
  .msg.user {
    justify-self: end;
    background: var(--surface);
    border-radius: var(--r-lg) var(--r-lg) var(--r-sm) var(--r-lg);
    padding: 10px 14px;
  }
  .msg.user.me { box-shadow: inset 3px 0 0 var(--series-1); }
  .msg.assistant { justify-self: start; padding: 2px 0; }
  .meta { font-size: var(--t-xs); margin-bottom: 3px; }
  .meta strong { color: var(--text); font-weight: 600; margin-right: 4px; }
  .text { white-space: pre-wrap; max-width: 62ch; }
  .change {
    margin-top: 10px;
    padding: 12px 14px;
    border-radius: var(--r-md);
    background: var(--surface);
    border-left: 4px solid var(--line);
    font-size: var(--t-sm);
  }
  .change.open { border-left-color: var(--bib); }
  .change-head { font-weight: 600; }
  .change ul { margin: 6px 0 10px; padding-left: 18px; display: grid; gap: 2px; }
  .small { font-size: 0.8rem; }
  .composer {
    position: fixed;
    left: 0;
    right: 0;
    bottom: calc(env(safe-area-inset-bottom) + 58px);
    display: flex;
    gap: 8px;
    padding: 8px 10px;
    background: var(--bg);
    border-top: 1px solid var(--line);
    max-width: 640px;
    margin: 0 auto;
  }
  .composer textarea { flex: 1; min-height: 46px; resize: none; }
  .composer button { align-self: stretch; }
</style>
