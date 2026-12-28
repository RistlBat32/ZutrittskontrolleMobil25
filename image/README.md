# System image

Builds the complete system of the devices from the original Raspberry Pi OS. One build serves all devices; only host name, password and SSH keys differ.

## Overview

| Script | Purpose |
|---|---|
| `prepare.sh` | Download Raspberry Pi OS and install the packages (once, about 2 GB) |
| `release.sh` | Test, build, sign and check a version |
| `update-ssh.sh` | Install the current build on a device over SSH |
| `make-device.sh`, `make-card.sh` | Create a new device and its SD card image |
| `write-card.sh` | Write that image to an SD card, on any Linux computer |

Used by these: `build.sh` (build and sign), `stage1.sh` and `stage2.sh` (run inside the image), `rootfs/` (files that are copied into the image). `install/run.sh` replaces the old system of 2025 over SSH; all known devices are converted.

Results and keys are kept outside the repository, in `~/zuko-build` or the folder named by `ZUKO_WORK`:

| Path | Content |
|---|---|
| `keys/update.key` | **Signing key.** Devices only accept updates signed with it |
| `devices/NAME/` | Password and SSH keys of each device |
| `out/zuko-update/` | The current build |
| `work.img`, `mnt/` | The system tree |

**Back up `keys/` and `devices/` offline, and never commit them.** Without the signing key no device can be updated any more; each would have to get a new SD card image, which erases its data. `keys/` belongs to root, so copy it with `sudo`.

## Requirements

Ubuntu or Debian with about 8 GB of free space, and `sudo`:

```sh
sudo apt install qemu-user-static binfmt-support curl xz-utils parted dosfstools mtools \
    squashfs-tools cryptsetup-bin openssl nodejs python3
```

On newer Ubuntu versions the first two are called `qemu-user` and `qemu-user-binfmt`.

On a new computer, restore `keys/` and `devices/` from the backup first. Only if there are no devices yet, create a new signing key by building once with `sudo ZUKO_NEW_KEY=1 bash image/release.sh VERSION`.

## Build an update

```sh
sudo bash image/prepare.sh                         # also after each restart of the computer
sudo bash image/release.sh 2027.1.15 /media/STICK  # version, and optionally the USB stick
```

- The version must be higher than the one on the devices, or they refuse it. Format: `YEAR.MONTH.DAY`, with `-2`, `-3` and so on for further builds on the same day.
- Without the second argument, copy the folder `~/zuko-build/out/zuko-update` to the top level of the stick yourself.

**Start from a fresh system tree** when `requirements.txt` or `stage1.sh` has changed, and to get current security updates: `release.sh` only replaces ZuKo's own files. For a newer Raspberry Pi OS, enter its address and checksum at the top of `prepare.sh`. Then:

```sh
sudo umount -R ~/zuko-build/mnt
sudo losetup -j ~/zuko-build/work.img              # shows the device, for example /dev/loop11
sudo losetup -d /dev/loop11
rm ~/zuko-build/work.img
sudo bash image/prepare.sh
```

Try such a build on one device before the others.

## Install an update

**USB stick:** plug it in, tap **Installieren**, enter the PIN after the restart and leave the device on for one minute.

**SSH:** `bash image/update-ssh.sh IP HOSTNAME`, then the same with the PIN.

Data is kept. The new version goes to the unused system area and starts on trial. If the application does not answer after the PIN was entered, the device restarts by itself with the old version.

## Set up a new device

```sh
bash image/make-device.sh ZuKoMob256               # password and keys
mkdir card && bash image/make-card.sh ZuKoMob256 card
cd card && sudo bash write-card.sh ZuKoMob256.img.xz /dev/sdX   # erases the whole card
```

`make-card.sh` needs a finished build. The folder `card` can be copied to another computer for writing. It contains the device's SSH host key and password hash, so delete it afterwards.

At the first start the device asks for a new PIN and shows the recovery key. Write that key down: it is the only way to the data if the PIN is lost or the clock's coin cell is empty.

## Log in to a device

SSH is the only open port and only accepts the device's key. The password is needed for `sudo`.

```sh
ssh -i ~/zuko-build/devices/ZuKoMob256/ssh_login_key pi@IP
cat ~/zuko-build/devices/ZuKoMob256/password
```

The system is read-only: changes on a device are gone after a restart, except in `/data`.

## SD card layout

| Partition | Content |
|---|---|
| 1 | Boot selection (`autoboot.txt`) and identity of the device |
| 2, 5 | System A: boot files, system |
| 3, 6 | System B: boot files, system |
| 7 | Data, encrypted (LUKS2) |

The key for partition 7 is derived from the PIN and a secret in the clock chip, so a copied card alone is not enough to guess the PIN.

## Tests

`release.sh` runs the tests of the application, the PIN, the PIN screen and the update. Run by hand:

```sh
sudo bash image/tests/test_ssh.sh NAME             # login and firewall, needs a build and the device's folder
sudo bash image/tests/test_convert.sh              # install/ on a simulated card
```

`tests/boot_in_qemu.sh` boots the image in an emulator, up to the PIN screen (needs `qemu-system-arm`).
