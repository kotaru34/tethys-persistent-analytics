<script lang="ts">
    import { onMount } from 'svelte';
    import { WEBUI_API_BASE_URL } from '$lib/constants';
    import UsageChart from '$lib/components/admin/Analytics/UsageChart.svelte';
    export let admin = false;
    type Bucket = {date:string;wh:number;covered_seconds:number;idle_wh?:number;background_wh?:number;unassigned_wh?:number};
    type Report = {buckets:Bucket[];total_kwh:number;coverage_device_seconds:number;mode:string};
    let report:Report|null=null;
    let accounts:{id:string;name:string}[]=[];
    let selected='';
    let loading=false;
    let unavailable=false;
    let error='';
    let generation=0;
    let resetOpen=false,resetText='',resetBusy=false,resetError='';
    async function resetEnergy(){
        if(resetBusy||resetText!=='RESET MY ENERGY')return;
        resetBusy=true;resetError='';
        try{
            const r=await fetch(WEBUI_API_BASE_URL+'/tethys-energy/me/reset',{
                method:'POST',headers:{Authorization:'Bearer '+localStorage.token,'Content-Type':'application/json'},
                body:JSON.stringify({confirmation:resetText})
            });
            if(!r.ok)throw new Error('Energy reset failed');
            resetOpen=false;resetText='';await load();
        }catch(e){resetError=String(e);}
        finally{resetBusy=false;}
    }
    const tz=Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    const date=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
    const before=new Date();before.setDate(before.getDate()-29);
    let start=date(before),end=date(new Date()),granularity='day';
    async function get(path:string){
        const r=await fetch(WEBUI_API_BASE_URL+'/tethys-energy'+path,{headers:{Authorization:'Bearer '+localStorage.token}});
        if(r.status===503){unavailable=true;throw new Error('not configured');}
        if(!r.ok)throw new Error('Could not load energy statistics');
        return r.json();
    }
    async function load(){
        const id=++generation;loading=true;error='';
        try{
            const query=new URLSearchParams({start,end,tz,granularity});
            if(admin&&selected)query.set('account',selected);
            const next=await get((admin?'/admin':'/me')+'?'+query);
            if(id===generation)report=next;
        }catch(e){if(id===generation){report=null;error=String(e);}}
        finally{if(id===generation)loading=false;}
    }
    onMount(async()=>{
        if(admin){try{accounts=await get('/admin/accounts');}catch(e){if(!unavailable)error=String(e);}}
        await load();
    });
    $: buckets=(report?.buckets??[]).map(b=>({date:b.date,models:report?.mode==='board'?{
        'Idle':b.idle_wh??0,'User requests':Math.max(0,b.wh-(b.idle_wh??0)-(b.background_wh??0)-(b.unassigned_wh??0)),
        'Background':b.background_wh??0,'Unassigned':b.unassigned_wh??0
    }:{'Request energy':b.wh}}));
</script>
{#if !unavailable}
<section class="my-4 min-w-0 border-t border-base-200 pt-4 dark:border-base-800">
    <h3 class="text-sm font-medium">GPU energy</h3>
    <div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
        {#if admin}
        <label>Account <select class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={selected} on:change={load}>
            <option value="">All GPU consumption</option>
            {#each accounts as a}<option value={a.id}>{a.name}</option>{/each}
        </select></label>
        {/if}
        <label>From <input type="date" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={start} on:change={load}/></label>
        <label>To <input type="date" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={end} on:change={load}/></label>
        <select aria-label="Aggregation" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={granularity} on:change={load}>
            <option value="day">Daily</option><option value="week">Weekly</option><option value="month">Monthly</option>
        </select>
    </div>
    {#if loading}<p class="my-3 text-xs text-base-500">Loading…</p>
    {:else if error}<p role="alert" class="my-3 text-xs text-base-500">{error}</p>
    {:else if report}
        {#if buckets.length}
        <div class="mt-3 text-2xl tabular-nums">{report.total_kwh.toLocaleString(undefined,{maximumFractionDigits:4})} kWh</div>
        <p class="mb-3 text-xs text-base-500">{report.mode==='board'?'Measured board energy, including idle':'Estimated incremental request energy, excluding idle'} · {(report.coverage_device_seconds/3600).toFixed(2)} device-hours observed</p>
        <UsageChart data={buckets} metricLabel="Wh" granularity="daily"/>
        <p class="mt-2 text-xs text-base-500">Unobserved periods are not included. Concurrent requests share incremental energy; this is an estimate, not individual hardware metering.</p>
        {:else}<p class="my-3 text-xs text-base-500">No measured data for this period.</p>{/if}
    {/if}
    {#if !admin}
        <div class="mt-4 text-xs">
            <button class="text-base-500 hover:text-red-500" disabled={resetBusy} on:click={()=>resetOpen=!resetOpen}>Reset my GPU energy statistics</button>
            {#if resetOpen}
                <p class="my-2 text-base-500">Removes your historical request attribution. Physical GPU totals and other accounts remain unchanged. Current requests become unattributed; future requests are counted normally.</p>
                <label>Type RESET MY ENERGY to confirm
                    <input class="my-2 block w-full rounded-md bg-base-100 p-2 dark:bg-base-900" bind:value={resetText} disabled={resetBusy} autocomplete="off"/>
                </label>
                <div class="flex gap-2">
                    <button class="rounded-md bg-red-600 px-3 py-1.5 text-white disabled:opacity-40" disabled={resetBusy||resetText!=='RESET MY ENERGY'} on:click={resetEnergy}>Reset energy</button>
                    <button class="rounded-md px-3 py-1.5" disabled={resetBusy} on:click={()=>{resetOpen=false;resetText='';resetError='';}}>Cancel</button>
                </div>
            {/if}
            {#if resetError}<p role="alert" class="mt-2 text-red-500">{resetError}</p>{/if}
        </div>
    {/if}
</section>
{/if}
