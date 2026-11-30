<script lang="ts">
  import { api, type Preferences, type Slot } from '../lib/api';
  import { formatDuration, parseDuration, WEEKDAYS } from '../lib/format';
  import { app } from '../lib/state.svelte';
  import StravaConnection from '../lib/StravaConnection.svelte';
  import CalendarConnection from '../lib/CalendarConnection.svelte';
  import { device, type ThemeChoice } from '../lib/device.svelte';

  const THEMES: { id: ThemeChoice; label: string }[] = [
    { id: 'system', label: 'Wie System' },
    { id: 'light', label: 'Hell' },
    { id: 'dark', label: 'Dunkel' },
  ];

  type Status = { kind: 'ok' | 'err'; text: string } | null;

  async function save(fn: () => Promise<unknown>, set: (s: Status) => void) {
    set(null);
    try {
      await fn();
      set({ kind: 'ok', text: 'Gespeichert' });
    } catch (e) {
      set({ kind: 'err', text: (e as Error).message });
    }
  }

  // --- Ziel -------------------------------------------------------------
  const DISTANCES = [
    { m: 5000, label: '5 km' },
    { m: 10000, label: '10 km' },
    { m: 21097, label: 'Halbmarathon' },
    { m: 42195, label: 'Marathon' },
  ];
  let goalName = $state('');
  let goalDate = $state('');
  let goalDistance = $state(21097);
  let goalTime = $state('');
  let goalStatus = $state<Status>(null);

  api.goal().then((g) => {
    if (!g) return;
    goalName = g.name;
    goalDate = g.race_date;
    goalDistance = g.distance_m;
    goalTime = formatDuration(g.target_time_s);
  });

  function saveGoal() {
    const t = parseDuration(goalTime);
    if (t === null) {
      goalStatus = { kind: 'err', text: 'Zielzeit im Format h:mm:ss' };
      return;
    }
    save(
      () => api.putGoal({ name: goalName, race_date: goalDate, distance_m: goalDistance, target_time_s: t }),
      (s) => (goalStatus = s),
    );
  }

  // --- Training: Verfügbarkeit + Präferenzen --------------------------
  let slots = $state<Slot[]>([]);
  let prefs = $state<Preferences | null>(null);
  let trainingStatus = $state<Status>(null);

  api.availability().then((s) => (slots = s));
  api.preferences().then((p) => (prefs = p));

  function addSlot() {
    slots.push({ weekday: 0, is_long_run: false, athlete_id: null });
  }

  function saveTraining() {
    save(
      async () => {
        slots = await api.putAvailability(slots);
        if (prefs) prefs = await api.putPreferences(prefs);
      },
      (s) => (trainingStatus = s),
    );
  }

  // --- Profil -----------------------------------------------------------
  const profile = $derived(app.profile!);
  let constraints = $state('');
  let zones = $state<(number | null)[]>([null, null, null, null]);
  let profileStatus = $state<Status>(null);

  $effect(() => {
    constraints = profile.constraints_text;
    zones = profile.hr_zone_bounds ? [...profile.hr_zone_bounds] : [null, null, null, null];
    profileStatus = null;
  });

  function saveProfile() {
    const filled = zones.every((z) => typeof z === 'number');
    const empty = zones.every((z) => z === null);
    if (!filled && !empty) {
      profileStatus = { kind: 'err', text: 'Alle vier Zonengrenzen ausfüllen oder alle leer lassen' };
      return;
    }
    save(
      async () => {
        const a = await api.updateAthlete(profile.id, {
          constraints_text: constraints,
          hr_zone_bounds: filled ? (zones as number[]) : null,
        });
        app.replaceAthlete(a);
      },
      (s) => (profileStatus = s),
    );
  }
</script>

