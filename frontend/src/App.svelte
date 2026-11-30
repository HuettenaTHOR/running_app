<script lang="ts">
  import { app } from './lib/state.svelte';
  import Start from './views/Start.svelte';
  import Plan from './views/Plan.svelte';
  import History from './views/History.svelte';
  import Chat from './views/Chat.svelte';
  import Settings from './views/Settings.svelte';

  // Symbole: 24er-Raster, Linienstärke 1,75
  const tabs = [
    { id: 'start', label: 'Heute', view: Start, icon: 'M5 4v16M5 5h11l-2 3.5 2 3.5H5' },
    { id: 'plan', label: 'Plan', view: Plan, icon: 'M4 6h16v14H4zM4 10h16M9 3v4M15 3v4' },
    { id: 'verlauf', label: 'Verlauf', view: History, icon: 'M5 19V11M10 19V6M15 19v-9M20 19V4' },
    { id: 'chat', label: 'Chat', view: Chat, icon: 'M4 5h16v11H9l-5 4z' },
    { id: 'einstellungen', label: 'Einstellungen', view: Settings, icon: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4' },
  ];

  const current = () => location.hash.replace('#/', '').split('?')[0] || 'start';
  let route = $state(current());
  const active = $derived(tabs.find((t) => t.id === route) ?? tabs[0]);

  $effect(() => {
    const onHash = () => (route = current());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  });

  const today = new Date().toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' });

  app.load();
</script>

<header>
  <h1>{active.id === 'start' ? today : active.label}</h1>
  {#if app.athletes.length}
    <div class="who" role="radiogroup" aria-label="Profil">
      {#each app.athletes as a, i (a.id)}
        <button
          role="radio"
          aria-checked={a.slug === app.profileSlug}
          class:on={a.slug === app.profileSlug}
          style="--c: var(--series-{i + 1})"
          onclick={() => app.setProfile(a.slug)}
        >
          {a.name}
        </button>
      {/each}
    </div>
  {/if}
</header>

<main>
  {#if app.error}
    <p class="status err">Der Server auf dem Pi antwortet nicht: {app.error}</p>
  {:else if app.profile}
    {#key active.id}
      <active.view />
    {/key}
  {/if}
</main>

<nav aria-label="Bereiche">
  {#each tabs as t (t.id)}
    <a href="#/{t.id}" class:active={t.id === active.id} aria-current={t.id === active.id ? 'page' : undefined}>
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
        <path d={t.icon} fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      <span>{t.label}</span>
    </a>
  {/each}
</nav>

<style>
  header {
    position: sticky;
    top: 0;
    z-index: 2;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    max-width: 640px;
    margin: 0 auto;
    padding: calc(env(safe-area-inset-top) + 14px) var(--pad) 12px;
    background: var(--bg);
  }
  header h1 { font-size: var(--t-xl); }

  .who {
    display: flex;
    background: var(--surface);
    border-radius: 999px;
    padding: 3px;
    flex: none;
  }
  .who button {
    border: none;
    border-radius: 999px;
    padding: 5px 12px 5px 10px;
    font-size: var(--t-sm);
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .who button::before {
    content: '';
    width: 8px;
    height: 8px;
    border-radius: 50%;
    border: 2px solid var(--c);
  }
  .who button.on {
    background: var(--bg);
    color: var(--text);
    font-weight: 600;
  }
  .who button.on::before { background: var(--c); }

  main {
    max-width: 640px;
    margin: 0 auto;
    padding: 4px var(--pad) calc(env(safe-area-inset-bottom) + 84px);
  }

  nav {
    position: fixed;
    inset: auto 0 0 0;
    z-index: 2;
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    background: var(--surface);
    border-top: 1px solid var(--line);
    padding-bottom: env(safe-area-inset-bottom);
  }
  nav a {
    display: grid;
    justify-items: center;
    gap: 2px;
    padding: 8px 2px 7px;
    font-size: 0.7rem;
    color: var(--faint);
    text-decoration: none;
  }
  nav a.active { color: var(--text); font-weight: 600; }
  nav a.active svg { stroke-width: 2.25; }
</style>
