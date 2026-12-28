#!/bin/sh
# Apply this device's identity from partition 1; it survives system updates.
set -e
src=/boot/select/zuko
hostname "$(cat $src/hostname)"
cp $src/hostname /etc/hostname
sed -i "s/^127\.0\.1\.1.*/127.0.1.1 $(cat $src/hostname)/" /etc/hosts
printf 'pi:%s\n' "$(cat $src/password-hash)" | chpasswd -e
install -d -o pi -g pi -m 0700 /home/pi/.ssh
install -o pi -g pi -m 0600 $src/authorized_keys /home/pi/.ssh/authorized_keys
install -m 0600 $src/ssh_host_ed25519_key /etc/ssh/ssh_host_ed25519_key
ssh-keygen -y -f /etc/ssh/ssh_host_ed25519_key > /etc/ssh/ssh_host_ed25519_key.pub
