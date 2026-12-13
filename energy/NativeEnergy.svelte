<script lang="ts">
    import { onMount } from 'svelte';
    import { WEBUI_API_BASE_URL } from '$lib/constants';
    import UsageChart from '$lib/components/admin/Analytics/UsageChart.svelte';
    export let admin = false;
    type Bucket = {date:string;wh:number;covered_seconds:number;idle_wh?:number;background_wh?:number;unassigned_wh?:number};
    type Billing = {price_per_kwh:string;currency:string;amount:string};
    type Report = {buckets:Bucket[];total_kwh:number;coverage_device_seconds:number;mode:string;billing:Billing|null};
    let price='', currency='EUR', tariffBusy=false, tariffError='', tariffLoaded=false;
    const currencies=['EUR','USD','UAH','GBP','PLN','CZK','CHF','CAD','AUD','JPY','KZT'];
    const money=(b:Billing)=>new Intl.NumberFormat(undefined,{style:'currency',currency:b.currency,
        minimumFractionDigits:2,maximumFractionDigits:6}).format(Number(b.amount));
    let report:Report|null=null;
    export let account='';
    let mounted=false;
    let loading=false;
    let unavailable=false;
    let error='';
    let generation=0;
    async function loadTariff(){
        try{
            const data=await get('/admin/tariff');
            price=data.tariff?.price_per_kwh??'';
            currency=data.tariff?.currency??'EUR';
            tariffLoaded=true;
        }catch(e){tariffError='Could not load tariff';}
    }
    async function saveTariff(){
        if(tariffBusy||!tariffLoaded||!price.trim())return;
        tariffBusy=true;tariffError='';
        try{
            const response=await fetch(WEBUI_API_BASE_URL+'/tethys-energy/admin/tariff',{
                method:'POST',headers:{Authorization:'Bearer '+localStorage.token,'Content-Type':'application/json'},
                body:JSON.stringify({price_per_kwh:price.trim().replace(',','.'),currency})
            });
            if(!response.ok)throw new Error('Could not save tariff');
            const data=await response.json();
            price=data.tariff.price_per_kwh;currency=data.tariff.currency;
            await load();
        }catch(e){tariffError=String(e);}
        finally{tariffBusy=false;}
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
            if(admin&&account)query.set('account',account);
            const next=await get((admin?'/admin':'/me')+'?'+query);
            if(id===generation)report=next;
        }catch(e){if(id===generation){report=null;error=String(e);}}
        finally{if(id===generation)loading=false;}
    }
    onMount(()=>{mounted=true;if(admin)void loadTariff();});
    $: if(mounted){account;void load();}
    $: buckets=(report?.buckets??[]).map(b=>({date:b.date,models:report?.mode==='board'?{
        'Idle':b.idle_wh??0,'User requests':Math.max(0,b.wh-(b.idle_wh??0)-(b.background_wh??0)-(b.unassigned_wh??0)),
        'Background':b.background_wh??0,'Unassigned':b.unassigned_wh??0
    }:{'Request energy':b.wh}}));
</script>
{#if !unavailable}
<section class="my-4 min-w-0 border-t border-base-200 pt-4 dark:border-base-800">
    <h3 class="text-sm font-medium">GPU energy</h3>
    <div class="mt-2 flex flex-wrap items-center gap-2 text-xs">

        <label>From <input type="date" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={start} on:change={load}/></label>
        <label>To <input type="date" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={end} on:change={load}/></label>
        <select aria-label="Aggregation" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={granularity} on:change={load}>
            <option value="day">Daily</option><option value="week">Weekly</option><option value="month">Monthly</option>
        </select>
    </div>
    {#if admin}
        <form class="mt-3 flex flex-wrap items-end gap-2 text-xs" on:submit|preventDefault={saveTariff}>
            <label class="flex flex-col gap-1">Price per kWh
                <input aria-label="Price per kWh" class="w-28 rounded-md bg-base-100 p-1.5 dark:bg-base-900" inputmode="decimal" placeholder="0.30" bind:value={price} disabled={tariffBusy||!tariffLoaded}/>
            </label>
            <label class="flex flex-col gap-1">Currency
                <select bind:value={currency} disabled={tariffBusy||!tariffLoaded} class="rounded-md bg-base-100 p-1.5 dark:bg-base-900">
                    {#each currencies as c}<option value={c}>{c}</option>{/each}
                </select>
            </label>
            <button type="submit" class="rounded-md bg-base-1000 px-3 py-1.5 text-base-0 disabled:opacity-40 dark:bg-base-100 dark:text-base-1000" disabled={tariffBusy||!tariffLoaded||!price.trim()}>Save tariff</button>
        </form>
        {#if tariffError}<p role="alert" class="mt-2 text-xs text-red-500">{tariffError}</p>{/if}
    {/if}
    {#if loading}<p class="my-3 text-xs text-base-500">Loading…</p>
    {:else if error}<p role="alert" class="my-3 text-xs text-base-500">{error}</p>
    {:else if report}
        <div class="my-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <div class="text-2xl tabular-nums">{report.total_kwh.toLocaleString(undefined,{maximumFractionDigits:4})} kWh</div>
            {#if report.billing}
                <div class="text-2xl tabular-nums" title={report.billing.price_per_kwh+' '+report.billing.currency+'/kWh · Current tariff'}>{money(report.billing)} <span class="text-xs text-base-500">Estimated cost</span></div>
            {:else}<span class="text-xs text-base-500">Tariff not set</span>{/if}
        </div>
        {#if buckets.length}
            <UsageChart data={buckets} metricLabel="Wh" granularity="daily"/>
        {:else}<p class="my-3 text-xs text-base-500">No measured data for this period.</p>{/if}
    {/if}
</section>
{/if}
