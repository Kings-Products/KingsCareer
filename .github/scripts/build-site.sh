#!/usr/bin/env bash
# Builds the documentation site into build/site. Needs agents-atlas installed.
# DOCS_WIKI: folder of the KingsCareer wiki, whose pages become the guides.
set -euo pipefail

: "${DOCS_WIKI:?set it to the folder of the wiki}"
wiki="$(cd "$DOCS_WIKI" && pwd)"
cd "$(dirname "$0")/../.."

agents-atlas build . --output build/site --repository Kings-Products/KingsCareer --site-name KingsCareer \
  --guides "$wiki"
