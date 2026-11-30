<script lang="ts">
  import type { ResultStatus } from './api';

  let { status, label = '' }: { status: ResultStatus; label?: string } = $props();

  const TEXT: Record<ResultStatus, string> = {
    planned: 'geplant',
    done: 'erfüllt',
    partial: 'teilweise',
    missed: 'verpasst',
    skipped: 'ausgelassen',
  };
</script>

{#if status !== 'planned'}
  <span class="badge {status}" title={TEXT[status]}>{label}{label ? ' ' : ''}{TEXT[status]}</span>
{/if}

<style>
  .badge {
    font-size: 0.72rem;
    border-radius: 3px;
    padding: 1px 5px;
    white-space: nowrap;
    border: 1px solid currentColor;
  }
  .done { color: var(--ok); }
  .partial { color: var(--warn); }
  .missed { color: var(--bad); }
  .skipped { color: var(--muted); }
</style>
