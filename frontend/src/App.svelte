<script lang="ts">
  import { app } from './lib/state.svelte';
  import Start from './views/Start.svelte';
  import Plan from './views/Plan.svelte';
  import History from './views/History.svelte';
  import Chat from './views/Chat.svelte';
  import Settings from './views/Settings.svelte';

  const tabs = [
    { id: 'start', label: 'Start', view: Start },
    { id: 'plan', label: 'Plan', view: Plan },
    { id: 'verlauf', label: 'Verlauf', view: History },
    { id: 'chat', label: 'Chat', view: Chat },
    { id: 'einstellungen', label: 'Einstellungen', view: Settings },
  ];

  const current = () => location.hash.replace('#/', '').split('?')[0] || 'start';
  let route = $state(current());
  const active = $derived(tabs.find((t) => t.id === route) ?? tabs[0]);

  $effect(() => {
    const onHash = () => (route = current());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  });

  app.load();
</script>

<header>
  <h1>{active.label === 'Start' ? 'Laufplan' : active.label}</h1>
  {#if app.athletes.length}
    <select
      aria-label="Profil"
      value={app.profileSlug}
      onchange={(e) => app.setProfile(e.currentTarget.value)}
    >
      {#each app.athletes as a (a.id)}
        <option value={a.slug}>{a.name}</option>
      {/each}
    </select>
  {/if}
</header>

<main>
  {#if app.error}
    <section class="block status err">Server nicht erreichbar: {app.error}</section>
  {:else if app.profile}
    {#key active.id}
      <active.view />
    {/key}
  {/if}
</main>

<nav>
  {#each tabs as t (t.id)}
    <a href="#/{t.id}" class:active={t.id === active.id}>{t.label}</a>
  {/each}
</nav>

<style>
  header {
    position: sticky;
    top: 0;
    z-index: 1;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: calc(env(safe-area-inset-top) + 10px) var(--pad) 10px;
    background: var(--bg);
    border-bottom: 1px solid var(--line);
  }
  header h1 { font-size: 1.1rem; }
  header select { padding: 5px 8px; }

  main {
    max-width: 640px;
    margin: 0 auto;
    padding: 12px 10px calc(env(safe-area-inset-bottom) + 72px);
  }

  nav {
    position: fixed;
    inset: auto 0 0 0;
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    background: var(--surface);
    border-top: 1px solid var(--line);
    padding-bottom: env(safe-area-inset-bottom);
  }
  nav a {
    padding: 12px 2px;
    text-align: center;
    font-size: 0.78rem;
    color: var(--muted);
    text-decoration: none;
    border-top: 2px solid transparent;
  }
  nav a.active {
    color: var(--text);
    font-weight: 600;
    border-top-color: var(--accent);
  }
</style>