<section class="block">
  <h2>Ziel (gemeinsam)</h2>
  <label class="field">Name <input bind:value={goalName} /></label>
  <div class="row">
    <label class="field grow">Datum <input type="date" bind:value={goalDate} /></label>
    <label class="field grow">
      Distanz
      <select bind:value={goalDistance}>
        {#each DISTANCES as d (d.m)}
          <option value={d.m}>{d.label}</option>
        {/each}
      </select>
    </label>
  </div>
  <label class="field">Zielzeit (h:mm:ss) <input class="num" inputmode="numeric" bind:value={goalTime} /></label>
  <div class="row">
    <button class="primary" onclick={saveGoal}>Speichern</button>
    {#if goalStatus}<span class="status {goalStatus.kind}">{goalStatus.text}</span>{/if}
  </div>
</section>

<section class="block">
  <h2>Trainingstage</h2>
  {#if prefs}
    <label class="field">
      Läufe pro Woche (gemeinsam)
      <input class="num" type="number" min="1" max="7" bind:value={prefs.runs_per_week} />
    </label>
  {/if}
  <table class="grid">
    <thead>
      <tr><th>Tag</th><th>Langer Lauf</th><th>Wer</th><th></th></tr>
    </thead>
    <tbody>
      {#each slots as slot, i (i)}
        <tr>
          <td>
            <select bind:value={slot.weekday} aria-label="Wochentag">
              {#each WEEKDAYS as d, wd (wd)}<option value={wd}>{d}</option>{/each}
            </select>
          </td>
          <td><input type="checkbox" bind:checked={slot.is_long_run} aria-label="Langer Lauf" /></td>
          <td>
            <select bind:value={slot.athlete_id} aria-label="Wer">
              <option value={null}>Gemeinsam</option>
              {#each app.athletes as a (a.id)}<option value={a.id}>{a.name} solo</option>{/each}
            </select>
          </td>
          <td><button onclick={() => slots.splice(i, 1)} aria-label="Entfernen">×</button></td>
        </tr>
      {:else}
        <tr><td colspan="4" class="muted">Keine Tage eingetragen.</td></tr>
      {/each}
    </tbody>
  </table>
  <div class="row" style="margin-top: 10px">
    <button onclick={addSlot}>Tag hinzufügen</button>
  </div>

  {#if prefs}
    <h2 style="margin-top: 16px">Bewertung einer Einheit</h2>
    <div class="row">
      <label class="field grow">
        Zeit in Zielzone ≥ %
        <input class="num" type="number" min="0" max="100" bind:value={prefs.zone_time_threshold_pct} />
      </label>
      <label class="field grow">
        Distanz/Dauer ≥ %
        <input class="num" type="number" min="0" max="100" bind:value={prefs.distance_threshold_pct} />
      </label>
    </div>
  {/if}
  <div class="row">
    <button class="primary" onclick={saveTraining}>Speichern</button>
    {#if trainingStatus}<span class="status {trainingStatus.kind}">{trainingStatus.text}</span>{/if}
  </div>
</section>

<section class="block">
  <CalendarConnection />
</section>

<section class="block">
  {#key profile.id}<StravaConnection athlete={profile} />{/key}
</section>

<section class="block">
  <h2>Profil {profile.name}</h2>
  <span class="field">Herzfrequenz-Zonen: Obergrenzen in bpm</span>
  <div class="zones">
    {#each zones as _, i (i)}
      <label class="field">
        <span><i class="dot" style="background: var(--z{i + 1})"></i>Z{i + 1}</span>
        <input class="num" type="number" min="60" max="230" bind:value={zones[i]} />
      </label>
    {/each}
  </div>
  <p class="muted hint">Werden beim Verbinden mit Strava übernommen, falls leer.</p>
  <label class="field">
    Einschränkungen und feste Termine
    <textarea
      bind:value={constraints}
      placeholder="z. B. Handball Di + Do, Knie nach mehr als 15 km empfindlich"
    ></textarea>
  </label>
  <div class="row">
    <button class="primary" onclick={saveProfile}>Speichern</button>
    {#if profileStatus}<span class="status {profileStatus.kind}">{profileStatus.text}</span>{/if}
  </div>
</section>

<section class="block">
  <h2>Dieses Gerät</h2>
  <span class="field" id="theme-label">Darstellung</span>
  <div class="seg" role="radiogroup" aria-labelledby="theme-label">
    {#each THEMES as t (t.id)}
      <button role="radio" aria-checked={device.theme === t.id} class:on={device.theme === t.id} onclick={() => device.setTheme(t.id)}>
        {t.label}
      </button>
    {/each}
  </div>

  <span class="field install-label">Als App installieren</span>
  {#if device.installed}
    <p class="muted">Läuft als installierte App.</p>
  {:else if device.installPrompt}
    <p class="muted">Legt Laufplan als eigene App auf dem Startbildschirm ab, ohne Browserleiste.</p>
    <button class="primary" onclick={() => device.install()}>App installieren</button>
  {:else if device.ios}
    <p class="muted">
      In Safari unten auf <strong>Teilen</strong> tippen, dann <strong>Zum Home-Bildschirm</strong>. Danach startet Laufplan wie eine
      eigene App.
    </p>
  {:else}
    <p class="muted">
      Im Browsermenü <strong>App installieren</strong> oder <strong>Zum Startbildschirm hinzufügen</strong> wählen. Danach startet
      Laufplan wie eine eigene App.
    </p>
  {/if}
</section>

<style>
  .zones {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
  }
  .dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 2px;
    margin-right: 5px;
  }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: var(--r-md); overflow: hidden; background: var(--surface); }
  .seg button { border: none; border-radius: 0; padding: 8px 14px; background: none; color: var(--muted); }
  .seg button + button { border-left: 1px solid var(--line); }
  .seg button.on { background: var(--accent); color: var(--on-accent); font-weight: 600; }
  .install-label { margin-top: 18px; }
  .hint { font-size: 0.8rem; margin: 0 0 10px; }
  table.grid td { padding: 4px 2px; }
  table.grid select { padding: 5px 4px; }
</style>
