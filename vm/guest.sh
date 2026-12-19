#!/bin/bash
# Runs inside the runner container. /state is .build/vm on the host.
#   guest.sh install   boot Fedora's network installer with vm/ks.cfg, exit when it reboots
#   guest.sh run       boot the installed disk with Secure Boot and the virtual TPM
set -euo pipefail
cd /state
mkdir -p share
ovmf=/usr/share/edk2/ovmf
canon=https://dl.fedoraproject.org/pub/fedora/linux/releases/45/Everything/x86_64/os

# One virtual TPM for both phases, so what the installed system enrols stays valid.
# No startup flag: the firmware has to start the TPM itself, or it measures nothing into it and
# an enrolment made in the guest is bound to empty PCRs.
mkdir -p tpm
swtpm socket --tpm2 --tpmstate dir=/state/tpm \
    --ctrl type=unixio,path=/tmp/swtpm.sock --daemon

common=(
    -machine q35,smm=on,accel=kvm -cpu host -smp 4 -m 8192
    -chardev socket,id=chrtpm,path=/tmp/swtpm.sock
    -tpmdev emulator,id=tpm0,chardev=chrtpm -device tpm-crb,tpmdev=tpm0
    -drive file=/state/disk.qcow2,if=virtio,format=qcow2,discard=unmap
    -netdev user,id=n0 -device virtio-net-pci,netdev=n0
    -device qemu-xhci,id=xhci -device usb-tablet
    -monitor unix:/state/monitor.sock,server,nowait
    # .build/vm/share on the host is the 9p share "share" in the guest, for getting files out.
    -virtfs local,path=/state/share,mount_tag=share,security_model=none,id=share
)

# Two ways to see the VM. "window" is QEMU's own window on the host's Wayland session, drawn with
# the host GPU and able to grab the keyboard (Ctrl+Alt+G), so Super reaches the guest. "vnc" is a
# plain framebuffer on 127.0.0.1:5901 for when no display is available, as during the install.
res=
if [[ -n ${VM_RES:-} ]]; then
    [[ $VM_RES =~ ^[0-9]+x[0-9]+$ ]] ||
        { echo "invalid VM_RES '$VM_RES': expected WIDTHxHEIGHT, e.g. 3840x2160" >&2; exit 1; }
    # VM_RES sets the EDID preferred mode, which the guest's display picks at boot.
    res=,xres=${VM_RES%x*},yres=${VM_RES#*x}
fi
# VM_NVME=1 adds a 1 GiB NVMe namespace for testing smartd. It is only attached in the run
# phase: the installer has no reason to see it and it is not part of the installed system.
nvme=()
if [[ -n ${VM_NVME:-} ]]; then
    [[ -f /state/nvme.qcow2 ]] || qemu-img create -q -f qcow2 /state/nvme.qcow2 1G
    nvme=(-drive 'file=/state/nvme.qcow2,if=none,id=nvme0,format=qcow2'
          -device 'nvme,serial=case-os-vm-nvme,drive=nvme0')
fi

if [[ ${VM_DISPLAY:-vnc} == window ]]; then
    display=(-device "virtio-vga-gl${res}" -display gtk,gl=on,zoom-to-fit=on)
else
    display=(-device "virtio-vga${res}" -vnc 127.0.0.1:1)
fi

case "$1" in
install)
    # Fedora's installer files come from the nearest mirror, because the main server managed
    # 0.3 MB/s here against a mirror's 3.2. A mirror is not trusted for that: each file is checked
    # against the checksums the main server publishes, and the installer then reads its second
    # stage from this container over loopback instead of from the network.
    tree=installer/tree
    mkdir -p $tree/images/pxeboot
    curl -fsSL -o $tree/.treeinfo "$canon/.treeinfo"
    near=$(curl -sI "https://download.fedoraproject.org/pub/fedora/linux/releases/45/Everything/x86_64/os/.treeinfo" |
        awk 'tolower($1) == "location:" { print $2 }' | tr -d '\r')
    near=${near%/.treeinfo}
    fetch() {
        local want f=$tree/$1
        want=$(awk -F' = sha256:' -v p="$1" '$1 == p { print $2 }' $tree/.treeinfo)
        [[ -n $want ]] || { echo "no published checksum for $1" >&2; exit 1; }
        if [[ ! -s $f || $(sha256sum < "$f" | cut -d' ' -f1) != "$want" ]]; then
            curl -fL --retry 3 -o "$f.part" "${near:-$canon}/$1"
            [[ $(sha256sum < "$f.part" | cut -d' ' -f1) == "$want" ]] ||
                { echo "checksum mismatch for $1 from ${near:-$canon}" >&2; exit 1; }
            mv "$f.part" "$f"
        fi
        echo "verified $1"
    }
    fetch images/pxeboot/vmlinuz
    fetch images/pxeboot/initrd.img
    fetch images/install.img
    python3 -m http.server --bind 127.0.0.1 --directory $tree 8000 >/dev/null 2>&1 &

    # The kickstart rides inside the initrd as a second cpio archive: no extra disk needed.
    tmp=$(mktemp -d); cp ks.cfg "$tmp/"
    (cd "$tmp" && echo ks.cfg | cpio --quiet -o -H newc | gzip -9) > installer/ks.cpio.gz
    cat $tree/images/pxeboot/initrd.img installer/ks.cpio.gz > installer/initrd-ks.img

    rm -f disk.qcow2 serial-install.log
    qemu-img create -q -f qcow2 disk.qcow2 40G
    # The installer kernel is started directly by QEMU, which Secure Boot firmware would refuse,
    # so this phase uses the plain firmware. The installed disk is booted with Secure Boot below.
    cp "$ovmf/OVMF_VARS.fd" vars-install.fd
    exec qemu-system-x86_64 "${common[@]}" "${display[@]}" \
        -drive if=pflash,format=raw,unit=0,readonly=on,file="$ovmf/OVMF_CODE.fd" \
        -drive if=pflash,format=raw,unit=1,file=/state/vars-install.fd \
        -kernel $tree/images/pxeboot/vmlinuz -initrd installer/initrd-ks.img \
        -append "inst.stage2=http://10.0.2.2:8000 inst.ks=file:/ks.cfg inst.text console=ttyS0" \
        -serial file:/state/serial-install.log -no-reboot
    ;;
run)
    # Secure Boot firmware with Microsoft's keys enrolled, as a real machine ships. The variable
    # store is kept between runs; it starts from Fedora's pre-enrolled template.
    [[ -s vars-run.qcow2 ]] || cp "$ovmf/OVMF_VARS_4M.secboot.qcow2" vars-run.qcow2
    exec qemu-system-x86_64 "${common[@]}" "${nvme[@]}" "${display[@]}" \
        -global driver=cfi.pflash01,property=secure,value=on \
        -drive if=pflash,format=qcow2,unit=0,readonly=on,file="$ovmf/OVMF_CODE_4M.secboot.qcow2" \
        -drive if=pflash,format=qcow2,unit=1,file=/state/vars-run.qcow2 \
        -chardev socket,id=ser0,path=/state/serial.sock,server=on,wait=off,logfile=/state/serial-run.log \
        -serial chardev:ser0
    ;;
esac
