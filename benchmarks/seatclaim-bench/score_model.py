"""Replay reviewed model answers offline against the published task snapshots."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import tempfile

from run_model import INSTRUCTION, MODEL, ROOT
from verify import assess


def score(task, attempt, *, trusted_local):
    response = ROOT / 'results/model' / task.name / f'{attempt}.json'
    record = json.loads(response.read_text(encoding='utf8'))
    original = (task / 'repo/seatclaim/db.py').read_text(encoding='utf8')
    prompt = INSTRUCTION + (task / 'task.md').read_text(encoding='utf8') + '\n\n' + original
    if (record['model'], record['task'], record['attempt'], record['prompt_sha256']) != (
        MODEL, task.name, attempt, hashlib.sha256(prompt.encode()).hexdigest()
    ):
        raise ValueError(f'Provenance mismatch in {response.name}')
    revised = original
    try:
        edits = json.loads(record['answer'])
        for edit in edits:
            before, after = edit['before'], edit['after']
            if not before or revised.count(before) != 1:
                raise ValueError('Non-unique edit')
            revised = revised.replace(before, after)
    except (KeyError, TypeError, ValueError):
        return 'invalid-edit'
    if revised == original:
        return assess(None, task=task, trusted_local=trusted_local)
    diff = difflib.unified_diff(original.splitlines(True), revised.splitlines(True),
                                'a/seatclaim/db.py', 'b/seatclaim/db.py')
    with tempfile.TemporaryDirectory() as tmp:
        patch = Path(tmp) / 'candidate.patch'
        patch.write_text(''.join(diff), encoding='utf8')
        return assess(patch, task=task, check_public_smoke=True, trusted_local=trusted_local)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    parser.add_argument('--trusted-local', action='store_true', help='Replay reviewed answers without Docker')
    args = parser.parse_args()
    rows = [{'task': task.name, 'attempt': attempt, 'outcome': score(task, attempt, trusted_local=args.trusted_local)}
            for task in sorted((ROOT/'tasks').iterdir()) for attempt in (1,2,3)]
    result = {'model': MODEL, 'accepted': sum(r['outcome']=='accepted' for r in rows),
              'attempts': len(rows), 'results': rows}
    text = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf8')
    print(text, end='')


if __name__ == '__main__':
    main()
