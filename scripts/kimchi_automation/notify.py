"""Durable local notices. Only explicitly configured private destinations are eligible."""
import re
import subprocess


def deliver(home):
    target_file=home/'dm-target'
    if not target_file.exists(): return  # keep reports pending; no guessing another profile's recipient
    target=target_file.read_text().strip()
    if not re.fullmatch(r'(telegram:[1-9]\d*|slack:D[A-Z0-9]+)',target):
        raise ValueError('expected an explicitly designated private DM destination')
    out=home/'outbox'; sent=home/'sent'; sent.mkdir(exist_ok=True)
    for f in sorted(out.glob('*')) if out.exists() else []:
        if not re.fullmatch('[0-9a-f]{24}',f.name): continue
        subprocess.run(['hermes','-p','kimchi','send','--to',target,'--file',str(f),'--quiet'],check=True,timeout=60)
        f.replace(sent/f.name)
