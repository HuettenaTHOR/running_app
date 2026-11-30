<script lang="ts">
  import { strava, type Athlete, type StravaStatus } from './api';
  import { formatDateTime } from './format';

  let { athlete }: { athlete: Athlete } = $props();

  let all = $state<StravaStatus[]>([]);
  let message = $state<string | null>(null);
  const st = $derived(all.find((x) => x.athlete_id === athlete.id));

  const RESULT: Record<string, string> = {
    ok: 'Verbunden. Der Import läuft im Hintergrund.',
    abgebrochen: 'Verbindung abgebrochen.',
    rechte: 'Bitte bei Strava den Zugriff auf alle Aktivitäten erlauben.',
  };
  const result = new URLSearchParams(location.hash.split('?')[1] ?? '').get('strava');
  if (result) {
    message = RESULT[result] ?? null;
    history.replaceState(null, '', '#/einstellungen');
  }

  async function load() {
    all = await strava.status();
  }

  async function syncNow() {
    const r = await strava.sync();
    message = r.started ? 'Synchronisierung gestartet.' : 'Synchronisierung läuft bereits.';
    await load();
  }

  // Während eines Syncs bzw. offener Details alle 5 s aktualisieren
  $effect(() => {
    load();
    const id = setInterval(() => {
      if (st?.syncing || (st?.pending_details ?? 0) > 0) load();
    }, 5000);
    return () => clearInterval(id);
  });
</script>

<h2>Strava</h2>
{#if !st}
  <p class="muted">Lädt …</p>
{:else if !st.configured}
  <p class="muted">Keine Strava-Zugangsdaten für {athlete.name} in der .env auf dem Pi hinterlegt.</p>
{:else if !st.connected}
  <p class="muted">Nicht verbunden.</p>
  <a class="button primary" href={strava.connectUrl(athlete.slug)}>Mit Strava verbinden</a>
{:else}
  <dl class="kv">
    <dt>Aktivitäten</dt>
    <dd>{st.activities}</dd>
    {#if st.pending_details > 0}
      <dt>Details ausstehend</dt>
      <dd>{st.pending_details}</dd>
    {/if}
    <dt>Letzter Abgleich</dt>
    <dd>{st.syncing ? 'läuft …' : st.last_sync_at ? formatDateTime(st.last_sync_at) : '–'}</dd>
  </dl>
  {#if st.last_error}<p class="status err">{st.last_error}</p>{/if}
  <div class="row" style="margin-top: 10px">
    <button onclick={syncNow} disabled={st.syncing}>Jetzt synchronisieren</button>
    <a class="button" href={strava.connectUrl(athlete.slug)}>Neu verbinden</a>
  </div>
{/if}
{#if message}<p class="status ok">{message}</p>{/if}

<style>
  a.button {
    display: inline-block;
    border: 1px solid var(--line);
    border-radius: 4px;
    padding: 7px 12px;
    text-decoration: none;
    color: var(--text);
    background: var(--surface);
  }
  a.button.primary {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  p { margin: 6px 0; }
</style>
