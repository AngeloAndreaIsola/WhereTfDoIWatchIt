#!/bin/sh

# Supply the reviewed Compose project explicitly, including in rehearsals.
if [ "$#" -lt 2 ]; then
    printf 'Usage: %s <compose-project> <cleanup arguments>\n' "$0" >&2
    printf 'refresh_history_cleanup outcome=failed attempted=unknown changed=unknown skipped=unknown reason=usage candidates=unknown exit_code=2\n' >&2
    exit 2
fi

project=$1
shift
exit_marker="refresh_history_exec_$$="
# Stream the write-set log, then report one outcome after Compose exits.
# A transport failure can occur after commit, so its counts remain unknown.
{
    docker compose -p "$project" exec -T backend python manage.py cleanup_availability_history "$@" 2>&1
    status=$?
    printf '\n%s%s\n' "$exit_marker" "$status"
} | awk -v exit_marker="$exit_marker" '
    /^refresh_history_cleanup outcome=/ { outcome = $0; outcomes++; next }
    index($0, exit_marker) == 1 { status = substr($0, length(exit_marker) + 1) + 0; exited = 1; next }
    { print; fflush() }
    END {
        if (exited && status == 0 && outcomes == 1) {
            print outcome
            exit 0
        }
        reason = "compose_exec"
        if (!exited || status == 0) {
            reason = "missing_outcome"
            status = 1
        }
        printf "refresh_history_cleanup outcome=failed attempted=unknown changed=unknown skipped=unknown reason=%s candidates=unknown exit_code=%d\n", reason, status
        exit status
    }
'
