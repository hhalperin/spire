#!/bin/sh
# Run only on a disposable Linux host from a reviewed checkout.
set -eu
cd "$(dirname "$0")/../.."
profile=tools/isolation/chromium.json
curl --fail --silent --show-error --location \
  https://raw.githubusercontent.com/microsoft/playwright/26a9e470a7b3c7822084b09fb7f13902c5f37b51/utils/docker/seccomp_profile.json \
  -o "$profile"
echo "cc3e61cabda6bbc1e53e54d27ba4d55a9d3be829b6dd1a596f4a7b31b1cc7849  $profile" | sha256sum -c -
for role in worker checker; do
  docker build --file tools/isolation/Dockerfile --target "$role" --tag "spire-$role:m25" .
done
