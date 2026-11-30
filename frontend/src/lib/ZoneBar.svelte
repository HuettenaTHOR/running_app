<script lang="ts">
  let { seconds }: { seconds: number[] } = $props();
  const total = $derived(seconds.reduce((a, b) => a + b, 0));
  const title = $derived(
    seconds.map((s, i) => `Z${i + 1}: ${total ? Math.round((s / total) * 100) : 0} %`).join(' · '),
  );
</script>

{#if total > 0}
  <div class="bar" {title} role="img" aria-label={title}>
    {#each seconds as s, i (i)}
      {#if s > 0}<span style="width: {(s / total) * 100}%; background: var(--z{i + 1})"></span>{/if}
    {/each}
  </div>
{/if}

<style>
  .bar {
    display: flex;
    height: 6px;
    border-radius: 2px;
    overflow: hidden;
    background: var(--line);
  }
</style>
