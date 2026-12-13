<script lang="ts">
    import { WEBUI_API_BASE_URL } from '$lib/constants';
    export let onReset:()=>void|Promise<void>;
    let expanded=false;
    let confirmation='';
    let busy=false;
    let error='';
    async function reset(){
        if(busy||confirmation!=='RESET MY USAGE')return;
        busy=true;error='';
        try{
            const r=await fetch(WEBUI_API_BASE_URL+'/tethys-usage/me/reset',{
                method:'POST',headers:{Authorization:'Bearer '+localStorage.token,'Content-Type':'application/json'},
                body:JSON.stringify({confirmation})
            });
            if(!r.ok)throw new Error('Usage reset failed');
            expanded=false;confirmation='';
            await onReset();
        }catch(e){error=String(e);}
        finally{busy=false;}
    }
</script>
<section class="my-4 border-t border-base-200 pt-3 dark:border-base-800 text-xs">
    <button class="text-base-500 hover:text-red-500" on:click={()=>expanded=!expanded} disabled={busy}>Reset lifetime usage statistics</button>
    {#if expanded}
        <p class="my-2 text-base-500">Permanently clear your retained token, message and chat statistics. Your chats and GPU energy history will not be deleted. In-flight requests started before reset will not be counted.</p>
        <label class="block">Type RESET MY USAGE to confirm
            <input class="my-2 block w-full rounded-md bg-base-100 p-2 dark:bg-base-900" bind:value={confirmation} autocomplete="off" disabled={busy}/>
        </label>
        <div class="flex gap-2">
            <button class="rounded-md bg-red-600 px-3 py-1.5 text-white disabled:opacity-40" disabled={busy||confirmation!=='RESET MY USAGE'} on:click={reset}>Reset statistics</button>
            <button class="rounded-md px-3 py-1.5" disabled={busy} on:click={()=>{expanded=false;confirmation='';error='';}}>Cancel</button>
        </div>
    {/if}
    {#if error}<p role="alert" class="mt-2 text-red-500">{error}</p>{/if}
</section>
