"""Exercise deployment failure boundaries without contacting Docker or production."""
import os
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/deploy.sh'


@pytest.mark.parametrize('failure', ['', 'network', 'build', 'prepare', 'up', 'public', 'body'])
def test_deployment_failure_boundaries(tmp_path, failure):
    docker = tmp_path / 'docker'
    docker.write_text('''#!/bin/sh
printf '%s\\n' "$*" >> "$CALL_LOG"
case "$*" in
  'network inspect '*) [ "$FAIL_AT" != network ]; exit $? ;;
  *' build app') [ "$FAIL_AT" != build ]; exit $? ;;
  *' run --rm -T prepare') [ "$FAIL_AT" != prepare ]; exit $? ;;
  *' ps -aq app') echo previous-container ;;
  'inspect --format '*) echo sha256:previous ;;
  *' up -d '*)
    if [ "$FAIL_AT" = up ] && [ "$IMAGE_TAG" = tested-commit ]; then exit 1; fi ;;
esac
exit 0
''')
    curl = tmp_path / 'curl'
    curl.write_text('''#!/bin/sh
printf 'curl %s %s\\n' "$IMAGE_TAG" "$*" >> "$CALL_LOG"
if [ "$IMAGE_TAG" = tested-commit ]; then
  [ "$FAIL_AT" != public ] || exit 22
  if [ "$FAIL_AT" = body ]; then echo wrong-service; exit 0; fi
fi
printf ok
''')
    docker.chmod(0o755)
    curl.chmod(0o755)
    log = tmp_path / 'calls'
    env = {**os.environ, 'PATH': f'{tmp_path}:{os.environ["PATH"]}',
           'CALL_LOG': str(log), 'FAIL_AT': failure, 'DEPLOY_SHA': 'tested-commit',
           'PROXY_NETWORK': 'proxy-network', 'PUBLIC_URL': 'https://example.test'}
    result = subprocess.run(['bash', str(SCRIPT)], env=env, text=True, capture_output=True)
    calls = log.read_text()
    assert (result.returncode == 0) == (failure == ''), result.stderr
    if failure in {'network', 'build', 'prepare'}:
        assert 'up -d' not in calls
    elif failure:
        assert calls.count('up -d') == 2
        assert 'Previous image restored and public health verified.' in result.stderr
    else:
        assert calls.count('up -d') == 1
        assert 'public HTTPS health verified' in result.stdout
    assert 'down -v' not in calls
