#!/usr/bin/env bash
# Delete old versions of this repo's container image from ghcr.io.
# Usage: prune-images.sh [--delete]     without --delete it only lists what would go
#
# Kept: the images of the newest KEEP builds (default 10), the image tagged latest, everything less
# than a day old (a build may still be pushing or signing it), and the cosign signature of each kept
# image. A build pushes two versions: one tagged <date>-<commit> and one tagged only
# latest-<commit>. The first counts as the build; the second is kept with it.
# Deleted: every other image, untagged ones included, and signatures whose image is gone.
#
# Needs GITHUB_REPOSITORY and GH_TOKEN. PRUNE_VERSIONS_FILE reads the versions from a file instead
# of the API, for tests; it never deletes.
set -euo pipefail

delete=0
case ${1:-} in
    "") ;;
    --delete) delete=1 ;;
    *) echo "usage: prune-images.sh [--delete]" >&2; exit 2 ;;
esac
keep=${KEEP:-10}
[[ $keep =~ ^[1-9][0-9]*$ ]] || { echo "prune-images: KEEP must be a positive number" >&2; exit 2; }

if [[ -n ${PRUNE_VERSIONS_FILE:-} ]]; then
    delete=0
    versions=$(jq -s 'add' "$PRUNE_VERSIONS_FILE")
else
    repo=${GITHUB_REPOSITORY,,}
    api="/users/${repo%%/*}/packages/container/${repo##*/}/versions"
    versions=$(gh api --paginate "$api?per_page=100" | jq -s 'add')
fi

plan=$(jq --argjson keep "$keep" '
    def tags: .metadata.container.tags // [];
    def signed: [tags[] | capture("^sha256-(?<d>[0-9a-f]{64})\\.sig$") | "sha256:" + .d];
    def commits: [tags[] | capture("^[0-9]{8}-(?<c>[0-9a-f]{7,40})$") | .c];
    def fresh: (now - (.created_at | fromdateiso8601)) < 86400;
    (map(select(signed == []))) as $images
    | ($images | map(select(commits != [])) | sort_by(.created_at) | reverse | .[:$keep]) as $builds
    | ([$builds[] | commits[] | "latest-" + .] | unique) as $twins
    | ($images | map(select(tags | any(. as $t | any($twins[]; . == $t))))) as $paired
    | ($images | map(select((tags | index("latest")) or fresh))) as $always
    | (($builds + $paired + $always) | map(.name) | unique) as $kept
    | if ($images | any(tags | index("latest"))) | not then error("no image is tagged latest") else . end
    | map(. + {keep: (if signed == [] then .name as $n | any($kept[]; . == $n)
                      else fresh or (signed | any(. as $d | any($kept[]; . == $d))) end)})
    | sort_by(.created_at)
    | map({id, keep, created_at, name,
           what: (if signed != [] then "signature"
                  elif tags == [] then "untagged"
                  else tags | join(",") end)})
' <<<"$versions")

jq -r '.[] | [(if .keep then "keep" else "delete" end), .created_at, .name[7:19], .what] | @tsv' <<<"$plan"
jq -r '"total: keep \(map(select(.keep)) | length), delete \(map(select(.keep | not)) | length)"' <<<"$plan"

if (( ! delete )); then
    echo "dry run: nothing deleted"
    exit 0
fi
failed=0
while read -r id; do
    gh api --silent --method DELETE "$api/$id" || { echo "failed to delete version $id" >&2; failed=1; }
done < <(jq -r '.[] | select(.keep | not) | .id' <<<"$plan")
exit "$failed"
