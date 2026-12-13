"""Compose CP03 native analytics + energy overlays against exact upstream blobs.

Build-time only. Database cutover is separate. Never modifies upstream checkout.
"""
import argparse,ast,shutil
from pathlib import Path
from patch_source import transform,git_blob,EXPECTED
from energy.patch_native import patch as energy_patch
ROOT=Path(__file__).parent
CHAT_SHA="5545f35547407e9f07c012fb6dc7bfdf3ebbfd02"

def replace_once(s,a,b):
    if s.count(a)!=1:raise ValueError("unexpected anchor: "+a[:120])
    return s.replace(a,b,1)

def edit_method(source,name,edit):
    tree=ast.parse(source)
    nodes=[n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name]
    if len(nodes)!=1:raise ValueError("unexpected method: "+name)
    n=nodes[0]; lines=source.splitlines(keepends=True)
    s="".join(lines[n.lineno-1:n.end_lineno])
    out="".join(lines[:n.lineno-1])+edit(s)+"".join(lines[n.end_lineno:])
    ast.parse(out);return out

def patch_messages(source):
    s=transform(source)
    s=replace_once(s,"from open_webui.models.tethys_analytics_table import AnalyticsMessage\n",
        "from open_webui.models.tethys_analytics_table import AnalyticsMessage\n"
        "from open_webui.models.tethys_usage_table import UsageRecord\n"
        "from open_webui.models.tethys_usage_queries import totals as usage_totals, daily as usage_daily, token_columns as usage_columns\n")
    # Keep native message counts while substituting actual token totals.
    group="""            group_users = select(group_user_memberships([group_id], True).c.user_id).scalar_subquery() if group_id else None
            measured = await usage_totals(db, DIMENSION, start_date, end_date, group_users=group_users)
"""
    def grouped(s,dimension):
        # Original result dict still provides native message counts. Replace
        # only token values and include models/users with only generation usage.
        s=replace_once(s,"            return {\n","            counts = {\n")
        s+=group.replace("DIMENSION",repr(dimension))+"""            for key, entry in counts.items():
                entry.update(measured.get(key, dict(input_tokens=0, output_tokens=0, total_tokens=0)))
            for key, entry in measured.items():
                if key not in counts:
                    counts[key] = dict(entry, message_count=0)
            return counts
"""
        return s
    s=edit_method(s,"get_token_usage_by_model",lambda x:grouped(x,"model_id"))
    s=edit_method(s,"get_user_analytics",lambda x:grouped(x,"user_id"))
    def summary(x):
        x=replace_once(x,"            input_total = int(token_result.input_tokens or 0)\n            output_total = int(token_result.output_tokens or 0)",
            "            measured = await usage_totals(db, start=start_date, end=end_date, user_id=user_id)\n            input_total = measured['input_tokens']\n            output_total = measured['output_tokens']")
        return x
    s=edit_method(s,"get_user_usage_summary",summary)
    def daily(x):
        return replace_once(x,"                if row.usage:\n                    entry['tokens'] += int(row.input_tokens or 0) + int(row.output_tokens or 0)\n",
            """            for timestamp, input_count, output_count in await usage_daily(db, user_id, start_date, end_date):
                date = _date_key(timestamp, tz)
                entry = daily.setdefault(date, {'date': date, 'messages': 0, 'chat_ids': set(), 'tokens': 0, 'models': Counter()})
                entry['tokens'] += int(input_count or 0) + int(output_count or 0)
""")
    s=edit_method(s,"get_user_daily_usage",daily)
    def top(x):
        x=replace_once(x,"                .limit(limit)\n","")
        x=replace_once(x,"            return [\n","            rows = [\n")
        x+="""            measured = await usage_totals(db, 'model_id', start_date, end_date, user_id=user_id)
            seen = set()
            for row in rows:
                key = row['model_id']
                seen.add(key)
                row.update(measured.get(key, dict(input_tokens=0, output_tokens=0, total_tokens=0)))
            for key, entry in measured.items():
                if key not in seen:
                    rows.append(dict(entry, model_id=key, messages=0))
            return sorted(rows, key=lambda row: (-row['messages'], -row['total_tokens'], row['model_id']))[:limit]
"""
        return x
    s=edit_method(s,"get_user_top_models",top)
    def overtime(x):
        # Native token charts read usage records; message charts retain message
        # semantics. Avoid SQL local-day optimization for token events so both
        # comparison offsets and historical timestamps use the upstream bucketer.
        x=replace_once(x,"            day = _daily_usage_bucket(bind.dialect.name, bucket_offset) if granularity == 'daily' else None",
            "            table = UsageRecord if metric == 'tokens' else AnalyticsMessage\n"
            "            day = _daily_usage_bucket(bind.dialect.name, bucket_offset) if granularity == 'daily' and metric != 'tokens' else None")
        x=replace_once(x,"                input_tokens, output_tokens = _token_columns(bind.dialect.name)",
            "                input_tokens, output_tokens = usage_columns(bind.dialect.name)")
        x=x.replace("AnalyticsMessage.c.","table.c.")
        x=replace_once(x,"                table.c.role == 'assistant',\n","")
        x=replace_once(x,"            if start_date:\n","            if metric != 'tokens':\n                stmt = stmt.where(table.c.role == 'assistant')\n            if start_date:\n")
        return x
    s=edit_method(s,"get_usage_over_time_by_model",overtime)
    return s

