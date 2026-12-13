"""Produce a narrowly scoped native analytics source patch; refuses unknown versions."""
import argparse
import ast
import hashlib
from pathlib import Path
import shutil

EXPECTED = 'd04f73004b17279d074b6482d474ad74c181a402'  # Git blob, exact OWUI v0.14.0
METHODS = {'get_analytics_summary','get_message_count_by_model','get_model_analytics',
           'get_token_usage_by_model','get_user_analytics','get_user_usage_summary',
           'get_user_first_message_created_at','get_user_daily_usage','get_user_top_models',
           'get_user_top_tools','get_message_count_by_user','get_message_count_by_chat',
           'get_usage_over_time_by_model'}
HELPERS = {'_token_columns','_daily_usage_bucket'}


def git_blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()


def transform(source):
    tree=ast.parse(source)
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ChatMessageTable')
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in HELPERS]
    nodes += [n for n in cls.body if isinstance(n,ast.AsyncFunctionDef) and n.name in METHODS]
    if {n.name for n in nodes} != METHODS|HELPERS:
        raise ValueError('analytics methods changed')
    lines=source.splitlines(keepends=True)
    for node in sorted(nodes,key=lambda n:n.lineno,reverse=True):
        a,b=node.lineno-1,node.end_lineno
        old=''.join(lines[a:b]);new=old.replace('ChatMessage.','AnalyticsMessage.c.')
        if old==new: raise ValueError(f'no mapping references in {node.name}')
        lines[a:b]=[new]
    result=''.join(lines)
    anchor='from open_webui.internal.db import Base, get_async_db_context\n'
    if result.count(anchor)!=1: raise ValueError('import anchor changed')
    result=result.replace(anchor,anchor+'from open_webui.models.tethys_analytics_table import AnalyticsMessage\n')
    ast.parse(result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('checkout',type=Path)
    p.add_argument('--output',type=Path,required=True,help='new output directory, never edits checkout')
    a=p.parse_args(); path=a.checkout/'backend/open_webui/models/chat_messages.py'
    data=path.read_bytes()
    if git_blob(data)!=EXPECTED: p.error('unsupported source blob; no files modified')
    patched=transform(data.decode())
    out=a.output/'backend/open_webui/models'
    out.mkdir(parents=True,exist_ok=False)
    (out/'chat_messages.py').write_text(patched)
    shutil.copyfile(Path(__file__).parent/'open_webui_extension/analytics_table.py',out/'tethys_analytics_table.py')
    print('generated overlay; not installed')

if __name__=='__main__':main()
