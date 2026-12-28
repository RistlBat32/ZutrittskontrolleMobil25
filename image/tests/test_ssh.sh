#!/bin/bash
# sudo image/tests/test_ssh.sh DEVICE - log in to the image's SSH server through its firewall,
# in a separate network namespace and on a throw-away copy-on-write layer.
set -euo pipefail
work=${ZUKO_WORK:-/home/${SUDO_USER:-$(id -un)}/zuko-build}; dev=$work/devices/$1; T=$(mktemp -d); N=zukotest
cleanup() { ip netns pids $N 2>/dev/null | xargs -r kill 2>/dev/null; sleep 0.5; ip netns del $N 2>/dev/null; umount -R $T/root 2>/dev/null; umount $T/tmp; rmdir $T/tmp $T/root; rm -f $T/*; rmdir $T; }
trap cleanup EXIT
mkdir $T/tmp $T/root; mount -t tmpfs tmpfs $T/tmp; mkdir $T/tmp/{up,wk}
mount -t overlay overlay -o lowerdir=$work/mnt,upperdir=$T/tmp/up,workdir=$T/tmp/wk $T/root
mount -t proc proc $T/root/proc; mount --bind /dev $T/root/dev
mkdir -p $T/root/boot/select $T/root/run/sshd; cp -r $dev/zuko $T/root/boot/select/
ip netns add $N; ip link add zt0 type veth peer name zt1 netns $N
ip addr add 10.99.0.1/24 dev zt0; ip link set zt0 up
ip -n $N addr add 10.99.0.2/24 dev zt1; ip -n $N link set zt1 up; ip -n $N link set lo up
ip netns exec $N nft -f $work/mnt/etc/nftables.conf
unshare -u chroot $T/root /usr/local/lib/zuko/provision.sh; echo "identity applied"
ip netns exec $N chroot $T/root /usr/sbin/sshd -D -e 2> $T/log & 
ip netns exec $N python3 -m http.server 8000 >/dev/null 2>&1 &
sleep 4
s() { ssh -F none -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$T/known -o IdentitiesOnly=yes "$@"; }
s -i $dev/ssh_login_key pi@10.99.0.2 'echo "key login works as $(whoami)"' || { cat $T/log; exit 1; }
s -i $dev/ssh_login_key root@10.99.0.2 true 2>/dev/null && { echo "root login possible"; exit 1; } || echo "root refused"
{ ssh -F none -o BatchMode=yes -o PubkeyAuthentication=no -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$T/known pi@10.99.0.2 true 2>&1 || true; } | grep -o 'Permission denied (publickey)'
grep -q "$(cut -d' ' -f2 $dev/ssh_host_ed25519_key.pub)" $T/known && echo "host key is the device's own"
curl -s -m 3 -o /dev/null http://10.99.0.2:8000/ && { echo "port 8000 reachable"; exit 1; } || echo "port 8000 blocked"
ping -c1 -W2 10.99.0.2 >/dev/null && echo "ping answered"
