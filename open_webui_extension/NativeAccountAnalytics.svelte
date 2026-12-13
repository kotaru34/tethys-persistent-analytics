<script lang="ts">
    import { onMount } from 'svelte';
    import { WEBUI_API_BASE_URL } from '$lib/constants';
    import NativeEnergy from './NativeEnergy.svelte';
    import NativePerformance from './NativePerformance.svelte';
    type Account={id:string;name:string};
    let accounts:Account[]=[];
    let account='';
    let loading=true;
    let error='';
    async function list(path:string):Promise<Account[]>{
        const r=await fetch(WEBUI_API_BASE_URL+path,{headers:{Authorization:'Bearer '+localStorage.token}});
        if(!r.ok)throw new Error('Account list unavailable');
        return r.json();
    }
    onMount(async()=>{
        const results=await Promise.allSettled([list('/tethys-energy/admin/accounts'),list('/tethys-performance/admin/accounts')]);
        const byId=new Map<string,Account>();
        for(const result of results){
            if(result.status==='fulfilled')for(const entry of result.value)byId.set(entry.id,entry);
        }
        accounts=[...byId.values()].sort((a,b)=>a.name.localeCompare(b.name)||a.id.localeCompare(b.id));
        if(results.some(r=>r.status==='rejected'))error='One or more account lists unavailable; some historical accounts may be missing.';
        loading=false;
    });
</script>
<section class="my-4 min-w-0 border-t border-base-200 pt-4 dark:border-base-800">
    <h3 class="text-sm font-medium">Detailed per-user telemetry</h3>
    <label class="mt-2 flex flex-wrap items-center gap-2 text-xs">User
        <select aria-label="Telemetry user" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={account} disabled={loading}>
            <option value="">All accounts / GPU board</option>
            {#each accounts as entry (entry.id)}
                <option value={entry.id}>{entry.name} ({entry.id.slice(0,8)})</option>
            {/each}
        </select>
    </label>
    {#if loading}<p class="text-xs text-base-500">Loading accounts…</p>{/if}
    {#if error}<p role="alert" class="text-xs text-base-500">{error}</p>{/if}
    <p class="mt-2 text-xs text-base-500">This user selection applies to both detailed charts below. The native group filter applies to the native analytics above/below, not these charts. Individual energy excludes idle and is estimated from request attribution.</p>
    <NativeEnergy admin={true} {account}/>
    <NativePerformance admin={true} {account}/>
</section>
