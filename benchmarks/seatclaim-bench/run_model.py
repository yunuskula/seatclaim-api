"""Collect independent, tool-free Codex responses. No candidate code is executed here."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
MODEL = "gpt-6.2-sol"
INSTRUCTION = ('You are repairing a Python module. Use only the supplied task and source. '
               'Do not use tools. Return only a JSON array of edits. Each edit has two string '
               'fields, before and after. Each before string must occur exactly once in the '
               'current source. Apply edits in order. Use the smallest correct repair.\n\n')

def collect(job):
    task, attempt, dest = job
    source = (task/'repo/seatclaim/db.py').read_text(encoding='utf8')
    prompt = INSTRUCTION + (task/'task.md').read_text(encoding='utf8') + '\n\n' + source
    with tempfile.TemporaryDirectory() as isolated:
        args = [shutil.which('codex'), 'exec', '--ephemeral', '--ignore-user-config',
                '--sandbox', 'read-only', '--skip-git-repo-check', '-C', isolated,
                '-m', MODEL, '-c', 'model_reasoning_effort="low"', '--json', '-']
        start = datetime.now(timezone.utc).isoformat()
        p = subprocess.run(args, input=prompt, capture_output=True, encoding='utf8',
                           errors='replace', timeout=180)
    if p.returncode:
        raise RuntimeError(f'{task.name}/{attempt}: model service failed: {p.stdout[-400:]}')
    events = [json.loads(line) for line in p.stdout.splitlines() if line.startswith('{')]
    items = [e['item'] for e in events if e['type']=='item.completed']
    if any(item['type'] not in ('agent_message','reasoning') for item in items):
        raise RuntimeError('Unexpected tool use')
    answer = next(i['text'] for i in reversed(items) if i['type']=='agent_message')
    usage = next(e['usage'] for e in events if e['type']=='turn.completed')
    record = dict(task=task.name, attempt=attempt, model=MODEL, utc=start,
                  prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), answer=answer, usage=usage)
    out=dest/task.name/f'{attempt}.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(record,indent=2)+'\n',encoding='utf8')
    print(task.name,attempt,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    jobs=[(t,i,args.output) for t in sorted((ROOT/'tasks').iterdir()) for i in (1,2,3)
          if not (args.output/t.name/f'{i}.json').exists()]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(collect,jobs))
