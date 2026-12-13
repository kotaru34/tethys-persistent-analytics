<script lang="ts">
    import { onMount } from 'svelte';
    import { WEBUI_API_BASE_URL } from '$lib/constants';
    import UsageChart from '$lib/components/admin/Analytics/UsageChart.svelte';
    export let admin=false;
    type Metric={value:number|null;samples:number};
    type Summary={requests:number;status:Record<string,number>;background_requests:number;complete_usage:number;metrics:Record<string,Metric>};
    type Report={summary:Summary;days:(Summary&{date:string})[]};
    const metrics=[
        {key:'decode_tps',label:'Decode speed',unit:'tok/s'},
        {key:'prefill_tps',label:'Prefill speed',unit:'tok/s'},
        {key:'ttft_ms',label:'Time to first token',unit:'ms'},
        {key:'elapsed_ms',label:'End-to-end duration',unit:'ms'},
        {key:'prefill_ms',label:'Prefill duration',unit:'ms'},
        {key:'decode_ms',label:'Decode duration',unit:'ms'},
        {key:'end_to_end_tps',label:'End-to-end output rate',unit:'tok/s'},
        {key:'input_tokens',label:'Input tokens',unit:'tokens'},
        {key:'output_tokens',label:'Output tokens',unit:'tokens'},
        {key:'cached_tokens',label:'Cached input tokens',unit:'tokens'},
        {key:'reasoning_tokens',label:'Reasoning tokens',unit:'tokens'},
        {key:'draft_n',label:'Draft tokens',unit:'tokens'},
        {key:'draft_n_accepted',label:'Accepted draft tokens',unit:'tokens'}
    ];
    let selectedMetric='decode_tps';
    let selectedAccount='';
    let accounts:{id:string;name:string}[]=[];
    let report:Report|null=null;
    let loading=false,error='';
    let serial=0;
    const tz=Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    const date=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
    const before=new Date();before.setDate(before.getDate()-29);
    let start=date(before),end=date(new Date());
    async function get(path:string){
        const r=await fetch(WEBUI_API_BASE_URL+'/tethys-performance'+path,{headers:{Authorization:'Bearer '+localStorage.token}});
        if(!r.ok)throw new Error('Could not load generation telemetry');
        return r.json();
    }
    async function load(){
        const id=++serial;loading=true;error='';
        try{
            const query=new URLSearchParams({start,end,tz});
            if(admin&&selectedAccount)query.set('account',selectedAccount);
            const next=await get((admin?'/admin':'/me')+'?'+query);
            if(id===serial)report=next;
        }catch(e){if(id===serial){report=null;error=String(e);}}
        finally{if(id===serial)loading=false;}
    }
    onMount(async()=>{
        if(admin){try{accounts=await get('/admin/accounts');}catch(e){error=String(e);}}
        await load();
    });
    $: metric=metrics.find(m=>m.key===selectedMetric)??metrics[0];
    $: current=report?.summary.metrics[selectedMetric];
    $: buckets=(report?.days??[]).filter(d=>d.metrics[selectedMetric]?.value!=null).map(d=>({
        date:d.date,models:{[metric.label]:d.metrics[selectedMetric].value as number}
    }));
    const format=(n:number|null|undefined)=>n==null?'—':n.toLocaleString(undefined,{maximumFractionDigits:2});
</script>
<section class="my-4 min-w-0 border-t border-base-200 pt-4 dark:border-base-800">
    <h3 class="text-sm font-medium">Inference telemetry</h3>
    <div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
        {#if admin}
            <label>Account <select class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={selectedAccount} on:change={load}>
                <option value="">All accounts</option>
                {#each accounts as a}<option value={a.id}>{a.name}</option>{/each}
            </select></label>
        {/if}
        <label>From <input type="date" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={start} on:change={load}/></label>
        <label>To <input type="date" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={end} on:change={load}/></label>
        <select aria-label="Inference metric" class="rounded-md bg-base-100 p-1 dark:bg-base-900" bind:value={selectedMetric}>
            {#each metrics as m}<option value={m.key}>{m.label}</option>{/each}
        </select>
    </div>
    {#if loading}<p class="my-3 text-xs text-base-500">Loading…</p>
    {:else if error}<p role="alert" class="my-3 text-xs text-base-500">{error}</p>
    {:else if report}
        <div class="my-3 grid grid-cols-2 gap-3 md:grid-cols-4">
            <div><div class="text-base-500 text-xs">Requests</div><div class="text-lg tabular-nums">{format(report.summary.requests)}</div></div>
            <div><div class="text-base-500 text-xs">Complete token counters</div><div class="text-lg tabular-nums">{report.summary.complete_usage}/{report.summary.requests}</div></div>
            <div><div class="text-base-500 text-xs">Background</div><div class="text-lg tabular-nums">{format(report.summary.background_requests)}</div></div>
            <div><div class="text-base-500 text-xs">{metric.label}</div><div class="text-lg tabular-nums">{format(current?.value)} {metric.unit}</div></div>
        </div>
        <p class="mb-2 text-xs text-base-500">Measured samples: {current?.samples??0}/{report.summary.requests}. Timing and speed are means across measured requests; token counters are sums.</p>
        {#if buckets.length}<UsageChart data={buckets} metricLabel={metric.unit} granularity="daily"/>
        {:else}<p class="my-3 text-xs text-base-500">No measured data for this metric and period.</p>{/if}
        <p class="mt-2 text-xs text-base-500">Post-cutover requests only. Missing provider counters are not estimated. TTFT and end-to-end rate are observed by OWUI, not GPU kernel timings.</p>
    {/if}
</section>
