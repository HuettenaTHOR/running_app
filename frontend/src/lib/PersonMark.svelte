<script lang="ts">
  import type { ResultStatus } from './api';

  let { status, color, name }: { status: ResultStatus; color: string; name: string } = $props();

  const TEXT: Record<ResultStatus, string> = {
    planned: 'geplant',
    done: 'erfüllt',
    partial: 'teilweise',
    missed: 'verpasst',
    skipped: 'ausgelassen',
  };
</script>

<!-- Form trägt den Status, Farbe die Person: erfüllt voll, teilweise halb, geplant Rahmen,
     verpasst durchgestrichen, ausgelassen Strich -->
<span class="mark {status}" style="--c: {color}" title="{name}: {TEXT[status]}" role="img" aria-label="{name}: {TEXT[status]}"></span>

<style>
  .mark {
    display: inline-block;
    width: 11px;
    height: 11px;
    border-radius: 3px;
    border: 2px solid var(--c);
    position: relative;
    flex: none;
  }
  .done { background: var(--c); }
  .partial { background: linear-gradient(to top, var(--c) 50%, transparent 50%); }
  .missed { border-color: var(--bad); }
  .missed::after {
    content: '';
    position: absolute;
    inset: -2px;
    background: linear-gradient(to top right, transparent 44%, var(--bad) 44% 56%, transparent 56%);
  }
  .skipped { border-color: var(--faint); }
  .skipped::after {
    content: '';
    position: absolute;
    left: 1px;
    right: 1px;
    top: 50%;
    height: 2px;
    margin-top: -1px;
    background: var(--faint);
  }
</style>
