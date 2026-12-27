#!/usr/bin/env bash
# Read the five previously retained tree records. Never fetch or create history.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")" && pwd -P)
if [[ $# -lt 1 ]]; then echo "Expected retained Employee evidence directory" >&2; exit 64; fi
retained=$(cd -- "$1" && pwd -P)
shift
args=(--unshare-all --new-session --die-with-parent --clearenv
      --setenv PATH /usr/bin:/bin --setenv LC_ALL C.UTF-8 --setenv HOME /tmp --setenv TMPDIR /tmp
      --setenv PYTHONDONTWRITEBYTECODE 1 --setenv GIT_NO_LAZY_FETCH 1 --setenv GIT_ALLOW_PROTOCOL ''
      --setenv GIT_CONFIG_GLOBAL /dev/null --setenv GIT_CONFIG_NOSYSTEM 1 --setenv GIT_OPTIONAL_LOCKS 0
      --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
      --dev /dev --proc /proc --tmpfs /tmp
      --ro-bind "$root/profile.json" /review/profile.json
      --ro-bind "$root/literal_main.py" /review/literal_main.py
      --ro-bind "$root/METHOD.md" /locked/METHOD.md
      --ro-bind "$root/verify_employee_snapshot.py" /locked/verify_employee_snapshot.py
      --ro-bind "$retained/sources/main" /subject)
for k in main historical 113 117 118; do
    args+=(--ro-bind "$retained/trees/$k.json" "/locked/$k.json")
done
case "$#" in
    0) program=literal_main.py ;;
    1) test "$1" = controls || exit 64
       program=test_literal_main.py
       args+=(--ro-bind "$root/$program" "/review/$program"
              --ro-bind "$retained/sources/118" /prior-pr
              --ro-bind "$retained/sources/113" /application) ;;
    *) exit 64 ;;
esac
exec /usr/bin/bwrap "${args[@]}" --chdir /review -- /usr/bin/python3 -I -B "/review/$program"