def patch_chats(source):
    def edit(x):
        x=replace_once(x,"chat_filter = (Chat.user_id == user_id, Chat.meta['internal'].as_boolean().is_not(True))",
            "chat_filter = (AnalyticsChat.c.user_id == user_id, AnalyticsChat.c.internal == 0)")
        x=x.replace("ChatMessage.","AnalyticsMessage.c.").replace("Chat.id","AnalyticsChat.c.id")
        x=replace_once(x,".join(Chat, AnalyticsChat.c.id == AnalyticsMessage.c.chat_id)",".join(AnalyticsChat, AnalyticsChat.c.id == AnalyticsMessage.c.chat_id)")
        return x
    s=edit_method(source,"get_user_usage_chat_stats",edit)
    return replace_once(s,"from open_webui.models.chat_messages import ChatMessage, ChatMessages\n",
        "from open_webui.models.chat_messages import ChatMessage, ChatMessages\n"
        "from open_webui.models.tethys_analytics_table import AnalyticsMessage\n"
        "from open_webui.models.tethys_usage_table import AnalyticsChat\n")

def compose(checkout,out):
    if out.exists():raise ValueError("output must not exist")
    models=Path("backend/open_webui/models")
    src={}
    for file,sha in [("chat_messages.py",EXPECTED),("chats.py",CHAT_SHA)]:
        raw=(checkout/models/file).read_bytes()
        if git_blob(raw)!=sha:raise ValueError("unsupported source "+file)
        src[file]=raw.decode()
    patched={"chat_messages.py":patch_messages(src["chat_messages.py"]),
             "chats.py":patch_chats(src["chats.py"])}
    for f,s in patched.items():compile(s,f,"exec")
    build_version=Path("src/lib/components/common/BuildVersion.svelte")
    if git_blob((checkout/build_version).read_bytes())!="f2b021d3444eafe6b3fb3827a50b5aec104b1590":
        raise ValueError("unsupported BuildVersion.svelte")
    build_info=Path("scripts/build-info.js")
    if git_blob((checkout/build_info).read_bytes())!="c8b8816d9ef82e1922645d69334176391436a26a":
        raise ValueError("unsupported build-info.js")
    energy_patch(checkout,out)
    (out/build_info).parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(ROOT/"open_webui_extension/build-info.js",out/build_info)
    (out/build_version).parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(ROOT/"open_webui_extension/BuildVersion.svelte",out/build_version)
    target=out/models;target.mkdir(parents=True,exist_ok=True)
    for f,s in patched.items():(target/f).write_text(s)
    for f in ("analytics_table","usage_table","usage_queries","generation","capture_adapter","reset","reset_router","schema_guard","performance","performance_router"):
        shutil.copyfile(ROOT/"open_webui_extension"/(f+".py"),target/("tethys_"+f+".py"))
    chat=out/"backend/open_webui/utils/chat.py"
    s=chat.read_text()
    s=replace_once(s,"@capture_energy\nasync def generate_chat_completion(",
        "from open_webui.models.tethys_capture_adapter import capture_completion\n\n"
        "@capture_completion\n@capture_energy\nasync def generate_chat_completion(")
    compile(s,str(chat),"exec");chat.write_text(s)
    main=out/"backend/open_webui/main.py"
    s=main.read_text()
    anchor="app.include_router(tethys_energy_router, prefix='/api/v1/tethys-energy', tags=['tethys-energy'])"
    s=replace_once(s,anchor,anchor+"\nfrom open_webui.models.tethys_reset_router import router as tethys_reset_router\napp.include_router(tethys_reset_router, prefix='/api/v1/tethys-usage', tags=['tethys-usage'])")
    s=replace_once(s,anchor,anchor+"\nfrom open_webui.models.tethys_performance_router import router as tethys_performance_router\napp.include_router(tethys_performance_router, prefix='/api/v1/tethys-performance', tags=['tethys-performance'])")
    s=replace_once(s,"async def lifespan(app: FastAPI):\n","async def lifespan(app: FastAPI):\n    from open_webui.models.tethys_schema_guard import require_schema\n    await require_schema()\n")
    compile(s,str(main),"exec");main.write_text(s)
    usage=out/"src/lib/components/chat/Settings/Usage.svelte"
    s=usage.read_text()
    s=replace_once(s,'<script lang="ts">','<script lang="ts">\n\timport UsageReset from \'$lib/components/tethys/UsageReset.svelte\';')
    s=replace_once(s,"<NativeEnergy />","<NativeEnergy />\n\t\t\t<UsageReset onReset={loadUsage} />")
    s=replace_once(s,'<script lang="ts">','<script lang="ts">\n\timport NativePerformance from \'$lib/components/tethys/NativePerformance.svelte\';')
    s=replace_once(s,"<NativeEnergy />","<NativeEnergy />\n\t\t\t<NativePerformance />")
    usage.write_text(s)
    dashboard=out/"src/lib/components/admin/Analytics/Dashboard.svelte"
    s=dashboard.read_text()
    s=replace_once(s,"import NativeEnergy from '$lib/components/tethys/NativeEnergy.svelte';","import NativeAccountAnalytics from '$lib/components/tethys/NativeAccountAnalytics.svelte';")
    s=replace_once(s,"<NativeEnergy admin={true} />","<NativeAccountAnalytics />")
    s=replace_once(s,"<option value={null}>{$i18n.t('All Users')}</option>","<option value={null}>All user groups</option>")
    dashboard.write_text(s)
    shutil.copyfile(ROOT/"open_webui_extension/NativeAccountAnalytics.svelte",out/"src/lib/components/tethys/NativeAccountAnalytics.svelte")
    shutil.copyfile(ROOT/"open_webui_extension/NativePerformance.svelte",out/"src/lib/components/tethys/NativePerformance.svelte")
    shutil.copyfile(ROOT/"open_webui_extension/UsageReset.svelte",out/"src/lib/components/tethys/UsageReset.svelte")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("checkout",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args();compose(a.checkout,a.output)
