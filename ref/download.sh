#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
#
# Download the MAX22522 datasheet and user guides to <name>/<name>.pdf in this
# directory. Files that already exist are kept, pass -f to download them again.
#
# This uses wget because analog.com does not answer requests from curl.

set -u
cd "$(dirname "$0")" || exit 1

BASE=https://www.analog.com/media/en/technical-documentation
DOCS="
data-sheets/max22512_max22522.pdf
user-guides/max22512_max22522_reference-manual.pdf
user-guides/max22522evkit.pdf
"

force=0
[ "${1:-}" = "-f" ] && force=1

status=0
for doc in $DOCS; do
	name=$(basename "$doc" .pdf)
	file=$name/$name.pdf
	mkdir -p "$name"
	if [ -f "$file" ] && [ "$force" -eq 0 ]; then
		echo "$file: already there"
		continue
	fi
	# Only replace the file once the download is complete and is a PDF
	if wget -q --timeout=60 --tries=2 -O "$file.part" "$BASE/$doc" &&
	   [ "$(head -c 5 "$file.part")" = "%PDF-" ]; then
		mv "$file.part" "$file"
		echo "$file: downloaded"
	else
		rm -f "$file.part"
		echo "$file: download failed, get it from $BASE/$doc" >&2
		status=1
	fi
done
exit $status
