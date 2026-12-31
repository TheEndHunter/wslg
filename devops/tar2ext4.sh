#!/bin/bash
set -eo pipefail
# hcsshim v0.15.0 uses a replace directive, so build inside its module.
input=$(realpath "$1")
output=$(realpath -m "$2")
source_dir=$(go mod download -json github.com/Microsoft/hcsshim@v0.15.0 |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["Dir"])')
cd "$source_dir"
go run -mod=readonly ./cmd/tar2ext4 -vhd -i "$input" -o "$output"
