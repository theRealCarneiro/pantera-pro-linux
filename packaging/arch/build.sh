#!/bin/sh
# Build the Arch package from this working tree (commits not needed):
#   packaging/arch/build.sh   -> packaging/arch/pantera-pro-linux-VERSION-1-any.pkg.tar.zst
# Then:  sudo pacman -U packaging/arch/pantera-pro-linux-*.pkg.tar.zst
# Or through paru, with this directory linked into its [local-pkgbuilds]:
#   paru -S --rebuild pantera-pro-linux
# Also refreshes .SRCINFO (what paru reads for the version).
set -e
cd "$(dirname "$0")"
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' ../../pantera.py)
sed -i "s/^pkgver=[^ ]*/pkgver=$version/" PKGBUILD
makepkg -f --cleanbuild "$@"
makepkg --printsrcinfo > .SRCINFO
ls -1t pantera-pro-linux-*.pkg.tar.zst | head -1
