"""One tool-less `claude -p` call with a JSON schema. Neutral folder, no session kept."""
import json, os, subprocess, tempfile, time

CWD = tempfile.mkdtemp(prefix='claude-eval-')


def ask(system: str, user: str, schema: dict, model: str, timeout: int = 240) -> tuple[dict, dict]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(('SUPABASE', 'OPENROUTER', 'AZURE'))}
    env['MAX_THINKING_TOKENS'] = '0'
    argv = ['claude', '-p', '--output-format', 'json', '--model', model, '--tools', '', '--strict-mcp-config',
            '--disable-slash-commands', '--no-session-persistence', '--setting-sources', '',
            '--system-prompt', system, '--json-schema', json.dumps(schema)]
    last = None
    for attempt in range(4):
        p = subprocess.run(argv, input=user, capture_output=True, text=True, cwd=CWD, env=env, timeout=timeout)
        try:
            out = json.loads(p.stdout)
            if not out.get('is_error') and isinstance(out.get('structured_output'), dict):
                return out['structured_output'], out
            last = str(out.get('result'))[:300] + str(out.get('subtype'))
        except ValueError:
            last = (p.stdout + p.stderr)[:300]
        time.sleep(5 * 3 ** attempt)
    raise RuntimeError(f'claude -p failed: {last}')
