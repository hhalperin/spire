#!/bin/sh
# Run only on a disposable Linux host from a reviewed checkout.
set -eu
cd "$(dirname "$0")/../.."
profile=tools/isolation/chromium.json
curl --fail --silent --show-error --location \
  https://raw.githubusercontent.com/microsoft/playwright/26a9e470a7b3c7822084b09fb7f13902c5f37b51/utils/docker/seccomp_profile.json \
  -o "$profile"
echo "cc3e61cabda6bbc1e53e54d27ba4d55a9d3be829b6dd1a596f4a7b31b1cc7849  $profile" | sha256sum -c -
# Deny clone3 with ENOSYS so glibc uses the existing clone policy.
python3 - "$profile" <<'PYTHON'
import json
import sys
from pathlib import Path
path = Path(sys.argv[1])
policy = json.loads(path.read_bytes())
policy["syscalls"].append({"names": ["clone3"], "action": "SCMP_ACT_ERRNO", "errnoRet": 38})
# Chromium narrows its own filesystem inside its nested user namespace.
# The enclosing process still has no CAP_SYS_CHROOT or other capability.
policy["syscalls"].append({"names": ["chroot"], "action": "SCMP_ACT_ALLOW"})
path.write_text(json.dumps(policy, sort_keys=True))
PYTHON
for role in worker checker; do
  docker build --file tools/isolation/Dockerfile --target "$role" --tag "spire-$role:m25" .
done
