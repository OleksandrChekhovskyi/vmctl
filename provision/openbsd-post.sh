#!/bin/sh
# Finish provisioning an OpenBSD guest, run as root over ssh by `vmctl bake`.
#
# OpenBSD's autoinstall(8) covers the base system but not the parts a build
# guest needs: it has no working answer for a user's ssh key, no package
# selection, and no privilege escalation (there is no sudo in base). Doing
# this here rather than through a site set keeps the install media untouched,
# and `bake` freezes the result either way.
#
# Usage: openbsd-post.sh <user> <ssh-public-key> [packages]
set -eu

user=$1
pubkey=$2
packages=${3:-}

home=$(getent passwd "$user" | cut -d: -f6)
[ -n "$home" ] || {
    echo "openbsd-post: user '$user' does not exist" >&2
    exit 1
}
# OpenBSD reserves some plausible-looking account names in base -- notably
# "build" (uid 21, home /var/empty) -- and the installer silently skips
# creating a user that already exists. A system home is the visible symptom.
case $home in
/home/*) ;;
*)
    echo "openbsd-post: '$user' looks like a system account (home $home)" >&2
    exit 1
    ;;
esac

# OpenBSD's useradd puts accounts in a shared group rather than a per-user
# one, so the group name cannot be assumed to match the login.
group=$(id -gn "$user")

install -d -o "$user" -g "$group" -m 700 "$home/.ssh"
printf '%s\n' "$pubkey" >"$home/.ssh/authorized_keys"
chown "$user:$group" "$home/.ssh/authorized_keys"
chmod 600 "$home/.ssh/authorized_keys"

# doas is the base-system escalation path; wheel membership is what it keys on.
usermod -G wheel "$user"
printf 'permit nopass keepenv :wheel\n' >/etc/doas.conf
chmod 640 /etc/doas.conf

# Quiet the motd on interactive `vmctl ssh`, as on the FreeBSD guests.
touch "$home/.hushlogin"
chown "$user:$group" "$home/.hushlogin"

if [ -n "$packages" ]; then
    # -I keeps pkg_add non-interactive; it resolves through /etc/installurl,
    # which the installer wrote.
    # shellcheck disable=SC2086
    pkg_add -I $packages
fi

touch /var/db/vmctl-ready
