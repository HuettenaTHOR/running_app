<script lang="ts">
  import { calendar, type CalendarStatus } from './api';
  import { formatDateTime } from './format';

  let st = $state<CalendarStatus | null>(null);
  let message = $state<string | null>(null);

  async function load() {
    st = await calendar.status();
  }

  async function syncNow() {
    const r = await calendar.sync();
    message = r.started ? 'Abgleich gestartet.' : 'Kalender ist nicht eingerichtet.';
    setTimeout(load, 4000);
  }

  load();
</script>

<h2>Google-Kalender</h2>
{#if !st}
  <p class="muted">Lädt …</p>
{:else if !st.configured}
  <p class="muted">Nicht eingerichtet.</p>
  <ol class="setup">
    {#if !st.service_account_email}
      <li>Schlüsseldatei des Service-Kontos als <code>data/google-service-account.json</code> auf dem Pi ablegen.</li>
    {/if}
    {#if !st.calendar_id_set}
      <li>Kalender-ID als <code>GOOGLE_CALENDAR_ID</code> in die <code>.env</code> eintragen und Container neu starten.</li>
    {/if}
  </ol>
{:else}
  <dl class="kv">
    <dt>Termine</dt>
    <dd>{st.events} von {st.sessions}</dd>
    <dt>Letzter Abgleich</dt>
    <dd>{st.last_sync ? formatDateTime(st.last_sync) : '–'}</dd>
  </dl>
  {#if st.last_error}<p class="status err">{st.last_error}</p>{/if}
  <p class="muted hint">
    Verschieben im Kalender wird übernommen, ein gelöschter Termin gilt als ausgelassen. Abgleich alle 15 Minuten.
  </p>
  <button onclick={syncNow}>Jetzt abgleichen</button>
{/if}
{#if st?.service_account_email}
  <p class="muted hint">
    Kalender teilen mit <code>{st.service_account_email}</code> (Berechtigung „Änderungen an Terminen vornehmen“).
  </p>
{/if}
{#if message}<p class="status ok">{message}</p>{/if}

<style>
  .setup { margin: 6px 0; padding-left: 20px; font-size: 0.88rem; }
  .hint { font-size: 0.82rem; margin: 8px 0; }
  code { font-size: 0.8rem; word-break: break-all; }
</style>
